"""`contacts-watch` says for how long the iPhone is asked, and when that is over, or nobody watches any more, not one more
session is opened (helper/iosstudio/calls/{lists,phonebook}.py). A made-up link and clock: nothing here waits."""
from __future__ import annotations

import asyncio

import pytest
import test_calls_phonebook as rules

from iosstudio.calls import phonebook
from iosstudio.calls.commands import Commands
from iosstudio.calls.demo import DemoPhonebook
from iosstudio.calls.lists import Lists
from iosstudio.calls.model import State
from iosstudio.calls.phonebook import NOT_ALLOWED, READY, Phonebook

run = rules.run
IPHONE = rules.IPHONE


async def watching(rig) -> int:
    """An iPhone that shares nothing, and a page that shows how to share. How often it was asked so far."""
    rig.phone.sizes = rules.NONE
    await rig.connect(NOT_ALLOWED)
    rig.book.watch(True, "page")
    await rig.after(phonebook.WATCH)
    assert len(rig.phone.reads) == 2 and rig.book._timer            # the next question is planned
    return 2


@pytest.mark.parametrize("book", [Phonebook, DemoPhonebook])
def test_the_answer_says_for_how_long(tmp_path, book):
    """Real and demo: the same answer."""
    async def test():
        people = book(tmp_path, lambda: None)
        commands = Commands(State(), None, None, None, Lists(people, None).handlers)
        on = await commands.run({"id": 1, "cmd": "contacts-watch", "on": True}, "page")
        assert on == {"id": 1, "ok": True, "seconds": 600} and type(on["seconds"]) is int
        assert on["seconds"] == phonebook.WATCH_LIMIT
        assert await commands.run({"id": 2, "cmd": "contacts-watch", "on": False}, "page") == {"id": 2, "ok": True}
        await people.stop()
    asyncio.run(test())


def test_asked_until_the_limit_and_not_once_more(run):
    async def test(rig):
        asked = await watching(rig)
        left = phonebook.WATCH_LIMIT - phonebook.WATCH
        while left > phonebook.WATCH:                               # every 5 s, for as long as the answer said
            await rig.after(phonebook.WATCH)
            asked, left = asked + 1, left - phonebook.WATCH
            assert len(rig.phone.reads) == asked and rig.book._timer
        await rig.after(left)                                       # the limit, with a question that was planned for now
        for _ in range(4):
            await rig.after(phonebook.WATCH)
        assert len(rig.phone.reads) == asked and not rig.book._due and not rig.book._timer
        assert rig.book.state == NOT_ALLOWED
    run(test)


def test_asking_again_starts_the_time_again(run):
    async def test(rig):
        asked = await watching(rig)
        await rig.after(phonebook.WATCH_LIMIT)
        assert len(rig.phone.reads) == asked and not rig.book._timer
        rig.book.watch(True, "page")                                # the page's button
        await rig.after(0)
        assert len(rig.phone.reads) == asked + 1 and rig.book._timer
        rig.phone.sizes = {}
        await rig.after(phonebook.WATCH)
        await rig.state(READY)
    run(test)


@pytest.mark.parametrize("end", ["off", "gone", "late"])
def test_a_planned_question_is_not_asked_when_nobody_watches_any_more(run, end):
    async def test(rig):
        asked = await watching(rig)
        if end == "off":
            rig.book.watch(False, "page")
        elif end == "gone":
            rig.book.client_gone("page")
        else:
            rig.clock.t += phonebook.WATCH_LIMIT - phonebook.WATCH - 1     # one second before the limit
            await rig.after(0)
            asked += 1
            assert len(rig.phone.reads) == asked and rig.book._timer
            rig.clock.t += 1
        for _ in range(4):
            await rig.after(phonebook.WATCH)
        assert len(rig.phone.reads) == asked and not rig.book._due and not rig.book._timer
    run(test)


def test_a_call_does_not_make_the_time_longer(run):
    async def test(rig):
        asked = await watching(rig)
        rig.book.update([IPHONE], {"c": (IPHONE, rules.NUMBER)})
        await rig.after(phonebook.WATCH_LIMIT)
        rig.book.update([IPHONE], {})                               # asked once after every call, watched or not
        await rig.after(phonebook.AFTER_CALL)
        assert len(rig.phone.reads) == asked + 1
        for _ in range(4):
            await rig.after(phonebook.WATCH)
        assert len(rig.phone.reads) == asked + 1 and not rig.book._due and not rig.book._timer
    run(test)
