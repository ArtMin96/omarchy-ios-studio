"""calls.sock: JSON lines to the popup and the app. Same user only, bounded in every direction."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
import stat
import struct
from pathlib import Path
from typing import Awaitable, Callable

from iosstudio.calls import protocol
from iosstudio.calls.tasks import Tasks, where

log = logging.getLogger("calls")

MAX_PATH = 107                         # bytes: sun_path of a Unix socket
WAITING = 100                          # connections that the kernel keeps until the loop takes them, as asyncio's servers
ACCEPT_PAUSE = 1.0                     # seconds before the next try when none can be taken (no file descriptor left, say)
KEPT = 2                               # places above MAX_CLIENTS, each for one command: with 8 clients there, iOS Studio's
KEPT_TIME = 1.0                        # helper still gets through. Seconds such a client may take to send its command: it
                                       # comes with the connection, and a place that is taken keeps the next one out
MAX_PENDING = 16                       # commands of one client that wait for the iPhone
MAX_UNREAD = 4 * protocol.MAX_LINE     # bytes a client may leave unread (on top of the kernel's buffer)

PING = protocol.encode({"event": "ping"})


def prepare_dir(folder: Path) -> None:
    """The runtime folder: ours, a real folder, and closed to everyone else."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = os.lstat(folder)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise PermissionError(f"{folder} isn't a folder of yours")
    if stat.S_IMODE(st.st_mode) != 0o700:
        os.chmod(folder, 0o700)


def peer(sock) -> tuple[int, int]:
    """The pid and uid of the process that connected."""
    pid, uid, _gid = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return pid, uid


class Client(asyncio.Protocol):
    def __init__(self, server: Server):
        self.server = server
        self.transport: asyncio.Transport | None = None
        self.buffer = bytearray()
        self.pid = self.pending = 0
        self.leaves: asyncio.TimerHandle | None = None      # only of a client in a kept place

    def connection_made(self, transport) -> None:
        self.transport = transport
        try:
            self.pid, uid = peer(transport.get_extra_info("socket"))
            allowed = uid == os.getuid()
        except OSError:
            allowed = False
        there = len(self.server.clients)
        if not allowed or there >= protocol.MAX_CLIENTS + KEPT:
            transport.abort()
            return
        if there >= protocol.MAX_CLIENTS:
            self.leaves = asyncio.get_running_loop().call_later(KEPT_TIME, self.drop)
        line = self.server.state_line()          # before it is one of them: it gets this line once
        self.server.clients.add(self)
        self.send(line)
        self.server.on_client(self)

    def data_received(self, data: bytes) -> None:
        if self not in self.server.clients:
            return
        self.buffer += data
        while (end := self.buffer.find(b"\n")) >= 0:
            line = bytes(self.buffer[:end])
            del self.buffer[:end + 1]
            msg = protocol.decode(line) if len(line) < protocol.MAX_LINE else None
            if msg is None or self.pending >= MAX_PENDING:
                return self.drop()
            if self.leaves:
                if self.pending:
                    return self.drop()
                self.leaves.cancel()
            self.pending += 1
            self.server.tasks.start(self._answer(msg), self._answered)
        if len(self.buffer) >= protocol.MAX_LINE:
            self.drop()

    async def _answer(self, msg: dict) -> None:
        self.send(protocol.encode(await self.server.handle(msg, self)))
        if self.leaves:
            self.transport.close()               # after what is still to be written

    def _answered(self, _task: asyncio.Task) -> None:
        self.pending -= 1
        if self not in self.server.clients:      # it left while the command ran
            self.server.on_gone(self)

    def send(self, line: bytes) -> None:
        if self not in self.server.clients:
            return
        self.transport.write(line)
        if self.transport.get_write_buffer_size() > MAX_UNREAD:
            self.drop()

    def drop(self) -> None:
        self._gone()
        self.transport.abort()

    def connection_lost(self, exc) -> None:
        self._gone()

    def _gone(self) -> None:
        if self.leaves:
            self.leaves.cancel()
        self.server.clients.discard(self)
        self.buffer.clear()
        self.server.on_gone(self)


class Server:
    """`handle(msg, client)` answers a command; `state()` is the current state. push() sends it to everyone when it isn't
    what they have, and a new client gets it with its connection. `seq` counts the states that went out: every client
    has the one with this number, so the listener can ask a client which state it shows (ping)."""

    def __init__(self, path: Path, state: Callable[[], dict], handle: Callable[[dict, Client], Awaitable[dict]]):
        self.path = path
        self.state, self.handle = state, handle
        self.clients: set[Client] = set()
        self.tasks = Tasks()
        self.seq = 0
        self.on_client: Callable[[Client], None] = lambda _client: None
        self.on_gone: Callable[[Client], None] = lambda _client: None      # maybe more than once
        self._sent: bytes | None = None                # the state that went out last, as text, and its whole line
        self._line = b""
        self._listening: socket.socket | None = None
        self._accepting: asyncio.Task | None = None
        self._inode: int | None = None

    async def start(self) -> None:
        """Listen. The caller holds the lock, so a socket file that is already there is a leftover."""
        prepare_dir(self.path.parent)
        if len(os.fsencode(self.path)) > MAX_PATH:
            raise OSError("the socket's path is too long; use a shorter runtime folder")
        with contextlib.suppress(FileNotFoundError):
            self.path.unlink()
        listening = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC)
        old = os.umask(0o177)
        try:
            listening.bind(str(self.path))
            listening.listen(WAITING)
        except BaseException:
            listening.close()
            raise
        finally:
            os.umask(old)
        self._inode = os.stat(self.path).st_ino
        self._listening, self._accepting = listening, asyncio.ensure_future(self._accept(listening))

    async def _accept(self, listening: socket.socket) -> None:
        """Takes the connections one by one, itself and not through asyncio's server: so stop() knows of each. That
        server hands a connection to a task of its own, which nobody can wait for or end: one that came a moment before
        the stop was let in after it, and never closed (Python 3.13 and later wrote an ignored exception about it into
        the log)."""
        loop = asyncio.get_running_loop()
        while True:
            try:
                connection, _address = await loop.sock_accept(listening)
            except OSError as exc:
                log.error("socket: %s", type(exc).__name__)
                await asyncio.sleep(ACCEPT_PAUSE)
                continue
            try:
                # Returns after connection_made(); when this task is cancelled on the way, asyncio closes the connection.
                await loop.connect_accepted_socket(lambda: Client(self), connection)
            except Exception as exc:                   # this client's bad luck, not the end of listening
                connection.close()
                log.error("socket: %s", where(exc))

    def push(self) -> None:
        """The state changed, or may have: when it isn't the one that went out last, it goes to everyone."""
        state = self.state()
        text = protocol.encode(state)
        if text == self._sent:
            return
        if self._sent is not None:
            self.seq += 1
        self._sent, self._line = text, protocol.encode({"event": "state", "seq": self.seq, **state})
        for client in list(self.clients):
            client.send(self._line)

    def state_line(self) -> bytes:
        """The line with the current state, for a new client. One that the others don't have yet goes to them first: a
        number names the same state for everybody."""
        self.push()
        return self._line

    def ping(self, pid: int) -> int | None:
        """Ask the client in this process whether it follows. The state it must have by then, None when it isn't there."""
        there = [client for client in self.clients if client.pid == pid]
        for client in there:
            client.send(PING)
        return self.seq if there else None

    async def stop(self) -> None:
        if self._accepting:
            self._accepting.cancel()                   # asyncio closes a connection that it was letting in
            await asyncio.wait([self._accepting])
            self._listening.close()                    # here: a task that never got to run has no `finally`
            self._listening = self._accepting = None
        leaving = [client.transport for client in self.clients]
        for transport in leaving:
            transport.close()             # after what is still to be written
        self.clients.clear()
        await self.tasks.stop()
        # A connection is closed for good one turn of the loop after it was told to; one whose client doesn't read what
        # was written never would be. When this returns none is open: the loop may end right after it.
        await asyncio.sleep(0)
        for transport in leaving:
            transport.abort()             # nothing, for one that is closed
        await asyncio.sleep(0)
        with contextlib.suppress(OSError):
            if os.stat(self.path).st_ino == self._inode:
                self.path.unlink()
