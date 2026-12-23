"""The calls listener: `run.py iosstudio.calls.listener`, the systemd user unit ios-studio-calls.service.

Joins the parts (package docstring) on one asyncio loop. It sleeps until D-Bus or a client wakes it. Its log goes to the
journal, so nothing that is logged may hold a number, a name or a raw error text.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import resource
import shutil
import signal
import socket
import sys
from pathlib import Path

from iosstudio.calls import protocol, settings, times
from iosstudio.calls.commands import Commands
from iosstudio.calls.lists import Lists
from iosstudio.calls.mic import Microphone, Mute
from iosstudio.calls.model import COMPUTER, IPHONE, NO_TELEPHONY, RINGING, Phone, State
from iosstudio.calls.phonebook import Phonebook
from iosstudio.calls.popup import Popup
from iosstudio.calls.server import MAX_PATH, Client, Server, prepare_dir
from iosstudio.calls.tasks import where
from iosstudio.core import appdirs, fileio
from iosstudio.core.output import HelperError
from iosstudio.features.calls import unit

log = logging.getLogger("calls")

# 78: something that trying again doesn't change. The unit doesn't start the listener again after it, and says so, once.
EXIT_BUSY, EXIT_RENEW, EXIT_FOR_GOOD = 75, 76, 78
STOP_TIMEOUT = 3.0      # for the iPhone and PipeWire to take back what we set; systemd gives us 10
UNASKED = "?"           # State.source until D-Bus has said whether the sound service is there (then its name, or "")
SWITCH = 0.001          # seconds a thread may keep Python from the calls: the contacts are parsed in one


def stamp(*paths: Path) -> tuple:
    """Changes when an update replaces one of these files."""
    out = []
    for path in paths:
        with contextlib.suppress(OSError):
            st = path.stat()
            out.append((path.name, st.st_mtime_ns, st.st_size))
    return tuple(out)


def code_files() -> list[Path]:
    """What runs here, and the parts of the listener that are only loaded when they are needed."""
    loaded = {Path(m.__file__) for name, m in list(sys.modules.items())
              if name.partition(".")[0] == "iosstudio" and getattr(m, "__file__", None)}
    return sorted(loaded | set(Path(__file__).parent.glob("*.py")))


def popup_argv(demo: bool) -> list[str] | None:
    if demo and not os.environ.get("IOSSTUDIO_DEMO_POPUP"):
        return None                       # a demo doesn't open anything by itself
    qs, setpriv = shutil.which("qs"), shutil.which("setpriv")
    # The kernel ends the popup when this process dies, however that happens (util-linux; it becomes qs, same pid).
    tied = [setpriv, "--pdeathsig", "KILL"] if qs and setpriv else []
    return [*tied, qs or "qs", "-n", "-p", str(appdirs.REPO / "calls.qml")]


class Listener:
    def __init__(self, backend_class, mic, path: Path, demo: bool = False, popup: list[str] | None = None,
                 phonebook_class: type[Phonebook] = Phonebook):
        self.demo = demo
        self.folder = path.parent
        self.state = State(sound=settings.sound(demo), times=times.load(self.folder), source=UNASKED)
        self.server = Server(path, self.state.public, self._handle)
        self.backend = backend_class(self.state, self.changed, self.audio_changed, self.lost)
        self.mute = Mute(self.state, mic, self.changed, self.server.tasks.start)
        self.phonebook = phonebook_class(path.parent, self.changed)
        # The popup looks where protocol.socket_path() says (services/CallSocket.qml has the rule again): in our folder's folder
        self.popup = Popup(popup, self.popup_failed, self.server.ping, {"IOSSTUDIO_RUNTIME_DIR": str(self.folder.parent)})
        self.commands = Commands(self.state, self.backend, self.mute.command, self.set_sound,
                                 {**Lists(self.phonebook, self.set_contacts).handlers, **self.popup.handlers})
        self.stopping = asyncio.Event()
        self.restart = self.failed = False
        self._push: asyncio.Handle | None = None
        self._phones: dict[str, Phone] = {}      # as of the last _changed()
        self._in_call = self._calls_known = False
        self._times = {path: since for (_source, path), since in self.state.times.items()}       # what times.py has
        self._files = code_files()               # once: a module that is loaded later isn't an update
        self._code, self._unit = stamp(*self._files), stamp(settings.unit_file())
        self.new_unit = self._renewing = False

    # ---------------------------------------------------------------- what happens

    def changed(self) -> None:
        """The state changed. Several changes of one moment go out as one line."""
        if self._push is None:
            self._push = asyncio.get_running_loop().call_soon(self._changed)

    def _changed(self) -> None:
        if self._push:
            self._push.cancel()
        self._push = None
        phones = {p.id: p for p in self.state.phones.values()}
        gone, new = self._phones.keys() - phones.keys(), phones.keys() - self._phones.keys()
        known, self._phones = self._phones, phones
        for phone_id in gone:
            self.phone_disconnected(known[phone_id])
        for phone_id in new:
            self.phone_connected(phones[phone_id])
        if bool(self.state.calls) is not self._in_call:
            self._in_call = not self._in_call
            (self.first_call_began if self._in_call else self.last_call_ended)()
        if self.knows_calls() is not self._calls_known:
            self._calls_known = not self._calls_known
            if self._calls_known:
                self.renew_code()                # it may have waited for this
        self.mute.look()
        self._name_callers()
        self.server.push()
        self.popup.update(frozenset(c.id for c in self.state.calls.values()))
        self._save_times()

    def _save_times(self) -> None:
        since = {c.path: c.since for c in self.state.calls.values() if c.since is not None}
        if since != self._times:
            self._times = since
            try:
                times.save(self.folder, self.state.source, since)
            except OSError as exc:              # only a restart in this call would miss it
                log.warning("call times: %s", type(exc).__name__)

    # What follows from a change. Each runs once per event, before the state line goes out, so what it changes in the
    # state is in that same line. None of them may wait: start a task (self.server.tasks) and call changed() after.

    def phone_connected(self, phone: Phone) -> None:
        if phone.reject_sco is not (self.state.sound == IPHONE):
            self.server.tasks.start(self._apply_sound(phone))

    def phone_disconnected(self, phone: Phone) -> None:
        pass

    def first_call_began(self) -> None:
        pass

    def last_call_ended(self) -> None:
        self.renew_code()

    def _name_callers(self) -> None:
        """Contacts are an extra: whatever goes wrong with them, the call itself goes out."""
        calls = self.state.calls.values()
        try:
            self.phonebook.update([p.address for p in self.state.phones.values()],
                                  {c.id: (c.phone.address, c.number) for c in calls})
            for call in calls:
                self.state.set_contact(call, *self.phonebook.caller(call.id))
            self.state.contacts, self.state.book = self.phonebook.state, self.phonebook.version()
        except Exception as exc:
            log.error("contacts: %s", where(exc))

    async def set_contacts(self, on: bool) -> None:
        """On while it is on reads them again if that failed before. Off is done when nothing of the contacts is left:
        not in the calls, not in what the clients were sent last, not in a read that was going on."""
        self.phonebook.turn(on)
        self._changed()
        settings.save(self.demo, contacts=on)
        if not on:
            await self.phonebook.forgotten()

    def audio_changed(self, _phone: Phone) -> None:
        self.mute.look()

    async def _handle(self, msg: dict, client: object) -> dict:
        try:
            return await self.commands.run(msg, client)
        except Exception as exc:
            log.error("command: %s", where(exc))
            return {"id": protocol.message_id(msg), "ok": False, "error": {"code": "failed", "message": "Something unexpected went wrong."}}

    # ---------------------------------------------------------------- where the sound goes

    async def _apply_sound(self, phone: Phone) -> None:
        with contextlib.suppress(protocol.Refused):        # logged by the backend
            await self.backend.reject_sound(phone, self.state.sound == IPHONE)

    async def set_sound(self, to: str) -> None:
        """Remember it and tell every iPhone. "iphone" counts from the next time a call's sound starts; "computer" also
        fetches the sound of a running call."""
        if self.state.sound != to:
            self.state.sound = to
            settings.save(self.demo, sound=to)
            self.changed()
        for phone in list(self.state.phones.values()):
            await self.backend.reject_sound(phone, to == IPHONE)
            talking = any(c.state not in RINGING for c in self.state.calls_of(phone))
            if to == COMPUTER and talking and not phone.audio:
                try:
                    await self.backend.fetch_sound(phone)
                except protocol.Refused as exc:
                    if exc.code != "call-changed":         # the sound got here by itself
                        raise

    # ---------------------------------------------------------------- the popup gave up

    async def popup_failed(self) -> None:
        """What to do, not who it is: the notification service is another program, and no name or number goes there."""
        if any(call.state in RINGING for call in self.state.calls.values()):
            await self.backend.notify("Incoming call", "Answer it on your iPhone.")
        elif self.state.calls:
            await self.backend.notify("Call on your iPhone", "Use your iPhone to end it.")

    # ---------------------------------------------------------------- run

    def knows_calls(self) -> bool:
        """Whether the state has the calls there are. A listener that has just started, maybe in the middle of a call, has
        none until the sound service (PipeWire) has said which iPhones it has, and then which calls each of them has."""
        state = self.state
        if self.demo or not state.source:
            return True                                 # without the sound service there are no calls
        if state.source == UNASKED:
            return False
        # A phone that announces itself before the list of phones came is asked for its calls after that list, and answered
        # after it. So the calls of all phones are only here when the list is.
        return all(p.listed for p in state.phones.values()) if state.phones else state.service != NO_TELEPHONY

    def renew_code(self) -> None:
        """An update replaced our code or our unit: start again with it, between calls. "No call" has to be known for that
        (knows_calls): until then it waits, and _changed() comes back to it."""
        file = stamp(settings.unit_file())
        self.new_unit = bool(file) and file != self._unit and "INVOCATION_ID" in os.environ
        if self.state.calls or not self.knows_calls() or self.stopping.is_set() or self._renewing:
            return
        if stamp(*self._files) != self._code or self.new_unit:
            log.info("%s, starting again", "the unit is a new one" if self.new_unit else "iOS Studio was updated")
            self.restart = True
            self.stop()

    async def renew_unit(self) -> None:
        """This code can be newer than the unit that started it: after renew_code() it runs under the old one."""
        self._renewing = True
        try:
            await asyncio.to_thread(unit.update_own)
        except (OSError, HelperError) as exc:           # it works as well as the old unit lets it
            log.warning("the unit is old: %s", type(exc).__name__)
        finally:
            self._renewing = False
        self.renew_code()                               # now, when the calls are known, or after the last one

    def client_came(self, client: Client) -> None:
        self.renew_code()
        self.popup.connected(client.pid)

    def stop(self) -> None:
        self.popup.closed = True         # one that ends from here on isn't started again
        self.stopping.set()

    def lost(self) -> None:
        log.error("the session bus is gone")
        self.failed = True
        self.stop()

    async def run(self) -> None:
        """Until stop(). Then `restart` (the code or, with `new_unit`, the unit changed) and `failed` say why."""
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _loop, context: log.error(
            "%s", where(context["exception"]) if context.get("exception") else "asyncio error"))
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, self.stop)
        self.server.on_client = self.client_came
        self.server.on_gone = self.phonebook.client_gone
        await self.server.start()
        try:
            self.phonebook.start()
            if settings.contacts(self.demo):
                self.phonebook.turn(True)
            self.backend.start()
            notify_systemd("READY=1")
            if not self.demo and "INVOCATION_ID" in os.environ:
                self.server.tasks.start(self.renew_unit())
            await self.stopping.wait()
        finally:
            if not self.restart:            # after this systemd would wait for the process to end
                notify_systemd("STOPPING=1")
            await self.phonebook.stop()
            await self.commands.tasks.stop()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(STOP_TIMEOUT):
                    if await self.mute.stop():
                        await self.backend.notify("Your microphone is still muted", "The call goes on. To be heard, move its "
                                                  "sound to your iPhone, or unmute it when the call is shown here again.")
                    for phone in [p for p in self.state.phones.values() if p.reject_sco and not self.restart]:
                        with contextlib.suppress(protocol.Refused):
                            await self.backend.reject_sound(phone, False)
            await self.mute.mic.stop()
            await self.popup.stop()
            await self.server.stop()
            await self.backend.stop()


def notify_systemd(message: str) -> None:
    """sd_notify(3): the unit is Type=notify, so `systemctl enable --now` returns once clients can connect."""
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as s:
            s.sendto(message.encode(), "\0" + address[1:] if address[0] == "@" else address)


def no_core_dumps() -> None:
    """A core dump of this process holds who is calling and, with contacts on, everybody the iPhone knows; one of the popup
    holds the caller. The limit goes to every process that is started from here (the popup, pw-dump, pw-cli) and none of
    them can raise it again. The unit says the same (LimitCORE=0), but a listener can be started without it: by a demo, or
    by hand.

    Not PR_SET_DUMPABLE on top of it. That would also keep a debugger and /proc/<pid>/mem of this process from other
    programs of the same user, but such a program gets the same calls and contacts from the socket and from PipeWire
    (SECURITY.md, "Who can use it"), the kernel takes the flag off again at every exec, so the popup, which shows the
    caller, would never have it, and the owner couldn't look into a listener that hangs without root."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main() -> int:
    no_core_dumps()                     # first: before anything about a person is in this process
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    sys.excepthook = lambda _type, exc, _tb: log.error("%s", where(exc))
    demo, path = protocol.demo(), protocol.socket_path()
    if len(os.fsencode(path)) > MAX_PATH:
        # Nothing is made or removed on the way here. The next try would end the same way, so there is none.
        log.error("the runtime folder's name is too long for a socket in it")
        return EXIT_FOR_GOOD
    if demo:
        from iosstudio.calls.demo import DemoMicrophone, DemoPhone, DemoPhonebook
        backend, mic, phonebook = DemoPhone, DemoMicrophone(), DemoPhonebook
    else:
        try:
            from iosstudio.calls.telephony import Telephony
        except (ImportError, ValueError):
            log.error("PyGObject (python-gobject) isn't installed")
            return EXIT_FOR_GOOD
        backend, mic, phonebook = Telephony, Microphone(), Phonebook

    async def run() -> Listener:
        listener = Listener(backend, mic, path, demo, popup_argv(demo), phonebook)
        await listener.run()
        return listener

    prepare_dir(path.parent)
    sys.setswitchinterval(SWITCH)
    try:
        with fileio.lock(path.with_suffix(".lock"), blocking=False):
            ended = asyncio.run(run())
    except BlockingIOError:
        log.error("another calls listener is already running")
        return EXIT_BUSY
    if ended.restart and ended.new_unit:
        return EXIT_RENEW               # systemd starts it again, as the unit says now
    if ended.restart:
        os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
    return 1 if ended.failed else 0


if __name__ == "__main__":
    sys.exit(main())
