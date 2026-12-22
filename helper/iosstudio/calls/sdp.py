"""Asks a phone on which RFCOMM channel its phonebook service (PBAP) listens: `await channel(address)`.

obexd would find the service itself, but then it takes the way over L2CAP that iPhones offer as well, and there obexd 5.88
crashes when the phone closes the connection together with its last answer (docs/calls-protocol.md, "obexd's crash").
With a channel in CreateSession it goes over RFCOMM, whose code doesn't have the mistake.

One request of the Service Discovery Protocol (Bluetooth Core, Volume 3, Part B) over a socket any user may open. The
answer comes from the phone, so nothing in it is believed: every length is checked, and size and depth have limits.
"""
from __future__ import annotations

import asyncio
import socket
from typing import Iterator

PSM = 1
TIMEOUT = 10.0
PBAP_SERVER, RFCOMM = 0x112F, 0x0003
PROTOCOLS = 0x0004                          # the attribute that says how to reach a service
SEARCH, ANSWER = 0x06, 0x07                 # ServiceSearchAttributeRequest, -Response
MAX_PART, MAX_ANSWER, MAX_PARTS, MAX_DEPTH = 0x0400, 16384, 64, 8
# A UUID that Bluetooth gave a short number is this one with the number in front.
_BASE = bytes.fromhex("00001000800000805f9b34fb")


class Broken(Exception):
    """Not an answer of SDP."""


async def channel(address: str) -> int:
    """0 when the phone has no such service. OSError, TimeoutError or Broken when it can't be asked."""
    async with asyncio.timeout(TIMEOUT):
        with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP) as sock:
            sock.setblocking(False)
            await asyncio.get_running_loop().sock_connect(sock, (address, PSM))
            return await ask(sock)


async def ask(sock: socket.socket) -> int:
    loop = asyncio.get_running_loop()
    data, more = b"", b"\0"
    for turn in range(1, MAX_PARTS + 1):
        await loop.sock_sendall(sock, request(turn, more))
        part, more = answer(await loop.sock_recv(sock, 0xFFFF), turn)
        data += part
        if len(data) > MAX_ANSWER:
            break
        if more == b"\0":
            return rfcomm(data)
    raise Broken


def request(turn: int, more: bytes) -> bytes:
    body = (bytes((0x35, 3, 0x19)) + PBAP_SERVER.to_bytes(2) + MAX_PART.to_bytes(2)
            + bytes((0x35, 3, 0x09)) + PROTOCOLS.to_bytes(2) + more)
    return bytes((SEARCH,)) + turn.to_bytes(2) + len(body).to_bytes(2) + body


def answer(packet: bytes, turn: int) -> tuple[bytes, bytes]:
    """The part of the answer, and what the next request has to bring for the rest (a zero byte: it was all)."""
    if (len(packet) < 8 or packet[0] != ANSWER or int.from_bytes(packet[1:3]) != turn
            or int.from_bytes(packet[3:5]) != len(packet) - 5):
        raise Broken
    size = int.from_bytes(packet[5:7])
    part, more = packet[7:7 + size], packet[7 + size:]
    if len(part) != size or not more or more[0] > 16 or len(more) != 1 + more[0]:
        raise Broken
    return part, more


def rfcomm(data: bytes) -> int:
    """The channel in a list of services: each a list of attribute numbers and values, the value here a list of protocols,
    each a list of its UUID and what belongs to it. For RFCOMM that is the channel."""
    for service in lists(elements(data)):
        for attributes in lists(service):
            for number, protocols in zip(attributes[::2], attributes[1::2]):
                if number != PROTOCOLS:
                    continue
                for protocol in lists(protocols):
                    if len(protocol) > 1 and protocol[0] == RFCOMM and isinstance(protocol[1], int) and 0 < protocol[1] < 31:
                        return protocol[1]
    return 0


def lists(value: object) -> Iterator[list]:
    return (item for item in value if isinstance(item, list)) if isinstance(value, list) else iter(())


def elements(data: bytes, depth: int = 0) -> list:
    """SDP's data elements: numbers and short UUIDs as int, lists as list, the rest as bytes."""
    if depth > MAX_DEPTH:
        raise Broken
    found, at = [], 0
    while at < len(data):
        kind, size = data[at] >> 3, data[at] & 7
        at += 1
        if size > 4:                                # the length itself comes first, in 1, 2 or 4 bytes
            width = 1 << (size - 5)
            length = int.from_bytes(data[at:at + width])
            at += width
        else:
            length = 1 << size if kind else 0
        value = data[at:at + length]
        if len(value) != length or at > len(data):
            raise Broken
        at += length
        if kind in (6, 7):
            found.append(elements(value, depth + 1))
        elif kind == 1:
            found.append(int.from_bytes(value))
        elif kind == 3:
            found.append(int.from_bytes(value[:4]) if length < 16 or value[4:] == _BASE else value)
        else:
            found.append(value)
    return found
