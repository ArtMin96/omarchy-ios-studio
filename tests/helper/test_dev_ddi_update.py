"""Replacing an outdated developer disk image: ddi.update, Session.require_ddi_service and the build order.

    .venv/bin/pytest -q tests/helper/test_dev_ddi_update.py
"""
from __future__ import annotations

import asyncio
import types
import unittest
from unittest import mock

from helper.test_dev_ddi_profiles import CURRENT, UDID, DemoHarness, RealHarness
from iosstudio.core.output import HelperError

HID = "com.apple.coredevice.hid.universalhidservice"
TABLE = types.SimpleNamespace(DDI_BUILDS=["17E5179g", "27A5228h", "27B52", "27C47"], DDI_SERVICES={HID: ("27A5194q", None)},
                              ddi_includes=lambda name, build: build.startswith("27"))


class Harness(RealHarness):
    async def asyncSetUp(self):
        await self.setup_real()
        self.s = self.connect()
        self.phone.mounted, self.phone.build = True, "17E5179g"
        self.d.pmd3.ddi_services = TABLE
        phone = self.phone

        class Rsd:                       # the phone's service list, as a new connection reads it
            def __init__(self, address, open_connection=None):
                self.args = (address, open_connection)

            async def connect(self):
                phone.calls.append("handshake")
                self.peer_info = {"Services": {HID: {"Port": "1"}} if phone.build in phone.has_hid else {}}

            async def close(self):
                pass
        phone.has_hid = {"27C47"}
        self.d.pmd3.RemoteServiceDiscoveryService = Rsd
        self.s.rsd.service = types.SimpleNamespace(address=("fd00::2", 1))
        self.s.rsd.open_connection = None
        self.s.rsd.peer_info = {"Services": {}}
        sleep = asyncio.sleep
        p = mock.patch.object(self.daemon_mod.asyncio, "sleep", lambda s: sleep(0))
        p.start()
        self.addCleanup(p.stop)

    def device_info(self) -> dict:
        """The last `deviceInfo` event."""
        return [data for name, data in self.events if name == "deviceInfo"][-1]

    async def fails(self, awaitable) -> HelperError:
        with self.assertRaises(HelperError) as cm:
            await awaitable
        return cm.exception


class Update(Harness, unittest.IsolatedAsyncioTestCase):
    async def test_an_outdated_image_is_replaced(self):
        self.assertTrue((await self.d.dispatch("ddi.status", {}))["outdated"])
        self.assertEqual(await self.d.dispatch("ddi.update", {}), {**CURRENT, "replaced": True})
        self.assertIn("replace", self.phone.calls)
        self.assertEqual(self.device_info(), {"udid": UDID, "ddiMounted": True, "ddiBuild": "27C47",
                                              "ddiOutdated": False})
        self.phone.calls.clear()
        self.assertEqual(await self.d.dispatch("ddi.update", {}), {**CURRENT, "replaced": False})
        self.assertNotIn("replace", self.phone.calls)

    async def test_none_mounted_is_a_plain_mount(self):
        self.phone.mounted = False
        self.assertEqual(await self.d.dispatch("ddi.update", {}), {**CURRENT, "replaced": False})
        self.assertIn("auto_mount", self.phone.calls)

    async def test_nothing_else_replaces_it(self):
        await self.d.dispatch("ddi.mount", {})
        await self.s.ensure_ddi()
        self.assertFalse({"replace", "auto_mount"} & {c for c in self.phone.calls if isinstance(c, str)})

    async def test_refused_while_something_uses_the_image(self):
        for key in ("mirror", "debug:com.example.App", "metrics:m1", "gamepad"):
            await self.d.resources.acquire(key, None, lambda: 1)
        self.s.data["location"] = {"lat": 1, "lon": 2}
        e = await self.fails(self.d.dispatch("ddi.update", {}))
        self.assertEqual(e.code, "busy")
        for word in ("screen mirroring", "the debugger", "performance monitoring", "“gamepad”", "simulated location"):
            self.assertIn(word, e.message)
        self.assertNotIn("replace", self.phone.calls)

    async def test_a_packet_capture_does_not_use_it(self):
        await self.d.resources.acquire("pcap", None, lambda: 1)
        self.assertTrue((await self.d.dispatch("ddi.update", {}))["replaced"])

    async def test_a_running_console_uses_it(self):
        sessions = {"sessions": [{"running": True}]}
        lookup = self.d.registry.lookup
        with mock.patch.object(self.d.registry, "lookup",
                               lambda c: (lambda d, a: sessions) if c == "console.list" else lookup(c)):
            e = await self.fails(self.d.dispatch("ddi.update", {}))
        self.assertIn("an app's console", e.message)

    async def test_a_failure_reports_what_is_left(self):
        async def lost(rsd, replace=False):
            self.phone.mounted = False
            raise RuntimeError("TSS refused")
        self.d.pmd3.auto_mount = lost
        e = await self.fails(self.d.dispatch("ddi.update", {}))
        self.assertEqual((e.code, e.fix["action"]), ("ddi", "ddi-update"))
        self.assertIs(self.device_info()["ddiMounted"], False)

    async def test_an_older_pymobiledevice3_cannot_replace(self):
        async def auto_mount(rsd):
            raise AssertionError("not called")
        self.d.pmd3.auto_mount = auto_mount
        e = await self.fails(self.d.dispatch("ddi.update", {}))
        self.assertEqual((e.code, e.fix["step"]), ("pmd3-api", "pymobiledevice3"))


class Require(Harness, unittest.IsolatedAsyncioTestCase):
    async def test_an_offered_service_asks_nothing_more(self):
        self.s.rsd.peer_info = {"Services": {HID: {}}}
        self.assertIs(await self.s.require_ddi_service(HID), self.s.rsd)
        self.assertEqual(self.phone.calls, [])                      # no connection at all

    def offered_by_the_old_image(self):
        self.phone.has_hid = {self.phone.build}                     # and the new one lacks it
        self.s.rsd.peer_info = {"Services": {HID: {}}}

    async def test_a_list_from_before_an_update_does_not_count(self):
        self.offered_by_the_old_image()
        await self.d.dispatch("ddi.update", {})
        self.assertEqual((await self.fails(self.s.require_ddi_service(HID))).code, "service-missing")

    async def test_nor_when_it_could_not_be_read_again(self):
        self.offered_by_the_old_image()
        with mock.patch.object(self.daemon_mod.link, "refresh_services", side_effect=OSError("x")):
            await self.d.dispatch("ddi.update", {})
            self.assertEqual((await self.fails(self.s.require_ddi_service(HID))).code, "unreachable")
        self.assertEqual((await self.fails(self.s.require_ddi_service(HID))).code, "service-missing")

    async def test_nor_while_the_image_is_being_replaced(self):
        self.offered_by_the_old_image()
        replacing, go, mount = asyncio.Event(), asyncio.Event(), self.d.pmd3.auto_mount

        async def auto_mount(rsd, replace=False):
            replacing.set()
            await go.wait()
            await mount(rsd, replace)
        self.d.pmd3.auto_mount = auto_mount
        update = asyncio.ensure_future(self.d.dispatch("ddi.update", {}))
        await replacing.wait()
        need = asyncio.ensure_future(self.s.require_ddi_service(HID))
        await asyncio.wait({need}, timeout=0.05)
        self.assertFalse(need.done())
        go.set()
        await update
        self.assertEqual((await self.fails(need)).code, "service-missing")

    async def test_an_image_that_another_tool_removed_is_mounted_again(self):
        self.phone.build = "27C47"
        self.s.rsd.peer_info = {"Services": {HID: {}}}
        await self.d.dispatch("ddi.status", {})
        self.assertIs(await self.s.require_ddi_service(HID), self.s.rsd)
        self.phone.mounted = False
        await self.d.dispatch("ddi.status", {})                     # as the minute's device.info refresh sees it
        self.assertIs(await self.s.require_ddi_service(HID), self.s.rsd)
        self.assertEqual([c for c in self.phone.calls if c in ("auto_mount", "handshake")], ["auto_mount", "handshake"])

    async def test_an_image_that_another_tool_swapped_is_asked_again(self):
        self.offered_by_the_old_image()
        await self.d.dispatch("ddi.status", {})
        self.phone.build = "27C47"
        await self.d.dispatch("ddi.status", {})
        self.assertEqual((await self.fails(self.s.require_ddi_service(HID))).code, "service-missing")

    async def test_a_fresh_mount_brings_the_service(self):
        self.phone.mounted = False
        self.assertIs(await self.s.require_ddi_service(HID), self.s.rsd)
        self.assertIn(HID, self.s.rsd.peer_info["Services"])       # callers holding the RSD see the new list

    async def test_an_older_image_offers_the_update_and_stays(self):
        e = await self.fails(self.s.require_ddi_service(HID, "phone controls"))
        self.assertEqual((e.code, e.fix["label"], e.fix["action"], e.detail),
                         ("ddi-outdated", "Update developer image", "ddi-update", HID))
        self.assertEqual(e.message, "The developer image on your iPhone (17E5179g) is too old for phone controls.")
        self.assertNotIn("replace", self.phone.calls)
        await self.d.dispatch("ddi.update", {})
        self.assertIs(await self.s.require_ddi_service(HID), self.s.rsd)

    async def test_no_update_is_offered_when_it_would_not_help(self):
        self.phone.build, self.phone.has_hid = "27C47", set()
        self.assertEqual((await self.fails(self.s.require_ddi_service(HID))).code, "service-missing")
        self.phone.build = "17E5179g"
        self.assertEqual((await self.fails(self.s.require_ddi_service("com.example.other"))).code, "service-missing")


class Order(RealHarness, unittest.IsolatedAsyncioTestCase):
    async def test_build_order(self):
        await self.setup_real()
        from iosstudio.device.real.core import ddi_older
        known = TABLE.DDI_BUILDS
        for build, older in (("27A5228h", True), ("17E5179g", True), ("27C47", False), ("28A100", False),
                             ("26B1", True), ("27C12", None), ("", None), ("odd", None)):
            self.assertIs(ddi_older(build, "27C47", known), older, build)
        self.assertIs(ddi_older("27A5194q", "27A5228h", ["27A5194q", "27A5228h"]), True)


class Battery(RealHarness, unittest.IsolatedAsyncioTestCase):
    async def test_temperature(self):
        await self.setup_real()
        from iosstudio.device.real.core import battery_view
        self.assertEqual(battery_view({"CurrentCapacity": 80, "Temperature": 2940})["temperature"], 29.4)
        self.assertIsNone(battery_view({"CurrentCapacity": 80})["temperature"])     # iOS 27.2.1+ before 11.56


class DemoUpdate(DemoHarness, unittest.IsolatedAsyncioTestCase):
    async def test_update_refuses_then_replaces(self):
        with mock.patch.dict("os.environ", {"IOSSTUDIO_DEMO_DDI": "old", "IOSSTUDIO_DEMO_DELAY": "0"}):
            await self.setup_demo()
            self.assertTrue((await self.b.dispatch("ddi.status", {}))["outdated"])
            await self.b.resources.acquire("mirror", None, lambda: 1)
            with self.assertRaises(HelperError) as cm:
                await self.b.dispatch("ddi.update", {})
            self.assertEqual(cm.exception.code, "busy")
            await self.b.resources.release("mirror", None)
            self.assertEqual(await self.b.dispatch("ddi.update", {}), {**CURRENT, "replaced": True})
            self.assertFalse((await self.b.dispatch("device.info", {}))["ddiOutdated"])


if __name__ == "__main__":
    unittest.main()
