"""A transfer that goes over its size limit is stopped at once, and not only when the read is over
(helper/iosstudio/calls/phonebook.py): the real D-Bus code under the system Python against the fake obexd
(tests/support/fake_obex.py) on a private bus. No Bluetooth.

The driver here is the one of test_calls_phonebook.py with three things more: what the phone's service search gives
(`sdp=…`), a gate in front of the parser (`hold`, `release`), and the recent calls (`recents`)."""
from __future__ import annotations

import pytest
import test_calls_phonebook as rules

from iosstudio.calls.phonebook import READY
from support import ROOT
from support.fake_desktop_bus import SYSTEM_PYTHON

IPHONE = rules.IPHONE
BIG = "+37499000002"

DRIVER = """
import asyncio, json, logging, sys, threading
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from iosstudio.calls import contacts, phonebook, sdp
from iosstudio.calls.protocol import Refused
from gi.repository import GLib
tune = dict(item.split("=") for item in sys.argv[3:])
found = tune.pop("sdp", "13")
async def channel(_address):                     # never this computer's Bluetooth
    if found == "timeout":
        raise TimeoutError
    if found == "down":
        raise OSError(112, "Host is down")
    if found == "broken":
        raise sdp.Broken
    return int(found)
sdp.channel = channel
logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
for name, value in tune.items():
    setattr(phonebook, name, float(value))

# The real parser, behind a gate: while it is shut, the test looks at what obexd was told in the meantime.
gate, parsing, read_book = threading.Event(), threading.Event(), contacts.read_book
gate.set()
def gated(file, stop):
    parsing.set()
    gate.wait(60)
    return read_book(file, stop)
contacts.read_book = gated

def loop_glib():
    while True:
        GLib.MainContext.default().iteration(True)
threading.Thread(target=loop_glib, daemon=True).start()

async def main():
    book = phonebook.Phonebook(Path(sys.argv[2]), lambda: None)
    book.start()
    reader = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    while line := await reader.readline():
        op, *args = json.loads(line)
        out = None
        if op == "turn":
            book.turn(*args)
        elif op == "update":
            book.update(args[0], {k: tuple(v) for k, v in args[1].items()})
        elif op == "caller":
            out = book.caller(*args)
        elif op == "recents":
            try:
                out = [[call["kind"], call["count"]] for call in book.recents().all]
            except Refused as exc:
                out = [exc.code]
        elif op == "hold":
            gate.clear()
        elif op == "release":
            gate.set()
        elif op == "stop":
            await book.stop()
        if out is None:
            out = {"state": book.state, "busy": bool(book._task), "parsing": parsing.is_set(),
                   "waits": [when - book.now() for when, _failed, _book in book._due.values()],
                   "fds": len(list(Path("/proc/self/fd").iterdir())), "threads": threading.active_count()}
        print(json.dumps(out), flush=True)
asyncio.run(main())
"""


class ObexBus(rules.ObexBus):
    def start(self, *tune: str) -> None:
        with open(self.log_path, "ab") as err:
            self.book = rules.Process([SYSTEM_PYTHON, "-I", "-c", DRIVER, str(ROOT / "helper"), str(self.runtime),
                                       *rules.FAST, *tune], self.address, err)
        self.book.ask(["turn", True])

    def said(self) -> list[str]:
        """What the phonebook logged, as the journal would have it."""
        return self.log_path.read_text().splitlines()


@pytest.fixture
def bus():
    bus = ObexBus()
    yield bus
    bus.close()


def huge() -> bytes:
    """Two contacts, then one that never ends for the fake's "endless" transfer."""
    return (rules.card() + rules.card("Big", BIG) + b"BEGIN:VCARD\r\nNOTE:" + b"x" * (4 << 20) + b"\r\nEND:VCARD\r\n")


def test_a_phonebook_over_the_limit_stops_before_it_is_parsed(bus):
    """obexd goes on writing for as long as its session is there: the session ends first, the parser comes after."""
    bus.vcf.write_bytes(huge())
    bus.set(transfer="endless")
    bus.start()
    bus.book.ask(["hold"])
    bus.update(IPHONE)
    bus.until(lambda: bus.book.ask(["state"])["parsing"], "the parser")
    bus.until(lambda: bus.log("closed"), "the end of the session, while the parser has not begun")
    assert bus.log("closed") == [["owner left"]] and bus.op("sessions") == 0
    assert bus.log("remove failed") == [[]]              # the file's name was gone long before obexd cleaned up
    assert bus.book.ask(["state"])["busy"]
    bus.book.ask(["release"])
    bus.state(READY)
    bus.update(IPHONE, c=(IPHONE, BIG))                  # what came until then counts
    assert bus.book.ask(["caller", "c"])[0] == "Big"
    bus.update(IPHONE)
    assert [name for name, *_ in bus.log("pull")] == ["pb"] and len(bus.log("session")) == 1
    bus.nothing_left()


def test_a_list_of_calls_over_the_limit_ends_the_session(bus):
    """The lists behind it would wait for a transfer that nobody reads any more."""
    calls = bus.tmp / "calls.vcf"
    calls.write_bytes(rules.called() * 400)
    bus.set(lists={name: str(calls) for name in ("ich", "och", "mch")}, **{"lists transfer": "endless"})
    bus.start("MAX_LIST_BYTES=65536")
    bus.update(IPHONE)
    bus.state(READY)
    bus.until(lambda: bus.log("closed"), "the end of the session")
    assert [name for name, *_ in bus.log("pull")] == ["pb", "ich"] and [name for name, in bus.log("size")] == ["pb", "ich"]
    assert bus.book.ask(["recents"]) == [["incoming", 200]]         # what came until then counts
    assert not [line for line in bus.said() if line.startswith("recent calls:")]
    bus.nothing_left()


def test_a_list_of_calls_under_the_limit_is_whole(bus):
    calls = bus.tmp / "calls.vcf"
    calls.write_bytes(rules.called() * 400)
    bus.set(lists={"och": str(calls)})
    bus.start("MAX_LIST_BYTES=65536")
    bus.update(IPHONE)
    bus.state(READY)
    assert [name for name, *_ in bus.log("pull")] == ["pb", "och"] and bus.book.ask(["recents"]) == [["outgoing", 200]]
    bus.nothing_left()
