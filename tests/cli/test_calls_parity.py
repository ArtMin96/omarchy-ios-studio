"""The demo's listener refuses what the real one refuses, in the same words. The state lines have the same keys by
construction (both print State.public()); what could drift unnoticed is the error of a command, where the made-up iPhone
(calls/demo.py) and the real one behind D-Bus (calls/telephony.py) each have code of their own. Both listeners are brought
into the same situation, and every command that must fail there is sent to both."""
from __future__ import annotations

import pytest

from support.calls import IPHONE, CallsBus, Client, ListenerProcess

NUMBER = "+15550100"            # a number that nobody has
PHONE, CALL = "<the phone>", "<the first call>"
# Wherever calls are: (command, arguments, code)
ALWAYS = [
    ("fly", {}, "bad-args"),
    ("answer", {}, "bad-args"), ("answer", {"call": "gone"}, "call-gone"),
    ("hangup", {"call": 7}, "bad-args"), ("hangup", {"call": "gone"}, "call-gone"),
    ("swap", {}, "bad-args"), ("swap", {"phone": "gone"}, "no-phone"),
    ("tones", {"phone": PHONE, "tones": "abc"}, "bad-args"), ("tones", {"phone": "gone", "tones": "1"}, "no-phone"),
    ("dial", {"phone": PHONE, "number": "not a number"}, "bad-args"), ("dial", {"phone": "gone", "number": "112"}, "no-phone"),
    ("mute", {}, "bad-args"), ("sound", {"where": "moon"}, "bad-args"),
    ("book-switch", {}, "bad-args"), ("contacts-watch", {"on": "yes"}, "bad-args"), ("hide", {"calls": "all"}, "bad-args"),
    ("contacts", {"query": "", "offset": 0, "limit": 5}, "not-ready"), ("contacts", {"query": 1}, "bad-args"),
    ("recents", {"list": "all", "offset": 0, "limit": 5}, "not-ready"), ("recents", {"list": "old"}, "bad-args"),
    ("photo", {"contact": "1-1"}, "not-ready"), ("photo", {}, "bad-args"),
]
# kind (IOSSTUDIO_DEMO_CALLS): the calls of the real iPhone, and what must fail there on top
SITUATIONS = {
    "none": ([], [("swap", {"phone": PHONE}, "call-gone"), ("tones", {"phone": PHONE, "tones": "1"}, "call-gone"),
                  ("mute", {"on": True}, "call-gone")]),
    "incoming": (["incoming"], [("swap", {"phone": PHONE}, "call-changed"), ("tones", {"phone": PHONE, "tones": "1"}, "call-changed"),
                                ("dial", {"phone": PHONE, "number": "112"}, "call-changed"), ("mute", {"on": True}, "mute-failed")]),
    "active": (["active"], [("answer", {"call": CALL}, "call-changed"), ("swap", {"phone": PHONE}, "call-changed")]),
    "waiting": (["active", "waiting"], [("swap", {"phone": PHONE}, "call-changed"), ("answer", {"call": CALL}, "call-changed"),
                                         ("dial", {"phone": PHONE, "number": "112"}, "call-changed")]),
    "dialing": (["dialing"], [("dial", {"phone": PHONE, "number": "112"}, "call-changed"),
                              ("answer", {"call": CALL}, "call-changed"), ("swap", {"phone": PHONE}, "call-changed")]),
}


def refusal(client: Client, command: str, arguments: dict) -> dict:
    """The error of `command` with the names of this listener's own phone and calls filled in."""
    calls = client.state["calls"]
    names = {PHONE: client.state["phones"][0]["id"], CALL: calls[0]["id"] if calls else ""}
    reply = client.command(command, **{key: names.get(value, value) if isinstance(value, str) else value
                                       for key, value in arguments.items()})
    assert reply["ok"] is False, (command, arguments, reply)
    return reply["error"]


@pytest.mark.parametrize("kind", list(SITUATIONS))
def test_the_demo_refuses_what_the_real_listener_refuses(tmp_path, kind):
    states, more = SITUATIONS[kind]
    bus = CallsBus()
    real = demo = None
    try:
        bus.op("bluez", names={IPHONE: "Alex's iPhone"})
        bus.op("service")
        bus.op("connect")
        for folder in ("real", "demo"):
            (tmp_path / folder).mkdir()
        real = ListenerProcess(tmp_path / "real", bus)
        demo = ListenerProcess(tmp_path / "demo", None, IOSSTUDIO_DEMO="1", IOSSTUDIO_DEMO_CALLS=kind, IOSSTUDIO_DEMO_CONTACTS="off")
        for state in states:
            bus.op("call", State=state, LineIdentification=NUMBER)
        clients = real.client(), demo.client()
        for client in clients:
            client.until(lambda s: s["phones"])
            client.calls(*states)
            assert client.state["contacts"] == "off"
        for command, arguments, code in ALWAYS + more:
            from_real, from_demo = (refusal(client, command, arguments) for client in clients)
            assert from_real == from_demo and from_real["code"] == code, (command, arguments, from_real, from_demo)
        for client in clients:                                           # and none of it changed anything
            assert [call["state"] for call in client.state["calls"]] == states
    finally:
        for listener in (real, demo):
            if listener:
                listener.stop()
        bus.close()
