"""`recents` has one list, every call, with the missed ones marked in it. The list of only the missed ones had no client
and is gone (helper/iosstudio/calls/{lists,contacts}.py, docs/calls-protocol.md)."""
from __future__ import annotations

import asyncio

import pytest

from iosstudio.calls import phonebook
from iosstudio.calls.commands import Commands
from iosstudio.calls.contacts import INCOMING, MISSED, OUTGOING, Book, RecentCall, Recents
from iosstudio.calls.lists import Lists
from iosstudio.calls.model import State

IPHONE = "AA:BB:CC:DD:EE:FF"
ANNA = "+37499000000"
CALLS = [RecentCall(MISSED, ANNA, "", 3), RecentCall(INCOMING, ANNA, "", 2), RecentCall(OUTGOING, "", "", 1)]


def ask(tmp_path, **args) -> dict:
    people = Book()
    people.add("Anna", [ANNA])
    people.arrange()
    book = phonebook.Phonebook(tmp_path, lambda: None, lambda: None)
    book.on = True
    book._store(IPHONE, people)
    book._store_calls(IPHONE, Recents(list(CALLS), people))
    commands = Commands(State(), None, None, None, Lists(book, None).handlers)
    return asyncio.run(commands.run({"id": 1, "cmd": "recents", "offset": 0, "limit": 50, **args}, "app"))


def test_every_call_with_its_kind(tmp_path):
    reply = ask(tmp_path, list="all")
    assert reply["ok"] and reply["total"] == 3
    assert [(c["kind"], c["name"], c["number"]) for c in reply["items"]] == [
        (MISSED, "Anna", ANNA), (INCOMING, "Anna", ANNA), (OUTGOING, "", "")]


@pytest.mark.parametrize("which", ["missed", "incoming", "", None, ["all"]])
def test_there_is_no_other_list(tmp_path, which):
    assert ask(tmp_path, list=which)["error"]["code"] == "bad-args"
    assert ask(tmp_path)["error"]["code"] == "bad-args"


def test_only_one_list_is_built():
    recents = Recents(list(CALLS))
    assert [c["kind"] for c in recents.all] == [MISSED, INCOMING, OUTGOING]
    assert not hasattr(recents, "missed") and recents.same_as(Recents(list(CALLS)))
    assert not recents.same_as(Recents(CALLS[:2]))
