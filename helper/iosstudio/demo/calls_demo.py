"""Demo answers of the `calls` group: the switches work, nothing is installed. IOSSTUDIO_DEMO_CALLS=off (or not set),
old-pipewire, no-adapter or no-bluetooth; the other values are the listener's (iosstudio/calls/demo.py): calls are on. With
setup both switches start off and the package is missing.
IOSSTUDIO_DEMO_CONTACTS=not-allowed or unavailable (the package is missing) for what contact names need.

Turning calls on starts the demo's listener for this demo's folder, as systemd starts the real one, and `running` says
whether one answers there. That listener is this module as a program, `run.py iosstudio.demo.calls_demo <owner pid> <its
start time>`: a process of its own that ends with `calls disable`, or with its owner, the program that turned calls on (the
app, a shell, a test), so none is left behind. The owner is this helper's parent, and only while that is still the program
that asked: when it has ended, the helper belongs to the process that adopts what programs leave behind, which lives as
long as the login, and nothing is started (owner()). Once the switch was turned on, `calls status` starts it too, as a
login would. A listener that somebody started by hand is used as it is, and left alone."""
from __future__ import annotations

import contextlib
import os
import select
import signal
import socket
import struct
import sys
import threading
import time
from pathlib import Path

from iosstudio.calls import protocol, settings
from iosstudio.core import appdirs, output, subproc
from iosstudio.core.output import HelperError
from iosstudio.core.subproc import demo_delay
from iosstudio.features.calls import contacts, requirements, unit

MODULE = "iosstudio.demo.calls_demo"
START_TIMEOUT, STOP_TIMEOUT = 15, 10        # seconds, as the unit's TimeoutStartSec and TimeoutStopSec


def run(action: str, flags: dict) -> int:
    """The answer or the error of the real command, in the same shape: in a demo nothing above this turns a HelperError into
    one (cli.py)."""
    install = action == "contacts" and bool(flags.get("install")) and not (flags.get("on") or flags.get("off"))
    try:
        return _install() if install else _run(action, flags)
    except HelperError as exc:
        if install:
            output.step(*contacts.STEP, "failed")
            return output.done(False, error=exc)                         # a stream ends with `done`
        return output.fail(exc.code, exc.message, exc.fix, exc.detail)


def _run(action: str, flags: dict) -> int:
    if action == "contacts":
        asked = [name for name in ("on", "off", "install") if flags.get(name)]
        if len(asked) != 1:
            raise HelperError("bad-args", "Use one of --on, --off and --install.")
        contacts.turn(asked == ["on"], demo=True)
    elif action == "enable":
        settings.save(demo=True, enabled=True)
        if start() is None:
            raise HelperError("systemd", "The background service for calls didn't start.", unit.SETTINGS)
    elif action == "disable":
        settings.save(demo=True, enabled=False)
        stop()
    elif action == "restart" and _on():                                # the switch stays as it is; nothing when it is off
        stop()
        if start() is None:
            raise HelperError("systemd", unit.NOT_STARTED, unit.SETTINGS)
    return output.ok(state())


def _install() -> int:
    output.step(*contacts.STEP, "running")
    output.progress(None, "Installing system packages")
    time.sleep(demo_delay(1.5))
    settings.save(demo=True, obex=True)
    if settings.contacts(demo=True):
        contacts.turn(True, demo=True)
    output.step(*contacts.STEP, "done")
    return output.done(True, state())


def _on() -> bool:
    """The switch: as it was last turned, else what the demo's scenario says."""
    kind = os.environ.get("IOSSTUDIO_DEMO_CALLS") or "off"
    return bool(settings.load(demo=True).get("enabled", kind not in ("off", "old-pipewire", "no-adapter", "setup")))


def state() -> dict:
    kind = os.environ.get("IOSSTUDIO_DEMO_CALLS") or "off"
    saved, names = settings.load(demo=True), settings.contacts(demo=True)
    on = _on()
    live = start() if saved.get("enabled") is True else said()         # the switch was turned on: it runs, as after a login
    needs = requirements.answers(kind != "old-pipewire", kind != "no-adapter", kind != "no-bluetooth", True)
    why = os.environ.get("IOSSTUDIO_DEMO_CONTACTS") or ("unavailable" if kind == "setup" else "")
    needs += requirements.for_contacts(why != "unavailable" or bool(saved.get("obex")), names,
                                       why != "not-allowed" and not (names and (live or {}).get("contacts") == "not-allowed"))
    return {"enabled": on, "running": on and live is not None, "sound": settings.sound(demo=True), "contacts": names,
            "requirements": needs}


# ---------------------------------------------------------------- the demo's listener

def said() -> dict | None:
    """The state line of the listener at this demo's socket. None: there is none. {}: one that doesn't answer."""
    try:
        return contacts.ask()
    except OSError:
        return {}


def start() -> dict | None:
    """The state line of the listener at this demo's socket: of the one that is there, else of a new one. None when that
    one didn't start."""
    live = said()
    if live is not None:
        return live
    whose = owner()
    if whose is None:
        return None                                                    # nobody is left to run it for
    python = [sys.executable, "-I", *(["-X", f"pycache_prefix={sys.pycache_prefix}"] if sys.pycache_prefix else [])]
    subproc.run_cmd([*python, str(appdirs.REPO / "helper/run.py"), MODULE, *map(str, whose)],
                    timeout=START_TIMEOUT + 5, check=False)            # returns when it listens, or has failed
    return said()


def owner() -> tuple[int, str] | None:
    """The program that asked, for the listener to end with: this helper's parent, as (pid, start time). The two name one
    process for good; a pid alone is given to another process later. None when that program has ended already: then the
    parent is the process that adopted this helper, and a listener that waited for that one would stay until the logout."""
    pid = os.getppid()
    try:
        since = started(pid)
        if pid == adopter() or os.getppid() != pid:                    # asked last: it was the parent all the way
            return None
    except (OSError, ValueError):
        return None
    return pid, since


def started(pid: int) -> str:
    """When the process started, as /proc/<pid>/stat has it (field 22, the ones after the name in brackets)."""
    return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19]


def adopter() -> int:
    """The pid of the process that gets the children of one that ends: the first process of the system, or a nearer one
    that asked for them, as systemd's user manager does. Only the kernel knows which. So a child of a child of this
    process is left behind on purpose, and says who its parent is then. Whoever that is also takes it away afterwards."""
    told, tell = os.pipe()
    middle = os.fork()
    if middle == 0:
        try:
            ended = os.pidfd_open(os.getpid())                         # can be read once this process has ended
            if os.fork() == 0:
                select.select([ended], [], [])
                os.write(tell, str(os.getppid()).encode())
        finally:
            os._exit(0)                                                # nothing of the helper runs in these two
    os.close(tell)
    try:
        os.waitpid(middle, 0)
        if not select.select([told], [], [], START_TIMEOUT)[0]:
            raise TimeoutError
        return int(os.read(told, 32))
    finally:
        os.close(told)


def stop() -> None:
    """Ends the listener that start() made, and returns when it is gone. One that was started by hand stays."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(contacts.limit("IOSSTUDIO_CALLS_STATUS_TIMEOUT", contacts.STATUS_TIMEOUT))
            sock.connect(str(protocol.socket_path()))
            pid = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
            if MODULE.encode() not in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0"):
                return
            listener = os.pidfd_open(pid)                              # while it holds the connection: this very process
    except OSError:
        return                                                         # none is there
    try:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            signal.pidfd_send_signal(listener, sig)
            if select.select([listener], [], [], STOP_TIMEOUT)[0]:     # a pidfd can be read when its process has ended
                return
    except ProcessLookupError:
        pass
    finally:
        os.close(listener)


def main(argv: list[str]) -> int:
    """`… <owner pid> <its start time>`: starts the listener as a process of its own and returns 0 once it listens, 1 when
    it doesn't within START_TIMEOUT. The listener says so the way it tells systemd (NOTIFY_SOCKET), so nothing is polled."""
    whose, since = int(argv[1]), argv[2]
    name = f"ios-studio-demo-calls-{os.getpid()}"                      # an abstract socket: no file to clean up
    ready = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC)
    ready.bind("\0" + name)
    os.environ["NOTIFY_SOCKET"] = "@" + name
    os.environ.pop("INVOCATION_ID", None)                              # the caller's: no unit of systemd starts this one again
    pid = os.fork()
    if pid == 0:
        ready.close()
        return _listen(whose, since)
    with ready:
        child = os.pidfd_open(pid)
        try:
            readable = select.select([ready, child], [], [], START_TIMEOUT)[0]
        finally:
            os.close(child)
    if ready in readable:
        return 0
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)                                   # our child, so the pid is still its own
    return 1


def _listen(whose: int, since: str) -> int:
    """The listener, in the process that main() forked: in a session of its own, with nothing of the caller's open (the app
    waits for the end of the helper's output), until it is told to stop or its owner ends: the process `whose` that
    started at `since`."""
    os.setsid()
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    os.close(null)
    try:
        watched = os.pidfd_open(whose)
        if started(whose) != since:                                    # read after the open: it is open on the owner itself
            return 1
    except OSError:
        return 1                                                       # it has ended already
    threading.Thread(target=_end_with, args=(watched,), daemon=True).start()
    from iosstudio.calls import listener  # lazy: asyncio and the whole listener, only in this process
    return listener.main()


def _end_with(owner: int) -> None:
    select.select([owner], [], [])
    os.kill(os.getpid(), signal.SIGTERM)                               # the listener's own way out: it cleans up


if __name__ == "__main__":
    sys.exit(main(sys.argv))
