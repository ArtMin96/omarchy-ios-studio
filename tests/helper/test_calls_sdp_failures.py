"""What the phonebook makes of a phone whose service search fails (ObexLink.open in helper/iosstudio/calls/phonebook.py):
the real D-Bus code under the system Python, with obexd's stand-in on a private bus to see that it is never asked. The
search itself (sdp.py) is tested in test_calls_sdp.py; here it only fails, in each way it can. No Bluetooth."""
from __future__ import annotations

import pytest
import test_calls_transfer_cap as cap

from iosstudio.calls import phonebook
from iosstudio.calls.phonebook import LOADING, READY, UNAVAILABLE

bus = cap.bus
IPHONE = cap.IPHONE


@pytest.mark.parametrize("found, said, again", [
    ("timeout", "contacts: service timeout", True),         # the phone doesn't answer
    ("down", "contacts: service failed", True),             # out of range, or no Bluetooth
    ("broken", "contacts: service failed", True),           # an answer that is no answer
    ("0", "contacts: service no-service", False),           # no phonebook over RFCOMM: nothing to try again
])
def test_a_service_search_that_fails(bus, found, said, again):
    bus.start(f"sdp={found}")
    bus.update(IPHONE)
    first = bus.state(UNAVAILABLE)
    assert said in bus.said() and "contacts: read" not in bus.said()
    assert bus.log("session") == [] and bus.op("log") == []         # obexd was never asked
    if again:
        [wait] = first["waits"]
        assert phonebook.RETRIES[0] - cap.rules.WAIT < wait <= phonebook.RETRIES[0]
    else:
        assert first["waits"] == []
    for _ in range(5):                                              # the user: try again
        assert bus.book.ask(["turn", True])["state"] == LOADING
        bus.state(UNAVAILABLE)
    assert bus.said().count(said) == 6 and bus.op("log") == []
    bus.until(lambda: bus.book.ask(["state"])["fds"] <= first["fds"], "each connection to the bus to be closed")
    assert bus.book.ask(["state"])["threads"] <= first["threads"]
    bus.nothing_left()


def test_a_service_search_that_works_names_its_channel(bus):
    bus.start("sdp=7")
    bus.update(IPHONE)
    bus.state(READY)
    assert bus.log("session") == [[IPHONE, {"Target": "pbap", "Channel": 7}]]
    bus.nothing_left()
