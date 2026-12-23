"""The popup's process (`qs -n -p <repo>/calls.qml`): started with a call, restarted when it crashes, ended after.

One at a time, in its own process group, its output thrown away (it could show a number). It quits by itself after the
last call. When the user closes it, it first says which calls it showed (`hide`), then quits: those stay hidden until they
end. The exit alone couldn't tell a call the user saw from one that came while the process was ending.

A popup that hangs would leave dead buttons, or an old caller, on the screen. So while a call is there it is asked every
PING_EVERY seconds which state it shows; one that doesn't answer, or shows an old state, is ended and counts as crashed.
One whose connection ended and that doesn't connect again is in the same place, and ends the same way.
It always speaks this version's protocol: it never outlives its listener, which only changes its code between calls.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
from typing import Any, Awaitable, Callable, Sequence

from iosstudio.calls import protocol
from iosstudio.calls.protocol import Refused
from iosstudio.calls.tasks import Tasks

log = logging.getLogger("calls")

RESTARTS = 2            # per run of calls, after a crash
RESTART_PAUSE = 0.3     # what made it crash (a compositor that restarts, say) gets a moment to pass
LINGER = 10.0           # seconds the popup may stay after the last call (its closing animation is far shorter)
TERM_GRACE = 2.0        # to close its window; one that hangs doesn't hear SIGTERM
# Seconds. Measured with the real popup (8 cores, Qt 6.12): an answer takes 1 ms, at most 0.2 s with 24 busy loops beside it
# and a quarter of its memory swapped out; until it connects 0.5 s, at most 3 s. It may take 3 s more to show itself, or it gives up.
# The clock stands still while the computer sleeps.
PING_EVERY, ANSWER_TIME, START_TIME = 2.0, 4.0, 10.0
HEALTHY = 60.0          # seconds of answers after which earlier crashes and hangs don't count any more
# Quickshell 0.3.2: its crash handler starts the config again inside the crashed process, next to a crash report window
# (crash/handler.cpp), so we would never see the crash and our limit wouldn't count. Without it a crash ends the process.
# The other two: no reload while iOS Studio's files are being updated, and no window about a reload.
QUICKSHELL = {"QS_DISABLE_CRASH_HANDLER": "1", "QS_DISABLE_FILE_WATCHER": "1", "QS_NO_RELOAD_POPUP": "1"}


class Popup:
    """`update(call_ids)` with the calls that are there, after every change went out. `give_up()` tells the user another
    way. `ping(pid)` asks that process for `alive` and says which state it has to have by then; None: it isn't connected.
    Without `argv` (a demo) no popup is started."""

    def __init__(self, argv: Sequence[str] | None, give_up: Callable[[], Awaitable[None]], ping: Callable[[int], int | None],
                 env: dict[str, str] | None = None):
        self.argv = list(argv or ())
        self.ping = ping
        self.handlers = {"hide": self.hide, "alive": self.alive}
        self.env = {**os.environ, **QUICKSHELL, **(env or {})}
        self.give_up = give_up
        self.calls: frozenset[str] = frozenset()
        self.hidden: set[str] = set() # calls the user doesn't want to see
        self.crashes = 0
        self.tasks = Tasks()
        self.task: asyncio.Task | None = None
        self.proc: asyncio.subprocess.Process | None = None
        self.lingering: asyncio.TimerHandle | None = None
        self.closed = not argv
        self._started = 0.0                             # when this process was
        self._expected = 0                              # the state it has to know of
        self._deadline: asyncio.TimerHandle | None = None       # for the answer that is missing
        self._next: asyncio.TimerHandle | None = None   # the next question

    def update(self, calls: frozenset[str]) -> None:
        new = calls - self.calls
        if calls and not self.calls:
            self.crashes = 0
        self.calls = calls
        self.hidden &= calls
        if self.closed:
            return
        if calls:
            if self.lingering:
                self.lingering.cancel()
                self.lingering = None
            if new and self.task is None and self.crashes <= RESTARTS:
                self._run()
            elif new:
                self._ask()                     # at once: its buttons have to work for this one too
        elif self.task and not self.lingering:
            self.lingering = asyncio.get_running_loop().call_later(LINGER, self._overstayed)

    # ---------------------------------------------------------------- what the popup says (protocol: hide, alive)

    async def hide(self, msg: dict, _reply: dict, _client: Any) -> dict:
        """The user closed it while it showed these calls. Those that are over by now don't matter."""
        calls = msg.get("calls")
        if not isinstance(calls, list) or len(calls) > protocol.MAX_CALLS or not all(isinstance(c, str) for c in calls):
            raise Refused("bad-args", "Which calls are missing.")
        self.hidden |= self.calls & set(calls)
        return {}

    async def alive(self, msg: dict, _reply: dict, client: Any) -> dict:
        """The answer to a ping."""
        if type(msg.get("seq")) is not int:
            raise Refused("bad-args", "Which state is missing.")
        if self.proc and client.pid == self.proc.pid and msg["seq"] >= self._expected and self._deadline:
            loop = asyncio.get_running_loop()
            self._forget_timers()
            self._next = loop.call_later(PING_EVERY, self._ask)
            if loop.time() - self._started > HEALTHY:
                self.crashes = 0
        return {}

    def connected(self, pid: int) -> None:
        """A new popup asks for the state before it shows anything: its first answer has the whole START_TIME."""
        if self.proc and pid == self.proc.pid:
            if self._deadline:
                self._expected = self.ping(pid) or 0
            else:
                self._ask()

    # ---------------------------------------------------------------- does it follow?

    def _ask(self) -> None:
        """One question at a time: while an answer is missing, a new call doesn't raise what is expected of it. A popup
        that isn't connected any more shows an old state and its buttons do nothing: it has the same time to come back
        (`connected` asks it then) and to answer."""
        if self._deadline or not self.proc or not self.calls:
            return
        self._forget_timers()
        self._expected = self.ping(self.proc.pid) or 0
        self._deadline = asyncio.get_running_loop().call_later(ANSWER_TIME, self._hangs)

    def _hangs(self) -> None:
        self._deadline = None
        log.warning("popup: doesn't answer, ending it")
        self._signal(signal.SIGKILL)

    def _forget_timers(self) -> None:
        for timer in (self._deadline, self._next):
            if timer:
                timer.cancel()
        self._deadline = self._next = None

    # ---------------------------------------------------------------- the process

    def _run(self) -> None:
        self.task = self.tasks.start(self._supervise(), self._over)

    def _over(self, _task: asyncio.Task) -> None:
        self.task = None
        if self.lingering:
            self.lingering.cancel()
            self.lingering = None

    def _overstayed(self) -> None:
        self.lingering = None
        if not self.calls and self.proc:
            log.warning("popup: still there %g s after the last call, ending it", LINGER)
            self._signal(signal.SIGTERM)
            self.lingering = asyncio.get_running_loop().call_later(TERM_GRACE, self._signal, signal.SIGKILL)

    def _signal(self, sig: int) -> None:
        if self.proc and self.proc.returncode is None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.proc.pid, sig)

    async def _supervise(self) -> None:
        while self.calls - self.hidden and not self.closed:
            started_with = self.calls
            try:
                self.proc = await asyncio.create_subprocess_exec(
                    *self.argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL, env=self.env, start_new_session=True)
            except OSError:
                log.error("popup: %s can't be started", os.path.basename(self.argv[0]))
                self.crashes = RESTARTS + 1
                return await self.give_up()
            loop = asyncio.get_running_loop()
            self._started, self._expected = loop.time(), 0
            self._deadline = loop.call_later(START_TIME, self._hangs)
            if self.ping(self.proc.pid) is not None:        # it was faster than we are
                self.connected(self.proc.pid)
            try:
                code = await self.proc.wait()
            except asyncio.CancelledError:
                await self._end()
                raise
            finally:
                self._forget_timers()
            self._signal_group_leftovers()
            self.proc = None
            wanted = self.calls - self.hidden
            if not wanted or self.closed:
                return
            if wanted - started_with:        # it was on its way out while this one came in
                continue
            self.crashes += 1
            log.warning("popup: ended with %d during a call", code)
            if self.crashes > RESTARTS:
                return await self.give_up()
            await asyncio.sleep(RESTART_PAUSE)

    def _signal_group_leftovers(self) -> None:
        """Children the popup left in its process group (it is gone, so the group is theirs alone)."""
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.proc.pid, signal.SIGKILL)

    async def _end(self) -> None:
        self._signal(signal.SIGTERM)
        try:
            async with asyncio.timeout(TERM_GRACE):
                await self.proc.wait()
        except TimeoutError:
            self._signal(signal.SIGKILL)
            await self.proc.wait()
        self._signal_group_leftovers()
        self.proc = None

    async def stop(self) -> None:
        self.closed = True
        await self.tasks.stop()
