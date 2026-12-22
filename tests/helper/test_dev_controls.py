"""Clipboard, rotate, restart and Darwin notifications (device/features/controls) against fake phone services.

    .venv/bin/pytest -q tests/helper/test_dev_controls.py
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import types
import unittest
from unittest import mock

from support import devtest

devtest.isolate()

from support.device_pair import DevicePair, shape, until  # noqa: E402

SECRET = "correct horse battery staple"


def board(*items):
    return {"pasteboard": {"items": list(items)}}


def item(**types):
    """What an app copied, its types in order (public_png -> public.png); a str is a promise only the full read keeps."""
    return {{"text": "public.utf8-plain-text", "plain": "public.plain-text"}.get(k, k.replace("_", ".")): v
            for k, v in types.items()}


def pull(copied, policy):
    """The iPhone's answer for a data policy (pymobiledevice3's pasteboard_service.py): "types" (allPromised) carries
    no data, "quick" (promiseSecondary) each item's first type, "full" (allResolved) everything."""
    def value(n, v):
        if policy == "full" or policy == "quick" and n == 0 and isinstance(v, bytes):
            return {"data": v if isinstance(v, bytes) else v.encode()}
        return {"isPromised": True, "isAvailable": False, "size": len(v)}
    return board(*({"types": list(i), "data": {uti: value(n, v) for n, (uti, v) in enumerate(i.items())}} for i in copied))


class Controls(DevicePair, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        test = self
        self.phone = types.SimpleNamespace(board=[], copied=[], policies=[], fail=None, hang=False, turned=[], face=1,
                                           restarts=[], posted=[], watched=[], notes=[])

        async def answer(value):
            if self.phone.hang:
                await asyncio.Event().wait()
            if self.phone.fail:
                raise self.phone.fail
            return value

        class Pasteboard(devtest.Svc):
            async def get(self, name="general", data_policy=None):
                test.phone.policies.append(data_policy)
                return await answer(pull(test.phone.board, data_policy))

            async def set_text(self, text):
                test.phone.copied.append(await answer(text))

        class Orientation(devtest.Svc):
            async def rotate(self, way):
                test.phone.turned.append(way)
                return await answer({"currentDeviceOrientation": "landscapeLeft", "currentDeviceOrientationLocked": False})

        class SpringBoard(devtest.Svc):
            async def get_interface_orientation(self):
                return await answer(test.phone.face)

        class Diagnostics(devtest.Svc):
            async def restart(self):
                await answer(None)
                test.phone.restarts.append("asked")

            async def __aexit__(self, *exc):
                test.phone.restarts.append("closed")
                return False

        class Proxy(devtest.Svc):
            async def notify_post(self, name):
                test.phone.posted.append(name)

            async def notify_register_dispatch(self, name):
                test.phone.watched.append(name)

            async def receive_notification(self):
                for n in test.phone.notes:
                    yield n
                await asyncio.Event().wait()
        await self.setup_pair(DiagnosticsService=Diagnostics)
        self.patch_real("clipboard.get", PasteboardService=Pasteboard, OrientationService=Orientation,
                        SpringBoardServicesService=SpringBoard, NotificationProxyService=Proxy,
                        POLICY_ALL_PROMISED="types", POLICY_PROMISE_SECONDARY="quick", POLICY_ALL_RESOLVED="full", CALL_S=0.05, SLOW_CLIP_S=0.05,
                        GOING_DOWN_S=0)
        self.s = self.connect()

    # -- clipboard
    async def test_copy(self):
        r = await self.d.dispatch("clipboard.set", {"text": "héllo"})
        self.assertEqual((r, self.phone.copied, self.ddi), ({"chars": 5, "bytes": 6}, ["héllo"], False))
        # (False: the service is offered already. test_missing_service has the iPhone without it.)
        for bad in (None, "", 5, "\ud800"):
            await self.fails("bad-args", self.d, "clipboard.set", {"text": bad})
        await self.fails("too-big", self.d, "clipboard.set", {"text": "x" * ((1 << 20) + 1)})

    async def test_paste(self):
        text, picture = item(text=SECRET.encode()), item(public_png=b"\x89PNG")
        types, quick = ["types"], ["types", "quick"]
        for copied, kind, got, reads in (
                ([text], "text", SECRET, quick), ([], "empty", None, types), ([picture], "other", None, types),
                ([item(public_url=b"https://example.com")], "text", "https://example.com", quick),
                ([picture, item(plain=b"x")], "text", "x", quick),
                ([item(text="\ufffc".encode())], "other", None, quick),
                ([item(text=b"")], "other", None, quick),
                ([item(text="promised")], "slow", None, quick),
                ([item(public_png=b"\x89PNG", public_url=b"https://example.com/a.png")], "slow", None, types)):
            self.phone.board, self.phone.policies = copied, []
            r = await self.d.dispatch("clipboard.get", {})
            self.assertEqual((r["kind"], r["text"], self.phone.policies), (kind, got, reads), copied)
        for odd in ({}, {"pasteboard": {}}, {"items": [{}]}, {"items": [{"types": None, "data": None}]}):
            with mock.patch(f"{__name__}.pull", return_value=odd):
                self.assertEqual((await self.d.dispatch("clipboard.get", {}))["kind"], "other" if odd.get("items") else "empty")
        self.phone.board = [item(text="é".encode() * (1 << 20))]
        r = await self.d.dispatch("clipboard.get", {})
        self.assertEqual((r["truncated"], r["bytes"], len(r["text"].encode())), (True, 2 << 20, 1 << 20))

    async def test_a_full_read_only_when_asked_and_needed(self):
        for copied, text, reads in (([item(text="late")], "late", ["types", "quick", "full"]),
                                    ([item(public_png=b"\x89PNG", public_url=b"https://e.com")], "https://e.com", ["types", "full"]),
                                    ([item(text=b"now")], "now", ["types", "quick"]),
                                    ([item(public_png=b"\x89PNG")], None, ["types"])):
            self.phone.board, self.phone.policies = copied, []
            r = await self.d.dispatch("clipboard.get", {"full": True})
            self.assertEqual((r["text"], self.phone.policies), (text, reads))

    async def test_a_stalled_clipboard_keeps_the_connection(self):
        self.phone.hang = True
        e = await self.fails("clipboard-timeout", self.d, "clipboard.get")
        self.d.error_json(e, "clipboard.get")
        self.assertFalse(self.s.dropped.is_set())

    async def test_the_text_never_reaches_a_log_event_or_error(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            await self.d.dispatch("clipboard.set", {"text": SECRET})
            self.phone.board = [item(text=SECRET.encode())]
            await self.d.dispatch("clipboard.get", {})
            self.phone.fail = ValueError(f"can't decode {SECRET}")
            for cmd, args in (("clipboard.set", {"text": SECRET}), ("clipboard.get", {})):
                e = await self.fails("failed", self.d, cmd, args)
                self.assertNotIn(SECRET, repr(self.d.error_json(e, cmd)))
        self.assertNotIn(SECRET, out.getvalue() + repr(self.events))

    async def test_missing_service(self):
        for helps, code in ((True, "ddi-outdated"), (False, "service-missing")):
            self.old_image(helps=helps)
            for cmd in ("clipboard.get", "clipboard.set", "orientation.rotate"):
                self.ddi = False
                await self.fails(code, self.d, cmd, {"text": "x"} if cmd == "clipboard.set" else {})
                self.assertTrue(self.ddi, cmd)               # it looked for the developer image first
        self.assertEqual((self.phone.copied, self.phone.turned), ([], []))

    # -- rotate
    async def test_rotate(self):
        self.assertEqual(await self.d.dispatch("orientation.rotate", {"direction": "right"}),
                         {"orientation": "landscapeLeft", "locked": False})
        self.assertEqual(self.phone.turned, ["right"])
        await self.fails("bad-args", self.d, "orientation.rotate", {"direction": "up"})
        for face, name in ((1, "portrait"), (3, "landscapeLeft"), (4, "landscapeRight"), (9, "unknown")):
            self.phone.face = face
            self.assertEqual((await self.d.dispatch("orientation.get", {}))["orientation"], name)

    # -- restart
    async def test_restart(self):
        self.assertEqual(await self.d.dispatch("device.restart", {"check": True}), {"restarting": False, "busy": []})
        self.assertEqual(self.phone.restarts, [])
        self.assertEqual(await self.d.dispatch("device.restart", {}), {"restarting": True, "busy": []})
        self.assertEqual(self.phone.restarts, ["asked", "closed"])
        await until(self.s.dropped.is_set)           # so the session looks for the iPhone again

    async def test_restart_refuses_while_something_runs(self):
        await self.d.resources.acquire("record", None, lambda: 1)
        await self.d.resources.acquire("debug:com.example.app", None, lambda: 1)
        await self.d.resources.acquire("mirror", None, lambda: 1)
        self.assertEqual((await self.d.dispatch("device.restart", {"check": True}))["busy"],
                         ["a debug session", "a screen recording"])
        e = await self.fails("iphone-busy", self.d, "device.restart")
        self.assertIn("a debug session and a screen recording", e.message)
        self.assertEqual(self.phone.restarts, [])

    async def test_restart_notices_an_install(self):
        gate = asyncio.Event()

        async def install(d, a):
            await asyncio.wait_for(gate.wait(), 5)

        async def outer():
            await self.d.dispatch("app.install", {})
        name, _fn, mod = self.d.registry.commands["app_install"]
        self.d.registry.commands["app_install"] = (name, install, mod)
        t = asyncio.create_task(outer())
        await asyncio.sleep(0.01)
        self.assertEqual((await self.d.dispatch("device.restart", {"check": True}))["busy"], ["an app install"])
        gate.set()
        await t
        self.assertEqual((await self.d.dispatch("device.restart", {"check": True}))["busy"], [])

    # -- notifications
    async def test_notifications(self):
        await self.d.dispatch("notify.post", {"name": " com.example.ping "})
        self.assertEqual(self.phone.posted, ["com.example.ping"])
        for bad in ({}, {"name": ""}, {"name": "a\nb"}, {"name": "x" * 201}):
            await self.fails("bad-args", self.d, "notify.post", bad)
        for bad in ({}, {"names": []}, {"names": "a"}, {"names": ["a"] * 21}, {"names": ["a"], "seconds": "x"}):
            await self.fails("bad-args", self.d, "notify.observe", bad)
        self.phone.notes = [{"Command": "RelayNotification", "Name": "a", "State": 1 << 63}, {"Name": "other"},
                            {"Command": "RelayNotification", "Name": "b"}, {"Command": "ProxyDeath"}]
        r = await self.d.dispatch("notify.observe", {"names": ["a", "b", "a"], "seconds": 1})
        self.assertEqual(self.phone.watched, ["a", "b"])
        self.assertEqual([(e["name"], e.get("state")) for e in r["events"]], [("a", str(1 << 63)), ("b", None)])
        self.phone.notes = [{"Name": "a"}] * 600
        r = await self.d.dispatch("notify.observe", {"names": ["a"], "seconds": 1})
        self.assertEqual((len(r["events"]), r["truncated"]), (500, True))
        self.phone.notes = []
        self.assertEqual((await self.d.dispatch("notify.observe", {"names": ["a"], "seconds": 0}))["events"], [])

    # -- demo
    async def test_demo_answers_the_same(self):
        self.phone.board = [item(text=b"x")]
        self.phone.notes = []
        for cmd, args in (("clipboard.set", {"text": "abc"}), ("clipboard.get", {}), ("orientation.get", {}),
                          ("orientation.rotate", {}), ("device.restart", {"check": True}), ("device.restart", {}),
                          ("notify.post", {"name": "a"}), ("notify.observe", {"names": ["a"], "seconds": 1})):
            r, m = await asyncio.gather(self.d.dispatch(cmd, args), self.b.dispatch(cmd, args))
            self.assertEqual(shape(r), shape(m), cmd)
        self.assertEqual((await self.b.dispatch("clipboard.get", {}))["text"], "abc")
        self.assertEqual([d["state"] for n, d in self.demo_events if n == "connection"], ["searching", "connected"])

    async def test_demo_observes_what_is_posted(self):
        t = asyncio.create_task(self.b.dispatch("notify.observe", {"names": ["a"], "seconds": 1}))
        await asyncio.sleep(0)
        await self.b.dispatch("notify.post", {"name": "a"})
        self.assertEqual([e["name"] for e in (await t)["events"]], ["a"])


if __name__ == "__main__":
    unittest.main()
