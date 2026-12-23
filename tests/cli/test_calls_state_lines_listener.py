"""The real listener sends a state line when the state changed, and for nothing else: counted over a whole call, and
while the iPhone is asked again and again whether it shares its contacts by now.

Many of the listener's events change nothing that a client sees (the call's sound that is about to come, an iPhone
that answers what it answered before). Each used to send the whole state again, to every client. The rule itself is in
the socket's server: tests/helper/test_calls_state_lines.py."""
from __future__ import annotations

import pytest
from test_calls_listener import CALM, QUICK, VCARDS

from support.calls import IPHONE, CallsBus, Client, FakeObex, ListenerProcess, stream, until

CALLER = "+37499000000"


class Recorder(Client):
    """A client that keeps every state line it was sent."""

    def __init__(self, path):
        super().__init__(path)
        self.lines: list[dict] = []

    def line(self) -> dict:
        msg = super().line()
        if msg.get("event") == "state":
            self.lines.append(msg)
        return msg

    def all_so_far(self) -> list[dict]:
        """Every state line that went out before now: a command's answer comes after them, in the order they were sent.
        `alive` changes nothing when it comes from anybody but the popup."""
        assert self.command("alive", seq=0)["ok"]
        return self.lines


def changes(lines: list[dict]) -> list[dict]:
    """What each line changed against the one before it. Fails for a line that changed nothing, and for a number that
    doesn't count the lines."""
    out = []
    for before, after in zip(lines, lines[1:]):
        assert after["seq"] == before["seq"] + 1, (before, after)
        changed = {key: after[key] for key in after if key != "seq" and after[key] != before.get(key)}
        assert changed, f"the same state was sent twice: {after}"
        out.append(changed)
    return out


@pytest.fixture
def bus():
    bus = CallsBus()
    bus.op("bluez", names={IPHONE: "Alex's iPhone"})
    bus.op("service")
    bus.op("connect")
    yield bus
    bus.close()


@pytest.fixture
def listening(bus, tmp_path):
    """listening(tune): the listener and a client that has seen the iPhone."""
    made = []

    def start(tune=None) -> tuple[ListenerProcess, Recorder]:
        made.append(ListenerProcess(tmp_path, bus, {**CALM, **(tune or {})}, [stream(50)]))
        client = Recorder(made[-1].socket)
        made[-1].clients.append(client)
        client.until(lambda s: s["service"] == "ready" and [p["name"] for p in s["phones"]] == ["Alex's iPhone"])
        return made[-1], client
    yield start
    for listener in made:
        listener.stop()


def test_every_line_of_a_call_says_something_new(bus, listening):
    """A call from its ring to its end, with all that happens around its sound."""
    _listener, client = listening()
    del client.lines[:-1]                                       # from the state before the call
    bus.op("call", State="incoming", LineIdentification=CALLER)
    [call] = client.calls("incoming")
    assert client.command("answer", call=call["id"])["ok"]
    client.calls("active")
    bus.op("sound", state="pending")
    bus.op("sound", state="active")
    client.until(lambda s: s["phones"][0]["audio"])
    assert client.command("mute", on=True)["ok"]
    client.until(lambda s: s["muted"])
    assert client.command("mute", on=True)["ok"]                # once more: nothing new
    assert client.command("sound", where="computer")["ok"]      # where it is already
    assert client.command("mute", on=False)["ok"]
    client.until(lambda s: not s["muted"])
    bus.op("sound", state="idle")
    client.until(lambda s: not s["phones"][0]["audio"])
    assert client.command("hangup", call=call["id"])["ok"]
    client.calls()
    seen = changes(client.all_so_far())
    assert len(seen) >= 6                                       # the ring, the answer, the sound, two mutes, the end


def test_an_iphone_that_keeps_refusing_its_contacts_sends_one_line(bus, listening):
    """The page's step "turn on Sync Contacts" has the listener ask the iPhone every few seconds. As long as the answer
    is the same, no client hears of it."""
    obex = FakeObex(bus, VCARDS, shares=False)
    try:
        listener, client = listening({**QUICK, "phonebook.WATCH": 0.05})
        assert client.command("book-switch", on=True)["ok"]
        client.until(lambda s: s["contacts"] == "not-allowed")
        page = Recorder(listener.socket)
        listener.clients.append(page)
        asked = len(obex.log("session"))
        assert page.command("contacts-watch", on=True)["ok"]
        until(lambda: len(obex.log("session")) >= asked + 4, "the iPhone to be asked four more times")
        assert [line["contacts"] for line in page.all_so_far()] == ["not-allowed"]     # the one it got when it connected
        changes(client.all_so_far())
        obex.op("set", shares=True)                             # and a change is told
        page.until(lambda s: s["contacts"] == "ready" and s["book"])
        changes(page.all_so_far())
    finally:
        obex.close()
