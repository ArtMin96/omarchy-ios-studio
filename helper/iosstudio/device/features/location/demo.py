"""Demo: the location commands of core.py on the made-up iPhone. Routes are read and played for real."""
from __future__ import annotations

from iosstudio.device import protocol
from iosstudio.device.demo.core import INFO, UDID, event
from iosstudio.device.features.location import core


class DemoPhone:
    emit = staticmethod(event)

    async def session(self, ctx, a):
        return None

    async def put(self, s, lat: float, lon: float) -> None:
        pass

    async def clear(self, s) -> None:
        pass

    def note(self, s, place: dict | None) -> None:
        INFO["location"] = place
        event("deviceInfo", {"udid": UDID, "location": place})

    def error(self, exc: BaseException) -> dict:
        return protocol.error_json(exc)


def register(reg):
    core.register(reg, DemoPhone())
