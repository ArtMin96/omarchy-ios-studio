"""Demo: the controls commands with a made-up clipboard, orientation and restart."""
from __future__ import annotations

import asyncio
import time

from iosstudio.core.subproc import demo_delay
from iosstudio.device.demo.core import DEVICE, UDID, event
from iosstudio.device.features.controls import core as C

TURNS = ["portrait", "landscapeLeft", "portraitUpsideDown", "landscapeRight"]    # one turn left each
AWAY_S = 4


def register(reg):
    st = {"clip": "Meet at the harbour at 7", "turn": 0}

    @reg.command("clipboard.set")
    async def c_clip_set(ctx, a):
        st["clip"] = text = C.clip_text(a)
        return {"chars": len(text), "bytes": len(text.encode())}

    @reg.command("clipboard.get")
    async def c_clip_get(ctx, a):
        uti = C.TEXT_UTIS[0]
        return C.clip_view({"items": [{"types": [uti], "data": {uti: {"data": st["clip"].encode()}}}]})

    @reg.command("orientation.get")
    async def c_orientation(ctx, a):
        return {"orientation": TURNS[st["turn"]], "locked": None}

    @reg.command("orientation.rotate")
    async def c_rotate(ctx, a):
        st["turn"] = (st["turn"] + (1 if C.direction(a) == "left" else -1)) % 4
        return {"orientation": TURNS[st["turn"]], "locked": False}

    def connection(state: str, message: str) -> None:
        transport = DEVICE.get("transport") if state == "connected" else None
        event("connection", {"udid": UDID, "state": state, "transport": transport, "message": message, "detail": "",
                             "retryIn": 0, "since": time.time()})

    async def restart(ctx) -> None:
        connection("searching", "Reconnecting to your iPhone…")
        await ctx.resources.release_all("tunnel", ("tunnel",))
        await asyncio.sleep(demo_delay(AWAY_S))
        connection("connected", "Connected over USB" if DEVICE.get("transport") == "usb" else "Connected over Wi-Fi")

    @reg.command("device.restart")
    async def c_restart(ctx, a):
        busy = C.busy_with(ctx)
        if a.get("check"):
            return {"restarting": False, "busy": busy}
        C.refuse_if_busy(busy)
        ctx.bg.spawn(restart(ctx), name="demo-restart")
        return {"restarting": True, "busy": []}

    posted: list[asyncio.Queue] = []         # one per notify.observe that is waiting

    @reg.command("notify.post")
    async def c_post(ctx, a):
        name = C.note_name(a.get("name"))
        for q in posted:
            q.put_nowait(name)
        return {"name": name}

    @reg.command("notify.observe")
    async def c_observe(ctx, a):
        names, seconds = C.observe_args(a)
        events: list[dict] = []
        q: asyncio.Queue = asyncio.Queue()

        async def collect():
            while len(events) < C.OBSERVE_MAX_EVENTS:
                name = await q.get()
                if name in names:
                    events.append(C.seen(name, 0))
        posted.append(q)
        try:
            await asyncio.wait_for(collect(), seconds)
        except (asyncio.TimeoutError, TimeoutError):
            pass
        finally:
            posted.remove(q)
        return {"names": names, "seconds": seconds, "events": events, "truncated": len(events) >= C.OBSERVE_MAX_EVENTS}
