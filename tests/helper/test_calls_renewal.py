"""When a listener whose code or unit was replaced starts again (Listener.renew_code in helper/iosstudio/calls/listener.py):
between calls, so not before the sound service has said which calls there are. The listener in process with a made-up
backend; no D-Bus. tests/cli/test_calls_listener.py has the same with the real one."""
from __future__ import annotations

import asyncio

import pytest

from iosstudio.calls.listener import Listener
from iosstudio.calls.model import NO_BLUETOOTH, NO_TELEPHONY, READY
from iosstudio.calls.phonebook import Phonebook

AG = "/org/pipewire/Telephony/ag1"
OWNER = ":1.7"


class Backend:
    def __init__(self, *_callbacks):
        pass


class Mic:
    on_change = None

    def follow(self, _on):
        pass

    def streams(self, _addresses):
        return []


def updated(tmp_path, demo: bool = False) -> Listener:
    """A listener that has just started, and whose code was replaced since."""
    listener = Listener(Backend, Mic(), tmp_path / "calls.sock", demo, phonebook_class=Phonebook)
    listener._code = None
    return listener


def told(listener: Listener, source: str, service: str, *phones: bool | None) -> None:
    """What telephony.py has put into the state: whose calls they are, and for each iPhone whether its calls were listed
    (None: not answered yet, False: that failed)."""
    listener.state.source, listener.state.service = source, service
    for number, listed in enumerate(phones, 1):
        listener.state.add_phone(f"{AG}{number}").listed = listed


@pytest.mark.parametrize("what, again", [
    ((OWNER, NO_TELEPHONY), False),              # it hasn't said yet which iPhones it has
    ((OWNER, READY, None), False),               # nor which calls this one has
    ((OWNER, READY, True, None), False),
    ((OWNER, READY, False), False),              # it couldn't say: there may be one
    (("", NO_TELEPHONY), True),                  # no sound service, so no calls
    ((OWNER, NO_BLUETOOTH), True),               # off, or no adapter: no iPhone either
    ((OWNER, READY), True),
    ((OWNER, READY, True, True), True)])
def test_it_starts_again_only_when_it_knows_that_there_is_no_call(tmp_path, what, again):
    async def main():
        listener = updated(tmp_path)
        told(listener, *what)
        listener.renew_code()
        assert listener.restart is listener.stopping.is_set() is again
    asyncio.run(main())


def test_nobody_has_said_anything_yet(tmp_path):
    async def main():
        listener = updated(tmp_path)
        listener.renew_code()
        assert not listener.restart
        told(listener, "", NO_TELEPHONY)         # and then: there is no sound service
        listener._changed()
        assert listener.restart                  # without waiting for a client or a call
    asyncio.run(main())


def test_the_answer_is_what_it_waited_for(tmp_path):
    async def main():
        listener = updated(tmp_path)
        told(listener, OWNER, READY, None)
        listener._changed()
        assert not listener.restart
        listener.state.phones[f"{AG}1"].listed = True
        listener._changed()
        assert listener.restart
    asyncio.run(main())


def test_a_call_in_the_answer_ends_first(tmp_path):
    async def main():
        listener = updated(tmp_path)
        told(listener, OWNER, READY, True)
        call = listener.state.add_call(f"{AG}1/call1", {"State": "active"}, live=False)
        listener.popup.update = lambda _calls: None        # no window here
        listener._changed()
        assert not listener.restart
        listener.state.remove_call(call.path)
        listener._changed()
        assert listener.restart
    asyncio.run(main())


def test_the_demo_knows_its_calls_from_the_start(tmp_path):
    async def main():
        listener = updated(tmp_path, demo=True)
        listener.renew_code()
        assert listener.restart
    asyncio.run(main())
