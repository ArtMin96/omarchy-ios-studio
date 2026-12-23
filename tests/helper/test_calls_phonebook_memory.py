"""What the phonebook remembers of iPhones, and for how many (helper/iosstudio/calls/phonebook.py): books, and when each
was asked. Also the wait before recent calls that couldn't be read are asked for again, and the limit for parsing. A
made-up link and clock: nothing here waits."""
from __future__ import annotations

import re

import pytest
import test_calls_phonebook as rules

from iosstudio.calls import phonebook
from iosstudio.calls.phonebook import FAILED, FORBIDDEN, MAX_BOOKS, NOT_ALLOWED, READY, TIMEOUT, UNAVAILABLE
from iosstudio.calls.protocol import Refused

run = rules.run
NUMBER = rules.NUMBER
PHONES = [f"AA:BB:CC:DD:EE:{i:02X}" for i in range(1, 10)]
ADDRESS = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


def remembered(book) -> dict[str, set[str]]:
    """Every iPhone that the phonebook holds anything of, in whichever of its dictionaries and sets: {address: where}."""
    found: dict[str, set[str]] = {}
    for name, value in vars(book).items():
        for key in value if isinstance(value, (dict, set)) else ():
            if isinstance(key, str) and ADDRESS.fullmatch(key):
                found.setdefault(key, set()).add(name)
    return found


async def visit(rig, address: str, state: str = READY) -> None:
    """An iPhone comes, is read and goes."""
    rig.book.update([address], {})
    await rig.after(phonebook.SETTLE)
    await rig.state(state)
    rig.book.update([], {})


@pytest.mark.parametrize("fail, state", [
    ({}, READY), ({"transfer": FAILED}, UNAVAILABLE), ({"session": FORBIDDEN}, NOT_ALLOWED), ({"select ich": TIMEOUT}, READY)])
def test_only_the_last_iphones_are_remembered(run, fail, state):
    async def test(rig):
        rig.book.turn(True)
        rig.phone.fail = fail
        for address in PHONES:
            await visit(rig, address, state)
            assert len(remembered(rig.book)) <= MAX_BOOKS
        assert rig.phone.reads == PHONES
        left = remembered(rig.book)
        assert set(left) == set(PHONES[-MAX_BOOKS:]), left
        assert all("_session_at" in where or fail.get("session") for where in left.values()), left      # and not too little
        assert all("_tried_at" in where and "_calls_at" in where for where in left.values()), left
    run(test)


def test_iphones_that_are_here_are_remembered_next_to_them(run):
    async def test(rig):
        rig.book.turn(True)
        for address in PHONES[:6]:
            await visit(rig, address)
        here = PHONES[6:]
        rig.book.update(here, {})
        for _ in here:
            await rig.after(phonebook.SETTLE)
        await rig.state(READY)
        assert set(remembered(rig.book)) == set(PHONES[2:6]) | set(here)
        assert len(rig.book._books) == MAX_BOOKS                    # books are the big part: four, whoever is here
    run(test)


def test_an_iphone_that_comes_back_is_the_newest_again(run):
    async def test(rig):
        rig.book.turn(True)
        for address in PHONES[:4]:
            await visit(rig, address)
        rig.book.update([PHONES[0]], {})                            # no read: it was read a moment ago
        rig.book.update([], {})
        await visit(rig, PHONES[4])
        assert set(remembered(rig.book)) == {PHONES[0], *PHONES[2:5]} and rig.phone.reads == PHONES[:5]
    run(test)


def test_a_fifth_book_costs_the_oldest(run):
    async def test(rig):
        rig.book.turn(True)
        for address in PHONES[:5]:
            await visit(rig, address)
        assert list(rig.book._books) == PHONES[1:5] and list(rig.book._recents) == PHONES[1:5]
        rig.book.update(PHONES[:2], {"old": (PHONES[0], NUMBER), "kept": (PHONES[1], NUMBER)})
        assert rig.book.caller("old") == ("", "") and rig.book.caller("kept")[0] == "Anna"
        rig.book.update([], {})
    run(test)


def test_turning_it_off_keeps_no_more(run):
    """What stays over `off` is when an iPhone let us in: a no right after `off` and `on` is still "too soon"."""
    async def test(rig):
        rig.book.turn(True)
        for address in PHONES:
            await visit(rig, address)
        rig.book.turn(False)
        left = remembered(rig.book)
        assert set(left) == set(PHONES[-MAX_BOOKS:]) and set().union(*left.values()) <= {"_session_at", "_away"}, left
    run(test)


def test_a_no_right_after_off_and_on_is_too_soon(run):
    async def test(rig):
        await rig.connect()
        rig.book.turn(False)
        rig.phone.fail = {"session": FORBIDDEN}                     # iPhones refuse a session right behind another
        rig.book.turn(True)
        await rig.after(0)
        assert rig.book.state != NOT_ALLOWED and rig.book._due
        rig.phone.fail = {}
        await rig.after(phonebook.RETRIES[1])
        await rig.state(READY)
    run(test)


# -------------------------------------------------------------------- recent calls that couldn't be read

def test_calls_that_could_not_be_read_are_asked_for_again_without_the_minute(run):
    """The page's "Try again"."""
    async def test(rig):
        rig.phone.lists = {"ich": rules.called()}
        rig.phone.fail = {"select ich": TIMEOUT}
        await rig.connect()
        with pytest.raises(Refused) as refused:
            rig.book.recents()
        assert "couldn't" in refused.value.message and rig.phone.pulls == ["pb"]
        rig.phone.fail = {}
        rig.book.refresh()
        rig.book.refresh()                                          # a double click
        assert list(rig.book._due) == [rules.IPHONE]
        await rig.after(phonebook.WATCH - 1)                        # but not right behind the last session
        assert len(rig.phone.reads) == 1
        await rig.after(1)
        assert rig.phone.reads == [rules.IPHONE] * 2 and rig.phone.pulls == ["pb", "ich", "och", "mch"]     # only the calls
        assert [c["kind"] for c in rig.book.recents().all] == ["incoming"]
        rig.book.refresh()                                          # they are there now: not again within the minute
        assert not rig.book._due and not rig.book._task
    run(test)


def test_calls_that_were_read_are_not_asked_for_again_within_the_minute(run):
    async def test(rig):
        await rig.connect()
        rig.clock.t += phonebook.CALLS_AGE - 1
        rig.book.refresh()
        assert not rig.book._due and not rig.book._task
    run(test)


# -------------------------------------------------------------------- the limit for parsing

def test_a_parser_that_takes_too_long_is_stopped(run, monkeypatch):
    """The real parser asks whether to stop, and the time for it is over (here: before it began)."""
    async def test(rig):
        monkeypatch.setattr(phonebook, "PARSE_TIMEOUT", -1.0)
        await rig.connect(UNAVAILABLE)
        assert not rig.book._books and rig.phone.open == 0
        assert not rig.book._due                # not tried again by a timer: it would take as long (test_calls_png_budget.py)
        await rig.until(lambda: not rig.book._threads, "the thread")
        monkeypatch.setattr(phonebook, "PARSE_TIMEOUT", 30.0)
        rig.book.turn(True)                     # the user tries again
        await rig.after(0)
        await rig.state(READY)
    run(test)
