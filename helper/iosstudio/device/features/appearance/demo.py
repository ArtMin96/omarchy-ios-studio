"""Demo: appearance.get, appearance.set, appearance.release, appearance.reset on a made-up iPhone. The same rules as
the real one (core.py); its settings and what is remembered about them live in memory."""
from __future__ import annotations

import asyncio
import types

from iosstudio.device.demo.core import UDID, event
from iosstudio.device.features.appearance import core


class Phone:
    def __init__(self):
        self.values = {"style": "light", "textSize": "large", "increaseContrast": False, "reduceMotion": False,
                       "reduceTransparency": False, "showBorders": False,
                       "colorFilter": {"enabled": False, "type": None, "intensity": None}, "liquidGlass": 1.0}

    async def read(self, _s, key: str):
        return self.values[key]

    async def write(self, _s, key: str, value) -> None:
        await asyncio.sleep(0.05)
        self.values[key] = value


async def _nothing(*_a) -> None:
    pass


def register(reg):
    s = types.SimpleNamespace(udid=UDID)
    ap = core.Appearance(Phone(), core.Store(None), session=lambda d, a: s, ready=_nothing, connected=_nothing,
                         emit=event, log=reg.log)
    core.register(reg, ap)

    @reg.info
    def info(d, _s):
        return {"appearanceChanged": len(ap.store.load(UDID)["original"])}
