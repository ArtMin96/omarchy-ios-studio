"""sysdiagnose.start / cancel / status on the iPhone (the job itself is in core.py).

CoreDevice's diagnostics service collects the archive and answers when it is ready. The copy then goes over
AFC, through usbmux when the iPhone is on a cable (much faster than the tunnel). The archive is deleted from
the iPhone once it is here. The iPhone can't be told to stop collecting: after a cancel it may work on for a
few minutes and keeps that archive itself. Protocol: docs/deviced-protocol.md#sysdiagnose.
"""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from pymobiledevice3.exceptions import DeviceFeatureNotSupportedError, InvalidServiceError
from pymobiledevice3.remote.core_device.diagnostics_service import DiagnosticsServiceService
from pymobiledevice3.services.afc import AfcException

from iosstudio.core import appdirs
from iosstudio.device.features.files import core as files
from iosstudio.device.features.files.real import read_to
from iosstudio.device.features.sysdiagnose import core
from iosstudio.device.real.core import dlog, emit, err, reclassify, safe_name

FOLDER = appdirs.CACHE_DIR / "sysdiagnose"
ON_PHONE = "/DiagnosticLogs/sysdiagnose/"
COLLECT_S = 20 * 60
COPY_S = 60 * 60
SHOW_UP_TRIES, SHOW_UP_S = 5, 2.0     # the archive can take a moment to appear after the answer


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


async def archive_size(afc, remote: str) -> int:
    for left in range(SHOW_UP_TRIES - 1, -1, -1):
        try:
            return int((await afc.stat(remote)).get("st_size") or 0)
        except AfcException:
            if not left:
                raise
        await asyncio.sleep(SHOW_UP_S)
    raise AssertionError


async def collect(d, s, folder: Path, job: core.Job) -> dict:
    await s.ensure_ddi()
    try:
        async with s.open_service(DiagnosticsServiceService) as svc:
            made = await asyncio.wait_for(svc.capture_sysdiagnose(False), COLLECT_S)
    except (InvalidServiceError, DeviceFeatureNotSupportedError) as exc:
        raise err("unsupported", "This iPhone can't collect a sysdiagnose for iOS Studio. Reconnect it and try "
                  "again.", None, repr(exc)) from exc
    except (asyncio.TimeoutError, TimeoutError):
        raise err("sysdiagnose-timeout", "Your iPhone didn't finish the sysdiagnose in time. Keep it awake and "
                  "unlocked, and try again.") from None
    name = safe_name(made.preferred_filename)
    if not name.startswith("sysdiagnose"):
        name = f"sysdiagnose_{name}"          # what pruning looks for
    remote = ON_PHONE + made.preferred_filename
    local = folder / name
    async with crash_afc(d, s) as afc:
        size = await archive_size(afc, remote)
        core.check_space(folder, size)
        job.phase("copying", total=size)
        prog = files.Progress(lambda _name, p: job.progress(p["bytes"]), "sysdiagnose", "sysdiagnose", size, 1)
        await asyncio.wait_for(read_to(afc, remote, local, size, prog), COPY_S)
        got = local.stat().st_size
        if got != size:
            local.unlink(missing_ok=True)
            raise err("failed", "The sysdiagnose didn't arrive complete. Try again.", None, f"{got} of {size} bytes")
        removed = False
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
