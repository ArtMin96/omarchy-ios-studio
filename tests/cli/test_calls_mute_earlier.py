"""A volume mixer's mute of one call must not silence the next one: the real listener as a process, with a fake iPhone
on a private D-Bus and stand-ins for pw-dump and pw-cli (support/calls.py).

WirePlumber keeps a stream's `mute` by the stream's name and puts it on the stream of the iPhone's next call. Here that
is a stream that is already muted when the call's sound comes. The same logic without processes, and its error paths,
are in tests/helper/test_calls_mic.py."""
from __future__ import annotations

import re

import pytest

from support.calls import CallsBus, ListenerProcess, stream, until
from support.calls_mic import follow_reports, reported

CALLER = "+37499000000"
MUTE = '{ softMute: true, params: [ "channelmix.lock-volumes" true ] }'
CLEAR = "{ mute: false }"


@pytest.fixture
def bus():
    bus = CallsBus()
    bus.op("bluez")
    bus.op("service")
    bus.op("connect")
    yield bus
    bus.close()


@pytest.fixture
def listen(bus, tmp_path):
    """listen(*streams): the listener, started now, and a client that has its first state. `in_call`: the call's sound
    is there already, so its pw-dump starts with it and can't be changed for one that says what it printed."""
    started = []

    def run(*streams: dict, in_call: bool = False):
        listener = ListenerProcess(tmp_path, bus, streams=streams)
        started.append(listener)
        if not in_call:
            follow_reports(listener)
        client = listener.client()
        client.until(lambda s: s["service"] == "ready" and s["phones"])
        return listener, client
    yield run
    for listener in started:
        listener.stop()
        assert "Traceback" not in listener.log(), listener.log()
        assert not re.search(r"\d{5}|\+\d", listener.log()), "a number in the log"
        until(lambda: not listener.processes(), "everything the listener started to end", 5)


def sets(listener) -> list:
    """What pw-cli was told since the test last put streams there."""
    return listener.pipewire().get("sets", [])


def props(listener) -> dict:
    """Of the one stream that is there."""
    [only] = listener.pipewire()["streams"]
    return only["info"]["params"]["Props"][0]


def the_call_before(bus, c) -> None:
    """A call that came and went. From here on the listener has seen the iPhone without a call, so the next one is new."""
    bus.op("call", State="incoming", LineIdentification=CALLER)
    c.calls("incoming")
    bus.op("end", call=1)
    c.calls()


def test_a_new_call_does_not_start_with_the_mute_of_the_one_before(bus, listen):
    listener, c = listen(stream(50, user_mute=True))
    shown = []

    def audio(s) -> bool:
        shown.append(s["muted"])
        return bool(s["calls"]) and s["phones"][0]["audio"]
    the_call_before(bus, c)
    bus.op("call", State="incoming", LineIdentification=CALLER)
    bus.op("sound", state="pending")
    bus.op("sound", state="active")
    c.until(audio)
    until(lambda: sets(listener) == [[50, CLEAR]], "the earlier mute to be taken off")
    reported(listener, {50: False})
    bus.op("change", call=1, Name="Anna")
    c.until(lambda s: audio(s) and s["calls"][0]["name"] == "Anna")
    assert not any(shown), shown                                   # the popup never said "muted"
    listener.set_streams(stream(50, user_mute=True))               # a mixer, now: that one is the user's
    c.until(lambda s: s["muted"])
    assert c.command("mute", on=True)["ok"]                        # it waits for everything before it
    assert sets(listener) == [[50, MUTE]]


def test_a_mixers_mute_while_it_rings_survives_the_new_stream_at_the_answer(bus, listen):
    listener, c = listen(stream(50))
    the_call_before(bus, c)
    bus.op("call", State="incoming", LineIdentification=CALLER)
    bus.op("sound", state="pending")
    bus.op("sound", state="active")
    c.until(lambda s: s["calls"] and s["phones"][0]["audio"])
    reported(listener, {50: False})
    listener.set_streams(stream(50, user_mute=True))
    c.until(lambda s: s["muted"])
    assert "sets" not in listener.pipewire()
    bus.op("change", call=1, State="active")                       # answered: the link is closed and opened again
    bus.op("sound", state="idle")
    listener.set_streams()
    c.until(lambda s: not s["phones"][0]["audio"])
    bus.op("sound", state="pending")
    listener.set_streams(stream(51, user_mute=True))               # WirePlumber gives the new stream what the old one had
    bus.op("sound", state="active")
    reported(listener, {51: True})
    c.until(lambda s: s["phones"][0]["audio"] and s["muted"])
    assert c.command("mute", on=True)["ok"]                        # it waits for everything before it
    until(lambda: props(listener)["softMute"], "the new stream's mute")
    assert {value for _node, value in sets(listener)} == {MUTE}    # nothing took the mixer's mute off the new stream
    assert props(listener)["mute"] is True
    assert c.command("mute", on=False)["ok"]                       # Unmute is the user's word: it ends both
    c.until(lambda s: not s["muted"])
    assert props(listener)["mute"] is False and props(listener)["softMute"] is False


def test_a_listener_that_starts_in_the_middle_of_a_call_keeps_the_mute_it_finds(bus, listen):
    bus.op("call", State="active", LineIdentification=CALLER)
    bus.op("sound", state="pending")
    bus.op("sound", state="active")
    listener, c = listen(stream(50, user_mute=True), in_call=True)
    c.until(lambda s: s["calls"] and s["muted"])
    assert c.command("mute", on=True)["ok"]
    assert sets(listener) == [[50, MUTE]]
    assert c.state["muted"] or c.until(lambda s: s["muted"])
