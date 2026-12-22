"""ios_appearance_get / ios_appearance_set (mcp/iosstudio_mcp/tools/appearance.py) against the demo daemon's own
appearance feature in process, so the replies are the daemon's real ones.

    python -m pytest tests/mcp/test_mcp_appearance.py
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from mcp.server.mcpserver.exceptions import ToolError

from iosstudio.device.demo.daemon import DemoBackend
from iosstudio_mcp.core.registry import to_result
from iosstudio_mcp.state import AppState
from iosstudio_mcp.tools import appearance as T
from support.mcp_fakes import FakeMCP, size_of


class Appearance(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        mcp = FakeMCP()
        with mock.patch.object(T, "tool", lambda m, *a, **k: m.tool(**k)):
            T.register(mcp)
        self.get, self.set = mcp.tools["ios_appearance_get"], mcp.tools["ios_appearance_set"]
        self.ctx = SimpleNamespace(request_context=SimpleNamespace(lifespan_context=AppState()))
        self.d = DemoBackend(None)
        self.addAsyncCleanup(self.d.shutdown)

        async def dcall(state, cmd, args=None, **kw):
            return await self.d.dispatch(cmd, args or {})
        p = mock.patch.object(T.A, "dcall", dcall)
        p.start()
        self.addCleanup(p.stop)

    async def test_get(self):
        r = await self.get(self.ctx)
        self.assertEqual((r.style, r.text_size, r.reduce_motion, r.color_filter), ("light", "large", False, "off"))
        self.assertIsNone(r.increase_contrast)       # iOS can't report it: unknown, not False
        self.assertEqual((r.changed, r.unavailable, r.next_steps), ([], [], []))

    async def test_set_and_restore(self):
        r = await self.set(self.ctx, style="dark", text_size="accessibilityLarge", increase_contrast=True)
        self.assertEqual([(c.setting, c.own) for c in r.changed],
                         [("style", "light"), ("text_size", "large"), ("increase_contrast", None)])
        self.assertIn("restore=true", r.next_steps[0])
        self.assertLess(size_of(to_result(r)), 2000)
        r = await self.set(self.ctx, restore=True)
        self.assertEqual((r.style, r.text_size, r.changed), ("light", "large", []))
        self.assertIn("iOS can't report increase_contrast", r.message)
        self.assertEqual((await self.set(self.ctx, restore=True)).message, "Nothing to restore.")

    async def test_wrong_calls(self):
        with self.assertRaises(ToolError):
            await self.set(self.ctx)
        with self.assertRaises(ToolError):
            await self.set(self.ctx, restore=True, style="dark")


if __name__ == "__main__":
    unittest.main()
