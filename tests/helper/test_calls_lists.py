"""Contacts and recent calls for the Calls page: search, the lists of calls, the commands and their limits
(helper/iosstudio/calls/{contacts,lists,phonebook,demo}.py). No gi and no D-Bus."""
from __future__ import annotations

import asyncio
import io
import json
import os
import random
import time
from pathlib import Path

import pytest

from iosstudio.calls import demo, phonebook, protocol
from iosstudio.calls.commands import Commands
from iosstudio.calls.contacts import (
    INCOMING,
    MISSED,
    OUTGOING,
    Book,
    RecentCall,
    Recents,
    Stopped,
    call_time,
    clean_picture,
    fold,
    normalize,
    read_book,
    read_calls,
)
from iosstudio.calls.demo import DemoPhonebook, picture
from iosstudio.calls.lists import Lists
from iosstudio.calls.model import State
from iosstudio.calls.phonebook import newer

IPHONE = "AA:BB:CC:DD:EE:FF"
ANNA, BEN = "+37499000000", "+14155550171"


def book(*people) -> Book:
    out = Book()
    for name, *numbers in people:
        out.add(name, [normalize(n) for n in numbers])
    out.arrange()
    return out


def names(found: Book, query: str = "") -> list[str]:
    return [found.item(i)["name"] for i in found.search(query)]


# -------------------------------------------------------------------- search

PEOPLE = book(("Ziggy", "5550167"), ("anna Petrosyan", ANNA), ("Émile Zola", "+33600000000"), ("❤️ Mom", "07700 900133"),
              ("24h Taxi", "112"), ("", "+14155550111"), ("Łukasz Ørsted", "0300000000"), ("Борис Йод", "+79000000000"),
              ("Արամ", "+37491000000"), ("김민준", "+82100000000"), ("🎉", "5550100"), ("O’Brien, Pat", BEN))


def test_sorted_by_name():
    assert names(PEOPLE) == ["anna Petrosyan", "Émile Zola", "Łukasz Ørsted", "❤️ Mom", "O’Brien, Pat", "Ziggy", "Борис Йод",
                             "Արամ", "김민준", "24h Taxi", "🎉", ""]


@pytest.mark.parametrize("query, found", [
    ("ANNA", ["anna Petrosyan"]), ("pet an", ["anna Petrosyan"]), ("nna", []), ("emile", ["Émile Zola"]), ("ÉM", ["Émile Zola"]),
    ("lukasz orsted", ["Łukasz Ørsted"]), ("mom", ["❤️ Mom"]), ("❤️", ["❤️ Mom"]), ("бор", ["Борис Йод"]), ("иод", ["Борис Йод"]),
    ("արա", ["Արամ"]), ("김", ["김민준"]), ("o'b", ["O’Brien, Pat"]), ("brien pat", ["O’Brien, Pat"]), ("24", ["24h Taxi"]),
    ("99000", ["anna Petrosyan"]), ("099 000", ["anna Petrosyan"]), ("+374 99", ["anna Petrosyan"]),
    ("(415) 555-017", ["O’Brien, Pat"]), ("11", []), ("112", ["24h Taxi"]), ("٠٧٧٠٠", ["❤️ Mom"]), ("-", []), ("zz", []),
    ("anna 112", [])])
def test_search(query, found):
    assert names(PEOPLE, query) == found


def test_folded_names_stay_small():
    assert fold("ＡNNA  ñandú") == "anna nandu" and len(fold("\ufdfa" * 80)) <= 4 * protocol.MAX_TEXT


def test_labels_and_numbers():
    vcard = b"".join(b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:A%d\r\n%s\r\nEND:VCARD\r\n" % (i, b"\r\n".join(lines)) for i, lines in enumerate([
        [b"TEL;TYPE=CELL,VOICE:+44 (0)7700 900123", b"TEL;TYPE=HOME;TYPE=FAX:0300000000", b"TEL;WORK:5550167", b"TEL;TYPE=MAIN:5550168",
         b"TEL;type=pager:5550169", b"TEL:9", b"TEL;X-HOME=1:10"],
        [b"TEL:"], [b"EMAIL:x@example.com"]]))
    found = read_book(io.BufferedReader(io.BytesIO(vcard)))
    assert [found.item(i) for i in found.search("")] == [{"id": "0-0", "name": "A0", "photo": False, "numbers": [
        {"label": "mobile", "number": "+447700900123"}, {"label": "fax", "number": "0300000000"}, {"label": "work", "number": "5550167"},
        {"label": "main", "number": "5550168"}, {"label": "pager", "number": "5550169"}]}]
    assert names(found, "447") == ["A0"]


# -------------------------------------------------------------------- lists of calls

@pytest.mark.parametrize("text, when", [
    ("20261222T101500Z", 1797934500), ("20261222T101500+0400", 1797920100), ("20261222T101500-05:30", 1797954300),
    ("2026-12-22T10:15:00Z", 1797934500), ("20261222T101500", 1797920100), ("20261222T101500.5", 1797920100),
    ("", None), ("20261322T101500", None), ("20260230T101500", None), ("20261222T251500Z", None), ("20261222", None),
    ("00000000T000000", None), ("00010101T000000+1400", None), ("99991231T235959-1400", 253402351199), ("20261222T101500+9900", None),
    ("19691231T235959Z", None), ("٢٠٢٦1222T101500", None), ("x" * 5000, None)])
def test_call_time(text, when, monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Yerevan")
    time.tzset()
    try:
        assert call_time(text) == when
    finally:
        monkeypatch.undo()
        time.tzset()


def entry(number="", when="", name="", stamp="") -> bytes:
    called = f"X-IRMC-CALL-DATETIME{';' + stamp if stamp else ''}:{when}\r\n" if when else ""
    return (f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:{name}\r\nN:{name}\r\nTEL;TYPE=CELL:{number}\r\n{called}END:VCARD\r\n").encode()


def calls(people: Book | None = None, **lists: bytes) -> list[tuple]:
    got = read_calls({k: io.BufferedReader(io.BytesIO(v)) for k, v in lists.items()}, people)
    return [(c["kind"], c["name"], c["number"], c["count"]) for c in got.all]


def at(hour: int) -> str:
    return f"20261222T{hour:02d}0000Z"


def test_calls_are_sorted_named_and_grouped():
    people = book(("Anna", ANNA), ("Ben", BEN, "+14155550100"))
    assert calls(people, ich=entry("099000000", at(9)) + entry("4155550171", at(8), "Benny") + entry("", at(5)) + entry("", at(4)),
                 och=entry("+1 415 555 0100", at(7)) + entry(BEN, at(6)) + entry("+447700900123", at(3))
                 + entry("+447700900123", at(2)) + entry("+447700900124", at(1)),
                 mch=entry(ANNA, at(11), ANNA) + entry("0037499000000", at(10))) == [
        (MISSED, "Anna", ANNA, 2), (INCOMING, "Anna", "099000000", 1), (INCOMING, "Benny", "4155550171", 1),
        (OUTGOING, "Ben", "+14155550100", 2), (INCOMING, "", "", 2), (OUTGOING, "", "+447700900123", 2),
        (OUTGOING, "", "+447700900124", 1)]


def test_ids_are_those_of_the_contacts():
    people = book(("Anna", ANNA), ("Ben", BEN), ("Office", "+447700900150"), ("Somebody else", "+447700900150"))
    people.serial = 7
    got = Recents([RecentCall(MISSED, ANNA, "", 3), RecentCall(MISSED, "+447700900150", "", 2), RecentCall(MISSED, "", "", None)], people)
    assert [(c["id"], c["name"], c["photo"]) for c in got.all] == [("7-0", "Anna", False), ("", "", False), ("", "", False)]
    assert got.all[2]["number"] == "" and got.all[2]["time"] is None and got.missed == got.all
    assert people.item(people.search("anna")[0])["id"] == "7-0"


def test_a_missed_call_in_both_lists_counts_once():
    both = entry(ANNA, at(9), stamp="RECEIVED")
    assert calls(ich=both + entry(ANNA, at(8)), mch=both) == [(MISSED, "", ANNA, 1), (INCOMING, "", ANNA, 1)]
    assert calls(ich=entry(ANNA, at(9), stamp="TYPE=MISSED")) == [(MISSED, "", ANNA, 1)]     # the list of missed calls failed
    assert calls(ich=entry(ANNA), mch=entry(ANNA)) == [(MISSED, "", ANNA, 1)]                # no times


def test_a_broken_list_does_not_cost_the_others():
    assert calls(ich=b"<html>", och=entry(ANNA, at(9)), mch=b"") == [(OUTGOING, "", ANNA, 1)]
    assert len(calls(och=b"".join(entry(f"+447700900{i:03d}", at(9)) for i in range(900)))) == 200


def test_reading_calls_can_be_stopped():
    with pytest.raises(Stopped):
        read_calls({"ich": io.BufferedReader(io.BytesIO(entry(ANNA)))}, None, lambda: True)


def test_calls_survive_anything():
    rng, seed = random.Random(20261223), entry(ANNA, at(9), "Anna", "TYPE=RECEIVED") + entry("", at(8)) + entry(BEN, "2026")
    end = time.monotonic() + float(os.environ.get("IOSSTUDIO_FUZZ") or 1)
    people = book(("Anna", ANNA))
    while time.monotonic() < end:
        data = bytearray(seed)
        for _ in range(rng.randrange(1, 12)):
            spot = rng.randrange(len(data))
            data[spot:spot + rng.randrange(4)] = rng.choice([b"", b"\r\n", b":", b";", b"=", bytes([rng.randrange(256)]) * 3, b"\xff\xfe"])
        got = read_calls({k: io.BufferedReader(io.BytesIO(bytes(data))) for k in ("ich", "och", "mch")}, people)
        for call in got.all:
            assert call["name"] == protocol.clean_text(call["name"]) and call["number"] == normalize(call["number"]) and call["count"] > 0
            protocol.encode(call)


# -------------------------------------------------------------------- the commands

class Rig:
    def __init__(self, folder: Path, people: Book | None = None, recent: list[RecentCall] = ()):
        self.book = phonebook.Phonebook(folder, lambda: None, lambda: None)
        self.switched = []

        async def switch(on: bool) -> None:
            self.switched.append(on)
        self.commands = Commands(State(), None, None, None, Lists(self.book, switch).handlers)
        if people:
            self.book.on = True
            self.book._store(IPHONE, people)
            self.book._store_calls(IPHONE, Recents(list(recent), people))

    def ask(self, cmd: str, client="app", **args) -> dict:
        reply = asyncio.run(self.commands.run({"id": 1, "cmd": cmd, **args}, client))
        assert len(protocol.encode(reply)) <= protocol.MAX_LINE
        return reply

    def everything(self, cmd: str, limit=50, **args) -> list[dict]:
        out = []
        while True:
            reply = self.ask(cmd, offset=len(out), limit=limit, **args)
            out += reply["items"]
            if not reply["items"]:
                assert len(out) == reply["total"]
                return out


LONG = "\U0001f468" * 80


def test_pages_that_fill_the_line(tmp_path):
    """Names as long as they can be: fewer items than asked for, none lost, none twice."""
    people = Book()
    for i in range(200):
        people.add(LONG[:-3] + f"{i:03d}", [f"+3749{n}{i:034d}" for n in range(9)])
    people.arrange()
    rig = Rig(tmp_path, people, [RecentCall(MISSED, f"+3749{i % 9}{i:034d}", LONG, i) for i in range(200)])
    first = rig.ask("contacts", query="", offset=0, limit=50)
    assert 10 < len(first["items"]) < 50 and first["total"] == 200 and all(len(i["numbers"]) == 5 for i in first["items"])
    assert len({i["id"] for i in rig.everything("contacts", query="")}) == 200
    calls = rig.everything("recents", list="missed")
    assert [c["time"] for c in calls] == list(range(199, -1, -1)) and calls == rig.everything("recents", list="all", limit=1)
    quoted = Rig(tmp_path, book(*(('"\\' * 40, "+3749900000%d" % i) for i in range(9))))
    assert len(quoted.everything("contacts", query="")) == 9


@pytest.mark.parametrize("msg", [
    {"cmd": "contacts"}, {"cmd": "contacts", "query": "x" * 65, "offset": 0, "limit": 5}, {"cmd": "contacts", "query": 5, "offset": 0, "limit": 5},
    {"cmd": "contacts", "query": "", "offset": -1, "limit": 5}, {"cmd": "contacts", "query": "", "offset": 0, "limit": 51},
    {"cmd": "contacts", "query": "", "offset": 0, "limit": 0}, {"cmd": "contacts", "query": "", "offset": True, "limit": 5},
    {"cmd": "contacts", "query": "", "offset": 0.0, "limit": 5}, {"cmd": "contacts", "query": "", "offset": 1 << 40, "limit": 5},
    {"cmd": "recents", "list": "some", "offset": 0, "limit": 5}, {"cmd": "recents", "list": ["all"], "offset": 0, "limit": 5},
    {"cmd": "photo"}, {"cmd": "photo", "contact": 5}, {"cmd": "book-switch"}, {"cmd": "book-switch", "on": 1},
    {"id": "x" * 16300, "cmd": "contacts", "query": "", "offset": 0, "limit": 5}])
def test_malformed(tmp_path, msg):
    rig = Rig(tmp_path, book(("Anna", ANNA)))
    reply = asyncio.run(rig.commands.run(msg, "app"))
    assert reply["error"]["code"] == "bad-args" and not rig.switched


def test_not_ready_and_past_the_end(tmp_path):
    rig = Rig(tmp_path)
    for cmd, args in (("contacts", {"query": ""}), ("recents", {"list": "all"})):
        assert rig.ask(cmd, offset=0, limit=5, **args)["error"]["code"] == "not-ready"
    assert rig.ask("photo", contact="1-1")["error"]["code"] == "not-ready" and rig.ask("book-refresh")["ok"]
    rig = Rig(tmp_path, book(("Anna", ANNA)))
    assert rig.ask("contacts", query="", offset=9, limit=5) == {"id": 1, "ok": True, "total": 1, "book": 1, "items": []}
    assert rig.ask("recents", list="all", offset=0, limit=5)["items"] == []
    assert rig.ask("book-switch", on=False)["ok"] and rig.switched == [False]


def test_the_counter(tmp_path):
    rig = Rig(tmp_path, book(("Anna", ANNA)))
    before, item = rig.book.version(), rig.ask("contacts", query="", offset=0, limit=1)["items"][0]
    rig.book._store(IPHONE, newer(rig.book.book(), book(("Anna", ANNA))))     # read again, nothing new: the same ids
    assert rig.book.version() == before and rig.ask("contacts", query="", offset=0, limit=1)["items"][0] == item
    rig.book._store_calls(IPHONE, Recents([RecentCall(MISSED, ANNA, "", 5)], rig.book.book()))
    assert rig.book.version() == before + 1
    rig.book._store(IPHONE, book(("Anna", ANNA), ("Ben", BEN)))
    assert rig.book.version() == before + 2
    rig.book.turn(False)
    assert rig.book.version() == before + 3


def test_pictures(tmp_path):
    people = Book()
    for i in range(80):
        people.add(f"N{i:02d}", [f"+374990000{i:02d}"], picture(size=2 + i % 3))
    people.add("Nobody", [BEN])
    people.arrange()
    rig = Rig(tmp_path, people)
    ids = [i["id"] for i in rig.everything("contacts", query="n0") + rig.everything("contacts", query="n")]
    items = {i["name"]: i for i in rig.everything("contacts", query="")}
    assert items["N00"]["photo"] and not items["Nobody"]["photo"] and len(ids) > 80

    def files() -> set[str]:
        return {str(p) for p in tmp_path.glob("call-photos/*")}
    first = rig.ask("photo", contact=items["N00"]["id"])["path"]
    assert clean_picture(Path(first).read_bytes()) == Path(first).read_bytes() and rig.ask("photo", contact=items["N00"]["id"], client="popup")["path"] == first
    for bad in (items["Nobody"]["id"], "", "x", "1-", "1-99", "9-0", "1-١", "1-" + "9" * 9000, "../../etc/passwd"):
        assert rig.ask("photo", contact=bad)["path"] == ""
    assert files() == {first}
    for i in range(1, 80):
        rig.ask("photo", contact=items[f"N{i:02d}"]["id"])
        if i == 40:
            rig.ask("photo", contact=items["N00"]["id"])               # shown again, so not the oldest
    assert len(files()) == phonebook.MAX_PICTURES and first in files()
    rig.book.client_gone("popup")
    assert len(files()) == phonebook.MAX_PICTURES                       # the app still shows them
    rig.book.client_gone("app")
    assert files() == set()
    rig.ask("photo", contact=items["N00"]["id"])
    rig.book.turn(False)
    assert files() == set()


# -------------------------------------------------------------------- the demo

def test_demo_lists(tmp_path):
    async def test():
        rig = Rig(tmp_path)
        rig.book = DemoPhonebook(tmp_path, lambda: None)
        rig.book.turn(True)
        rig.book.update([IPHONE], {"c": (IPHONE, demo.ANNA)})
        return rig.book
    ready = asyncio.run(test())
    assert ready.state == "ready" and ready.caller("c")[0] == "Anna Petrosyan"
    items = [ready.book().item(i) for i in ready.book().search("")]
    assert len(items) == 40 and 5 < sum(i["photo"] for i in items) < 20 and len({i["name"][:1] for i in items}) > 25
    recent = ready.recents()
    assert sum(c["count"] for c in recent.all) == 30 and {c["kind"] for c in recent.all} == {MISSED, INCOMING, OUTGOING}
    known = {i["id"]: i for i in items}
    for call in recent.all:
        assert not call["id"] or (known[call["id"]]["name"], known[call["id"]]["photo"]) == (call["name"], call["photo"])
        assert time.time() - 60 * 86400 < call["time"] < time.time()
    assert any(c["count"] > 1 for c in recent.missed) and any(not c["number"] for c in recent.all) and json.dumps(recent.all)


def test_a_long_list_is_sorted_as_a_whole():
    people = book(*((f"N{i * 7919 % 3500:04d}", ANNA) for i in range(3500)))
    assert names(people) == [f"N{i:04d}" for i in range(3500)] and people.item(5)["id"] == "0-5"
