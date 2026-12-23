"""A read of the phonebook that ends early lets go of what it had read (helper/iosstudio/calls/phonebook.py): no Book is
left in memory when a call, the switch or the time limit stopped the parser, or the file wasn't a phonebook.

Counted with the garbage collector off, as an idle listener has it: it allocates too little for a collection to run, so
whatever only a collection can free stays for hours. Each case runs in a Python of its own, the one of this test run and
the system's (the listener's; 3.14 here, where asyncio.wait() keeps the cancelled task in a cycle with its own frames).
A made-up link, and a gate in the real parser: nothing here waits for a time to pass.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from support import ROOT
from support.fake_desktop_bus import SYSTEM_PYTHON

SCRIPT = r'''
import asyncio, gc, json, sys, tempfile, threading
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from iosstudio.calls import contacts, phonebook

CASE, WAIT = sys.argv[2], 20
IPHONE, NUMBER = "AA:BB:CC:DD:EE:FF", "+99900000001"
CARDS, GATE = 2000, 90                  # the parser asks whether to stop every 64 lines: 90 times is half of the cards
PEOPLE = b"".join(b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Placeholder Person %d\r\nTEL:+9990%07d\r\nTEL:0990%07d\r\nEND:VCARD\r\n"
                  % (i, i, i) for i in range(CARDS))
CALL = b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Placeholder Person 1\r\nTEL:+99900000001\r\nX-IRMC-CALL-DATETIME;RECEIVED:20260101T090000\r\nEND:VCARD\r\n"
data = b"this is not a phonebook\r\n" if CASE == "broken" else PEOPLE


class Link:
    async def open(self, address): pass
    async def select(self, listing): self.listing = listing
    async def size(self): return CARDS + 1 if self.listing == "pb" else CASE == "off-in-calls"
    async def pull(self, path, offset, count): Path(path).write_bytes(data if self.listing == "pb" else CALL)
    async def finished(self, timeout): return True
    def close(self): pass


# The real parsers. When `armed`, one stops in the middle of its work until the gate opens.
gate, parsing, armed = threading.Event(), threading.Event(), ""

def gated(name, real, at):
    def parse(*args):
        *first, stop = args
        asked = 0
        def slow():
            nonlocal asked
            asked += 1
            if armed == name and asked == at:
                parsing.set()
                gate.wait(WAIT)
            return stop()
        return real(*first, slow)
    setattr(contacts, name, parse)

gated("read_book", contacts.read_book, GATE)
gated("read_calls", contacts.read_calls, 1)


class Clock:
    t = 1000.0
    def __call__(self): return self.t


def alive() -> int:
    return sum(isinstance(o, contacts.Book) for o in gc.get_objects())


async def stopped(book, stop) -> None:
    """The parser is in the middle of it; `stop` ends the read; then everything about it is over."""
    task = book._task
    assert await asyncio.to_thread(parsing.wait, WAIT), "the parser never got there"
    stop()
    await asyncio.wait([task])              # the read has given up, the thread doesn't know yet
    gate.set()
    await book.forgotten()


async def main():
    global armed
    phonebook.SETTLE = phonebook.RECENT = 0
    clock = Clock()
    gc.collect()
    gc.disable()
    with tempfile.TemporaryDirectory() as folder:
        book = phonebook.Phonebook(Path(folder), lambda: None, Link, clock)
        book.start()
        book.turn(True)
        ring = lambda: book.update([IPHONE], {"call": (IPHONE, NUMBER)})
        if CASE == "call":                  # it rings while the first read parses
            armed = "read_book"
            book.update([IPHONE], {})
            await stopped(book, ring)
        elif CASE in ("timeout", "broken"):
            phonebook.PARSE_TIMEOUT = -1.0 if CASE == "timeout" else 30.0
            book.update([IPHONE], {})
            await asyncio.wait([book._task])
            await book.forgotten()
            assert book.state == phonebook.UNAVAILABLE, book.state
        elif CASE == "off":                 # there is a book; it rings while the next read parses; then the switch goes off
            book.update([IPHONE], {})
            await asyncio.wait([book._task])
            assert book.state == phonebook.READY and alive() == 1, (book.state, alive())
            clock.t += 1
            book.update([], {})
            armed = "read_book"
            book.update([IPHONE], {})
            await stopped(book, ring)
            assert alive() == 1, alive()    # the one that is kept, and nothing of the read that was stopped
            book.turn(False)
            await book.forgotten()
        elif CASE == "off-in-calls":        # the book is there; the switch goes off while the recent calls are parsed
            armed = "read_calls"
            book.update([IPHONE], {})
            await stopped(book, lambda: book.turn(False))
        print(json.dumps({"alive": alive(), "kept": len(book._books)}), flush=True)
        await book.stop()

asyncio.run(main())
'''

PYTHONS = sorted({sys.executable, *([SYSTEM_PYTHON] if os.access(SYSTEM_PYTHON, os.X_OK) else [])})


def left(python: str, case: str) -> dict:
    done = subprocess.run([python, "-I", "-c", SCRIPT, str(ROOT / "helper"), case], capture_output=True, text=True,
                          timeout=120, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"})
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


@pytest.mark.slow
@pytest.mark.parametrize("python", PYTHONS, ids=lambda path: "system-python" if path == SYSTEM_PYTHON else "this-python")
@pytest.mark.parametrize("case", ["call", "timeout", "broken", "off", "off-in-calls"])
def test_a_read_that_was_stopped_leaves_no_book_behind(python, case):
    assert left(python, case) == {"alive": 0, "kept": 0}
