"""A client's command: checked against the calls as they are now, then sent to the iPhone.

PipeWire turns each request into one AT command, and some of those act on "the other call" instead of the one named
(AT+CHLD=1 ends the active call and *answers* a waiting one). `hangup` and `swap` refuse the combinations where the
iPhone would answer or drop a call nobody asked about.
"""
from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

from iosstudio.calls import protocol
from iosstudio.calls.model import COMPUTER, IPHONE, RINGING, Call, Phone, State
from iosstudio.calls.protocol import Refused
from iosstudio.calls.tasks import Tasks

# The command, the reply so far and the client; what goes next to `ok`. Raises Refused.
Handler = Callable[[dict, dict, Any], Awaitable[dict]]

GONE = "The call has already ended."
CHANGED = "The call changed in the meantime. Try again."
FIRST_THE_OTHER = "Another call is waiting. Answer or decline that one first."


class Backend(Protocol):
    """The iPhone, over D-Bus (telephony.py) or made up (demo.py). Every method raises Refused."""

    async def answer(self, call: Call) -> None: ...
    async def hangup(self, call: Call) -> None: ...
    async def hold_and_answer(self, phone: Phone) -> None: ...
    async def swap(self, phone: Phone) -> None: ...
    async def tone(self, phone: Phone, tone: str) -> None: ...
    async def dial(self, phone: Phone, number: str) -> None: ...
    async def connect(self) -> None: ...


@dataclass
class Dial:
    """A call the iPhone was asked for. It stays in Phone.dial until State sees the call, the iPhone refuses, or the
    iPhone goes. `until` only ends the wait for a call that never shows up: the iPhone took the number and then nothing."""
    number: str
    until: float = math.inf
    answer: asyncio.Task = field(init=False, repr=False)


class Commands:
    def __init__(self, state: State, backend: Backend, mute: Callable[[bool], Awaitable[None]],
                 sound: Callable[[str], Awaitable[None]], others: dict[str, Handler]):
        """`others`: commands that never reach the iPhone, from Lists and Popup."""
        self.state = state
        self.backend = backend
        self._mute, self._sound, self._others = mute, sound, others
        self.tasks = Tasks()
        self._running: dict[tuple, asyncio.Task] = {}
        self._sent: dict[tuple, tuple[str, float]] = {}   # accepted by the iPhone, not visible in the state yet
        self._tones = asyncio.Lock()
        self._handlers = {"answer": self.answer, "hangup": self.hangup, "swap": self.swap, "tones": self.tones,
                          "mute": self.mute, "sound": self.sound, "dial": self.dial, "connect": self.connect}
        self._connecting: asyncio.Task | None = None

    async def run(self, msg: dict, client: Any = None) -> dict:
        """The reply to one command line. `client` stands for whoever sent it."""
        reply: dict[str, Any] = {"id": protocol.message_id(msg)}
        try:
            if reply["id"] is None:
                raise Refused("bad-args", f"A command needs an id: a number, or at most {protocol.MAX_ID} characters.")
            if isinstance(msg.get("cmd"), str) and msg["cmd"] in self._others:
                return {**reply, "ok": True, **await self._others[msg["cmd"]](msg, reply, client)}
            handler = self._handlers.get(msg.get("cmd")) if isinstance(msg.get("cmd"), str) else None
            if handler is None:
                raise Refused("bad-args", "iOS Studio doesn't know this command.")
            await handler(msg)
        except Refused as exc:
            return {**reply, "ok": False, "error": {"code": exc.code, "message": exc.message}}
        return {**reply, "ok": True}

    # ---------------------------------------------------------------- what a command is about

    def _call(self, msg: dict) -> Call:
        call_id = msg.get("call")
        if not isinstance(call_id, str):
            raise Refused("bad-args", "Which call is missing.")
        call = self.state.call(call_id)
        if call is None:
            raise Refused("call-gone", GONE)
        return call

    def _phone(self, msg: dict) -> Phone:
        phone_id = msg.get("phone")
        if not isinstance(phone_id, str):
            raise Refused("bad-args", "Which iPhone is missing.")
        phone = self.state.phone(phone_id)
        if phone is None:
            raise Refused("no-phone", "Your iPhone isn't connected over Bluetooth any more.")
        return phone

    async def _once(self, key: tuple, seen: str, send: Callable[[], Awaitable[None]]) -> None:
        """Send it once. A second click while the first is on its way shares its result, and one that comes before the
        iPhone reported the change does nothing: a repeated AT+CHUP would hit the next call."""
        task = self._running.get(key)
        if task is None:
            sent = self._sent.get(key)
            if sent and sent[0] == seen and time.monotonic() < sent[1]:
                return
            task = self._running[key] = self.tasks.start(send(), lambda t: self._finished(key, seen, t), waited=True)
        await asyncio.shield(task)

    def _finished(self, key: tuple, seen: str, task: asyncio.Task) -> None:
        self._running.pop(key, None)
        now = time.monotonic()
        self._sent = {k: v for k, v in self._sent.items() if v[1] > now}
        if not task.cancelled() and task.exception() is None:
            self._sent[key] = (seen, now + protocol.PHONE_TIMEOUT)

    # ---------------------------------------------------------------- commands

    async def answer(self, msg: dict) -> None:
        call = self._call(msg)
        others = {c.state for c in self.state.calls_of(call.phone) if c is not call}
        if call.state == "incoming":
            send = lambda: self.backend.answer(call)
        elif call.state == "waiting" and "active" in others:
            send = lambda: self.backend.hold_and_answer(call.phone)
        elif call.state == "waiting" and "held" in others:   # AT+CHLD=2 takes the waiting call before the held one
            send = lambda: self.backend.swap(call.phone)
        else:
            raise Refused("call-changed", CHANGED)
        await self._once(("answer", call.id), call.state, send)

    async def hangup(self, msg: dict) -> None:
        call = self._call(msg)
        others = {c.state for c in self.state.calls_of(call.phone) if c is not call}
        ringing = bool(others & set(RINGING))
        if call.state == "held" and ringing:              # AT+CHLD=0 would decline the waiting call instead
            raise Refused("call-changed", FIRST_THE_OTHER)
        if call.state == "incoming" and "held" in others:   # AT+CHLD=1 would answer it
            raise Refused("call-changed", "You have a call on hold. Decline this one on your iPhone.")
        if call.state in ("active", "dialing", "alerting") and "held" in others and ringing:   # the same
            raise Refused("call-changed", FIRST_THE_OTHER)
        await self._once(("hangup", call.id), call.state, lambda: self.backend.hangup(call))

    async def swap(self, msg: dict) -> None:
        phone = self._phone(msg)
        states = sorted(c.state for c in self.state.calls_of(phone))
        if not states:
            raise Refused("call-gone", GONE)
        if set(states) & set(RINGING):                    # AT+CHLD=2 would answer it
            raise Refused("call-changed", FIRST_THE_OTHER)
        if "held" not in states:
            raise Refused("call-changed", "There's no call on hold. A single call can only be put on hold on your iPhone.")
        ids = tuple(sorted(f"{c.id}={c.state}" for c in self.state.calls_of(phone)))
        await self._once(("swap", phone.id), " ".join(ids), lambda: self.backend.swap(phone))

    async def tones(self, msg: dict) -> None:
        wanted = protocol.tones(msg.get("tones"))
        phone = self._phone(msg)
        if wanted is None:
            raise Refused("bad-args", "Keypad tones can only be digits, * and #.")
        call = next((c for c in self.state.calls_of(phone) if c.state == "active"), None)
        if call is None:
            raise Refused("call-changed" if self.state.calls_of(phone) else "call-gone",
                          "Keypad tones only work in an active call.")
        async with self._tones:       # AT+VTS takes one tone; two quick commands keep their order
            for tone in wanted:
                if self.state.call(call.id) is not call:
                    raise Refused("call-gone", GONE)
                if call.state != "active":
                    raise Refused("call-changed", CHANGED)
                await self.backend.tone(phone, tone)

    async def dial(self, msg: dict) -> None:
        number = protocol.dial_number(msg.get("number"))
        phone = self._phone(msg)
        if number is None:
            raise Refused("bad-args", "That isn't a phone number.")
        states = {c.state for c in self.state.calls_of(phone)}
        if states & set(RINGING):
            raise Refused("call-changed", "Your iPhone is ringing. Answer or decline that call first.")
        asked = phone.dial if phone.dial and time.monotonic() < phone.dial.until else None
        if states & {"dialing", "alerting"} or (asked and asked.number != number):
            raise Refused("call-changed", "Your iPhone is already calling someone.")
        if {"active", "held"} <= states:
            raise Refused("call-changed", "You already have two calls. End one of them first.")
        if asked is None:
            asked = phone.dial = Dial(number)
            asked.answer = self.tasks.start(self.backend.dial(phone, number), lambda task: self._dialed(phone, asked, task),
                                            waited=True)
        await asyncio.shield(asked.answer)            # a double click shares the answer

    def _dialed(self, phone: Phone, asked: Dial, task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception() is None:
            asked.until = time.monotonic() + protocol.PHONE_TIMEOUT
        elif phone.dial is asked:
            phone.dial = None

    async def connect(self, _msg: dict) -> None:
        if self.state.phones:
            return
        if self._connecting is None or self._connecting.done():
            self._connecting = self.tasks.start(self.backend.connect(), waited=True)
        await asyncio.shield(self._connecting)        # a double click shares the answer

    async def mute(self, msg: dict) -> None:
        if not isinstance(msg.get("on"), bool):
            raise Refused("bad-args", "On or off is missing.")
        if msg["on"] and not self.state.calls:
            raise Refused("call-gone", GONE)
        await self._mute(msg["on"])

    async def sound(self, msg: dict) -> None:
        if msg.get("where") not in (COMPUTER, IPHONE):
            raise Refused("bad-args", "Where the sound goes is missing.")
        await self._sound(msg["where"])
