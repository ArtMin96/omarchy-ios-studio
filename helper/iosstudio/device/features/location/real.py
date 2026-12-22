"""location.set / clear and GPX routes (location.check / play / speed / stop / route) through DVT
LocationSimulation; the commands themselves are in core.py.

A place set with location.set is global state: it stays until it's cleared or until the daemon's DVT
connection closes (iOS then goes back to the real position), whichever client set it. A route belongs to the
client that plays it."""
from __future__ import annotations

import asyncio

from iosstudio.device.features.location import core
from iosstudio.device.real.core import classify, dlog, emit, err

KEY = "location"
SET_S = 10     # one simulate / stop call


class RealPhone:
    emit = staticmethod(emit)

    async def session(self, d, a):
        s, _ = await d.rsd(a)
        return s

    async def _call(self, s, name: str, *args) -> None:
        async def go():
            loc = await s.dvt_instrument(KEY, s.pmd3.LocationSimulation)
            async with s.dvt_lock:
                await asyncio.wait_for(getattr(loc, name)(*args), SET_S)
        await s.dvt_retry(go, err("failed", "Couldn't change the simulated location."))

    async def put(self, s, lat: float, lon: float) -> None:
        await self._call(s, "set", lat, lon)

    async def clear(self, s) -> None:
        await self._call(s, "clear")

    def note(self, s, place: dict | None) -> None:
        s.data[KEY] = place
        emit("deviceInfo", {"udid": s.udid, "location": place})

    def error(self, exc: BaseException) -> dict:
        dlog(f"location: the route stopped: {exc!r}")
        return classify(exc).to_json()


def register(reg):
    phone = RealPhone()
    core.register(reg, phone)

    @reg.on_tunnel_drop
    def dropped(d, s):
        if s.data.get(KEY):          # simulated over the connection that just closed: the real one is back
            phone.note(s, None)

    @reg.info
    def info(d, s):
        return {"location": s.data.get(KEY)}
