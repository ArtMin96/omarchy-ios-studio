"""The developer image's download (helper/iosstudio/device/real/ddi_download.py) against a local HTTPS server, through a
real Daemon and Session: the event loop stays free, requests share one download, a failure changes nothing.

    .venv/bin/pytest -q tests/helper/test_dev_ddi_download.py
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import gc
import os
import socket
import ssl
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from helper.test_dev_ddi_profiles import CURRENT, DemoHarness, RealHarness
from iosstudio.core.output import HelperError
from support import ddi_upstream as up
from support.pmd3_stub import have_pmd3

WAIT = 10.0


class Harness(RealHarness):
    kind = "cryptex"

    async def asyncSetUp(self):
        await self.setup_real()
        from iosstudio.device.real import ddi_download
        self.dl = ddi_download
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cache = self.home / up.FOLDERS[self.kind]
        self.server = up.ImageServer()
        self.addCleanup(self.server.close)
        self.d.ddi_download.source = up.source(self.server, self.home, self.kind)
        self.patch(ddi_download, "EVENT_S", 0.0)
        self.patch(ddi_download, "PART_MIN", 1024)      # the test's image comes in parts too
        self.patch(ddi_download, "tls_context", up.trusted)
        env = mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        env.start()
        self.addCleanup(env.stop)
        self.s = self.connect()
        mount = self.d.pmd3.auto_mount

        async def auto_mount(rsd, replace=False):
            self.assertTrue(await self.d.ddi_download.ready(self.kind), "mounted without a complete image")
            await mount(rsd, replace)
        self.d.pmd3.auto_mount = auto_mount

    def patch(self, target, name, value):
        p = mock.patch.object(target, name, value)
        p.start()
        self.addCleanup(p.stop)

    def old_cache(self):
        """The image of an older pymobiledevice3."""
        self.cache.mkdir()
        (self.cache / "Image.dmg").write_bytes(b"old image")
        (self.cache / "BuildManifest.plist").write_bytes(up.manifest("26A1"))
        return {p.name: p.read_bytes() for p in self.cache.iterdir()}

    def files(self) -> dict:
        return {p.name: p.read_bytes() for p in self.cache.iterdir()}

    def leftovers(self) -> list:
        return list(self.home.glob(self.dl.TMP_PREFIX + "*"))

    def phases(self) -> list[str]:
        out: list[str] = []
        for name, data in self.events:
            if name == "ddiProgress" and out[-1:] != [data["phase"]]:
                out.append(data["phase"])
        return out

    def mounts(self) -> list:
        return [c for c in self.phone.calls if c in ("auto_mount", "replace")]

    async def until(self, ready):
        deadline = time.monotonic() + WAIT
        while not ready():
            self.assertLess(time.monotonic(), deadline, "timed out")
            await asyncio.sleep(0.005)

    async def held(self, awaitable) -> asyncio.Task:
        """Start a request whose download then stops halfway, until self.server.go is set."""
        self.server.mode = "hold"
        task = asyncio.ensure_future(awaitable)
        await self.until(self.server.reached.is_set)
        await self.until(lambda: self.d.ddi_download.job.bytes >= len(up.IMAGE) // 2)
        return task

    async def fails(self, awaitable) -> HelperError:
        with self.assertRaises(HelperError) as cm:
            await asyncio.wait_for(awaitable, WAIT)
        return cm.exception


class Download(Harness, unittest.IsolatedAsyncioTestCase):
    async def test_other_requests_are_answered_and_a_long_download_still_mounts(self):
        self.patch(self.daemon_mod, "MOUNT_S", 0.5)
        task = await self.held(self.d.dispatch("ddi.mount", {}))
        t0 = time.monotonic()
        self.assertTrue((await self.d.dispatch("daemon.ping", {}))["pong"])
        self.assertFalse((await self.d.dispatch("ddi.status", {}))["mounted"])      # the phone is free too
        self.assertLess(time.monotonic() - t0, 0.5)
        await asyncio.sleep(0.6)                                                    # longer than MOUNT_S
        self.assertFalse(task.done())
        self.server.go.set()
        self.assertEqual(await asyncio.wait_for(task, WAIT), CURRENT)
        self.assertEqual(self.phases(), ["downloading", "downloaded", "installing", "installed"])
        self.assertEqual((self.mounts(), self.leftovers()), (["auto_mount"], []))
        self.assertEqual((self.cache / "Image.dmg").read_bytes(), up.IMAGE)

    async def test_progress(self):
        task = await self.held(self.d.dispatch("ddi.mount", {}))
        await self.until(lambda: self.d.ddi_download.last.get("bytes", 0) >= len(up.IMAGE) // 2)
        now = self.d.ddi_download.last
        self.assertGreaterEqual(now["total"], len(up.IMAGE))
        self.assertLess(now["bytes"], now["total"])
        self.assertIn(("ddiProgress", now), await self.d.welcome())                 # a window opened meanwhile
        self.assertTrue(self.d.busy())                                              # the idle exit waits
        self.server.go.set()
        await task
        self.assertFalse(self.d.busy())
        self.assertNotIn("ddiProgress", dict(await self.d.welcome()))

    async def test_a_cached_image_is_only_mounted(self):
        await self.d.dispatch("ddi.mount", {})
        asked = len(self.server.requests)
        self.phone.mounted = False
        self.events.clear()
        await self.s.ensure_ddi()
        self.assertEqual((len(self.server.requests), self.phases()), (asked, ["installing", "installed"]))

    async def test_requests_share_one_download(self):
        first = await self.held(self.d.dispatch("ddi.mount", {}))
        others = [asyncio.ensure_future(self.d.dispatch("ddi.mount", {})) for _ in range(3)]
        await asyncio.sleep(0.05)
        self.server.go.set()
        self.assertEqual(await asyncio.gather(first, *others), [CURRENT] * 4)
        self.assertEqual((self.server.images, self.mounts()), (1, ["auto_mount"]))

    async def test_it_goes_on_when_its_client_leaves(self):
        task = await self.held(self.d.dispatch("ddi.mount", {}))
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertTrue(task.cancelled())
        self.server.go.set()
        await self.until(lambda: not self.d.busy())
        self.assertEqual(self.d.ddi_download.last, {"phase": "downloaded"})
        await self.d.dispatch("ddi.mount", {})
        self.assertEqual(self.server.images, 1)

    async def test_a_feature_waits_briefly_then_says_why(self):
        self.patch(self.dl, "IMPLICIT_WAIT_S", 0.05)
        self.server.mode = "hold"
        await self.fails(self.s.ensure_ddi())                                       # the download starts, and
        await self.until(lambda: self.d.ddi_download.job.bytes >= len(up.IMAGE) // 2)
        t0 = time.monotonic()
        for call in (self.s.get_dvt, self.s.ensure_ddi, lambda: self.s.require_ddi_service("com.example", "this")):
            e = await self.fails(call())                                            # nobody else waits again
            self.assertEqual(e.code, "ddi-downloading")
            self.assertRegex(e.message, r"^iOS Studio is downloading the developer image for your iPhone \(\d\d%\)\. ")
        self.assertLess(time.monotonic() - t0, 1)
        self.server.go.set()
        await self.until(lambda: not self.d.busy())
        await self.s.ensure_ddi()
        self.assertEqual((self.server.images, self.mounts()), (1, ["auto_mount"]))

    async def test_a_quick_download_is_not_noticed(self):
        await self.s.ensure_ddi()
        self.assertEqual(self.mounts(), ["auto_mount"])

    async def test_once_waits_for_it(self):
        self.patch(self.dl, "IMPLICIT_WAIT_S", 0.0)
        self.patch(self.daemon_mod.core, "ONCE", True)          # the process ends with its only request
        await self.s.ensure_ddi()
        self.assertEqual(self.mounts(), ["auto_mount"])

    async def test_shutdown_stops_it(self):
        old = self.old_cache()
        task = await self.held(self.d.dispatch("ddi.mount", {}))
        t0 = time.monotonic()
        await self.d.shutdown()
        self.assertLess(time.monotonic() - t0, 2)
        self.assertEqual((await self.fails(task)).code, "cancelled")
        self.server.go.set()
        await asyncio.sleep(0.05)
        self.assertEqual((self.files(), self.leftovers()), (old, []))

    async def test_another_iphone_was_selected(self):
        task = await self.held(self.d.dispatch("ddi.mount", {}))
        self.s.closing = True
        self.server.go.set()
        self.assertEqual((await self.fails(task)).code, "cancelled")
        self.assertEqual(self.mounts(), [])

    async def test_an_iphone_that_needs_the_other_image_replaces_the_download(self):
        task = await self.held(self.d.ddi_download.get("cryptex"))
        self.server.go.set()
        self.server.mode = "ok"
        await self.d.ddi_download.get("personalized")
        await asyncio.gather(task, return_exceptions=True)
        self.assertTrue(await self.d.ddi_download.ready("personalized"))
        self.assertNotIn("cancelled", self.phases())            # the bar belongs to the new one

    async def test_a_pymobiledevice3_that_works_differently_downloads_by_itself(self):
        self.d.ddi_download.source = None
        self.d.pmd3.auto_mount = self.phone.pmd3().auto_mount
        self.assertEqual(await self.d.dispatch("ddi.mount", {}), CURRENT)
        self.assertEqual(self.server.requests, [])


class Failures(Harness, unittest.IsolatedAsyncioTestCase):
    async def check(self, *words, code="ddi-download"):
        """ddi.mount fails like this, says nothing about the iPhone and leaves the old image as it was."""
        old = self.old_cache()
        e = await self.fails(self.d.dispatch("ddi.mount", {}))
        self.assertEqual((e.code, e.fix["label"], e.fix["action"]), (code, "Try again", "ddi"))
        for word in words:
            self.assertIn(word, e.message)
        self.assertNotIn("your iPhone", e.message)
        self.assertEqual(self.events[-1][1]["error"]["message"], e.message)
        self.assertEqual((self.files(), self.leftovers(), self.mounts()), (old, [], []))

    async def test_a_stall(self):
        self.patch(self.dl, "STALL_S", 0.2)
        self.server.mode = "hold"
        await self.check("no data arrived")

    async def test_a_dropped_connection(self):
        self.server.mode = "drop"
        await self.check("the connection to GitHub dropped")

    async def test_a_server_error(self):
        self.server.mode = 503
        await self.check("GitHub has a problem", "503")

    async def test_a_missing_image(self):
        self.server.mode = 404
        await self.check("Update the iPhone tools")

    async def test_another_build_than_expected(self):
        self.server.build = "28A1"
        await self.check("another one than expected")

    async def test_too_large(self):
        self.patch(self.dl, "LIMITS", {**self.dl.LIMITS, "Image.dmg": 1000})
        await self.check("larger than")
        self.assertEqual(self.d.ddi_download.last["phase"], "failed")

    async def test_more_than_announced(self):
        self.patch(self.dl, "LIMITS", {**self.dl.LIMITS, "Image.dmg": len(up.IMAGE) * 2})
        self.server.mode = "endless"
        await self.check("larger than")

    async def test_a_damaged_file(self):
        self.server.mode = "damaged"
        await self.check("arrived damaged")

    async def test_unreachable(self):
        self.server.close()
        await self.check("GitHub can't be reached")

    async def test_offline_and_a_full_disk(self):
        with mock.patch.object(self.dl.socket, "getaddrinfo", side_effect=socket.gaierror(-3, "x")):
            await self.check("offline")
        with mock.patch.object(self.dl.os, "fsync", side_effect=OSError(28, "No space left on device")):
            for p in self.cache.iterdir():
                p.unlink()
            self.cache.rmdir()
            await self.check("disk is full", code="disk-full")

    async def test_the_next_try_works(self):
        self.server.mode = "drop"
        await self.check()
        self.server.mode = "ok"
        self.assertEqual(await self.d.dispatch("ddi.mount", {}), CURRENT)

    async def test_apples_signing_server_is_not_the_iphone(self):
        gone = type("ConnectTimeout", (OSError,), {"__module__": "requests.exceptions"})
        self.phone.mount_error = gone("timed out")
        e = await self.fails(self.d.dispatch("ddi.mount", {}))
        self.assertEqual(e.code, "ddi")
        self.assertIn("Apple's signing server", e.message)
        self.assertEqual(self.phases()[-1], "failed")


class Security(Harness, unittest.IsolatedAsyncioTestCase):
    async def refused(self, word):
        e = await self.fails(self.d.dispatch("ddi.mount", {}))
        self.assertEqual((e.code, self.mounts(), self.leftovers()), ("ddi-download", [], []))
        self.assertIn(word, e.message)
        return e

    async def test_an_unknown_certificate(self):
        self.patch(self.dl, "tls_context", ssl.create_default_context)
        await self.refused("isn't secure")
        self.assertEqual(self.server.requests, [])

    async def test_a_certificate_for_another_host(self):
        self.d.ddi_download.source.url_format = self.server.url.replace("127.0.0.1", "localhost") + "/{ref}/{path}"
        with mock.patch.dict(os.environ, {"NO_PROXY": "localhost", "no_proxy": "localhost"}):
            await self.refused("isn't secure")
        self.assertEqual(self.server.requests, [])

    def test_the_default_context_checks_certificates(self):
        with mock.patch.dict(os.environ):
            context = self.dl.tls_context() if self.dl.tls_context is not up.trusted else up.trusted()
        self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))

    async def test_plain_http_is_never_used(self):
        plain = up.ImageServer(tls=False)
        self.addCleanup(plain.close)
        self.server.mode, self.server.location = 302, plain.url + "/x"
        await self.refused("isn't secure")
        self.d.ddi_download.source.url_format = plain.url + "/{ref}/{path}"
        await self.refused("isn't secure")
        self.assertEqual(plain.requests, [])

    async def test_redirects(self):
        other = up.ImageServer()
        self.addCleanup(other.close)
        self.server.mode, self.server.location = 302, other.url + "/BuildManifest.plist"
        await self.refused("arrived damaged")               # followed: each file is the manifest now
        self.assertGreater(len(other.requests), 1)
        self.server.location = "/again"
        asked = len(self.server.requests)
        await self.refused("in circles")
        self.assertEqual(len(self.server.requests), asked + 4)

    async def test_what_the_server_says_is_not_shown(self):
        self.server.mode = 500
        e = await self.refused("error 500")
        self.assertNotIn("<", e.message + e.detail)

    async def test_only_the_pinned_files_are_asked_for(self):
        await self.d.dispatch("ddi.mount", {})
        root = f"/{self.d.ddi_download.source.ref}/PersonalizedImages/Xcode_iOS_DDI_Cryptex/"
        self.assertEqual(set(self.server.requests), {root + name for name in (
            "BuildManifest.plist", "Image.dmg.trustcache", "Image.dmg.cryptex_info", "Image.dmg.root_hash", "Image.dmg")})
        self.assertEqual(len(self.server.requests), 4 + 1 + self.dl.PARTS)

    async def test_a_link_in_the_cache_is_replaced_not_followed(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            Path(elsewhere, "Image.dmg").write_bytes(b"mine")
            self.cache.symlink_to(elsewhere)
            await self.d.dispatch("ddi.mount", {})
            self.assertEqual([p.read_bytes() for p in Path(elsewhere).iterdir()], [b"mine"])
        self.assertFalse(self.cache.is_symlink())
        self.assertEqual((self.cache.stat().st_mode & 0o777, (self.cache / "Image.dmg").stat().st_mode & 0o777), (0o700, 0o600))

    async def test_the_temporary_folder_is_private(self):
        task = await self.held(self.d.dispatch("ddi.mount", {}))
        tmp, = self.leftovers()
        self.assertEqual(tmp.stat().st_mode & 0o777, 0o700)
        self.assertFalse(any(tmp.rglob("BuildManifest.plist")))         # it comes last
        self.server.go.set()
        await task


class Leaks(Harness, unittest.IsolatedAsyncioTestCase):
    def open_now(self) -> tuple:
        gc.collect()
        mine = [t for t in threading.enumerate() if t.name.startswith("ddi-download")]
        jobs = [o for o in gc.get_objects() if isinstance(o, (self.dl._Job, self.dl._Https))]
        sockets = [f for f in self.fds() if f.startswith("socket:")]
        return len(mine), len(jobs), len(sockets), len(asyncio.all_tasks()), self.leftovers()

    @staticmethod
    def fds() -> list[str]:
        out = []
        for fd in os.listdir("/proc/self/fd"):
            try:
                out.append(os.readlink(f"/proc/self/fd/{fd}"))
            except OSError:
                pass
        return out

    async def test_failed_and_cancelled_downloads_leave_nothing(self):
        self.patch(self.dl, "STALL_S", 0.1)
        await self.fails(self.once("drop"))                             # imports, the first worker threads
        await self.settled(None)
        start = self.open_now()
        for _ in range(8):
            for mode in ("drop", "hold", 503, "damaged"):
                await self.fails(self.once(mode))
            await self.cancelled()
        self.server.go.set()                                            # its side of the held connections
        await self.settled(start)
        self.assertEqual(self.open_now(), start)
        self.assertEqual((start[0], start[1], start[4]), (0, 0, []))

    async def once(self, mode):
        self.server.mode = mode
        await self.d.ddi_download.get("cryptex")

    async def cancelled(self):
        self.server.reached.clear()
        task = await self.held(self.d.ddi_download.get("cryptex"))
        self.d.ddi_download.close()
        self.assertEqual((await self.fails(task)).code, "cancelled")

    async def settled(self, want):
        """The local server's threads close their side of a connection a moment later."""
        deadline = time.monotonic() + WAIT
        last = None
        while time.monotonic() < deadline:
            now = self.open_now()
            if now == (last if want is None else want):
                return
            last = now
            await asyncio.sleep(0.1)

    async def test_what_a_killed_daemon_left_is_removed(self):
        gone = self.home / f"{self.dl.TMP_PREFIX}999999999-x"
        busy = self.home / f"{self.dl.TMP_PREFIX}{os.getppid()}-x"
        old = self.home / f"{self.dl.TMP_PREFIX}{os.getppid()}-y"
        for folder in (gone, busy, old):
            folder.mkdir()
            (folder / "Image.dmg").write_bytes(b"half")
        os.utime(old, (1, 1))
        await self.d.dispatch("ddi.mount", {})
        self.assertEqual(self.leftovers(), [busy])                      # another process may still be downloading

    async def test_a_name_lookup_that_hangs_holds_nobody(self):
        go = threading.Event()
        self.addCleanup(go.set)

        def lookup(*a, **k):
            go.wait(WAIT)
            raise socket.gaierror(-3, "x")
        self.patch(self.dl, "STALL_S", 0.05)
        self.patch(self.dl, "ABORT_S", 0.05)
        with mock.patch.object(self.dl.socket, "getaddrinfo", side_effect=lookup):
            t0 = time.monotonic()
            e = await self.fails(self.d.dispatch("ddi.mount", {}))
            self.assertLess(time.monotonic() - t0, 2)
            self.assertIn("can't be reached", e.message)
            self.assertEqual(self.leftovers(), [])
            go.set()
            await self.until(lambda: self.open_now()[0] == 0)


class Speed(Harness, unittest.IsolatedAsyncioTestCase):
    async def test_the_image_comes_over_several_connections(self):
        self.server.rate = len(up.IMAGE)                                # a second for each connection
        t0 = time.monotonic()
        await self.d.dispatch("ddi.mount", {})
        self.assertLess(time.monotonic() - t0, 0.8)
        self.assertEqual((self.cache / "Image.dmg").read_bytes(), up.IMAGE)

    async def test_a_server_without_ranges(self):
        self.server.ranges = False
        await self.d.dispatch("ddi.mount", {})
        self.assertEqual((self.cache / "Image.dmg").read_bytes(), up.IMAGE)
        self.assertEqual(self.server.requests.count(self.server.requests[0]), 2)      # its size, then all of it

    async def test_progress_is_throttled(self):
        self.patch(self.dl, "EVENT_S", 0.1)
        self.server.rate = len(up.IMAGE) // 2                           # half a second in all, in 100 pieces
        await self.d.dispatch("ddi.mount", {})
        shown = [d for n, d in self.events if n == "ddiProgress" and d["phase"] == "downloading"]
        self.assertLessEqual(len(shown), 9)
        self.assertGreaterEqual(len(shown), 3)


class Personalized(Harness, unittest.IsolatedAsyncioTestCase):
    """The image before iOS 27, whose manifest pymobiledevice3 writes before the last file."""
    kind = "personalized"

    async def test_a_cut_off_cache_is_downloaded_again(self):
        await self.d.dispatch("ddi.mount", {})
        self.assertEqual(self.server.images, 1)
        for damage in (lambda p: p.unlink(), lambda p: p.write_bytes(b"")):
            damage(self.cache / "Image.trustcache")
            self.assertFalse(await self.d.ddi_download.ready(self.kind))
            self.phone.mounted = False
            await self.d.dispatch("ddi.mount", {})
            self.assertGreater((self.cache / "Image.trustcache").stat().st_size, 0)
        self.assertEqual(self.server.images, 3)


class Update(Harness, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.phone.mounted, self.phone.build = True, "26A1"

    async def test_replaces_after_the_download(self):
        task = await self.held(self.d.dispatch("ddi.update", {}))
        await asyncio.wait_for(self.s.ensure_ddi(), 1)          # the old image stays usable
        self.assertEqual(self.mounts(), [])
        self.server.go.set()
        self.assertEqual(await asyncio.wait_for(task, WAIT), {**CURRENT, "replaced": True})

    async def test_refuses_before_downloading(self):
        await self.d.resources.acquire("mirror", None, lambda: 1)
        self.assertEqual((await self.fails(self.d.dispatch("ddi.update", {}))).code, "busy")
        self.assertEqual(self.server.requests, [])

    async def test_refuses_what_started_meanwhile(self):
        task = await self.held(self.d.dispatch("ddi.update", {}))
        await self.d.resources.acquire("mirror", None, lambda: 1)
        self.server.go.set()
        e = await self.fails(task)
        self.assertEqual((e.code, self.mounts()), ("busy", []))
        await self.d.resources.release("mirror", None)
        self.assertTrue((await self.d.dispatch("ddi.update", {}))["replaced"])
        self.assertEqual(self.server.images, 1)

    async def test_two_updates_replace_once(self):
        first = await self.held(self.d.dispatch("ddi.update", {}))
        second = asyncio.ensure_future(self.d.dispatch("ddi.update", {}))
        await asyncio.sleep(0.05)
        self.server.go.set()
        done = await asyncio.wait_for(asyncio.gather(first, second), WAIT)
        self.assertEqual(sorted(r["replaced"] for r in done), [False, True])
        self.assertEqual(self.mounts(), ["replace"])

    async def test_a_failed_download_offers_the_update_again(self):
        self.server.mode = "drop"
        e = await self.fails(self.d.dispatch("ddi.update", {}))
        self.assertEqual((e.code, e.fix["action"], self.phone.build), ("ddi-download", "ddi-update", "26A1"))


class Silent:
    """A server that accepts and never answers."""

    def __init__(self, case):
        self._socket = socket.create_server(("127.0.0.1", 0))
        case.addCleanup(self._socket.close)
        self.url = f"http://127.0.0.1:{self._socket.getsockname()[1]}/"


class StalledSigning(Harness, unittest.IsolatedAsyncioTestCase):
    """Apple's signing server accepts the request and never answers."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from iosstudio.device import link
        self.patch(link, "SIGNING_TIMEOUT_S", (0.6, 0.6))
        url = Silent(self).url
        if up.REAL:
            from pymobiledevice3.restore import tss
            link.bound_signing(tss)
            self.patch(tss, "TSS_CONTROLLER_ACTION_URL", url)
            sign = tss.TSSRequest().send_receive
        else:
            timed_out = type("ReadTimeout", (OSError,), {"__module__": "requests.exceptions"})

            def post(url, timeout=None):
                try:
                    with socket.create_connection(("127.0.0.1", int(url.rsplit(":", 1)[1][:-1])), timeout[0]) as s:
                        s.settimeout(timeout[1])
                        s.recv(1)
                except TimeoutError as exc:
                    raise timed_out("timed out") from exc
            tss = types.SimpleNamespace(requests=types.SimpleNamespace(post=post),
                                        ThreadPoolExecutor=concurrent.futures.ThreadPoolExecutor)
            link.bound_signing(tss)

            async def sign():                                   # as TSSRequest.send_receive does it
                with tss.ThreadPoolExecutor() as executor:
                    await asyncio.get_running_loop().run_in_executor(executor, lambda: tss.requests.post(url))
        await self.s.download_ddi()
        self.signing = asyncio.Event()

        async def auto_mount(rsd, replace=False):
            self.signing.set()
            await sign()
        self.d.pmd3.auto_mount = auto_mount
        await self.d.dispatch("ddi.status", {})
        self.before = set(threading.enumerate())

    async def worst_lag(self, task) -> float:
        worst = 0.0
        while not task.done():
            t0 = time.monotonic()
            await asyncio.sleep(0.01)
            worst = max(worst, time.monotonic() - t0)
        return worst

    async def threads_end(self):
        await self.until(lambda: not [t for t in set(threading.enumerate()) - self.before
                                      if not t.name.startswith("asyncio")])       # the loop's own, reused workers

    async def test_it_ends_at_its_limit_and_the_daemon_answers_meanwhile(self):
        t0 = time.monotonic()
        task = asyncio.ensure_future(self.d.dispatch("ddi.mount", {}))
        await self.signing.wait()
        self.assertTrue((await self.d.dispatch("daemon.ping", {}))["pong"])
        self.assertLess(await self.worst_lag(task), 0.3)
        self.assertLess(time.monotonic() - t0, 3)
        self.assertIn("Apple's signing server", (await self.fails(task)).message)
        await self.threads_end()

    async def test_a_mount_that_gives_up_first_does_not_wait_for_it(self):
        self.patch(self.daemon_mod, "MOUNT_S", 0.1)
        task = asyncio.ensure_future(self.d.dispatch("ddi.mount", {}))
        self.assertLess(await self.worst_lag(task), 0.3)
        await self.fails(task)
        await self.threads_end()


class Signing(unittest.IsolatedAsyncioTestCase):
    async def test_a_cancelled_request_does_not_freeze_the_loop(self):
        from iosstudio.device import link
        go, seen = threading.Event(), {}
        self.addCleanup(go.set)

        def post(url, timeout=None):
            seen["timeout"] = timeout
            go.wait(WAIT)
        tss = types.SimpleNamespace(requests=types.SimpleNamespace(post=post, get=1),
                                    ThreadPoolExecutor=concurrent.futures.ThreadPoolExecutor)
        link.bound_signing(tss)
        link.bound_signing(tss)                                 # once is enough
        self.assertEqual(tss.requests.get, 1)

        async def sign():                                       # as TSSRequest.send_receive does it
            with tss.ThreadPoolExecutor() as executor:
                await asyncio.get_running_loop().run_in_executor(executor, tss.requests.post, "https://gs.example")
        task = asyncio.ensure_future(sign())
        while not seen:
            await asyncio.sleep(0.005)
        t0 = time.monotonic()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertLess(time.monotonic() - t0, WAIT / 2)
        self.assertEqual(seen["timeout"], link.SIGNING_TIMEOUT_S)


@unittest.skipUnless(have_pmd3(), "needs the real pymobiledevice3")
class RealUpstream(unittest.TestCase):
    """pymobiledevice3's own fetch functions, as auto_mount calls them, find what ImageDownload put there."""

    def test_the_cache_is_complete_for_auto_mount(self):
        from pymobiledevice3.restore import tss
        from pymobiledevice3.services import cryptexd, mobile_image_mounter

        from iosstudio.device.real import ddi_download as dl
        server = up.ImageServer(mobile_image_mounter.LATEST_DDI_BUILD_ID)
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            download = dl.ImageDownload(up.source(server, home), None, lambda data: None, lambda text: None)
            loop = types.SimpleNamespace(call_soon_threadsafe=lambda *a: None)
            for kind, module, load in (("cryptex", cryptexd, cryptexd.load_cryptex1_assets),
                                       ("personalized", mobile_image_mounter, mobile_image_mounter.fetch_personalized_ddi)):
                with mock.patch.object(dl, "tls_context", up.trusted):
                    download._work(dl._Job(kind, loop, None))
                with mock.patch.object(module, "get_home_folder", lambda: home), \
                        mock.patch("requests.get", side_effect=AssertionError("downloaded again")):
                    got = load()
                if kind == "cryptex":
                    self.assertEqual((got.image, got.trustcache, got.info, got.volumehash),
                                     (up.IMAGE, *(n.encode() for n in list(dl.KINDS[kind][1])[:3])))
                else:
                    self.assertEqual([p.read_bytes() for p in (got[0], got[2])], [up.IMAGE, b"Image.dmg.trustcache"])
        self.assertTrue(tss._iosstudio_bounded)


class Demo(DemoHarness, unittest.IsolatedAsyncioTestCase):
    async def start(self, **env):
        p = mock.patch.dict("os.environ", {"IOSSTUDIO_DEMO_DELAY": "0", **env})
        p.start()
        self.addCleanup(p.stop)
        self.events: list = []
        await self.setup_demo()
        from iosstudio.device.features.ddi import demo
        q = mock.patch.object(demo, "event", lambda name, data: self.events.append((name, data)))
        q.start()
        self.addCleanup(q.stop)
        self.addCleanup(demo._set, demo.LATEST)

    def phases(self) -> list:
        return list(dict.fromkeys(d["phase"] for n, d in self.events if n == "ddiProgress"))

    async def test_the_first_load_and_an_update_play_the_same_phases(self):
        for start, cmd, more in (("none", "ddi.mount", {}), ("old", "ddi.update", {"replaced": True})):
            await self.start(IOSSTUDIO_DEMO_DDI=start)
            self.assertEqual(await self.b.dispatch(cmd, {}), {**CURRENT, **more})
            self.assertEqual(self.phases(), ["downloading", "downloaded", "installing", "installed"])

    async def test_a_failed_download(self):
        await self.start(IOSSTUDIO_DEMO_DDI="old", IOSSTUDIO_DEMO_FAIL="ddi")
        with self.assertRaises(HelperError) as cm:
            await self.b.dispatch("ddi.update", {})
        self.assertEqual((cm.exception.code, self.phases()), ("ddi-download", ["downloading", "failed"]))


if __name__ == "__main__":
    unittest.main()
