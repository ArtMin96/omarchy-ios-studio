"""sysdiagnose.start / cancel / status (device/features/sysdiagnose) against a fake diagnostics service and AFC.

    .venv/bin/pytest -q tests/helper/test_dev_sysdiagnose.py
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from support import devtest

devtest.isolate()

from iosstudio.core.output import HelperError  # noqa: E402
from iosstudio.device.features.ddi import core as ddi  # noqa: E402
from support.device_pair import UDID, DevicePair, shape, until  # noqa: E402

NAME = "sysdiagnose_2026.12.22_10-00-00+0100_iPhone-OS_iPhone_24B115.tar.gz"
KEY = "sysdiagnose"


class Afc:
    """The phone's crash report folder: one archive."""

    def __init__(self):
        self.data = b"z" * (3 << 20)
        self.swallow = ""           # the call that loses a cancel and returns normally
        self.waiting = False
        self.not_yet = 1            # stat() calls that don't find it
        self.stuck = False
        self.short = False
        self.sizes: list = []       # what the next stat() calls report instead of the real size
        self.pos = 0
        self.removed: list = []

    async def lose_cancel(self, call):
        if self.swallow == call:
            self.swallow, self.waiting = "", True
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.Event().wait()

    async def stat(self, path):
        await self.lose_cancel("stat")
        if self.not_yet:
            self.not_yet -= 1
            raise self.missing(1, "no such file")
        assert path == "/DiagnosticLogs/sysdiagnose/" + NAME, path
        return {"st_size": self.sizes.pop(0) if self.sizes else len(self.data)}

    async def fopen(self, path, mode):
        self.pos = 0
        return 1

    async def fread(self, h, n):
        await self.lose_cancel("fread")
        if self.stuck and self.pos:
            await asyncio.Event().wait()
        end = len(self.data) - (10 if self.short else 0)
        out = self.data[self.pos:min(self.pos + n, end)]
        self.pos += len(out)
        return out

    async def fclose(self, h):
        pass

    async def rm_single(self, path, force=False):
        self.removed.append(path)
        return True


class Sysdiagnose(DevicePair, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.afc = afc = Afc()
        self.collecting = asyncio.Event()
        self.providers: list = []
        self.captures = 0
        self.broken: BaseException | None = None
        self.announced = len(afc.data)
        test = self

        class Diagnostics(devtest.Svc):
            async def capture_sysdiagnose(self, dry):
                assert dry is False
                test.captures += 1
                if test.broken:
                    raise test.broken
                await test.collecting.wait()
                return types.SimpleNamespace(preferred_filename=NAME, file_size=test.announced)

        class Crashes(devtest.Svc):
            def __init__(self, provider):
                super().__init__(provider)
                test.providers.append(provider)
                self.afc = afc
        await self.setup_pair(CrashReportsManager=Crashes)
        self.folder = self.tmp / "sys"
        self.real = real = sys.modules["iosstudio.device.features.sysdiagnose.real"]
        for name, value in (("DiagnosticsServiceService", Diagnostics), ("SHOW_UP_S", 0)):
            p = mock.patch.object(real, name, value)
            p.start()
            self.addCleanup(p.stop)
        Afc.missing = real.AfcException if issubclass(real.AfcException, OSError) else type("Gone", (real.AfcException,), {})
        # the folder is bound at registration: point both sides at the test's own
        for backend, folder in ((self.d, self.folder), (self.b, self.tmp / "demo")):
            fn = backend.registry.lookup("sysdiagnose.start")
            i = fn.__code__.co_freevars.index("folder")
            old, fn.__closure__[i].cell_contents = fn.__closure__[i].cell_contents, folder
            self.addCleanup(setattr, fn.__closure__[i], "cell_contents", old)
        self.s = self.connect()

    def status(self):
        return self.last("sysdiagnose")

    async def test_collects_copies_and_cleans_up(self):
        self.folder.mkdir()
        for i in range(4):
            old = self.folder / f"sysdiagnose_old{i}.tar.gz"
            old.write_bytes(b"x")
            os.utime(old, (i, i))
        (self.folder / ".left.part").write_bytes(b"x")
        st = await self.d.dispatch("sysdiagnose.start", {})
        self.assertEqual((st["running"], st["phase"]), (True, "collecting"))
        await self.fails("busy", self.d, "sysdiagnose.start")
        self.assertEqual([n for n, _ in await self.d.registry.welcome(self.d)], ["sysdiagnose"])
        self.collecting.set()
        await until(lambda: not self.status()["running"])
        st = self.status()
        self.assertEqual((st["phase"], st["bytes"], st["removedFromPhone"]), ("done", len(self.afc.data), True))
        self.assertEqual(Path(st["path"]).read_bytes(), self.afc.data)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()),
                         sorted([NAME.replace("+", "_"), "sysdiagnose_old2.tar.gz", "sysdiagnose_old3.tar.gz"]))
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.afc.removed, ["/DiagnosticLogs/sysdiagnose/" + NAME])
        self.assertIn("copying", [d["phase"] for n, d in self.events if n == KEY])
        self.assertFalse(self.d.resources.held(KEY))
        self.assertEqual(await self.d.dispatch("sysdiagnose.cancel", {}), st)       # too late to change anything
        self.assertEqual(self.providers, [self.s.rsd])

    async def test_copies_over_the_cable_when_there_is_one(self):
        @contextlib.asynccontextmanager
        async def usb_lockdown():
            yield "usbmux"
        self.d.usb.add(UDID)
        self.s.usb_lockdown = usb_lockdown
        self.collecting.set()
        await self.d.dispatch("sysdiagnose.start", {})
        await until(lambda: not self.status()["running"])
        self.assertEqual((self.status()["phase"], self.providers), ("done", ["usbmux"]))

    async def test_cancel_while_copying_leaves_no_file(self):
        self.afc.stuck = True
        self.collecting.set()
        await self.d.dispatch("sysdiagnose.start", {})
        await until(lambda: self.afc.pos)
        st = await self.d.dispatch("sysdiagnose.cancel", {})
        self.assertEqual((st["phase"], st["reason"], st["running"]), ("cancelled", "cancelled", False))
        self.assertEqual((list(self.folder.iterdir()), self.afc.removed), ([], []))
        self.afc.stuck = False
        self.assertTrue((await self.d.dispatch("sysdiagnose.start", {}))["running"])     # and it can start again

    async def test_a_lost_cancel_still_ends_it(self):
        # Python 3.11's wait_for returns normally when the cancel comes just as its call is done
        async def opened(*_a):
            await self.afc.lose_cancel("open")
        self.collecting.set()
        self.afc.not_yet = 0
        for call, captures in (("open", 0), ("stat", 1), ("fread", 2)):
            with self.subTest(call), mock.patch.object(self.s, "require_ddi_service", opened):
                self.afc.swallow, self.afc.waiting = call, False
                await self.d.dispatch("sysdiagnose.start", {})
                await until(lambda: self.afc.waiting)
                st = await self.d.dispatch("sysdiagnose.cancel", {})
                self.assertEqual((st["phase"], st["running"]), ("cancelled", False))
                self.assertEqual((self.captures, list(self.folder.iterdir()), self.afc.removed), (captures, [], []))

    async def test_the_client_or_the_connection_going_away_ends_it(self):
        await self.d.dispatch("sysdiagnose.start", {})
        await self.d.resources.client_gone(None)
        self.assertEqual(self.status()["reason"], "client-gone")
        await self.d.dispatch("sysdiagnose.start", {})
        await self.d.resources.release_all("tunnel", ("tunnel",))
        self.assertEqual(self.status()["reason"], "tunnel-lost")

    async def test_the_developer_image(self):
        await self.d.dispatch("sysdiagnose.start", {})
        self.assertEqual(await ddi.in_use(self.d, None), ["the sysdiagnose"])      # ddi.update waits for it
        await self.d.dispatch("sysdiagnose.cancel", {})
        self.assertEqual(await ddi.in_use(self.d, None), [])
        self.old_image(helps=True)
        await self.d.dispatch("sysdiagnose.start", {})
        await until(lambda: not self.status()["running"])
        self.assertEqual((self.status()["phase"], self.status()["error"]["code"]), ("failed", "ddi-outdated"))
        for code in ("ddi-downloading", "ddi-download"):      # said as they are, not as "your iPhone couldn't ..."
            self.s.require_ddi_service = mock.AsyncMock(side_effect=HelperError(code, "About this computer."))
            await self.d.dispatch("sysdiagnose.start", {})
            await until(lambda code=code: self.status()["phase"] == "failed" and self.status()["error"]["code"] == code)
            self.assertEqual(self.status()["error"]["message"], "About this computer.")

    async def test_failures(self):
        async def outcome(error=None):
            self.broken = error
            self.collecting.set()
            await self.d.dispatch("sysdiagnose.start", {})
            await until(lambda: not self.status()["running"])
            self.assertFalse(self.d.resources.held(KEY))
            self.assertEqual([p for p in self.folder.iterdir()], [])
            return self.status()["phase"], self.status()["error"]["code"]
        self.assertEqual(await outcome(ValueError("no")), ("failed", "failed"))
        self.assertEqual(await outcome(ConnectionResetError()), ("failed", "unreachable"))
        self.afc.short = True
        self.assertEqual(await outcome(), ("failed", "sysdiagnose-incomplete"))
        self.assertEqual(self.afc.removed, [])                 # an incomplete copy stays on the phone
        self.afc.not_yet = 99
        self.assertEqual(await outcome(), ("failed", "failed"))
        self.afc.not_yet = 0
        with mock.patch("os.statvfs", lambda p: types.SimpleNamespace(f_bavail=1, f_frsize=4096)):
            self.assertEqual(await outcome(), ("failed", "disk-full"))

    async def test_the_original_goes_only_after_a_copy_of_the_announced_size(self):
        size = len(self.afc.data)
        self.collecting.set()
        self.afc.not_yet = 0
        gone = ["/DiagnosticLogs/sysdiagnose/" + NAME]
        for name, announced, sizes, phase, removed in (
                ("still being written", size, [0, 1000], "done", gone),
                ("never complete", size + 1, [], "failed", []),
                ("bigger than announced", size - 1, [], "failed", []),
                ("empty", size, [0] * 99, "failed", []),
                ("no size announced", None, [1000], "done", []),
                ("zero announced", 0, [], "done", []),
                ("not a size", "3", [], "done", []),
                ("empty and none announced", 0, [0] * 99, "failed", [])):
            with self.subTest(name):
                self.announced, self.afc.sizes, self.afc.removed = announced, sizes, []
                await self.d.dispatch("sysdiagnose.start", {})
                await until(lambda: not self.status()["running"])
                st = self.status()
                self.assertEqual((st["phase"], self.afc.removed), (phase, removed))
                files = list(self.folder.iterdir())
                if phase == "done":
                    self.assertEqual((st["removedFromPhone"], files[0].read_bytes()), (bool(removed), self.afc.data))
                    files[0].unlink()
                else:
                    self.assertEqual(files, [])
                    self.assertIn("left on your iPhone", st["error"]["message"])

    async def test_demo_answers_the_same(self):
        self.collecting.set()
        self.assertEqual(await self.d.dispatch("sysdiagnose.status", {}), await self.b.dispatch("sysdiagnose.status", {}))
        for backend in (self.d, self.b):
            await backend.dispatch("sysdiagnose.start", {})
        for events in (self.events, self.demo_events):
            await until(lambda ev=events: self.last(KEY, ev).get("phase") == "done")
        self.assertEqual(shape(self.last(KEY)), shape(self.last(KEY, self.demo_events)))


if __name__ == "__main__":
    unittest.main()
