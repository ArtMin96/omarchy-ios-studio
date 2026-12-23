"""PipeWire's org.pipewire.Telephony, a BlueZ with one adapter, and a notification service, on a private D-Bus.

Runs under the system Python (PyGObject) and takes one JSON command per line on stdin, answering each with one line:
the tests are the iPhone. The interfaces, object paths, signals and error names are those of PipeWire 1.6.12
(spa/plugins/bluez5/telephony.c, MIT; what a method checks is backend-native.c with an iPhone, which supports AT+CLCC).
Not started directly: support.calls.CallsBus does it.
"""
import itertools
import json
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

ROOT = "/org/pipewire/Telephony"
AG, TRANSPORT, CALL = (f"org.pipewire.Telephony.{n}" for n in ("AudioGateway1", "AudioGatewayTransport1", "Call1"))
OFONO_CALLS, OFONO_CALL = "org.ofono.VoiceCallManager", "org.ofono.VoiceCall"
OBJECTS, PROPS = "org.freedesktop.DBus.ObjectManager", "org.freedesktop.DBus.Properties"
ERROR = "org.pipewire.Telephony.Error."

OBJECTS_XML = f"""<interface name='{OBJECTS}'>
  <method name='GetManagedObjects'><arg name='objects' direction='out' type='a{{oa{{sa{{sv}}}}}}'/></method>
  <signal name='InterfacesAdded'><arg name='object' type='o'/><arg name='interfaces' type='a{{sa{{sv}}}}'/></signal>
  <signal name='InterfacesRemoved'><arg name='object' type='o'/><arg name='interfaces' type='as'/></signal>
</interface>"""
AG_METHODS = """<method name='SwapCalls'/><method name='ReleaseAndAnswer'/><method name='ReleaseAndSwap'/>
  <method name='HoldAndAnswer'/><method name='HangupAll'/><method name='CreateMultiparty'/>
  <method name='SendTones'><arg name='tones' direction='in' type='s'/></method>"""
AG_XML = f"""<node><interface name='{AG}'>
  <method name='Dial'><arg name='number' direction='in' type='s'/></method>{AG_METHODS}
  <property name='Address' type='s' access='read'/>
  <property name='SpeakerVolume' type='y' access='readwrite'/>
  <property name='MicrophoneVolume' type='y' access='readwrite'/>
</interface><interface name='{TRANSPORT}'>
  <property name='State' type='s' access='read'/><property name='Codec' type='y' access='read'/>
  <property name='RejectSCO' type='b' access='readwrite'/><method name='Activate'/>
</interface>{OBJECTS_XML}</node>"""
CALL_XML = f"""<node><interface name='{CALL}'>
  <method name='Answer'/><method name='Hangup'/>
  <property name='LineIdentification' type='s' access='read'/><property name='IncomingLine' type='s' access='read'/>
  <property name='Name' type='s' access='read'/><property name='Multiparty' type='b' access='read'/>
  <property name='State' type='s' access='read'/>
</interface></node>"""
BLUEZ_XML = f"""<node>{OBJECTS_XML}</node>"""
ADAPTER, DEVICE = "org.bluez.Adapter1", "org.bluez.Device1"
ADAPTER_XML = f"<node><interface name='{ADAPTER}'><property name='Powered' type='b' access='read'/></interface></node>"
DEVICE_XML = f"""<node><interface name='{DEVICE}'><property name='Alias' type='s' access='read'/>
  <method name='ConnectProfile'><arg name='UUID' direction='in' type='s'/></method></interface></node>"""
NOTIFY_XML = """<node><interface name='org.freedesktop.Notifications'><method name='Notify'>
  <arg type='s' direction='in'/><arg type='u' direction='in'/><arg type='s' direction='in'/><arg type='s' direction='in'/>
  <arg type='s' direction='in'/><arg type='as' direction='in'/><arg type='a{sv}' direction='in'/>
  <arg type='i' direction='in'/><arg type='u' direction='out'/></method></interface></node>"""

TYPES = {"LineIdentification": "s", "IncomingLine": "s", "Name": "s", "Multiparty": "b", "State": "s", "Address": "s",
         "SpeakerVolume": "y", "MicrophoneVolume": "y", "Codec": "y", "RejectSCO": "b", "Powered": "b", "Alias": "s",
         "Paired": "b", "Connected": "b", "Class": "u", "Icon": "s", "Modalias": "s", "RSSI": "n"}

log = []           # every method call: [object, method, *args]
held_back = set()  # methods that never answer ("the iPhone is out of range")
waiting = []       # their invocations, kept so they aren't answered by being dropped
failing = {}       # method -> [error name, text]
busy = set()       # held-back methods that answer InProgress while one call for the same object waits, as BlueZ does
scripted = {}      # method -> [[error name, text], ...] for its next calls, one each, before anything else counts


def variants(props):
    return {k: GLib.Variant(TYPES[k], v) for k, v in props.items()}


class Bus:
    def __init__(self):
        self.conn = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None),
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def own(self, name):
        self._name("RequestName", GLib.Variant("(su)", (name, 4)))

    def disown(self, name):
        self._name("ReleaseName", GLib.Variant("(s)", (name,)))

    def _name(self, method, args):
        self.conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method, args, None,
                            Gio.DBusCallFlags.NONE, -1, None)

    def register(self, path, xml, method, get=None, set_=None):
        return [self.conn.register_object(path, iface, method, get, set_)
                for iface in Gio.DBusNodeInfo.new_for_xml(xml).interfaces]

    def emit(self, path, iface, signal, args):
        self.conn.emit_signal(None, path, iface, signal, args)


class Phone:
    """An AudioGateway object and its calls."""

    def __init__(self, service, n, address):
        self.service, self.bus = service, service.bus
        self.path = f"{ROOT}/ag{n}"
        self.props = {AG: {"Address": address, "SpeakerVolume": 15, "MicrophoneVolume": 15},
                      TRANSPORT: {"State": "idle", "Codec": 2, "RejectSCO": False}}
        self.calls = {}      # path -> properties
        self.ids = {}
        self.ids[self.path] = self.bus.register(self.path, AG_XML, self.method, self.get, self.set)

    def interfaces(self):
        return {iface: variants(p) for iface, p in self.props.items()}

    def get(self, _conn, _sender, _path, iface, name):
        return GLib.Variant(TYPES[name], self.props[iface][name])

    def set(self, _conn, _sender, _path, iface, name, value):
        log.append(["ag", f"Set{name}", value.unpack()])
        if "SetRejectSCO" not in failing:
            self.props[iface][name] = value.unpack()     # telephony.c sends no PropertiesChanged for it
        return True

    def states(self):
        return [c["State"] for c in self.calls.values()]

    def method(self, _conn, _sender, _path, iface, name, params, inv):
        if name == "GetManagedObjects":
            return inv.return_value(GLib.Variant("(a{oa{sa{sv}}})", (
                {path: {CALL: variants(props)} for path, props in self.calls.items()},)))
        args = list(params.unpack())
        log.append(["ag", name, *args])
        if self.held(name, inv):
            return
        states = self.states()
        problem = {"SwapCalls": "held" not in states, "SendTones": "active" not in states,
                   "HoldAndAnswer": "active" not in states or "waiting" not in states,
                   "Activate": self.props[TRANSPORT]["State"] != "idle"}.get(name)
        if problem:
            return inv.return_dbus_error(ERROR + "InvalidState", "The current state does not allow this method call")
        inv.return_value(None)
        if name == "SwapCalls":
            swap = {"active": "held", "held": "active"}
            if "waiting" in states:                      # AT+CHLD=2 takes the waiting call first
                swap = {"active": "held", "waiting": "active"}
            self.move(swap)
        elif name == "HoldAndAnswer":
            self.move({"active": "held", "waiting": "active"})
        elif name == "Dial":
            self.move({"active": "held"})
            self.add({"State": "dialing", "LineIdentification": args[0]})
        elif name == "Activate":
            self.sound("active")

    def held(self, name, inv):
        if name in held_back:
            waiting.append(inv)
            return True
        if name in failing:
            inv.return_dbus_error(*failing[name])
            return True
        return False

    def call_method(self, _conn, _sender, path, _iface, name, _params, inv):
        n = path.rpartition("call")[2]
        log.append([f"call{n}", name])
        if self.held(name, inv):
            return
        state = self.calls[path]["State"]
        if name == "Answer":
            if state != "incoming":
                return inv.return_dbus_error(ERROR + "InvalidState", "The current state does not allow this method call")
            inv.return_value(None)
            self.change(path, {"State": "active"})
        else:
            inv.return_value(None)
            if state in ("active", "dialing", "alerting", "incoming") and "held" in self.states():   # AT+CHLD=1
                self.end(path)
                self.move({"waiting": "active"} if "waiting" in self.states() else {"held": "active"})
            else:
                self.end(path)

    def move(self, moves):
        for path, props in list(self.calls.items()):
            if props["State"] in moves:
                self.change(path, {"State": moves[props["State"]]})

    def add(self, props):
        n = max((int(p.rpartition("call")[2]) for p in self.calls), default=0) + 1   # find_free_object_id
        path = f"{self.path}/call{n}"
        self.calls[path] = {"LineIdentification": "", "IncomingLine": "", "Name": "", "Multiparty": False, **props}
        self.ids[path] = self.bus.register(path, CALL_XML, self.call_method,
                                           lambda _c, _s, p, _i, name: GLib.Variant(TYPES[name], self.calls[p][name]))
        args = variants(self.calls[path])
        self.bus.emit(self.path, OBJECTS, "InterfacesAdded", GLib.Variant("(oa{sa{sv}})", (path, {CALL: args})))
        self.bus.emit(self.path, OFONO_CALLS, "CallAdded", GLib.Variant("(oa{sv})", (path, args)))
        return n

    def change(self, path, props):
        self.calls[path].update(props)
        self.bus.emit(path, PROPS, "PropertiesChanged", GLib.Variant("(sa{sv}as)", (CALL, variants(props), [])))
        for key, value in variants(props).items():
            self.bus.emit(path, OFONO_CALL, "PropertyChanged", GLib.Variant("(sv)", (key, value)))

    def end(self, path):
        self.change(path, {"State": "disconnected"})
        self.drop(path)

    def drop(self, path):
        del self.calls[path]
        self.bus.emit(self.path, OBJECTS, "InterfacesRemoved", GLib.Variant("(oas)", (path, [CALL])))
        self.bus.emit(self.path, OFONO_CALLS, "CallRemoved", GLib.Variant("(o)", (path,)))
        self.unregister(path)

    def unregister(self, path):
        for i in self.ids.pop(path):
            self.bus.conn.unregister_object(i)

    def sound(self, state):
        self.props[TRANSPORT]["State"] = state
        self.bus.emit(self.path, PROPS, "PropertiesChanged",
                      GLib.Variant("(sa{sv}as)", (TRANSPORT, variants({"State": state}), [])))

    def gone(self):
        for path in list(self.calls):
            self.drop(path)
        self.bus.emit(ROOT, OBJECTS, "InterfacesRemoved", GLib.Variant("(oas)", (self.path, [AG, TRANSPORT])))
        self.unregister(self.path)


class Service:
    """WirePlumber: a connection of its own, so its unique name goes away with it."""

    def __init__(self):
        self.bus = Bus()
        self.phones = {}
        self.bus.register(ROOT, f"<node>{OBJECTS_XML}</node>", self.method)
        self.bus.own("org.pipewire.Telephony")

    def method(self, _conn, _sender, _path, _iface, name, _params, inv):
        if scripted.get(name):
            return inv.return_dbus_error(*scripted[name].pop(0))
        if name in held_back:
            return waiting.append(inv)
        if name in failing:
            return inv.return_dbus_error(*failing[name])
        inv.return_value(GLib.Variant("(a{oa{sa{sv}}})", ({p.path: p.interfaces() for p in self.phones.values()},)))

    def connect(self, address):
        n = max(self.phones, default=0) + 1
        phone = self.phones[n] = Phone(self, n, address)
        self.bus.emit(ROOT, OBJECTS, "InterfacesAdded", GLib.Variant("(oa{sa{sv}})", (phone.path, phone.interfaces())))
        return n

    def disconnect(self, n):
        self.phones.pop(n).gone()

    def stop(self):
        self.bus.conn.close_sync(None)


class Bluez:
    """`names`: phones that only answer for their name. device() makes and changes the ones that are listed."""

    def __init__(self, powered=True, names=None):
        self.alias = "omarchy"
        self.devices = {}                    # path -> properties
        self.on_connect = None               # what the phone does when ConnectProfile reached it
        self.bus = Bus()
        self.powered = powered
        self.names = names or {}
        self.bus.register("/", BLUEZ_XML, self.method)
        self.bus.register("/org/bluez/hci0", ADAPTER_XML, None, lambda *_: GLib.Variant("b", self.powered))
        for address in self.names:
            self.register(self.path(address))
        self.bus.own("org.bluez")

    @staticmethod
    def path(address):
        return "/org/bluez/hci0/dev_" + address.replace(":", "_")

    def register(self, path):
        address = path[-17:].replace("_", ":")
        self.bus.register(path, DEVICE_XML, self.connect, lambda *_: GLib.Variant(
            "s", self.devices[path]["Alias"] if path in self.devices else self.names[address]))

    def method(self, _conn, _sender, _path, _iface, _name, _params, inv):
        objects = {path: {DEVICE: variants(props)} for path, props in self.devices.items()}
        objects["/org/bluez/hci0"] = {ADAPTER: variants({"Powered": self.powered, "Alias": self.alias})}
        inv.return_value(GLib.Variant("(a{oa{sa{sv}}})", (objects,)))

    def changed(self, path, iface, props):
        self.bus.emit(path, PROPS, "PropertiesChanged", GLib.Variant("(sa{sv}as)", (iface, variants(props), [])))

    def power(self, on):
        self.powered = on
        self.changed("/org/bluez/hci0", ADAPTER, {"Powered": on})

    def rename(self, name):
        self.alias = name
        self.changed("/org/bluez/hci0", ADAPTER, {"Alias": name})

    def device(self, address, props):
        path = self.path(address)
        if path in self.devices:
            self.devices[path].update(props)
            return self.changed(path, DEVICE, props)
        self.devices[path] = {"Address": address, "Alias": "", "Paired": False, "Connected": False, **props}
        if address not in self.names:
            self.register(path)
        self.bus.emit("/", OBJECTS, "InterfacesAdded", GLib.Variant("(oa{sa{sv}})", (
            path, {DEVICE: variants(self.devices[path])})))

    def forget(self, address):
        del self.devices[self.path(address)]
        self.bus.emit("/", OBJECTS, "InterfacesRemoved", GLib.Variant("(oas)", (self.path(address), [DEVICE])))

    def connect(self, _conn, _sender, path, _iface, name, params, inv):
        address = path[-17:].replace("_", ":")
        log.append(["bluetooth", name, address, *params.unpack()])
        if scripted.get(name):
            return inv.return_dbus_error(*scripted[name].pop(0))
        if name in busy and any(w.get_method_name() == name and w.get_object_path() == path for w in waiting):
            return inv.return_dbus_error("org.bluez.Error.InProgress", "br-connection-busy")
        if name in held_back:
            return waiting.append(inv)
        if name in failing:
            return inv.return_dbus_error(*failing[name])
        self.device(address, {"Connected": True})
        inv.return_value(None)
        self.on_connect(address)


def notify(_conn, _sender, _path, _iface, _name, params, inv):
    app, _id, _icon, title, body, _actions, hints, _timeout = params.unpack()
    log.append(["notify", app, title, body, bool(hints.get("transient"))])
    inv.return_value(GLib.Variant("(u)", (1,)))


class Control:
    """One stdin line {"op": name, ...args} -> one stdout line."""

    def __init__(self):
        self.service = self.bluez = None
        desktop = self.desktop = Bus()
        desktop.register("/org/freedesktop/Notifications", NOTIFY_XML, notify)
        desktop.own("org.freedesktop.Notifications")

    def run(self, op, args):
        return getattr(self, "op_" + op)(**args)

    def phone(self, ag):
        return self.service.phones[ag]

    def op_service(self, on=True):
        if self.service:
            self.service.stop()
        self.service = Service() if on else None

    def op_bluez(self, powered=True, names=None):
        self.bluez = Bluez(powered, names)
        self.bluez.on_connect = self.op_connect

    def op_device(self, address="AA:BB:CC:DD:EE:FF", **props):
        """A device as BlueZ announces it, or a change of one."""
        self.bluez.device(address, props)

    def op_forget(self, address="AA:BB:CC:DD:EE:FF"):
        self.bluez.forget(address)

    def op_rename(self, name):
        self.bluez.rename(name)

    def op_power(self, on):
        self.bluez.power(on)

    def op_connect(self, address="AA:BB:CC:DD:EE:FF"):
        return self.service.connect(address)

    def op_disconnect(self, ag=1):
        self.service.disconnect(ag)

    def op_call(self, ag=1, **props):
        return self.phone(ag).add(props)

    def op_change(self, call, ag=1, **props):
        phone = self.phone(ag)
        phone.change(f"{phone.path}/call{call}", props)

    def op_end(self, call, ag=1, quietly=False):
        phone = self.phone(ag)
        (phone.drop if quietly else phone.end)(f"{phone.path}/call{call}")

    def op_sound(self, state, ag=1):
        self.phone(ag).sound(state)

    def op_sco(self, ag=1):
        return self.phone(ag).props[TRANSPORT]["RejectSCO"]

    def op_hang(self, methods):
        held_back.clear()
        held_back.update(methods)

    def op_busy(self, methods):
        """Of these held-back methods only the first call for an object waits: later ones are told InProgress while it does."""
        busy.clear()
        busy.update(methods)

    def op_appears(self, on):
        """Off: a phone that ConnectProfile connected only shows up for calls with `connect`."""
        self.bluez.on_connect = self.op_connect if on else lambda _address: None

    def op_held(self):
        """How many calls wait for an answer."""
        return len(waiting)

    def op_release(self, error):
        """Answer every call that waits with [error name, text]."""
        for inv in waiting:
            inv.return_dbus_error(*error)
        waiting.clear()

    def op_together(self, ops):
        """Several ops in one go, [{"op": name, ...args}, ...], and their results: what BlueZ and PipeWire say in the same
        moment. Nothing of the test's own time lies between them, however slow the computer is."""
        return [self.run(op.pop("op"), op) for op in ops]

    def op_script(self, method, errors):
        """The next calls of `method` fail with these [error name, text], one each."""
        scripted[method] = list(errors)

    def op_fail(self, methods):
        failing.clear()
        failing.update(methods)

    def op_log(self):
        out = list(log)
        log.clear()
        return out

    def op_burst(self, n, ag=1):
        """n calls that ring, get their number late, are answered and end, one after the other."""
        phone = self.phone(ag)
        for i in range(n):
            path = f"{phone.path}/call{phone.add({'State': 'incoming'})}"
            phone.change(path, {"LineIdentification": f"+447700900{i % 1000:03d}"})
            phone.change(path, {"State": "active"})
            phone.end(path)


def main():
    control = Control()
    loop = GLib.MainLoop()
    numbers = itertools.count(1)

    def line(_channel, _condition):
        text = sys.stdin.readline()
        if not text:
            loop.quit()
            return False
        msg = json.loads(text)
        try:
            answer = {"n": next(numbers), "result": control.run(msg.pop("op"), msg)}
            if control.service:
                control.service.bus.conn.flush_sync(None)
        except Exception as exc:
            answer = {"error": repr(exc)}
        print(json.dumps(answer), flush=True)
        return True
    GLib.io_add_watch(GLib.IOChannel.unix_new(0), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, line)
    print("ready", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
