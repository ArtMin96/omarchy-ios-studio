"""clipboard.set / get, orientation.get, orientation.rotate, device.restart, notify.post / observe.

Clipboard and rotation are RemoteXPC services of the developer disk image for iOS 27 and later; reading the
orientation, restarting and notifications are lockdown services every iPhone has. The clipboard is read only
when a client asks, and its text never reaches a log or an error. Protocol: docs/deviced-protocol.md#phone-controls.
"""
from __future__ import annotations

import asyncio

from pymobiledevice3.exceptions import DeviceFeatureNotSupportedError, InvalidServiceError
from pymobiledevice3.remote.core_device.orientation_service import OrientationService
from pymobiledevice3.remote.core_device.pasteboard_service import (
    POLICY_ALL_RESOLVED,
    POLICY_PROMISE_SECONDARY,
    PasteboardService,
)
from pymobiledevice3.services.notification_proxy import NotificationProxyService
from pymobiledevice3.services.springboard import SpringBoardServicesService

from iosstudio.core.output import fix
from iosstudio.device.features.controls import core as C
from iosstudio.device.real.core import classify, dlog, err, is_connection_error, reclassify

CALL_S = 15           # one quick request
SLOW_CLIP_S = 80      # a full clipboard read: some apps' copies take the iPhone about 64 s
GOING_DOWN_S = 12     # the iPhone stays reachable for a few seconds after it accepts a restart


def unsupported(s, what: str, exc: BaseException):
    """The iPhone doesn't list the service: iOS is too old, or the developer tools were only loaded after this
    connection was made (the list comes with the connection)."""
    major = str(s.info.get("ios") or "").split(".")[0]
    if major.isdigit() and int(major) >= 27:
        return err("unsupported", f"{what} isn't available on this connection. Reconnect your iPhone and try again.",
                   fix("Reconnect iPhone", "device", action="reconnect"), type(exc).__name__)
    return err("unsupported", f"{what} needs iOS 27 or later.", None, type(exc).__name__)


async def on_pasteboard(s, call, limit: float):
    """`await call(service)`. A stalled clipboard is this feature's own error, not a dropped connection, and no
    error carries anything the service sent back."""
    await s.ensure_ddi()
    try:
        async with s.open_service(PasteboardService) as board:
            return await asyncio.wait_for(call(board), limit)
    except (InvalidServiceError, DeviceFeatureNotSupportedError) as exc:
        raise unsupported(s, "The iPhone's clipboard", exc) from None
    except (asyncio.TimeoutError, TimeoutError):
        raise err("clipboard-timeout", "Your iPhone's clipboard didn't answer in time. Some apps' copies take it a "
                  "minute; try again, or copy the text from another app.") from None
    except Exception as exc:  # noqa: BLE001
        if is_connection_error(exc):
            raise
        e = classify(exc)
        if e.code == "failed":
            e = err("failed", "Your iPhone's clipboard couldn't be used.")
        raise err(e.code, e.message, e.fix, type(exc).__name__) from None


async def drop_after_restart(s, rsd) -> None:
    """The tunnel can't tell a restarted iPhone from a quiet one until the next health check: drop it once the
    iPhone is down, so the session looks for it again."""
    await asyncio.sleep(GOING_DOWN_S)
    if s.rsd is rsd:
        s.drop("the iPhone is restarting")


def register(reg):
    @reg.command("clipboard.set")
    async def c_clip_set(d, a):
        text = C.clip_text(a)
        s = d.need_session(a)
        await on_pasteboard(s, lambda board: board.set_text(text), CALL_S)
        return {"chars": len(text), "bytes": len(text.encode())}

    @reg.command("clipboard.get")
    async def c_clip_get(d, a):
        s = d.need_session(a)
        # Each item's first type only: the iPhone answers at once. Loading the others can stall its clipboard,
        # for every app, for about a minute (Notes copies), so that is only done when asked for.
        view = C.clip_view(await on_pasteboard(
            s, lambda board: board.get(data_policy=POLICY_PROMISE_SECONDARY), CALL_S))
        if view["kind"] == "slow" and a.get("full"):
            view = C.clip_view(await on_pasteboard(
                s, lambda board: board.get(data_policy=POLICY_ALL_RESOLVED), SLOW_CLIP_S))
            if view["kind"] == "slow":
                view["kind"] = "other"
        return view

    @reg.command("orientation.get")
    async def c_orientation(d, a):
        s = d.need_session(a)
        async with s.open_service(SpringBoardServicesService) as board:
            try:
                now = int(await asyncio.wait_for(board.get_interface_orientation(), CALL_S))
            except ValueError:            # a value pymobiledevice3 has no name for
                now = 0
        return {"orientation": C.ORIENTATIONS.get(now, "unknown"), "locked": None}

    @reg.command("orientation.rotate")
    async def c_rotate(d, a):
        way = C.direction(a)
        s = d.need_session(a)
        await s.ensure_ddi()
        try:
            async with s.open_service(OrientationService) as svc:
                r = await asyncio.wait_for(svc.rotate(way), CALL_S)
        except (InvalidServiceError, DeviceFeatureNotSupportedError) as exc:
            raise unsupported(s, "Rotating the iPhone", exc) from None
        locked = r.get("currentDeviceOrientationLocked")
        return {"orientation": str(r.get("currentDeviceOrientation") or "unknown"),
                "locked": None if locked is None else bool(locked)}

    @reg.command("device.restart")
    async def c_restart(d, a):
        s, rsd = await d.rsd(a)
        busy = C.busy_with(d)
        if a.get("check"):
            return {"restarting": False, "busy": busy}
        C.refuse_if_busy(busy)
        try:
            async with s.open_service(d.pmd3.DiagnosticsService) as diag:   # it goes down once this is closed
                await asyncio.wait_for(diag.restart(), CALL_S)
        except Exception as exc:  # noqa: BLE001
            raise reclassify(exc, "failed", "Your iPhone didn't accept the restart. Unlock it and try again.") from exc
        dlog("the iPhone is restarting")
        d.bg.spawn(drop_after_restart(s, rsd), name="after-restart")
        return {"restarting": True, "busy": []}

    @reg.command("notify.post")
    async def c_post(d, a):
        name = C.note_name(a.get("name"))
        s = d.need_session(a)
        async with s.open_service(NotificationProxyService) as proxy:
            await asyncio.wait_for(proxy.notify_post(name), CALL_S)
        return {"name": name}

    @reg.command("notify.observe")
    async def c_observe(d, a):
        names, seconds = C.observe_args(a)
        s = d.need_session(a)
        events: list[dict] = []

        async def collect(proxy):
            async for ev in proxy.receive_notification():
                if ev.get("Command") == "ProxyDeath":
                    return
                if ev.get("Name") in names:
                    events.append(C.seen(ev["Name"], ev.get("State")))
                    if len(events) >= C.OBSERVE_MAX_EVENTS:
                        return

        async with s.open_service(NotificationProxyService) as proxy:
            for name in names:
                await asyncio.wait_for(proxy.notify_register_dispatch(name), CALL_S)
            try:
                await asyncio.wait_for(collect(proxy), seconds)
            except (asyncio.TimeoutError, TimeoutError):
                pass
        return {"names": names, "seconds": seconds, "events": events, "truncated": len(events) >= C.OBSERVE_MAX_EVENTS}
