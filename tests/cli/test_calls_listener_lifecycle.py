"""How the calls listener starts, restarts and stops, and what it does when its surroundings fail it: what it tells
systemd (the unit is Type=notify), a computer without PyGObject, a unit file or a runtime folder it can't write to, a
socket path that is too long, and a socket file that isn't its own any more.

The real listener as a process (support/calls.py), on a private D-Bus where it needs one. Nothing here waits for a time
to pass: every step is something the listener says, writes or ends with."""
from __future__ import annotations

import os
import secrets
import shutil
import signal
import socket
import subprocess
from pathlib import Path

import pytest

from iosstudio.features.calls.unit import SERVICE
from support import ROOT
from support.calls import WAIT, CallsBus, ListenerProcess, until
from support.fake_desktop_bus import SYSTEM_PYTHON

CALLER = "+37499000000"
not_root = pytest.mark.skipif(os.geteuid() == 0, reason="root writes to a folder whatever its mode says")


@pytest.fixture
def bus():
    bus = CallsBus()
    yield bus
    bus.close()


@pytest.fixture
def prepared(bus, tmp_path):
    """prepared(**env): a listener that isn't started yet, on a bus with an iPhone that is connected for calls. The
    test starts it (`start()`, `spawn()`) or runs its command line itself."""
    made = []

    def make(**env):
        bus.op("bluez")
        bus.op("service")
        bus.op("connect")
        made.append(ListenerProcess(tmp_path, bus, autostart=False, **env))
        return made[-1]
    yield make
    for listener in made:
        listener.stop()
        assert "Traceback" not in listener.log(), listener.log()
        assert CALLER not in listener.log() and "AA:BB" not in listener.log(), listener.log()
        until(lambda: not listener.processes(), "everything the listener started to end", 5)


def run_to_its_end(listener: ListenerProcess) -> subprocess.CompletedProcess:
    """A listener that is expected to give up: its exit code and what it logged."""
    return subprocess.run(listener.argv, env=listener.env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=4 * WAIT)


def hung_up(client) -> None:
    """Read until the listener closes the connection."""
    while client.line():
        pass


# ---------------------------------------------------------------- what systemd is told

class Systemd:
    """systemd's end of sd_notify(3): a datagram socket at a path, or with a name that is no file ("@…")."""

    def __init__(self, kind: str, folder: Path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.settimeout(WAIT)
        if kind == "name":
            self.address = f"@ios-studio-tests-{os.getpid()}-{secrets.token_hex(4)}"
            self.sock.bind("\0" + self.address[1:])
        else:
            self.address = str(folder / "notify")
            self.sock.bind(self.address)

    def told(self) -> str:
        """The next message, waited for."""
        return self.sock.recv(4096).decode()

    def nothing_more(self) -> bool:
        self.sock.setblocking(False)
        try:
            self.sock.recv(4096)
        except BlockingIOError:
            return True
        finally:
            self.sock.settimeout(WAIT)
        return False

    def close(self) -> None:
        self.sock.close()


@pytest.fixture
def systemd(bus):
    made = []

    def make(kind: str = "path") -> Systemd:
        made.append(Systemd(kind, bus.tmp))        # short, and gone with the bus
        return made[-1]
    yield make
    for one in made:
        one.close()


@pytest.mark.parametrize("kind", ["path", "name"])
def test_systemd_hears_when_clients_can_connect_and_when_the_listener_stops(prepared, systemd, kind):
    """`systemctl start` returns at READY=1: from then on the app and the popup find the socket, without trying twice."""
    manager = systemd(kind)
    listener = prepared(NOTIFY_SOCKET=manager.address)
    listener.spawn()
    assert manager.told() == "READY=1"
    client = listener.client()                             # at the first try
    assert client.line()["event"] == "state"
    listener.proc.send_signal(signal.SIGTERM)
    assert manager.told() == "STOPPING=1"
    assert listener.proc.wait(WAIT) == 0
    assert manager.nothing_more()


@pytest.fixture
def own_code(tmp_path):
    """own_code(listener): the listener runs from a copy of the helper. own_code.update() is an update of iOS Studio that
    replaces one of its files."""
    copy = tmp_path / "app/helper"
    shutil.copytree(ROOT / "helper", copy, ignore=shutil.ignore_patterns("__pycache__"))

    def use(listener: ListenerProcess) -> None:
        listener.argv[listener.argv.index(str(ROOT / "helper"))] = str(copy)

    def update() -> None:
        with open(copy / "iosstudio/calls/protocol.py", "a") as module:
            module.write("\n# a newer version\n")
    use.update = update
    return use


def test_an_update_starts_it_again_without_telling_systemd_that_it_stops(prepared, systemd, own_code):
    """The same process goes on with the new code. After STOPPING=1 systemd would wait for the process to end, and end it
    after TimeoutStopSec: so it hears READY=1 again and nothing in between."""
    manager = systemd()
    listener = prepared(NOTIFY_SOCKET=manager.address)
    own_code(listener)
    listener.spawn()
    assert manager.told() == "READY=1"
    client = listener.client()
    client.until(lambda s: s["phones"])
    own_code.update()
    listener.client()                                      # somebody comes: that is when it looks for an update
    hung_up(client)
    assert manager.told() == "READY=1"                     # the next thing systemd hears
    assert listener.proc.poll() is None                    # and it is the same process
    listener.client().until(lambda s: s["phones"])
    listener.proc.send_signal(signal.SIGTERM)
    assert manager.told() == "STOPPING=1"
    assert listener.proc.wait(WAIT) == 0


def test_the_sound_stays_on_the_iphone_over_an_update(bus, prepared, own_code):
    """The user keeps the calls' sound on the iPhone. A listener that stops gives that back to PipeWire; one that only
    starts again with new code doesn't, or a call in that moment would come out of the computer."""
    listener = prepared()
    own_code(listener)
    listener.start()
    client = listener.client()
    client.until(lambda s: s["phones"])
    assert client.command("sound", where="iphone")["ok"] and bus.op("sco") is True
    bus.op("log")
    own_code.update()
    listener.client()
    hung_up(client)
    until(listener.listens, "the listener with the new code")
    again = listener.client()
    again.until(lambda s: s["phones"] and s["sound"] == "iphone")
    assert again.command("hide", calls=[])["ok"]           # what it does about the phone it found has begun
    assert [entry for entry in bus.op("log") if entry[1] == "SetRejectSCO"] == [] and bus.op("sco") is True
    assert listener.stop() == 0 and bus.op("sco") is False


# ---------------------------------------------------------------- a computer that lacks a part

def without_pygobject(tmp_path: Path, lacks: str) -> str:
    """Python code that runs before the listener and takes PyGObject away, or only its Gio."""
    if lacks == "PyGObject":
        return "import sys\nsys.modules['gi'] = None\n"
    (tmp_path / "broken/gi").mkdir(parents=True)
    (tmp_path / "broken/gi/__init__.py").write_text(
        "def require_version(namespace, version):\n    raise ValueError('Namespace %s not available' % namespace)\n")
    return f"import sys\nsys.path.insert(0, {str(tmp_path / 'broken')!r})\n"


@pytest.mark.parametrize("lacks", ["PyGObject", "Gio"])
def test_without_pygobject_the_listener_gives_up_for_good(tmp_path, lacks):
    """Exit code 78, which the unit doesn't start again (RestartPreventExitStatus): trying again wouldn't install it."""
    if not Path(SYSTEM_PYTHON).exists():
        pytest.skip("needs the system Python")
    listener = ListenerProcess(tmp_path, None, autostart=False)
    try:
        code = listener.argv.index("-c") + 1
        listener.argv[code] = without_pygobject(tmp_path, lacks) + listener.argv[code]
        ended = run_to_its_end(listener)
        assert (ended.returncode, ended.stdout, ended.stderr) == (78, "", "PyGObject (python-gobject) isn't installed\n")
        assert "RestartPreventExitStatus=78\n" in SERVICE
        assert list(listener.runtime.iterdir()) == []      # it didn't get as far as a socket or a lock
    finally:
        listener.stop()


# ---------------------------------------------------------------- files it can't write

@not_root
def test_a_unit_that_cant_be_renewed_is_lived_with(bus, prepared, tmp_path):
    """New code under an old unit, and the unit's folder can't be written to: the listener says so once and works as
    well as the old unit lets it. It still starts again when somebody else has written a new unit."""
    file = tmp_path / "config/systemd/user/ios-studio-calls.service"
    file.parent.mkdir(parents=True)
    old = "[Service]\n" + SERVICE.replace(" AF_BLUETOOTH", "")
    file.write_text(old)
    file.parent.chmod(0o500)
    listener = prepared(INVOCATION_ID="1")
    try:
        listener.start()
        until(lambda: "the unit is old: PermissionError" in listener.log(), "the listener to give up on its unit")
        client = listener.client()
        bus.op("call", State="incoming", LineIdentification=CALLER)
        [call] = client.calls("incoming")
        assert client.command("hangup", call=call["id"])["ok"]
        client.calls()
        assert listener.proc.poll() is None and file.read_text() == old and not (listener.qs / "systemctl").exists()
        assert [line for line in listener.log().splitlines() if "Error" in line] == ["the unit is old: PermissionError"]
    finally:
        file.parent.chmod(0o700)
    file.write_text("[Service]\n" + SERVICE)               # as `calls refresh` does
    listener.client()                                      # somebody comes: that is when it looks at its unit
    assert listener.proc.wait(WAIT) == 76                  # systemd starts it again, under the new one


@not_root
def test_call_times_that_cant_be_saved_cost_nothing_else(bus, prepared):
    """The time since when a call runs is kept for a listener that starts again in the middle of it. When that file
    can't be written, only that is lost."""
    listener = prepared()
    listener.start()
    client = listener.client()
    bus.op("call", State="incoming", LineIdentification=CALLER)
    [call] = client.calls("incoming")
    listener.runtime.chmod(0o500)
    try:
        assert client.command("answer", call=call["id"])["ok"]
        [answered] = client.calls("active")
        assert answered["since"]                           # the clients have it
        until(lambda: "call times: PermissionError" in listener.log(), "the listener to say that it couldn't save it")
        assert not (listener.runtime / "call-times.json").exists()
        assert client.command("hangup", call=call["id"])["ok"]
        client.calls()
    finally:
        listener.runtime.chmod(0o700)
    bus.op("call", State="active", LineIdentification=CALLER)      # answered on the iPhone
    client.calls("active")
    until((listener.runtime / "call-times.json").exists, "the next call's time to be saved")
    assert [line for line in listener.log().splitlines() if "Error" in line] == ["call times: PermissionError"]
    assert listener.proc.poll() is None


# ---------------------------------------------------------------- the socket

def test_a_socket_path_that_is_too_long_ends_it_and_removes_nothing(prepared, tmp_path):
    """A Unix socket's path ends at 107 bytes. The listener doesn't listen somewhere else, and it leaves a file alone
    that it couldn't replace. It says why in one line, without the folder's name, and ends with the code that the unit
    doesn't start again (RestartPreventExitStatus): the same folder would be too long the next time too, and the notice
    that calls stopped working comes once and not after five tries."""
    folder = tmp_path / ("r" * 120)
    (folder / "ios-studio").mkdir(mode=0o755, parents=True)
    (folder / "ios-studio/calls.sock").write_text("somebody's")
    listener = prepared(IOSSTUDIO_RUNTIME_DIR=str(folder))
    ended = run_to_its_end(listener)
    assert (ended.returncode, ended.stdout) == (78, "") and "RestartPreventExitStatus=78\n" in SERVICE, ended
    assert ended.stderr == "the runtime folder's name is too long for a socket in it\n"
    assert (folder / "ios-studio/calls.sock").read_text() == "somebody's"
    assert (folder / "ios-studio").stat().st_mode & 0o777 == 0o755 and len(list((folder / "ios-studio").iterdir())) == 1
    assert list(listener.runtime.iterdir()) == []


def test_stopping_leaves_a_socket_that_isnt_its_own(prepared):
    """Something else is at calls.sock by the time the listener stops: that one's file stays."""
    listener = prepared()
    listener.start()
    assert listener.client().line()["event"] == "state"    # it has taken everybody who came, before it is told to stop
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as other:
        other.bind(str(listener.runtime / "other.sock"))
        theirs = os.stat(listener.runtime / "other.sock").st_ino
        os.replace(listener.runtime / "other.sock", listener.socket)
        listener.proc.send_signal(signal.SIGTERM)
        assert listener.proc.wait(WAIT) == 0
        assert os.stat(listener.socket).st_ino == theirs
