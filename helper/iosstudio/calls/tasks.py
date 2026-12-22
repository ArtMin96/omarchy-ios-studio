"""The lifetime of the listener's background tasks."""
from __future__ import annotations

import asyncio
import functools
import logging
import traceback
from pathlib import Path
from typing import Callable, Coroutine

log = logging.getLogger("calls")


def where(exc: BaseException) -> str:
    """An exception for the log: its type and the lines it came from, without its text (it could quote a caller)."""
    frames = traceback.extract_tb(exc.__traceback__)[-4:]
    return f"{type(exc).__name__} at " + " < ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(frames))


class Tasks:
    """Keeps each task until it ends, then logs its error and runs `over(task)`.

    What has to happen after a task belongs in `over`, not in a `finally` of its coroutine: a task that is cancelled
    before its first step never enters the coroutine, so no `finally` runs."""

    def __init__(self):
        self._all: set[asyncio.Task] = set()

    def __len__(self) -> int:
        return len(self._all)

    def start(self, coro: Coroutine, over: Callable[[asyncio.Task], None] | None = None, waited: bool = False) -> asyncio.Task:
        """`waited`: somebody awaits the task and gets its error."""
        task = asyncio.ensure_future(coro)
        self._all.add(task)
        task.add_done_callback(functools.partial(self._ended, over, waited))
        return task

    def _ended(self, over: Callable[[asyncio.Task], None] | None, waited: bool, task: asyncio.Task) -> None:
        self._all.discard(task)
        if not task.cancelled() and (error := task.exception()) and not waited:
            log.error("task: %s", where(error))
        if over:
            over(task)

    async def stop(self) -> None:
        """Cancel them and wait until all have ended."""
        while self._all:
            for task in self._all:
                task.cancel()
            await asyncio.wait(self._all)
            await asyncio.sleep(0)              # `over` of each, which may have started another
