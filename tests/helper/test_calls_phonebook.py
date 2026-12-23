"""When the iPhone's phonebook is read and who is calling (helper/iosstudio/calls/phonebook.py): the rules with a made-up
link in process, without gi; then the real D-Bus code under the system Python against a fake obexd on a private bus."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import resource
import select
import shutil
import stat
import subprocess
import time
import unittest
from pathlib import Path

import pytest

from iosstudio.calls import phonebook
from iosstudio.calls.phonebook import (
    FAILED,
    FORBIDDEN,
    LOADING,
    MISSING,
    NO_SERVICE,
    NOT_ALLOWED,
    OFF,
    READY,
    TIMEOUT,
    UNAVAILABLE,
    Phonebook,
    ReadFailed,
    failure_kind,
)
from iosstudio.calls.protocol import Refused
from support import ROOT
from support.fake_desktop_bus import CONFIG, SYSTEM_PYTHON, has_pygobject
from support.pictures import jpeg
from support.short_dir import short_dir

IPHONE, OTHER = "AA:BB:CC:DD:EE:FF", "AA:BB:CC:DD:EE:00"
NUMBER = "+37499000000"
JPEG = jpeg()
PHOTO = base64.b64encode(JPEG).decode()


def card(name="Anna", number=NUMBER, photo=False) -> bytes:
    picture = f"PHOTO;ENCODING=b;TYPE=JPEG:{PHOTO}\r\n" if photo else ""
    return f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:{name}\r\nTEL:{number}\r\n{picture}END:VCARD\r\n".encode()


# -------------------------------------------------------------------- the rules

class Phone:
    """What the made-up iPhone and obexd do, and what was asked of them."""

    def __init__(self):
        self.fail: dict[str, str] = {}          # step -> kind
        self.data = card(photo=True)
        self.lists: dict[str, bytes] = {}       # ich, och, mch
        self.sizes: dict[str, int] = {}         # what GetSize says
        self.hold = ""                          # the transfer of this list stays unfinished
        self.reads: list[str] = []              # sessions
        self.pulls: list[str] = []
        self.open = 0
        self.most = 0

    def link(self) -> Link:
        return Link(self)


class Link:
    def __init__(self, phone: Phone):
        self.phone, self.is_open, self.path, self.listing = phone, False, None, ""

    def step(self, name: str) -> None:
        if kind := self.phone.fail.get(name) or self.phone.fail.get(f"{name} {self.listing}"):
            raise ReadFailed(kind, name)

    async def open(self, address):
        self.phone.reads.append(address)
        self.is_open = True
        self.phone.open += 1
        self.phone.most = max(self.phone.most, self.phone.open)
        await asyncio.sleep(0)
        self.step("service")
        self.step("session")

    async def select(self, listing):
        self.listing = listing
        self.step("select")

    async def size(self):
        self.step("size")
        return self.phone.sizes.get(self.listing, 2)

    async def pull(self, path, offset, _count):
        self.phone.pulls.append(self.listing)
        assert offset == (self.listing == "pb")
        self.step("pull")
        self.path = Path(path)
        assert stat.S_IMODE(self.path.stat().st_mode) == 0o600 and stat.S_IMODE(self.path.parent.stat().st_mode) == 0o700
        self.file = open(path, "r+b")

    async def finished(self, timeout):
        assert not self.path.parent.exists()    # nobody can open it by name any more
        self.file.write(self.phone.data if self.listing == "pb" else self.phone.lists.get(self.listing, b""))
        self.file.flush()
        while self.phone.hold == self.listing:
            await asyncio.sleep(0.001)
        self.step("transfer")
        return True

    def close(self):
        if self.is_open:
            self.is_open = False
            self.phone.open -= 1


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Rig:
    def __init__(self, folder: Path):
        self.folder, self.phone, self.clock, self.changes = folder, Phone(), Clock(), 0
        self.book = Phonebook(folder, self.changed, self.phone.link, self.clock)

    def changed(self):
        self.changes += 1

    async def until(self, check, what="it"):
        end = time.monotonic() + 10
        while not check():
            assert time.monotonic() < end, f"timed out waiting for {what}: {self.book.state}"
            await asyncio.sleep(0.001)

    async def state(self, state):
        await self.until(lambda: self.book.state == state and not self.book._task, state)

    async def after(self, seconds):
        """The clock jumps; the timer that was set for then runs now."""
        self.clock.t += seconds
        self.book._plan()
        await asyncio.sleep(0.01)
        await self.until(lambda: not self.book._task, "the read")

    async def connect(self, state=READY):
        self.book.turn(True)
        self.book.update([IPHONE], {})
        await self.after(phonebook.SETTLE)
        await self.state(state)


@pytest.fixture
def run(tmp_path):
    """Run an async test with a Rig, and check that nothing is left afterwards."""
    def runner(test):
        async def main():
            rig = Rig(tmp_path)
            await test(rig)
            await rig.book.stop()
            assert rig.phone.open == 0 and rig.phone.most <= 1
            assert rig.book.state == OFF and not rig.book._books and not rig.book._timer
            assert not list(tmp_path.iterdir())
        asyncio.run(main())
    return runner


def test_off_reads_nothing(run):
    async def test(rig):
        rig.book.update([IPHONE], {"c1": (IPHONE, NUMBER)})
        rig.book.update([IPHONE], {})
        await rig.after(99999)
        assert rig.book.state == OFF and not rig.phone.reads and rig.book.caller("c1") == ("", "")
    run(test)


def test_reads_when_the_iphone_connects_and_names_its_calls(run):
    async def test(rig):
        rig.book.turn(True)
        assert rig.book.state == READY                    # no iPhone, nothing to wait for
        rig.book.update([IPHONE], {})
        assert rig.book.state == LOADING and not rig.phone.reads
        await rig.after(phonebook.SETTLE)
        await rig.state(READY)
        rig.book.update([IPHONE], {"c1": (IPHONE, "099000000"), "c2": (IPHONE, "+37499000001"), "c3": (OTHER, NUMBER)})
        name, path = rig.book.caller("c1")
        assert name == "Anna" and Path(path).read_bytes() == JPEG
        assert rig.book.caller("c2") == rig.book.caller("c3") == rig.book.caller("gone") == ("", "")
        rig.book.update([IPHONE], {"c1": (IPHONE, "099000000")})
        assert rig.book.caller("c1") == (name, path) and len(list((rig.folder / "call-photos").iterdir())) == 1
        rig.book.update([IPHONE], {})
        assert not Path(path).exists() and rig.book.caller("c1") == ("", "")
    run(test)


def test_a_number_that_comes_late(run):
    async def test(rig):
        await rig.connect()
        rig.book.update([IPHONE], {"c1": (IPHONE, "")})
        assert rig.book.caller("c1") == ("", "")
        rig.book.update([IPHONE], {"c1": (IPHONE, NUMBER)})
        assert rig.book.caller("c1")[0] == "Anna"
    run(test)


def test_a_call_stops_the_read_and_it_starts_again_after(run):
    async def test(rig):
        rig.phone.hold = "pb"
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        rig.clock.t += phonebook.SETTLE
        rig.book._plan()
        await rig.until(lambda: rig.phone.open, "the read")
        rig.book.update([IPHONE], {"c1": (IPHONE, NUMBER)})
        await rig.until(lambda: not rig.phone.open, "the end of the read")
        rig.phone.hold = ""
        await rig.after(3600)
        assert len(rig.phone.reads) == 1 and rig.book.state == LOADING      # not while the call is there
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        await rig.state(READY)
        assert len(rig.phone.reads) == 2
    run(test)


def test_a_read_that_is_cancelled_before_it_began(run):
    """Its task never runs a line, so nothing in it can clean up."""
    async def test(rig):
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        rig.clock.t += phonebook.SETTLE
        rig.book._plan()                                                     # both in one turn of the loop:
        rig.book.turn(False)
        rig.book.turn(True)
        await rig.state(READY)
        for calls in ({"c1": (IPHONE, NUMBER)}, {}):                         # the contacts are old, and a call comes
            rig.clock.t += phonebook.MAX_AGE + 1
            rig.book.update([IPHONE], calls)
        rig.clock.t += phonebook.AFTER_CALL
        rig.book._plan()
        rig.book.update([IPHONE], {"c2": (IPHONE, NUMBER)})
        await asyncio.sleep(0.01)
        rig.book.update([IPHONE], {})
        assert rig.phone.pulls.count("pb") == 1
        await rig.after(phonebook.AFTER_CALL)
        assert rig.phone.pulls.count("pb") == 2 and rig.book.state == READY
    run(test)


def test_forgotten_means_forgotten(run, monkeypatch):
    """The answer to `off` waits for the thread that has the contacts in its hands."""
    async def test(rig):
        at = []

        def slowly(file, stop):
            at.append("reading")
            while not stop():
                time.sleep(0.001)
            time.sleep(0.05)
            at.append(file.closed)
            raise phonebook.contacts.Stopped
        monkeypatch.setattr(phonebook.contacts, "read_book", slowly)
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        rig.clock.t += phonebook.SETTLE
        rig.book._plan()
        await rig.until(lambda: at, "the thread")
        rig.book.turn(False)
        await rig.book.forgotten()
        assert at == ["reading", False] and not rig.book._threads and not rig.book._task and rig.phone.open == 0
    run(test)


def test_the_iphone_goes_in_the_middle(run):
    async def test(rig):
        rig.phone.hold = "pb"
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        rig.clock.t += phonebook.SETTLE
        rig.book._plan()
        await rig.until(lambda: rig.phone.open, "the read")
        rig.book.update([], {})
        await rig.until(lambda: not rig.phone.open, "the end of the read")
        await rig.after(99999)
        assert len(rig.phone.reads) == 1 and rig.book.state == READY
        rig.phone.hold = ""
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.SETTLE)
        await rig.state(READY)
    run(test)


def test_read_again_only_when_it_is_old(run):
    async def test(rig):
        await rig.connect()
        rig.book.update([], {})                           # out of the room and back
        rig.book.update([IPHONE], {})
        await rig.after(60)
        for hours, reads in ((11, 1), (12.1, 2), (1, 2)):
            rig.clock.t += hours * 3600 - (11 * 3600 if hours == 12.1 else 0)
            rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
            assert rig.book.caller("c")[0] == "Anna"
            rig.book.update([IPHONE], {})
            await rig.after(phonebook.AFTER_CALL)
            assert (rig.phone.pulls.count("pb"), rig.book.state) == (reads, READY)
        await rig.after(48 * 3600)                        # no timer of its own
        assert rig.phone.pulls.count("pb") == 2
    run(test)


def test_not_allowed_is_not_asked_again_and_again(run):
    async def test(rig):
        rig.phone.fail = {"session": FORBIDDEN}
        await rig.connect(NOT_ALLOWED)
        assert not rig.book._due and not rig.book._timer
        await rig.after(3600)
        assert len(rig.phone.reads) == 1
        rig.phone.fail = {}
        rig.book.turn(True)                               # the user: try again
        assert rig.book.state == LOADING
        await rig.state(READY)
    run(test)


NONE = {"pb": 0, "ich": 0, "och": 0, "mch": 0}


def test_nothing_in_any_list_means_not_allowed(run):
    """What iOS says while Sync Contacts is off."""
    async def test(rig):
        rig.phone.sizes = NONE
        await rig.connect(NOT_ALLOWED)
        assert rig.phone.pulls == [] and not rig.book._due and not rig.book._timer
        with pytest.raises(Refused):
            rig.book.book()
        rig.phone.sizes = {}
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})        # after a call it is asked again
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        assert rig.book.state == READY and len(rig.book.book()) == 1
        rig.phone.sizes = NONE                                    # switched off again
        await rig.after(phonebook.CALLS_AGE + 1)
        rig.book.refresh()
        await rig.state(NOT_ALLOWED)
        assert not rig.book._books and not rig.book._recents
    run(test)


@pytest.mark.parametrize("sizes, pulls", [
    ({"pb": 1, "ich": 0, "och": 0, "mch": 0}, []),                # only the owner's card
    ({"pb": 0, "ich": 0, "och": 3, "mch": 0}, ["och"]), ({"ich": 0}, ["pb", "och", "mch"])])
def test_lists_with_nothing_in_them_are_not_read(run, sizes, pulls):
    async def test(rig):
        rig.phone.sizes = sizes
        await rig.connect(READY)
        assert rig.phone.pulls == pulls and len(rig.book.book()) == ("pb" in pulls)
        assert rig.book.recents().all == []
    run(test)


def test_the_page_opens_after_a_no(run):
    async def test(rig):
        rig.phone.sizes = NONE
        await rig.connect(NOT_ALLOWED)
        rig.book.refresh()                                        # just asked
        assert not rig.book._due and not rig.book._task
        rig.phone.sizes = {}
        rig.clock.t += phonebook.WATCH + 1
        rig.book.refresh()
        assert rig.book.state == NOT_ALLOWED                      # nothing flickers until there is something
        await rig.state(READY)
    run(test)


@pytest.mark.parametrize("no", ["zero", "forbidden", "away"])
def test_watching(run, no):
    async def test(rig):
        rig.phone.sizes = NONE
        await rig.connect(NOT_ALLOWED)
        states = []
        rig.book.changed = lambda: states.append(rig.book.state)
        rig.phone.fail = {"forbidden": {"session": FORBIDDEN}, "away": {"service": TIMEOUT}}.get(no, {})
        rig.book.watch(True, "page")
        for asked in range(2, 6):
            assert rig.book._timer
            await rig.after(phonebook.WATCH)
            assert len(rig.phone.reads) == asked and rig.book.state == NOT_ALLOWED
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})        # not in a call
        await rig.after(60)
        assert len(rig.phone.reads) == 5
        rig.book.update([IPHONE], {})
        rig.phone.sizes, rig.phone.fail = {}, {}
        await rig.after(phonebook.AFTER_CALL)
        assert rig.book.state == READY and set(states) == {NOT_ALLOWED, LOADING, READY}
        assert states == sorted(states, key=[NOT_ALLOWED, LOADING, READY].index)
        await rig.after(3600)
        assert len(rig.phone.reads) == 6 and not rig.book._timer
    run(test)


@pytest.mark.parametrize("end", ["off", "gone", "late", "phone", "switch"])
def test_watching_ends(run, end):
    async def test(rig):
        rig.phone.sizes = NONE
        await rig.connect(NOT_ALLOWED)
        rig.book.watch(True, "page")
        rig.book.watch(True, "other")
        rig.book.watch(False, "other")
        if end == "off":
            rig.book.watch(False, "page")
        elif end == "gone":
            rig.book.client_gone("page")
        elif end == "phone":
            rig.book.update([], {})
        elif end == "switch":
            rig.book.turn(False)
        else:
            rig.clock.t += phonebook.WATCH_LIMIT
        for _ in range(4):
            await rig.after(60)
        assert len(rig.phone.reads) <= 2 and not rig.book._due and not rig.book._timer
        if end == "switch":
            rig.book.turn(True)
            await rig.state(NOT_ALLOWED)
    run(test)


def test_no_phonebook_service(run):
    """No way back to L2CAP, and nothing to try again."""
    async def test(rig):
        rig.phone.fail = {"service": NO_SERVICE}
        await rig.connect(UNAVAILABLE)
        for _ in range(5):
            await rig.after(700)
        assert len(rig.phone.reads) == 1 and not rig.book._due
    run(test)


def test_permission_taken_back_forgets_the_contacts(run):
    async def test(rig):
        await rig.connect()
        rig.phone.fail = {"session": FORBIDDEN}
        rig.clock.t += 13 * 3600
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        assert rig.book.state == NOT_ALLOWED and not rig.book._books
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        assert rig.book.caller("c") == ("", "")
    run(test)


def test_forbidden_right_after_a_session_is_too_soon_at_first(run):
    async def test(rig):
        rig.phone.fail = {"transfer": FAILED}
        await rig.connect(UNAVAILABLE)
        rig.phone.fail = {"session": FORBIDDEN}
        await rig.after(phonebook.RETRIES[0])
        assert rig.book.state == UNAVAILABLE and rig.book._due
        for _ in range(5):
            await rig.after(601)
        assert rig.book.state == NOT_ALLOWED and len(rig.phone.reads) <= 5 and not rig.book._due
    run(test)


@pytest.mark.parametrize("step, kind, reads", [
    ("session", FAILED, 4), ("session", TIMEOUT, 4), ("transfer", FAILED, 4), ("session", MISSING, 1), ("select", FORBIDDEN, 1)])
def test_retries_end(run, step, kind, reads):
    async def test(rig):
        rig.phone.fail = {step: kind}
        state = NOT_ALLOWED if kind == FORBIDDEN else UNAVAILABLE
        await rig.connect(state)
        for _ in range(10):
            await rig.after(700)
        assert len(rig.phone.reads) == reads and rig.book.state == state and not rig.book._timer
        rig.phone.fail = {}
        rig.book.update([], {})
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.SETTLE)
        await rig.state(READY)
    run(test)


def test_a_failed_refresh_keeps_the_contacts(run):
    async def test(rig):
        await rig.connect()
        rig.phone.fail = {"transfer": FAILED}
        rig.clock.t += 13 * 3600
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        assert len(rig.phone.reads) == 2 and rig.book.state == READY
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        assert rig.book.caller("c")[0] == "Anna"
    run(test)


@pytest.mark.parametrize("data, state", [(b"", READY), (b"<html>", UNAVAILABLE)])
def test_empty_and_nonsense(run, data, state):
    async def test(rig):
        rig.phone.data = data
        await rig.connect(state)
    run(test)


def test_turning_off_forgets_at_once(run):
    async def test(rig):
        await rig.connect()
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        path = Path(rig.book.caller("c")[1])
        assert path.exists()
        rig.book.turn(False)
        assert not path.exists() and rig.book.caller("c") == ("", "") and not rig.book._books and rig.book.state == OFF
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        await rig.state(READY)
    run(test)


def test_off_and_on_during_a_read(run):
    async def test(rig):
        rig.phone.hold = "pb"
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        rig.clock.t += phonebook.SETTLE
        rig.book._plan()
        await rig.until(lambda: rig.phone.open, "the read")
        rig.phone.hold = ""
        rig.book.turn(False)
        rig.book.turn(True)
        await rig.state(READY)
        assert len(rig.phone.reads) == 2
    run(test)


def test_two_iphones_one_after_the_other(run):
    async def test(rig):
        rig.book.turn(True)
        rig.book.update([IPHONE, OTHER, ""], {})
        await rig.after(phonebook.SETTLE)
        await rig.state(READY)
        assert sorted(rig.phone.reads) == [OTHER, IPHONE]
        rig.book.update([IPHONE, OTHER], {"a": (IPHONE, NUMBER), "b": (OTHER, NUMBER)})
        assert rig.book.caller("a")[1] != rig.book.caller("b")[1]
    run(test)


# ---------------------------------------------------------------- recent calls

def called(number=NUMBER, hour=9) -> bytes:
    return (f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:\r\nTEL:{number}\r\nX-IRMC-CALL-DATETIME:20261222T{hour:02d}0000Z\r\n"
            "END:VCARD\r\n").encode()


def ring(rig) -> None:
    """A call comes and ends."""
    rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
    rig.book.update([IPHONE], {})


def test_recent_calls_come_with_the_contacts(run):
    async def test(rig):
        rig.phone.lists = {"ich": called(), "mch": called("+37499000001", 10)}
        await rig.connect()
        assert rig.phone.reads == [IPHONE] and rig.phone.pulls == ["pb", "ich", "och", "mch"]
        assert [(c["name"], c["kind"]) for c in rig.book.recents().all] == [("", "missed"), ("Anna", "incoming")]
    run(test)


def test_recent_calls_are_read_again_after_a_call_and_on_request(run):
    async def test(rig):
        await rig.connect()
        rig.book.refresh()
        assert not rig.book._due                          # fresh
        version = rig.book.version()
        rig.phone.lists = {"och": called()}
        ring(rig)
        await rig.after(phonebook.AFTER_CALL - 1)
        assert len(rig.phone.reads) == 1
        await rig.after(1)
        assert rig.phone.pulls[4:] == ["ich", "och", "mch"] and rig.book.version() == version + 1
        rig.clock.t += phonebook.CALLS_AGE + 1
        rig.book.refresh()
        rig.book.refresh()
        await rig.after(0)
        assert rig.phone.pulls[7:] == ["ich", "och", "mch"] and rig.book.version() == version + 1      # nothing new
        rig.book.update([], {})                           # out of the room and back
        rig.clock.t += phonebook.CALLS_AGE + 1
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.SETTLE)
        assert rig.phone.pulls[10:] == ["ich", "och", "mch"] and not rig.book._timer
    run(test)


def test_no_refresh_during_a_call_or_without_an_iphone(run):
    async def test(rig):
        rig.book.refresh()
        await rig.connect()
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        rig.clock.t += 3600
        rig.book.refresh()
        await rig.after(60)
        assert len(rig.phone.reads) == 1 and not rig.book._timer
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        assert len(rig.phone.reads) == 2
        rig.book.update([], {})
        rig.clock.t += 3600
        rig.book.refresh()
        assert not rig.book._due and len(rig.book.recents().all) == 0 and len(rig.book.book()) == 1      # still shown
    run(test)


@pytest.mark.parametrize("fail, left", [
    ({"select ich": FORBIDDEN}, ["och", "mch"]), ({"transfer och": FAILED}, ["ich", "mch"]), ({"pull mch": FAILED}, ["ich", "och"]),
    ({"select ich": TIMEOUT}, [])])
def test_a_list_that_fails_costs_nothing_else(run, fail, left):
    async def test(rig):
        rig.phone.lists = {name: called(hour=9 + i) for i, name in enumerate(("ich", "och", "mch"))}
        rig.phone.fail = fail
        await rig.connect()
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        assert rig.book.caller("c")[0] == "Anna"
        if left:
            kinds = {"ich": "incoming", "och": "outgoing", "mch": "missed"}
            assert sorted(c["kind"] for c in rig.book.recents().all) == sorted(kinds[name] for name in left)
        else:
            with pytest.raises(Refused) as refused:
                rig.book.recents()
            assert refused.value.code == "not-ready" and "couldn't" in refused.value.message
            assert rig.phone.pulls == ["pb"]              # after a timeout the others would hang too
    run(test)


def test_a_call_while_the_lists_are_read_keeps_the_names(run):
    async def test(rig):
        rig.phone.hold = "och"
        rig.book.turn(True)
        rig.book.update([IPHONE], {})
        rig.clock.t += phonebook.SETTLE
        rig.book._plan()
        await rig.until(lambda: "och" in rig.phone.pulls, "the list")
        rig.book.update([IPHONE], {"c": (IPHONE, NUMBER)})
        assert rig.book.state == READY and rig.book.caller("c")[0] == "Anna"
        await rig.until(lambda: not rig.phone.open, "the end of the read")
        rig.phone.hold = ""
        rig.book.update([IPHONE], {})
        await rig.after(phonebook.AFTER_CALL)
        assert rig.phone.pulls == ["pb", "ich", "och", "ich", "och", "mch"]
    run(test)


def test_a_refused_refresh_is_too_soon_first_and_then_a_no(run):
    async def test(rig):
        await rig.connect()
        rig.phone.fail = {"session": FORBIDDEN}
        ring(rig)
        await rig.after(phonebook.AFTER_CALL)
        assert rig.book.state == READY and rig.book._due and rig.book.book()
        for _ in range(4):
            await rig.after(700)
        assert rig.book.state == NOT_ALLOWED and not rig.book._books and not rig.book._recents and not rig.book._due
        with pytest.raises(Refused):
            rig.book.book()
    run(test)


def test_new_contacts_name_the_calls_that_are_there(run):
    async def test(rig):
        rig.phone.lists = {"ich": called()}
        await rig.connect()
        rig.clock.t += 13 * 3600
        rig.phone.data, rig.phone.fail = card("Annie"), {"select ich": TIMEOUT}
        ring(rig)
        await rig.after(phonebook.AFTER_CALL)
        [call] = rig.book.recents().all
        assert call["name"] == "Annie" and call["id"] == rig.book.book().item(0)["id"]
    run(test)


def test_start_removes_what_a_crash_left(run):
    async def test(rig):
        for folder in ("phonebook-0123456789abcdef", "call-photos"):
            (rig.folder / folder).mkdir()
            (rig.folder / folder / "x").touch()
        rig.book.start()
        assert not list(rig.folder.iterdir())
    run(test)


def test_a_folder_that_cannot_be_written(run):
    async def test(rig):
        rig.book.folder = rig.folder / "missing"
        await rig.connect(UNAVAILABLE)
        rig.book.folder = rig.folder
    run(test)


@pytest.mark.parametrize("name, text, kind", [
    ("org.bluez.obex.Error.Failed", "GDBus.Error:org.bluez.obex.Error.Failed: OBEX Connect failed with 0x43", FORBIDDEN),
    ("org.bluez.obex.Error.Failed", "Forbidden", FORBIDDEN), ("org.bluez.obex.Error.Failed", "Unauthorized", FORBIDDEN),
    ("org.bluez.obex.Error.Failed", "Host is down (112)", FAILED),
    ("org.bluez.obex.Error.Failed", "Unable to find service record", FAILED),
    ("org.bluez.obex.Error.Forbidden", "Call Select first of all", FAILED),
    ("org.freedesktop.DBus.Error.ServiceUnknown", "The name is not activatable", MISSING),
    ("org.freedesktop.DBus.Error.NoReply", "", TIMEOUT), ("", "", FAILED)])
def test_failure_kinds(name, text, kind):
    assert failure_kind(name, text) == kind


# -------------------------------------------------------------------- the real D-Bus code

# The phonebook as the listener runs it: asyncio, and GLib in a thread. One JSON command per line, one answer each.
DRIVER = """
import asyncio, gc, json, logging, resource, sys, threading, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from iosstudio.calls import phonebook, sdp
from gi.repository import GLib
async def channel(_address):                     # never this computer's Bluetooth
    return 13
sdp.channel = channel
logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
for item in sys.argv[3:]:
    name, value = item.split("=")
    setattr(phonebook, name, float(value))

def loop_glib():
    while True:
        GLib.MainContext.default().iteration(True)
threading.Thread(target=loop_glib, daemon=True).start()

def rss():
    gc.collect()
    return int(next(l for l in open("/proc/self/status") if l.startswith("VmRSS")).split()[1])

async def main():
    book = phonebook.Phonebook(Path(sys.argv[2]), lambda: None)
    book.start()
    worst = 0.0
    async def pulse():
        nonlocal worst
        while True:
            t = time.monotonic()
            await asyncio.sleep(0.001)
            worst = max(worst, time.monotonic() - t)
    beat = None
    reader = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    while line := await reader.readline():
        op, *args = json.loads(line)
        out = None
        if op == "turn":
            book.turn(*args)
        elif op == "update":
            book.update(args[0], {k: tuple(v) for k, v in args[1].items()})
        elif op == "again":
            book._read_at.clear(); book.update([], {}); book.update(args[0], {})
        elif op == "watch":
            book.watch(*args)
        elif op == "caller":
            out = book.caller(*args)
        elif op == "pulse":
            beat = asyncio.ensure_future(pulse())
        elif op == "worst":
            out = worst
        elif op == "stop":
            await book.stop()
        out = out or {"state": book.state, "busy": bool(book._task), "due": len(book._due), "rss": rss() if op == "rss" else 0,
                      "fds": len(list(Path("/proc/self/fd").iterdir())), "threads": threading.active_count()}
        print(json.dumps(out), flush=True)
asyncio.run(main())
"""
FAST = ("SETTLE=0", "AFTER_CALL=0", "RECENT=0", "TICK=0.05")
WAIT = 20


class Process:
    def __init__(self, argv: list[str], address: str, err=subprocess.DEVNULL):
        self.proc = subprocess.Popen(argv, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env={
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "DBUS_SESSION_BUS_ADDRESS": address, "PYTHONDONTWRITEBYTECODE": "1"})

    def ask(self, message):
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()
        ready, _, _ = select.select([self.proc.stdout], [], [], WAIT)
        line = self.proc.stdout.readline() if ready else ""
        assert line, "no answer"
        return json.loads(line)

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


class ObexBus:
    def __init__(self, **plan):
        if not shutil.which("dbus-daemon") or not has_pygobject():
            if os.environ.get("IOSSTUDIO_TESTS_DBUS") == "required":
                raise RuntimeError("dbus-daemon or the system Python's PyGObject is missing")
            raise unittest.SkipTest("needs dbus-daemon and PyGObject")
        self.tmp = short_dir("obex-")                          # short: sockets go here
        self.runtime, self.vcf, self.log_path = self.tmp / "run", self.tmp / "phone.vcf", self.tmp / "log"
        self.runtime.mkdir(mode=0o700)
        self.vcf.write_bytes(card(photo=True))
        sock, conf = self.tmp / "bus", self.tmp / "bus.conf"
        conf.write_text(CONFIG.format(sock=sock))
        self.address = f"unix:path={sock}"
        self.dbus = subprocess.Popen(["dbus-daemon", f"--config-file={conf}", "--nofork", "--nopidfile"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.until(sock.exists, "the private bus")
        self.book: Process | None = None
        self.fake = Process([SYSTEM_PYTHON, "-I", str(ROOT / "tests/support/fake_obex.py")], self.address)
        if self.fake.proc.stdout.readline().strip() != "ready":
            self.close()                    # the dbus-daemon runs by now
            raise RuntimeError("the fake obexd didn't start")
        self.set(file=str(self.vcf), **plan)

    def start(self, *tune: str) -> None:
        with open(self.log_path, "ab") as err:
            self.book = Process([SYSTEM_PYTHON, "-I", "-c", DRIVER, str(ROOT / "helper"), str(self.runtime), *FAST, *tune],
                                self.address, err)
        self.book.ask(["turn", True])

    def until(self, check, what: str, timeout: float = WAIT):
        end = time.monotonic() + timeout
        while not (value := check()):
            assert time.monotonic() < end, f"timed out waiting for {what}"
            time.sleep(0.01)
        return value

    def set(self, **plan):
        self.op("set", **plan)

    def op(self, op, **args):
        answer = self.fake.ask({"op": op, **args})
        assert "error" not in answer, answer
        return answer["result"]

    def log(self, kind: str) -> list:
        return [entry[1:] for entry in self.op("log") if entry[0] == kind]

    def update(self, *phones, **calls):
        return self.book.ask(["update", phones, calls])

    def state(self, state: str) -> dict:
        return self.until(lambda: (s := self.book.ask(["state"]))["state"] == state and not s["busy"] and s, state)

    def nothing_left(self):
        """No session, no file, nothing private in the log."""
        self.until(lambda: self.op("sessions") == 0, "the end of the session")
        assert not [p for p in self.runtime.rglob("*") if p.is_file()] and not list(self.runtime.glob("phonebook-*"))
        assert not self.log("crashed")          # a session over L2CAP
        said = self.log_path.read_text()
        assert not any(secret in said for secret in ("Anna", "99000000", IPHONE, str(self.runtime), "Traceback")), said

    def close(self):
        for proc in (self.book, self.fake):
            if proc:
                proc.close()
        self.dbus.terminate()
        self.dbus.wait(5)
        shutil.rmtree(self.tmp, ignore_errors=True)


@pytest.fixture
def bus():
    bus = ObexBus()
    yield bus
    bus.close()


def test_dbus_a_whole_read(bus):
    bus.set(lists={name: str(bus.vcf) for name in ("ich", "och", "mch")})
    bus.start()
    bus.update(IPHONE)
    bus.state(READY)
    assert bus.log("session") == [[IPHONE, {"Target": "pbap", "Channel": 13}]]
    assert bus.log("pull") == [["pb", {"Format": "vcard30", "Offset": 1, "MaxCount": 10000}, 0o600, 0o700]] + [
        [name, {"Format": "vcard30", "Offset": 0, "MaxCount": 200}, 0o600, 0o700] for name in ("ich", "och", "mch")]
    bus.nothing_left()
    assert bus.log("closed") == [["owner left"]]
    bus.update(IPHONE, c=(IPHONE, "099 000000"))
    name, path = bus.book.ask(["caller", "c"])
    assert name == "Anna" and Path(path).read_bytes() == JPEG and Path(path).parent == bus.runtime / "call-photos"
    bus.update(IPHONE)
    bus.nothing_left()


@pytest.mark.parametrize("plan, state", [
    ({"transfer": "early"}, READY),                      # over before PullAll has answered
    ({"connect": "forbidden"}, NOT_ALLOWED), ({"select": "forbidden"}, NOT_ALLOWED), ({"connect": "away"}, UNAVAILABLE),
    ({"transfer": "error"}, UNAVAILABLE), ({"transfer": "disconnect"}, UNAVAILABLE),
])
def test_dbus_outcomes(bus, plan, state):
    bus.vcf.write_bytes(card() * 2)                      # half of it is a whole contact
    bus.set(**plan)
    bus.start()
    bus.update(IPHONE)
    bus.state(state)
    bus.nothing_left()


def test_dbus_an_empty_phonebook(bus):
    bus.vcf.write_bytes(b"")
    bus.start()
    bus.update(IPHONE)
    bus.state(READY)
    assert bus.log("pull") == []
    bus.nothing_left()


def test_dbus_sync_contacts_is_off_and_then_on(bus):
    bus.set(shares=False)
    bus.start("WATCH=0.05")
    bus.update(IPHONE)
    bus.state(NOT_ALLOWED)
    assert bus.log("pull") == [] and [name for name, in bus.log("size")] == ["pb", "ich", "och", "mch"]
    bus.book.ask(["watch", True, "page"])
    bus.until(lambda: len(bus.log("session")) >= 3, "more questions")
    bus.set(shares=True)
    bus.state(READY)
    asked = len(bus.log("session"))
    time.sleep(0.3)
    assert len(bus.log("session")) == asked
    bus.nothing_left()


def test_dbus_obexd_leaves_no_core(bus):
    limits = Path(f"/proc/{bus.fake.proc.pid}/limits")
    resource.prlimit(bus.fake.proc.pid, resource.RLIMIT_CORE, (resource.getrlimit(resource.RLIMIT_CORE)[1],) * 2)
    if resource.getrlimit(resource.RLIMIT_CORE)[1] == 0:
        pytest.skip("no program here can leave a core")
    bus.set(transfer="wait")
    bus.start()
    bus.update(IPHONE)
    bus.until(lambda: bus.log("pull"), "the transfer")
    soft, hard = next(line for line in limits.read_text().splitlines() if "core file" in line).split()[4:6]
    assert soft == "0" != hard                           # set before anything was read, and the hard one left alone


@pytest.mark.parametrize("plan, tune", [
    ({"connect": "hang"}, "CONNECT_TIMEOUT=0.3"), ({"select": "hang"}, "STEP_TIMEOUT=0.5"),
    ({"transfer": "hang"}, "FIRST_TIMEOUT=0.3"), ({"transfer": "stall"}, "STALL_TIMEOUT=0.3"),
    ({"transfer": "endless"}, "READ_TIMEOUT=0.5")])
def test_dbus_every_step_has_a_limit(bus, plan, tune):
    bus.set(**plan)
    bus.start(tune)
    bus.update(IPHONE)
    bus.state(UNAVAILABLE)
    assert "timeout" in bus.log_path.read_text()
    bus.nothing_left()


def test_dbus_no_obexd(bus):
    bus.op("leave")
    bus.start()
    bus.update(IPHONE)
    bus.state(UNAVAILABLE)
    assert "session missing" in bus.log_path.read_text()
    assert bus.book.ask(["state"])["due"] == 0
    bus.op("come")
    bus.book.ask(["turn", True])                         # after the installation
    bus.state(READY)


def test_dbus_obexd_ends_in_the_middle(bus):
    bus.set(transfer="stall")
    bus.start()
    bus.update(IPHONE)
    bus.until(lambda: bus.log("pull"), "the transfer")
    bus.op("leave")
    bus.state(UNAVAILABLE)


def test_dbus_a_huge_phonebook_is_cut(bus):
    """More than 32 MB: it stops, and what came until then counts."""
    bus.vcf.write_bytes(card() + card("Big", "+37499000002") + b"BEGIN:VCARD\r\nNOTE:" + b"x" * (4 << 20) + b"\r\nEND:VCARD\r\n")
    bus.set(transfer="endless")
    bus.start()
    bus.update(IPHONE)
    bus.state(READY)
    bus.nothing_left()
    bus.update(IPHONE, c=(IPHONE, "+37499000002"))
    assert bus.book.ask(["caller", "c"])[0] == "Big"


def test_dbus_a_call_during_a_read(bus):
    bus.set(transfer="wait")
    bus.start()
    bus.update(IPHONE)
    bus.until(lambda: bus.log("pull"), "the transfer")
    bus.update(IPHONE, c=(IPHONE, NUMBER))
    bus.nothing_left()
    assert bus.book.ask(["state"])["state"] == LOADING
    time.sleep(0.2)
    assert len(bus.log("session")) == 1
    bus.set(transfer="ok")
    bus.update(IPHONE)
    bus.state(READY)
    assert len(bus.log("session")) == 2
    bus.nothing_left()


@pytest.mark.parametrize("plan", [{"connect": "hang"}, {"select": "hang"}, {"transfer": "hang"}, {"transfer": "stall"}])
@pytest.mark.parametrize("how", ["off", "gone", "crash"])
def test_dbus_given_up_at_any_step(bus, plan, how):
    bus.set(**plan)
    bus.start()
    bus.update(IPHONE)
    bus.until(lambda: bus.log("session"), "the session")
    time.sleep(0.05)
    if how == "off":
        assert bus.book.ask(["turn", False])["state"] == OFF
    elif how == "gone":
        bus.update()
    else:
        bus.book.proc.kill()
        bus.book.proc.wait()
    if how != "crash":
        bus.until(lambda: not bus.book.ask(["state"])["busy"], "the end")
    bus.nothing_left()


def test_dbus_reads_do_not_pile_up(bus):
    """Connections, descriptors and threads are gone after each read."""
    bus.start()
    bus.update(IPHONE)
    first = bus.state(READY)
    for _ in range(10):
        bus.book.ask(["again", [IPHONE]])
        last = bus.state(READY)
    assert len(bus.log("session")) == 11
    last = bus.until(lambda: (s := bus.book.ask(["state"]))["fds"] <= first["fds"] and s, "the descriptors")
    assert last["threads"] <= first["threads"]
    bus.nothing_left()
