"""Who is calling: the iPhone's phonebook as vCards, the number that rings, and the picture for the popup.

Everything here comes from another device and is treated as hostile: every size is bounded, the work grows with the size
of the input and not faster, and nothing raises but Broken and Stopped. Standard library only, no D-Bus.

Where the data lives: names, numbers, photos and recent calls only in a Book and in Recents, in the listener's memory, until the switch goes off, the
iPhone takes the permission back or the listener ends. On disk (the runtime folder, which is memory too) only the photo of a
running call, deleted with the call, and those the Calls page shows, deleted when it closes (CallPhotos). Nothing here logs,
and no exception carries a piece of a card.
"""
from __future__ import annotations

import binascii
import contextlib
import heapq
import os
import re
import secrets
import unicodedata
import zlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO, Callable, Iterator, Sequence

from iosstudio.calls import leftovers
from iosstudio.calls.protocol import MAX_TEXT, clean_text

MAX_BYTES = 32 << 20            # of one phonebook; the rest is left out
MAX_CONTACTS = 10_000
MAX_PHOTO, MAX_PHOTOS = 256 << 10, 16 << 20     # bytes: one, and all together
MAX_SIDE = 1024                 # pixels of a photo; the iPhone sends small ones
MAX_SCANS = 20                  # of a progressive JPEG; encoders make about 10
MAX_PARTS = 1000                # segments or chunks of a picture
# Bytes that the PNG photos of one phonebook unpack to, all together: half a second. Photographs pack 2 to 10 times, so
# 16 MB of real ones fit; one PNG made for it stands for 8 MB of rows in 8 KB
MAX_UNPACKED = 16 * MAX_PHOTOS
MAX_LINES = 1_000_000           # 32 MB in lines of 75 characters is under 500,000
MAX_NUMBERS = 64                # of one contact
MAX_ALL_NUMBERS = 40_000        # so that the book stays small: its index of numbers has 100 bytes for each
MAX_ALIKE = 500                 # numbers with the same last digits that are compared
MAX_SHOWN = 5                   # numbers of a contact in the list
MAX_CALLS = 200                 # of each kind; the iPhone has about 100
READ = 64 << 10
TEXT_CAP = 4096                 # bytes kept of a name or a number, far more than is shown
PHOTO_CAP = MAX_PHOTO * 4 // 3 + (64 << 10)     # as base64, with room for line ends
HEAD_CAP = 1024                 # a property's name and parameters
PIECE = 500                     # contacts sorted at a time: 1 to 2 ms


class Broken(Exception):
    """The file isn't a phonebook."""


class Stopped(Exception):
    """The caller doesn't want the result any more."""


# -------------------------------------------------------------------- numbers

# E.164 country codes. No code is the start of another, so what is left in front of a national number is one or isn't.
_CODES = frozenset(
    "1 7 20 27 30 31 32 33 34 36 39 40 41 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 60 61 62 63 64 65 66 81 82 84 86 "
    "90 91 92 93 94 95 98 211 212 213 216 218 220 221 222 223 224 225 226 227 228 229 230 231 232 233 234 235 236 237 "
    "238 239 240 241 242 243 244 245 246 247 248 249 250 251 252 253 254 255 256 257 258 260 261 262 263 264 265 266 "
    "267 268 269 290 291 297 298 299 350 351 352 353 354 355 356 357 358 359 370 371 372 373 374 375 376 377 378 380 "
    "381 382 383 385 386 387 389 420 421 423 500 501 502 503 504 505 506 507 508 509 590 591 592 593 594 595 596 597 "
    "598 599 670 672 673 674 675 676 677 678 679 680 681 682 683 685 686 687 688 689 690 691 692 800 808 850 852 853 "
    "855 856 870 878 880 881 882 883 886 888 960 961 962 963 964 965 966 967 968 970 971 972 973 974 975 976 977 979 "
    "992 993 994 995 996 998".split())
# What people dial in front of a national number at home, and the countries where it isn't 0.
_TRUNKS = (("", None), ("0", None), ("8", {"7", "370", "993"}), ("80", {"375"}), ("06", {"36"}))
_NANP = re.compile(r"[2-9]\d\d[2-9]\d{6}")
_NUMBER = re.compile(r"([^A-Za-z,;]*)(.*)", re.DOTALL)
_EXTENSION = re.compile(r"[,;]|(?:ext|x|p|w)[\s.:,;]*\d", re.IGNORECASE)      # also the pauses of the iPhone's keypad
MIN_NATIONAL = 7                # digits; anything shorter could be a local or a service number


def normalize(number: str) -> str:
    """Digits, with a + in front when the number has its country code; * and # stay. Empty when it isn't a number.
    "00" counts as +, "011" doesn't: it is also how numbers in Sheffield (0114) start."""
    number = number.strip()[:200]
    if number[:4].lower() == "tel:":
        number = number[4:].lstrip()
    if not number.isascii():
        number = "".join(str(d) if (d := unicodedata.digit(c, -1)) >= 0 else "+" if c == "\uff0b" else c for c in number)
        number = "".join(c for c in number if unicodedata.category(c) != "Cf")     # iOS wraps numbers in bidi marks
    number, rest = _NUMBER.fullmatch(number).groups()
    if rest and not _EXTENSION.match(rest):                          # letters: not a number we can compare
        return ""
    plus = re.match(r"[^0-9*#]*\+", number)
    digits = _digits(number)
    if not plus and not digits.startswith("00"):
        return digits
    trunk = _digits(number.replace("(0)", ""))                       # +44 (0)20 …
    if plus or trunk.startswith("00"):
        digits = trunk
    if "*" in digits or "#" in digits:
        return digits
    if not plus:
        digits = digits[2:]
    return "+" + digits if digits else ""


def _digits(number: str) -> str:
    return "".join(re.findall(r"[0-9*#]", number))[:40]


def same_number(a: str, b: str) -> bool:
    """Whether two normalized numbers are the same line.

    Two numbers of the same kind must be identical. An international and a national one are the same when a country code
    is all that the national one lacks, not counting the 0 (or 8, 80, 06 in a few countries) dialed at home:
    +374 99 000000 is 099 000000, +44 7700 900123 is 07700 900123, +1 415 555 0171 is (415) 555-0171 with or without a 1
    in front. A number that lacks more, such as an area code, isn't the same. Under 7 digits, or with * or #, only the
    identical number counts.
    """
    if a == b:
        return bool(a)
    if any("*" in n or "#" in n or len(n) < MIN_NATIONAL for n in (a, b)):
        return False
    if a[0] != "+":
        a, b = b, a
    if a[0] != "+":                       # both national: only North America's 1 may differ
        long, short = (a, b) if len(a) > len(b) else (b, a)
        return long == "1" + short and _NANP.fullmatch(short) is not None
    if b[0] == "+":
        return False
    digits = a[1:]
    if digits == b:                       # the country code without its +
        return True
    for trunk, countries in _TRUNKS:
        if b.startswith(trunk):
            rest = b[len(trunk):]
            code = digits[:-len(rest)] if len(rest) >= MIN_NATIONAL and digits.endswith(rest) else ""
            if code in _CODES and (countries is None or code in countries):
                return True
    return False


# -------------------------------------------------------------------- photos

# What a decoder needs to draw a JPEG: tables, frame, scans. Not arithmetic coding (SOF9 and up), several times dearer for
# its size, and no lossless, 12 bit or CMYK pictures.
_FRAMES, _TABLES, _SCAN, _END = (0xC0, 0xC1, 0xC2), (0xC4, 0xDB, 0xDD), 0xDA, 0xD9
_MARKER = re.compile(rb"\xff+([^\x00\xff])", re.DOTALL)
_SCAN_END = re.compile(rb"\xff[^\x00\xff\xd0-\xd7]", re.DOTALL)      # escaped bytes and restarts belong to the scan


@dataclass
class Budget:
    """What the PNG photos of one phonebook may still unpack to. Unpacking is the one work here that grows faster than the
    file: 2 ms for each MB of rows. A PNG says in its header how many bytes its rows have, so it is charged, or refused,
    before anything of it is unpacked."""
    unpack: int


def clean_picture(data: bytes, budget: Budget | None = None) -> bytes:
    """The picture with nothing in it but what it takes to draw it, or b"" when it isn't a JPEG or PNG we show, or a PNG
    that `budget` has no room for. Without a budget: one picture, whatever it costs (16 ms at most).

    A file of a few KB can keep a decoder, and with it the popup, busy for seconds. What the work depends on is bounded
    here: the pixels (MAX_SIDE), how often they are gone through (MAX_SCANS), the pieces of the file (MAX_PARTS) and what a PNG
    unpacks to (the rows its header says, _png_rows). Texts, colour profiles, Exif and thumbnails are left out: they can
    be packed thousandfold, have parsers of their own, and the popup doesn't use them. docs/calls-protocol.md has what the
    dearest pictures cost."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _clean_png(data, budget or Budget(MAX_UNPACKED))
    return _clean_jpeg(data) if data.startswith(b"\xff\xd8\xff") else b""


def _fits(width: int, height: int) -> bool:
    return 0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE


_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}      # of a PNG, by colour type: grey, RGB, palette, grey with alpha, RGBA


def _png_rows(data: bytes) -> int:
    """How many bytes the rows of a PNG unpack to, as its header says: each row with a filter byte in front. 0 when it
    isn't a picture that a decoder draws, or is larger than we show."""
    if len(data) < 33 or data[8:16] != b"\0\0\0\rIHDR":
        return 0
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    depth, colour, interlaced = data[24], data[25], data[28]
    if not _fits(width, height) or depth not in (1, 2, 4, 8, 16) or colour not in _CHANNELS or interlaced > 1:
        return 0
    rows = height * (1 + (width * depth * _CHANNELS[colour] + 7) // 8)
    # Adam7 sends the pixels in seven passes. Each row of each pass has its own filter byte and its own last byte.
    return rows + 3 * height + 14 if interlaced else rows


def _clean_png(data: bytes, budget: Budget) -> bytes:
    left = _png_rows(data)
    if not 0 < left <= budget.unpack:
        return b""
    budget.unpack -= left
    out, pos, unpacked = [data[:8]], 8, zlib.decompressobj()
    for _ in range(MAX_PARTS):
        kind, end = data[pos + 4:pos + 8], pos + 12 + int.from_bytes(data[pos:pos + 4], "big")
        if len(kind) < 4 or end > len(data):
            return b""
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            out.append(data[pos:end])
        elif not kind[0] & 0x20:                             # nobody can draw it without knowing this one
            return b""
        if kind == b"IDAT" and not unpacked.eof:
            rest = data[pos + 8:end - 4]
            while rest and not unpacked.eof:                 # libpng unpacks what is behind the last row too
                with contextlib.suppress(zlib.error):
                    left -= len(unpacked.decompress(rest, min(READ, left + 1)))      # never further than one byte too many
                    rest = unpacked.unconsumed_tail
                    if left >= 0:
                        continue
                return b""
        if kind == b"IEND":
            return b"".join(out)
        pos = end
    return b""


def _clean_jpeg(data: bytes) -> bytes:
    out, pos, scans, frame = [data[:2]], 2, 0, False
    for _ in range(MAX_PARTS):
        found = _MARKER.match(data, pos)
        if not found:
            return b""
        marker, start = found[1][0], found.end()
        end = start + int.from_bytes(data[start:start + 2], "big")
        if marker == _END:
            break
        if end < start + 2 or end > len(data):
            return b""
        if marker in _FRAMES:
            size = data[start + 2:start + 8]                 # bits, height, width, components
            if (frame or len(size) < 6 or size[0] != 8 or size[5] not in (1, 3)
                    or not _fits(int.from_bytes(size[3:5], "big"), int.from_bytes(size[1:3], "big"))):
                return b""
            frame = True
        elif marker == _SCAN:
            scans += 1
            after = _SCAN_END.search(data, end)
            end = after.start() if after else len(data)
            if not frame or scans > MAX_SCANS:
                return b""
        elif 0xE0 <= marker <= 0xEF or marker == 0xFE:
            if data[start + 2:start + 7] not in (b"JFIF\0", b"Adobe") or end - start > 16:     # these two say how colours are kept
                pos = end
                continue
        elif marker not in _TABLES:
            return b""
        out += (b"\xff", data[start - 1:end])
        pos = end
        if pos == len(data):                                 # cut off in the last scan: decoders show the rest grey
            break
    else:
        return b""
    return b"".join(out) + b"\xff\xd9" if scans else b""


class CallPhotos:
    """The photos of the running calls as files for the popup: `call-photos/` (0700) in the runtime folder, random names,
    0600. The caller deletes each with its call; clear() at the start removes what a crash left behind."""

    def __init__(self, folder: Path):
        self.folder = folder / leftovers.PHOTOS

    def write(self, photo: bytes) -> str:
        """The path of a new file with the photo (from clean_picture), or "" when there is none or it can't be written."""
        if not photo:
            return ""
        name = secrets.token_hex(16) + (".png" if photo.startswith(b"\x89PNG") else ".jpg")
        try:
            with contextlib.suppress(FileExistsError):
                self.folder.mkdir(mode=0o700)
            folder = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                if os.fstat(folder).st_uid != os.getuid():
                    return ""
                os.fchmod(folder, 0o700)
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=folder)
                try:
                    with open(fd, "wb") as file:
                        file.write(photo)
                except OSError:
                    os.unlink(name, dir_fd=folder)
                    raise
            finally:
                os.close(folder)
        except OSError:
            return ""
        return str(self.folder / name)

    def delete(self, path: str) -> None:
        if path:
            with contextlib.suppress(OSError):
                os.unlink(path)

    def clear(self) -> None:
        leftovers.clear_photos(self.folder.parent)


# -------------------------------------------------------------------- the phonebook in memory

@dataclass(frozen=True)
class Person:
    name: str = ""
    photo: bytes = field(default=b"", repr=False)


_LABELS = {"f": "fax", "p": "pager", "c": "mobile", "h": "home", "w": "work", "m": "main", "o": ""}
_SPECIAL = str.maketrans({"\u0142": "l", "\u00f8": "o", "\u0111": "d", "\u0131": "i", "\u00e6": "ae", "\u0153": "oe",
                          "\u00fe": "th", "\u00f0": "d"})             # letters that Unicode doesn't take apart
_ASCII = {i: " " for i in range(128) if not chr(i).isalnum()}


def fold(text: str) -> str:
    """The words of a name without case and accents, for searching and sorting. A symbol is a word of its own."""
    if text.isascii():
        return " ".join(text.lower().translate(_ASCII).split())
    out = []
    for char in unicodedata.normalize("NFKD", text.casefold())[:4 * MAX_TEXT].translate(_SPECIAL):
        kind = unicodedata.category(char)
        if kind[0] in "LN" or kind == "Mc":
            out.append(char)
        elif kind[0] == "S":
            out.append(f" {char} ")
        elif kind[0] != "M":
            out.append(" ")
    return " ".join("".join(out).casefold().split())


class Book:
    """Contacts that have a number, as a few lists of strings instead of objects for each contact. add() them all, then
    arrange() once. Looking a number up goes straight to the numbers that end like it, however many others there are."""

    def __init__(self):
        self.serial = 0                           # names this version of the list in contact ids
        self._names: list[str] = []
        self._lines: list[str] = []               # " c+37499000000 h099000000": the letter of the label, the number
        self._keys: list[str] = []                # " anna petrosyan"
        # "+37499000000:N\n" for each number, those with the same last digits in a row, then an empty line. Two numbers
        # that are the same line (same_number) always end alike, so a group is all that a number is compared with.
        self._numbers = bytearray()
        self._alike: dict[bytes, int] = {}        # the last digits of a number: where its group starts
        self._photos: dict[int, bytes] = {}
        self._last: tuple[str, Sequence[int]] = "", ()     # the last search: its next page follows

    def __len__(self) -> int:
        return len(self._names)

    @property
    def photo_bytes(self) -> int:
        return sum(map(len, self._photos.values()))

    def same_as(self, other: Book) -> bool:
        return (self._names, self._lines, self._photos) == (other._names, other._lines, other._photos)

    def add(self, name: str, numbers: list[str], photo: bytes = b"", labels: str = "") -> None:
        """`numbers` normalized, `labels` one letter of _LABELS for each."""
        if photo:
            self._photos[len(self._names)] = photo
        self._names.append(name)
        self._lines.append("".join(f" {label}{number}" for number, label in zip(numbers, labels or "o" * len(numbers))))

    def arrange(self, stop: Callable[[], bool] = lambda: False) -> None:
        """Sort by name. From here on a contact is its place in the list."""
        # Nothing else in Python runs during a sort. In pieces, a call never waits for the whole of it.
        starts, keys = range(0, len(self._names), PIECE), []

        def go_on() -> None:
            if stop():
                raise Stopped
        for at in starts:
            go_on()
            keys += [" " + fold(name) for name in self._names[at:at + PIECE]]

        def place(index: int) -> str:
            """Letters first, then digits and symbols, then those without a name. An emoji in front doesn't count."""
            key = keys[index]
            words = key.split() if not key.isascii() else ()
            key = " ".join(w for w in words if w[0].isalnum()) or key[1:]
            return ("a" if key[:1].isalpha() else "b" if key else "c") + key
        places, pieces = [], []
        for at in starts:
            go_on()
            piece = range(at, min(at + PIECE, len(keys)))
            places += map(place, piece)
            pieces.append(sorted(piece, key=places.__getitem__))
        order = list(heapq.merge(*pieces, key=places.__getitem__))
        go_on()
        self._names, self._lines, self._keys = ([values[i] for i in order] for values in (self._names, self._lines, keys))
        self._photos = {now: self._photos[old] for now, old in enumerate(order) if old in self._photos}
        groups: dict[bytes, list[bytes]] = {}
        for index, line in enumerate(self._lines):
            if index % PIECE == 0:
                go_on()
            for number in line.split():
                digits = number[1:].encode()
                groups.setdefault(digits[-MIN_NATIONAL:], []).append(b"%s:%d\n" % (digits, index))
        self._numbers, self._alike = bytearray(), {}
        for count, (last, group) in enumerate(groups.items()):
            if count % PIECE == 0:
                go_on()
            self._alike[last] = len(self._numbers)
            self._numbers += b"".join(group) + b"\n"

    def search(self, query: str) -> Sequence[int]:
        """Contacts, by name, where every word of `query` begins a word of the name, or that have a number with its
        digits (three or more) in it. All of them without a query."""
        if not query:
            return range(len(self._names))
        if query == self._last[0]:
            return self._last[1]
        words = sorted((f" {word}" for word in fold(query).split()), key=len, reverse=True)
        keys = self._keys
        found = [i for i, key in enumerate(keys) if words[0] in key] if words else []
        for word in words[1:]:
            found = [i for i in found if word in keys[i]]
        digits = normalize(query).lstrip("+")
        if len(local := digits.lstrip("0")) >= 3:       # 099 12 is in +374 99 12… too
            digits = local
        if len(digits) >= 3:
            numbers = [i for i, line in enumerate(self._lines) if digits in line]
            found = sorted({*found, *numbers}) if found else numbers
        self._last = query, found
        return found

    def item(self, index: int) -> dict:
        numbers = [{"label": _LABELS[line[0]], "number": line[1:]} for line in self._lines[index].split(None, MAX_SHOWN)[:MAX_SHOWN]]
        return {"id": f"{self.serial}-{index}", "name": self._names[index], "photo": index in self._photos, "numbers": numbers}

    def photo(self, contact_id: str) -> bytes:
        """The picture for the `id` of an item, empty when there is none or the list is another one by now."""
        serial, _, index = contact_id.partition("-")
        if serial != str(self.serial) or not index.isascii() or not index.isdigit() or len(index) > 6:
            return b""
        return self._photos.get(int(index), b"")

    def match(self, number: str) -> int | None:
        """Which contact has this number, or None: also when contacts with different names have it. Two cards with the
        same name (the same person in two accounts) count as one contact, and the one with a photo is taken."""
        wanted = normalize(number)
        at = self._alike.get(wanted[-MIN_NATIONAL:].encode()) if wanted else None
        if at is None:
            return None
        found: list[int] = []
        for _ in range(MAX_ALIKE):
            end = self._numbers.index(b"\n", at)
            if end == at:                             # the empty line: no more numbers that end like this one
                break
            alike, _, index = self._numbers[at:end].partition(b":")
            if same_number(wanted, alike.decode()):
                if found and self._names[int(index)].casefold() != self._names[found[0]].casefold():
                    return None
                found.append(int(index))
            at = end + 1
        return next((i for i in found if i in self._photos), found[0]) if found else None

    def find(self, number: str) -> Person | None:
        index = self.match(number)
        return None if index is None else Person(self._names[index], self._photos.get(index, b""))


# -------------------------------------------------------------------- vCard 2.1 and 3.0

_WANTED = {b"BEGIN", b"END", b"VERSION", b"FN", b"N", b"ORG", b"TEL", b"PHOTO", b"AGENT",
           b"X-IRMC-CALL-DATETIME"}
# What a TEL is, the more telling word first: a home fax is a fax.
_KINDS = ((b"FAX", "f"), (b"PAGER", "p"), (b"CELL", "c"), (b"HOME", "h"), (b"WORK", "w"), (b"MAIN", "m"))
_BASE64 = {b"ENCODING=B", b"ENCODING=BASE64", b"BASE64"}
_QUOTED = {b"ENCODING=QUOTED-PRINTABLE", b"QUOTED-PRINTABLE"}
# By name, because Python also has codecs that are slow on purpose-made input (punycode) or not character sets at all.
_CHARSETS = re.compile(r"utf-?(8|16|16le|16be)|us-ascii|iso-?8859-\d{1,2}|windows-125\d|cp125\d|koi8-[ru]|gb(2312|k|18030)|big5|"
                       r"shift[_-]jis|euc-(jp|kr)|iso-2022-jp")
_HEAD = re.compile(rb'(?:[^":]|"[^"]*")*')
_FIELD = re.compile(r"(?:[^\\;]|\\.)*", re.DOTALL)
_ESCAPE = re.compile(r"\\(.)", re.DOTALL)


class _Property:
    """One property while its lines come in: only as much of the value as is needed."""

    __slots__ = ("name", "params", "pieces", "size", "cap", "cut", "soft", "base64", "quoted")

    def __init__(self, line: bytes):
        head, colon, value = line.partition(b":")
        if b'"' in head:
            head = _HEAD.match(line, 0, HEAD_CAP).group()
            colon, value = line[len(head):len(head) + 1], line[len(head) + 1:]
        words = head.upper().split(b";") if colon == b":" and len(head) <= HEAD_CAP else [b""]
        self.name = words[0].rpartition(b".")[2].strip()              # item1.TEL
        self.params = [w.strip().replace(b'"', b"") for w in words[1:]]
        self.base64 = not _BASE64.isdisjoint(self.params)
        self.quoted = not _QUOTED.isdisjoint(self.params)
        self.cap = 0 if self.name not in _WANTED else PHOTO_CAP if self.name == b"PHOTO" else TEXT_CAP
        if self.name == b"PHOTO" and not self.base64:                 # a link to a picture, never followed
            self.cap = 0
        self.pieces: list[bytes] = []
        self.size, self.cut, self.soft = 0, False, False
        self.add(value)

    def add(self, piece: bytes) -> None:
        self.soft = piece.endswith(b"=")                              # also of a value that isn't kept
        room = self.cap - self.size
        if len(piece) > room:
            self.cut, piece = True, piece[:room]
        if piece:
            self.pieces.append(piece)
            self.size += len(piece)

    def continues(self, line: bytes, version: bytes) -> bool:
        """Take a line that belongs to this property, or say no."""
        if line[:1] in (b" ", b"\t"):
            self.add(line if version == b"2.1" else line[1:])         # 2.1 folds in front of a space of the text
        elif self.quoted and self.soft:
            self.add(b"\n" + line)                                    # a soft line break
        elif self.base64 and line and b":" not in line:               # some devices don't indent base64
            self.add(line)
        else:
            return False
        return True

    def words(self) -> set[bytes]:
        """CELL and PREF of ;TYPE=CELL,PREF and of ;CELL;PREF."""
        return {word for param in self.params for word in param.removeprefix(b"TYPE=").split(b",")}

    def raw(self) -> bytes:
        return b"".join(self.pieces)

    def text(self) -> str:
        """Decoded from bytes, with the escapes still in it."""
        value = self.raw()
        try:
            if self.quoted:
                value = binascii.a2b_qp(value)
            elif self.base64:
                value = binascii.a2b_base64(value)
        except ValueError:
            return ""
        charset = next((p[8:].decode("ascii", "replace").lower() for p in self.params if p.startswith(b"CHARSET=")), "")
        if _CHARSETS.fullmatch(charset):
            with contextlib.suppress(LookupError, UnicodeError):
                return value.decode(charset, "ignore" if self.cut else "strict")
        with contextlib.suppress(UnicodeError):
            return value.decode("utf-8", "ignore" if self.cut else "strict")
        return value.decode("cp1252", "ignore")

    def photo(self, budget: Budget) -> bytes:
        if self.cut or not self.size:
            return b""
        try:
            data = binascii.a2b_base64(self.raw())
        except ValueError:
            return b""
        return clean_picture(data, budget) if len(data) <= MAX_PHOTO else b""


def _unescape(text: str) -> str:
    return _ESCAPE.sub(lambda m: " " if m[1] in "nN" else m[1], text) if "\\" in text else text


def _fields(text: str) -> list[str]:
    """The parts of a value like N, split at every ; that isn't escaped."""
    out, pos = [], 0
    while pos <= len(text) and len(out) < 8:
        match = _FIELD.match(text, pos)
        out.append(_unescape(match.group()).strip())
        pos = match.end() + 1
    return out


def _lines(file: BinaryIO, stop: Callable[[], bool]) -> Iterator[tuple[bytes, bool]]:
    """Each line without its end, very long ones in pieces: (piece, it starts a line)."""
    left, starts = MAX_BYTES, True
    for count in range(MAX_LINES):
        if count % 64 == 0 and stop():
            raise Stopped
        raw = file.readline(min(READ, left)) if left else b""
        if not raw:
            return
        left -= len(raw)
        ended = raw.endswith(b"\n")
        yield raw.rstrip(b"\r\n") if ended else raw, starts
        starts = ended
    raise Broken


def _properties(file: BinaryIO, stop: Callable[[], bool]) -> Iterator[_Property]:
    current, version = None, b""
    for line, starts in _lines(file, stop):
        if not starts:
            if current:
                current.add(line)
            continue
        if current:
            if current.continues(line, version):
                continue
            if current.name == b"VERSION":
                version = current.raw().strip()
            yield current
        current = _Property(line) if line else None
    if current:
        yield current


@dataclass
class _Card:
    names: dict[bytes, str] = field(default_factory=dict)      # FN, N, ORG
    numbers: list[str] = field(default_factory=list)
    labels: str = ""           # a letter for each number
    called: str = ""           # when, in a list of calls
    missed: bool = False
    lines: int = 0             # TEL lines, the same number again included
    photo: bytes = b""
    budget: Budget | None = None       # for its photo; None: nobody wants one (a list of calls)

    def take(self, prop: _Property) -> None:
        if prop.name == b"PHOTO":
            if self.budget and not self.photo:
                self.photo = prop.photo(self.budget)
        elif prop.name == b"TEL":
            self.lines += 1
            if self.lines <= MAX_NUMBERS:
                number = normalize(_unescape(prop.text()))
                if number and number not in self.numbers:
                    self.numbers.append(number)
                    self.labels += next((letter for word, letter in _KINDS if word in prop.words()), "o")
        elif prop.name == b"X-IRMC-CALL-DATETIME":
            self.called, self.missed = prop.text(), b"MISSED" in prop.words()
        elif prop.name in (b"FN", b"N", b"ORG") and not self.names.get(prop.name):
            self.names[prop.name] = prop.text()

    def name(self) -> str:
        """FN, which 3.0 requires; else first and last name; else the company."""
        if name := clean_text(_unescape(self.names.get(b"FN", ""))):
            return name
        last, first, middle, *_ = _fields(self.names.get(b"N", "")) + ["", ""]
        return clean_text(" ".join(filter(None, (first, middle, last)))) or clean_text(_fields(self.names.get(b"ORG", ""))[0])


def _cards(file: BinaryIO, most: int, stop: Callable[[], bool], budget: Budget | None = None) -> Iterator[_Card]:
    """The first `most` cards, with photos when there is a `budget` for them. Broken when there is something, but no whole
    card in it."""
    card: _Card | None = None
    cards = depth = 0
    agent = content = whole = False
    for prop in _properties(file, stop):
        value = prop.raw().strip().upper() if prop.name in (b"BEGIN", b"END") else b""
        if value == b"VCARD" and prop.name == b"BEGIN":
            if card and agent:                    # 2.1: the card of somebody's assistant inside the card
                depth += 1
            else:                                 # also when the last card has no end
                if cards == most:
                    break
                cards += 1
                card, depth = _Card(budget=budget), 0
        elif value == b"VCARD" and depth:
            depth -= 1
        elif value == b"VCARD" and card:
            whole = True
            yield card
            card = None
        elif card and not depth:
            card.take(prop)
        content = True
        agent = prop.name == b"AGENT" and not prop.raw().strip()
    if content and not whole:
        raise Broken


def read_book(file: BinaryIO, stop: Callable[[], bool] = lambda: False) -> Book:
    """The contacts of a buffered file of vCards. `stop` ends the work early with Stopped. An empty file is an empty
    phonebook; Broken when there is no card in it at all."""
    book = Book()
    numbers = photos = 0
    for card in _cards(file, MAX_CONTACTS, stop, Budget(MAX_UNPACKED)):
        name = card.name()
        if not card.numbers or not (name or card.photo):
            continue
        photo = card.photo if photos + len(card.photo) <= MAX_PHOTOS else b""
        photos += len(photo)
        numbers += len(card.numbers)
        if numbers > MAX_ALL_NUMBERS:
            break
        book.add(name, card.numbers, photo, card.labels)
    book.arrange(stop)
    return book


# -------------------------------------------------------------------- recent calls

INCOMING, OUTGOING, MISSED = "incoming", "outgoing", "missed"
_WHEN = re.compile(r"(\d{4})-?(\d\d)-?(\d\d)T(\d\d):?(\d\d):?(\d\d)(?:\.\d+)?(Z|[+-]\d\d:?(?:\d\d)?)?", re.ASCII)


def call_time(text: str) -> int | None:
    """Unix time of 20261222T101500, with Z or +0400 behind it, or in local time without. None when it isn't one."""
    match = _WHEN.fullmatch(text.strip())
    if not match:
        return None
    *parts, zone = match.groups()
    try:
        when = datetime(*map(int, parts))
        if zone:
            sign, digits = (-1 if zone[0] == "-" else 1), re.sub(r"\D", "", zone).ljust(4, "0")
            when = when.replace(tzinfo=timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))))
        seconds = int(when.timestamp())
    except (ValueError, OverflowError, OSError):
        return None
    return seconds if seconds > 0 else None


@dataclass(frozen=True)
class RecentCall:
    kind: str
    number: str = ""
    name: str = field(default="", repr=False)
    time: int | None = None


class Recents:
    """Recent calls, newest first, as the items of the protocol. Their ids and photos are those of `book`, so a new book
    needs new Recents of the same `calls`."""

    def __init__(self, calls: list[RecentCall], book: Book | None = None, stop: Callable[[], bool] = lambda: False):
        self.serial = 0
        self.calls = sorted(calls, key=lambda c: -c.time if c.time is not None else 0)
        self._people: dict[str, dict] = {}
        for call in self.calls:
            if stop():
                raise Stopped
            if call.number not in self._people:
                index = book.match(call.number) if book and call.number else None
                self._people[call.number] = {"id": "", "name": "", "photo": False} if index is None else book.item(index)
        self.all = self._grouped(self.calls)
        self._people.clear()

    def _grouped(self, calls: list[RecentCall]) -> list[dict]:
        """Calls in a row with the same person, or the same number of nobody we know, and the same kind are one item."""
        items, last = [], None
        for call in calls:
            person = self._people[call.number]
            who = (person["id"] or call.number, call.kind)
            if who == last:
                items[-1]["count"] += 1
            else:
                items.append({"id": person["id"], "name": call.name or person["name"], "photo": person["photo"],
                              "number": call.number, "kind": call.kind, "time": call.time, "count": 1})
            last = who
        return items

    def same_as(self, other: Recents) -> bool:
        return (self.calls, self.all) == (other.calls, other.all)


def read_calls(files: dict[str, BinaryIO], book: Book | None, stop: Callable[[], bool] = lambda: False) -> Recents:
    """The calls in the lists `ich`, `och` and `mch`, whichever are there. A file that is no list of calls is left out.
    A missed call that is in `ich` too counts once."""
    calls: list[RecentCall] = []
    missed: Counter[tuple] = Counter()
    for listing, kind in (("mch", MISSED), ("ich", INCOMING), ("och", OUTGOING)):
        with contextlib.suppress(Broken):
            for card in _cards(files[listing], MAX_CALLS, stop) if listing in files else ():
                if stop():
                    raise Stopped
                number, name, time = card.numbers[0] if card.numbers else "", card.name(), call_time(card.called)
                if listing == "mch":
                    missed[number, time] += 1
                elif listing == "ich" and missed[number, time] > 0:
                    missed[number, time] -= 1
                    continue
                if number and normalize(name) and same_number(normalize(name), number):
                    name = ""                     # some phones put the number there
                calls.append(RecentCall(MISSED if card.missed and listing == "ich" else kind, number, name, time))
    return Recents(calls, book, stop)
