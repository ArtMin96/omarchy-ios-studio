"""The real popup (`qs -n -p calls.qml`) under the real listener, on a compositor without a screen and a private D-Bus with a
fake iPhone. What only the two together can show: closing it with the mouse, a call that comes at that moment, a hang."""
from __future__ import annotations

import os
import signal
import time

import pytest

from support import headless
from support.calls import REAL_QS, CallsBus, ListenerProcess, alive, stream, until

pytestmark = pytest.mark.skipif(bool(headless.missing()), reason=f"needs {headless.missing()}")

ANNA, BEN = "+37499000000", "+14155550123"
CARD = 925, 8, 348, 100                 # where the popup is on the 1280x800 screen
CLOSE = 1248, 42                        # the x in its corner while it rings
QUICK = {"popup.PING_EVERY": 0.2}       # the limits themselves stay as they are


@pytest.fixture(scope="module")
def screen():
    screen = headless.Headless()
    yield screen
    screen.close()


@pytest.fixture
def rig(screen, tmp_path):
    """The listener with the real popup, a client, and the iPhone's side of it."""
    bus = CallsBus()
    listener = None
    try:
        for op, args in (("bluez", {"powered": True, "names": {}}), ("service", {}), ("connect", {})):
            bus.op(op, **args)
        listener = ListenerProcess(tmp_path, bus, QUICK, [stream(50)], qs=REAL_QS, **screen.env,
                                   OMARCHY_PATH=os.environ.get("OMARCHY_PATH", ""))
        yield bus, listener, listener.client()
    finally:
        if listener:
            listener.stop()
            until(lambda: not listener.processes(), "the popup to end", 5)
        bus.close()


def shown(screen) -> bool:
    return max(screen.picture(*CARD)) > 60


def settled(screen, listener) -> int:
    """The popup that is there and goes on answering."""
    until(lambda: shown(screen) and alive(listener.popups()[-1]), "the popup on the screen")
    time.sleep(1.0)
    assert shown(screen) and alive(listener.popups()[-1])
    return listener.popups()[-1]


def test_it_follows_the_calls_and_goes_with_the_last(rig, screen):
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    time.sleep(5)                                   # longer than an answer may take
    assert listener.popups() == [first] and alive(first)
    bus.op("end", call=1)
    until(lambda: not alive(first), "the popup to quit by itself")
    assert not shown(screen) and listener.log() == ""


def test_closed_by_the_user_it_stays_away_until_the_call_ends(rig, screen):
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    mouse = headless.Mouse(screen)
    mouse.click(*CLOSE)
    until(lambda: not alive(first), "the popup to quit")
    bus.op("change", call=1, State="active")
    c.calls("active")
    time.sleep(1)
    assert listener.popups() == [first] and not shown(screen)
    bus.op("end", call=1)
    c.calls()
    bus.op("call", State="incoming", LineIdentification=BEN)
    assert settled(screen, listener) != first
    mouse.close()


@pytest.mark.parametrize("after", [-0.1, 0.0, 0.005, 0.01, 0.02, 0.04, 0.07, 0.1, 0.15, 0.2, 0.3])
def test_a_second_call_around_the_moment_the_popup_closes(rig, screen, after):
    """`after`: seconds between the click and the call. In the same popup or in a new one, that call is shown."""
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    mouse = headless.Mouse(screen)
    mouse.move(*CLOSE)
    time.sleep(0.05)
    if after < 0:
        bus.op("call", State="waiting", LineIdentification=BEN)
        time.sleep(-after)
    mouse.press()
    if after >= 0:
        time.sleep(after)
        bus.op("call", State="waiting", LineIdentification=BEN)
    c.calls("incoming", "waiting")
    if after >= 0:                                  # before the click it is one of those the user closed, or not yet drawn
        settled(screen, listener)
    assert len(listener.popups()) <= 2 and not [e for e in bus.op("log") if e[0] == "notify"]
    assert "ended with" not in listener.log()       # nothing of this counted as a crash
    assert alive(first) or len(listener.popups()) == 2 or after < 0
    mouse.close()


def test_a_real_popup_that_hangs_is_replaced(rig, screen):
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    os.kill(first, signal.SIGSTOP)
    until(lambda: len(listener.popups()) == 2, "another popup")
    assert not alive(first)
    settled(screen, listener)
