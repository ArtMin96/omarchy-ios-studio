"""Phone controls and GPX routes over MCP (tools/controls.py, ios_location_play in tools/device.py) against a fake
device daemon that answers like docs/deviced-protocol.md.

    .venv/bin/pytest -q tests/mcp/test_mcp_controls.py
"""
from __future__ import annotations

import asyncio
import logging
from unittest import mock

from iosstudio_mcp import helper
from iosstudio_mcp.core import budget as B
from iosstudio_mcp.models import RouteResult
from iosstudio_mcp.tools import controls as C
from iosstudio_mcp.tools import device as D
from iosstudio_mcp.tools import jobs as JOBS
from support.mcp_harness import ToolCase, err, registered, size_of

SECRET = "correct horse battery staple"


def text(value, **more):
    return {"kind": "text", "text": value, "bytes": len(value.encode()), "truncated": False, **more}


class Annotations(ToolCase):
    DAEMON = False

    async def test_kinds(self):
        a = registered(C).annotations
        self.assertTrue(a["ios_device_restart"].destructive_hint)
        self.assertTrue(a["ios_clipboard_get"].open_world_hint)
        for name in ("ios_clipboard_get", "ios_clipboard_set", "ios_rotate", "ios_sysdiagnose", "ios_notification_post"):
            self.assertFalse(a[name].read_only_hint, name)

    async def test_the_descriptions_warn(self):
        tools = registered(C).tools
        self.assertIn("private iPhone clipboard", tools["ios_clipboard_get"].__doc__)
        self.assertIn("personal data", " ".join(tools["ios_sysdiagnose"].__doc__.split()))

    async def test_text_from_outside_is_marked_untrusted(self):
        from iosstudio_mcp import server
        self.assertIn("untrusted", server.INSTRUCTIONS)
        self.assertIn("untrusted", registered(C).tools["ios_clipboard_get"].__doc__)
        for model, field in ((C.Clipboard, "text"), (C.SeenNotification, "name"), (C.Sysdiagnose, "file"),
                             (RouteResult, "name")):
            self.assertIn("ntrusted", model.model_fields[field].description or "", model.__name__)


class Clipboard(ToolCase):
    async def test_get(self):
        self.daemon.replies["clipboard.get"] = (0, text(SECRET))
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.debug("so there is one line")
            d = await self.data(C, "ios_clipboard_get")
        self.assertNotIn(SECRET, "".join(logs.output))
        self.assertEqual((d["kind"], d["text"]), ("text", SECRET))
        self.assertEqual(self.daemon.sent("clipboard.get"), [{}])       # never the slow, blocking read

    async def test_a_long_text_is_cut(self):
        self.daemon.replies["clipboard.get"] = (0, text("é" * 100_000))
        res = await self.call(C, "ios_clipboard_get")
        self.assertLessEqual(size_of(res), B.DEFAULT_BYTES)
        d = res.structured_content
        self.assertEqual((d["text"], d["truncated"], d["bytes"]), ("é" * 2500, True, 200_000))

    async def test_empty_and_slow(self):
        self.daemon.replies["clipboard.get"] = (0, {"kind": "empty", "text": None, "bytes": 0, "truncated": False})
        self.assertNotIn("text", await self.data(C, "ios_clipboard_get"))
        self.daemon.replies["clipboard.get"] = (0, {"kind": "slow", "text": None, "bytes": 0, "truncated": False})
        self.assertIn("iOS Studio", (await self.data(C, "ios_clipboard_get"))["note"])

    async def test_set_does_not_repeat_the_text(self):
        self.daemon.replies["clipboard.set"] = (0, {"chars": 28, "bytes": 28})
        d = await self.data(C, "ios_clipboard_set", text=SECRET)
        self.assertNotIn(SECRET, str(d))
        self.assertEqual(self.daemon.sent("clipboard.set"), [{"text": SECRET}])
        self.daemon.replies["clipboard.set"] = (0, err("service-missing", "Your iPhone doesn't support using its clipboard from here on iOS 26.4."))
        self.assertIn("ios_device_info", await self.error(C, "ios_clipboard_set", text="x"))


class RotateAndRestart(ToolCase):
    async def test_rotate(self):
        self.daemon.replies["orientation.get"] = (0, {"orientation": "portrait", "locked": None})
        self.daemon.replies["orientation.rotate"] = (0, {"orientation": "landscapeLeft", "locked": True})
        self.assertEqual((await self.data(C, "ios_rotate"))["orientation"], "portrait")
        self.assertEqual(self.daemon.count("orientation.rotate"), 0)
        d = await self.data(C, "ios_rotate", direction="left")
        self.assertEqual(d["orientation"], "landscapeLeft")
        self.assertIn("lock", d["note"])
        self.assertEqual(self.daemon.sent("orientation.rotate"), [{"direction": "left"}])

    async def test_restart_is_a_dry_run_first(self):
        self.daemon.replies["device.restart"] = (0, {"restarting": False, "busy": ["a screen recording"]})
        d = await self.data(C, "ios_device_restart")
        self.assertFalse(d["done"])
        self.assertTrue(any("passcode" in w for w in d["would"]) and any("a screen recording" in w for w in d["would"]))
        self.assertEqual(self.daemon.sent("device.restart"), [{"check": True}])
        self.daemon.replies["device.restart"] = (0, err("iphone-busy", "Your iPhone is busy with a screen recording."))
        self.assertIn("iphone-busy", await self.error(C, "ios_device_restart", confirm=True))
        self.daemon.replies["device.restart"] = (0, {"restarting": True, "busy": []})
        d = await self.data(C, "ios_device_restart", confirm=True)
        self.assertTrue(d["done"])
        self.assertIn("passcode", d["next_steps"][0])
        self.assertEqual(self.daemon.sent("device.restart")[-1], {})


class Sysdiagnose(ToolCase):
    def status(self, **more):
        return {"running": True, "phase": "collecting", "startedAt": 5.0, "startedBy": "mcp-1", "bytes": 0, "total": None,
                "seconds": 1.0, **more}

    async def test_it_is_a_dry_run_first(self):
        d = await self.data(C, "ios_sysdiagnose")
        self.assertEqual(d["state"], "dry_run")
        self.assertNotIn("job_id", d)
        self.assertTrue(any("personal data" in w for w in d["would"]))
        self.assertIn("confirm=true", d["next_steps"][0])
        self.assertEqual(self.daemon.count("sysdiagnose.start"), 0)

    async def test_job(self):
        self.daemon.replies["sysdiagnose.start"] = self.daemon.replies["sysdiagnose.status"] = (0, self.status())
        d = await self.data(C, "ios_sysdiagnose", confirm=True, wait_seconds=0)
        self.assertEqual((d["state"], d["phase"]), ("running", "collecting"))
        self.assertIn(d["job_id"], d["next_steps"][0])
        self.daemon.replies["sysdiagnose.status"] = (0, self.status(
            running=False, phase="done", bytes=99, total=99, path=str(helper.HOME / "s.tar.gz"), name="s.tar.gz"))
        d = await self.data(C, "ios_sysdiagnose", job_id=d["job_id"], wait_seconds=5)
        self.assertEqual((d["state"], d["file"], d["bytes"]), ("done", "~/s.tar.gz", 99))
        self.assertIn("personal data", d["next_steps"][0])
        self.assertEqual(self.daemon.count("sysdiagnose.start"), 1)

    async def test_failure_and_replacement(self):
        self.daemon.replies["sysdiagnose.start"] = (0, self.status())
        self.daemon.replies["sysdiagnose.status"] = (0, self.status(
            running=False, phase="failed", error={"code": "failed", "message": "It broke."}))
        d = await self.data(C, "ios_sysdiagnose", confirm=True, wait_seconds=5)
        self.assertEqual((d["state"], d["error"]), ("failed", "It broke. [failed]"))
        self.daemon.replies["sysdiagnose.status"] = (0, {"running": False, "phase": "idle"})
        self.assertEqual((await self.data(C, "ios_sysdiagnose", confirm=True, wait_seconds=5))["state"], "failed")

    async def test_cancel_tells_the_daemon(self):
        self.daemon.replies["sysdiagnose.start"] = self.daemon.replies["sysdiagnose.status"] = (0, self.status())
        d = await self.data(C, "ios_sysdiagnose", confirm=True, wait_seconds=0)

        def cancel(_args):
            st = self.status(running=False, phase="cancelled", reason="cancelled")
            self.daemon.replies["sysdiagnose.status"] = (0, st)
            return 0, st
        self.daemon.replies["sysdiagnose.cancel"] = cancel
        await self.call(JOBS, "ios_job_cancel", job_id=d["job_id"])
        self.assertEqual(self.daemon.count("sysdiagnose.cancel"), 1)
        self.assertEqual((await self.data(C, "ios_sysdiagnose", job_id=d["job_id"]))["state"], "cancelled")


class Notifications(ToolCase):
    async def test_post_and_observe(self):
        self.daemon.replies["notify.post"] = (0, {"name": "a.b"})
        self.assertIn("a.b", (await self.data(C, "ios_notification_post", name="a.b"))["message"])
        self.assertIn("names", await self.error(C, "ios_notification_observe"))
        gate = asyncio.Event()
        events = [{"name": "a.b", "ts": 1793536000.0, "state": "18446744073709551615"}] * 500
        self.daemon.replies["notify.observe"] = (gate, {"names": ["a.b"], "seconds": 5, "events": events, "truncated": True})
        d = await self.data(C, "ios_notification_observe", names=["a.b"], seconds=5, wait_seconds=0)
        self.assertEqual(d["state"], "running")
        gate.set()
        res = await self.call(C, "ios_notification_observe", job_id=d["job_id"], wait_seconds=5)
        self.assertLessEqual(size_of(res), B.DEFAULT_BYTES)
        d = res.structured_content
        self.assertEqual((d["state"], d["total"], d["truncated"]), ("done", 500, True))
        self.assertEqual(d["events"][0]["state"], "18446744073709551615")


class Route(ToolCase):
    def status(self, **more):
        return {"active": True, "state": "playing", "file": str(self.gpx), "name": "Walk", "points": 2, "metres": 1000,
                "duration": 600.0, "timed": True, "speed": 2, "elapsed": 100.0, "progress": 0.1667, "lat": 1.0, "lon": 2.0,
                "startedAt": 5.0, "startedBy": "mcp-1", **more}

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.gpx = helper.HOME / "walk-route-test.gpx"
        p = mock.patch.object(helper, "inside_home", lambda p: "etc" not in str(p))
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(type(self.gpx), "is_file", lambda p: p.suffix == ".gpx")
        p.start()
        self.addCleanup(p.stop)

    async def test_play_to_the_end(self):
        self.daemon.replies["location.play"] = self.daemon.replies["location.route"] = (0, self.status())
        d = await self.data(D, "ios_location_play", gpx_path=str(self.gpx), speed=2, wait_seconds=0)
        self.assertEqual((d["state"], d["seconds_left"], d["name"]), ("running", 250, "Walk"))
        self.assertEqual(self.daemon.sent("location.play"), [{"path": str(self.gpx), "speed": 2}])
        self.daemon.replies["location.route"] = (0, self.status(state="finished", progress=1.0))
        d = await self.data(D, "ios_location_play", job_id=d["job_id"], wait_seconds=5)
        self.assertEqual((d["state"], d["progress"]), ("done", 1.0))
        self.assertIn("ios_location_clear", d["next_steps"][0])

    async def test_cancel_and_replacement(self):
        self.daemon.replies["location.play"] = self.daemon.replies["location.route"] = (0, self.status())
        d = await self.data(D, "ios_location_play", gpx_path=str(self.gpx), wait_seconds=0)
        await self.call(JOBS, "ios_job_cancel", job_id=d["job_id"])
        self.assertEqual(self.daemon.count("location.stop"), 1)
        self.daemon.replies["location.route"] = (0, self.status(startedAt=6.0))
        d = await self.data(D, "ios_location_play", gpx_path=str(self.gpx), wait_seconds=5)
        self.assertEqual(d["state"], "failed")
        self.assertIn("Another route", d["error"])

    async def test_bad_paths(self):
        for path in (None, " ", "/etc/x.gpx", str(helper.HOME / "x.txt")):
            await self.error(D, "ios_location_play", gpx_path=path)
        self.daemon.replies["location.play"] = (0, err("bad-gpx", "That GPX file has no track in it."))
        self.assertIn(".gpx file with a track", await self.error(D, "ios_location_play", gpx_path=str(self.gpx)))
