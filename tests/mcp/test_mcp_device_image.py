"""ios_device_prepare(update_image=true) and the battery and image fields of ios_device_info, against a fake device
daemon that answers like docs/deviced-protocol.md."""
from __future__ import annotations

import asyncio

from iosstudio_mcp.backends import device as DEVICE
from iosstudio_mcp.tools import device as DEV
from support.mcp_harness import ToolCase, err

OLD = {"mounted": True, "build": "27A5228h", "latest": "27C47", "outdated": True}
NEW = {"mounted": True, "build": "27C47", "latest": "27C47", "outdated": False}


class DeveloperImage(ToolCase):
    BUDGET = 2.5

    def phone(self, status, **replies):
        self.daemon.replies.update({"devmode.status": (0, {"enabled": True}), "ddi.status": (0, status),
                                    **{k.replace("_", "."): (0, v) for k, v in replies.items()}})

    async def test_an_older_image_is_reported_and_kept(self):
        self.phone(OLD)
        res = await self.data(DEV, "ios_device_prepare")
        self.assertTrue(res["ready"])
        self.assertEqual((res["ddi_build"], res["ddi_outdated"]), ("27A5228h", True))
        self.assertIn("update_image=true", " ".join(res["next_steps"]))
        self.assertEqual(self.daemon.count("ddi.update") + self.daemon.count("ddi.mount"), 0)

    async def test_update_image(self):
        self.phone(OLD, ddi_update={**NEW, "replaced": True})
        res = await self.data(DEV, "ios_device_prepare", update_image=True)
        self.assertEqual((res["ready"], res["ddi_build"], res["ddi_outdated"]), (True, "27C47", False))
        self.assertIn("Replaced the developer disk image with the newest.", res["actions"])
        self.phone(NEW)
        await self.data(DEV, "ios_device_prepare", update_image=True)       # nothing to do
        self.assertEqual(self.daemon.count("ddi.update"), 1)

    async def test_a_refusal_names_the_tools_that_end_it(self):
        self.phone(OLD, ddi_update=err("busy", "Updating the developer image would cut off the debugger."))
        text = await self.error(DEV, "ios_device_prepare", update_image=True)
        self.assertIn("cut off the debugger", text)
        self.assertIn("ios_debug_session_end", text)

    async def test_a_slow_download_shows_its_progress_and_is_joined(self):
        self.phone({**OLD, "mounted": False}, ddi_mount=NEW)
        self.daemon.replies["ddi.mount"] = (self.BUDGET + 0.4, NEW)
        call = asyncio.ensure_future(self.data(DEV, "ios_device_prepare"))
        await self.until(lambda: self.daemon.count("ddi.mount") == 1)
        self.daemon.emit("ddiProgress", {"phase": "downloading", "bytes": 8_200_000, "total": 19_700_000})
        res = await call
        self.assertEqual(res["actions"], ["Still downloading the developer disk image: 8.2 of 19.7 MB (41%)."])
        self.assertTrue(res["mount_job_id"])
        self.assertIsNone(res.get("ddi_mounted"))
        self.assertIn("call ios_device_prepare again", " ".join(res["next_steps"]))
        self.assertTrue((await self.data(DEV, "ios_device_prepare"))["ready"])
        self.assertEqual(self.daemon.count("ddi.mount"), 1)

    async def test_progress_lines(self):
        line = lambda **p: DEVICE.ddi_detail(p)[1]  # noqa: E731
        self.assertEqual(line(phase="downloading", bytes=0, total=0), "downloading the developer disk image")
        self.assertIn("(99%)", line(phase="downloading", bytes=5, total=5))
        self.assertIn("installing", line(phase="installing"))

    async def test_download_errors_say_what_to_do(self):
        self.phone({**OLD, "mounted": False}, ddi_mount=err("ddi-download", "Couldn't download the developer image: "
                                                             "this computer seems to be offline."))
        text = await self.error(DEV, "ios_device_prepare")
        self.assertIn("internet connection, not the iPhone", text)
        self.daemon.replies["screenshot"] = (0, err("ddi-downloading", "iOS Studio is downloading the developer image "
                                                    "for your iPhone (40%). Try again when it's done."))
        text = await self.error(DEV, "ios_screenshot")
        self.assertIn("(40%)", text)
        self.assertIn("Call ios_device_prepare", text)

    async def test_device_info_has_the_battery_temperature_when_the_phone_says(self):
        info = {"udid": "u", "battery": {"level": 80, "temperature": 29.4}, "ddiMounted": True, "ddiOutdated": True}
        self.daemon.replies["device.info"] = (0, info)
        res = await self.data(DEV, "ios_device_info")
        self.assertEqual((res["battery_temperature_c"], res["ddi_outdated"]), (29.4, True))
        info["battery"]["temperature"] = None
        self.assertIsNone((await self.data(DEV, "ios_device_info")).get("battery_temperature_c"))
