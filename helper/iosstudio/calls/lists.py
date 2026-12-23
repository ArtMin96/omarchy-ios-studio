"""The commands for the Calls page: contacts, recent calls and pictures, a page at a time (docs/calls-protocol.md), and the
switch for all of it."""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Iterable

from iosstudio.calls import protocol
from iosstudio.calls.phonebook import Phonebook
from iosstudio.calls.protocol import Refused

MAX_QUERY, MAX_LIMIT = 64, 50


def page(reply: dict, total: int, book: int, items: Iterable[dict]) -> dict:
    """As many of `items` as fit into one line."""
    out = {"total": total, "book": book, "items": []}
    left = protocol.MAX_LINE - len(protocol.encode({**reply, "ok": True, **out}))
    for item in items:
        left -= len(protocol.encode(item))              # its line end is the comma between two
        if left < 0:
            break
        out["items"].append(item)
    return out


def _number(msg: dict, name: str, low: int, high: int) -> int:
    value = msg.get(name)
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise Refused("bad-args", "Which part of the list is missing.")
    return value


class Lists:
    """Every handler takes the command, the reply so far and the client, and answers with what goes next to `ok`. None of
    them waits for the iPhone."""

    def __init__(self, phonebook: Phonebook, switch: Callable[[bool], Awaitable[None]]):
        self.phonebook, self._switch = phonebook, switch
        self.handlers = {"contacts": self.contacts, "recents": self.recents, "photo": self.photo,
                         "book-refresh": self.refresh, "book-switch": self.switch, "contacts-watch": self.watch}

    async def contacts(self, msg: dict, reply: dict, _client: Any) -> dict:
        query = msg.get("query")
        if not isinstance(query, str) or len(query) > MAX_QUERY:
            raise Refused("bad-args", "The search text is missing or too long.")
        start, limit = _number(msg, "offset", 0, 1 << 31), _number(msg, "limit", 1, MAX_LIMIT)
        book = self.phonebook.book()
        found = book.search(query.strip())
        return page(reply, len(found), self.phonebook.version(), map(book.item, found[start:start + limit]))

    async def recents(self, msg: dict, reply: dict, _client: Any) -> dict:
        if msg.get("list") != "all":                    # the one list there is: missed calls are marked in it
            raise Refused("bad-args", "Which list is missing.")
        start, limit = _number(msg, "offset", 0, 1 << 31), _number(msg, "limit", 1, MAX_LIMIT)
        calls = self.phonebook.recents().all
        return page(reply, len(calls), self.phonebook.version(), calls[start:start + limit])

    async def photo(self, msg: dict, _reply: dict, client: Any) -> dict:
        if not isinstance(msg.get("contact"), str):
            raise Refused("bad-args", "Which contact is missing.")
        return {"path": self.phonebook.picture(msg["contact"], client)}

    async def refresh(self, _msg: dict, _reply: dict, _client: Any) -> dict:
        self.phonebook.refresh()
        return {}

    async def watch(self, msg: dict, _reply: dict, client: Any) -> dict:
        if not isinstance(msg.get("on"), bool):
            raise Refused("bad-args", "On or off is missing.")
        seconds = self.phonebook.watch(msg["on"], client)
        return {"seconds": seconds} if msg["on"] else {}

    async def switch(self, msg: dict, _reply: dict, _client: Any) -> dict:
        if not isinstance(msg.get("on"), bool):
            raise Refused("bad-args", "On or off is missing.")
        await self._switch(msg["on"])
        return {}
