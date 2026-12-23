"""PNG photos that are made to unpack large (helper/iosstudio/calls/contacts.py, phonebook.py). Unpacking is the one thing
in a phonebook that costs more than the size of the file: 8 KB can stand for 8 MB of rows, 16 ms each, and a phonebook
full of them took longer than the listener gives a parser. So a PNG is unpacked no further than its header says, the
PNGs of one phonebook have a budget together that is charged before anything is unpacked, and a phonebook that still
takes too long is not read again and again.

Counted, not timed: the bytes that come out of zlib. The pictures are made here: black, with placeholder names.
"""
from __future__ import annotations

import base64
import io
import struct
import zlib

import pytest
import test_calls_phonebook as rules

from iosstudio.calls import contacts, phonebook
from iosstudio.calls.contacts import MAX_PHOTO, MAX_SIDE, clean_picture, read_book
from iosstudio.calls.phonebook import READY, UNAVAILABLE
from support.pictures import chunk, png

run = rules.run


def picture(width: int, height: int, depth: int = 8, colour: int = 2, rows: int | None = None, interlace: int = 0) -> bytes:
    """A PNG whose header says `width` x `height`, and whose data unpacks to `rows` bytes (what the header asks for when
    not given). Colour types: 0 grey, 2 RGB, 3 palette, 4 grey with alpha, 6 RGBA."""
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour, 1)
    whole = height * (1 + (width * depth * channels + 7) // 8)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, colour, 0, 0, interlace))
            + chunk(b"IDAT", zlib.compress(bytes(whole if rows is None else rows), 9)) + chunk(b"IEND", b""))


LARGEST = picture(MAX_SIDE, MAX_SIDE, 16, 6)            # 8 KB that unpack to 8.4 MB
LARGEST_ROWS = MAX_SIDE * (1 + MAX_SIDE * 8)


class Unpacked:
    """zlib for contacts.py, counting what comes out of it."""

    error = zlib.error

    def __init__(self):
        self.bytes = 0

    def decompressobj(self):
        counter, real = self, zlib.decompressobj()

        class Stream:
            eof = property(lambda _self: real.eof)
            unconsumed_tail = property(lambda _self: real.unconsumed_tail)

            def decompress(self, data, most=0):
                out = real.decompress(data, most)
                counter.bytes += len(out)
                return out
        return Stream()


@pytest.fixture
def unpacked(monkeypatch) -> Unpacked:
    counter = Unpacked()
    monkeypatch.setattr(contacts, "zlib", counter)
    return counter


def card(index: int, photo: bytes) -> bytes:
    line = b"PHOTO;ENCODING=b;TYPE=PNG:" + base64.b64encode(photo)
    return b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Placeholder %d\r\nTEL:+9990%07d\r\n%s\r\nEND:VCARD\r\n" % (index, index, line)


def read(data: bytes) -> contacts.Book:
    return read_book(io.BufferedReader(io.BytesIO(data)))


# -------------------------------------------------------------------- one picture

def test_the_largest_picture_is_small_as_a_file():
    assert len(LARGEST) < 10_000 < MAX_PHOTO and clean_picture(LARGEST) == LARGEST


@pytest.mark.parametrize("width, height, depth, colour", [
    (1, 1, 1, 0), (200, 200, 8, 2), (7, 9, 2, 3), (33, 5, 4, 0), (64, 64, 16, 4), (MAX_SIDE, MAX_SIDE, 16, 6),
])
def test_a_picture_is_unpacked_as_far_as_its_header_says(unpacked, width, height, depth, colour):
    data = picture(width, height, depth, colour)
    assert clean_picture(data) == data
    assert unpacked.bytes == height * (1 + (width * depth * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour] + 7) // 8)


def test_an_interlaced_picture_has_room_for_its_seven_passes(unpacked):
    """Adam7 sends the pixels in seven passes, each row of each with a filter byte of its own: a little more than the
    plain rows, and no room for much more."""
    plain = 5 * (1 + 5 * 3)
    passes = sum(high * (1 + wide * 3) for wide, high in ((1, 1), (1, 1), (2, 1), (1, 2), (3, 1), (2, 3), (5, 2)))
    assert passes == 86 > plain
    data = picture(5, 5, rows=passes, interlace=1)
    assert clean_picture(data) == data and unpacked.bytes == passes
    assert clean_picture(picture(5, 5, rows=passes)) == b""                         # not interlaced: those are too many
    assert clean_picture(picture(5, 5, rows=2 * plain, interlace=1)) == b""
    assert clean_picture(picture(5, 5, rows=plain, interlace=2)) == b""             # no such way to interlace


@pytest.mark.parametrize("data", [
    picture(16, 16, rows=8_000_000),                    # a small picture in front of megabytes that no row needs
    picture(1, 1, rows=100_000), picture(MAX_SIDE, 1, 1, 0, rows=1_000_000),
], ids=["16x16", "1x1", "1024x1"])
def test_what_is_behind_the_rows_is_not_unpacked(unpacked, data):
    """Before, 8 MB were unpacked for any picture, whatever its size, and the picture was accepted: its decoder had the
    same work."""
    assert clean_picture(data) == b""
    assert unpacked.bytes <= 2 * contacts.READ


@pytest.mark.parametrize("depth, colour", [(3, 2), (0, 2), (32, 2), (8, 1), (8, 5), (8, 7), (8, 255)])
def test_a_header_that_no_decoder_knows_costs_nothing(unpacked, depth, colour):
    assert clean_picture(picture(8, 8, depth, colour, rows=1000)) == b"" and unpacked.bytes == 0


def test_a_header_that_is_cut_off():
    assert [clean_picture(LARGEST[:size]) for size in range(8, 40)] == [b""] * 32


# -------------------------------------------------------------------- a phonebook of them

def test_a_phonebook_of_the_largest_pictures_is_unpacked_up_to_its_budget(unpacked):
    """Each of these cost 16 ms: 3,000 of them (31 MB of phonebook) cost 54 s. Now the first ones are checked, the others
    are refused by what their header says, and everybody keeps name and number."""
    most = contacts.MAX_UNPACKED // LARGEST_ROWS                  # 31
    people = 4 * most
    book = read(b"".join(card(i, LARGEST) for i in range(people)))
    assert len(book) == people and all(book.find(f"+9990{i:07d}").name == f"Placeholder {i}" for i in range(people))
    assert unpacked.bytes == most * LARGEST_ROWS <= contacts.MAX_UNPACKED
    assert [bool(book.find(f"+9990{i:07d}").photo) for i in range(people)] == [True] * most + [False] * (people - most)


def test_the_budget_is_what_the_headers_say_not_what_is_there(unpacked, monkeypatch):
    """Charged before unpacking: a picture that doesn't fit any more costs nothing, and a smaller one behind it still fits."""
    small = png(10, 10)
    monkeypatch.setattr(contacts, "MAX_UNPACKED", LARGEST_ROWS + 1000)
    book = read(card(0, LARGEST) + card(1, LARGEST) + card(2, small) + card(3, small) + card(4, png(40, 40)))
    assert [len(book.find(f"+9990{i:07d}").photo) for i in range(5)] == [len(LARGEST), 0, len(small), len(small), 0]
    assert unpacked.bytes == LARGEST_ROWS + 2 * 10 * 31


def test_jpegs_have_nothing_to_do_with_it(unpacked, monkeypatch):
    """What an iPhone sends."""
    monkeypatch.setattr(contacts, "MAX_UNPACKED", 0)
    jpeg = rules.JPEG
    line = b"PHOTO;ENCODING=b;TYPE=JPEG:" + base64.b64encode(jpeg)
    book = read(b"".join(b"BEGIN:VCARD\r\nFN:Placeholder %d\r\nTEL:+9990%07d\r\n%s\r\nEND:VCARD\r\n" % (i, i, line) for i in range(50)))
    assert book.photo_bytes == 50 * len(jpeg) and unpacked.bytes == 0


def test_a_list_of_calls_checks_no_pictures(unpacked):
    """Only the number, the name and the time of a call are used."""
    when = b"X-IRMC-CALL-DATETIME;RECEIVED:20260101T090000\r\n"
    calls = b"".join(card(i, LARGEST).replace(b"END:VCARD", when + b"END:VCARD") for i in range(5))
    recents = contacts.read_calls({"ich": io.BufferedReader(io.BytesIO(calls))}, None)
    assert len(recents.all) == 5 and unpacked.bytes == 0


# -------------------------------------------------------------------- a phonebook that still takes too long

def test_a_phonebook_that_took_too_long_is_not_read_again_by_itself(run, monkeypatch):
    """It would take as long again: no timer asks for it. The iPhone connecting again does, as after any failure."""
    async def test(rig):
        monkeypatch.setattr(phonebook, "PARSE_TIMEOUT", -1.0)       # the time is over before the parser began
        await rig.connect(UNAVAILABLE)
        await rig.until(lambda: not rig.book._threads, "the thread")
        assert not rig.book._due and not rig.book._timer and not rig.book._books
        for wait in phonebook.RETRIES:
            await rig.after(wait)
        assert rig.phone.reads == [rules.IPHONE] and rig.book.state == UNAVAILABLE
        monkeypatch.setattr(phonebook, "PARSE_TIMEOUT", 30.0)
        rig.book.update([], {})
        rig.book.update([rules.IPHONE], {})
        await rig.after(phonebook.SETTLE)
        await rig.state(READY)
    run(test)


def test_a_file_that_is_no_phonebook_is_still_asked_for_again(run):
    """That one is quick to tell, and the next transfer may be whole."""
    async def test(rig):
        rig.phone.data = b"this is not a phonebook\r\n"
        await rig.connect(UNAVAILABLE)
        when, failed, book = rig.book._due[rules.IPHONE]
        assert (when - rig.clock(), failed, book) == (phonebook.RETRIES[0], 1, True)
        rig.phone.data = rules.card()
        await rig.after(phonebook.RETRIES[0])
        await rig.state(READY)
    run(test)
