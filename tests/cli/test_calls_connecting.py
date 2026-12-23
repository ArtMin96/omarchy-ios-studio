"""Connecting an iPhone for calls, with the listener as a process on a private D-Bus (support/fake_telephony.py is BlueZ
and PipeWire): one attempt per iPhone that everyone shares, what BlueZ's "in progress" leads to, the state's `connecting`
field, and a list of phones that fails (helper/iosstudio/calls/telephony.py, docs/calls-protocol.md)."""
from __future__ import annotations

import pytest

from support.calls import IPHONE, CallsBus, ListenerProcess, until

A_PHONE = {"Paired": True, "Alias": "Alex's iPhone", "Class": 0x7A020C, "Icon": "phone", "Modalias": "bluetooth:v004Cp7A07dE601"}
HANDSFREE = "0000111f-0000-1000-8000-00805f9b34fb"
TRIED = ["bluetooth", "ConnectProfile", IPHONE, HANDSFREE]
BUSY = ["org.bluez.Error.InProgress", "br-connection-busy"]
OUT_OF_RANGE = ["org.bluez.Error.Failed", "br-connection-page-timeout"]
NO_ANSWER = ["org.freedesktop.DBus.Error.Failed", "the session is busy"]
NEVER = 600.0           # seconds: a wait that no test sits through


@pytest.fixture
def bus():
    bus = CallsBus()
    yield bus
    bus.close()


@pytest.fixture
def listen(bus, tmp_path):
    """listen(**tune): the listener on the bus as it is. `tune` is in seconds, telephony.py's names in lower case. The
    grace is endless unless a test sets it; with 0 the listener's own attempt begins in the loop turn that sends the
    state line with `connected`, so before anything a test does after it read that line."""
    started = []

    def run(**tune):
        tune = {"grace": NEVER, **tune}
        listener = ListenerProcess(tmp_path, bus, {f"telephony.{name.upper()}": value for name, value in tune.items()})
        started.append(listener)
        return listener
    yield run
    for listener in started:
        listener.stop()
        assert "Traceback" not in listener.log() and "AA" not in listener.log() and "Alex" not in listener.log(), listener.log()


@pytest.fixture
def setup(bus, listen):
    """setup(before, appears=…, device=…, **tune): BlueZ, with an iPhone when `device` is given (its properties on top
    of a paired one's), PipeWire without a phone, `before()`, then the listener and a client that knows of the iPhone."""
    def run(before=None, appears=True, device=None, **tune):
        bus.op("bluez")
        bus.op("appears", on=appears)
        if device is not None:
            bus.op("device", **{**A_PHONE, **device})
        bus.op("service")
        if before:
            before()
        listener = listen(**tune)
        client = listener.client()
        client.until(lambda s: s["service"] == "ready" and s["computer"] and (device is None or s["iphone"] != "none"))
        return listener, client
    return run


def refused(reply) -> tuple[str, str]:
    assert reply["ok"] is False
    return reply["error"]["code"], reply["error"]["message"]


def begun(client) -> None:
    """The commands this client sent before are being carried out: one connection's commands start in the order they
    came, so the answer to another one means that those have started."""
    assert refused(client.command("nothing"))[0] == "bad-args"


def one_at_a_time(bus) -> None:
    """BlueZ as it is: while it connects an iPhone, a second request for that iPhone is told "in progress"."""
    bus.op("hang", methods=["ConnectProfile"])
    bus.op("busy", methods=["ConnectProfile"])


def waits(bus, calls: int = 1) -> None:
    until(lambda: bus.op("held") == calls, f"{calls} call(s) that the fake holds back")


# ---------------------------------------------------------------- one attempt, shared

def test_connect_gets_the_answer_of_the_attempt_that_runs_already(bus, setup):
    """The listener's own attempt is on its way when the user clicks. BlueZ would tell a second one "in progress" and
    never say how the first ended, so the click waits for the first one's answer."""
    listener, c = setup(lambda: one_at_a_time(bus), device={"Connected": True}, grace=0)
    waits(bus)
    asked = c.send("connect")
    begun(c)
    bus.op("release", error=OUT_OF_RANGE)
    code, said = refused(c.reply(asked))
    assert code == "failed" and "connected, but not for calls" in said
    assert bus.op("log") == [TRIED]
    assert listener.log().count("connecting for calls failed: org.bluez.Error.Failed") == 1


def test_the_listeners_attempt_joins_the_one_a_click_started(bus, setup):
    listener, c = setup(lambda: one_at_a_time(bus), device={}, grace=0)
    asked = c.send("connect")
    waits(bus)
    bus.op("device", Connected=True)             # BlueZ reached it; hands-free is still being set up
    c.until(lambda s: s["iphone"] == "connected")
    bus.op("release", error=OUT_OF_RANGE)
    code, said = refused(c.reply(asked))
    assert code == "failed" and "couldn't be reached" in said
    c.until(lambda s: not s["connecting"])
    assert bus.op("log") == [TRIED] and listener.log().count("connecting for calls failed") == 1


# ---------------------------------------------------------------- somebody else's attempt

def test_connect_asks_again_while_somebody_else_connects_the_iphone(bus, setup):
    """PipeWire or a Bluetooth panel is at it. BlueZ doesn't say when that is over, so it is asked again."""
    _, c = setup(lambda: bus.op("script", method="ConnectProfile", errors=[BUSY, BUSY, OUT_OF_RANGE]), device={}, again=0.01)
    code, said = refused(c.command("connect"))
    assert code == "failed" and "couldn't be reached" in said
    assert bus.op("log") == [TRIED] * 3


def test_connect_gets_through_after_somebody_elses_attempt(bus, setup):
    _, c = setup(lambda: bus.op("script", method="ConnectProfile", errors=[BUSY]), device={}, again=0.01)
    assert c.command("connect")["ok"]
    c.until(lambda s: s["iphone"] == "ready" and not s["connecting"])
    assert bus.op("log") == [TRIED] * 2


def test_the_other_attempt_brings_the_iphone(bus, setup):
    """It is there for calls: nothing is left to ask BlueZ for, however long it would have been busy."""
    _, c = setup(lambda: bus.op("fail", methods={"ConnectProfile": BUSY}), device={}, again=NEVER, connect_timeout=2 * NEVER)
    asked = c.send("connect")
    until(lambda: bus.op("log") == [TRIED], "the attempt")
    bus.op("connect")
    assert c.reply(asked)["ok"]
    c.until(lambda s: s["iphone"] == "ready" and not s["connecting"])
    assert bus.op("log") == []


def test_bluez_that_stays_busy_is_given_up(bus, setup):
    """Only the time limit ends it, and then it is the iPhone that didn't answer."""
    _, c = setup(lambda: bus.op("fail", methods={"ConnectProfile": BUSY}), device={}, again=0.01, connect_timeout=0.2)
    code, said = refused(c.command("connect"))
    assert code == "timeout" and "didn't answer" in said
    c.until(lambda s: not s["connecting"])
    assert TRIED in bus.op("log")


def test_the_listeners_own_attempt_asks_again_too(bus, setup):
    """After the grace PipeWire may still be connecting the iPhone's other profiles."""
    _, c = setup(lambda: bus.op("script", method="ConnectProfile", errors=[BUSY, BUSY]), device={"Connected": True},
                 grace=0, again=0.01)
    c.until(lambda s: s["iphone"] == "ready" and not s["connecting"])
    assert bus.op("log") == [TRIED] * 3


# ---------------------------------------------------------------- what went away meanwhile is the reason

def test_bluetooth_turned_off_while_connecting(bus, setup):
    _, c = setup(lambda: bus.op("hang", methods=["ConnectProfile"]), device={})
    asked = c.send("connect")
    waits(bus)
    bus.op("power", on=False)
    bus.op("release", error=["org.bluez.Error.Failed", "br-connection-canceled"])
    assert refused(c.reply(asked)) == ("failed", "Bluetooth is off.")


def test_the_sound_service_ends_while_connecting(bus, setup):
    """Nothing is left that could show the phone: the wait is over at once."""
    listener, c = setup(lambda: bus.op("hang", methods=["ConnectProfile"]), device={})
    asked = c.send("connect")
    waits(bus)
    bus.op("service", on=False)
    code, said = refused(c.reply(asked))
    assert code == "failed" and "sound service isn't running" in said
    c.until(lambda s: s["service"] == "no-telephony" and not s["connecting"])


# ---------------------------------------------------------------- the state says it

def test_the_state_says_that_an_iphone_is_about_to_be_connected_for_calls(bus, setup):
    _, c = setup()
    assert c.state["connecting"] is False
    bus.op("device", **A_PHONE)
    assert c.until(lambda s: s["iphone"] == "paired")["connecting"] is False
    bus.op("device", Connected=True)
    assert c.until(lambda s: s["iphone"] == "connected")["connecting"] is True      # in the same line
    bus.op("connect")                            # the iPhone opened hands-free itself
    assert c.until(lambda s: s["iphone"] == "ready")["connecting"] is False
    bus.op("disconnect")
    bus.op("device", Connected=False)
    assert c.until(lambda s: s["iphone"] == "paired")["connecting"] is False
    assert bus.op("log") == []


def test_an_iphone_that_leaves_hands_free_isnt_connected_again(bus, setup):
    """The user turned calls off on the iPhone. That connection had its chance, and the state says so at once."""
    _, c = setup(device={}, grace=0)
    bus.op("connect")
    c.until(lambda s: s["iphone"] == "ready")
    bus.op("device", Connected=True)             # the grace is over with the next line, and nothing was to do
    bus.op("rename", name="desk")
    c.until(lambda s: s["computer"] == "desk")
    bus.op("disconnect")
    assert c.until(lambda s: s["iphone"] == "connected")["connecting"] is False
    assert bus.op("log") == []


def test_the_state_says_at_once_that_connecting_for_calls_failed(bus, setup):
    listener, c = setup(lambda: bus.op("hang", methods=["ConnectProfile"]), device={"Connected": True}, grace=0)
    waits(bus)
    assert listener.client().line()["connecting"] is True        # the state as it is while BlueZ is at it
    bus.op("release", error=["org.bluez.Error.NotAvailable", "br-connection-profile-unavailable"])
    state = c.until(lambda s: not s["connecting"])
    assert (state["iphone"], state["iphoneName"], state["phones"]) == ("connected", "Alex's iPhone", [])
    bus.op("device", Connected=False)
    c.until(lambda s: s["iphone"] == "paired")
    bus.op("device", Connected=True)             # another connection, another try
    assert c.until(lambda s: s["iphone"] == "connected")["connecting"] is True
    waits(bus)
    assert bus.op("log") == [TRIED] * 2


def test_connecting_until_pipewire_shows_the_phone(bus, setup):
    """BlueZ says yes when the profile is connected, PipeWire has the phone a moment later. In between it isn't a failure."""
    _, c = setup(appears=False, device={"Connected": True}, grace=0)
    until(lambda: bus.op("log") == [TRIED], "the attempt")
    bus.op("rename", name="desk")                # BlueZ's news come in order: its yes is known when this one is
    state = c.until(lambda s: s["computer"] == "desk")
    assert (state["iphone"], state["connecting"]) == ("connected", True)
    bus.op("connect")
    assert c.until(lambda s: s["iphone"] == "ready")["connecting"] is False


def test_a_phone_that_pipewire_never_shows_ends_the_wait(bus, setup):
    listener, c = setup(appears=False, device={"Connected": True}, grace=0, connect_timeout=0.2)
    state = c.until(lambda s: not s["connecting"])
    assert state["iphone"] == "connected" and "connecting for calls failed: timeout" in listener.log()


def test_connect_shows_as_connecting(bus, setup):
    """Also for an iPhone that is only paired, which the listener never connects by itself."""
    _, c = setup(lambda: bus.op("hang", methods=["ConnectProfile"]), device={})
    assert c.state["connecting"] is False
    asked = c.send("connect")
    assert c.until(lambda s: s["connecting"])["iphone"] == "paired"
    bus.op("connect")
    assert c.reply(asked)["ok"]
    assert c.until(lambda s: s["iphone"] == "ready")["connecting"] is False


def test_a_restarted_sound_service_gives_another_try(bus, setup):
    _, c = setup(lambda: bus.op("fail", methods={"ConnectProfile": OUT_OF_RANGE}), device={"Connected": True}, grace=0)
    c.until(lambda s: not s["connecting"])
    assert bus.op("log") == [TRIED]
    bus.op("service")
    c.until(lambda s: s["connecting"])
    c.until(lambda s: not s["connecting"] and s["service"] == "ready")
    assert bus.op("log") == [TRIED]


# ---------------------------------------------------------------- the list of phones

def test_a_list_of_phones_that_fails_is_asked_for_again(bus, setup):
    """A busy session right after login. The iPhone was connected for calls before the listener started, so no signal
    will ever announce it."""
    def before():
        bus.op("connect")
        bus.op("script", method="GetManagedObjects", errors=[NO_ANSWER])
    listener, c = setup(before, device={"Connected": True}, relist=0.01)
    state = c.until(lambda s: s["phones"])
    assert (state["service"], state["iphone"], state["connecting"]) == ("ready", "ready", False)
    assert listener.log().count("the list of phones failed") == 1


def test_no_telephony_while_the_phones_arent_known(bus, listen):
    """"Ready" without a phone would send the user to the Bluetooth settings for an iPhone that is connected for calls."""
    bus.op("bluez")
    bus.op("device", **A_PHONE, Connected=True)
    bus.op("service")
    bus.op("connect")
    bus.op("hang", methods=["GetManagedObjects"])
    listener = listen(relist=0.01)
    waits(bus)
    c = listener.client()
    state = c.line()                             # the state as it is while the question is open
    assert (state["service"], state["phones"]) == ("no-telephony", [])
    bus.op("hang", methods=[])
    bus.op("release", error=NO_ANSWER)
    state = c.until(lambda s: s["phones"])
    assert (state["service"], state["iphone"]) == ("ready", "ready")


def test_a_list_of_phones_that_keeps_failing_is_given_up(bus, listen):
    """Four questions, no more. A phone that connects after that announces itself, and then the service is ready."""
    bus.op("bluez")
    bus.op("service")
    bus.op("fail", methods={"GetManagedObjects": NO_ANSWER})
    listener = listen(relist=0.001)
    c = listener.client()
    until(lambda: listener.log().count("the list of phones failed") == 4, "the last try")
    bus.op("rename", name="desk")
    assert c.until(lambda s: s["computer"] == "desk")["service"] == "no-telephony"
    bus.op("device", **A_PHONE, Connected=True)
    bus.op("connect")
    state = c.until(lambda s: s["phones"])
    assert (state["service"], state["iphone"]) == ("ready", "ready")
    assert listener.log().count("the list of phones failed") == 4
