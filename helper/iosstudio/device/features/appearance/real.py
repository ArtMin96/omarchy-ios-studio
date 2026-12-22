"""appearance.get, appearance.set, appearance.release, appearance.reset on the real iPhone: CoreDevice's
configuration service (the one behind Xcode's device appearance switches). What is remembered and restored: core.py.

The service comes with Apple's developer disk image, in the ones made for iOS 27 and newer (pymobiledevice3's
remote/ddi_services.py). One connection per action, one action at a time, as pymobiledevice3's own viewer does.
"""
from __future__ import annotations

import asyncio

from pymobiledevice3.exceptions import CoreDeviceError
from pymobiledevice3.remote.core_device.configuration_service import ConfigurationService

from iosstudio.core import appdirs
from iosstudio.core.output import fix
from iosstudio.device.features.appearance import core
from iosstudio.device.real.core import dlog, emit, err

SERVICE = "com.apple.coredevice.configuration"
ACTION_S = 10
RECONNECT_WAIT_S = 300
METHODS = {"style": "user_interface_style", "textSize": "device_text_size", "increaseContrast": "increase_contrast",
           "reduceMotion": "reduce_motion", "reduceTransparency": "reduce_transparency", "showBorders": "show_borders",
           "colorFilter": "color_filter", "liquidGlass": "liquid_glass_opacity"}


async def require_service(_d, s) -> None:
    """The iPhone offers the service, mounting the developer disk image if none is. The one place that checks it."""
    rsd = await s.get_rsd()

    def offered() -> bool:
        try:
            return bool(rsd.get_service_port(SERVICE))
        except Exception as exc:  # noqa: BLE001
            if type(exc).__name__ in ("InvalidServiceError", "DeveloperDiskImageServiceError"):
                return False
            raise
    if offered():
        return
    await s.ensure_ddi()          # raises for Developer Mode off, a locked phone or no internet
    if not offered():             # a tunnel lists the services from when it connected
        raise err("appearance-unavailable", "Your iPhone isn't offering its appearance switches yet. Reconnect and try "
                  "again. If that doesn't help, restart the iPhone, so iOS Studio can load Apple's newest developer "
                  "tools onto it.", fix("Reconnect", "device", action="reconnect"))


class Phone:
    @staticmethod
    async def _call(s, method: str, *args):
        async with s.open_service(ConfigurationService) as svc:
            try:
                return await asyncio.wait_for(getattr(svc, method)(*args), ACTION_S)
            except (CoreDeviceError, KeyError) as exc:   # KeyError: an answer without the value
                raise core.Unsupported(f"{method}: {exc!r}") from exc

    async def read(self, s, key: str):
        value = await self._call(s, f"get_{METHODS[key]}")
        if key == "colorFilter":
            kind = value.get("filterType")
            return {"enabled": bool(value.get("enabled")), "type": kind.get("name") if isinstance(kind, dict) else None,
                    "intensity": value.get("intensity")}
        return value

    async def write(self, s, key: str, value) -> None:
        args = (value,)
        if key == "colorFilter":
            args = (value["enabled"], value.get("type"), value.get("intensity"))
        await self._call(s, f"set_{METHODS[key]}", *args)


async def connected(s) -> None:
    await asyncio.wait_for(s.connected.wait(), RECONNECT_WAIT_S)
    if s.closing:
        raise asyncio.CancelledError


def register(reg):
    ap = core.Appearance(Phone(), core.Store(appdirs.STATE_DIR / "appearance"),
                         session=lambda d, a: d.need_session(a), ready=require_service, connected=connected,
                         emit=emit, log=dlog)
    core.register(reg, ap)

    @reg.info
    def info(d, s):
        ap.recover(d, s)
        return {"appearanceChanged": len(ap.store.load(s.udid)["original"])}
