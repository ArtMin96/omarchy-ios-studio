"""The notification for a call whose popup can't be shown (Listener.popup_failed in helper/iosstudio/calls/listener.py)
says what to do and not who it is: no name and no number goes to the desktop's notification service, so there is also
no second wording for a hidden caller. The listener in process with a made-up backend; no D-Bus."""
from __future__ import annotations

import asyncio

import pytest

from iosstudio.calls.listener import Listener
from iosstudio.calls.phonebook import Phonebook

AG = "/org/pipewire/Telephony/ag1"
NUMBER, NETWORK, CONTACT = "+14155550118", "WIRELESS CALLER", "Anna Placeholder"
RINGS = ("Incoming call", "Answer it on your iPhone.")
RUNS = ("Call on your iPhone", "Use your iPhone to end it.")


class Backend:
    """What the listener needs of the iPhone here: somebody to notify."""

    def __init__(self, *_callbacks):
        self.notified: list[tuple[str, str]] = []

    async def notify(self, title: str, body: str) -> None:
        self.notified.append((title, body))


class Mic:
    on_change = None


def notified(tmp_path, *calls: dict, contact: str = "") -> list[tuple[str, str]]:
    """What the user is told when the popup gave up with these calls."""
    async def main():
        listener = Listener(Backend, Mic(), tmp_path / "calls.sock", phonebook_class=Phonebook)
        listener.state.add_phone(AG)
        for number, props in enumerate(calls, 1):
            call = listener.state.add_call(f"{AG}/call{number}", props)
            listener.state.set_contact(call, contact)
        await listener.popup_failed()
        return listener.backend.notified
    return asyncio.run(main())


@pytest.mark.parametrize("who, contact", [
    ({"LineIdentification": NUMBER}, ""), ({"LineIdentification": NUMBER, "Name": NETWORK}, ""),
    ({"LineIdentification": NUMBER}, CONTACT), ({"LineIdentification": "withheld"}, ""), ({}, "")])
@pytest.mark.parametrize("state, told", [("incoming", RINGS), ("waiting", RINGS), ("active", RUNS), ("held", RUNS),
                                         ("dialing", RUNS)])
def test_it_says_what_to_do_and_not_who_it_is(tmp_path, who, contact, state, told):
    [(title, body)] = notified(tmp_path, {"State": state, **who}, contact=contact)
    assert (title, body) == told
    for private in (NUMBER, NUMBER[-4:], NETWORK, CONTACT, "Anna", "caller", "Hidden", "Unknown"):
        assert private not in title + body


def test_a_call_that_rings_comes_first(tmp_path):
    assert notified(tmp_path, {"State": "active"}, {"State": "waiting"}) == [RINGS]


def test_nothing_without_a_call(tmp_path):
    assert notified(tmp_path) == []
