"""Small JPEG and PNG files for the contact photos of phone calls, whole ones and hostile ones, byte by byte."""
from __future__ import annotations

import struct
import zlib

ONE_CODE = b"\1" + bytes(15) + b"\0"      # a Huffman table with one code: the bit 0 is the value 0


def segment(marker: int, body: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


JFIF = segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0")
TABLES = segment(0xDB, b"\0" + b"\1" * 64) + segment(0xC4, b"\0" + ONE_CODE) + segment(0xC4, b"\x10" + ONE_CODE)


def frame(width: int, height: int, marker: int = 0xC0, bits: int = 8, colours: int = 3) -> bytes:
    return segment(marker, struct.pack(">BHHB", bits, height, width, colours) + b"".join(bytes([i + 1, 0x11, 0]) for i in range(colours)))


def scan(colours=(1, 2, 3), first: int = 0, last: int = 63) -> bytes:
    return segment(0xDA, bytes([len(colours)]) + b"".join(bytes([c, 0]) for c in colours) + bytes([first, last, 0]))


def jpeg(width: int = 200, height: int = 200, size: int = 3000) -> bytes:
    """A grey baseline JPEG of `size` bytes (what the picture doesn't need is behind its last block)."""
    return (b"\xff\xd8" + JFIF + TABLES + frame(width, height) + scan()).ljust(size - 2, b"\0") + b"\xff\xd9"


def progressive(scans: int, side: int = 64) -> bytes:
    """Scans without any data: a decoder goes through every block again for each of these 10 bytes."""
    return (b"\xff\xd8" + TABLES + frame(side, side, 0xC2) + scan(last=0) + bytes(side * side // 64)
            + b"".join(scan((i % 3 + 1,), 1 + i % 63, 1 + i % 63) for i in range(scans - 1)) + b"\xff\xd9")


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width: int = 200, height: int = 200, extra: bytes = b"", behind: int = 0, tail: bytes = b"") -> bytes:
    """A black one. `extra`: chunks in front of the picture; `behind`: packed bytes that no row needs; `tail`: after it."""
    rows = zlib.compress(bytes((width * 3 + 1) * height + behind))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + extra
            + chunk(b"IDAT", rows) + chunk(b"IEND", b"") + tail)
