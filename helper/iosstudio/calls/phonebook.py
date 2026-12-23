"""Reads the iPhone's phonebook over Bluetooth (PBAP) through BlueZ's obexd, and knows who is calling.

    phonebook = Phonebook(runtime folder, changed)
    phonebook.start()                       # deletes what a crash left behind
    phonebook.turn(on)                      # the switch; turning on again tries again
    phonebook.update(addresses, calls)      # after every change: connected iPhones, {call id: (address, number)}
    phonebook.state                         # `contacts` of the protocol
    phonebook.caller(call id)               # (name, photo path), both "" when unknown
    phonebook.version()                     # `book` of the protocol: goes up when a list of the Calls page changed
    phonebook.book(), phonebook.recents()   # those lists; Refused while there are none
    phonebook.picture(contact id, client)   # a photo for the page, until client_gone(client) of the last client
    phonebook.refresh()                     # the recent calls again, or whether the iPhone shares now
    phonebook.watch(on, client)             # ask every few seconds whether it shares now, for the seconds it answers
    await phonebook.stop()

One read at a time, never while a call is there: the contacts, then the recent calls in the same session, because iPhones
have refused a second session right after the first. Each list is asked for its size first: with Sync Contacts off iOS
refuses nothing, but every list has 0 entries. A read has its own D-Bus connection: obexd ends the session, and stops
the transfer, as soon as that connection closes, so closing it is the one way out for success, failure, a call and a
crash alike. gi is only imported by ObexLink, which needs somebody to run GLib's default main context (telephony.py).

Privacy: obexd needs a path to write to. The file is ours, 0600, in a 0700 folder of its own in the runtime folder, and
is unlinked as soon as obexd has it open; from then on only the two open descriptors know it. Nothing that is logged
holds an address, a name, a number or a text from obexd.

obexd holds the contacts in its memory too, and systemd keeps the memory of a program that crashes in a file. Against that:
- Every session goes over RFCOMM (sdp.py finds the channel). Over L2CAP, obexd's own choice, obexd 5.88 crashed after about
  half of the sessions with an iPhone: read_packet() in gobex.c uses the text of an error that isn't there when the phone
  closes the connection right behind its last answer. The code for RFCOMM doesn't have that line. There is no way back to
  L2CAP: a phone without RFCOMM has no contacts here.
- Before anything is read, obexd is told not to leave a core (no_core).

From BlueZ 5.88's source (obexd/client, gdbus/object.c):
- CreateSession, Select: a refusal by the phone is org.bluez.obex.Error.Failed with the text "OBEX Connect failed with
  0x43" or "Forbidden". Error.Forbidden is something else: obexd saying that Select is missing.
- PullAll answers after it has opened (O_CREAT | O_TRUNC, no O_EXCL) the target file, before the transfer starts.
- Status "complete" is always sent before the transfer's object goes away. An object that goes without it belongs to a
  session that ended, so the file may be half a phonebook.
- No reason comes with Status "error".
- A transfer that ends without "complete" has its file deleted by name (transfer.c, obc_transfer_free). Ours has no name
  by then, so obexd logs "remove(…): No such file or directory" for every read that a call, a limit or a timeout cut
  short. No order avoids that line: a name that is still there for obexd is there for a late PullAll to write to as well.
- Transfer1.Cancel answers when the phone has answered the abort. A session ends without the phone.
From people who tried iPhones (docs/calls-protocol.md names them): vCard 3.0 without a Fields filter brings names,
numbers and photos; Offset 1 leaves out the owner's card; the phone answers Forbidden while Sync Contacts is off, and
sometimes also right after another session.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import os
import resource
import secrets
import shutil
import stat
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable, Mapping, Protocol, TypeVar

from iosstudio.calls import contacts, sdp
from iosstudio.calls.contacts import MAX_BYTES, MAX_CONTACTS, Book, CallPhotos, Recents
from iosstudio.calls.leftovers import TRANSFERS, clear
from iosstudio.calls.protocol import Refused
from iosstudio.calls.tasks import Tasks

log = logging.getLogger("calls")
T = TypeVar("T")
L = TypeVar("L", Book, Recents)

OFF, LOADING, READY, NOT_ALLOWED, UNAVAILABLE = "off", "loading", "ready", "not-allowed", "unavailable"
MISSING, FORBIDDEN, TIMEOUT, FAILED = "missing", "forbidden", "timeout", "failed"
NOTHING = "nothing"              # every list has 0 entries
NO_SERVICE = "no-service"        # the phone has no phonebook to read, at least not over RFCOMM

# Seconds. obexd itself waits 10 for most answers of the phone and 60 for the first part of a transfer.
CONNECT_TIMEOUT, STEP_TIMEOUT = 45.0, 15.0
FIRST_TIMEOUT, STALL_TIMEOUT, READ_TIMEOUT = 65.0, 30.0, 300.0
PARSE_TIMEOUT = 30.0             # the largest phonebook takes 2: something is wrong with this one, and it isn't tried again
TICK = 1.0                       # how often the size of the growing file is looked at, only during a transfer
SETTLE = 3.0                     # after the iPhone connected: what it sets up itself goes first, and a call that is there shows
AFTER_CALL = 5.0                 # and after a call: the iPhone needs a moment to list it
CALLS_AGE = 60.0                 # recent calls aren't asked for again sooner, except after a call
# Nothing tells us when a phone that refused, or was busy, would let us in: ask again a few times, ever later.
RETRIES = (30.0, 120.0, 600.0)   # then not before the iPhone connects again or a call ends
RECENT = 600.0                   # reads of one iPhone that worked are at least this far apart
WATCH, WATCH_LIMIT = 5.0, 600    # while the page shows how to share: how often to ask, and for how long (in the answer)
MAX_AGE = 12 * 3600.0
MAX_BOOKS = 4                    # also: of so many iPhones that aren't here anything is remembered at all
MAX_PICTURES = 64                # of the Calls page
MAX_LIST_BYTES = 2 << 20         # of a list of calls


class ReadFailed(Exception):
    """Why there is no phonebook (MISSING and so on), and the step for the log."""

    def __init__(self, kind: str, step: str = ""):
        super().__init__(kind)
        self.kind, self.step = kind, step


class Link(Protocol):
    """obexd, for one read."""

    async def open(self, address: str) -> None: ...            # the session; ReadFailed like the next two
    async def select(self, listing: str) -> None: ...          # "pb", or a list of calls: "ich", "och", "mch"
    async def size(self) -> int: ...                           # entries of the selected listing
    async def pull(self, path: str, offset: int, count: int) -> None: ...
    async def finished(self, timeout: float) -> bool | None: ...   # True: whole, False: failed, None: still running
    def close(self) -> None: ...                               # at any time, more than once


class _GaveUp:
    """What a parser's thread answers instead of a result: FAILED when the file was no phonebook, TIMEOUT when it was
    told to stop (after a cancel nobody reads that; else its time was over)."""

    def __init__(self, kind: str):
        self.kind = kind


def boottime() -> float:
    """Goes on while the computer sleeps."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


# -------------------------------------------------------------------- one read

class Target:
    """The file obexd writes to."""

    def __init__(self, folder: Path):
        self.folder = folder / f"{TRANSFERS}{secrets.token_hex(8)}"
        self.path = self.folder / "pb.vcf"
        self.whole = False
        self.folder.mkdir(mode=0o700)
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError:
            self.folder.rmdir()
            raise

    def opened(self) -> None:
        """obexd has it open: nobody needs the name any more. Without the folder, a request that obexd only gets to
        after we gave up can't make a new file either."""
        same = False
        with contextlib.suppress(OSError):
            st = os.lstat(self.path)
            same = stat.S_ISREG(st.st_mode) and st.st_ino == os.fstat(self.fd).st_ino
        self.unlink()
        if not same:
            raise ReadFailed(FAILED, "file")

    def unlink(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def size(self) -> int:
        return os.fstat(self.fd).st_size

    def reader(self) -> BinaryIO:
        """Its own descriptor: the target may be closed before a thread is done reading."""
        file = open(os.dup(self.fd), "rb", buffering=contacts.READ)
        file.seek(0)
        return file

    def close(self) -> None:
        self.unlink()
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


async def transfer(link: Link, target: Target, offset: int, count: int, most: int) -> bool:
    """Fill `target`. Whether it got everything: over `most` bytes it stops, and what is there counts. Stopping is the
    end of the session: obexd writes for as long as that is open, whoever reads, and its Cancel waits for the phone."""
    await link.pull(str(target.path), offset, count)
    target.opened()
    size, start = 0, time.monotonic()
    grown = start
    while (done := await link.finished(TICK)) is None:
        now, before, size = time.monotonic(), size, target.size()
        if size > most:
            link.close()
            return False
        if size != before:
            grown = now
        if now - grown > (STALL_TIMEOUT if size else FIRST_TIMEOUT) or now - start > READ_TIMEOUT:
            raise ReadFailed(TIMEOUT, "transfer")
    if not done:
        raise ReadFailed(FAILED, "transfer")
    return True


def newer(old: Book | None, new: Book) -> Book:
    """`old` when nothing changed, so the ids that the page has stay good."""
    return old if old and old.same_as(new) else new


# -------------------------------------------------------------------- when to read, and who is calling

class Phonebook:
    def __init__(self, folder: Path, changed: Callable[[], None], link: Callable[[], Link] | None = None,
                 now: Callable[[], float] = boottime):
        self.folder, self.changed, self.now = folder, changed, now
        self.link = link or ObexLink
        self.on = False
        self.photos = CallPhotos(folder)
        self._phones: set[str] = set()
        self._away: dict[str, None] = {}            # iPhones that were here; the one that left last at the end
        self._calls: dict[str, tuple[str, str]] = {}
        self._callers: dict[str, tuple[str, str]] = {}
        self._books: dict[str, Book] = {}           # by iPhone; kept while it is out of range
        self._read_at: dict[str, float] = {}        # when its book was read
        self._session_at: dict[str, float] = {}     # when it last let us in
        self._tried_at: dict[str, float] = {}
        self._status: dict[str, str] = {}
        self._due: dict[str, tuple[float, int, bool]] = {}   # reads to do: when, how many failed before, contacts too
        self._reading = ""                          # whose phonebook is on its way over Bluetooth
        self._reading_book = False                  # the contacts themselves, and not only the recent calls
        self._recents: dict[str, Recents] = {}      # only of iPhones whose contacts we have
        self._no_calls: set[str] = set()            # iPhones whose lists of calls couldn't be read
        self._calls_at: dict[str, float] = {}       # when we last asked for them
        self._serial = 0
        self._version, self._shown = 0, (0, 0, False)
        self._pictures: dict[str, str] = {}         # contact id: path, for the Calls page; oldest first
        self._viewers: set[object] = set()          # clients that asked for one
        self._watchers: dict[object, float] = {}    # clients that show how to share, and until when that counts
        self._tasks = Tasks()
        self._task: asyncio.Task | None = None      # the read that is going on
        self._threads: set[asyncio.Future] = set()  # each until its thread is really done, also after a cancel
        self._timer: asyncio.TimerHandle | None = None

    # ---------------------------------------------------------------- for the listener

    @property
    def state(self) -> str:
        if not self.on:
            return OFF
        states = {self._status.get(p, LOADING) for p in self._phones} or set(self._status.values())
        return next((s for s in (LOADING, READY, NOT_ALLOWED, UNAVAILABLE) if s in states), READY)     # no iPhone: all is well

    def caller(self, call_id: str) -> tuple[str, str]:
        return self._callers.get(call_id, ("", ""))

    def start(self) -> None:
        clear(self.folder)

    def turn(self, on: bool) -> None:
        """Off forgets everything at once. On again while it is on: try again now."""
        if not on:
            self._off()
        else:
            again, self.on = self.on, True
            for address in self._phones:
                if not again or self._status.get(address) in (NOT_ALLOWED, UNAVAILABLE):
                    self._status[address] = LOADING
                    self._want(address, 0)
            self._plan()
        self.changed()

    def _off(self) -> None:
        self._cancel()
        self.on = False
        # Not _session_at: it holds nobody, and a no right after off and on is still "too soon" (_failed).
        for memory in (self._books, self._read_at, self._tried_at, self._status, self._due, self._recents, self._no_calls,
                       self._calls_at):
            memory.clear()
        self._drop_pictures()
        self._identify()
        self._plan()

    def update(self, phones: Iterable[str], calls: Mapping[str, tuple[str, str]]) -> None:
        phones, calls = {p for p in phones if p}, dict(calls)
        before, ended = self._phones, bool(self._calls and not calls)
        self._phones = phones
        for address in phones:
            self._away.pop(address, None)
        for address in before - phones:
            self._due.pop(address, None)
            if self._reading == address:
                self._cancel()
            if self._status.get(address) == LOADING:
                del self._status[address]
            self._away[address] = None
        while len(self._away) > MAX_BOOKS:
            self._forget_phone(next(iter(self._away)))
        if self.on:
            for address in phones:
                ready = self._status.get(address) == READY
                if address not in before:
                    if self._older(self._read_at, address, RECENT):
                        if not ready:
                            self._status[address] = LOADING
                        self._want(address, SETTLE)
                    elif self._older(self._calls_at, address, CALLS_AGE):
                        self._want(address, SETTLE, book=False)
                elif ended and address in self._due:        # a call stopped it, or it was waiting anyway
                    when, failed, book = self._due[address]
                    self._due[address] = max(when, self.now() + AFTER_CALL), failed, book
                elif ended and self._status.get(address) == NOT_ALLOWED:
                    self._want(address, AFTER_CALL)
                elif ended:
                    old = not ready or self._older(self._read_at, address, MAX_AGE)
                    if ready or self._older(self._tried_at, address, RECENT):
                        self._want(address, AFTER_CALL, book=old and self._older(self._tried_at, address, RECENT))
        if calls and self._reading:                 # the call needs Bluetooth more than we do
            address = self._reading
            self._cancel()
            self._want(address, SETTLE, book=self._reading_book)
        if calls != self._calls:
            self._calls = calls
            self._identify()
        self._plan()

    async def stop(self) -> None:
        self._off()
        await self.forgotten()
        self.start()

    async def forgotten(self) -> None:
        """After turn(False): when the read that was going on has let go of its file and of what it had parsed."""
        if left := {self._task, *self._threads} - {None}:
            await asyncio.wait(left)

    # ---------------------------------------------------------------- who is calling

    def _identify(self) -> None:
        """Names and photos of the calls as they are now. A photo file lives as long as its call."""
        old, self._callers = self._callers, {}
        for call_id, (address, number) in self._calls.items():
            book = self._books.get(address)
            person = book.find(number) if book and number else None
            name, path = old.pop(call_id, ("", ""))
            if person is None or not person.photo:
                self.photos.delete(path)
                path = ""
            elif not path or name != person.name:
                self.photos.delete(path)
                path = self.photos.write(person.photo)
            if person:
                self._callers[call_id] = person.name, path
        for _name, path in old.values():
            self.photos.delete(path)

    # ---------------------------------------------------------------- the Calls page

    def _whose(self) -> str | None:
        """The iPhone the lists are of: a connected one, else the last one that was here. The one read last with two."""
        there = [a for a in self._books if a in self._phones or not self._phones]
        return there[-1] if there else None

    def version(self) -> int:
        whose = self._whose()
        book, recents = self._books.get(whose), self._recents.get(whose)
        shown = (book.serial if book else 0, recents.serial if recents else 0, whose in self._no_calls)
        if shown != self._shown:
            self._version, self._shown = self._version + 1, shown
        return self._version

    def book(self) -> Book:
        whose = self._whose()
        if whose is None:
            raise Refused("not-ready", {
                OFF: "Contacts are off. Turn them on in Settings.",
                LOADING: "Your iPhone's contacts are still being read.",
                NOT_ALLOWED: "Your iPhone hasn't sent any contacts or calls.",
                UNAVAILABLE: "Your iPhone's contacts couldn't be read."}.get(self.state, "Your iPhone isn't connected."))
        return self._books[whose]

    def recents(self) -> Recents:
        self.book()
        whose = self._whose()
        if whose in self._recents:
            return self._recents[whose]
        raise Refused("not-ready", "Your iPhone's recent calls couldn't be read." if whose in self._no_calls
                      else "Your iPhone's recent calls are still being read.")

    def refresh(self) -> None:
        """The page was opened, or its user asks to try again. Does nothing when the calls are fresh or a read is planned
        anyway. Calls that couldn't be read aren't fresh: they are asked for again, WATCH after the last session at
        the earliest."""
        for address in self._phones:
            status = self._status.get(address)
            if status not in (NOT_ALLOWED, READY) or address in self._due or self._reading == address:
                continue
            if address in self._no_calls:
                self._want(address, max(0.0, self._calls_at.get(address, 0.0) + WATCH - self.now()), book=False)
            elif self._older(self._calls_at, address, WATCH if status == NOT_ALLOWED else CALLS_AGE):
                self._want(address, 0, book=status == NOT_ALLOWED)
        self._plan()

    def watch(self, on: bool, client: object) -> float:
        """`client` shows how to share the contacts. While one does, the iPhone is asked again and again: for the seconds
        this says, so that a client that forgot can't keep it going. Then the client has to ask for more."""
        self._watchers.pop(client, None)
        if on:
            self._watchers[client] = self.now() + WATCH_LIMIT
        self._plan()
        return WATCH_LIMIT if on else 0

    def picture(self, contact_id: str, client: object) -> str:
        path = self._pictures.pop(contact_id, "") or self.photos.write(self.book().photo(contact_id))
        if path:
            self._viewers.add(client)
            self._pictures[contact_id] = path       # the newest now
            if len(self._pictures) > MAX_PICTURES:
                self.photos.delete(self._pictures.pop(next(iter(self._pictures))))
        return path

    def client_gone(self, client: object) -> None:
        self._watchers.pop(client, None)
        self._viewers.discard(client)
        if not self._viewers:
            self._drop_pictures()

    def _drop_pictures(self) -> None:
        for path in self._pictures.values():
            self.photos.delete(path)
        self._pictures.clear()

    # ---------------------------------------------------------------- when to read

    def _older(self, times: dict[str, float], address: str, age: float) -> bool:
        return address not in times or self.now() - times[address] > age

    def _want(self, address: str, delay: float, failed: int = 0, book: bool = True) -> None:
        self._due[address] = self.now() + delay, failed, book

    def _plan(self) -> None:
        """Start the next read, or a timer for it. Nothing runs when nothing is due."""
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if not self.on or self._calls or self._task:
            return
        self._watchers = {client: until for client, until in self._watchers.items() if until > self.now()}
        due = dict(self._due)
        for address in self._phones if self._watchers else ():      # not kept in _due: it counts only while one watches
            if self._status.get(address) == NOT_ALLOWED and address not in due:
                due[address] = self._tried_at.get(address, 0.0) + WATCH, 0, True
        if not due:
            return
        address, (when, failed, book) = min(due.items(), key=lambda item: item[1])
        wait = when - self.now()
        if wait > 0:
            self._timer = asyncio.get_running_loop().call_later(wait, self._plan)
            return
        self._due.pop(address, None)
        self._reading, self._reading_book = address, book
        self._task = self._tasks.start(self._read(address, failed), self._read_over)

    def _cancel(self) -> None:
        self._reading = ""
        if self._task:
            self._task.cancel()

    def _read_over(self, task: asyncio.Task) -> None:
        self._task, self._reading = None, ""
        if not task.cancelled():
            self._identify()
            self.changed()
        self._plan()

    async def _read(self, address: str, failed: int) -> None:
        try:
            await self._fetch(address, self._reading_book)
        except ReadFailed as exc:
            self._failed(address, exc, failed, self._reading_book)
        except Exception as exc:                    # ours, not the phone's
            log.error("contacts: %s", type(exc).__name__)
            self._failed(address, ReadFailed(FAILED), failed, self._reading_book)

    async def _fetch(self, address: str, book: bool) -> None:
        """One session: the contacts, unless they are fresh, then the recent calls."""
        self._calls_at[address] = self.now()
        if book:
            self._tried_at[address] = self.now()
        targets: dict[str, Target | None] = {}      # None: a list with nothing in it
        whole = True
        link = self.link()
        try:
            try:
                await link.open(address)
                self._session_at[address] = self.now()
                people = await self._size(link, address, "pb") if book else 0
                if people:                          # the owner's own card counts, so 1 is nobody
                    target = targets["pb"] = await self._pull(link, 1, MAX_CONTACTS, MAX_BYTES) if people > 1 else None
                    new = await self._in_thread(self._book_from(target, self._books.get(address)))
                    whole = not target or target.whole      # else the session is over (transfer), and the lists with it
                    if target:
                        target.close()
                    del targets["pb"]
                    self._have_book(address, new)
                failed = False
                for listing in ("ich", "och", "mch") if whole else ():
                    try:
                        calls = await self._size(link, address, listing)
                        targets[listing] = await self._pull(link, 0, contacts.MAX_CALLS, MAX_LIST_BYTES) if calls else None
                    except ReadFailed as exc:
                        log.warning("recent calls: %s %s", exc.step, exc.kind)
                        failed = True
                        if exc.kind == TIMEOUT:     # the others would hang as well
                            break
                    else:
                        whole = not targets[listing] or targets[listing].whole
                        if not whole:               # no session for the others
                            break
                if whole and not people and not any(targets.values()):
                    if book or not await self._size(link, address, "pb"):
                        raise ReadFailed(NOTHING, "size")
                if book and not people:             # calls, but not even the owner's card
                    self._have_book(address, await self._in_thread(self._book_from(None, self._books.get(address))))
                if failed and not any(targets.values()):
                    targets.clear()                 # "no calls" would be wrong
            finally:
                link.close()
            self._reading = ""                      # Bluetooth is free: a call doesn't have to stop what is left
            await self._read_calls(address, targets)
        finally:
            for target in filter(None, targets.values()):
                target.close()

    async def _size(self, link: Link, address: str, listing: str) -> int:
        await link.select(listing)
        size = await link.size()
        if size and self._status.get(address) == NOT_ALLOWED:       # not any more, and the lists are on their way
            self._status[address] = LOADING
            self.changed()
        return size

    async def _pull(self, link: Link, offset: int, count: int, most: int) -> Target:
        """The list that _size() was asked for."""
        try:
            target = Target(self.folder)
        except OSError:
            raise ReadFailed(FAILED, "file") from None
        try:
            target.whole = await transfer(link, target, offset, count, most)
        except BaseException:
            target.close()
            raise
        return target

    @staticmethod
    def _book_from(target: Target | None, old: Book | None) -> Callable[[Callable[[], bool]], Book]:
        file = target.reader() if target else io.BytesIO()

        def work(stop: Callable[[], bool]) -> Book:
            with file:                              # the thread's own, closed when it is done with it
                return newer(old, contacts.read_book(file, stop))       # compared and thrown away in the thread too
        return work

    def _have_book(self, address: str, book: Book) -> None:
        self._store(address, book)
        log.info("contacts: read")
        self._reading_book = False                  # from here on nothing costs us the names
        self._identify()
        self.changed()

    async def _read_calls(self, address: str, targets: dict[str, Target | None]) -> None:
        book, old = self._books.get(address), self._recents.get(address)
        if not targets:
            self._no_calls.add(address)
            if not old:
                return                              # else what was read before still counts, with the people of now
        files = {listing: target.reader() for listing, target in targets.items() if target}

        def work(stop: Callable[[], bool]) -> Recents:
            with contextlib.ExitStack() as stack:   # the thread's own files, closed when it is done with them
                for file in files.values():
                    stack.push(file)
                return contacts.read_calls(files, book, stop) if targets else Recents(old.calls, book, stop)
        try:
            self._store_calls(address, await self._in_thread(work), bool(targets))
        except ReadFailed:
            self._no_calls.add(address)

    async def _in_thread(self, work: Callable[[Callable[[], bool]], T]) -> T:
        """`work` in a thread that ends with it: 4,000 contacts take a few tenths of a second. It gets a function that says
        when to stop, and runs on after a cancel until it asks.

        Nothing of a read that ended early outlives it. The thread says that it gave up with a value: an exception has
        the frames it came through, and with them the half-read phonebook, and would stay in the future for as long as
        that lives. And the wait is shield(), not wait(): from Python 3.14 on, wait() keeps the task it runs in, so a
        cancelled read and its frames (the parser's work, the book from before) could only be freed by a collection,
        which an idle listener doesn't get to for hours."""
        deadline, cancelled = time.monotonic() + PARSE_TIMEOUT, False

        def guarded(stop: Callable[[], bool]) -> T | _GaveUp:
            try:
                return work(stop)
            except contacts.Stopped:
                return _GaveUp(TIMEOUT)
            except (contacts.Broken, OSError):
                return _GaveUp(FAILED)

        pool = ThreadPoolExecutor(1, "phonebook")
        thread = asyncio.get_running_loop().run_in_executor(pool, guarded, lambda: cancelled or time.monotonic() > deadline)
        pool.shutdown(wait=False)
        self._threads.add(thread)
        thread.add_done_callback(self._thread_over)
        try:
            result = await asyncio.shield(thread)    # unlike `await thread`, a cancel leaves the future to the thread
        finally:
            cancelled = True
        if isinstance(result, _GaveUp):
            raise ReadFailed(result.kind, "contacts")
        return result

    def _thread_over(self, thread: asyncio.Future) -> None:
        self._threads.discard(thread)
        if not thread.cancelled():
            thread.exception()                       # seen, also when nobody waits for it any more

    def _store(self, address: str, book: Book) -> None:
        self._books.pop(address, None)               # to the end: the last one that was read
        self._books[address] = self._numbered(book)
        self._read_at[address] = self.now()
        self._status[address] = READY
        while len(self._books) > MAX_BOOKS:
            self._forget(next(iter(self._books)))

    def _store_calls(self, address: str, recents: Recents, fresh: bool = True) -> None:
        if fresh:
            self._no_calls.discard(address)
        old = self._recents.get(address)
        if address in self._books and not (old and old.same_as(recents)):
            self._recents[address] = self._numbered(recents)

    def _numbered(self, new: L) -> L:
        if not new.serial:
            self._serial += 1
            new.serial = self._serial
        return new

    def _failed(self, address: str, exc: ReadFailed, failed: int, book: bool) -> None:
        log.warning("contacts: %s %s", exc.step or "read", exc.kind)
        if self._status.get(address) == NOT_ALLOWED and exc.kind != MISSING:
            return                                  # it was only asked whether that is still so
        if (exc.kind == FORBIDDEN and exc.step == "session" and failed + 1 < len(RETRIES)
                and not self._older(self._session_at, address, RECENT)):
            self._want(address, RETRIES[failed + 1], failed + 1, book)    # it let us in a moment ago: too soon, not a no
            return
        if exc.kind in (FORBIDDEN, NOTHING):
            self._forget(address)
            self._status[address] = NOT_ALLOWED     # asked again when it connects, after a call, or by the user
            return
        if address not in self._books:
            self._status[address] = UNAVAILABLE
        if (exc.kind, exc.step) == (TIMEOUT, "contacts"):
            return                                  # the same phonebook takes as long again: not by a timer
        if exc.kind not in (MISSING, NO_SERVICE) and failed < len(RETRIES):
            self._want(address, RETRIES[failed], failed + 1, book)

    def _forget(self, address: str) -> None:
        """Its people. When it was asked stays: that is what keeps the next question from coming too soon."""
        for memory in (self._books, self._read_at, self._status, self._recents):
            memory.pop(address, None)
        self._no_calls.discard(address)
        self._drop_pictures()

    def _forget_phone(self, address: str) -> None:
        """Everything about an iPhone that isn't here: it is like one that was never seen."""
        if address in self._books:
            self._forget(address)
        self._no_calls.discard(address)
        for memory in (self._away, self._status, self._session_at, self._tried_at, self._calls_at):
            memory.pop(address, None)


# -------------------------------------------------------------------- obexd over D-Bus

OBEX, OBEX_PATH = "org.bluez.obex", "/org/bluez/obex"
CLIENT_IFACE, PHONEBOOK_IFACE = "org.bluez.obex.Client1", "org.bluez.obex.PhonebookAccess1"
TRANSFER_IFACE = "org.bluez.obex.Transfer1"
DBUS, PROPS_IFACE, OBJECTS_IFACE = "org.freedesktop.DBus", "org.freedesktop.DBus.Properties", "org.freedesktop.DBus.ObjectManager"


def failure_kind(name: str, text: str) -> str:
    """What a D-Bus error of obexd means. 0x43 and 0x41 are OBEX's Forbidden and Unauthorized."""
    if name == "org.bluez.obex.Error.Failed" and text.rstrip().endswith(("0x43", "0x41", "Forbidden", "Unauthorized")):
        return FORBIDDEN
    if name.endswith((".ServiceUnknown", ".Spawn.ServiceNotFound", ".NoSuchUnit")):
        return MISSING
    if name.endswith((".NoReply", ".Timeout", ".TimedOut")):
        return TIMEOUT
    return FAILED


def no_core(pid: int) -> None:
    """If obexd crashes, now or later, its memory with the contacts isn't written to disk (systemd-coredump keeps nothing
    below the soft limit). That it crashed is still in the journal. Only for this process: the next obexd starts as always."""
    try:
        resource.prlimit(pid, resource.RLIMIT_CORE, (0, resource.prlimit(pid, resource.RLIMIT_CORE)[1]))
    except OSError as exc:                          # only the second barrier, so the read goes on
        log.warning("contacts: obexd's limit: %s", type(exc).__name__)


class ObexLink:
    """Link over Gio. Replies and signals come in on GLib's thread and are handed to the asyncio loop."""

    def __init__(self):
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.loop = asyncio.get_running_loop()
        self.conn: Any = None
        self.subs: list[int] = []
        self.closed = False
        self.owner = self.session = self.transfer = ""
        self.ended: dict[str, bool] = {}      # transfers that are over, also before we know which one is ours
        self.wake = asyncio.Event()

    def _post(self, fn: Callable, *args) -> None:
        with contextlib.suppress(RuntimeError):      # the loop has already closed
            self.loop.call_soon_threadsafe(fn, *args)

    async def _wait(self, start: Callable, finish: Callable, step: str, timeout: float) -> Any:
        """Run one of Gio's asynchronous functions: start(callback), finish(result)."""
        future = self.loop.create_future()

        def done(_source, result):
            try:
                value, error = finish(result), None
            except self.GLib.Error as exc:
                value, error = None, exc
            self._post(settle, value, error)

        def settle(value, error):
            if not future.done():
                future.set_result((value, error))
        start(done)
        try:
            async with asyncio.timeout(timeout):
                value, error = await future
        except TimeoutError:
            raise ReadFailed(TIMEOUT, step) from None
        if error is None:
            return value
        if error.matches(self.Gio.io_error_quark(), self.Gio.IOErrorEnum.TIMED_OUT):
            raise ReadFailed(TIMEOUT, step)
        raise ReadFailed(failure_kind(self.Gio.DBusError.get_remote_error(error) or "", error.message), step)

    async def _call(self, dest: str, path: str, iface: str, method: str, args: Any, step: str, timeout: float) -> Any:
        flags = self.Gio.DBusCallFlags.NONE if dest == OBEX else self.Gio.DBusCallFlags.NO_AUTO_START
        value = await self._wait(
            lambda done: self.conn.call(dest, path, iface, method, args, None, flags, int(timeout * 1000), None, done),
            self.conn.call_finish, step, timeout + 1)
        return value.unpack()

    async def open(self, address: str) -> None:
        Gio, Variant = self.Gio, self.GLib.Variant
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        try:
            bus = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
        except self.GLib.Error:
            raise ReadFailed(FAILED, "bus") from None

        def connected(result):
            conn = Gio.DBusConnection.new_for_address_finish(result)
            conn.set_exit_on_close(False)
            self.conn = conn
            if self.closed:                         # we gave up in the meantime
                conn.close(None, None)
        await self._wait(lambda done: Gio.DBusConnection.new_for_address(bus, flags, None, None, done), connected, "bus",
                         STEP_TIMEOUT)
        try:
            channel = await sdp.channel(address)
        except TimeoutError:
            raise ReadFailed(TIMEOUT, "service") from None
        except (OSError, sdp.Broken):
            raise ReadFailed(FAILED, "service") from None
        if not channel:
            raise ReadFailed(NO_SERVICE, "service")
        how = {"Target": Variant("s", "pbap"), "Channel": Variant("y", channel)}
        self.session, = await self._call(OBEX, OBEX_PATH, CLIENT_IFACE, "CreateSession", Variant("(sa{sv})", (address, how)),
                                         "session", CONNECT_TIMEOUT)
        self.owner, = await self._call(DBUS, "/org/freedesktop/DBus", DBUS, "GetNameOwner", Variant("(s)", (OBEX,)), "session",
                                       STEP_TIMEOUT)
        pid, = await self._call(DBUS, "/org/freedesktop/DBus", DBUS, "GetConnectionUnixProcessID", Variant("(s)", (self.owner,)),
                                "session", STEP_TIMEOUT)
        no_core(pid)
        for sender, iface, signal, arg0 in ((self.owner, PROPS_IFACE, "PropertiesChanged", TRANSFER_IFACE),
                                            (self.owner, OBJECTS_IFACE, "InterfacesRemoved", None),
                                            (DBUS, DBUS, "NameOwnerChanged", OBEX)):
            self.subs.append(self.conn.signal_subscribe(sender, iface, signal, None, arg0, Gio.DBusSignalFlags.NONE,
                                                        self._on_signal))

    async def select(self, listing: str) -> None:
        await self._call(self.owner, self.session, PHONEBOOK_IFACE, "Select", self.GLib.Variant("(ss)", ("int", listing)), "select",
                         STEP_TIMEOUT)

    async def size(self) -> int:
        size, = await self._call(self.owner, self.session, PHONEBOOK_IFACE, "GetSize", None, "size", STEP_TIMEOUT)
        return size

    async def pull(self, path: str, offset: int, count: int) -> None:
        Variant = self.GLib.Variant
        filters = {"Format": Variant("s", "vcard30"), "Offset": Variant("q", offset), "MaxCount": Variant("q", count)}
        self.transfer, props = await self._call(self.owner, self.session, PHONEBOOK_IFACE, "PullAll",
                                                Variant("(sa{sv})", (path, filters)), "pull", STEP_TIMEOUT)
        self._status(self.transfer, props.get("Status"))

    async def finished(self, timeout: float) -> bool | None:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(timeout):
                while self.transfer not in self.ended and "" not in self.ended:
                    self.wake.clear()
                    await self.wake.wait()
        return self.ended.get(self.transfer, False if "" in self.ended else None)

    def _on_signal(self, _conn, _sender, path, _iface, signal, params) -> None:
        self._post(self._signal, path, signal, params.unpack())

    def _signal(self, path: str, signal: str, params: tuple) -> None:
        if signal == "PropertiesChanged":
            self._status(path, params[1].get("Status"))
        elif signal == "InterfacesRemoved" and TRANSFER_IFACE in params[1]:
            self._end(params[0], False)
        elif signal == "NameOwnerChanged":          # obexd ended; "" is every transfer
            self._end("", False)

    def _status(self, path: str, status: Any) -> None:
        if status in ("complete", "error"):
            self._end(path, status == "complete")

    def _end(self, path: str, whole: bool) -> None:
        if path.startswith(self.session) or not path:
            self.ended.setdefault(path, whole)      # the first word counts: complete, and then the object goes
            self.wake.set()

    def close(self) -> None:
        self.closed = True
        if self.conn:
            for sub in self.subs:                    # they hold on to this object
                self.conn.signal_unsubscribe(sub)
            self.subs = []
            self.conn.close(None, None)
