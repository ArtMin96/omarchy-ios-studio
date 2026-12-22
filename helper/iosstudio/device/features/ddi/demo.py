"""Demo: ddi.status, ddi.mount, ddi.update, devmode.status, devmode.reveal.

IOSSTUDIO_DEMO_DDI=old starts with an older image, to try the update."""
from __future__ import annotations

import asyncio
import os

from iosstudio.core.subproc import demo_delay
from iosstudio.device.demo.core import INFO, UDID, event
from iosstudio.device.features.ddi import core

LATEST = INFO["ddiBuild"]
OLD = "27A5228h"


def _set(build: str) -> None:
    INFO.update(ddiBuild=build, ddiOutdated=build != LATEST)


def status(ctx, a) -> dict:
    return {"mounted": True, "build": INFO["ddiBuild"], "latest": LATEST, "outdated": INFO["ddiOutdated"]}


def register(reg):
    _set(OLD if os.environ.get("IOSSTUDIO_DEMO_DDI") == "old" else LATEST)
    reg.command("ddi.status", status)
    reg.command("ddi.mount", status)
    reg.command("devmode.status", lambda ctx, a: {"enabled": True})
    reg.command("devmode.reveal", lambda ctx, a: {})

    @reg.command("ddi.update")
    async def update(ctx, a):
        if not INFO["ddiOutdated"]:
            return {**status(ctx, a), "replaced": False}
        users = await core.in_use(ctx, INFO.get("location"))
        if users:
            raise core.busy(users)
        await asyncio.sleep(demo_delay(2))
        _set(LATEST)
        event("deviceInfo", {"udid": UDID, "ddiMounted": True, "ddiBuild": LATEST, "ddiOutdated": False})
        return {**status(ctx, a), "replaced": True}
