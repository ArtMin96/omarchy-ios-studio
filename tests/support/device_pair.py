"""The two device daemons side by side, for the tests of one feature (test_dev_controls, test_dev_location_route,
test_dev_sysdiagnose): the real Daemon with a connected Session, where only pymobiledevice3's services are fakes, and
the demo backend. Import after devtest.isolate()."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import types
from pathlib import Path
from unittest import mock

from iosstudio.core.output import HelperError
from support.pmd3_stub import stub_pmd3

UDID = "00008150-PAIR"


def shape(v):
    """The structure of a reply: keys and kinds of values."""
    if isinstance(v, dict):
        return {k: shape(x) for k, x in v.items()}
    if isinstance(v, list):
        return [shape(v[0])] if v else []
    return "bool" if isinstance(v, bool) else "num" if isinstance(v, (int, float)) else type(v).__name__


async def until(pred, seconds: float = 5.0) -> None:
    """Let the loop run until pred() holds."""
    end = asyncio.get_running_loop().time() + seconds
    while not pred():
        assert asyncio.get_running_loop().time() < end, "it didn't happen in time"
        await asyncio.sleep(0.002)


class DevicePair:
    """Mix into IsolatedAsyncioTestCase; call setup_pair() in asyncSetUp."""

    async def setup_pair(self, **pmd3) -> None:
        """`pmd3`: names the daemon's pymobiledevice3 shim gets (service classes)."""
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        stub = stub_pmd3()
        stub.__enter__()
        self.addCleanup(stub.__exit__, None, None, None)
        from iosstudio.device.demo import core as demo_core
        from iosstudio.device.demo.daemon import DemoBackend
        from iosstudio.device.real import core, daemon
        self.events: list = []
        self.demo_events: list = []
        for p in (mock.patch.object(core, "BROKER", self._broker(self.events)),
                  mock.patch.object(demo_core, "BROKER", self._broker(self.demo_events)),
                  mock.patch.dict(demo_core.INFO), mock.patch.dict(demo_core.DEVICE)):
            p.start()
            self.addCleanup(p.stop)
        shim = types.SimpleNamespace(version="fake", iter_remote_pair_records_by_identifier=lambda: iter(()), **pmd3)
        self.d = daemon.Daemon(shim)
        self.addAsyncCleanup(self.d.shutdown)
        self.b = DemoBackend(None)
        self.addAsyncCleanup(self.b.shutdown)
        self.assertEqual((self.d.registry.failed, self.b.registry.failed), ({}, {}))
        self.session_class = daemon.Session

    @staticmethod
    def _broker(events: list):
        return types.SimpleNamespace(emit=lambda n, d: events.append((n, d)), syslog=None)

    def connect(self):
        s = self.session_class(self.d, UDID)
        services = {f"com.apple.coredevice.{n}": {"Port": "1"}
                    for n in ("pasteboardservice", "devicecontrol", "diagnosticsservice")}
        s.rsd = types.SimpleNamespace(udid=UDID, all_values={}, peer_info={"Services": services})
        s.where = {"transport": "wifi"}
        s.info["ios"] = "27.2"
        s.connected.set()

        async def ensure_ddi():
            self.ddi = True
        self.ddi = False
        s.ensure_ddi = ensure_ddi
        self.d.session = s
        return s

    def old_image(self, *, helps: bool) -> None:
        """The mounted developer image has no services; `helps`: a newer one has them."""
        async def nothing(*_a):
            return {"build": "27A5228h", "latest": "27C47", "outdated": helps}
        s = self.d.session
        s.rsd.peer_info["Services"].clear()
        s.ddi_state = s._refresh_services = nothing
        self.d.pmd3.ddi_services = None

    def patch_real(self, cmd: str, **names) -> None:
        """Replace names in the real module that registered `cmd`."""
        p = mock.patch.dict(self.d.registry.lookup(cmd).__globals__, names)
        p.start()
        self.addCleanup(p.stop)

    def last(self, name: str, events: list | None = None) -> dict:
        """The newest event of that name ({} when there was none)."""
        return next((d for n, d in reversed(self.events if events is None else events) if n == name), {})

    async def fails(self, code: str, backend, cmd: str, args: dict | None = None) -> HelperError:
        with self.assertRaises(HelperError) as cm:
            await backend.dispatch(cmd, args or {})
        self.assertEqual(cm.exception.code, code, cm.exception)
        return cm.exception
