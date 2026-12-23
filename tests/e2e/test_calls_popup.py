"""The real popup (`qs -n -p calls.qml`) under the real listener, on a compositor without a screen and a private D-Bus with a
fake iPhone. What only the two together can show: closing it with the mouse, a call that comes at that moment, a hang.

No step waits a fixed time for something to happen: each one waits for what the screen shows, what the listener says or
which processes there are. "It stays" is the same thing seen for a second without a gap, and "it doesn't come" is looked
at after a pause that can only be too short to notice, never too long. A click on the x is repeated until it is taken:
the popup takes none in the first 400 ms after anything on it changed."""
from __future__ import annotations

import os
import signal
import time

import pytest

from iosstudio.calls import popup as limits
from support import headless
from support.calls import REAL_QS, CallsBus, ListenerProcess, alive, stream, until

pytestmark = pytest.mark.skipif(bool(headless.missing()), reason=f"needs {headless.missing()}")

ANNA, BEN = "+37499000000", "+14155550123"
CARD = 925, 8, 348, 100                 # where the popup is on the 1280x800 screen
CLOSE = 1248, 42                        # the x in its corner while it rings
QUICK = {"popup.PING_EVERY": 0.2}       # the limits themselves stay as they are
WAIT = 30                               # seconds: an upper bound for a slow machine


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
            until(lambda: not listener.processes(), "the popup to end", WAIT)
        bus.close()


@pytest.fixture
def mouse(screen):
    mouse = headless.Mouse(screen)
    yield mouse
    mouse.close()


def shown(screen) -> bool:
    return max(screen.picture(*CARD)) > 60


def held(look, what: str, quiet: float = 1.0):
    """Poll `look` until it has given the same thing, other than None, for `quiet` seconds without a gap, and return that.
    What is still on its way in or out only makes this take longer."""
    end = time.monotonic() + WAIT
    seen, since = None, 0.0
    while True:
        now = look()
        if now is None or now != seen:
            seen, since = now, time.monotonic()
        elif time.monotonic() - since >= quiet:
            return seen
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}; the popups: {seen}")
        time.sleep(0.02)


def settled(screen, listener) -> int:
    """The popup that is on the screen and stays: the last one that was started, still running."""
    def there() -> int | None:
        last = (listener.popups() or [None])[-1]
        return last if last and alive(last) and shown(screen) else None
    return held(there, "a popup that stays on the screen")


def rested(screen, listener) -> int:
    """How it ends once nothing changes any more: the popup that stays on the screen, or 0 when none is left."""
    def now() -> int | None:
        started = listener.popups()
        if shown(screen):
            return started[-1] if alive(started[-1]) else None
        return None if any(map(alive, started)) else 0
    return held(now, "the popups to come to rest")


def close(mouse, taken, what: str) -> None:
    """Click the x until `taken`. More than a double click's time (0.4 s) apart, so every one is a click of its own."""
    def click():
        mouse.move(*CLOSE)
        mouse.press()
        end = time.monotonic() + 0.5
        while not (done := taken()) and time.monotonic() < end:
            time.sleep(0.02)
        return done
    until(click, what, WAIT)


def test_it_follows_the_calls_and_goes_with_the_last(rig, screen):
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    time.sleep(limits.ANSWER_TIME + 1)              # longer than an answer may take: one that hung would be replaced by now
    assert listener.popups() == [first] and alive(first)
    bus.op("end", call=1)
    until(lambda: not alive(first), "the popup to quit by itself", WAIT)
    assert not shown(screen) and listener.log() == ""


def test_closed_by_the_user_it_stays_away_until_the_call_ends(rig, screen, mouse):
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    close(mouse, lambda: not alive(first), "the popup to quit")
    bus.op("change", call=1, State="active")
    c.calls("active")
    time.sleep(1)                                   # it doesn't come back: a pause can only be too short to notice
    assert listener.popups() == [first] and not shown(screen)
    bus.op("end", call=1)
    c.calls()
    bus.op("call", State="incoming", LineIdentification=BEN)
    assert settled(screen, listener) != first


def unharmed(bus, listener) -> None:
    """Whatever came first: at most one more popup, no notification instead of one, and nothing counted as a crash."""
    assert len(listener.popups()) <= 2 and not [e for e in bus.op("log") if e[0] == "notify"]
    assert "ended with" not in listener.log()


@pytest.mark.parametrize("gone", [False, True], ids=["while it closes", "when it has quit"])
def test_a_second_call_after_the_popup_was_closed_is_shown(rig, screen, mouse, gone):
    """The popup can't have shown the second call when it was closed: that call only comes once the click is seen to be
    taken (the card fades), or once the popup's process has ended. So it is not one of those the user closed."""
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    close(mouse, (lambda: not alive(first)) if gone else (lambda: not shown(screen)), "the x to take the click")
    bus.op("call", State="waiting", LineIdentification=BEN)
    c.calls("incoming", "waiting")
    last = settled(screen, listener)                # in the same popup or in a new one
    assert last == first or listener.popups() == [first, last]
    assert not gone or last != first
    unharmed(bus, listener)


@pytest.mark.parametrize("first_comes", ["the call", "the click"])
def test_a_second_call_at_the_moment_of_the_click(rig, screen, mouse, first_comes):
    """Nobody can tell from outside what the popup knew when it took the click, so both ends are right: the second call is
    on the screen, or the user closed a popup that showed it and none is left. Never a popup that was started and is gone."""
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    mouse.move(*CLOSE)
    if first_comes == "the call":
        bus.op("call", State="waiting", LineIdentification=BEN)
        mouse.press()
    else:
        mouse.press()
        bus.op("call", State="waiting", LineIdentification=BEN)
    c.calls("incoming", "waiting")
    last = rested(screen, listener)
    assert last or listener.popups() == [first]
    unharmed(bus, listener)


def test_a_real_popup_that_hangs_is_replaced(rig, screen):
    bus, listener, c = rig
    bus.op("call", State="incoming", LineIdentification=ANNA)
    first = settled(screen, listener)
    os.kill(first, signal.SIGSTOP)
    until(lambda: len(listener.popups()) == 2, "another popup", WAIT)
    assert not alive(first)
    assert settled(screen, listener) != first
