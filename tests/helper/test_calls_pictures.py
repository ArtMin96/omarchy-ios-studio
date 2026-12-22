"""Contact photos of phone calls: only what draws the picture is kept, and nothing that costs a decoder much more than its
size (clean_picture in helper/iosstudio/calls/contacts.py)."""
from __future__ import annotations

import io
import random
import time
import zlib

import pytest

from iosstudio.calls import contacts
from iosstudio.calls.contacts import MAX_PARTS, MAX_SCANS, MAX_SIDE, clean_picture
from support.pictures import JFIF, TABLES, chunk, frame, jpeg, png, progressive, scan, segment

BOMB = zlib.compress(b"k" * 8_000_000, 9)            # 8 KB


@pytest.mark.parametrize("data", [
    jpeg(), jpeg(MAX_SIDE, MAX_SIDE), jpeg(1, 1), progressive(1), progressive(MAX_SCANS), png(), png(MAX_SIDE, 1), png(1, MAX_SIDE),
    b"\xff\xd8" + segment(0xEE, b"Adobe\0\x64\0\0\0\0\1") + TABLES + frame(9, 9, colours=1) + scan((1,)) + b"\0\xff\0\xff\xd0\0\xff\xd9",
], ids=lambda data: str(len(data)))
def test_kept_as_it_is(data):
    assert clean_picture(data) == data


@pytest.mark.parametrize("data", [
    jpeg(MAX_SIDE + 1, 10), jpeg(10, MAX_SIDE + 1), jpeg(0, 10), jpeg(10, 0), png(MAX_SIDE + 1, 1), png(1, MAX_SIDE + 1), png(0, 1),
    png()[:30], png()[:-1], jpeg()[:60], b"", b"\xff\xd8\xff", b"\xff" * 5000, b"\xff\xd8\xff\xe0\0\0" * 100, b"GIF89a" + bytes(50), b"<svg/>",
    b"\xff\xd8" + scan() + bytes(50), b"\xff\xd8" + TABLES + frame(9, 9) + b"\xff\xd9",                  # no size, no scan
    b"\xff\xd8" + frame(9, 9) + frame(9, 9) + scan() + b"\0\xff\xd9",
    *(b"\xff\xd8" + frame(9, 9, marker) + scan() + b"\0\xff\xd9" for marker in (0xC3, 0xC5, 0xC9, 0xCA)),  # lossless, arithmetic, …
    b"\xff\xd8" + frame(9, 9, bits=12) + scan() + b"\0\xff\xd9", b"\xff\xd8" + frame(9, 9, colours=4) + scan() + b"\0\xff\xd9",
    progressive(MAX_SCANS + 1), progressive(11_406, 4096),
    b"\xff\xd8" + b"\xff\xfe\0\2" * MAX_PARTS + jpeg()[2:], b"\xff\xd8" + TABLES * MAX_PARTS + jpeg()[2:],
    png(extra=chunk(b"tEXt", b"k\0v") * MAX_PARTS), png(extra=chunk(b"ABCD", b"")), png(behind=100_000_000), png().replace(b"IDAT", b"IDAt"),
], ids=lambda data: f"{data[:12].hex()}-{len(data)}")
def test_refused(data):
    assert clean_picture(data) == b""


@pytest.mark.parametrize("data, clean", [
    (png(extra=chunk(b"zTXt", b"k\0\0" + BOMB) * 60), png()),                     # half a second of unpacking in 0.5 MB
    (png(extra=chunk(b"iCCP", b"k\0\0" + BOMB) + chunk(b"tRNS", bytes(6))), png(extra=chunk(b"tRNS", bytes(6)))),
    (png(tail=bytes(5000)), png()), (jpeg() + bytes(5000), jpeg()),
    (b"\xff\xd8" + segment(0xE1, b"Exif\0\0" + jpeg()) + segment(0xE2, b"ICC_PROFILE\0" + bytes(9000)) + jpeg()[2:], jpeg()),
    (b"\xff\xd8" + segment(0xE0, b"JFIF\0" + bytes(500)) + jpeg()[2:], jpeg()), (jpeg().replace(JFIF, JFIF * 3), jpeg().replace(JFIF, JFIF * 3)),
    (b"\xff\xd8" + b"\xff" * 600 + jpeg()[2:], jpeg()), (jpeg()[:-2], jpeg()), (progressive(3)[:-12], progressive(2)),
], ids=range(10))
def test_only_the_picture_is_kept(data, clean):
    assert clean_picture(data) == clean and clean_picture(clean) == clean


def test_real_pictures_look_the_same():
    Image = pytest.importorskip("PIL.Image")
    noise = Image.effect_noise((96, 64), 80)
    photo = Image.merge("RGB", (noise, noise.rotate(180), noise.point(lambda v: 255 - v)))
    exif = Image.Exif()
    exif[0x010E] = "where it was taken"
    kinds = [(photo, "JPEG", {"quality": q, "progressive": p, "optimize": p, "subsampling": s, "exif": exif, "icc_profile": bytes(4000)})
             for q in (30, 95) for p in (False, True) for s in (0, 2)]
    kinds += [(noise, "JPEG", {"progressive": True}), (photo, "JPEG", {"restart_marker_blocks": 1}), (photo, "PNG", {"icc_profile": bytes(4000)}),
              (photo.convert("P"), "PNG", {"transparency": 3}), (photo.convert("RGBA"), "PNG", {}), (noise.convert("1"), "PNG", {}),
              (noise.convert("I;16"), "PNG", {})]
    for picture, kind, how in kinds:
        out = io.BytesIO()
        picture.save(out, kind, **how)
        clean = clean_picture(out.getvalue())
        assert clean and b"where it was" not in clean and b"ICC" not in clean and b"iCCP" not in clean
        before, after = (Image.open(io.BytesIO(data)) for data in (out.getvalue(), clean))
        assert (before.mode, before.size, before.convert("RGBA").tobytes()) == (after.mode, after.size, after.convert("RGBA").tobytes())


def test_checking_is_quick_whatever_comes():
    rng = random.Random(20261223)
    room = contacts.MAX_PHOTO
    head = b"\xff\xd8" + TABLES + frame(64, 64) + scan()
    hostile = [b"\xff\xd8" + b"\xff" * room, head + b"\xff" * room, head + b"\xff\0" * (room // 2), head + b"\xff\xd0" * (room // 2),
               head + rng.randbytes(room), b"\xff\xd8" + b"\xff\xfe\0\2" * (room // 4), png(behind=200_000_000),
               png(extra=chunk(b"IDAT", b"") * (room // 12))]
    for data in hostile:
        start = time.process_time()
        clean_picture(data)
        assert time.process_time() - start < 0.5              # under 30 ms here
    for _ in range(3000):
        data = bytearray(rng.choice([jpeg(), progressive(4), png(extra=chunk(b"tEXt", b"k\0v"))]))
        for _ in range(rng.randint(1, 5)):
            data[rng.randrange(len(data))] = rng.choice([0, 0xFF, 0xDA, 0xD9, rng.randrange(256)])
        clean = clean_picture(bytes(data))
        assert not clean or clean_picture(clean) == clean
