"""One sysdiagnose job (stdlib only, shared by real.py and demo.py) and its commands.

A sysdiagnose is iOS's own diagnostic archive: logs, crash reports, network and system state. It holds
personal data, takes the iPhone several minutes and is a few hundred MB, so it is collected only when asked,
streamed to disk in a folder only the user can read, and only the newest KEEP archives stay.

The job is a held resource (scope "tunnel") of the client that started it: sysdiagnose.cancel, that client
leaving and a dropped connection end it. A side supplies `collect(session, folder, job)`, which reports with
job.phase() / job.progress() and returns {"path", "name", "removedFromPhone"}.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import time
from pathlib import Path
from typing import Awaitable, Callable

from iosstudio.core import fileio
from iosstudio.device.protocol import DeviceError

KEY = "sysdiagnose"
KEEP = 3
MAX_BYTES = 5 << 30
SPARE_BYTES = 500 << 20          # disk space left free next to the archive
REASONS = {"released": "cancelled", "client": "client-gone", "tunnel": "tunnel-lost", "session": "tunnel-lost"}


def make_folder(folder: Path) -> None:
    """The archive folder, readable by the user only, without what an interrupted copy left behind."""
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    for part in folder.glob(".*.part"):
        with contextlib.suppress(OSError):
            part.unlink()


def check_space(folder: Path, size: int) -> None:
    st = os.statvfs(folder)
    if st.f_bavail * st.f_frsize < size + SPARE_BYTES:
        raise DeviceError("disk-full", f"This computer needs {(size + SPARE_BYTES) / 1e9:.1f} GB of free space for "
                                       "the sysdiagnose. Free some space and try again.")


class Job:
    def __init__(self, announce: Callable[[dict], None], by: str):
        self.announce = announce
        self.let_go: Callable[[], None] = lambda: None      # called before the last status when it ends by itself
        self.task: asyncio.Task | None = None
        self.stopping = False
        self.st = {"running": True, "phase": "collecting", "startedAt": time.time(), "startedBy": by, "bytes": 0,
                   "total": None}

    def status(self) -> dict:
        return {**self.st, "seconds": round((self.st.get("endedAt") or time.time()) - self.st["startedAt"], 1)}

    def _show(self, name: str, /, **more) -> None:
        self.st.update(phase=name, **more)
        self.announce(self.status())

    def check(self) -> None:
        """End the job here if stop() was called: Python 3.11's wait_for drops a cancel that comes just as its call
        is done, and the job would go on for minutes."""
        if self.stopping:
            raise asyncio.CancelledError

    def phase(self, name: str, /, **more) -> None:
        self.check()
        self._show(name, **more)

    def progress(self, done: int) -> None:
        self.phase("copying", bytes=done)

    def finish(self, phase: str, /, **more) -> None:
        """The last status; later calls (a cancel that comes after the end) change nothing."""
        if self.st["running"]:
            self._show(phase, running=False, endedAt=time.time(), **more)

    async def run(self, work: Callable[[], Awaitable[dict]], folder: Path, to_error: Callable[[BaseException], dict]) -> None:
        try:
            await asyncio.to_thread(make_folder, folder)
            out = await work()
            size = await asyncio.to_thread(os.path.getsize, out["path"])
            await asyncio.to_thread(fileio.prune, folder.glob("sysdiagnose*"), KEEP, MAX_BYTES, 1)
            self.let_go()
            self.finish("done", bytes=size, total=size, **out)
        except asyncio.CancelledError:
            raise                         # stop() says why
        except BaseException as exc:  # noqa: BLE001
            self.let_go()
            self.finish("failed", error=to_error(exc))

    async def stop(self, reason: str) -> None:
        self.stopping = True
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.wait({self.task}, timeout=8)
        self.finish("cancelled", reason=REASONS.get(reason, reason))


def register(reg, *, folder: Path, emit, session, collect, to_error) -> None:
    """sysdiagnose.start / cancel / status."""
    last: dict[str, Job | None] = {"job": None}

    def status() -> dict:
        return last["job"].status() if last["job"] else {"running": False, "phase": "idle"}

    @reg.command("sysdiagnose.start")
    async def c_start(ctx, a):
        s = await session(ctx, a)
        if ctx.resources.holders(KEY) or (last["job"] and last["job"].st["running"]):
            raise DeviceError("busy", "A sysdiagnose is already being collected.")
        client = ctx.client()
        job = Job(lambda st: emit("sysdiagnose", st), getattr(client, "name", None) or "background")
        job.let_go = lambda: ctx.resources.forget(KEY)
        last["job"] = job

        def open_() -> Job:
            job.task = asyncio.create_task(job.run(lambda: collect(s, folder, job), folder, to_error), name="sysdiagnose")
            return job

        await ctx.resources.acquire(KEY, client, open_, lambda _h, why: job.stop(why), scope="tunnel")
        job.announce(job.status())
        return job.status()

    @reg.command("sysdiagnose.cancel")
    async def c_cancel(ctx, a):
        await ctx.resources.close(KEY, "released")
        return status()

    @reg.command("sysdiagnose.status")
    async def c_status(ctx, a):
        return status()

    @reg.welcome
    def snapshot(ctx):
        return [("sysdiagnose", status())] if last["job"] and last["job"].st["running"] else []
