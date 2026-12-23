"""What a state line of the calls listener is made of (helper/iosstudio/calls/model.py, docs/calls-protocol.md), and the
`connecting` field in demo mode (demo.py). No gi and no D-Bus."""
from __future__ import annotations

import asyncio

from iosstudio.calls.demo import DemoPhone
from iosstudio.calls.model import State

AG = "/org/pipewire/Telephony/ag1"


def test_a_state_line_has_these_fields_and_no_others():
    """Every field is one that a client shows or acts on: a new one belongs in docs/calls-protocol.md too."""
    state = State()
    state.add_phone(AG)
    state.add_call(f"{AG}/call1", {"State": "incoming", "Multiparty": True})
    line = state.public()
    assert set(line) == {"service", "sound", "muted", "computer", "iphone", "iphoneName", "connecting", "contacts", "book",
                         "phones", "calls"}
    assert set(line["phones"][0]) == {"id", "name", "audio", "switching"}
    assert set(line["calls"][0]) == {"id", "phone", "state", "number", "withheld", "name", "photo", "since"}
    assert line["connecting"] is False


def test_what_nothing_shows_is_no_change():
    """PipeWire says whether a call is part of a conference. No client shows that, so no state line goes out for it."""
    state = State()
    state.add_phone(AG)
    call = state.add_call(f"{AG}/call1", {"State": "active"})
    assert not state.update_call(call.path, {"Multiparty": True})
    assert state.update_call(call.path, {"Multiparty": True, "State": "held"})


def test_the_demo_says_when_it_connects_for_calls(monkeypatch):
    """The made-up iPhone of the guided setup: paired, connected and being connected for calls, then there for calls."""
    monkeypatch.setenv("IOSSTUDIO_DEMO_CALLS", "setup")
    state, seen = State(), []

    async def run():
        phone = DemoPhone(state, lambda: seen.append((state.iphone, state.connecting)), lambda _phone: None, lambda: None)
        phone.start()
        await phone.connect()                    # stands in for the pairing in the Bluetooth panel
        await phone.arrived.wait()
        await phone.stop()
    asyncio.run(run())
    assert seen == [("none", False), ("paired", False), ("connected", True), ("ready", False)]
