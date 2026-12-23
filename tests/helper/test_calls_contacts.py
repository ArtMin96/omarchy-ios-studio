"""The iPhone's phonebook as data: vCards, numbers that are the same line, photos (helper/iosstudio/calls/contacts.py).
Needs no gi. IOSSTUDIO_FUZZ=<seconds> fuzzes longer than the usual few hundred rounds."""
from __future__ import annotations

import base64
import io
import os
import random
import stat
import time

import pytest

from iosstudio.calls import contacts
from iosstudio.calls.contacts import Book, Broken, CallPhotos, Stopped, clean_picture, normalize, read_book, same_number
from iosstudio.calls.protocol import clean_text
from support.pictures import jpeg, png


def fold(line: str | bytes, width=75) -> bytes:
    raw = line.encode() if isinstance(line, str) else line
    return b"\r\n ".join([raw[:width], *(raw[i:i + width - 1] for i in range(width, len(raw), width - 1))])


def card(*lines: str | bytes, version="3.0") -> bytes:
    body = [line.encode() if isinstance(line, str) else line for line in lines]
    return b"\r\n".join([b"BEGIN:VCARD", b"VERSION:" + version.encode(), *body, b"END:VCARD", b""])


def photo_line(data: bytes, params="ENCODING=b;TYPE=JPEG") -> bytes:
    return fold(f"PHOTO;{params}:{base64.b64encode(data).decode()}")


def read(data: bytes, stop=lambda: False) -> Book:
    return read_book(io.BufferedReader(io.BytesIO(data)), stop)


def who(data: bytes, number="+37499000000") -> str | None:
    person = read(data).find(number)
    return person and person.name


TEL = "TEL;type=CELL;type=VOICE;type=pref:+374 99 000000"


# -------------------------------------------------------------------- numbers

@pytest.mark.parametrize("raw, normal", [
    ("+374 (99) 00-00-00", "+37499000000"), ("00374 99 000000", "+37499000000"), ("tel:+37499000000", "+37499000000"),
    ("+44 (0)20 0000 0000", "+442000000000"), ("(415) 555-0171", "4155550171"), ("0114 000 0000", "01140000000"),
    ("011 44 20 0000 0000", "011442000000000"), ("+1 415 555 0171,,123#", "+14155550171"),
    ("+1 415 555 0171 ext. 12", "+14155550171"), ("415-555-0171x12", "4155550171"), ("*111#", "*111#"),
    ("\u202a+374\u00a099\u00a0000000\u202c", "+37499000000"), ("\uff0b\uff13\uff17\uff14 99 000000", "+37499000000"),
    ("\u0660\u0669\u0669\u0660\u0660\u0660\u0660\u0660\u0660", "099000000"),
    ("1-800-FLOWERS", ""), ("Anna", ""), ("", ""), ("+", ""), (" , ", ""),
])
def test_normalize(raw, normal):
    assert normalize(raw) == normal


@pytest.mark.parametrize("raw, normal", [
    ("-00 374 99 000000", "+37499000000"), (". +374 99 000000", "+37499000000"), ("-000000", "+0000"), ("0(0)44", "+44"),
    ("0(0)0 44", "+44"), ("00*1", "00*1"), ("00+44", "+44"),
])
def test_normalize_is_done_once(raw, normal):
    """Cleaning a clean number changes nothing, whatever stands around its first digits."""
    assert normalize(raw) == normalize(normalize(raw)) == normal


def test_normalize_any_number_is_done_once():
    rng = random.Random(1)
    for _ in range(20_000):
        raw = "".join(rng.choice(["0", "00", "(0)", "+", "4", "37", " ", "-", "(", ")", ".", "*", "#", ",", "x1"]) for _ in range(rng.randrange(9)))
        assert normalize(normalize(raw)) == normalize(raw), raw


@pytest.mark.parametrize("a, b, same", [
    # Armenia: +374, 0 at home, 8 digits
    ("+374 99 000000", "099 000000", True), ("+374 99 000000", "00374 99 000000", True),
    ("+374 99 000000", "99 000000", True), ("+374 99 000000", "37499000000", True), ("+374 10 000000", "010 000000", True),
    ("+374 99 000000", "000000", False), ("+374 99 000000", "099 000001", False), ("+374 99 000000", "+37499000001", False),
    # the same digits in another country are another line
    ("+374 99 000000", "+371 99 000000", False), ("+7 499 000 00 00", "99 0000000", False),
    # United States: +1, 1 or nothing at home; without the area code it isn't the whole number
    ("+1 415 555 0171", "(415) 555-0171", True), ("+1 415 555 0171", "1 415 555 0171", True),
    ("1 415 555 0171", "415 555 0171", True), ("+1 415 555 0171", "555-0171", False), ("+1 415 555 0171", "212 555 0171", False),
    # United Kingdom: 0 at home
    ("+44 7700 900123", "07700 900123", True), ("+44 (0)7700 900123", "07700 900123", True), ("+44 20 0000 0000", "020 0000 0000", True),
    ("+44 20 0000 0000", "0000 0000", False), ("+44 7700 900123", "+1 7700 900123", False),
    # others: Italy keeps its 0, Russia dials 8, Hungary 06, Belarus 80
    ("+39 06 0000 0000", "06 0000 0000", True), ("+7 912 000-00-00", "8 912 000-00-00", True),
    ("+36 30 000 0000", "06 30 000 0000", True), ("+375 29 000 00 00", "8 029 000 00 00", True),
    ("+374 91 000000", "8 91 000000", False),
    # short numbers and service codes only as they are
    ("112", "112", True), ("112", "0112", False), ("+374 112", "112", False), ("8080", "08080", False), ("911", "+1 911", False),
    ("*111#", "*111#", True), ("*111#", "111", False), ("+374 99 000000", "*099000000", False),
    # two national forms must be identical
    ("099 000000", "99 000000", False), ("0 415 555 0171", "415 555 0171", False),
])
def test_same_number(a, b, same):
    a, b = normalize(a), normalize(b)
    assert same_number(a, b) is same_number(b, a) is same
    book = Book()
    book.add("Anna", [b])
    book.arrange()
    assert (book.find(a) is not None) is same


def test_country_codes_never_start_with_another():
    assert not [(a, b) for a in contacts._CODES for b in contacts._CODES if a != b and b.startswith(a)]


def test_no_number_matches_nobody():
    book = Book()
    book.add("Anna", ["+37499000000"])
    book.arrange()
    assert [book.find(n) for n in ("", "+", "withheld", "\n", ":", "0", ":0")] == [None] * 7


def test_two_different_contacts_show_neither():
    book = Book()
    book.add("Anna", ["+37499000000"])
    book.add("Home", ["010000000"])
    book.add("Aram", ["099000000", "+37499000001"])
    book.arrange()
    assert book.find("+37499000000") is None
    assert book.find("+37410000000").name == "Home"
    assert book.find("+37499000001").name == "Aram"


def test_one_contact_twice_is_fine():
    data = card("FN:Anna", TEL, "TEL:+37499000000", "TEL:099000000") + card("FN:Anna", TEL, photo_line(jpeg()))
    person = read(data).find("099000000")
    assert person.name == "Anna" and person.photo == jpeg()        # the same person in a second account


# -------------------------------------------------------------------- vCards

def test_an_iphones_card():
    book = read(card("N:Petrosyan;Anna;;;", "FN:Anna Petrosyan", "ORG:Studio;", TEL, "item1.TEL:+1 (415) 555-0171",
                     "item1.X-ABLabel:_$!<Mobile>!$_", "EMAIL;type=INTERNET:a@example.com", photo_line(jpeg(size=9000))))
    person = book.find("4155550171")
    assert (person.name, person.photo) == ("Anna Petrosyan", jpeg(size=9000))
    assert len(book) == 1 and book.photo_bytes == 9000 and "photo" not in repr(person)


@pytest.mark.parametrize("lines, version, name", [
    (["N:Petrosyan;Anna;Maria;Dr.;"], "3.0", "Anna Maria Petrosyan"),
    (["N:;;;;", "FN:", "ORG:Studio\\; Partners;Yerevan"], "3.0", "Studio; Partners"),
    (["FN:Smith\\, Anna\\nand \\\\ co"], "3.0", "Smith, Anna and \\ co"),
    (["n.a.FN;LANGUAGE=hy:\u0531\u0576\u0576\u0561"], "3.0", "\u0531\u0576\u0576\u0561"),
    (["fn;X-NOTE=\"a:b;c\":Anna"], "3.0", "Anna"),
    (["FN:An\r\n na\r\n \tP"], "3.0", "Anna P"),
    (["FN:Anna\r\n Petrosyan"], "2.1", "Anna Petrosyan"),             # 2.1 keeps the space it folds at
    (["FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=D4=B1=D5=B6=\r\n=D5=B6=D5=A1"], "2.1", "\u0531\u0576\u0576\u0561"),
    (["FN;QUOTED-PRINTABLE;CHARSET=ISO-8859-1:Ren=E9e"], "2.1", "Ren\u00e9e"),
    ([b"FN;CHARSET=windows-1251:\xc0\xed\xed\xe0"], "2.1", "\u0410\u043d\u043d\u0430"),
    ([b"FN:Ren\xe9e"], "2.1", "Ren\u00e9e"),                             # no charset, and not UTF-8
    (["FN;CHARSET=punycode:Anna"], "2.1", "Anna"),                     # not a character set for us
    (["FN;ENCODING=b:QW5uYQ=="], "3.0", "Anna"),
    (["FN:\u202eAnna\u0007\u200b"], "3.0", "Anna"),
    (["FN:" + "x" * 9000], "3.0", "x" * 80),
    (["FN:Anna", "NOTE;ENCODING=QUOTED-PRINTABLE:x=", "FN:Eve", "TEL:+37499000001"], "2.1", "Anna"),
    (["AGENT:", "BEGIN:VCARD", "VERSION:2.1", "FN:Assistant", "TEL:555", "END:VCARD", "FN:Anna"], "2.1", "Anna"),
])
def test_names(lines, version, name):
    data = card(*lines, TEL, version=version)
    assert who(data) == name
    assert who(data.replace(b"\r\n", b"\n")) == name
    assert who(card("FN:Before", "TEL:5550167") + data + card("FN:After", "TEL:5550176")) == name


def test_unindented_base64_of_old_phones():
    text = base64.b64encode(jpeg()).decode()
    lines = "\r\n".join(text[i:i + 64] for i in range(0, len(text), 64))
    book = read(card("N:Petrosyan;Anna", f"PHOTO;JPEG;BASE64:{lines}\r\n", TEL, version="2.1"))
    assert book.find("+37499000000").photo == jpeg()


def test_what_is_left_out():
    book = read(card("FN:No number") + card(TEL) + card("FN:Half", "TEL:+37499000001").replace(b"END:VCARD\r\n", b"")
                + card("FN:Anna", TEL) + b"BEGIN:VCARD\r\nFN:Cut\r\nTEL:+37499000002\r\n")
    assert len(book) == 1 and book.find("099000000").name == "Anna"


@pytest.mark.parametrize("data", [b"", b"\r\n\r\n"])
def test_nothing_is_an_empty_phonebook(data):
    assert len(read(data)) == 0


@pytest.mark.parametrize("data", [b"<html>", b"BEGIN:VCARD\nFN:Anna\n", b"\0" * 100_000, b"END:VCARD\n", b"A" * 200_000])
def test_not_a_phonebook(data):
    with pytest.raises(Broken):
        read(data)


def test_bounds(monkeypatch):
    monkeypatch.setattr(contacts, "MAX_CONTACTS", 3)
    many = b"".join(card(f"FN:N{i}", f"TEL:+3749900000{i}") for i in range(5))
    assert len(read(many)) == 3
    monkeypatch.setattr(contacts, "MAX_PHOTOS", 7000)
    book = read(b"".join(card(f"FN:N{i}", f"TEL:+3749900000{i}", photo_line(jpeg())) for i in range(3)))
    assert len(book) == 3 and book.photo_bytes == 6000
    monkeypatch.setattr(contacts, "MAX_BYTES", len(many) // 5 * 2 + 20)
    assert len(read(many)) == 2                         # the card at the limit isn't whole
    monkeypatch.setattr(contacts, "MAX_NUMBERS", 2)
    book = read(card("FN:Anna", "TEL:5550167", "TEL:5550167", TEL))
    assert book.find("5550167") and not book.find("+37499000000")


@pytest.mark.parametrize("line", [
    "PHOTO;VALUE=uri:file:///etc/passwd", "PHOTO;VALUE=URL:https://example.com/a.jpg", "PHOTO:" + base64.b64encode(jpeg()).decode(),
    photo_line(b"GIF89a" + bytes(100)), photo_line(b"<svg/>"), photo_line(jpeg(5000)), photo_line(jpeg(size=contacts.MAX_PHOTO + 1)),
    "PHOTO;ENCODING=b:", "PHOTO;ENCODING=b:====", "PHOTO;ENCODING=b:A",
])
def test_photos_that_do_not_count(line):
    person = read(card("FN:Anna", TEL, line)).find("+37499000000")
    assert (person.name, person.photo) == ("Anna", b"")


def test_the_largest_photo():
    assert read(card("FN:Anna", TEL, photo_line(jpeg(size=contacts.MAX_PHOTO)))).photo_bytes == contacts.MAX_PHOTO


def test_stops_when_asked():
    with pytest.raises(Stopped):
        read(card("FN:Anna", TEL), lambda: True)


@pytest.mark.parametrize("data", [
    b"\n" * (8 << 20), b"A" * (32 << 20), b'"' * (32 << 20), b"BEGIN:VCARD\nFN:" + b"\n x" * (2 << 20),
    b"BEGIN:VCARD\nPHOTO;ENCODING=b:" + b"\n A" * (2 << 20), b"BEGIN:VCARD\n" * 500_000, (b";" * 1000 + b"\n") * 30_000,
    b"BEGIN:VCARD\nTEL:+1" + b"1" * (16 << 20), b"BEGIN:VCARD\nN:" + b"\\;" * (8 << 20),
])
def test_hostile_input_ends_soon(data):
    start = time.process_time()
    with pytest.raises(Broken):
        read(data)
    assert time.process_time() - start < 10          # under 1 s here; much more would be more than linear


def fuzz_round(rng: random.Random, seeds: list[bytes]) -> bytes:
    data = bytearray(rng.choice(seeds))
    for _ in range(rng.randint(1, 12)):
        at, n = rng.randrange(len(data) + 1), rng.randint(1, 40)
        what = rng.randrange(6)
        if what == 0:
            data[at:at + n] = b""
        elif what == 1:
            data[at:at] = rng.randbytes(n)
        elif what == 2:
            data[at:at] = rng.choice([b"\r\n", b"\n ", b"=\n", b":", b";", b'"', b"\\", b"BEGIN:VCARD\n", b"END:VCARD\n", b"AGENT:\n",
                                      b"VERSION:2.1\n", b"FN;CHARSET=utf-16:", b"TEL;ENCODING=B:", b"PHOTO;ENCODING=B:", b"\0", b"\xff"])
        elif what == 3:
            data[at:at] = data[at:at + n] * rng.randint(1, 50)
        elif data:
            data[at % len(data)] = rng.randrange(256)
    return bytes(data)


def test_fuzz():
    rng = random.Random(20261223)
    seeds = [card("N:P;Anna;;;", "FN:Anna", TEL, photo_line(jpeg())),
             card("FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=D4=B1=\r\n=D5=A1", "TEL;CELL:099000000", "AGENT:", version="2.1") * 2,
             card("item1.TEL;x=\"a:b\":+1 (415) 555-0171,,1", "ORG:S;T", photo_line(png(), "BASE64;PNG"))]
    end, rounds = time.monotonic() + float(os.environ.get("IOSSTUDIO_FUZZ", 0)), 0
    while rounds < 1500 or time.monotonic() < end:
        rounds += 1
        data = fuzz_round(rng, seeds)
        try:
            book = read(data)
        except Broken:
            continue
        for number in ("+37499000000", "4155550171", normalize(data[:200].decode("latin-1"))):
            person = book.find(number)
            if person:
                assert len(person.name) <= 80 and person.name == clean_text(person.name)
                assert clean_picture(person.photo) == person.photo
    print(f"{rounds} rounds")


# -------------------------------------------------------------------- photos

def test_call_photos(tmp_path):
    photos = CallPhotos(tmp_path)
    old = os.umask(0)
    try:
        path = photos.write(jpeg())
    finally:
        os.umask(old)
    assert path.endswith(".jpg") and open(path, "rb").read() == jpeg()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(photos.folder).st_mode) == 0o700
    assert photos.write(png()) != photos.write(png())
    assert photos.write(b"") == ""
    photos.delete(path)
    photos.delete(path)
    photos.delete("")
    assert len(list(photos.folder.iterdir())) == 2
    photos.clear()
    assert not list(tmp_path.iterdir())


def test_call_photos_never_follow_a_link(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "mine").touch()
    (tmp_path / "call-photos").symlink_to("elsewhere")
    photos = CallPhotos(tmp_path)
    assert photos.write(jpeg()) == ""
    photos.clear()
    assert [p.name for p in (tmp_path / "elsewhere").iterdir()] == ["mine"]
    assert photos.write(jpeg())


def test_a_full_disk_leaves_nothing(tmp_path, monkeypatch):
    photos = CallPhotos(tmp_path)

    def full(fd, _mode):
        os.close(fd)
        raise OSError(28, "No space left on device")
    monkeypatch.setattr("builtins.open", full)
    assert photos.write(jpeg()) == ""
    assert not list(photos.folder.iterdir())
