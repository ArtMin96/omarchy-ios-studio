"""The calls listener as a process on a private D-Bus with a fake org.pipewire.Telephony (support/fake_telephony.py):
the test is the iPhone on one side and the popup on the other (docs/calls-protocol.md)."""
from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

from iosstudio.features.calls.unit import SERVICE
from support import ROOT, helper_json
from support.calls import IPHONE, CallsBus, Client, FakeObex, ListenerProcess, alive, reported, stream, until
from support.fake_desktop_bus import has_pygobject
from support.pictures import png

ANNA, BEN = "+37499000000", "+14155550123"
FOR_EVER = 600.0        # seconds: a limit of the listener that no test here reaches
# A popup that works is never taken for one that hangs, however busy the computer is (the listener gives it 4 s for an
# answer and 10 s to start). The tests of a popup that does hang set their own times: HANG and NEVER below.
CALM = {"popup.ANSWER_TIME": FOR_EVER, "popup.START_TIME": FOR_EVER}
# What ends the popup when its listener dies without a chance to do it (popup_argv in listener.py). On a computer without
# it the popup of a listener that crashed in a call stays, and these tests would wait for it to go.
tied = pytest.mark.skipif(not shutil.which("setpriv", path="/usr/bin:/bin"), reason="needs setpriv (util-linux)")


@pytest.fixture
def bus():
    bus = CallsBus()
    yield bus
    bus.close()


@pytest.fixture
def start(bus, tmp_path):
    """start(phone=True, tune=…, streams=…): the fake services, a connected iPhone, then the listener and a client."""
    started = []

    def run(phone=True, tune=None, streams=(), powered=True, **env):
        bus.op("bluez", powered=powered, names={IPHONE: "Alex\u2019s \u202eiPhone\n"})
        bus.op("service")
        if phone:
            bus.op("connect")
        listener = ListenerProcess(tmp_path, bus, {**CALM, **(tune or {})}, streams, **env)
        started.append(listener)
        client = listener.client()
        client.until(lambda s: s["service"] == "ready" and [p["name"] for p in s["phones"]] == ["Alex’s iPhone"] * phone)
        return listener, client
    run.tmp = tmp_path
    yield run
    for listener in started:
        listener.stop()
        assert "Traceback" not in listener.log(), listener.log()
        assert not re.search(r"\d{5}|\+\d", listener.log()), "a number in the log"
        until(lambda: not listener.processes(), "everything the listener started to end", 5)


def error(reply):
    assert reply["ok"] is False
    return reply["error"]["code"]


def begun(client) -> None:
    """The commands this client sent before are being carried out: one connection's commands start in the order they
    came, so the answer to another one means that those have started."""
    assert error(client.command("nothing")) == "bad-args"


def quiet(count, seconds: float = 0.5) -> int:
    """Wait until `count()` has stayed the same for `seconds`, and return it: what was on its way has arrived by then.
    Something that goes on counting never gets there, and that is the failure."""
    def still():
        before = count()
        time.sleep(seconds)
        return (before,) if count() == before else None        # in a tuple: 0 is an answer too
    return until(still, f"{seconds} s without a change")[0]


# ---------------------------------------------------------------- calls

def test_incoming_call_answered_here(bus, start):
    _, c = start()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    [call] = c.calls("incoming")
    assert (call["number"], call["withheld"], call["name"], call["since"]) == (ANNA, False, "", None)
    assert call["phone"] == c.state["phones"][0]["id"]
    before = time.time()
    assert c.command("answer", call=call["id"])["ok"]
    [active] = c.calls("active")
    assert active["id"] == call["id"] and round(before, 3) <= active["since"] <= round(time.time(), 3)
    assert bus.op("log") == [["call1", "Answer"]]
    assert c.command("hangup", call=call["id"])["ok"]
    c.calls()
    assert bus.op("log") == [["call1", "Hangup"]]


def test_answered_and_ended_on_the_phone(bus, start):
    _, c = start()
    n = bus.op("call", State="incoming", LineIdentification=ANNA)
    c.calls("incoming")
    bus.op("change", call=n, State="active")
    assert c.calls("active")[0]["since"]
    bus.op("end", call=n)
    c.calls()
    assert bus.op("log") == []


def test_missed_call(bus, start):
    _, c = start()
    bus.op("end", call=bus.op("call", State="incoming", LineIdentification=ANNA))
    c.calls()


def test_declined_here(bus, start):
    _, c = start()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    [call] = c.calls("incoming")
    assert c.command("hangup", call=call["id"])["ok"]
    c.calls()


def test_number_arriving_late(bus, start):
    _, c = start()
    n = bus.op("call", State="incoming")
    assert c.calls("incoming")[0]["number"] == ""
    bus.op("change", call=n, LineIdentification=ANNA)
    c.until(lambda s: s["calls"] and s["calls"][0]["number"] == ANNA)


def test_withheld_number(bus, start):
    _, c = start()
    bus.op("call", State="incoming", LineIdentification="withheld")
    [call] = c.calls("incoming")
    assert (call["number"], call["withheld"]) == ("", True)


def test_hostile_name_and_number(bus, start):
    _, c = start()
    bus.op("call", State="incoming", LineIdentification="\u202e+374\x1b[2J" + "9" * 5000,
           Name="\u2066Mum\u2069\n\nPay\u200b now" + "x" * 5000)
    [call] = c.calls("incoming")
    assert call["number"].startswith("+374[2J99") and len(call["number"]) == 80
    assert call["name"].startswith("Mum Pay nowx") and len(call["name"]) == 80


def test_waiting_call_hold_answer_and_swap(bus, start):
    _, c = start()
    bus.op("call", State="active", LineIdentification=ANNA)
    bus.op("call", State="waiting", LineIdentification=BEN)
    first, second = c.calls("active", "waiting")
    assert error(c.command("swap", phone=first["phone"])) == "call-changed"     # AT+CHLD=2 would answer the second call
    assert c.command("answer", call=second["id"])["ok"]
    c.calls("held", "active")
    assert c.command("swap", phone=first["phone"])["ok"]
    c.calls("active", "held")
    assert c.command("hangup", call=first["id"])["ok"]
    assert c.calls("active")[0]["id"] == second["id"]       # the iPhone goes back to the held call
    assert [entry[1] for entry in bus.op("log")] == ["HoldAndAnswer", "SwapCalls", "Hangup"]


def test_waiting_call_declined(bus, start):
    _, c = start()
    bus.op("call", State="active", LineIdentification=ANNA)
    bus.op("call", State="waiting", LineIdentification=BEN)
    first, second = c.calls("active", "waiting")
    assert c.command("hangup", call=second["id"])["ok"]
    assert c.calls("active")[0]["id"] == first["id"]


def test_dial_and_tones(bus, start):
    _, c = start()
    phone = c.state["phones"][0]["id"]
    assert error(c.command("tones", phone=phone, tones="1")) == "call-gone"
    assert c.command("dial", phone=phone, number="+1 (415) 555-01.23")["ok"]
    [call] = c.calls("dialing")
    assert call["number"] == BEN
    bus.op("change", call=1, State="alerting")
    c.calls("alerting")
    assert error(c.command("tones", phone=phone, tones="1")) == "call-changed"
    bus.op("change", call=1, State="active")
    c.calls("active")
    bus.op("log")
    replies = [c.send("tones", phone=phone, tones=t) for t in ("12", "*#")]
    assert all(c.reply(n)["ok"] for n in replies)
    assert bus.op("log") == [["ag", "SendTones", t] for t in "12*#"]


# ---------------------------------------------------------------- a click never reaches another call

def test_path_reuse_and_stale_commands(bus, start):
    _, c = start()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    [old] = c.calls("incoming")
    bus.op("end", call=1)
    c.calls()
    assert bus.op("call", State="incoming", LineIdentification=BEN) == 1        # PipeWire takes the same path again
    [new] = c.calls("incoming")
    assert new["id"] != old["id"]
    for cmd in ("answer", "hangup"):
        assert error(c.command(cmd, call=old["id"])) == "call-gone"
    assert bus.op("log") == []
    assert c.command("answer", call=new["id"])["ok"]
    c.calls("active")
    assert error(c.command("answer", call=new["id"])) == "call-changed"


def test_reconnected_phone_is_another_phone(bus, start):
    _, c = start()
    old = c.state["phones"][0]["id"]
    bus.op("call", State="active", LineIdentification=ANNA)
    c.calls("active")
    bus.op("disconnect")                                   # out of range in the middle of a call
    c.until(lambda s: not s["phones"] and not s["calls"])
    assert bus.op("connect") == 1
    c.until(lambda s: s["phones"])
    assert c.state["phones"][0]["id"] != old
    assert error(c.command("dial", phone=old, number=ANNA)) == "no-phone"


def test_double_click_hangs_up_once(bus, start):
    _, c = start()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    [call] = c.calls("incoming")
    bus.op("hang", methods=["Hangup"])                     # the iPhone takes its time
    clicks = [c.send("hangup", call=call["id"]) for _ in range(3)]
    until(lambda: bus.op("log"), "the first one")
    bus.op("end", call=1)
    c.calls()
    assert error(c.command("hangup", call=call["id"])) == "call-gone"
    assert bus.op("log") == []
    assert len(clicks) == 3


# ---------------------------------------------------------------- things that go wrong

def test_phone_that_never_answers(bus, start):
    """Only the limit ends that wait, however short it is. It is the one for commands alone: what the listener asks
    PipeWire and BlueZ itself, and what does get an answer, keeps its time."""
    _, c = start(tune={"telephony.COMMAND_TIMEOUT": 0.4})
    bus.op("call", State="incoming", LineIdentification=ANNA)
    [call] = c.calls("incoming")
    bus.op("hang", methods=["Answer"])
    first = c.send("answer", call=call["id"])
    bus.op("change", call=1, Name="Anna")                  # the listener goes on while it waits
    c.until(lambda s: s["calls"] and s["calls"][0]["name"] == "Anna")
    reply = c.reply(first)
    assert error(reply) == "timeout" and ANNA not in str(reply)


@pytest.mark.parametrize("name, text, code, message", [
    ("Error.InvalidState", "The current state does not allow this method call", "call-changed", "changed"),
    ("Error.InProgress", "Command already in progress", "failed", "busy"),
    ("Error.NotSupported", "Method is not supported on this Audio Gateway", "failed", "doesn't allow"),
    ("Error.CME", "no network service", "failed", "no signal"),
    ("Error.Failed", f"secret {ANNA}", "failed", "refused"),
])
def test_errors_of_the_phone(bus, start, name, text, code, message):
    _, c = start()
    bus.op("fail", methods={"Dial": ["org.pipewire.Telephony." + name, text]})
    reply = c.command("dial", phone=c.state["phones"][0]["id"], number=ANNA)
    assert error(reply) == code and message in reply["error"]["message"] and ANNA not in str(reply)


def test_wireplumber_restarts_in_a_call(bus, start):
    listener, c = start()
    bus.op("call", State="active", LineIdentification=ANNA)
    [before] = c.calls("active")
    bus.op("service", on=False)
    gone = c.until(lambda s: s["service"] == "no-telephony")
    assert gone["phones"] == gone["calls"] == []
    assert error(c.command("hangup", call=before["id"])) == "call-gone"
    bus.op("service")
    c.until(lambda s: s["service"] == "ready")
    bus.op("connect")
    bus.op("call", State="active", LineIdentification=ANNA)
    assert c.calls("active")[0]["id"] != before["id"]
    assert listener.proc.poll() is None


def test_started_in_the_middle_of_a_call(bus, start):
    listener, _ = start()
    listener.crash()
    bus.op("call", State="active", LineIdentification=ANNA)
    listener.start()                                       # over the leftover socket of the killed one
    [call] = listener.client().calls("active")
    assert call["since"] is None                           # nobody knows since when


def test_bluetooth_off_and_on(bus, start):
    _, c = start(phone=False)
    bus.op("power", on=False)
    c.until(lambda s: s["service"] == "no-bluetooth")
    bus.op("power", on=True)
    c.until(lambda s: s["service"] == "ready")


def test_session_bus_gone_ends_the_listener(bus, start):
    listener, _ = start()
    bus.dbus.terminate()
    assert listener.proc.wait(15) == 1                     # Restart=on-failure starts it again when the session lives


# ---------------------------------------------------------------- the connection

A_PHONE = {"Paired": True, "Alias": "Alex's iPhone", "Class": 0x7A020C, "Icon": "phone", "Modalias": "bluetooth:v004Cp7A07dE601"}
HANDSFREE = "0000111f-0000-1000-8000-00805f9b34fb"
TRIED = ["bluetooth", "ConnectProfile", IPHONE, HANDSFREE]


@pytest.fixture
def setup(bus, tmp_path):
    """setup(grace=…, connect_timeout=…, **device): a listener with an iPhone that isn't connected for calls, or with
    none. Both times are far away unless a test is about what happens when one is over."""
    started = []

    def run(grace=FOR_EVER, connect_timeout=FOR_EVER, **device):
        bus.op("bluez")
        if device:
            bus.op("device", **device)
        bus.op("service")
        listener = ListenerProcess(tmp_path, bus, {"telephony.GRACE": grace, "telephony.CONNECT_TIMEOUT": connect_timeout})
        started.append(listener)
        client = listener.client()
        step = "none" if not device.get("Paired") else "connected" if device.get("Connected") else "paired"
        client.until(lambda s: s["service"] == "ready" and s["computer"] and s["iphone"] == step)
        return listener, client
    yield run
    for listener in started:
        listener.stop()
        assert "Traceback" not in listener.log() and "AA" not in listener.log() and "Alex" not in listener.log(), listener.log()


def seen(c) -> tuple:
    return c.state["iphone"], c.state["iphoneName"]


def asked_by(bus, c, name: str) -> list:
    """What the fake was asked for until the listener has passed on a later piece of news, the computer's new `name`.
    BlueZ's news come in order, and what the listener does about one it has begun before it reads the next."""
    bus.op("rename", name=name)
    c.until(lambda s: s["computer"] == name)
    return bus.op("log")


def test_each_step_of_the_setup_shows_at_once(bus, setup):
    _, c = setup()
    assert seen(c) == ("none", "") and c.state["computer"] == "omarchy"
    bus.op("device", **{**A_PHONE, "Paired": False, "RSSI": -60})        # the Bluetooth panel searches
    bus.op("device", address="11:22:33:44:55:66", Paired=True, Connected=True, Icon="audio-headphones", Alias="Buds")
    bus.op("rename", name="desk")
    c.until(lambda s: s["computer"] == "desk")
    assert seen(c) == ("none", "")
    bus.op("device", Paired=True)
    c.until(lambda s: s["iphone"] == "paired")
    assert seen(c) == ("paired", "Alex's iPhone")
    bus.op("device", Alias="Alex\u202e's\nphone")
    c.until(lambda s: s["iphoneName"] == "Alex's phone")
    bus.op("device", Connected=True)
    c.until(lambda s: s["iphone"] == "connected")
    bus.op("connect")
    c.until(lambda s: s["iphone"] == "ready" and s["iphoneName"] == "Alex's phone" and s["phones"])
    bus.op("disconnect")
    c.until(lambda s: s["iphone"] == "connected" and not s["phones"])
    bus.op("device", Connected=False)
    c.until(lambda s: s["iphone"] == "paired")
    bus.op("forget")
    c.until(lambda s: s["iphone"] == "none")
    assert seen(c) == ("none", "") and bus.op("log") == []               # nothing was connected by itself


def test_a_connected_iphone_is_connected_for_calls_once(bus, setup):
    """Without a grace the listener's try comes with the news that the iPhone connected. So no time has to pass here:
    what the fake was asked for by the time the listener told a later piece of news is all that it will be asked for."""
    _, c = setup(grace=0, **A_PHONE)
    assert c.state["connecting"] is False and asked_by(bus, c, "one") == []      # never when it is only paired
    bus.op("device", Connected=True)
    c.until(lambda s: s["iphone"] == "ready")
    assert bus.op("log") == [TRIED]
    bus.op("disconnect")                                                 # the user turned calls off on the iPhone
    assert c.until(lambda s: s["iphone"] == "connected")["connecting"] is False
    assert asked_by(bus, c, "two") == []
    bus.op("device", Connected=False)
    c.until(lambda s: s["iphone"] == "paired")
    bus.op("fail", methods={"ConnectProfile": ["org.bluez.Error.Failed", "br-connection-refused"]})
    bus.op("device", Connected=True)                                     # another connection, another try, and only one
    c.until(lambda s: s["iphone"] == "connected" and not s["connecting"])        # BlueZ's no has come
    assert bus.op("log") == [TRIED]
    assert asked_by(bus, c, "three") == [] and c.state["connecting"] is False


def test_an_iphone_that_connects_for_calls_itself_is_left_alone(bus, setup):
    """Two iPhones connect in the same moment, and the first one opens hands-free itself, as an iPhone does. The other
    one tells when the grace is over: it is tried then. The first one's grace began before, so it is over too, and
    BlueZ would have been asked about that one first."""
    other = "11:22:33:44:55:66"
    _, c = setup(grace=0.5, **A_PHONE)
    bus.op("device", address=other, **{**A_PHONE, "Alias": "Work phone"})
    bus.op("fail", methods={"ConnectProfile": ["org.bluez.Error.Failed", "br-connection-page-timeout"]})
    bus.op("together", ops=[{"op": "device", "Connected": True}, {"op": "device", "address": other, "Connected": True},
                            {"op": "connect"}])
    c.until(lambda s: s["iphone"] == "ready")
    tried = []
    until(lambda: tried.extend(bus.op("log")) or tried, "the grace to be over")
    assert tried + asked_by(bus, c, "desk") == [["bluetooth", "ConnectProfile", other, HANDSFREE]]


def test_connect(bus, setup):
    listener, c = setup(**A_PHONE)
    other = listener.client()
    assert c.command("connect")["ok"]
    c.until(lambda s: s["iphone"] == "ready")
    assert bus.op("log") == [TRIED]
    assert other.command("connect")["ok"] and bus.op("log") == []        # it is there already


def test_the_iphones_name_never_goes_away(bus, setup):
    """BlueZ said it while the iPhone was only paired: the first line with the phone has it already."""
    _, c = setup(**A_PHONE, Connected=True)
    names = []

    def look(s):
        names.append((s["iphoneName"], *(p["name"] for p in s["phones"])))
        return s["phones"]
    bus.op("connect")
    c.until(look)
    assert set(names) <= {("Alex's iPhone",), ("Alex's iPhone", "Alex's iPhone")}, names


def test_connect_twice_is_one_attempt(bus, setup):
    listener, c = setup(**A_PHONE)
    other = listener.client()
    bus.op("hang", methods=["ConnectProfile"])
    first, second = c.send("connect"), other.send("connect")
    begun(c)
    begun(other)                                                         # both wait for the iPhone now
    until(lambda: bus.op("held"), "the attempt to reach BlueZ")
    bus.op("connect")                                                    # PipeWire sees it before BlueZ answers
    assert c.reply(first)["ok"] and other.reply(second)["ok"]
    assert bus.op("held") == 1 and bus.op("log") == [TRIED]


# BlueZ's "in progress" and what comes of it: test_calls_connecting.py.
@pytest.mark.parametrize("fail, connected, code, said", [
    (["org.bluez.Error.Failed", "br-connection-page-timeout"], False, "failed", "couldn't be reached"),
    (["org.bluez.Error.NotAvailable", "br-connection-profile-unavailable"], True, "failed", "connected, but not for calls"),
])
def test_connect_that_fails(bus, setup, fail, connected, code, said):
    _, c = setup(**A_PHONE, Connected=connected)
    c.until(lambda s: s["iphone"] == ("connected" if connected else "paired"))
    bus.op("fail", methods={"ConnectProfile": fail})
    reply = c.command("connect")
    assert error(reply) == code and said in reply["error"]["message"]


def test_connect_an_iphone_that_never_answers(bus, setup):
    """It never does, so only the limit ends the wait, however short it is."""
    _, c = setup(connect_timeout=0.3, **A_PHONE)
    bus.op("hang", methods=["ConnectProfile"])
    assert error(c.command("connect")) == "timeout"


def test_connect_without_what_it_needs(bus, setup):
    _, c = setup()
    assert error(c.command("connect")) == "no-phone"
    bus.op("device", **{**A_PHONE, "Paired": False})
    assert error(c.command("connect")) == "no-phone"                     # never one that isn't paired
    bus.op("device", Paired=True)
    c.until(lambda s: s["iphone"] == "paired")
    bus.op("power", on=False)
    c.until(lambda s: s["service"] == "no-bluetooth")
    reply = c.command("connect")
    assert error(reply) == "failed" and "Bluetooth is off" in reply["error"]["message"]
    bus.op("power", on=True)
    bus.op("service", on=False)
    c.until(lambda s: s["service"] == "no-telephony")
    assert error(c.command("connect")) == "failed" and bus.op("log") == []


def test_connect_takes_the_iphone_that_was_connected_last(bus, setup):
    _, c = setup(address="11:22:33:44:55:66", **{**A_PHONE, "Alias": "Old"})
    bus.op("device", **A_PHONE, Connected=True)
    c.until(lambda s: s["iphone"] == "connected")
    bus.op("device", Connected=False)
    c.until(lambda s: s["iphone"] == "paired")
    assert seen(c) == ("paired", "Alex's iPhone")
    assert c.command("connect")["ok"] and bus.op("log") == [TRIED]


# ---------------------------------------------------------------- sound and mute

def states(c, end) -> list[tuple]:
    """(audio, switching, muted) of every line until `end`, without repeats."""
    out = []

    def look(s):
        now = (s["phones"][0]["audio"], s["phones"][0]["switching"], s["muted"])
        if not out or out[-1] != now:
            out.append(now)
        return end(s)
    c.until(look)
    return out


def test_the_ring_tone_comes_over_the_sound_link(bus, start):
    """As an iPhone does it: idle, pending, active 80 ms later. Nothing can be heard while it is pending."""
    _, c = start(streams=[stream(50)])
    bus.op("call", State="incoming", LineIdentification=ANNA)
    c.until(lambda s: s["calls"])
    assert c.state["phones"][0]["audio"] is c.state["phones"][0]["switching"] is False
    bus.op("sound", state="pending")
    c.until(lambda s: s["phones"][0]["switching"])
    assert c.state["phones"][0]["audio"] is False
    bus.op("sound", state="active")
    c.until(lambda s: s["phones"][0]["audio"])
    assert c.state["phones"][0]["switching"] is False


@pytest.mark.parametrize("mute", ["while it rings", "in the gap", "no"])
def test_the_gap_in_the_sound_at_the_answer(bus, start, mute):
    """The link is closed and opened again, with a new stream. That is no news for the user, and a mute holds.
    The gap lasts as long as this test takes for it: the time after which the sound counts as staying on the iPhone is
    far away here (test_a_call_whose_sound_stays_on_the_iphone is about that), and so is the wait for a mute."""
    listener, c = start(streams=[stream(50)], tune={"telephony.SWITCHING": FOR_EVER})
    bus.op("call", State="incoming", LineIdentification=ANNA)
    bus.op("sound", state="pending")
    bus.op("sound", state="active")
    c.until(lambda s: s["calls"] and s["phones"][0]["audio"])
    if mute == "while it rings":
        assert c.command("mute", on=True)["ok"]
        c.until(lambda s: s["muted"])
    bus.op("change", call=1, State="active")
    bus.op("sound", state="idle")
    listener.set_streams()
    c.until(lambda s: not s["phones"][0]["audio"])
    assert c.state["phones"][0]["switching"] is True and c.state["muted"] is (mute == "while it rings")
    other = listener.client()
    if mute == "in the gap":
        asked = other.send("mute", on=True)                # it is answered when the new stream is muted
        begun(other)
    bus.op("sound", state="pending")
    listener.set_streams(stream(51))
    bus.op("sound", state="active")
    between = states(c, lambda s: s["phones"][0]["audio"] and s["muted"] is (mute != "no"))
    assert (False, False) not in [s[:2] for s in between], between       # the page never says that it is on the iPhone
    if mute == "while it rings":
        assert all(muted for *_, muted in between), between
    if mute == "in the gap":
        assert other.reply(asked)["ok"]
    if mute != "no":
        until(lambda: soft_muted(listener), "the new stream's mute")
        assert {node for node, _ in listener.pipewire()["sets"]} <= {50, 51}


def test_a_call_whose_sound_stays_on_the_iphone(bus, start):
    """Answered on the iPhone: `switching` ends by itself, and there is nothing here to mute."""
    _, c = start(tune={"telephony.SWITCHING": 0.3})
    bus.op("call", State="active", LineIdentification=ANNA)
    bus.op("change", call=1, State="active")
    bus.op("sound", state="pending")
    bus.op("sound", state="idle")
    c.until(lambda s: s["calls"] and s["phones"][0]["switching"])
    c.until(lambda s: not s["phones"][0]["switching"])
    assert c.state["phones"][0]["audio"] is False
    assert error(c.command("mute", on=True)) == "mute-failed"


@pytest.mark.parametrize("switching", [FOR_EVER, 0.05])
def test_a_listener_that_starts_while_the_link_opens(bus, start, switching):
    """It shows that the sound is on its way, and not for ever. Once with a time that never ends, where it has to show
    until the sound is there, and once with one that is over at once: no line has to be read in time."""
    bus.op("bluez")
    bus.op("service")
    bus.op("connect")
    bus.op("call", State="active", LineIdentification=ANNA)
    bus.op("sound", state="pending")
    listener = ListenerProcess(start.tmp, bus, {"telephony.SWITCHING": switching})
    try:
        c = listener.client()
        if switching == FOR_EVER:
            c.until(lambda s: s["calls"] and s["phones"][0]["switching"])
            bus.op("sound", state="active")
            c.until(lambda s: s["phones"][0]["audio"])
        else:
            c.until(lambda s: s["calls"] and not s["phones"][0]["switching"])
            assert c.state["phones"][0]["audio"] is False
        assert c.state["phones"][0]["switching"] is False
    finally:
        listener.stop()


def test_sound_on_the_iphone_and_back(bus, start):
    listener, c = start()
    assert c.command("sound", where="iphone")["ok"]
    assert c.state["sound"] == "iphone" or c.until(lambda s: s["sound"] == "iphone")
    assert bus.op("sco") is True
    bus.op("disconnect")
    bus.op("connect")                                      # a new connection starts without it
    until(lambda: bus.op("sco"), "RejectSCO on the new connection")
    bus.op("call", State="active", LineIdentification=ANNA)
    c.calls("active")
    bus.op("log")
    assert c.command("sound", where="computer")["ok"]
    assert bus.op("log") == [["ag", "SetRejectSCO", False], ["ag", "Activate"]]   # fetches the running call's sound
    c.until(lambda s: s["phones"][0]["audio"])
    c.command("sound", where="iphone")
    assert '"iphone"' in (listener.tmp / "state/ios-studio/calls.json").read_text()
    listener.stop()
    assert bus.op("sco") is False                          # without the listener, PipeWire's own default


def test_sound_that_isnt_taken_over(bus, start):
    _, c = start()
    bus.op("fail", methods={"SetRejectSCO": ["", ""]})
    assert error(c.command("sound", where="iphone")) == "failed"


def talking(bus, c):
    bus.op("call", State="active", LineIdentification=ANNA)
    bus.op("sound", state="pending")
    bus.op("sound", state="active")
    c.until(lambda s: s["calls"] and s["phones"][0]["audio"])


def test_mute_only_the_calls_microphone(bus, start):
    """The stream was muted in a volume mixer, in this call: that shows, and Unmute ends that too."""
    others = [stream(40, media_class="Audio/Source"), stream(41, address="11:22:33:44:55:66"),
              stream(42, media_class="Stream/Output/Audio"), stream(43, profile="a2dp-source")]
    listener, c = start(streams=[*others, stream(50)])
    talking(bus, c)
    reported(listener, {40: False, 41: False, 42: False, 43: False, 50: False})
    listener.set_streams(*others, stream(50, user_mute=True))
    c.until(lambda s: s["muted"])
    assert "sets" not in listener.pipewire()
    assert c.command("mute", on=True)["ok"]
    assert {node for node, _ in listener.pipewire()["sets"]} == {50}
    assert c.command("mute", on=False)["ok"]
    c.until(lambda s: not s["muted"])
    props = listener.pipewire()["streams"][-1]["info"]["params"]["Props"][0]
    assert props["softMute"] is False and props["mute"] is False             # and unmute means that the user is heard


def test_a_mixer_that_mutes_the_call_shows_at_once(bus, start):
    listener, c = start(streams=[stream(50)])
    talking(bus, c)
    reported(listener, {50: False})
    for muted in (True, False, True):
        listener.set_streams(stream(50, user_mute=muted))
        c.until(lambda s: s["muted"] is muted)
    bus.op("end", call=1)
    c.until(lambda s: not s["calls"] and not s["muted"])
    assert "sets" not in listener.pipewire()               # it isn't ours to change


def test_the_microphone_is_followed_only_with_sound_here_and_again_after_a_crash(bus, start):
    listener, c = start(streams=[stream(50)])
    def dumps() -> list[int]:
        return [pid for pid in listener.processes() if b"pw-dump" in Path(f"/proc/{pid}/cmdline").read_bytes()]
    assert not dumps()
    talking(bus, c)
    [pid] = until(dumps, "pw-dump")
    assert c.command("mute", on=True)["ok"]
    os.kill(pid, signal.SIGKILL)
    until(lambda: dumps() not in ([], [pid]), "another pw-dump")
    assert c.command("tones", phone=c.state["phones"][0]["id"], tones="1")["ok"] and c.state["muted"]
    bus.op("sound", state="idle")
    until(lambda: not dumps(), "pw-dump to end")


def test_mute_that_isnt_confirmed(bus, start):
    """PipeWire never says so: only the limit ends the wait, however short it is."""
    listener, c = start(tune={"mic.CONFIRM": 0.3})
    talking(bus, c)
    listener.set_streams(stream(50), deaf=True)
    seq = c.state["seq"]
    assert error(c.command("mute", on=True)) == "mute-failed"
    bus.op("change", call=1, Name="Anna")
    c.until(lambda s: s["seq"] > seq and s["calls"][0]["name"] == "Anna")
    assert c.state["muted"] is False


def test_mute_without_sound_here(bus, start):
    _, c = start()
    assert error(c.command("mute", on=True)) == "call-gone"
    bus.op("call", State="active", LineIdentification=ANNA)
    c.calls("active")
    assert error(c.command("mute", on=True)) == "mute-failed"


def test_mute_follows_a_new_sound_link_and_ends_with_the_call(bus, start):
    listener, c = start(streams=[stream(50)])
    talking(bus, c)
    assert c.command("mute", on=True)["ok"]
    bus.op("sound", state="idle")                          # the user moved the sound to the iPhone …
    c.until(lambda s: not s["muted"] and not s["phones"][0]["audio"])
    listener.set_streams(stream(51))
    bus.op("sound", state="active")                        # … and back: another stream
    c.until(lambda s: s["muted"])
    assert {node for node, _ in listener.pipewire()["sets"]} == {51}
    bus.op("end", call=1)                                  # the sound link stays open for a moment
    c.until(lambda s: not s["muted"] and not s["calls"])
    until(lambda: not soft_muted(listener), "the unmute")


def soft_muted(listener) -> bool:
    return listener.pipewire()["streams"][0]["info"]["params"]["Props"][0]["softMute"]


@pytest.mark.parametrize("end", [pytest.param("crash", marks=tied), "stop"])
def test_a_muted_call_stays_muted_and_keeps_its_time_without_the_listener(bus, start, end):
    listener, c = start(streams=[stream(50)])
    talking(bus, c)
    since = c.state["calls"][0]["since"]
    assert since and c.command("mute", on=True)["ok"]
    if end == "crash":
        listener.crash()
    else:
        listener.proc.terminate()
        assert listener.proc.wait(15) == 0
        assert [entry[2] for entry in bus.op("log") if entry[0] == "notify"] == ["Your microphone is still muted"]
    assert soft_muted(listener)
    changes = len(listener.pipewire()["sets"])
    listener.start()
    c = listener.client()
    c.until(lambda s: s["muted"] and s["calls"])
    assert c.state["calls"][0]["since"] == since
    assert len(listener.pipewire()["sets"]) == changes                      # it wasn't touched on the way
    assert c.command("mute", on=False)["ok"] and not soft_muted(listener)   # and the user can still end it
    c.until(lambda s: not s["muted"])
    assert c.command("mute", on=True)["ok"]
    bus.op("end", call=1)
    c.until(lambda s: not s["muted"] and not s["calls"])
    until(lambda: not soft_muted(listener), "the unmute")
    assert not (listener.runtime / "call-times.json").exists()


@tied
def test_a_mute_left_without_a_call_is_cleared(bus, start):
    listener, c = start(streams=[stream(50)])
    talking(bus, c)
    assert c.command("mute", on=True)["ok"]
    listener.crash()
    bus.op("end", call=1)                                  # the sound link is still open
    listener.start()
    until(lambda: not soft_muted(listener), "the unmute")
    assert not listener.client().state.get("muted")
    until(lambda: not (listener.runtime / "call-times.json").exists(), "the old start time to go")


# ---------------------------------------------------------------- the popup

def test_popup_starts_with_the_call_and_ends_after(bus, start):
    listener, c = start(tune={"popup.LINGER": 0.3})
    assert listener.popups() == []
    (listener.qs / "family").touch()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    [pid] = until(listener.popups, "the popup")
    assert (listener.qs / "started").read_text().split()[1:3] == ["-n", "-p"]
    assert (listener.qs / "started").read_text().strip().endswith("/calls.qml")
    assert os.getpgid(pid) == pid != os.getpgid(listener.proc.pid)
    bus.op("call", State="waiting", LineIdentification=BEN)
    c.calls("incoming", "waiting")
    assert listener.popups() == [pid]
    bus.op("end", call=1)
    bus.op("end", call=2)
    until(lambda: not alive(pid), "the popup to be ended")
    until(lambda: not listener.processes(), "its child to be ended")
    assert ANNA not in listener.log()


def test_stubborn_popup_is_killed(bus, start):
    listener, _ = start(tune={"popup.LINGER": 0.2, "popup.TERM_GRACE": 0.2})
    (listener.qs / "stubborn").touch()
    bus.op("call", State="incoming")
    [pid] = until(listener.popups, "the popup")
    bus.op("end", call=1)
    until(lambda: not alive(pid), "the popup to be killed")


def test_crashing_popup_then_one_notification(bus, start):
    listener, c = start(tune={"popup.RESTART_PAUSE": 0.02})
    listener.popup_exit(139)
    bus.op("call", State="incoming", LineIdentification="<b>" + ANNA)
    [notified] = until(lambda: bus.op("log"), "the notification")
    assert notified == ["notify", "iOS Studio", "Incoming call", "Answer it on your iPhone.", True]     # it names nobody
    assert len(listener.popups()) == 3
    bus.op("call", State="waiting", LineIdentification=BEN)
    c.calls("incoming", "waiting")
    bus.op("end", call=1)
    bus.op("end", call=2)
    c.calls()
    listener.popup_exit(None)
    bus.op("call", State="incoming", LineIdentification=ANNA)       # the next call gets a popup again
    until(lambda: len(listener.popups()) == 4, "the next popup")
    assert bus.op("log") == []


def test_a_popup_that_is_lost_in_an_answered_call(bus, start):
    """Nothing rings any more: the notification says where the call can be ended, and still names nobody."""
    listener, c = start(tune={"popup.RESTART_PAUSE": 0.02})
    listener.popup_exit(139)
    bus.op("call", State="active", LineIdentification=ANNA, Name="Anna")
    [notified] = until(lambda: bus.op("log"), "the notification")
    assert notified == ["notify", "iOS Studio", "Call on your iPhone", "Use your iPhone to end it.", True]
    assert len(listener.popups()) == 3
    assert c.command("hangup", call=c.calls("active")[0]["id"])["ok"]       # the app still works
    c.calls()
    assert [entry[1] for entry in bus.op("log")] == ["Hangup"]


def test_segfaulting_popup(bus, start):
    """Quickshell's own crash handler would start it again behind our back: it is off, so our limit is the only one."""
    listener, _ = start(tune={"popup.RESTART_PAUSE": 0.02})
    (listener.qs / "segfault").touch()
    (listener.qs / "family").touch()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    assert len(until(lambda: bus.op("log"), "the notification")) == 1
    assert len(listener.popups()) == 3
    until(lambda: not listener.processes(), "nothing to be left")
    assert (listener.qs / "env").read_text().split() == [
        f"IOSSTUDIO_RUNTIME_DIR={listener.base}", "QS_DISABLE_CRASH_HANDLER=1", "QS_DISABLE_FILE_WATCHER=1",
        "QS_NO_RELOAD_POPUP=1"]
    assert "ended with -11" in listener.log()


@tied
def test_popup_ends_with_a_listener_that_crashes(bus, start):
    listener, _ = start()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    until(listener.popups, "the popup")
    listener.crash()
    until(lambda: not listener.processes(), "the popup to end too")
    listener.start()
    until(lambda: len(listener.popups()) == 2, "a popup for the call that is still there")


def test_closed_popup_stays_closed_until_the_next_call(bus, start):
    listener, c = start(tune={"popup.RESTART_PAUSE": 0.02})
    bus.op("call", State="active", LineIdentification=ANNA)
    [pid] = until(listener.popups, "the popup")
    assert c.command("hide", calls=[call["id"] for call in c.calls("active")])["ok"]
    listener.popup_exit(0)
    until(lambda: not alive(pid), "the popup to close")
    listener.popup_exit(None)
    bus.op("change", call=1, Name="Anna")
    c.until(lambda s: s["calls"] and s["calls"][0]["name"] == "Anna")
    assert listener.popups() == [pid]
    bus.op("call", State="waiting", LineIdentification=BEN)
    until(lambda: len(listener.popups()) == 2, "a popup for the second call")


def test_a_call_that_comes_while_the_popup_is_closing(bus, start):
    """The user closed it, and before its process has ended a second call is there: that one wasn't hidden."""
    listener, c = start(tune={"popup.RESTART_PAUSE": 0.02})
    bus.op("call", State="active", LineIdentification=ANNA)
    [first] = until(listener.popups, "the popup")
    assert c.command("hide", calls=[c.calls("active")[0]["id"], "ag1/call1"])["ok"]
    bus.op("call", State="waiting", LineIdentification=BEN)
    c.calls("active", "waiting")
    assert listener.popups() == [first] and alive(first)
    listener.popup_exit(0)
    until(lambda: not alive(first), "the popup to close")
    listener.popup_exit(None)
    until(lambda: len(listener.popups()) > 1 and alive(listener.popups()[-1]), "a popup for the second call")
    assert bus.op("log") == []


def test_a_popup_that_quits_without_being_asked(bus, start):
    """Nobody hid the call: started again like after a crash, and not for ever."""
    listener, _ = start(tune={"popup.RESTART_PAUSE": 0.02})
    listener.popup_exit(0)
    bus.op("call", State="incoming", LineIdentification=ANNA)
    assert len(until(lambda: bus.op("log"), "the notification")) == 1 and len(listener.popups()) == 3


def test_missing_popup_program(bus, start):
    listener, _ = start(PATH="/nonexistent-tools")
    bus.op("call", State="incoming", LineIdentification=ANNA)
    assert until(lambda: bus.op("log"), "the notification")[0][2] == "Incoming call"


# The watchdog's rules, to the hundredth of a second and with exact counts, run on a made-up clock in
# tests/helper/test_calls_popup_watchdog.py. Here are the real processes. One limit serves both a popup that answers and
# one that is stopped, and no number is right for both on a computer that stands still for a while. So these tests wait
# 2 s for a stopped popup, and don't count on it that a popup that works never takes that long: they hold as well when
# the listener replaces one more. What must be true either way: one popup at a time (replaced()), and no notification
# while popups answer. NEVER is for popups that never give a right answer: nothing there has to be in time.
HANG = {"popup.RESTART_PAUSE": 0.02, "popup.PING_EVERY": 0.05, "popup.ANSWER_TIME": 2.0}
NEVER = {**HANG, "popup.ANSWER_TIME": 0.4, "popup.START_TIME": 0.4}


def replaced(listener) -> int:
    """How many popups the listener replaced during a call. Every popup after the first one came for one whose end the
    listener had seen, so there never were two at once: waits until both counts say the same."""
    def counts():
        return len(listener.popups()) - 1, listener.log().count("popup: ended with")
    until(lambda: len(set(counts())) == 1, "a popup for each one that ended, and no other")
    return counts()[0]


def test_a_popup_that_hangs_is_replaced_during_the_call(bus, start):
    listener, c = start(tune=HANG)
    bus.op("call", State="incoming", LineIdentification=ANNA)
    until(lambda: listener.pings() > 3, "a popup that answers")
    hung = listener.popups()[-1]
    os.kill(hung, signal.SIGSTOP)
    until(lambda: listener.popups()[-1] != hung and not alive(hung), "a new popup")
    asked = listener.pings()
    until(lambda: listener.pings() > asked + 10, "the new one to answer")
    assert replaced(listener) >= 1 and "popup: doesn't answer, ending it" in listener.log()
    assert alive(listener.popups()[-1]) and bus.op("log") == []


def test_a_popup_that_hung_with_the_last_call_doesnt_hide_the_next_one(bus, start):
    listener, c = start(tune=HANG)
    bus.op("call", State="incoming", LineIdentification=ANNA)
    until(listener.pings, "a popup that answers")
    hung = listener.popups()[-1]
    os.kill(hung, signal.SIGSTOP)
    bus.op("end", call=1)
    c.calls()
    bus.op("call", State="incoming", LineIdentification=BEN)
    until(lambda: listener.popups()[-1] != hung and alive(listener.popups()[-1]), "a popup for the next call")
    assert not alive(hung)


@pytest.mark.parametrize("fault", ["stale", "alone"])
def test_a_popup_that_never_follows_is_given_up(bus, start, fault):
    """It answers with an old state, or doesn't connect: replaced twice, then the notification. The app still works."""
    listener, c = start(tune=NEVER)
    (listener.qs / fault).touch()
    bus.op("call", State="incoming", LineIdentification=ANNA)
    assert [e[2] for e in until(lambda: bus.op("log"), "the notification")] == ["Incoming call"]
    # Counted by the listener: a popup that is ended before it got to write its own line was started all the same.
    assert listener.log().count("popup: doesn't answer, ending it") == listener.log().count("popup: ended with") == 3
    until(lambda: not listener.processes(), "the last popup to end")
    assert c.command("hangup", call=c.calls("incoming")[0]["id"])["ok"]
    c.calls()


def test_answers_in_between_make_up_for_an_earlier_hang(bus, start):
    listener, c = start(tune={**HANG, "popup.HEALTHY": 0.1})
    bus.op("call", State="incoming", LineIdentification=ANNA)
    hung = 0
    for _ in range(3):                          # one hang more than there may be without answers in between
        until(lambda: listener.popups() and listener.popups()[-1] != hung, "the next popup")
        asked = listener.pings()
        until(lambda: listener.pings() > asked + 6, "answers")       # 6 times PING_EVERY: more than HEALTHY
        hung = listener.popups()[-1]
        os.kill(hung, signal.SIGSTOP)
    until(lambda: listener.popups()[-1] != hung and not alive(hung), "still a popup")
    assert replaced(listener) >= 3 and bus.op("log") == []


def test_no_pings_without_a_call(bus, start):
    listener, c = start(tune={**HANG, **CALM})  # nothing hangs here
    bus.op("call", State="incoming", LineIdentification=ANNA)
    until(lambda: listener.pings() > 1, "pings")
    bus.op("end", call=1)
    c.calls()
    until(lambda: (listener.qs / "calls").read_text() == "0", "the popup to know that the call is over")
    asked = listener.pings()                    # every ping from before is counted: the popup reads them in order
    time.sleep(0.4)                             # eight times PING_EVERY: with a ping after the end this fails, never without
    assert listener.pings() == asked and len(listener.popups()) == 1


# ---------------------------------------------------------------- the process

def test_a_new_unit_waits_for_the_end_of_the_call(bus, start, tmp_path):
    """refresh rewrote it: systemd has to start the listener again, and not in the middle of a call."""
    unit = tmp_path / "config/systemd/user/ios-studio-calls.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("old\n" + SERVICE)
    listener, c = start(XDG_CONFIG_HOME=str(tmp_path / "config"), INVOCATION_ID="1")
    bus.op("call", State="active", LineIdentification=ANNA)
    c.calls("active")
    unit.write_text("the new one")
    listener.client().calls("active")
    assert listener.proc.poll() is None
    bus.op("end", call=1)
    assert listener.proc.wait(15) == 76


@pytest.mark.parametrize("in_call", [False, True])
def test_new_code_under_an_old_unit_renews_the_unit(bus, tmp_path, in_call):
    """An update that only restarted the listener: what the old unit forbids, the new code can need."""
    file = tmp_path / "config/systemd/user/ios-studio-calls.service"
    file.parent.mkdir(parents=True)
    old = SERVICE.replace(" AF_BLUETOOTH", "")
    assert old != SERVICE
    file.write_text(f"[Service]\n{old}")
    bus.op("bluez")
    bus.op("service")
    bus.op("connect")
    if in_call:
        bus.op("call", State="active", LineIdentification=ANNA)
    listener = ListenerProcess(tmp_path, bus, autostart=False, INVOCATION_ID="1")
    try:
        if in_call:
            listener.start()
            c = listener.client()
            c.calls("active")
            until(lambda: (listener.qs / "systemctl").exists(), "systemd to read the new unit")
            assert SERVICE in file.read_text()
            assert c.command("hide", calls=[])["ok"]       # it is still there, with the new unit written
            bus.op("end", call=1)
            c.calls()                                      # the call first: its end is told before the listener leaves
        else:
            listener.spawn()                               # it may be through before anybody could see it listen
        assert listener.proc.wait(15) == 76
        assert SERVICE in file.read_text()
        assert (listener.qs / "systemctl").read_text() == "--user daemon-reload\n"
        listener.start()                                   # systemd, with the new unit
        again = listener.client()
        again.until(lambda s: s["phones"])
        assert again.command("hide", calls=[])["ok"]
        assert listener.stop() == 0                        # once: this one ran until it was told to stop,
        assert (listener.qs / "systemctl").read_text() == "--user daemon-reload\n"      # and found nothing to renew
    finally:
        listener.stop()


def test_a_new_unit_waits_until_the_calls_are_known(bus, tmp_path):
    """A listener that starts in the middle of a call hears of it a moment later. With its new unit written before that,
    "no call yet" isn't "no call": it must not start again under the call."""
    file = tmp_path / "config/systemd/user/ios-studio-calls.service"
    file.parent.mkdir(parents=True)
    file.write_text("[Service]\n" + SERVICE.replace(" AF_BLUETOOTH", ""))
    bus.op("bluez")
    bus.op("service")
    bus.op("connect")
    bus.op("call", State="active", LineIdentification=ANNA)
    bus.op("hang", methods=["GetManagedObjects"])          # PipeWire takes its time to say which phones it has
    listener = ListenerProcess(tmp_path, bus, {"telephony.RELIST": 0.01}, autostart=False, INVOCATION_ID="1")
    try:
        listener.spawn()
        until(lambda: SERVICE in file.read_text() and bus.op("held") or listener.proc.poll() is not None, "the new unit")
        until(lambda: listener.listens() or listener.proc.poll() is not None, "the listener's socket")
        assert listener.proc.poll() is None, listener.log()
        c = listener.client()                              # one that comes makes it look for an update as well
        assert c.command("hide", calls=[])["ok"]
        bus.op("hang", methods=[])
        bus.op("release", error=["org.freedesktop.DBus.Error.Failed", "busy"])        # it asks again, and is told
        c.calls("active")
        bus.op("end", call=1)
        c.calls()
        assert listener.proc.wait(15) == 76
    finally:
        listener.stop()


def test_one_listener_and_a_clean_stop(bus, start):
    listener, c = start()
    second = subprocess.run(listener.argv, env=listener.env, capture_output=True, text=True, timeout=30)
    assert second.returncode == 75 and "already running" in second.stderr
    assert c.command("mute", on=False)["ok"]               # the first one didn't notice
    listener.proc.send_signal(signal.SIGTERM)
    assert listener.proc.wait(15) == 0
    assert not listener.socket.exists()


def test_restarts_itself_after_an_update(bus, start, tmp_path):
    """An update replaced the code: new code from the next moment without a call, on the same pid."""
    copy = tmp_path / "app/helper"
    shutil.copytree(ROOT / "helper", copy, ignore=shutil.ignore_patterns("__pycache__"))
    listener, c = start()
    listener.stop()
    listener.runtime.mkdir(parents=True)
    listener.argv[listener.argv.index(str(ROOT / "helper"))] = str(copy)
    listener.start()
    c = listener.client()
    bus.op("call", State="active", LineIdentification=ANNA)
    c.calls("active")
    module = copy / "iosstudio/calls/protocol.py"
    module.write_text(module.read_text().replace("PHONE_TIMEOUT = 10.0", "PHONE_TIMEOUT = 9.0"))
    bus.op("change", call=1, Name="Anna")
    c.until(lambda s: s["calls"] and s["calls"][0]["name"] == "Anna")     # not in the middle of a call
    bus.op("end", call=1)
    c.calls()
    assert c.line() == {}                                                  # and now it hangs up
    until(listener.listens, "the new listener")
    assert listener.proc.poll() is None
    assert listener.client().until(lambda s: s["phones"])["calls"] == []


# ---------------------------------------------------------------- contact names and photos

PNG = png()
VCARDS = (f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Anna Petrosyan\r\nTEL;type=CELL:099 000 000\r\nPHOTO;ENCODING=b;TYPE=PNG:"
          f"{base64.b64encode(PNG).decode()}\r\nEND:VCARD\r\nBEGIN:VCARD\r\nVERSION:3.0\r\nFN:\u202eBen\u202c Carter\r\nTEL:{BEN}\r\n"
          "END:VCARD\r\n").encode()
QUICK = {"phonebook.SETTLE": 0.01, "phonebook.AFTER_CALL": 0.01, "phonebook.TICK": 0.05}


@pytest.fixture
def phonebook(bus):
    """phonebook(connect=…, select=…, transfer=…): an obexd on the same bus."""
    running = []

    def run(**plan):
        running.append(FakeObex(bus, VCARDS, **plan))
        return running[-1]
    yield run
    for obex in running:
        obex.close()


def private_files(listener) -> list[Path]:
    return [p for p in listener.runtime.rglob("*") if p.is_file() and p.name not in ("calls.lock", "calls.sock")]


def test_contacts_name_the_caller_in_the_first_line(bus, start, phonebook):
    obex = phonebook()
    listener, c = start(tune=QUICK)
    assert c.state["contacts"] == "off" and obex.log("session") == []
    assert c.command("book-switch", on=True)["ok"]
    c.until(lambda s: s["contacts"] == "ready")
    until(lambda: obex.op("sessions") == 0, "the recent calls, and the end of the session")
    assert obex.log("session") == [[IPHONE, {"Target": "pbap", "Channel": 13}]] and private_files(listener) == []
    n = bus.op("call", State="incoming", LineIdentification=ANNA, Name="NETWORK")
    c.until(lambda s: s["calls"])
    [call] = c.state["calls"]                    # no line without the name went out before
    assert call["name"] == "Anna Petrosyan" and Path(call["photo"]).read_bytes() == PNG
    assert Path(call["photo"]).parent == listener.runtime / "call-photos" and private_files(listener) == [Path(call["photo"])]
    bus.op("call", State="waiting")
    c.until(lambda s: len(s["calls"]) == 2)
    assert (c.state["calls"][1]["name"], c.state["calls"][1]["photo"]) == ("", "")
    bus.op("change", call=2, LineIdentification=BEN)               # the number comes late
    c.until(lambda s: s["calls"][1]["name"] == "Ben Carter")
    bus.op("end", call=n)
    c.until(lambda s: len(s["calls"]) == 1)
    assert private_files(listener) == []
    bus.op("end", call=2)
    c.calls()
    assert (listener.tmp / "state/ios-studio/calls-contacts.json").read_text().split() == ["{", '"contacts":', "true", "}"]
    assert not re.search("Anna|Ben|AA:BB", listener.log())


def test_no_wakeups_while_nothing_happens(bus, start, phonebook):
    """With the contacts read, the listener sleeps: no thread runs for a second."""
    obex = phonebook()
    listener, c = start(tune=QUICK)
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "ready")
    until(lambda: obex.log("closed"), "the end of the session")

    def wakeups() -> int:
        return sum(int(re.search(r"^voluntary_ctxt_switches:\s*(\d+)", (t / "status").read_text(), re.M)[1])
                   for t in Path(f"/proc/{listener.proc.pid}/task").iterdir())

    def in_a_second() -> int:
        before = wakeups()
        time.sleep(1)
        return wakeups() - before
    until(lambda: in_a_second() == 0, "a second without a wakeup")


@pytest.mark.parametrize("stuck", [{"connect": "hang"}, {"select": "hang"}, {"transfer": "hang"}, {"transfer": "stall"}])
def test_a_stuck_obexd_never_delays_a_call(bus, start, phonebook, stuck):
    """obexd holds the read at one step and never lets go, and no limit of the listener ends that wait here. So a call
    that had to wait for the contacts would never come. It comes, works, and ends the read; the next read begins after it."""
    obex = phonebook(**stuck)
    waits = ("CONNECT_TIMEOUT", "STEP_TIMEOUT", "FIRST_TIMEOUT", "STALL_TIMEOUT", "READ_TIMEOUT")
    listener, c = start(tune={**QUICK, **{f"phonebook.{name}": FOR_EVER for name in waits}})

    def half_written() -> bool:
        """The listener took the file's name away when obexd had opened it: its own descriptor is what is left of it."""
        for fd in Path(f"/proc/{listener.proc.pid}/fd").iterdir():
            with contextlib.suppress(OSError):
                if os.readlink(fd).endswith("/pb.vcf (deleted)") and fd.stat().st_size:
                    return True
        return False

    def hangs(read: int) -> None:
        """The read is where `stuck` holds it: every read asks once for what hangs, and fake_obex.py keeps count."""
        until(lambda: len(obex.log("session")) == read, "the next read")
        if "select" in stuck or "connect" in stuck:
            until(lambda: obex.op("held") == read, "the question that waits")
        if "transfer" in stuck:
            until(lambda: obex.pulls() == read, "the transfer")
        if stuck.get("transfer") == "stall":
            until(half_written, "half of the contacts")
    assert c.command("book-switch", on=True)["ok"]
    for read in range(1, 4):
        hangs(read)
        n = bus.op("call", State="incoming", LineIdentification=ANNA)
        [call] = c.calls("incoming")
        assert c.command("answer", call=call["id"])["ok"]
        c.calls("active")
        bus.op("end", call=n)
        c.calls()
    hangs(4)
    assert c.state["contacts"] == "loading"
    assert c.command("book-switch", on=False)["ok"]
    until(lambda: obex.op("sessions") == 0, "the end of the session")
    assert c.until(lambda s: s["contacts"] == "off") and private_files(listener) == []


def test_contacts_off_in_a_call_and_on_again(bus, start, phonebook):
    phonebook()
    listener, c = start(tune=QUICK)
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "ready")
    bus.op("call", State="incoming", LineIdentification=ANNA, Name="NETWORK")
    c.until(lambda s: s["calls"] and s["calls"][0]["photo"])
    assert c.command("book-switch", on=False)["ok"]
    c.until(lambda s: s["contacts"] == "off" and s["calls"][0]["name"] == "NETWORK" and not s["calls"][0]["photo"])
    assert private_files(listener) == []


def test_the_helper_switches_contacts_off_whoever_else_is_there(bus, start, phonebook):
    """With eight clients it still gets through. When it really can't, it says so and nothing claims that they are off."""
    phonebook()
    listener, c = start(tune={**QUICK, "server.KEPT_TIME": FOR_EVER})      # the helper may take its time to say what it wants
    others = [listener.client() for _ in range(7)]

    def helper(*args) -> dict:
        return helper_json("calls", *args, env=listener.env)
    assert helper("contacts", "--on")["ok"]
    c.until(lambda s: s["contacts"] == "ready")
    bus.op("call", State="incoming", LineIdentification=ANNA)
    c.until(lambda s: s["calls"] and s["calls"][0]["photo"])
    assert helper("contacts", "--off")["ok"]
    c.command("hide", calls=[])                                  # reads up to its answer: the state came before
    assert c.state["contacts"] == "off" and c.state["calls"][0]["name"] == "" and private_files(listener) == []
    assert error(c.command("contacts", query="", offset=0, limit=5)) == "not-ready"
    assert helper("contacts", "--on")["ok"]
    c.until(lambda s: s["contacts"] == "loading")                # it waits for the call to end
    os.kill(listener.proc.pid, signal.SIGSTOP)
    try:                                                         # it never answers: the helper needn't wait 1 s and 5 s twice
        impatient = {**listener.env, "IOSSTUDIO_CALLS_STATUS_TIMEOUT": "0.1", "IOSSTUDIO_CALLS_COMMAND_TIMEOUT": "0.1"}
        refused = helper_json("calls", "contacts", "--off", env=impatient)
        assert error(refused) == "not-told" and refused["error"]["fix"]["section"] == "calls"
    finally:
        os.kill(listener.proc.pid, signal.SIGCONT)
    assert helper("contacts", "--off")["ok"]
    c.until(lambda s: s["contacts"] == "off")
    assert all(o.command("hide", calls=[])["ok"] for o in others)


def test_contacts_the_iphone_refuses(bus, start, phonebook):
    obex = phonebook(connect="forbidden")
    _, c = start(tune=QUICK)
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "not-allowed")
    obex.op("set", connect="ok")                 # Sync Contacts was turned on; "Try again"
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "ready")


def test_contacts_after_a_crash_and_a_stop_in_the_middle(bus, start, phonebook):
    obex = phonebook()
    listener, c = start(tune=QUICK)
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "ready")
    until(lambda: obex.log("closed"), "the end of the session")
    bus.op("call", State="incoming", LineIdentification=ANNA)
    c.until(lambda s: s["calls"] and s["calls"][0]["photo"])
    listener.crash()
    assert len(private_files(listener)) == 1
    bus.op("end", call=1)
    obex.op("set", transfer="stall")
    listener.start()                             # remembers the switch, and removes the photo
    until(lambda: obex.pulls() == 2, "the second read")
    until(lambda: private_files(listener) == [], "the file to go")      # as soon as PullAll has answered
    listener.proc.terminate()
    assert listener.proc.wait(5) == 0
    until(lambda: obex.op("sessions") == 0, "the end of the session")


def called(number, when, name="") -> bytes:
    return (f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:{name}\r\nTEL:{number}\r\nX-IRMC-CALL-DATETIME:{when}\r\nEND:VCARD\r\n").encode()


def test_lists_for_the_calls_page(bus, start, phonebook):
    """Contacts, recent calls and pictures over the socket, with two clients and a call in between."""
    obex = phonebook()
    obex.lists(ich=called(ANNA, "20261222T090000Z") + called(BEN, "20261222T080000Z"), mch=called(ANNA, "20261222T090000Z"))
    listener, c = start(tune=QUICK)
    page = {"offset": 0, "limit": 50}
    assert c.command("contacts", query="", **page)["error"]["code"] == "not-ready"
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "ready")
    until(lambda: c.command("recents", list="all", **page)["ok"], "the recent calls")
    everyone = c.command("contacts", query="", **page)
    anna, ben = everyone["items"]
    assert everyone["total"] == 2 and (anna["name"], anna["photo"], ben["name"], ben["photo"]) == ("Anna Petrosyan", True, "Ben Carter", False)
    assert c.command("contacts", query="petr", **page)["items"] == [anna]
    recent = c.command("recents", list="all", **page)
    assert recent["items"] == [
        {"id": anna["id"], "name": "Anna Petrosyan", "photo": True, "number": ANNA, "kind": "missed", "time": 1797930000, "count": 1},
        {"id": ben["id"], "name": "Ben Carter", "photo": False, "number": BEN, "kind": "incoming", "time": 1797926400, "count": 1}]
    assert obex.op("sessions") == 0 and len(obex.log("session")) == 1 and private_files(listener) == []

    other = listener.client()
    path = Path(c.command("photo", contact=anna["id"])["path"])
    assert path.read_bytes() == PNG and other.command("photo", contact=recent["items"][0]["id"])["path"] == str(path)
    c.close()
    other.until(lambda s: s["contacts"] == "ready")
    assert other.command("photo", contact=ben["id"])["path"] == "" and path.exists()      # the other one still shows it
    obex.lists(ich=called(BEN, "20261222T100000Z"))
    n = bus.op("call", State="incoming", LineIdentification=BEN)
    other.calls("incoming")
    assert other.command("contacts", query="", **page)["ok"]
    bus.op("end", call=n)
    other.until(lambda s: s["book"] > recent["book"])                                                # read again after the call
    assert [i["time"] for i in other.command("recents", list="all", **page)["items"]] == [1797933600]
    assert obex.pulls() == 1 and obex.pulls("ich") == 2                                    # not the contacts
    other.close()
    until(lambda: private_files(listener) == [], "the picture to go")
    last = listener.client()
    assert last.command("book-switch", on=False)["ok"]
    assert last.command("contacts", query="", **page)["error"]["code"] == "not-ready"
    assert not re.search("Anna|Ben|AA:BB|petr|0?99 ?000 ?000", listener.log())


def test_the_page_sees_sync_contacts_being_switched_on(bus, start, phonebook):
    obex = phonebook(shares=False)
    _listener, c = start(tune={**QUICK, "phonebook.WATCH": 0.05})

    def questions() -> int:
        return len(obex.log("session"))
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "not-allowed")
    asked = quiet(questions)                                          # nobody shows that step: the iPhone is left alone
    page = _listener.client()
    assert page.command("contacts-watch", on=1)["error"]["code"] == "bad-args"
    assert page.command("contacts-watch", on=True)["ok"]
    until(lambda: questions() >= asked + 3, "more questions")
    page.close()                                                      # the window was closed
    quiet(questions)                                                  # after the one that was on its way, no more
    assert c.state["contacts"] == "not-allowed"
    assert c.command("contacts-watch", on=True)["ok"]
    obex.op("set", shares=True)
    c.until(lambda s: s["contacts"] == "loading")
    c.until(lambda s: s["contacts"] == "ready" and s["book"])
    assert c.command("contacts", query="", offset=0, limit=5)["total"] == 2


@pytest.mark.parametrize("how", ["forbidden", "error", "disconnect", "stall"])
def test_recent_calls_that_fail_do_not_cost_the_names(bus, start, phonebook, how):
    obex = phonebook(**{"lists transfer": how})
    obex.lists(ich=called(ANNA, "20261222T090000Z"))
    # Only a list that stops half-way needs a limit to end it. The contacts before it come in one piece.
    listener, c = start(tune={**QUICK, **({"phonebook.STALL_TIMEOUT": 0.2} if how == "stall" else {})})
    c.command("book-switch", on=True)
    c.until(lambda s: s["contacts"] == "ready" and s["book"] >= 2)
    assert "couldn't be read" in c.command("recents", list="all", offset=0, limit=5)["error"]["message"]
    assert c.command("contacts", query="", offset=0, limit=5)["total"] == 2
    bus.op("call", State="incoming", LineIdentification=ANNA)
    c.until(lambda s: s["calls"] and s["calls"][0]["name"] == "Anna Petrosyan")
    until(lambda: obex.op("sessions") == 0, "the end of the session")


# ---------------------------------------------------------------- leaks

def footprint(pid: int) -> dict:
    proc = Path(f"/proc/{pid}")
    status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
    return {"fds": len(list((proc / "fd").iterdir())), "threads": int(status["Threads"]),
            "children": (proc / f"task/{pid}/children").read_text().split(), "kb": int(status["RssAnon"].split()[0])}


def test_nothing_piles_up(bus, start):
    """500 calls and 200 clients: file descriptors, threads and children back where they were, memory flat. The bus's own
    count of the listener's signal subscriptions doesn't move either."""
    listener, c = start(tune={"popup.LINGER": 0.05})
    listener.popup_exit(0)                      # popups come and go too
    pid = listener.proc.pid

    def round_of(calls: int, clients: int) -> None:
        for _ in range(calls // 50):
            bus.op("burst", n=50)
            bus.op("call", State="incoming", LineIdentification=ANNA)
            c.until(lambda s: [x["number"] for x in s["calls"]] == [ANNA])       # read everything the burst sent
            bus.op("end", call=1)
            c.calls()
        for _ in range(clients):
            client = Client(listener.socket)
            assert client.line()["event"] == "state"
            client.close()

    def settled() -> dict:
        until(lambda: not footprint(pid)["children"], "the popups to end")
        for _ in range(3):
            assert c.command("mute", on=False)["ok"]       # past everything that was still queued
        return footprint(pid)
    rules = match_rules(bus)
    round_of(100, 50)                           # warm: caches and arenas are filled
    before = settled()
    round_of(500, 200)
    after = settled()
    assert {k: after[k] for k in ("fds", "threads", "children")} == {k: before[k] for k in ("fds", "threads", "children")}
    assert after["kb"] - before["kb"] < 1500, (before, after)
    assert match_rules(bus) == rules


def match_rules(bus) -> list[int]:
    """How many signal subscriptions each connection of the private bus has."""
    r = subprocess.run(["busctl", f"--address={bus.address}", "--json=short", "call", "org.freedesktop.DBus",
                        "/org/freedesktop/DBus", "org.freedesktop.DBus.Debug.Stats", "GetAllMatchRules"],
                       capture_output=True, text=True, timeout=15)
    if r.returncode != 0:                       # a dbus-daemon built without statistics
        return []
    return sorted(n for name, rules in json.loads(r.stdout)["data"][0].items() if (n := len(rules)))


def test_demo_listener(tmp_path):
    """IOSSTUDIO_DEMO_CALLS: a made-up iPhone without D-Bus, on which the commands work."""
    if not has_pygobject():                     # it needs no gi, but the system Python has to be there
        pytest.skip("needs the system Python")
    listener = ListenerProcess(tmp_path, None, IOSSTUDIO_DEMO="1", IOSSTUDIO_DEMO_CALLS="waiting")
    try:
        c = listener.client()
        first, second = c.calls("active", "waiting")
        assert first["since"] and c.state["phones"][0]["audio"]
        assert c.command("answer", call=second["id"])["ok"]
        c.calls("held", "active")
        assert c.command("mute", on=True)["ok"]
        c.until(lambda s: s["muted"])
        assert c.command("tones", phone=second["phone"], tones="1#")["ok"]
        assert c.command("hangup", call=second["id"])["ok"]
        c.calls("active")
        assert c.command("hangup", call=first["id"])["ok"]
        c.until(lambda s: not s["calls"] and not s["muted"])
        assert c.command("dial", phone=first["phone"], number="112")["ok"]
        c.calls("dialing")
        assert listener.popups() == []
    finally:
        assert listener.stop() == 0


@pytest.mark.parametrize("kind, states, withheld", [
    ("incoming", ["incoming"], False), ("active", ["active"], False), ("withheld", ["incoming"], True),
    ("dialing", ["dialing"], False), ("none", [], False)])
def test_demo_scenarios(tmp_path, kind, states, withheld):
    if not has_pygobject():
        pytest.skip("needs the system Python")
    listener = ListenerProcess(tmp_path, None, IOSSTUDIO_DEMO_CALLS=kind)
    try:
        calls = listener.client().calls(*states)
        assert [c["withheld"] for c in calls] == [withheld] * len(states)
    finally:
        assert listener.stop() == 0


def test_demo_setup_from_nothing(tmp_path):
    """Every step of the guided setup, with the same replies as the real thing."""
    if not has_pygobject():
        pytest.skip("needs the system Python")
    # The demo's pauses at a fiftieth: 0.06 s between the steps of the pairing, 0.16 s until the contacts are shared.
    listener = ListenerProcess(tmp_path, None, IOSSTUDIO_DEMO="1", IOSSTUDIO_DEMO_CALLS="setup", IOSSTUDIO_DEMO_DELAY="0.02")

    def calls(*args) -> dict:
        reply = helper_json("calls", *args, env=listener.env)
        assert reply["ok"], reply
        return {**reply["data"], **{r["id"]: r["ok"] for r in reply["data"]["requirements"]}}

    def steps(c, key: str) -> list[str]:
        out = []

        def look(s):
            if s[key] not in out:
                out.append(s[key])
            return s[key] == "ready"
        c.until(look)
        return out
    try:
        c = listener.client()
        c.until(lambda s: s["service"] == "ready")
        assert (seen(c), c.state["computer"], c.state["contacts"], c.state["phones"]) == (("none", ""), "omarchy", "off", [])
        status = calls("status")
        assert (status["enabled"], status["contacts"], status["obex"], "sync-contacts" in status) == (False, False, False, False)
        assert calls("enable")["enabled"]
        time.sleep(0.25)                                                 # nothing happens by itself: four steps long
        listener.client().until(lambda s: s["iphone"] == "none")
        assert c.command("connect")["ok"]                                # the Bluetooth panel was opened
        assert steps(c, "iphone")[-3:] == ["paired", "connected", "ready"] and seen(c)[1] == c.state["phones"][0]["name"] != ""
        assert calls("contacts", "--on")["obex"] is False
        c.until(lambda s: s["contacts"] == "unavailable")
        out = subprocess.run([str(ROOT / "bin/iosstudio-helper"), "calls", "contacts", "--install"], env=listener.env,
                             capture_output=True, text=True, timeout=30).stdout
        assert json.loads(out.splitlines()[-1])["ok"], out
        c.until(lambda s: s["contacts"] == "not-allowed")
        assert calls("status")["sync-contacts"] is False
        time.sleep(0.4)                                                  # nobody looks at that step: twice as long
        listener.client().until(lambda s: s["contacts"] == "not-allowed")
        assert c.command("contacts-watch", on=True)["ok"]
        assert steps(c, "contacts")[-2:] == ["loading", "ready"]
        assert c.command("contacts", query="", offset=0, limit=50)["ok"] and calls("status")["sync-contacts"]
    finally:
        assert listener.stop() == 0


@pytest.mark.parametrize("contacts, state, name", [
    ("", "ready", "Anna Petrosyan"), ("not-allowed", "not-allowed", ""), ("unavailable", "unavailable", ""),
    ("loading", "loading", ""), ("off", "off", "")])
def test_demo_contacts(tmp_path, contacts, state, name):
    if not has_pygobject():
        pytest.skip("needs the system Python")
    listener = ListenerProcess(tmp_path, None, IOSSTUDIO_DEMO_CALLS="waiting", IOSSTUDIO_DEMO_CONTACTS=contacts)
    try:
        c = listener.client()
        anna, ben = c.calls("active", "waiting")
        c.until(lambda s: s["contacts"] == state)
        assert (anna["name"], bool(anna["photo"]), bool(ben["photo"])) == (name, bool(name), False)
        if name:
            assert Path(anna["photo"]).read_bytes().startswith(b"\x89PNG")
    finally:
        assert listener.stop() == 0
