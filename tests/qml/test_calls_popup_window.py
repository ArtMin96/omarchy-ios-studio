"""The calls popup's own window, really started: `qs -n -p calls.qml` on a compositor without a screen
(support/headless.py), against a stand-in for the listener (support/calls_socket.py) and with the stand-ins for Omarchy's
UI kit (tests/support/qml/qs). So it needs no Omarchy, no phone and no Bluetooth, and runs in CI's QML job.

What only the real window can show: it starts and finds the socket where the helper puts it, a ringing call is on the
screen where the mouse reaches its buttons, it is dragged and stays where it was dropped (also in the next popup), a
double click puts it back, and it ends with the exit code the listener reads.

Nothing here waits a fixed time: every step waits for what the popup shows on the screen (a picture of it), tells the
listener, or writes. A click on a button is repeated until it is taken, because the popup takes none in the first
400 ms after anything on it changed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from unittest import mock

import pytest

from iosstudio.calls import protocol
from support import ROOT, headless
from support.calls_socket import CallsSocket, call

MISSING = headless.missing(kit=False)
REQUIRED = os.environ.get("IOSSTUDIO_TESTS_QML") == "required"          # CI: without the tools it fails, not skips
pytestmark = pytest.mark.skipif(bool(MISSING) and not REQUIRED, reason=f"needs {MISSING}")

WAIT = 30                               # seconds: an upper bound for a slow machine
SCREEN = 1280, 800                      # support/headless.py
GAP, PAD = 5, 12                        # the stand-in kit's Style.gapsOut, and the card's padding (Theme.tilePadding)
CARD = 352                              # the card's width
HOME = SCREEN[0] - GAP - CARD, GAP      # its top left corner where it starts: the top right corner of the screen
RINGING = {"number": "+15550100", "name": "Test Caller"}
BROKEN = ("TypeError", "ReferenceError", "ERROR", "is not a type", "Unable to assign", "Cannot assign")


def until(check, what: str, limit: float = WAIT):
    """Poll `check` until it gives something true, and return that."""
    end = time.monotonic() + limit
    while not (value := check()):
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)
    return value


def socket_for(env: dict[str, str]) -> Path:
    """Where the helper's listener binds its socket in this environment."""
    with mock.patch.dict(os.environ, env, clear=True):
        return protocol.socket_path()


def spots(box: tuple[int, int, int, int]) -> dict[str, tuple[float, float]]:
    """Where to click on a ringing call's card that stands at `box` (not at the bottom of the screen, where it is
    drawn the other way up): the two buttons at its end, and above them the caller with the x at the right."""
    left, top, right, bottom = box
    row = bottom - PAD - 16                                 # Decline and Answer are 32 high
    head = (top + bottom - PAD * 2 - 32) / 2                # the middle of what is above them
    return {"answer": (right - PAD - 76, row), "close": (right - PAD - 14, head), "caller": ((left + right) / 2, head)}


def compositor(outputs: int = 1) -> headless.Headless:
    assert not MISSING, f"the popup's window needs {MISSING} (IOSSTUDIO_TESTS_QML=required)"
    return headless.Headless(outputs)


@pytest.fixture(scope="module")
def screen():
    screen = compositor()
    yield screen
    screen.close()


@pytest.fixture(scope="module")
def config(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The app's folder as Quickshell reads it, with the stand-in kit where install.sh links Omarchy's."""
    root = tmp_path_factory.mktemp("popup")
    for name in ("calls.qml", "components", "core", "lib", "services"):
        (root / name).symlink_to(ROOT / name)
    for name in ("Commons", "Ui"):
        (root / name).symlink_to(ROOT / "tests/support/qml/qs" / name)
    return root / "calls.qml"


class Desk:
    """The screen, the mouse, and what a test starts on them: listeners and popups, all ended in close()."""

    def __init__(self, screen: headless.Headless, config: Path, tmp: Path):
        self.screen, self.config, self.tmp = screen, config, tmp
        self.mouse = headless.Mouse(screen, *SCREEN)
        self.folder = headless.short_folder("c")            # IOSSTUDIO_RUNTIME_DIR of this test
        self.state = tmp / "state/ios-studio/calls-popup.json"
        self.log = tmp / "popup.log"
        self._listeners: list[CallsSocket] = []
        self._popups: list[subprocess.Popen] = []

    def env(self, **more: str) -> dict[str, str]:
        """What the listener and the popup it starts run with. Without `more`, the folder is named."""
        return {**self.screen.env, **(more if more else {"IOSSTUDIO_RUNTIME_DIR": str(self.folder)})}

    def listener(self, **more: str) -> CallsSocket:
        calls = CallsSocket(socket_for(self.env(**more))).__enter__()
        self._listeners.append(calls)
        return calls

    def popup(self, **more: str) -> subprocess.Popen:
        env = {"PATH": "/usr/bin", "HOME": str(self.tmp / "home"), "LANG": "C.UTF-8", **self.env(**more),
               **{f"XDG_{name}_HOME": str(self.tmp / name.lower()) for name in ("STATE", "CONFIG", "CACHE", "DATA")}}
        with self.log.open("ab") as log:
            popup = subprocess.Popen(["/usr/bin/qs", "-n", "-p", str(self.config)], env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT)
        self._popups.append(popup)
        return popup

    def until(self, check, what: str):
        try:
            return until(check, what)
        except AssertionError as e:
            raise AssertionError(f"{e}; on the screen: {self.screen.box()}; the popup said:\n{self.said()[-3000:]}") from None

    def again(self, act, check, what: str, every: float = 1.0):
        """Do `act` until `check` holds; `every`: how long one try may take to show."""
        def tried():
            act()
            end = time.monotonic() + every
            while not (value := check()) and time.monotonic() < end:
                time.sleep(0.02)
            return value
        return self.until(tried, what)

    def shown(self) -> tuple[int, int, int, int]:
        """Where the popup is: the same in two pictures in a row."""
        return self.until(lambda: (box := self.screen.box()) and box == self.screen.box() and box, "the popup on the screen")

    def at(self, box: tuple[int, int, int, int]) -> None:
        self.until(lambda: self.screen.box() == box, f"the popup at {box}")

    def click(self, where: tuple[float, float], check, what: str, every: float = 0.5):
        """Click until it is taken. More than a double click's time (0.4 s) apart, so every one is a click of its own."""
        def click():
            self.mouse.move(*where)
            self.mouse.press()
        return self.again(click, check, what, every)

    def asked(self, calls: CallsSocket, what: str) -> list[dict]:
        return [{k: v for k, v in cmd.items() if k != "id"} for cmd in list(calls.commands) if cmd["cmd"] == what]

    def place(self) -> dict | None:
        """The place the popup wrote for this screen."""
        try:
            return json.loads(self.state.read_text())["places"]["HEADLESS-1"]
        except (OSError, ValueError, KeyError):
            return None

    def ended(self, popup: subprocess.Popen) -> int:
        try:
            return popup.wait(WAIT)
        except subprocess.TimeoutExpired:
            raise AssertionError(f"the popup didn't end; it said:\n{self.said()[-3000:]}") from None

    def said(self) -> str:
        return self.log.read_text(errors="replace") if self.log.exists() else ""

    def close(self) -> None:
        for popup in self._popups:
            if popup.poll() is None:
                popup.terminate()
        for popup in self._popups:
            try:
                popup.wait(5)
            except subprocess.TimeoutExpired:
                popup.kill()
                popup.wait()
        for calls in self._listeners:
            calls.__exit__(None, None, None)
        self.mouse.close()
        shutil.rmtree(self.folder, ignore_errors=True)
        until(lambda: self.screen.box() is None, "an empty screen for the next test")

    def errors(self) -> list[str]:
        """What calls.qml itself got wrong while it ran, as Quickshell says it."""
        return [line for line in self.said().splitlines() if any(word in line for word in BROKEN)]


@pytest.fixture
def desk(screen, config, tmp_path):
    desk = Desk(screen, config, tmp_path)
    try:
        yield desk
    finally:
        desk.close()
    assert not desk.errors(), "calls.qml has errors:\n" + "\n".join(desk.errors()[:20])


def ringing(desk: Desk, **env: str) -> tuple[CallsSocket, subprocess.Popen, tuple[int, int, int, int]]:
    """A call rings and its popup is on the screen: the listener, the popup and where it is."""
    calls = desk.listener(**env)
    calls.set(calls=[call("c1", "incoming", **RINGING)])
    popup = desk.popup(**env)
    return calls, popup, desk.shown()


# ------------------------------------------------------------ start, the call, the end

def test_a_ringing_call_is_shown_answered_and_followed_to_its_end(desk):
    calls, popup, box = ringing(desk)
    assert box[:3] == (*HOME, SCREEN[0] - GAP)                       # the card, with the gap to the top right corner
    desk.click(spots(box)["answer"], lambda: desk.asked(calls, "answer"), "Answer to take the click")
    assert desk.asked(calls, "answer") == [{"cmd": "answer", "call": "c1"}]
    # the stand-in listener made it active: the slim pill, still in its corner
    pill = desk.until(lambda: (b := desk.screen.box()) and b[3] - b[1] < 60 and b == desk.screen.box() and b, "the pill")
    assert pill[1:3] == (GAP, SCREEN[0] - GAP) and pill[0] > HOME[0]
    # a click on the pill's caller opens the card again
    caller = pill[0] + 60, (pill[1] + pill[3]) / 2
    card = desk.click(caller, lambda: (b := desk.screen.box()) and b[3] - b[1] > 60 and b, "the pill to open")
    assert card[:3] == (*HOME, SCREEN[0] - GAP)
    calls.set(calls=[])                                              # the iPhone hung up
    assert desk.ended(popup) == 0                                    # after "Call ended", by itself
    assert desk.screen.box() is None


def test_the_x_names_the_call_to_the_listener_and_the_popup_goes(desk):
    calls, popup, box = ringing(desk)
    desk.click(spots(box)["close"], lambda: desk.asked(calls, "hide"), "the x to take the click")
    assert desk.asked(calls, "hide") == [{"cmd": "hide", "calls": ["c1"]}]
    assert desk.ended(popup) == 0
    assert desk.screen.box() is None and desk.asked(calls, "answer") == []


def test_without_a_listener_it_gives_up_and_says_so(desk):
    """No socket at all: nothing is shown, and the exit code isn't the one of a popup that was closed."""
    popup = desk.popup()
    assert desk.ended(popup) == 1
    assert desk.screen.box() is None


def test_a_listener_without_a_call_is_left_at_once(desk):
    calls = desk.listener()                                          # its first state has no call
    popup = desk.popup()
    assert desk.ended(popup) == 0
    assert desk.screen.box() is None and list(calls.commands) == []


def test_with_two_screens_and_nobody_to_say_which_has_the_focus_it_is_shown_anyway(config, tmp_path):
    """The popup asks Hyprland for the focused screen. Here nobody answers: it must not wait for that."""
    screens = compositor(outputs=2)
    desk = None
    try:
        desk = Desk(screens, config, tmp_path)
        calls = desk.listener()
        calls.set(calls=[call("c1", "incoming", **RINGING)])
        popup = desk.popup()
        box = desk.until(lambda: screens.box(width=SCREEN[0] * 2), "the popup on one of the screens")
        assert box[1] == GAP and box[2] - box[0] <= CARD and popup.poll() is None

        def answered():
            calls.send_raw('{"event": "ping"}\n')
            return desk.asked(calls, "alive")
        desk.until(answered, "the popup's answer to a ping")
        assert not desk.errors()
    finally:
        if desk:
            desk.close()
        screens.close()


# ------------------------------------------------------------ the socket: where the helper puts it

@pytest.mark.parametrize("env", [
    {"IOSSTUDIO_RUNTIME_DIR": "{folder}"},
    {},                                                              # $XDG_RUNTIME_DIR/ios-studio
    {"IOSSTUDIO_DEMO_CALLS": "1"},                                   # a demo keeps out of the real listener's folder
    {"IOSSTUDIO_DEMO": "ready"},
    {"IOSSTUDIO_RUNTIME_DIR": "{folder}", "IOSSTUDIO_DEMO_CALLS": "1"},      # also in a named folder
], ids=["named folder", "runtime folder", "calls demo", "app demo", "named folder in a demo"])
def test_the_popup_looks_for_the_socket_where_the_helper_puts_it(desk, env):
    """services/CallSocket.qml and helper/iosstudio/calls/protocol.py each have the rule: the listener binds where the
    helper says, the popup must come. (Without XDG_RUNTIME_DIR no window can be made, so that case isn't one.)"""
    env = {name: value.format(folder=desk.folder) for name, value in env.items()}
    env.setdefault("XDG_RUNTIME_DIR", desk.screen.env["XDG_RUNTIME_DIR"])    # desk.env(): as given, nothing added
    calls, popup, box = ringing(desk, **env)
    assert Path(calls.path).parent.name in ("ios-studio", "ios-studio-demo")         # a folder of its own, everywhere
    assert (Path(calls.path).parent.parent == desk.folder) == ("IOSSTUDIO_RUNTIME_DIR" in env)
    assert box[:2] == HOME

    def answered():
        calls.send_raw('{"event": "ping"}\n')                       # the listener's "do you still work?"
        return desk.asked(calls, "alive")
    assert desk.until(answered, "the popup's answer to a ping")[0] == {"cmd": "alive", "seq": 1}


# ------------------------------------------------------------ dragged, dropped, and the saved place

def drop_box(place: dict, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Where a popup of this size stands at a place (lib/Calls.js boxOf, on a screen that has room)."""
    left = SCREEN[0] - GAP - place["x"] - size[0] if place["right"] else GAP + place["x"]
    top = SCREEN[1] - GAP - place["y"] - size[1] if place["bottom"] else GAP + place["y"]
    return left, top, left + size[0], top + size[1]


DROPS = {       # how far the mouse goes with it -> the place that is kept
    "to the left edge": ((-1000, 200), {"right": False, "bottom": False, "x": 0, "y": 200}),
    "into the bottom right corner": ((100, 700), {"right": True, "bottom": True, "x": 0, "y": 0}),
    "somewhere in the middle": ((-400, 300), {"right": True, "bottom": False, "x": 400, "y": 300}),
}


def drag(desk: Desk, box: tuple[int, int, int, int], by: tuple[int, int], check, what: str) -> None:
    """Take the popup at its caller and let it go `by` further."""
    start = spots(box)["caller"]
    desk.again(lambda: desk.mouse.drag(start, (start[0] + by[0], start[1] + by[1])), check, what, every=5.0)


@pytest.mark.parametrize("name", list(DROPS))
def test_dragged_and_dropped_it_stays_there(desk, name):
    by, place = DROPS[name]
    calls, popup, box = ringing(desk)
    size = box[2] - box[0], box[3] - box[1]
    there = drop_box(place, size)
    drag(desk, box, by, lambda: desk.screen.box() == there and desk.place() == place, f"the popup at {there}")
    assert popup.poll() is None and list(calls.commands) == []       # a drag is no click: nothing was pressed


def test_while_it_is_held_it_follows_the_mouse_and_a_short_way_snaps_back(desk):
    calls, popup, box = ringing(desk)
    start, by = spots(box)["caller"], (-10, 10)
    held = box[0] + by[0], box[1] + by[1], box[2] + by[0], box[3] + by[1]

    def take():
        desk.mouse.button(False)                                     # of a try before
        desk.mouse.move(*start)
        desk.mouse.button(True)
        desk.mouse.move(start[0] + by[0], start[1] + by[1])
    desk.again(take, lambda: desk.screen.box() == held, f"the popup under the mouse at {held}", every=5.0)
    desk.mouse.button(False)
    desk.at(box)                                                     # that near to its corner, it goes back there
    # it works again where it is, and there was nothing to keep
    desk.click(spots(box)["close"], lambda: desk.asked(calls, "hide"), "the x after the drag")
    assert desk.place() is None and desk.asked(calls, "answer") == []
    assert desk.ended(popup) == 0


def test_the_next_popup_opens_where_the_last_was_left(desk):
    by, place = DROPS["to the left edge"]
    calls, first, box = ringing(desk)
    there = drop_box(place, (box[2] - box[0], box[3] - box[1]))
    drag(desk, box, by, lambda: desk.screen.box() == there and desk.place() == place, f"the popup at {there}")
    # it works where it is now: the x is at the card's right end there too
    desk.click(spots(there)["close"], lambda: desk.asked(calls, "hide"), "the x at the new place")
    assert desk.ended(first) == 0
    second = desk.popup()                                            # the same call, shown again
    assert desk.shown() == there
    assert second.poll() is None and desk.place() == place


def test_a_double_click_puts_it_back_in_its_corner(desk):
    by, place = DROPS["somewhere in the middle"]
    calls, popup, box = ringing(desk)
    there = drop_box(place, (box[2] - box[0], box[3] - box[1]))
    drag(desk, box, by, lambda: desk.screen.box() == there and desk.place() == place, f"the popup at {there}")

    def twice():
        desk.mouse.move(*spots(there)["caller"])
        desk.mouse.double()
    desk.again(twice, lambda: desk.screen.box() == box, "the popup back in the top right corner")
    assert desk.place() == {"right": True, "bottom": False, "x": 0, "y": 0}
    assert popup.poll() is None and list(calls.commands) == []
