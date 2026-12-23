"""No core dump of the calls listener, or of anything it starts, whoever started the listener.

SECURITY.md says that the service and the popup leave none: a core dump of the popup holds the caller, one of the
listener everybody the iPhone knows. The unit says LimitCORE=0, but a listener also runs without the unit: a demo's, and
one that is started by hand. So the listener sets the limit itself, first thing (listener.no_core_dumps), and what it
starts gets it from there. Here: the real listener as a process that was started where core dumps are allowed."""
from __future__ import annotations

import resource
import socket
import struct
from pathlib import Path

import pytest

from iosstudio.features.calls import unit
from support import helper_json, isolated_env
from support.calls import CallsBus, ListenerProcess, stream, until
from support.short_dir import short_dir

CALLER = "+37499000000"
NONE = ("0", "0")           # soft and hard: what is started from there can't raise it again


def core_limit(pid: int) -> tuple[str, str]:
    """`Max core file size` of a process, as the kernel has it: (soft, hard)."""
    [line] = [line for line in Path(f"/proc/{pid}/limits").read_text().splitlines() if line.startswith("Max core file size")]
    soft, hard = line.split()[4:6]
    return soft, hard


@pytest.fixture
def dumps_allowed():
    """What this test starts may leave a core dump, as far as the limits that it inherits go."""
    soft, hard = resource.getrlimit(resource.RLIMIT_CORE)
    if hard == 0:
        pytest.skip("core dumps are off for everything that this test run starts")
    resource.setrlimit(resource.RLIMIT_CORE, (hard, hard))
    yield
    resource.setrlimit(resource.RLIMIT_CORE, (soft, hard))


def test_a_listener_that_no_unit_started_and_all_it_starts(dumps_allowed, tmp_path):
    bus = CallsBus()
    listener = None
    try:
        bus.op("bluez")
        bus.op("service")
        bus.op("connect")
        listener = ListenerProcess(tmp_path, bus, streams=[stream(50)])
        assert core_limit(listener.proc.pid) == NONE
        client = listener.client()
        bus.op("call", State="active", LineIdentification=CALLER)
        bus.op("sound", state="active")
        client.until(lambda s: s["calls"] and s["phones"][0]["audio"])
        [popup] = until(listener.popups, "the popup")
        assert core_limit(popup) == NONE
        started = until(lambda: len(found := listener.processes()) >= 2 and found, "the popup and pw-dump")
        assert {pid: core_limit(pid) for pid in started} == dict.fromkeys(started, NONE)
    finally:
        if listener:
            listener.stop()
        bus.close()


def test_a_demos_listener(dumps_allowed, tmp_path):
    """The one that `calls enable` starts in a demo: the helper forks it, no unit is there."""
    base = short_dir("d-")
    env = isolated_env(tmp_path, IOSSTUDIO_DEMO="ready", IOSSTUDIO_RUNTIME_DIR=str(base), PATH="/usr/bin:/bin")
    env.pop("IOSSTUDIO_DEMO_CALLS", None)
    try:
        on = helper_json("calls", "enable", env=env)
        assert on["ok"] and on["data"]["running"], on
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.connect(str(base / "ios-studio-demo/calls.sock"))
            pid = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
            assert core_limit(pid) == NONE                  # while the connection is open: this very process
    finally:
        assert helper_json("calls", "disable", env=env)["ok"]


def test_both_units_say_it_too():
    """The second barrier, and the only one for the unit that says that calls stopped working."""
    assert "LimitCORE=0\n" in unit.SERVICE and "LimitCORE=0\n" in unit.GAVE_UP_SERVICE
    assert "LimitCORE=0" in unit.text().splitlines() and "LimitCORE=0" in unit.gave_up_text().splitlines()
