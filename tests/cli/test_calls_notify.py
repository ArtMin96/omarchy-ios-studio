"""What the calls listener tells systemd (sd_notify(3); helper/iosstudio/calls/listener.py: notify_systemd). Its unit is
Type=notify: `systemctl enable --now` returns when the listener says READY=1, and the helper asks the socket right after.
So READY may only be said once a client can connect. A stand-in for systemd's socket is here; one test asks the real one.

"Once a client can connect" isn't a question of time here: the stand-in's queue is filled first, so the listener waits in
the very call that says READY, for as long as the test likes, and what there is at that moment can be looked at."""
from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import signal
import socket
import subprocess

import pytest
import test_calls_unit_limits

from iosstudio.calls import listener as code
from support import ROOT, headless
from support.calls import WAIT, CallsBus, ListenerProcess, until

FILL = b"-"


class Manager:
    """systemd's side of $NOTIFY_SOCKET: a datagram socket at a path, or one with a name only ("@name")."""

    def __init__(self, abstract: bool):
        self.folder = headless.short_folder("notify-")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC)
        if abstract:
            name = f"iosstudio-test-{secrets.token_hex(8)}"
            self.address, self.bound = f"@{name}", f"\0{name}"
        else:
            self.address = self.bound = str(self.folder / "notify")
        self.sock.bind(self.bound)

    def told(self) -> str:
        """The next thing that was said."""
        self.sock.settimeout(WAIT)
        try:
            return self.sock.recv(4096).decode()
        except TimeoutError:
            raise AssertionError("systemd was told nothing") from None

    def silent(self) -> bool:
        self.sock.setblocking(False)
        try:
            return not self.sock.recv(4096)
        except BlockingIOError:
            return True

    def fill(self) -> int:
        """Fill the queue, so that whoever says something next waits until room is made. How many it took."""
        sent = 0
        while True:                                     # a sender has a limit of its own: full is when a new one can't send
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as sender:
                before = sent
                try:
                    while True:
                        sender.sendto(FILL, self.bound)
                        sent += 1
                except BlockingIOError:
                    if sent == before:
                        return sent

    def make_room(self, filled: int) -> None:
        self.sock.settimeout(WAIT)
        assert [self.sock.recv(4096) for _ in range(filled)] == [FILL] * filled       # nothing got in between

    def close(self) -> None:
        self.sock.close()
        shutil.rmtree(self.folder, ignore_errors=True)


@pytest.fixture(params=[False, True], ids=["a path", "a name"])
def manager(request):
    manager = Manager(abstract=request.param)
    yield manager
    manager.close()


class Listener(ListenerProcess):
    """Begun by the test and not waited for: READY says when it is there, or the test holds it at that point."""

    proc = None

    def start(self) -> None:
        pass

    def begin(self) -> None:
        with open(self.log_path, "ab") as out:
            self.proc = subprocess.Popen(self.argv, env=self.env, stdin=subprocess.DEVNULL, stdout=out, stderr=out)


@pytest.fixture
def listener(tmp_path, manager):
    """listener(bus=None, **env): one that tells the stand-in; the demo's without a bus."""
    made = []

    def make(bus: CallsBus | None = None, **env: str) -> Listener:
        folder = tmp_path / f"listener{len(made)}"
        folder.mkdir()
        made.append(Listener(folder, bus, NOTIFY_SOCKET=manager.address, **({} if bus else {"IOSSTUDIO_DEMO": "ready"}), **env))
        return made[-1]
    yield make
    manager.close()                                     # first: one that still waits to say something goes on, and can end
    for one in made:
        if one.proc:
            one.stop()
        shutil.rmtree(one.base, ignore_errors=True)


# ---------------------------------------------------------------- the listener

@pytest.mark.parametrize("real", [False, True], ids=["demo", "real"])
def test_ready_is_said_when_a_client_can_connect(manager, listener, real):
    bus = CallsBus() if real else None                  # skips without dbus-daemon or PyGObject
    try:
        filled = manager.fill()
        one = listener(bus)
        one.begin()                                     # it comes as far as READY and waits there, or it never listens
        until(lambda: one.listens() or one.proc.poll() is not None, "the socket of a listener that hasn't said READY yet")
        assert one.proc.poll() is None, one.log()
        manager.make_room(filled)
        assert manager.told() == "READY=1"
        assert one.client().until(lambda s: s["service"])["event"] == "state"
        assert manager.silent()
    finally:
        if bus:
            bus.close()


def test_what_it_says_from_start_to_end(manager, listener):
    one = listener()
    one.begin()
    assert manager.told() == "READY=1"
    assert one.client().until(lambda s: s["phones"])["service"] == "ready"      # at once: no waiting for the socket
    assert manager.silent()
    one.proc.send_signal(signal.SIGTERM)
    assert manager.told() == "STOPPING=1"
    assert one.proc.wait(WAIT) == 0 and manager.silent()


def test_starting_again_after_an_update_is_no_stop(manager, listener, tmp_path):
    """New code on the same pid: for systemd the service never stopped, and it is ready again when the new code listens."""
    copy = tmp_path / "app/helper"
    shutil.copytree(ROOT / "helper", copy, ignore=shutil.ignore_patterns("__pycache__"))
    one = listener()
    one.argv[one.argv.index(str(ROOT / "helper"))] = str(copy)
    one.begin()
    assert manager.told() == "READY=1"
    module = copy / "iosstudio/calls/protocol.py"
    module.write_text(module.read_text() + "\n# an update\n")
    assert one.client().until(lambda s: s["phones"]) and one.clients[0].line() == {}      # a client came: it looks, and goes
    assert manager.told() == "READY=1"
    assert one.client().until(lambda s: s["phones"]) and one.proc.poll() is None
    one.proc.send_signal(signal.SIGTERM)
    assert manager.told() == "STOPPING=1"
    assert one.proc.wait(WAIT) == 0 and manager.silent()
    assert "starting again" in one.log()


def test_a_manager_that_isnt_there_stops_nothing(tmp_path):
    """NOTIFY_SOCKET names nothing: the listener works as if it had been started by hand."""
    one = ListenerProcess(tmp_path, None, IOSSTUDIO_DEMO="ready", NOTIFY_SOCKET=str(tmp_path / "nothing"))
    try:
        assert one.client().until(lambda s: s["phones"])["service"] == "ready"
    finally:
        assert one.stop() == 0
    assert "Error" not in one.log()


# ---------------------------------------------------------------- under the real systemd

class AsAUnit(ListenerProcess):
    """The demo's listener as a Type=notify service of the user's own systemd, with the unit's limits."""

    def __init__(self, systemd: test_calls_unit_limits.Systemd, *args, **kwargs):
        self.systemd = systemd
        super().__init__(*args, **kwargs)

    def start(self) -> None:
        argv = self.systemd.argv(self.argv, self.env)
        # The unit takes IOSSTUDIO_DEMO away, so that it is never a demo. This one is: the helper starts a demo's listener.
        argv = [arg for arg in argv if not arg.startswith("--property=UnsetEnvironment=")]
        argv.insert(argv.index("--"), "--property=Type=notify")
        self.argv, self.env = argv, self.systemd.env
        super().start()

    def shown(self, name: str) -> str:
        return self.systemd.ctl("show", self.systemd.name, "-p", name, "--value").stdout.strip()

    def stop(self) -> int:
        self.systemd.ctl("stop", self.systemd.name)
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.proc.wait(WAIT)                        # systemd-run --wait: it ends when the service has, with its status
        return super().stop()


def test_the_real_systemd_takes_it_for_started(tmp_path):
    """Type=notify: "active" is what systemd makes of READY=1 and of nothing else; without it the unit stays "activating"
    until systemd gives up on it."""
    systemd = test_calls_unit_limits.Systemd()          # skips without a user manager
    one = AsAUnit(systemd, tmp_path, None, IOSSTUDIO_DEMO="ready")
    try:
        assert one.shown("Type") == "notify"
        until(lambda: one.shown("ActiveState") != "activating", "systemd to hear READY")
        assert (one.shown("ActiveState"), one.shown("SubState")) == ("active", "running"), one.log()
        assert one.client().until(lambda s: s["phones"])["service"] == "ready"
    finally:
        assert one.stop() == 0, one.log()               # systemd-run's: how the service ended
    until(lambda: one.shown("LoadState") == "not-found", "the unit to go")


# ---------------------------------------------------------------- the function

def test_each_message_is_one_datagram(manager, monkeypatch):
    monkeypatch.setenv("NOTIFY_SOCKET", manager.address)
    code.notify_systemd("READY=1")
    code.notify_systemd("STOPPING=1")
    assert [manager.told(), manager.told()] == ["READY=1", "STOPPING=1"] and manager.silent()


@pytest.mark.parametrize("address", [None, ""])
def test_started_by_hand_nothing_is_sent(monkeypatch, address):
    def never(*_args, **_kwargs):
        raise AssertionError("a socket was made")
    monkeypatch.setattr(socket, "socket", never)
    if address is None:
        monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    else:
        monkeypatch.setenv("NOTIFY_SOCKET", address)
    code.notify_systemd("READY=1")


@pytest.mark.parametrize("what", ["nothing there", "a file", "nobody has it open", "another kind of socket", "a name too long",
                                  "a name nobody has"])
def test_a_manager_that_cant_be_reached_is_no_error(monkeypatch, what):
    folder = headless.short_folder("notify-")
    address, kept = str(folder / "notify"), None
    try:
        if what == "a file":
            (folder / "notify").write_text("")
        elif what == "nobody has it open":
            socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).bind(address)       # closed at once, the file stays
        elif what == "another kind of socket":
            kept = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            kept.bind(address)
            kept.listen()
        elif what == "a name too long":
            address = str(folder / ("n" * 200))
        elif what == "a name nobody has":
            address = f"@iosstudio-test-{secrets.token_hex(8)}"
        monkeypatch.setenv("NOTIFY_SOCKET", address)
        open_before = len(os.listdir("/proc/self/fd"))
        for _ in range(50):
            code.notify_systemd("READY=1")
        assert len(os.listdir("/proc/self/fd")) == open_before                  # and no socket is left open
    finally:
        if kept:
            kept.close()
        shutil.rmtree(folder, ignore_errors=True)
