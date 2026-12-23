"""Finding the phone's phonebook service (helper/iosstudio/calls/sdp.py): answers as an iPhone gives them, broken ones and
hostile ones, over a local socket. Nothing here touches Bluetooth."""
from __future__ import annotations

import asyncio
import random
import socket
import time
from types import SimpleNamespace

import pytest

from iosstudio.calls import sdp


def des(*items: bytes) -> bytes:
    body = b"".join(items)
    return (bytes((0x35, len(body))) if len(body) < 256 else b"\x36" + len(body).to_bytes(2)) + body


L2CAP, RFCOMM, OBEX = b"\x19\x01\x00", b"\x19\x00\x03", b"\x19\x00\x08"


def services(channel: bytes = b"\x08\x0d", rfcomm: bytes = RFCOMM) -> bytes:
    return des(des(b"\x09\x00\x04", des(des(L2CAP), des(rfcomm, channel), des(OBEX))))


def packet(data: bytes, turn: int = 1, more: bytes = b"\0", kind: int = sdp.ANSWER, size: int | None = None) -> bytes:
    body = (len(data) if size is None else size).to_bytes(2) + data + more
    return bytes((kind,)) + turn.to_bytes(2) + len(body).to_bytes(2) + body


def ask(*answers: bytes | None) -> tuple[int, list[bytes]]:
    """What ask() finds with a phone that gives these answers, one per request (None: it hangs up), and the requests."""
    async def main():
        ours, phone = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        requests = []

        async def answering():
            for given in answers:
                requests.append(await loop.sock_recv(phone, 4096))
                if given is None:
                    return phone.close()
                await loop.sock_sendall(phone, given)
        with ours, phone:
            ours.setblocking(False)
            phone.setblocking(False)
            loop = asyncio.get_running_loop()
            other = asyncio.ensure_future(answering())
            try:
                async with asyncio.timeout(5):
                    return await sdp.ask(ours), requests
            finally:
                other.cancel()
    return asyncio.run(main())


def test_the_channel():
    found, requests = ask(packet(services()))
    assert found == 13
    # ServiceSearchAttributeRequest for UUID 0x112F, attribute 4, no continuation
    assert requests == [bytes.fromhex("06 0001 000d 35 03 19 112f 0400 35 03 09 0004 00")]


@pytest.mark.parametrize("data, channel", [
    (services(rfcomm=b"\x1a\x00\x00\x00\x03"), 13),
    (services(rfcomm=b"\x1c\x00\x00\x00\x03" + bytes.fromhex("00001000800000805f9b34fb")), 13),
    (services(rfcomm=b"\x1c" + b"\x00" * 16), 0),
    (b"\x35\x00", 0), (b"", 0),                                       # no such service
    (des(des(b"\x09\x00\x04", des(des(L2CAP, b"\x09\x10\x05"), des(OBEX)))), 0),      # only over L2CAP
    (des(des(b"\x09\x00\x05", des(des(RFCOMM, b"\x08\x0d")))), 0),     # another attribute
    (services(b"\x08\x00"), 0), (services(b"\x08\x1f"), 0), (services(b"\x08\xff"), 0), (services(b""), 0),
    (services(b"\x25\x01\x0d"), 0), (services(des(b"\x08\x0d")), 0),
    (des(des(b"\x09\x00\x04")), 0), (b"\x08\x01", 0), (des(b"\x08\x01"), 0), (des(des(b"\x09\x00\x04", b"\x08\x0d")), 0),
])
def test_what_else_a_phone_can_offer(data, channel):
    assert ask(packet(data))[0] == channel


def test_an_answer_in_parts():
    data = services()
    found, requests = ask(packet(data[:5], more=b"\x02ab"), packet(data[5:9], 2, b"\x10" + b"c" * 16), packet(data[9:], 3))
    assert found == 13
    assert [r[-3:] for r in requests[1:2]] == [b"\x02ab"] and requests[2].endswith(b"\x10" + b"c" * 16)
    assert [int.from_bytes(r[1:3]) for r in requests] == [1, 2, 3]


@pytest.mark.parametrize("given", [
    b"", b"\x07", packet(services())[:-1], packet(services()) + b"\0",       # its length isn't what it says
    packet(services(), turn=2), packet(services(), kind=1),                   # not the answer to this question
    packet(services(), size=0xFFFF), packet(services(), size=3), packet(b"", more=b""),
    packet(services(), more=b"\x11" + b"x" * 17), packet(services(), more=b"\x04ab"),
    packet(b"\x35\x05\x08"), packet(b"\x36\x00"), packet(b"\x37\xff\xff\xff\xff\x00"), packet(b"\x1c\x00"),
    packet(b"\x35\x02" * 100), packet(b"".join(b"\x35" + bytes((200 - 2 * i,)) for i in range(100))),     # lists in lists
    None])
def test_not_an_answer(given):
    with pytest.raises((sdp.Broken, OSError)):
        ask(given)


def test_the_phone_goes_in_between():
    with pytest.raises((sdp.Broken, OSError)):
        ask(packet(services()[:5], more=b"\x01a"), None)


def test_a_phone_that_never_comes_to_an_end():
    parts = [packet(b"\x00" * 10, turn, b"\x01a") for turn in range(1, sdp.MAX_PARTS + 50)]
    with pytest.raises(sdp.Broken):
        ask(*parts)
    parts = [packet(b"\x00" * 9000, turn, b"\x01a") for turn in range(1, 10)]
    with pytest.raises(sdp.Broken):
        ask(*parts)


def test_random_answers():
    """Only Broken, a channel or 0, and quickly."""
    rng = random.Random(7)
    good = services()
    start = time.process_time()
    for _ in range(20_000):
        data = bytearray(good * rng.randint(1, 3))
        for _ in range(rng.randint(1, 6)):
            data[rng.randrange(len(data))] = rng.choice((0x35, 0x36, 0x37, 0x09, 0x19, rng.randrange(256)))
        try:
            assert 0 <= sdp.rfcomm(bytes(data[:rng.randint(1, len(data))])) < 31
        except sdp.Broken:
            pass
    big = b"\x35\x00" * (sdp.MAX_ANSWER // 2)
    assert sdp.rfcomm(big) == 0
    assert time.process_time() - start < 20


class Silent:
    """A Bluetooth socket to a phone that never answers."""

    def __init__(self):
        self.sock, self.other = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.closed = False

    def __enter__(self):
        return self.sock

    def __exit__(self, *_):
        self.sock.close()
        self.other.close()
        self.closed = True


@pytest.mark.parametrize("connects", [True, False])
def test_a_phone_that_says_nothing(monkeypatch, connects):
    silent, kinds, asked = Silent(), [], []
    monkeypatch.setattr(sdp, "socket", SimpleNamespace(        # also for a Python that was built without Bluetooth
        AF_BLUETOOTH="bluetooth", SOCK_SEQPACKET="packets", BTPROTO_L2CAP="l2cap", socket=lambda *k: kinds.append(k) or silent))
    monkeypatch.setattr(sdp, "TIMEOUT", 0.1)

    async def main():
        async def connect(_sock, address):
            asked.append(address)
            if not connects:
                await asyncio.sleep(60)
        monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", connect, raising=False)
        await sdp.channel("AA:BB:CC:DD:EE:FF")
    with pytest.raises(TimeoutError):
        asyncio.run(main())
    assert kinds == [("bluetooth", "packets", "l2cap")] and asked == [("AA:BB:CC:DD:EE:FF", 1)] and silent.closed
