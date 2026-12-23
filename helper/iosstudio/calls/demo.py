"""A made-up iPhone for the popup, the app and screenshots: no D-Bus, no Bluetooth, no sound. IOSSTUDIO_DEMO_CALLS picks
what is going on when the listener starts: incoming, active, waiting, withheld or dialing. Every command works on it.
IOSSTUDIO_DEMO_CONTACTS: ready (40 contacts, 30 recent calls), off, loading, not-allowed or unavailable (its package is missing).

IOSSTUDIO_DEMO_CALLS=setup starts from nothing, for the guided setup: calls and contacts are off and no iPhone is paired. What
the user does outside the app has stand-ins: `connect` without an iPhone is the pairing in the Bluetooth panel (the real
listener refuses it then), `calls contacts --install` the package, a while under `contacts-watch` the Sync Contacts switch."""
from __future__ import annotations

import asyncio
import os
import struct
import time
import zlib
from typing import Callable

from iosstudio.calls import bluetooth, phonebook, settings
from iosstudio.calls.contacts import INCOMING, MISSED, OUTGOING, Book, RecentCall, Recents
from iosstudio.calls.mic import Microphone, Stream
from iosstudio.calls.model import NO_BLUETOOTH, NO_TELEPHONY, READY, Call, Phone, State
from iosstudio.calls.tasks import Tasks
from iosstudio.core.subproc import demo_delay

ADDRESS = "AA:BB:CC:DD:EE:FF"
PATH = "/org/pipewire/Telephony/ag1"
COMPUTER, NAME = "omarchy", "Alex's iPhone"
ANNA, BEN, OFFICE = "+14155550118", "+14155550123", "+447700900103"
STARTS = {
    "none": [],
    "incoming": [{"State": "incoming", "LineIdentification": ANNA}],
    "active": [{"State": "active", "LineIdentification": ANNA}],
    "waiting": [{"State": "active", "LineIdentification": ANNA}, {"State": "waiting", "LineIdentification": BEN}],
    "withheld": [{"State": "incoming", "LineIdentification": "withheld"}],
    "dialing": [{"State": "dialing", "LineIdentification": OFFICE}],
}
SETUP = "setup"
STEP = 3.0              # seconds between the steps of the setup
SHARED = 8.0            # and until the iPhone shares its contacts
TALKED = 134            # seconds a call that is already active has lasted


class DemoPhone:
    def __init__(self, state: State, changed: Callable[[], None], audio_changed: Callable[[Phone], None],
                 _lost: Callable[[], None]):
        self.state = state
        self.changed, self.audio_changed = changed, audio_changed
        self.tasks = Tasks()
        self.count = 0
        self.arrived = asyncio.Event()
        self.pairing: asyncio.Task | None = None

    def start(self) -> None:
        kind = os.environ.get("IOSSTUDIO_DEMO_CALLS") or "none"
        if kind in (NO_TELEPHONY, NO_BLUETOOTH):
            self.state.service = kind
            return
        self.state.service, self.state.computer = READY, COMPUTER
        if kind == SETUP:
            self.changed()
            return
        self._arrive()
        for props in STARTS.get(kind, []):
            call = self._new(props)
            if call.state == "active":
                call.since = round(time.time() - TALKED, 3)
        self._settle()

    async def stop(self) -> None:
        await self.tasks.stop()

    def _arrive(self) -> None:
        phone = self.state.add_phone(PATH, ADDRESS)
        phone.name, phone.listed = NAME, True
        self.state.iphone, self.state.iphone_name, self.state.connecting = bluetooth.READY, NAME, False
        self.arrived.set()

    async def _pair(self) -> None:
        for step in (bluetooth.PAIRED, bluetooth.CONNECTED):
            await asyncio.sleep(demo_delay(STEP))
            self.state.iphone, self.state.iphone_name = step, NAME
            self.state.connecting = step == bluetooth.CONNECTED      # as the real listener does after a moment
            self.changed()
        await asyncio.sleep(demo_delay(STEP))
        self._arrive()
        self.changed()

    def _new(self, props: dict) -> Call:
        self.count += 1
        call = self.state.add_call(f"{PATH}/call{self.count}", {"Name": "", "Multiparty": False, **props})
        if call.state == "dialing":
            self.tasks.start(self._ring(call))
        return call

    async def _ring(self, call: Call) -> None:
        for before, after, pause in (("dialing", "alerting", 1.5), ("alerting", "active", 4)):
            await asyncio.sleep(demo_delay(pause))
            if self.state.calls.get(call.path) is not call or call.state != before:
                return
            self._set(call, after)

    def _set(self, call: Call, state: str) -> None:
        self.state.update_call(call.path, {"State": state})
        self._settle()

    def _settle(self) -> None:
        """What the iPhone does by itself: open or close the sound link."""
        for phone in self.state.phones.values():
            audio = not phone.reject_sco and any(c.state not in ("incoming", "waiting") for c in self.state.calls_of(phone))
            if audio != phone.audio:
                phone.audio = audio
                self.audio_changed(phone)
        self.changed()

    # ---------------------------------------------------------------- commands (commands.Backend)

    async def _phone_takes_a_moment(self) -> None:
        await asyncio.sleep(demo_delay(0.25))

    async def answer(self, call: Call) -> None:
        await self._phone_takes_a_moment()
        self._set(call, "active")

    async def hangup(self, call: Call) -> None:
        await self._phone_takes_a_moment()
        others = self.state.calls_of(call.phone)
        self.state.remove_call(call.path)
        for other in others:
            if other is not call and call.state == "active" and other.state in ("held", "waiting"):
                self.state.update_call(other.path, {"State": "active" if other.state == "held" else "incoming"})
        self._settle()

    async def hold_and_answer(self, phone: Phone) -> None:
        await self.swap(phone)

    async def swap(self, phone: Phone) -> None:
        await self._phone_takes_a_moment()
        for call in self.state.calls_of(phone):
            if new := {"active": "held", "held": "active", "waiting": "active"}.get(call.state):
                self.state.update_call(call.path, {"State": new})
        self._settle()

    async def tone(self, phone: Phone, tone: str) -> None:
        pass

    async def dial(self, phone: Phone, number: str) -> None:
        await self._phone_takes_a_moment()
        for call in self.state.calls_of(phone):
            if call.state == "active":
                self.state.update_call(call.path, {"State": "held"})
        self._new({"State": "dialing", "LineIdentification": number})
        self._settle()

    async def connect(self) -> None:
        if self.state.iphone == bluetooth.NONE:
            self.pairing = self.pairing or self.tasks.start(self._pair())
        else:
            await self.arrived.wait()

    async def reject_sound(self, phone: Phone, reject: bool) -> None:
        phone.reject_sco = reject          # like the real one: sound that is already here stays

    async def fetch_sound(self, phone: Phone) -> None:
        self._settle()

    async def notify(self, title: str, body: str) -> None:
        pass


class DemoMicrophone(Microphone):
    """One stream while the sound is here, as PipeWire would report it."""

    def follow(self, on: bool) -> None:
        if on is not bool(self._streams):
            self._streams = {1: Stream(1, ADDRESS)} if on else {}

    async def mute(self, stream: Stream) -> None:
        await self._set(stream, True)

    async def unmute(self, stream: Stream, own: bool) -> None:
        await self._set(stream, False)

    async def _set(self, stream: Stream, muted: bool) -> None:
        await asyncio.sleep(demo_delay(0.05))
        stream.soft = stream.locked = muted
        self.on_change()


def picture(tone: int = 0, size: int = 120) -> bytes:
    """A PNG drawn here, a sun over hills: a contact's photo that shows nobody. `tone` 0 to 5 turns its colors."""
    def color(r: int, g: int, b: int) -> bytes:
        rgb = (r, g, b) if tone < 3 else (b, g, r)
        return bytes(rgb[tone % 3:] + rgb[:tone % 3])
    rows = bytearray()
    for y in range(size):
        rows.append(0)                                       # PNG: this row isn't filtered
        for x in range(size):
            sun = (x - size * 0.66) ** 2 + (y - size * 0.36) ** 2 < (size * 0.13) ** 2
            hill, far = size * 0.72 + (x - size * 0.3) ** 2 / size * 0.5, size * 0.6 + (x - size * 0.85) ** 2 / size * 0.6
            rows += (color(46, 74, 92) if y > hill else color(92, 122, 138) if y > far else color(255, 236, 196) if sun
                     else color(238 - y * 40 // size, 142 + y * 70 // size, 108 + y * 60 // size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


# Made-up people. The numbers are from the ranges that the US and the UK keep free for films: nobody has them.
PEOPLE = ["Alice Moreau", "Carlos Núñez", "Chloë Ødegaard", "Daniel O'Connor", "Dr. Emma Lindström", "Elif Yılmaz",
          "Farah Haddad", "Grandma", "Hugo Müller", "Ingrid Sørensen", "Jean-Luc Fabre", "Lucía Fernández", "Łukasz Zieliński",
          "Mia", "Noah Williams", "Olivia Brown", "Plumber (Joe)", "Quentin Dubois", "Sofia Rossi", "Tomáš Dvořák",
          "Vet", "Will Turner", "Zoë van den Berg", "❤️ Mom", "24h Taxi", "Αλέξης Παπαδόπουλος", "Борис Иванов", "Марія Коваль",
          "Արամ Սարգսյան", "Լիլիթ Հակոբյան", "ნინო ბერიძე", "דנה לוי", "ليلى حسن", "प्रिया शर्मा", "佐藤 健", "王小明", "김민준"]
WITH_PICTURE = {"Alice Moreau": 1, "Hugo Müller": 2, "Mia": 3, "Sofia Rossi": 4, "❤️ Mom": 5, "Борис Иванов": 2, "佐藤 健": 3,
                "Լիլիթ Հակոբյան": 1}
MINUTE, HOUR, DAY = 60, 3600, 86400


def book() -> Book:
    out = Book()
    out.add("Anna Petrosyan", [ANNA, "+447700900100"], picture(), "cw")
    out.add("Ben Carter", [BEN], b"", "c")
    out.add("London office", [OFFICE, "+447700900101", "+447700900102"], b"", "mwf")
    for i, name in enumerate(PEOPLE):
        numbers = [f"+447700900{200 + i}"] + ([f"+1415555{160 + i:04d}"] if i % 4 == 1 else [])
        out.add(name, numbers, picture(WITH_PICTURE[name]) if name in WITH_PICTURE else b"", "ch" if i % 3 else "hw")
    out.arrange()
    return out


def recents(people: Book, now: float) -> Recents:
    def number(name: str) -> str:
        return f"+447700900{200 + PEOPLE.index(name)}"
    calls = [(8 * MINUTE, MISSED, ANNA), (11 * MINUTE, MISSED, ANNA), (47 * MINUTE, OUTGOING, BEN),
             (2 * HOUR, INCOMING, number("❤️ Mom")), (3 * HOUR, MISSED, ""), (3.5 * HOUR, INCOMING, OFFICE),
             (5 * HOUR, OUTGOING, number("24h Taxi")), (7 * HOUR, OUTGOING, "+14155550142"), (20 * HOUR, INCOMING, number("Mia")),
             (22 * HOUR, MISSED, "+447700900999"), (DAY + HOUR, INCOMING, number("Борис Иванов")),
             (DAY + 2 * HOUR, OUTGOING, number("Լիլիթ Հակոբյան")), (DAY + 3 * HOUR, OUTGOING, number("Լիլիթ Հակոբյան")),
             (DAY + 6 * HOUR, INCOMING, ANNA), (2 * DAY, MISSED, number("Plumber (Joe)")),
             (2 * DAY + HOUR, OUTGOING, number("Plumber (Joe)")), (2 * DAY + 5 * HOUR, INCOMING, number("佐藤 健")),
             (3 * DAY, INCOMING, BEN), (3 * DAY + 2 * HOUR, MISSED, number("Dr. Emma Lindström")),
             (4 * DAY, OUTGOING, number("Vet")), (4 * DAY + HOUR, INCOMING, ""), (5 * DAY, OUTGOING, ANNA),
             (6 * DAY, MISSED, number("ليلى حسن")), (6 * DAY + 4 * HOUR, INCOMING, number("Łukasz Zieliński")),
             (8 * DAY, OUTGOING, number("Grandma")), (9 * DAY, INCOMING, number("Grandma")), (12 * DAY, MISSED, OFFICE),
             (15 * DAY, OUTGOING, "+14155550187"), (21 * DAY, INCOMING, number("Sofia Rossi")), (34 * DAY, INCOMING, number("王小明"))]
    return Recents([RecentCall(kind, who, "", int(now - ago)) for ago, kind, who in calls], people)


class DemoPhonebook(phonebook.Phonebook):
    """Contacts and recent calls that are there at once, also for a call that is already there when the demo starts."""

    lists: tuple[Book, Recents] | None = None
    shared = os.environ.get("IOSSTUDIO_DEMO_CALLS") != SETUP

    def _kind(self) -> str:
        kind = os.environ.get("IOSSTUDIO_DEMO_CONTACTS") or (phonebook.READY if self.shared else phonebook.UNAVAILABLE)
        if kind == phonebook.UNAVAILABLE and settings.load(demo=True).get("obex"):      # `calls contacts --install` was used
            return phonebook.READY if self.shared else phonebook.NOT_ALLOWED
        return kind

    async def _share(self) -> None:
        await asyncio.sleep(demo_delay(SHARED))
        if not self._watchers or self._calls:
            return
        for address in self._phones:
            self._status[address] = phonebook.LOADING
        self.changed()
        await asyncio.sleep(demo_delay(STEP))
        self.shared = True
        for address in self._phones:
            self._want(address, 0)

    def _plan(self) -> None:
        kind = self._kind()
        while self.on and self._due:
            address, _ = self._due.popitem()
            self._calls_at[address] = self.now()
            if kind == phonebook.NOT_ALLOWED:
                self._failed(address, phonebook.ReadFailed(phonebook.FORBIDDEN, "select"), 0, True)
            elif kind == phonebook.UNAVAILABLE:
                self._failed(address, phonebook.ReadFailed(phonebook.MISSING, "session"), 0, True)
            elif kind != phonebook.LOADING:
                if self.lists is None:
                    people = self._numbered(book())
                    self.lists = people, recents(people, time.time())
                self._store(address, self.lists[0])
                self._store_calls(address, self.lists[1])
            self._identify()
        if kind == phonebook.NOT_ALLOWED and not self.shared and self._watchers and not self._task and self._phones:
            self._task = self._tasks.start(self._share(), self._read_over)
