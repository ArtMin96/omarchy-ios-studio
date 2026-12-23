"""Phones and calls as they are right now. Pure state: no I/O, no clock of its own but `now`.

PipeWire names its objects .../ag1 and .../ag1/call1 and uses the same path again for the next phone or call. Clients
get ids that are never used twice, so a click meant for a call that ended can't reach the one that took its place.
"""
from __future__ import annotations

import itertools
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from iosstudio.calls.protocol import MAX_CALLS, MAX_PHONES, clean_text
from iosstudio.calls.sound import COMPUTER, IPHONE  # noqa: F401  (IPHONE: the listener and its commands take both from here)

STATES = ("incoming", "waiting", "dialing", "alerting", "active", "held")
RINGING = ("incoming", "waiting")
READY, NO_TELEPHONY, NO_BLUETOOTH = "ready", "no-telephony", "no-bluetooth"


@dataclass
class Phone:
    path: str
    id: str
    address: str = ""
    name: str = ""
    audio: bool = False       # the call's sound is on this computer right now (the SCO link is up)
    switching: bool = False   # it is on its way here, or was a moment ago; only means something while there is a call
    reject_sco: bool = False  # PipeWire refuses the call's sound, so it stays on the iPhone
    listed: bool | None = None  # its calls were asked for: None = no answer yet, False = that failed
    dial: Any = None          # what it was asked to call (commands.Dial), until that call shows up

    def public(self, in_call: bool) -> dict:
        return {"id": self.id, "name": self.name, "audio": self.audio, "switching": self.switching and in_call and not self.audio}


@dataclass
class Call:
    path: str
    id: str
    phone: Phone
    state: str = ""
    number: str = ""
    withheld: bool = False
    network_name: str = ""
    contact_name: str = ""    # from the iPhone's contacts (State.set_contact): it wins over the network's
    photo: str = ""           # path of the contact's picture
    since: float | None = None

    @property
    def name(self) -> str:
        return self.contact_name or self.network_name

    def public(self) -> dict:
        return {"id": self.id, "phone": self.phone.id, "state": self.state, "number": self.number,
                "withheld": self.withheld, "name": self.name, "photo": self.photo, "since": self.since}

    def update(self, props: dict[str, Any], now: float | None) -> bool:
        """Take over the properties PipeWire sent. `now`: the time, or None when we only learned of the call late (the
        listener started in the middle of it), so nobody knows when it was answered."""
        before = (self.state, self.number, self.withheld, self.name)
        state = props.get("State")
        if state in STATES and state != self.state:
            if state == "active" and self.state not in ("active", "held") and self.since is None and now is not None:
                self.since = round(now, 3)
            self.state = state
        if "LineIdentification" in props:
            number = clean_text(props["LineIdentification"])
            self.withheld = number.lower() == "withheld"
            self.number = "" if self.withheld else number
        if "Name" in props:
            self.network_name = clean_text(props["Name"])
        return before != (self.state, self.number, self.withheld, self.name)


def _start() -> int:
    """Where ids start. Random, so a client that kept an id from before the listener restarted can't hit a call."""
    return secrets.randbelow(900_000) + 100_000


@dataclass
class State:
    service: str = NO_TELEPHONY
    sound: str = COMPUTER
    muted: bool = False
    computer: str = ""        # this computer's Bluetooth name
    iphone: str = "none"      # how far the connection is: bluetooth.py
    iphone_name: str = ""
    connecting: bool = False  # the listener connects that iPhone for calls right now, or is about to: telephony.py
    contacts: str = "off"
    book: int = 0             # goes up when the contacts or the recent calls changed
    phones: dict[str, Phone] = field(default_factory=dict)   # by D-Bus path
    calls: dict[str, Call] = field(default_factory=dict)     # by D-Bus path, oldest first
    source: str = ""          # who the calls are from: the telephony service's name on the bus
    times: dict[tuple[str, str], float] = field(default_factory=dict)    # (source, path): since, from times.py
    now: Callable[[], float] = time.time
    _phone_ids: itertools.count = field(default_factory=lambda: itertools.count(_start()))
    _call_ids: itertools.count = field(default_factory=lambda: itertools.count(_start()))

    # ---------------------------------------------------------------- lookups for commands

    def call(self, call_id: Any) -> Call | None:
        return next((c for c in self.calls.values() if c.id == call_id), None)

    def phone(self, phone_id: Any) -> Phone | None:
        return next((p for p in self.phones.values() if p.id == phone_id), None)

    def calls_of(self, phone: Phone) -> list[Call]:
        return [c for c in self.calls.values() if c.phone is phone]

    def with_sound(self) -> list[Phone]:
        """The phones whose call can be heard here, now or in a moment."""
        return [p for p in self.phones.values() if p.audio or p.switching and self.calls_of(p)]

    # ---------------------------------------------------------------- changes, each says whether anything changed

    def add_phone(self, path: str, address: str = "") -> Phone | None:
        """A phone connected. The same path again is another connection, so it gets another id."""
        self.remove_phone(path)
        if len(self.phones) >= MAX_PHONES:
            return None
        phone = Phone(path, f"ag{next(self._phone_ids)}", address)
        self.phones[path] = phone
        return phone

    def remove_phone(self, path: str) -> bool:
        phone = self.phones.pop(path, None)
        if phone is None:
            return False
        for call in self.calls_of(phone):
            del self.calls[call.path]
        return True

    def add_call(self, path: str, props: dict[str, Any], live: bool = True) -> Call | None:
        """A new call object, also when the path is known: PipeWire reused it. `live`: it appeared just now."""
        self.calls.pop(path, None)
        phone = self.phones.get(path.rpartition("/")[0])
        if phone is None or len(self.calls) >= MAX_CALLS or props.get("State") not in STATES:
            return None
        call = Call(path, f"{phone.id}/call{next(self._call_ids)}", phone)
        call.update(props, self.now() if live else None)
        since = self.times.pop((self.source, path), None)
        if not live and call.state in ("active", "held") and since is not None and since <= self.now():
            call.since = since
        self.calls[path] = call
        if call.state not in RINGING:
            phone.dial = None
        return call

    def update_call(self, path: str, props: dict[str, Any]) -> bool:
        call = self.calls.get(path)
        if call is None:
            return False
        if props.get("State") == "disconnected":     # its object goes away right after; the call is over now
            return self.remove_call(path)
        return call.update(props, self.now())

    def set_contact(self, call: Call, name: str, photo: str = "") -> bool:
        """Who the number belongs to, at any time in the call and as often as needed; the call keeps its id. Empty
        texts go back to what the network says."""
        before = (call.name, call.photo)
        call.contact_name, call.photo = clean_text(name), photo
        return before != (call.name, call.photo)

    def remove_call(self, path: str) -> bool:
        return self.calls.pop(path, None) is not None

    def sync_calls(self, phone: Phone, found: dict[str, dict[str, Any]], live: bool) -> bool:
        """Everything PipeWire has for `phone`, asked for at the start or after a signal didn't fit."""
        changed = False
        for call in self.calls_of(phone):
            if call.path not in found:
                changed |= self.remove_call(call.path)
        for path, props in found.items():
            if path in self.calls:
                changed |= self.update_call(path, props)
            else:
                changed |= self.add_call(path, props, live) is not None
        return changed

    def clear(self) -> bool:
        changed = bool(self.phones or self.calls)
        self.phones.clear()
        self.calls.clear()
        return changed

    def public(self) -> dict:
        return {"service": self.service, "sound": self.sound, "muted": self.muted,
                "computer": self.computer, "iphone": self.iphone, "iphoneName": self.iphone_name,
                "connecting": self.connecting,
                "contacts": self.contacts, "book": self.book,
                "phones": [p.public(bool(self.calls_of(p))) for p in self.phones.values()],
                "calls": [c.public() for c in self.calls.values()]}
