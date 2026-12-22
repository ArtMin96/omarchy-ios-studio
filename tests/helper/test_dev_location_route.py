"""location.set / clear and GPX routes (device/features/location) against a fake DVT LocationSimulation.

    .venv/bin/pytest -q tests/helper/test_dev_location_route.py
"""
from __future__ import annotations

import asyncio
import sys
import time
import unittest
from unittest import mock

from support import devtest

devtest.isolate()

from iosstudio.device.features.ddi import core as ddi  # noqa: E402
from support.device_pair import DevicePair, shape, until  # noqa: E402

GPX = ('<gpx><trk><name>Walk</name><trkseg>'
       '<trkpt lat="1" lon="2"><time>2026-01-01T10:00:00Z</time></trkpt>'
       '<trkpt lat="1" lon="3"><time>2026-01-01T10:01:00Z</time></trkpt></trkseg></trk></gpx>')
ROUTE = "location.route"


class Location(DevicePair, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sent: list = []
        self.broken: BaseException | None = None
        test = self

        class LocationSimulation(devtest.Svc):
            async def set(self, lat, lon):
                if test.broken:
                    raise test.broken
                test.sent.append((lat, lon))

            async def clear(self):
                test.sent.append(None)
        await self.setup_pair(DvtProvider=type("DvtProvider", (devtest.Svc,), {}), LocationSimulation=LocationSimulation)
        self.s = self.connect()
        self.gpx = self.tmp / "walk.gpx"
        self.gpx.write_text(GPX)
        core = sys.modules["iosstudio.device.features.location.core"]
        p = mock.patch.object(core, "TICK_S", 0.005)
        p.start()
        self.addCleanup(p.stop)

    def play(self, backend, **args):
        return backend.dispatch("location.play", {"path": str(self.gpx), **args})

    async def test_set_and_clear(self):
        for args in ({}, {"lat": "x", "lon": 1}, {"lat": 91, "lon": 0}, {"lat": float("nan"), "lon": 0}):
            await self.fails("bad-args", self.d, "location.set", args)
        await self.d.dispatch("location.set", {"lat": 1, "lon": "2"})
        self.assertEqual(self.sent, [(1.0, 2.0)])
        self.assertEqual(self.d.registry.info(self.d, self.s)["location"], {"lat": 1.0, "lon": 2.0})
        await self.d.dispatch("location.clear", {})
        self.assertEqual(self.sent[-1], None)
        self.assertEqual(self.last("deviceInfo")["location"], None)

    async def test_plays_to_the_end_then_stops_on_request(self):
        st = await self.play(self.d, speed=100)
        self.assertEqual((st["state"], st["name"], st["duration"]), ("playing", "Walk", 60.0))
        self.assertEqual(self.last("deviceInfo")["location"], {"lat": 1.0, "lon": 2.0, "label": "Walk"})
        await until(lambda: self.last("locationRoute").get("state") == "finished")
        self.assertEqual(self.sent[-1], (1.0, 3.0))
        self.assertTrue(self.d.resources.held(ROUTE))              # it stays at the last point
        self.assertEqual((await self.d.registry.welcome(self.d))[-1][0], "locationRoute")
        self.assertEqual(await ddi.in_use(self.d, self.s.data.get("location")), ["the simulated location"])
        st = await self.d.dispatch("location.stop", {})
        self.assertEqual((st["state"], st["reason"], st["active"]), ("stopped", "stopped", False))
        self.assertEqual(self.sent[-1], None)
        self.assertEqual(self.last("deviceInfo")["location"], None)
        self.assertEqual(await self.d.dispatch("location.route", {}), st)

    async def test_speed_changes_while_playing(self):
        await self.fails("not-found", self.d, "location.speed", {"speed": 2})
        await self.play(self.d)
        await self.fails("bad-args", self.d, "location.speed", {"speed": 0})
        self.assertEqual((await self.d.dispatch("location.speed", {"speed": 5}))["speed"], 5)
        self.assertEqual(self.last("locationRoute")["speed"], 5)

    async def test_the_client_leaving_brings_the_real_location_back(self):
        client = mock.Mock()
        client.name = "ui-1"
        with mock.patch.object(self.d, "client", lambda: client):
            st = await self.play(self.d)
        self.assertEqual(st["startedBy"], "ui-1")
        await self.d.resources.client_gone(client)
        self.assertEqual(self.sent[-1], None)
        self.assertEqual(self.last("locationRoute")["reason"], "client-gone")
        n = len(self.sent)
        await until(lambda: True)
        self.assertEqual(len(self.sent), n)

    async def test_a_lost_cancel_doesnt_keep_the_route_going(self):
        # Python 3.11's wait_for returns normally when the cancel comes just as its call is done
        waiting = False

        async def put(_self, _s, lat, lon):
            nonlocal waiting
            self.sent.append((lat, lon))
            if len(self.sent) == 2:
                waiting = True
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    pass
        phone = sys.modules["iosstudio.device.features.location.real"].RealPhone
        with mock.patch.object(phone, "put", put):
            await self.play(self.d)
            await until(lambda: waiting)
            start = time.monotonic()
            await self.d.dispatch("location.stop", {})
            self.assertLess(time.monotonic() - start, 1)
            await asyncio.sleep(0.05)                              # ten ticks
        self.assertEqual((len(self.sent), self.sent[-1]), (3, None))
        self.assertEqual(self.last("locationRoute")["state"], "stopped")

    async def test_another_place_or_route_takes_over_without_a_jump(self):
        await self.play(self.d)
        await self.play(self.d, speed=2)
        self.assertEqual(self.d.resources.handle(ROUTE).speed, 2)
        self.assertNotIn(None, self.sent)
        await self.d.dispatch("location.set", {"lat": 5, "lon": 6})
        self.assertFalse(self.d.resources.held(ROUTE))
        self.assertNotIn(None, self.sent)
        self.assertEqual(self.sent[-1], (5.0, 6.0))
        self.assertEqual(self.last("locationRoute")["reason"], "replaced")
        self.assertEqual(self.last("deviceInfo")["location"], {"lat": 5.0, "lon": 6.0})

    async def test_a_dropped_tunnel_ends_it(self):
        await self.play(self.d)
        await self.d.resources.release_all("tunnel", ("tunnel",))
        await self.d.registry.run_hooks("tunnel_drop", self.d, self.s)
        self.assertNotIn(None, self.sent)                          # nothing to talk to any more
        self.assertEqual(self.last("locationRoute")["reason"], "tunnel-lost")
        self.assertIsNone(self.s.data["location"])

    async def test_a_dropped_tunnel_also_forgets_a_place(self):
        await self.d.dispatch("location.set", {"lat": 1, "lon": 2})
        await self.d.registry.run_hooks("tunnel_drop", self.d, self.s)
        self.assertIsNone(self.last("deviceInfo")["location"])

    async def test_errors(self):
        await self.fails("not-found", self.d, "location.play", {"path": "/nope.gpx"})
        await self.fails("bad-args", self.d, "location.play", {"path": str(self.gpx), "speed": 1000})
        self.broken = ValueError("no")
        with self.assertRaises(ValueError):
            await self.play(self.d)
        self.assertFalse(self.d.resources.held(ROUTE))
        self.broken = None
        await self.play(self.d)
        self.broken = ValueError("no")
        await until(lambda: self.last("locationRoute").get("state") == "failed")
        self.assertEqual(self.last("locationRoute")["error"]["code"], "failed")
        self.assertFalse(self.d.resources.held(ROUTE))

    async def test_demo_answers_the_same(self):
        for cmd, args in (("location.route", {}), ("location.stop", {}), ("location.check", {"path": str(self.gpx)}),
                          ("location.play", {"path": str(self.gpx)}), ("location.speed", {"speed": 3}),
                          ("location.route", {}), ("location.stop", {}), ("location.set", {"lat": 1, "lon": 2}),
                          ("location.clear", {})):
            r, m = await self.d.dispatch(cmd, args), await self.b.dispatch(cmd, args)
            self.assertEqual(shape(r), shape(m), cmd)
        self.assertEqual([n for n, _ in self.demo_events if n != "locationRoute"], ["deviceInfo"] * 4)


if __name__ == "__main__":
    unittest.main()
