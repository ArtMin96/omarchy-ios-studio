"""The iPhone over D-Bus: PipeWire's org.pipewire.Telephony (session bus) has the calls, BlueZ (system bus) the phone's
name, whether Bluetooth is on and which iPhones are paired (bluetooth.py). The only module that imports gi (PyGObject); only
the listener process loads it.

GLib runs in a thread of its own that sleeps until D-Bus has something, and hands every signal and reply to the asyncio
loop in the order it came in. That order matters: a list of calls is only right until the signal that came after it.

What PipeWire 1.6 does (spa/plugins/bluez5/telephony.c, backend-native.c):

- /org/pipewire/Telephony announces phones (ObjectManager), each phone .../agN its calls .../agN/callM, and the calls'
  changes come as PropertiesChanged. The next phone or call takes the lowest free path again.
- With an iPhone every change makes PipeWire ask for the list of calls (AT+CLCC); a call that isn't in it any more gets
  the state `disconnected` and its object goes away right after.
- LineIdentification can be empty first and come later. It stays empty when the caller hides the number: PipeWire
  documents the value "withheld" but 1.6 never sends it.
- RejectSCO is only looked at when the iPhone opens the sound link, so it changes nothing for sound that is already
  here. Setting it sends no PropertiesChanged. It belongs to the connection: a phone that reconnects starts without it.
- Activate asks the iPhone to open the sound link (InvalidState when it is open).
- State is `pending` while the sound link is being opened, and nothing can be heard then. An iPhone sends its ring tone
  over the link, and at the answer it goes active, idle (50 ms), pending, active, in about 0.3 s: a new link and a new stream.

Connecting for calls: PipeWire 1.6 (bluez5-dbus.c, reconnect_device_profiles) only connects the profiles of WirePlumber's
`bluez5.auto-connect` by itself, none by default and A2DP in Omarchy, and BlueZ 5.88 leaves hands-free to the phone. So a
computer that reconnects can end up connected without calls. Device1.Connect isn't the way out: with a phone that also
does Bluetooth LE and has any profile connected, BlueZ takes it for a request about LE and answers at once (device.c,
dev_connect). ConnectProfile names the profile, and it connects the phone as well when it isn't.

BlueZ answers InProgress to a ConnectProfile while anything is being connected for that device (device.c,
connect_profiles), and sends no signal when that other attempt fails. So there is one attempt of ours per iPhone at a
time, shared by everyone who wants it (Attempt), and it asks again while BlueZ is busy with somebody else's. BlueZ
answers when the profile is connected; PipeWire shows the phone a moment later, and only then is the attempt over.
"""
from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import threading
from dataclasses import dataclass
from typing import Any, Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from iosstudio.calls import protocol  # noqa: E402
from iosstudio.calls.bluetooth import ADAPTER, CONNECTED, DEVICE, Bluetooth, wanted  # noqa: E402
from iosstudio.calls.bluetooth import READY as CONNECTED_FOR_CALLS  # noqa: E402
from iosstudio.calls.model import NO_BLUETOOTH, NO_TELEPHONY, READY, Call, Phone, State  # noqa: E402
from iosstudio.calls.protocol import Refused  # noqa: E402

log = logging.getLogger("calls")

TELEPHONY = "org.pipewire.Telephony"
MANAGER_PATH = "/org/pipewire/Telephony"
PHONE_IFACE = "org.pipewire.Telephony.AudioGateway1"
SOUND_IFACE = "org.pipewire.Telephony.AudioGatewayTransport1"
CALL_IFACE = "org.pipewire.Telephony.Call1"
OBJECTS_IFACE = "org.freedesktop.DBus.ObjectManager"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
BLUEZ = "org.bluez"
HANDSFREE = "0000111f-0000-1000-8000-00805f9b34fb"      # the phone's side of it, the "audio gateway"
SWITCHING = 1.5             # seconds; the gap at the answer took 0.3 with an iPhone
CONNECT_TIMEOUT = 30.0      # BlueZ gives up paging a phone that isn't there after 5 to 10
COMMAND_TIMEOUT = protocol.PHONE_TIMEOUT    # for a command to the iPhone; a name of its own, so a test can shorten only that
# How long an iPhone that is connected has to open hands-free itself. It normally does. PipeWire starts its own profiles
# after 2 s, and BlueZ refuses a second request while one runs, so not before those. A choice, not a measured limit.
GRACE = 5.0
BUSY = "org.bluez.Error.InProgress"     # somebody connects the phone right now: we, PipeWire or a Bluetooth panel
AGAIN = 1.0                 # seconds until BlueZ is asked again after it said that, for CONNECT_TIMEOUT at most
# The list of phones can fail while the session is busy right after login. It is asked for again after 1, 5 and 25 s,
# then not until the sound service starts again: a phone that connects later announces itself.
RELIST, RELISTS = 1.0, 3
ERROR = "org.pipewire.Telephony.Error."
GONE = "org.freedesktop.DBus.Error.NameHasNoOwner"
BLUETOOTH_OFF = "Bluetooth is off."
NO_SOUND_SERVICE = "This computer's sound service isn't running, so it can't take calls right now."

Reply = Callable[[Any, "Failure | None"], None]

_CME = {   # telephony.c's fixed texts for the iPhone's own reasons
    "no network service": "Your iPhone has no signal.",
    "network Timeout": "The mobile network didn't answer.",
    "network not allowed - Emergency calls only": "Your iPhone can only make emergency calls right now.",
    "SIM not inserted": "There's no SIM in your iPhone.",
    "SIM PIN required": "Your iPhone's SIM is locked. Enter its PIN on the iPhone.",
}


class Failure(Exception):
    """A D-Bus call that failed: the error's name (or "timeout"), and its text only when it is one of telephony.c's."""

    def __init__(self, name: str, reason: str = ""):
        super().__init__(name)
        self.name = name
        self.reason = reason

    @classmethod
    def of(cls, error: GLib.Error) -> Failure:
        if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT):
            return cls("timeout")
        name = Gio.DBusError.get_remote_error(error) or "unknown"
        if name.endswith((".NoReply", ".Timeout", ".TimedOut")):
            return cls("timeout")
        return cls(name, next((said for text, said in _CME.items() if error.message.endswith(text)), ""))

    def refused(self) -> Refused:
        name = self.name
        if name == "timeout":
            return Refused("timeout", "Your iPhone didn't answer. Try again, or use the iPhone.")
        if name == ERROR + "InvalidState":
            return Refused("call-changed", "The call changed in the meantime. Try again.")
        if name == ERROR + "InvalidFormat":
            return Refused("bad-args", "Your iPhone can't take that number.")
        if name.endswith((".UnknownObject", ".UnknownMethod")):
            return Refused("call-gone", "The call has already ended.")
        if name.endswith((".ServiceUnknown", ".NameHasNoOwner", ".Disconnected")):
            return Refused("no-phone", "Your iPhone isn't connected over Bluetooth any more.")
        if name == ERROR + "NotSupported":
            return Refused("failed", "Your iPhone doesn't allow this over Bluetooth.")
        if name == ERROR + "InProgress":
            return Refused("failed", "Your iPhone is still busy with the last step. Try again in a moment.")
        return Refused("failed", self.reason or "Your iPhone refused. Try again, or use the iPhone.")


@dataclass
class Attempt:
    """One try to connect an iPhone for calls, until it is there for calls, BlueZ says no, or `until`. Everyone who asks
    while it runs gets its answer."""
    until: float                                 # the loop's time
    replies: list[Reply]
    timer: asyncio.TimerHandle | None = None     # BlueZ was busy: when it is asked again. It said yes: when the wait is over


class Bus:
    """One D-Bus connection used from the asyncio loop."""

    def __init__(self, kind: Gio.BusType, post: Callable[..., None]):
        self.conn = Gio.bus_get_sync(kind, None)
        self.conn.set_exit_on_close(False)
        self.post = post

    def request(self, dest: str, path: str, iface: str, method: str, args: GLib.Variant | None, reply: Reply,
                timeout: float = protocol.PHONE_TIMEOUT, autostart: bool = False) -> None:
        def done(conn, result):       # GLib's thread
            try:
                value, error = conn.call_finish(result).unpack(), None
            except GLib.Error as exc:
                value, error = None, Failure.of(exc)
            self.post(reply, value, error)
        flags = Gio.DBusCallFlags.NONE if autostart else Gio.DBusCallFlags.NO_AUTO_START
        self.conn.call(dest, path, iface, method, args, None, flags, int(timeout * 1000), None, done)

    async def call(self, *args, **kwargs) -> Any:
        future = asyncio.get_running_loop().create_future()

        def reply(value, error):
            if future.done():
                return
            if error:
                future.set_exception(error)
            else:
                future.set_result(value)
        self.request(*args, reply, **kwargs)
        return await future

    def subscribe(self, sender: str, iface: str, signal: str | None, arg0: str | None, handler: Callable,
                  wanted: Callable[[GLib.Variant], bool] | None = None) -> int:
        """`wanted` looks at a signal in GLib's thread: one that it turns down never wakes the loop."""
        def on_signal(_conn, _sender, path, _iface, name, params):   # GLib's thread
            if wanted is None or wanted(params):
                self.post(handler, sender, path, name, params.unpack())
        return self.conn.signal_subscribe(sender, iface, signal, None, arg0, Gio.DBusSignalFlags.NONE, on_signal)

    def watch(self, name: str, handler: Callable[[str | None], None]) -> int:
        return Gio.bus_watch_name_on_connection(
            self.conn, name, Gio.BusNameWatcherFlags.NONE,
            lambda _conn, _name, owner: self.post(handler, owner), lambda _conn, _name: self.post(handler, None))


class Telephony:
    """Keeps `state` equal to what PipeWire has and carries out commands. `changed()` after every change,
    `audio_changed(phone)` when a call's sound came here or left, `lost()` when the session bus is gone."""

    def __init__(self, state: State, changed: Callable[[], None], audio_changed: Callable[[Phone], None],
                 lost: Callable[[], None]):
        self.state = state
        self.changed, self.audio_changed, self.lost = changed, audio_changed, lost
        self.owner = ""                       # the telephony service's unique name
        self.bluez: str | None = None
        self.bluetooth = Bluetooth()
        # iPhones that are connected: when hands-free is tried, or None when it was
        self._helped: dict[str, asyncio.TimerHandle | None] = {}
        self._attempts: dict[str, Attempt] = {}              # by the iPhone's path at BlueZ
        self._listed = False                  # the telephony service said which phones it has
        self._relist: asyncio.TimerHandle | None = None
        self._switching: dict[str, asyncio.TimerHandle] = {}
        self._bluetooth_was: tuple = ()
        self._arrived = asyncio.Event()       # a phone is connected for calls
        self.session: Bus | None = None
        self.system: Bus | None = None
        self._subs: list[int] = []
        self._bluez_subs: list[int] = []
        self._syncing: set[str] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop = False

    # ---------------------------------------------------------------- start and stop

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.session = Bus(Gio.BusType.SESSION, self._post)
        self.session.conn.connect("closed", lambda *_: self._post(self.lost))
        self.session.watch(TELEPHONY, self._service)
        try:
            self.system = Bus(Gio.BusType.SYSTEM, self._post)
            self.system.watch(BLUEZ, self._bluez)
        except GLib.Error:
            self.bluetooth.clear(known=True)
        self._thread = threading.Thread(target=self._glib, name="glib", daemon=True)
        self._thread.start()

    def _glib(self) -> None:
        context = GLib.MainContext.default()
        while not self._stop:
            context.iteration(True)

    def _post(self, fn: Callable, *args) -> None:
        with contextlib.suppress(RuntimeError):       # the loop has already closed
            self._loop.call_soon_threadsafe(fn, *args)

    async def stop(self) -> None:
        self._stop = True
        attempts = (attempt.timer for attempt in self._attempts.values())
        for timer in filter(None, (*self._helped.values(), *self._switching.values(), self._relist, *attempts)):
            timer.cancel()
        GLib.MainContext.default().wakeup()
        if self._thread:
            self._thread.join(1)            # it ends at once; the limit is for a D-Bus library that hangs

    # ---------------------------------------------------------------- the telephony service

    def _service(self, owner: str | None) -> None:
        for sub in self._subs:
            self.session.conn.signal_unsubscribe(sub)
        self._subs = []
        self._syncing.clear()
        self.owner = self.state.source = owner or ""
        gone = list(self.state.phones.values())
        self.state.clear()
        for phone in gone:
            self._silent(phone)
        for timer in filter(None, (*self._helped.values(), self._relist)):
            timer.cancel()
        self._helped.clear()                    # it ended the calls' connections: another chance for each
        for path in list(self._attempts):       # and nothing is left to wait for
            self._end_attempt(path, Failure(GONE))
        self._listed, self._relist = False, None
        if owner:
            self._subs = [self.session.subscribe(owner, OBJECTS_IFACE, None, None, self._objects_signal),
                          self.session.subscribe(owner, PROPS_IFACE, "PropertiesChanged", None, self._props_signal)]
            self._list_phones(owner, 0)
        self._update_service()

    def _update_service(self) -> None:
        if not self.owner:
            self.state.service = NO_TELEPHONY
        elif self.bluetooth.known and not self.bluetooth.on and not self.state.phones:
            self.state.service = NO_BLUETOOTH
        elif not self._listed and not self.state.phones:      # an iPhone may be connected for calls: nobody knows yet
            self.state.service = NO_TELEPHONY
        else:
            self.state.service = READY
        self.state.computer = self.bluetooth.computer
        self._update_iphone()
        self.changed()

    def _update_iphone(self) -> None:
        phone = next(iter(self.state.phones.values()), None)
        if phone:
            self._arrived.set()
            self.state.iphone, self.state.iphone_name = CONNECTED_FOR_CALLS, phone.name
        else:
            self._arrived.clear()
            self.state.iphone, path = self.bluetooth.nearest()
            self.state.iphone_name = self.bluetooth.name(path)
        self._help()
        for path in [path for path in self._attempts if self._for_calls(path)]:
            self._end_attempt(path, None)
        self._update_connecting()

    def _update_connecting(self) -> None:
        """Whether we are connecting the iPhone that `iphone` is about for calls, or will in a moment."""
        path = "" if self.state.phones else self.bluetooth.nearest()[1]
        connecting = bool(path) and (self._helped.get(path) is not None or path in self._attempts)
        if connecting is not self.state.connecting:
            self.state.connecting = connecting
            self.changed()

    def _help(self) -> None:
        """Once per connection: connect an iPhone for calls that only connected for other things."""
        there = self.bluetooth.iphones(connected=True)
        for path in self._helped.keys() - set(there):
            if timer := self._helped.pop(path):
                timer.cancel()
        for path in there if self.owner else ():
            if path not in self._helped:
                self._helped[path] = self._loop.call_later(GRACE, self._connect_for_calls, path)

    def _connect_for_calls(self, path: str) -> None:
        self._helped[path] = None
        if self.bluez and not self._for_calls(path):
            self._connect_profile(path, lambda _value, _error: None)
        self._update_connecting()

    def _for_calls(self, path: str) -> bool:
        address = self.bluetooth.address(path)
        return bool(address) and any(p.address.upper() == address for p in self.state.phones.values())

    def _connect_profile(self, path: str, reply: Reply) -> None:
        """Connect the iPhone at BlueZ's `path` for calls, or wait with those who already asked for it."""
        if attempt := self._attempts.get(path):
            attempt.replies.append(reply)
            return
        self._attempts[path] = Attempt(self._loop.time() + CONNECT_TIMEOUT, [reply])
        self._ask_profile(path)
        self._update_connecting()

    def _ask_profile(self, path: str) -> None:
        attempt = self._attempts[path]

        def reply(_value, error):
            if self._attempts.get(path) is not attempt:      # it is over: the iPhone is there for calls, or BlueZ left
                return
            left = attempt.until - self._loop.time()
            if not error:                        # connected; PipeWire shows the phone a moment later (_update_iphone)
                attempt.timer = self._loop.call_later(max(left, 0), self._end_attempt, path, Failure("timeout"))
            elif error.name == BUSY and left > AGAIN:
                attempt.timer = self._loop.call_later(AGAIN, self._ask_profile, path)
            else:
                self._end_attempt(path, Failure("timeout") if error.name == BUSY else error)
        self.system.request(self.bluez, path, DEVICE, "ConnectProfile", GLib.Variant("(s)", (HANDSFREE,)), reply,
                            timeout=max(attempt.until - self._loop.time(), AGAIN))

    def _end_attempt(self, path: str, error: Failure | None) -> None:
        attempt = self._attempts.pop(path)
        if attempt.timer:
            attempt.timer.cancel()
        if error:
            log.warning("bluetooth: connecting for calls failed: %s", error.name)
        for reply in attempt.replies:
            reply(None, error)
        self._update_connecting()

    def _list_phones(self, owner: str, tried: int) -> None:
        self._relist = None
        self.session.request(owner, MANAGER_PATH, OBJECTS_IFACE, "GetManagedObjects", None,
                             lambda value, error: self._phones(owner, tried, value, error))

    def _phones(self, owner: str, tried: int, value: Any, error: Failure | None) -> None:
        if owner != self.owner:
            return
        if error:
            log.warning("telephony: the list of phones failed: %s", error.name)
            if tried < RELISTS:
                self._relist = self._loop.call_later(RELIST * 5 ** tried, self._list_phones, owner, tried + 1)
            return
        self._listed = True
        for path, ifaces in value[0].items():
            if PHONE_IFACE in ifaces and path not in self.state.phones:
                self._add_phone(path, ifaces)
        self._update_service()

    def _add_phone(self, path: str, ifaces: dict) -> None:
        phone = self.state.add_phone(path, str(ifaces[PHONE_IFACE].get("Address", "")))
        if phone is None:
            log.warning("telephony: too many phones, ignoring one")
            return
        sound = ifaces.get(SOUND_IFACE, {})
        phone.audio, phone.reject_sco = sound.get("State") == "active", bool(sound.get("RejectSCO"))
        if sound.get("State") == "pending":
            self._switch(phone)
        self._sync(path)
        self._ask_name(phone)
        self._update_service()

    def _sync(self, path: str) -> None:
        """Ask for the phone's calls. One request at a time for a phone."""
        owner = self.owner
        if path in self._syncing or not owner:
            return
        self._syncing.add(path)

        def reply(value, error):
            if owner != self.owner:
                return
            self._syncing.discard(path)
            phone = self.state.phones.get(path)
            if phone is None:
                return
            first, phone.listed = phone.listed is None, not error
            if first:
                self.changed()
            if error:
                log.warning("telephony: the list of calls failed: %s", error.name)
                return
            found = {p: i[CALL_IFACE] for p, i in value[0].items() if CALL_IFACE in i}
            if self.state.sync_calls(phone, found, live=False):
                self.changed()
        self.session.request(owner, path, OBJECTS_IFACE, "GetManagedObjects", None, reply)

    def _objects_signal(self, owner: str, path: str, name: str, params: tuple) -> None:
        if owner != self.owner:
            return
        obj, ifaces = params
        if name == "InterfacesAdded":
            if path == MANAGER_PATH and PHONE_IFACE in ifaces:
                self._add_phone(obj, ifaces)
            elif CALL_IFACE in ifaces and self.state.add_call(obj, ifaces[CALL_IFACE]):
                self.changed()
        elif name == "InterfacesRemoved":
            if PHONE_IFACE in ifaces:
                phone = self.state.phones.get(obj)
                if self.state.remove_phone(obj):
                    self._silent(phone)
                    self._update_service()
            elif CALL_IFACE in ifaces and self.state.remove_call(obj):
                self.changed()

    def _props_signal(self, owner: str, path: str, _name: str, params: tuple) -> None:
        if owner != self.owner:
            return
        iface, props = params[0], params[1]
        if iface == CALL_IFACE:
            if path in self.state.calls:
                if props.get("State") == "active":           # the iPhone opens the sound link now, or another one
                    self._switch(self.state.calls[path].phone)
                if self.state.update_call(path, props):
                    self.changed()
            elif props.get("State") not in (None, "disconnected"):
                self._sync(path.rpartition("/")[0])      # a call we missed
        elif iface == SOUND_IFACE and (phone := self.state.phones.get(path)):
            if "RejectSCO" in props:
                phone.reject_sco = bool(props["RejectSCO"])
            if "State" in props:
                self._sound(phone, props["State"])

    # ---------------------------------------------------------------- the sound link

    def _sound(self, phone: Phone, state: str) -> None:
        phone.audio = state == "active"
        if phone.audio:
            self._settled(phone)
        else:                               # idle: it may only be the gap at the answer
            self._switch(phone)
        self.audio_changed(phone)
        self.changed()

    def _switch(self, phone: Phone) -> None:
        self._settled(phone)
        if not phone.audio and not phone.reject_sco:
            phone.switching = True
            self._switching[phone.id] = self._loop.call_later(SWITCHING, self._stays, phone)

    def _stays(self, phone: Phone) -> None:
        """No sound came: it is on the iPhone."""
        self._settled(phone)
        self.audio_changed(phone)
        self.changed()

    def _settled(self, phone: Phone) -> None:
        phone.switching = False
        if timer := self._switching.pop(phone.id, None):
            timer.cancel()

    def _silent(self, phone: Phone) -> None:
        """It isn't there any more."""
        self._settled(phone)
        phone.audio = False
        self.audio_changed(phone)

    # ---------------------------------------------------------------- BlueZ

    def _bluez(self, owner: str | None) -> None:
        for sub in self._bluez_subs:
            self.system.conn.signal_unsubscribe(sub)
        self._bluez_subs = []
        self.bluez = owner
        for path in list(self._attempts):        # whatever it was doing for us is over
            self._end_attempt(path, Failure(GONE))
        self.bluetooth.clear(known=not owner)
        self._bluetooth_was = ()
        if owner:
            def news(params: GLib.Variant) -> bool:      # (interface, {property: value}, [properties without one])
                return wanted(params.get_child_value(0).get_string(), params.get_child_value(1).keys())
            self._bluez_subs = [
                self.system.subscribe(owner, PROPS_IFACE, "PropertiesChanged", ADAPTER, self._bluetooth_changed, news),
                self.system.subscribe(owner, PROPS_IFACE, "PropertiesChanged", DEVICE, self._bluetooth_changed, news),
                self.system.subscribe(owner, OBJECTS_IFACE, None, None, self._bluetooth_objects)]
            self._ask_bluetooth(owner)
        self._update_service()

    def _ask_bluetooth(self, owner: str) -> None:
        def reply(value, error):
            if owner != self.bluez:
                return
            self.bluetooth.load({} if error else value[0])
            self._bluetooth_was = ()
            for phone in self.state.phones.values():
                self._ask_name(phone)
            self._update_service()
        self.system.request(owner, "/", OBJECTS_IFACE, "GetManagedObjects", None, reply)

    def _bluetooth_changed(self, owner: str, path: str, _name: str, params: tuple) -> None:
        if owner != self.bluez or not self.bluetooth.known:
            return
        if self.bluetooth.change(path, params[0], params[1]):
            self._update_bluetooth()
        else:
            self._ask_bluetooth(owner)

    def _bluetooth_objects(self, owner: str, _path: str, name: str, params: tuple) -> None:
        if owner != self.bluez or not self.bluetooth.known:
            return
        (self.bluetooth.add if name == "InterfacesAdded" else self.bluetooth.remove)(*params)
        self._update_bluetooth()

    def _update_bluetooth(self) -> None:
        """While something searches for devices, BlueZ has news all the time, and hardly any of it is about us."""
        near = self.bluetooth.nearest()
        now = self.bluetooth.on, self.bluetooth.computer, near, self.bluetooth.name(near[1]), self.bluetooth.iphones(connected=True)
        if now != self._bluetooth_was:
            self._bluetooth_was = now
            self._update_service()

    def _ask_name(self, phone: Phone) -> None:
        def reply(value, error):
            if not error and self.state.phones.get(phone.path) is phone:
                name = protocol.clean_text(value[0])
                if name and name != phone.name:
                    phone.name = name
                    self._update_iphone()
                    self.changed()
        phone.name = phone.name or self.bluetooth.name_of(phone.address)
        if not self.bluez or phone.name or not phone.address:
            return
        for adapter in self.bluetooth.adapters:
            device = f"{adapter}/dev_{phone.address.upper().replace(':', '_')}"
            if GLib.Variant.is_object_path(device):
                self.system.request(self.bluez, device, PROPS_IFACE, "Get",
                                    GLib.Variant("(ss)", (DEVICE, "Alias")), reply)

    # ---------------------------------------------------------------- commands

    async def _command(self, path: str, iface: str, method: str, args: GLib.Variant | None = None) -> Any:
        if not self.owner:
            raise Refused("no-phone", "Your iPhone isn't connected over Bluetooth any more.")
        try:
            return await self.session.call(self.owner, path, iface, method, args, timeout=COMMAND_TIMEOUT)
        except Failure as failure:
            log.warning("telephony: %s failed: %s", method, failure.name)
            raise failure.refused() from None

    async def connect(self) -> None:
        """A paired iPhone, for calls. Over when one is there for calls, the attempt failed, or after CONNECT_TIMEOUT."""
        state, path = self.bluetooth.nearest()
        if not self.bluez or not self.bluetooth.on:
            raise Refused("failed", BLUETOOTH_OFF)
        if not path:
            raise Refused("no-phone", "No iPhone is paired with this computer yet.")
        if not self.owner:
            raise Refused("failed", NO_SOUND_SERVICE)
        failed: asyncio.Future = self._loop.create_future()

        def reply(_value, error):                # of the one attempt for this iPhone, also when it began before this
            if error and not failed.done():
                failed.set_result(error)
        self._connect_profile(path, reply)
        arrived = asyncio.ensure_future(self._arrived.wait())
        try:
            await asyncio.wait([arrived, failed], timeout=CONNECT_TIMEOUT, return_when=asyncio.FIRST_COMPLETED)
        finally:
            arrived.cancel()
        if self.state.phones:
            return
        if not self.bluez or not self.bluetooth.on:      # what went away while it waited is the reason
            raise Refused("failed", BLUETOOTH_OFF)
        if not self.owner:
            raise Refused("failed", NO_SOUND_SERVICE)
        if not failed.done() or failed.result().name == "timeout":
            raise Refused("timeout", "Your iPhone didn't answer. Unlock it, keep it near this computer and try again.")
        if state == CONNECTED:
            raise Refused("failed", "Your iPhone is connected, but not for calls. On the iPhone, open Settings › Bluetooth, tap "
                          "this computer's name to disconnect, and tap it again.")
        raise Refused("failed", "Your iPhone couldn't be reached. Turn on its Bluetooth, keep it near this computer and try again.")

    async def answer(self, call: Call) -> None:
        await self._command(call.path, CALL_IFACE, "Answer")

    async def hangup(self, call: Call) -> None:
        await self._command(call.path, CALL_IFACE, "Hangup")

    async def hold_and_answer(self, phone: Phone) -> None:
        await self._command(phone.path, PHONE_IFACE, "HoldAndAnswer")

    async def swap(self, phone: Phone) -> None:
        await self._command(phone.path, PHONE_IFACE, "SwapCalls")

    async def tone(self, phone: Phone, tone: str) -> None:
        await self._command(phone.path, PHONE_IFACE, "SendTones", GLib.Variant("(s)", (tone,)))

    async def dial(self, phone: Phone, number: str) -> None:
        await self._command(phone.path, PHONE_IFACE, "Dial", GLib.Variant("(s)", (number,)))

    async def reject_sound(self, phone: Phone, reject: bool) -> None:
        """Keep the sound of the phone's next calls on the iPhone, or not, and read it back."""
        if phone.reject_sco is reject:
            return
        await self._command(phone.path, PROPS_IFACE, "Set",
                            GLib.Variant("(ssv)", (SOUND_IFACE, "RejectSCO", GLib.Variant("b", reject))))
        value = await self._command(phone.path, PROPS_IFACE, "Get", GLib.Variant("(ss)", (SOUND_IFACE, "RejectSCO")))
        phone.reject_sco = bool(value[0])
        if phone.reject_sco is not reject:
            raise Refused("failed", "This computer's sound service didn't take the change.")

    async def fetch_sound(self, phone: Phone) -> None:
        """Ask the iPhone to send the running call's sound here."""
        await self._command(phone.path, SOUND_IFACE, "Activate")

    async def notify(self, title: str, body: str) -> None:
        """One desktop notification. Over D-Bus instead of notify-send, whose command line every user of this computer
        could read; `transient` keeps it out of the notification history."""
        hints = {"urgency": GLib.Variant("y", 2), "transient": GLib.Variant("b", True)}
        args = GLib.Variant("(susssasa{sv}i)", ("iOS Studio", 0, "ios-studio", title, html.escape(body, quote=False),
                                                [], hints, -1))
        try:
            await self.session.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                                    "org.freedesktop.Notifications", "Notify", args, autostart=True)
        except Failure as failure:
            log.warning("notification failed: %s", failure.name)
