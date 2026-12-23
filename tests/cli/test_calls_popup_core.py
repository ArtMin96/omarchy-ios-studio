"""The calls popup can leave no core dump, whoever started its listener. A core of it holds the caller's name, number and
photo, and would be written to disk. The unit says LimitCORE=0, but a listener that was started by hand, by a test or by a
later way of starting it has the limit of whoever started it. One place starts the popup: the listener (calls/popup.py),
as its child, so the limit that the listener takes for itself is the popup's too. This reads it from the popup's process.
"""
from __future__ import annotations

import resource
from pathlib import Path

import pytest
from test_calls_listener import ANNA

from support.calls import CallsBus, ListenerProcess, until


def core_limit(pid: int) -> list[str]:
    """[soft, hard] as the kernel has them for that process."""
    [line] = [line for line in Path(f"/proc/{pid}/limits").read_text().splitlines() if line.startswith("Max core file size")]
    return line.split()[4:6]


@pytest.fixture
def cores_allowed():
    """Started from a process that may dump cores, as much as this one can be made to: else the test proves nothing."""
    soft, hard = resource.getrlimit(resource.RLIMIT_CORE)
    if hard == 0:
        pytest.skip("this process can't allow core dumps")
    resource.setrlimit(resource.RLIMIT_CORE, (hard, hard))
    yield
    resource.setrlimit(resource.RLIMIT_CORE, (soft, hard))


def test_the_popup_of_a_listener_started_by_anyone_leaves_no_core_dump(cores_allowed, tmp_path):
    bus = CallsBus()
    listener = None
    try:
        for op, args in (("bluez", {"powered": True, "names": {}}), ("service", {}), ("connect", {})):
            bus.op(op, **args)
        listener = ListenerProcess(tmp_path, bus)
        bus.op("call", State="incoming", LineIdentification=ANNA)
        popup = until(listener.popups, "the popup")[-1]
        assert core_limit(popup) == ["0", "0"]
    finally:
        if listener:
            listener.stop()
            until(lambda: not listener.processes(), "the popup to end", 5)
        bus.close()
