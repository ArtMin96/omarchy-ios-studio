"""Demo: ddi.status, ddi.mount, ddi.update, devmode.status, devmode.reveal.

IOSSTUDIO_DEMO_DDI=old starts with an older image and =none with no image, to try the update and the first load.
IOSSTUDIO_DEMO_FAIL=ddi makes the download fail halfway."""
from __future__ import annotations

import asyncio
import os

from iosstudio.core.output import fix
from iosstudio.core.subproc import demo_delay
from iosstudio.device.demo.core import INFO, UDID, event
from iosstudio.device.features.ddi import core
from iosstudio.device.protocol import DeviceError

LATEST = INFO["ddiBuild"]
OLD = "27A5228h"
BYTES = 19_700_000
STEPS = 16


def _set(build: str) -> None:
    INFO.update(ddiMounted=bool(build), ddiBuild=build or None, ddiOutdated=build != LATEST if build else None)


def status(ctx, a) -> dict:
    return {"mounted": INFO["ddiMounted"], "build": INFO["ddiBuild"] or "", "latest": LATEST,
            "outdated": INFO["ddiOutdated"]}


class Progress:
    """The same `ddiProgress` events as the real daemon's ImageDownload."""

    def __init__(self):
        self.last: dict = {}
        self.lock = asyncio.Lock()      # a second request waits for the first, then finds the image

    def publish(self, phase: str, **data) -> None:
        self.last = {"phase": phase, **data}
        event("ddiProgress", self.last)

    def snapshot(self) -> list:
        return [("ddiProgress", self.last)] if self.last.get("phase") in ("downloading", "installing") else []

    async def download(self, action: str) -> None:
        self.publish("downloading", bytes=0, total=0)
        for i in range(1, STEPS + 1):
            await asyncio.sleep(demo_delay(0.5))
            if os.environ.get("IOSSTUDIO_DEMO_FAIL") == "ddi" and i > STEPS // 2:
                e = DeviceError("ddi-download", "Couldn't download the developer image: this computer seems to be offline. "
                                "Check its internet connection.", fix("Try again", "device", action=action))
                self.publish("failed", error=e.to_json())
                raise e
            self.publish("downloading", bytes=BYTES * i // STEPS, total=BYTES)
        self.publish("downloaded")

    async def install(self) -> None:
        self.publish("installing", udid=UDID)
        await asyncio.sleep(demo_delay(4))
        _set(LATEST)
        self.publish("installed", udid=UDID)
        event("deviceInfo", {"udid": UDID, "ddiMounted": True, "ddiBuild": LATEST, "ddiOutdated": False})


def register(reg):
    _set({"old": OLD, "none": ""}.get(os.environ.get("IOSSTUDIO_DEMO_DDI", ""), LATEST))
    progress = Progress()
    reg.welcome(lambda ctx: progress.snapshot())
    reg.command("ddi.status", status)
    reg.command("devmode.status", lambda ctx, a: {"enabled": True})
    reg.command("devmode.reveal", lambda ctx, a: {})

    async def run(ctx, action: str) -> None:
        try:
            await progress.download(action)
            users = await core.in_use(ctx, INFO.get("location")) if INFO["ddiMounted"] else []
            if users:       # started while it downloaded
                raise core.busy(users)
            await progress.install()
        except asyncio.CancelledError:
            progress.publish("cancelled")
            raise

    @reg.command("ddi.mount")
    async def mount(ctx, a):
        async with progress.lock:
            if not INFO["ddiMounted"]:
                await run(ctx, "ddi")
        return status(ctx, a)

    @reg.command("ddi.update")
    async def update(ctx, a):
        async with progress.lock:
            replaced = INFO["ddiMounted"]
            if INFO["ddiOutdated"] is False:
                return {**status(ctx, a), "replaced": False}
            users = await core.in_use(ctx, INFO.get("location")) if replaced else []
            if users:
                raise core.busy(users)
            await run(ctx, "ddi-update")
            return {**status(ctx, a), "replaced": replaced}
