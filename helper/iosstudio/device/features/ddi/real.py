"""ddi.status, ddi.mount, ddi.update, devmode.status, devmode.reveal."""
from __future__ import annotations

import inspect

from iosstudio.core.output import fix
from iosstudio.device.features.ddi import core
from iosstudio.device.real.core import err


def register(reg):
    @reg.command("ddi.status")
    async def c_ddi_status(d, a):
        return await d.need_session(a).ddi_state()

    @reg.command("ddi.mount")
    async def c_ddi_mount(d, a):
        s, _ = await d.rsd(a)
        await s.ensure_ddi(wait_for_download=True)
        return await s.ddi_state()

    @reg.command("ddi.update")
    async def c_ddi_update(d, a):
        """Replace an older (or unidentified) image with the newest; mounts it when there is none."""
        s, _ = await d.rsd(a)

        async def current() -> dict:
            """ddi_state(), refusing when the mounted image can't be replaced."""
            state = await s.ddi_state()
            if state["mounted"] and state["outdated"] is not False:
                users = await core.in_use(d, s.data.get("location"))
                if users:
                    raise core.busy(users)
                if "replace" not in inspect.signature(d.pmd3.auto_mount).parameters:   # before 11.54
                    raise err("pmd3-api", "The iPhone tools are too old to update the developer image. Update them first.",
                              fix("Update", "setup", step="pymobiledevice3"))
            return state
        async with s.ddi_lock:
            state = await current()
        if state["mounted"] and state["outdated"] is False:
            return {**state, "replaced": False}
        await s.download_ddi(action="ddi-update")
        async with s.ddi_lock:      # a feature that starts now waits, then finds the new image
            state = await current()     # again: minutes may have passed, and the old image stayed usable
            if state["mounted"]:
                if state["outdated"] is False:
                    return {**state, "replaced": False}
                s.reset_dvt()       # the idle shared instruments connection runs on the old image
            return {**await s.mount_ddi(replace=state["mounted"]), "replaced": state["mounted"]}

    @reg.command("devmode.status")
    async def c_devmode_status(d, a):
        s, rsd = await d.rsd(a)
        enabled = bool(await rsd.get_developer_mode_status())
        s.info["developerMode"] = enabled
        return {"enabled": enabled}

    @reg.command("devmode.reveal")
    async def c_devmode_reveal(d, a):
        """Show the Developer Mode switch in Settings (needs lockdown: USB, or RSD if supported)."""
        s = d.need_session(a)
        if s.udid in d.usb:
            async with s.usb_lockdown() as lockdown:
                await d.pmd3.AmfiService(lockdown).reveal_developer_mode_option_in_ui()
            return {}
        rsd = await s.get_rsd()
        try:
            await d.pmd3.AmfiService(rsd).reveal_developer_mode_option_in_ui()
        except BaseException as exc:  # noqa: BLE001
            raise err("needs-usb", "To show the Developer Mode switch, plug your iPhone in with a cable once. "
                      "Or open Settings › Privacy & Security on the iPhone — the switch is at the bottom.",
                      None, repr(exc))
        return {}
