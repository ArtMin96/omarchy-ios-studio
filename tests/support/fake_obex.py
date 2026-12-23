"""BlueZ's obexd as a client of an iPhone's phonebook (PBAP), on a private D-Bus.

Runs under the system Python (PyGObject) and takes one JSON command per line on stdin, answering each with one line. The
objects, signals, error names and texts, and the order they come in, are those of BlueZ 5.88 (obexd/client/{manager,
session,transfer,pbap}.c, gdbus/object.c). Written from their behavior; no code of theirs.

    {"op": "set", "connect": …, "select": …, "transfer": …, "file": path}    what the iPhone does from now on
        "lists": {"ich": path}, "lists transfer": …                          the same for the calls; none without a file
        "shares": false                                                      Sync Contacts is off: every list has 0 entries
    {"op": "log"}         what happened so far: ["session", args], ["pull", list, filters, mode of the file], ["closed", …]
    {"op": "sessions"}    how many are open
    {"op": "held"}        how many calls wait for an answer that never comes ("hang" of connect or select), so far
    {"op": "go"}          a "wait" transfer goes on and completes
    {"op": "leave"} / {"op": "come"}      obexd ends, or starts

A session without "Channel" goes over L2CAP. The real one can crash when such a session ends; this one always does.
"""
import json
import os
import stat
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

NAME, ERROR = "org.bluez.obex", "org.bluez.obex.Error"
CLIENT, SESSION, PHONEBOOK, TRANSFER = (f"org.bluez.obex.{n}1" for n in ("Client", "Session", "PhonebookAccess", "Transfer"))
OBJECTS, PROPS = "org.freedesktop.DBus.ObjectManager", "org.freedesktop.DBus.Properties"

CLIENT_XML = f"""<node><interface name='{CLIENT}'>
  <method name='CreateSession'><arg name='destination' direction='in' type='s'/><arg name='args' direction='in' type='a{{sv}}'/>
    <arg name='session' direction='out' type='o'/></method>
  <method name='RemoveSession'><arg name='session' direction='in' type='o'/></method></interface></node>"""
SESSION_XML = f"""<node><interface name='{SESSION}'><property name='Destination' type='s' access='read'/></interface>
<interface name='{PHONEBOOK}'>
  <method name='Select'><arg name='location' direction='in' type='s'/><arg name='phonebook' direction='in' type='s'/></method>
  <method name='GetSize'><arg name='size' direction='out' type='q'/></method>
  <method name='PullAll'><arg name='targetfile' direction='in' type='s'/><arg name='filters' direction='in' type='a{{sv}}'/>
    <arg name='transfer' direction='out' type='o'/><arg name='properties' direction='out' type='a{{sv}}'/></method>
</interface></node>"""
TRANSFER_XML = f"""<node><interface name='{TRANSFER}'><method name='Cancel'/>
  <property name='Status' type='s' access='read'/></interface></node>"""

FILTERS = {"Format": "s", "Order": "s", "Offset": "q", "MaxCount": "q", "Fields": "as"}
plan = {"connect": "ok", "select": "ok", "transfer": "ok", "file": "", "lists": {}, "lists transfer": "ok", "shares": True}
log, sessions, held = [], {}, []


class Bus:
    def __init__(self):
        self.conn = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None),
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        self.conn.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", None, None,
                                   Gio.DBusSignalFlags.NONE, self.owner_changed)
        self.register("/org/bluez/obex", CLIENT_XML, self.client)

    def owner_changed(self, _conn, _sender, _path, _iface, _signal, params):
        name, _old, new = params.unpack()
        if not new:
            for session in [s for s in sessions.values() if s.owner == name]:
                session.shutdown("owner left")

    def register(self, path, xml, method, get=None):
        return [self.conn.register_object(path, iface, method, get, None) for iface in Gio.DBusNodeInfo.new_for_xml(xml).interfaces]

    def name(self, method, args):
        self.conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method, args, None,
                            Gio.DBusCallFlags.NONE, -1, None)

    def own(self):
        self.name("RequestName", GLib.Variant("(su)", (NAME, 4)))

    def client(self, _conn, sender, _path, _iface, method, params, inv):
        if method == "RemoveSession":
            session = sessions.get(params.unpack()[0])
            if session is None or session.owner != sender:
                return inv.return_dbus_error(f"{ERROR}.NotAuthorized", "Not Authorized")
            session.shutdown("removed")
            return inv.return_value(None)
        address, args = params.unpack()
        log.append(["session", address, args])
        how = plan["connect"]
        if how == "hang":
            held.append(inv)
        elif how == "forbidden":
            inv.return_dbus_error(f"{ERROR}.Failed", "OBEX Connect failed with 0x43")
        elif how == "away":
            inv.return_dbus_error(f"{ERROR}.Failed", "Host is down (112)")
        else:
            session = Session(self, sender, args.get("Channel"))
            inv.return_value(GLib.Variant("(o)", (session.path,)))


class Session:
    count = 0

    def __init__(self, bus, owner, channel):
        self.bus, self.owner, self.channel = bus, owner, channel
        self.path = f"/org/bluez/obex/client/session{Session.count}"
        Session.count += 1
        self.selected = None
        self.transfer = None
        self.ids = bus.register(self.path, SESSION_XML, self.method, lambda *_: GLib.Variant("s", "AA:BB:CC:DD:EE:FF"))
        sessions[self.path] = self

    def method(self, _conn, _sender, _path, _iface, method, params, inv):
        if method == "Select":
            how = plan["select"]
            if how == "hang":
                held.append(inv)
            elif how == "forbidden":
                inv.return_dbus_error(f"{ERROR}.Failed", "Forbidden")
            else:
                where, listing = params.unpack()
                if where != "int" or listing not in ("pb", "ich", "och", "mch", "cch"):
                    return inv.return_dbus_error(f"{ERROR}.InvalidArguments", "")
                if listing != "pb" and plan["lists transfer"] == "forbidden":
                    return inv.return_dbus_error(f"{ERROR}.Failed", "Forbidden")
                self.selected = listing
                inv.return_value(None)
            return
        if not self.selected:
            return inv.return_dbus_error(f"{ERROR}.Forbidden", "Call Select first of all")
        if method == "GetSize":
            size = data(self.selected).count(b"BEGIN:VCARD") + (self.selected == "pb")      # the owner's card
            log.append(["size", self.selected])
            return inv.return_value(GLib.Variant("(q)", (min(size, 0xFFFF) if plan["shares"] else 0,)))
        path, filters = params.unpack()
        given = params.get_child_value(1)
        for i in range(given.n_children()):
            entry = given.get_child_value(i)
            key, kind = entry.get_child_value(0).get_string(), entry.get_child_value(1).get_variant().get_type_string()
            if FILTERS.get(key, kind) != kind:
                return inv.return_dbus_error(f"{ERROR}.InvalidArguments", "")
        folder = os.path.dirname(path)
        try:
            modes = [stat.S_IMODE(os.stat(p).st_mode) if os.path.exists(p) else None for p in (path, folder)]
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        except OSError:
            log.append(["pull failed", filters])
            return inv.return_dbus_error(f"{ERROR}.Failed", "Unable to open file")
        log.append(["pull", self.selected, filters, *modes])
        self.transfer = Transfer(self, path, fd, inv)

    def shutdown(self, why):
        """obc_session_shutdown: the transfer goes without a last status, then the session."""
        if sessions.pop(self.path, None) is None:
            return
        if self.transfer:
            self.transfer.gone()
        for i in self.ids:
            self.bus.conn.unregister_object(i)
        removed(self.bus, self.path, [SESSION, PHONEBOOK, PROPS])
        log.append(["closed", why])
        if not self.channel:
            log.append(["crashed"])
            self.bus.name("ReleaseName", GLib.Variant("(s)", (NAME,)))


def data(listing):
    source = plan["file"] if listing == "pb" else plan["lists"].get(listing)
    if not source:
        return b""
    with open(source, "rb") as f:
        return f.read()


def removed(bus, path, ifaces):
    bus.conn.emit_signal(None, "/", OBJECTS, "InterfacesRemoved", GLib.Variant("(oas)", (path, ifaces)))


class Transfer:
    count = 0

    def __init__(self, session, path, fd, inv):
        self.session, self.file, self.fd = session, path, fd
        self.path = f"{session.path}/transfer{Transfer.count}"
        Transfer.count += 1
        self.state, self.timer = "queued", 0
        self.ids = session.bus.register(self.path, TRANSFER_XML, None, lambda *_: GLib.Variant("s", self.state))
        self.how = plan["transfer" if session.selected == "pb" else "lists transfer"]
        self.data = data(session.selected)
        if self.how == "early":
            self.start()
        props = {"Status": GLib.Variant("s", "queued"), "Name": GLib.Variant("s", "telecom/pb.vcf"),
                 "Filename": GLib.Variant("s", path), "Session": GLib.Variant("o", session.path), "Size": GLib.Variant("t", 0)}
        inv.return_value(GLib.Variant("(oa{sv})", (self.path, props)))
        if self.how != "early":
            self.timer = GLib.timeout_add(10, self.start)

    def start(self):
        self.timer = 0
        half = len(self.data) // 2
        if self.how in ("ok", "early"):
            self.write(self.data)
            self.end("complete")
        elif self.how == "error":
            self.write(self.data[:half])
            self.end("error")
        elif self.how == "disconnect":
            self.write(self.data[:half])
            self.session.shutdown("disconnected")
        elif self.how in ("stall", "wait"):
            self.write(self.data[:half])
            self.status("active")
        elif self.how == "endless":
            self.write(self.data)
            self.status("active")
            self.timer = GLib.timeout_add(5, self.more)
        return False                 # "hang": the iPhone never answers

    def more(self):
        """Far over every limit of the listener, but not until a slow disk is full (it held up a CI machine for minutes)."""
        self.write(self.data)
        if os.fstat(self.fd).st_size < 128 << 20:
            return True
        self.timer = 0
        return False

    def go(self):
        self.write(self.data[len(self.data) // 2:])
        self.end("complete")

    def write(self, data):
        while data:
            data = data[os.write(self.fd, data):]

    def status(self, state):
        self.state = state
        self.session.bus.conn.emit_signal(None, self.path, PROPS, "PropertiesChanged", GLib.Variant(
            "(sa{sv}as)", (TRANSFER, {"Status": GLib.Variant("s", state)}, [])))

    def end(self, state):
        self.status(state)
        self.gone()

    def gone(self):
        """obc_transfer_unregister: the object goes, and the file with it unless it is whole."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        for i in self.ids:
            self.session.bus.conn.unregister_object(i)
        removed(self.session.bus, self.path, [TRANSFER, PROPS])
        if self.state != "complete":
            try:
                os.remove(self.file)
            except OSError:
                log.append(["remove failed"])
        os.close(self.fd)
        self.session.transfer = None


def command(bus, msg):
    op = msg.pop("op")
    if op == "set":
        plan.update(msg)
    elif op == "log":
        return log
    elif op == "sessions":
        return len(sessions)
    elif op == "held":
        return len(held)
    elif op == "go":
        next(s.transfer for s in sessions.values() if s.transfer).go()
    elif op == "come":
        bus.own()
    elif op == "leave":
        bus.name("ReleaseName", GLib.Variant("(s)", (NAME,)))
    else:
        raise ValueError(op)
    return None


def main():
    bus = Bus()
    bus.own()
    loop = GLib.MainLoop()

    def on_line(_channel, _condition):
        line = sys.stdin.readline()
        if not line:
            loop.quit()
            return False
        try:
            answer = {"result": command(bus, json.loads(line))}
        except Exception as exc:
            answer = {"error": repr(exc)}
        print(json.dumps(answer), flush=True)
        return True
    GLib.io_add_watch(GLib.IOChannel.unix_new(0), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, on_line)
    print("ready", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
