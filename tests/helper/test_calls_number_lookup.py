"""Which contact a number belongs to (Book.match in helper/iosstudio/calls/contacts.py): the rules, held against a plain
reading of every number, and that a lookup goes straight to the numbers with the same last digits instead of reading
through all of them. It runs for every caller and for each of the recent calls.

Work is counted, not timed: the bytes of the book's numbers that a lookup looks at.
"""
from __future__ import annotations

import random

import pytest

from iosstudio.calls import contacts
from iosstudio.calls.contacts import Book, normalize, same_number


def book_of(people: list[tuple[str, list[str], bytes]]) -> Book:
    book = Book()
    for name, numbers, photo in people:
        book.add(name, [normalize(n) for n in numbers], photo)
    book.arrange()
    return book


def plainly(book: Book, number: str) -> int | None:
    """The rules, by comparing with every number there is: the contact that has it; none when contacts with different
    names have it; of the same person twice, the card with a photo."""
    wanted = normalize(number)
    found = [index for index, line in enumerate(book._lines) for entry in line.split() if same_number(wanted, entry[1:])]
    if not found or len({book._names[index].casefold() for index in found}) > 1:
        return None
    return next((index for index in found if index in book._photos), found[0])


def test_the_rules_hold_whatever_the_book():
    """Few different digits, so that numbers share their ends, their national forms and their short forms all the time."""
    rng = random.Random(20261224)
    for _ in range(60):
        def number() -> str:
            digits = "".join(rng.choice("09") for _ in range(rng.choice([3, 5, 6, 7, 8, 9])))
            return rng.choice(["", "", "0", "+374", "+371", "+1", "1", "8", "+7", "*", "00374"]) + digits + rng.choice(["", "", "#"])
        pool = [number() for _ in range(40)]
        people = [(rng.choice(["Anna", "anna", "Aram", "Home", ""]) or f"N{i}", rng.sample(pool, rng.randint(1, 4)),
                   rng.choice([b"", b"", b"photo"])) for i in range(rng.randint(1, 60))]
        book = book_of(people)
        for asked in pool + [number() for _ in range(40)]:
            assert book.match(asked) == plainly(book, asked), (people, asked)


def test_a_number_that_many_share_is_compared_with_so_many_and_no_more(monkeypatch):
    """The bound for one lookup. Sorted by name: the four are compared in this order."""
    people = [(f"N{code}", [f"+{code}99000000"], b"") for code in (371, 372, 373, 374)]
    book = book_of(people)
    assert book.find("+37499000000").name == "N374" and book.find("099000000") is None       # four countries have it
    monkeypatch.setattr(contacts, "MAX_ALIKE", 3)
    assert book.find("+37399000000").name == "N373" and book.find("+37499000000") is None
    monkeypatch.setattr(contacts, "MAX_ALIKE", 0)
    assert book.find("+37199000000") is None


def test_a_book_that_was_not_arranged_knows_nobody():
    book = Book()
    book.add("Anna", ["+37499000000"])
    assert book.find("+37499000000") is None and len(book) == 1


class Counted(bytearray):
    """Says how many of its bytes a search went over."""
    read = 0

    def _went(self, found: int, start: int, end: int) -> int:
        Counted.read += (found if found >= 0 else end) - start
        return found

    def find(self, sub, start=0, end=None):
        end = len(self) if end is None else end
        return self._went(super().find(sub, start, end), start, end)

    def index(self, sub, start=0, end=None):
        end = len(self) if end is None else end
        try:
            return self._went(super().index(sub, start, end), start, end)
        except ValueError:
            Counted.read += end - start
            raise

    def rfind(self, sub, start=0, end=None):
        end = len(self) if end is None else end
        found = super().rfind(sub, start, end)
        Counted.read += end - (found if found >= 0 else start)
        return found


@pytest.mark.parametrize("people", [100, 10_000])
def test_a_lookup_does_not_read_through_the_numbers(people):
    """As much work for 10,000 contacts as for 100: the few bytes of the numbers that end like the one asked for."""
    book = book_of([(f"Placeholder {i}", [f"+9990{i:07d}", f"0990{i:07d}"], b"") for i in range(people)])
    book._numbers = Counted(book._numbers)
    assert len(book._numbers) > 30 * people
    for asked, name in ((f"+9990{people - 1:07d}", f"Placeholder {people - 1}"), ("09900000000", "Placeholder 0"),
                        ("+99907777777", None), ("112", None), ("", None)):
        Counted.read = 0
        person = book.find(asked)
        assert (person and person.name) == name
        assert Counted.read <= 64, f"{asked or 'no number'}: {Counted.read} bytes of {len(book._numbers)}"


def test_many_that_share_their_last_digits_cost_what_they_are():
    """Those are compared, up to MAX_ALIKE of them; the others in the book are not looked at."""
    alike = [(f"Alike {code}", [f"+{code}99000000"], b"") for code in range(200, 260)]
    others = [(f"Other {i}", [f"+9990{i:07d}"], b"") for i in range(5_000)]
    book = book_of(alike + others)
    book._numbers = Counted(book._numbers)
    Counted.read = 0
    assert book.find("+25999000000").name == "Alike 259" and book.find("+19999000000") is None
    assert Counted.read <= 2 * 60 * 20, Counted.read
