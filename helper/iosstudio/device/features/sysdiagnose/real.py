"""sysdiagnose.start / cancel / status on the iPhone (the job itself is in core.py).

CoreDevice's diagnostics service collects the archive and answers when it is ready. The copy then goes over
AFC, through usbmux when the iPhone is on a cable (much faster than the tunnel). The archive is deleted from
the iPhone once all of it is here, which only the size in that answer can tell: without one it stays there.
The iPhone can't be told to stop collecting: after a cancel it may work on for a few minutes and keeps that
archive itself. Protocol: docs/deviced-protocol.md#sysdiagnose.
"""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from pymobiledevice3.remote.core_device.diagnostics_service import DiagnosticsServiceService
from pymobiledevice3.services.afc import AfcException

from iosstudio.core import appdirs
from iosstudio.device.features.files import core as files
from iosstudio.device.features.files.real import read_to
from iosstudio.device.features.sysdiagnose import core
from iosstudio.device.real.core import dlog, emit, err, reclassify, safe_name

FOLDER = appdirs.CACHE_DIR / "sysdiagnose"
SERVICE = "com.apple.coredevice.diagnosticsservice"
ON_PHONE = "/DiagnosticLogs/sysdiagnose/"
COLLECT_S = 20 * 60
COPY_S = 60 * 60
SHOW_UP_TRIES, SHOW_UP_S = 15, 2.0    # the archive can take a moment to be all there after the answer


@contextlib.asynccontextmanager
async def crash_afc(d, s):
    """The crash report folder over AFC: through usbmux when the cable is in, else through the tunnel."""
    async with contextlib.AsyncExitStack() as stack:
        provider = await s.get_rsd()
        if s.udid in d.usb:
            try:
                provider = await stack.enter_async_context(s.usb_lockdown())
            except Exception as exc:  # noqa: BLE001 - the tunnel works too
                dlog(f"sysdiagnose: no usbmux connection ({exc!r}); copying through the tunnel")
        manager = await stack.enter_async_context(d.pmd3.CrashReportsManager(provider))
        yield manager.afc


async def archive_size(afc, remote: str, announced: int) -> int:
    """Its size once that is `announced`, or stays the same when nothing was announced (0)."""
    size = 0
    for left in range(SHOW_UP_TRIES - 1, -1, -1):
        before = size
        try:
            size = int((await afc.stat(remote)).get("st_size") or 0)
        except AfcException:
            if not left:
                raise
        if size and size == (announced or before):
            return size
        if left:
            await asyncio.sleep(SHOW_UP_S)
    raise incomplete(f"{size} of {announced or 'unknown'} bytes on the iPhone")


def incomplete(detail: str):
    return err("sysdiagnose-incomplete", "The sysdiagnose didn't arrive complete, so it was left on your iPhone. Try "
               "again.", None, detail)


async def collect(d, s, folder: Path, job: core.Job) -> dict:
    await s.require_ddi_service(SERVICE, "collecting a sysdiagnose")
    try:
        async with s.open_service(DiagnosticsServiceService) as svc:
            job.check()
            made = await asyncio.wait_for(svc.capture_sysdiagnose(False), COLLECT_S)
    except (asyncio.TimeoutError, TimeoutError):
        raise err("sysdiagnose-timeout", "Your iPhone didn't finish the sysdiagnose in time. Keep it awake and "
                  "unlocked, and try again.") from None
    name = safe_name(made.preferred_filename)
    if not name.startswith("sysdiagnose"):
        name = f"sysdiagnose_{name}"          # what pruning looks for
    remote = ON_PHONE + made.preferred_filename
    # fileTransfer.expectedLength, the archive's length. pymobiledevice3 passes it on unchecked (0 too); without
    # one its call has failed by now.
    announced = made.file_size if isinstance(made.file_size, int) and made.file_size > 0 else 0
    local = folder / name
    async with crash_afc(d, s) as afc:
        size = await archive_size(afc, remote, announced)
        core.check_space(folder, size)
        job.phase("copying", total=size)
        prog = files.Progress(lambda _name, p: job.progress(p["bytes"]), "sysdiagnose", "sysdiagnose", size, 1)
        await asyncio.wait_for(read_to(afc, remote, local, size, prog), COPY_S)
        got = local.stat().st_size
        if got != size:
            local.unlink(missing_ok=True)
            raise incomplete(f"{got} of {size} bytes copied")
        removed = False
        if announced:
            with contextlib.suppress(Exception):
                removed = bool(await asyncio.wait_for(afc.rm_single(remote, force=True), 20))
    return {"path": str(local), "name": name, "removedFromPhone": removed}


def register(reg):
    ctx: dict = {}

    async def session(d, a):
        ctx["d"] = d
        s, _ = await d.rsd(a)
        return s

    def to_error(exc: BaseException) -> dict:
        dlog(f"sysdiagnose failed: {exc!r}")
        if isinstance(exc, AfcException):       # an OSError, but not a dropped link
            return err("failed", "Your iPhone didn't hand over the sysdiagnose. Try again.", None, str(exc)).to_json()
        return reclassify(exc, "failed", "Your iPhone couldn't collect the sysdiagnose. Try again.").to_json()

    core.register(reg, folder=FOLDER, emit=emit, session=session, to_error=to_error,
                  collect=lambda s, folder, job: collect(ctx["d"], s, folder, job))
