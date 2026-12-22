"""Demo: sysdiagnose.start / cancel / status with a small made-up archive."""
from __future__ import annotations

import asyncio
import io
import tarfile
import time

from iosstudio.core.subproc import demo_delay
from iosstudio.device import protocol
from iosstudio.device.demo.core import DIR, event
from iosstudio.device.features.sysdiagnose import core

SHOWN_BYTES = 312 << 20      # what the progress claims
STEPS = 16


async def collect(_s, folder, job) -> dict:
    await asyncio.sleep(demo_delay(6))
    job.phase("copying", total=SHOWN_BYTES)
    for i in range(1, STEPS + 1):
        await asyncio.sleep(demo_delay(0.4))
        job.progress(SHOWN_BYTES * i // STEPS)
    name = time.strftime("sysdiagnose_%Y.%m.%d_%H-%M-%S_0000_iPhone-OS_iPhone_24B115.tar.gz")
    note = b"Demo mode: a real sysdiagnose has the iPhone's logs and crash reports here.\n"
    with tarfile.open(folder / name, "w:gz") as tar:
        info = tarfile.TarInfo("README.txt")
        info.size = len(note)
        tar.addfile(info, io.BytesIO(note))
    return {"path": str(folder / name), "name": name, "removedFromPhone": True}


def register(reg):
    async def session(ctx, a):
        return None
    core.register(reg, folder=DIR / "sysdiagnose", emit=event, session=session, collect=collect,
                  to_error=protocol.error_json)
