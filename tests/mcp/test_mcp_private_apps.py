"""An agent can't use the iPhone's own apps for calls, contacts and messages through the device tools (SECURITY.md,
"Phone calls", "The iPhone's own apps"). tests/mcp/test_mcp_no_calls.py checks that the server has no tool for calls;
this file checks that the tools it does have refuse those apps.

- Every tool with a parameter that names an app is in TOOLS below, with what happens when the app is one of them. A
  new tool with such a parameter fails `test_every_tool_that_names_an_app_is_decided` until it is added here, which is
  the moment to decide whether the daemon command behind it has to refuse (helper/iosstudio/device/features/apps/private.py).
- The tools marked REFUSED run here for real: through the real @tool wrapper and the real DeviceClient to the demo
  side of the device daemon (the real feature code, with the same guard and the same error as the real side:
  tests/helper/test_dev_ui_private_apps.py), asked for by bundle id and found in front.

    python -m pytest tests/mcp/test_mcp_private_apps.py
"""
from __future__ import annotations

import asyncio
import os
import re
import types
from pathlib import Path
from unittest import mock

from mcp.server.mcpserver.exceptions import ToolError

from iosstudio.core.output import HelperError
from iosstudio.device.features.apps import private as P
from iosstudio_mcp.tools import device as DEVICE_TOOLS
from iosstudio_mcp.tools import metrics as METRICS
from iosstudio_mcp.tools import ui_inspect as UI
from support.mcp_harness import ToolCase

ROOT = Path(__file__).resolve().parents[2]
PHONE, CALL, CONTACTS, FACETIME, MESSAGES = ("com.apple.mobilephone", "com.apple.InCallService",
                                             "com.apple.MobileAddressBook", "com.apple.facetime", "com.apple.MobileSMS")
THE_FIVE = (PHONE, CALL, CONTACTS, FACETIME, MESSAGES)
APP_PARAMETER = re.compile(r"bundle|^app(_id|_name)?$", re.I)
REFUSED = "private-app"
# Daemon commands that start, stop, read or press in an app.
ACTING = {"app.launch", "console.launch", "app.kill", "ui.tree", "ui.press", "ui.audit", "metrics.launchProfile",
          "metrics.leaks", "debug.start"}

# tool -> REFUSED (the daemon answers `private-app`; run below), or why the tool can't show or use such an app.
OWN_BUILDS = "iOS opens an app's files and settings for development builds (files: also apps that share them) only"
DEBUGGER = "the daemon debugs development builds only (not-debuggable) and says so before it starts anything"
TOOLS = {
    "ios_ui_tree": REFUSED,
    "ios_ui_press": REFUSED,
    "ios_a11y_audit": REFUSED,
    "ios_app_launch": REFUSED,
    "ios_app_kill": REFUSED,
    "ios_launch_profile": REFUSED,
    "ios_memory_leaks": REFUSED,
    "ios_app_run_and_capture": "starts and stops the app with app.launch and app.kill, which refuse",
    "ios_screenshot_matrix": "starts the app with app.launch and presses with ui.press, which refuse",
    "ios_app_console_read": "reads what an app printed that was started with app.launch, which refuses",
    "ios_camera_test": "development builds only (not-dev-app), and it starts the app with app.launch",
    "ios_project_create": "the bundle id of a new project on this computer",
    "ios_project_convert": "the bundle id of a project on this computer",
    "ios_app_uninstall": "removes an app after a dry run; it neither shows nor uses it",
    "ios_logs_start": "a filter on the iPhone's log, which iOS strips of private data",
    "ios_crash_list": "a filter on crash reports",
    "ios_pcap_capture": "a filter on network packets",
    "ios_metrics_start": "CPU, memory and energy numbers of a process",
    "ios_files_list": OWN_BUILDS, "ios_files_pull": OWN_BUILDS, "ios_files_push": OWN_BUILDS,
    "ios_files_delete": OWN_BUILDS, "ios_app_defaults": OWN_BUILDS, "ios_app_defaults_set": OWN_BUILDS,
    "ios_app_store": OWN_BUILDS, "ios_app_reset": OWN_BUILDS,
    "ios_debug_backtrace": DEBUGGER, "ios_debug_session_start": DEBUGGER, "ios_debug_editor_start": DEBUGGER,
    "ios_debug_editor_stop": "a debugger bridge on this computer", "ios_debug_editor_status": "a debugger bridge on "
                                                                                            "this computer",
}


def server():
    with mock.patch.dict(os.environ, {"IOSSTUDIO_DEMO": "1"}):
        from iosstudio_mcp import server
        return server


def test_every_tool_that_names_an_app_is_decided():
    tools = asyncio.run(server().mcp.list_tools())
    assert len(tools) >= 100
    naming = {t.name for t in tools if any(APP_PARAMETER.search(k) for k in t.input_schema.get("properties", {}))}
    assert naming - set(TOOLS) == set(), "a tool takes an app: decide in TOOLS whether its daemon command must refuse"
    assert set(TOOLS) - naming == set(), "TOOLS lists a tool that is gone or takes no app any more"
    assert all(isinstance(v, str) and len(v) > 10 for v in TOOLS.values())


def test_the_promise_is_written_down():
    security = " ".join((ROOT / "SECURITY.md").read_text().split())
    assert "**The iPhone's own apps.**" in security
    for name in ("Phone", "Contacts", "Messages", "FaceTime", "screenshot"):
        assert name in security.split("**The iPhone's own apps.**")[1].split("- **")[0], name
    mcp_doc = " ".join((ROOT / "docs" / "mcp.md").read_text().split())
    assert "`private-app`" in mcp_doc and "test_mcp_private_apps.py" in mcp_doc
    protocol = (ROOT / "docs" / "deviced-protocol.md").read_text()
    assert "`private-app`" in protocol and "`system-app`" in protocol
    assert "test_mcp_private_apps.py" in (ROOT / ".claude" / "rules" / "mcp.md").read_text()


class PrivateApps(ToolCase):
    """The tools against the demo side of the device daemon, behind the fake daemon's socket."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from iosstudio.device.demo import core as dcore
        from iosstudio.device.demo.daemon import DemoBackend
        for p in (mock.patch.object(dcore, "BROKER", types.SimpleNamespace(emit=lambda n, d: None)),
                  mock.patch.object(dcore, "running", set(dcore.running))):
            p.start()
            self.addCleanup(p.stop)
        self.backend = DemoBackend(None)
        self.addAsyncCleanup(self.backend.shutdown)
        self.demo_ui = self.backend.registry.lookup("ui.tree").__globals__
        self.demo_apps = self.backend.registry.lookup("app.launch").__globals__
        self.log: list[tuple[str, dict, str | None]] = []     # (command, args, error code or None)
        self.listed: tuple[str, ...] = ()                      # extra apps the iPhone's list shows
        fake = self.daemon

        async def answer(w, msg):
            cmd, args = msg["cmd"], msg.get("args") or {}
            if cmd in ("hello", "subscribe"):
                return await type(fake)._answer(fake, w, msg)
            try:
                data = await self.backend.dispatch(cmd, args)
            except HelperError as exc:
                self.log.append((cmd, args, exc.code))
                return fake._write(w, {"id": msg["id"], "ok": False, "error": exc.to_json()})
            self.log.append((cmd, args, None))
            if cmd == "apps.list":
                data = {**data, "apps": [*data["apps"], *({"bundleId": b, "name": P.private_name(b) or b, "running": True,
                                                           "developer": False} for b in self.listed)]}
            fake._write(w, {"id": msg["id"], "ok": True, "data": data})
        fake._answer = answer

    def acted_on_a_private_app(self) -> list:
        return [(c, a) for c, a, code in self.log if c in ACTING and code is None and P.private_name(a.get("bundleId"))]

    def refusals(self, bid: str) -> list[str]:
        return [c for c, a, code in self.log if code == REFUSED and a.get("bundleId") == bid]

    async def failed_job(self, tool: str, **kw) -> str:
        """The error of a metrics job tool: a ToolError before the job starts, else the failed job's own."""
        try:
            out = (await self.call(METRICS, tool, **kw)).structured_content
        except ToolError as exc:
            return str(exc)
        self.assertEqual(out["state"], "failed", out)
        self.assertIsNone(out.get("result"))
        return out["error"]

    async def asks(self, bid: str) -> dict:
        """One call of each REFUSED tool for `bid` -> what it said."""
        said = {
            "ios_ui_tree": await self.error(UI, "ios_ui_tree", bundle_id=bid),
            "ios_ui_press": await self.error(UI, "ios_ui_press", label="Call", bundle_id=bid),
            "ios_ui_press by id": await self.error(UI, "ios_ui_press", element_id="e1", bundle_id=bid),
            "ios_a11y_audit": await self.error(UI, "ios_a11y_audit", bundle_id=bid),
            "ios_app_launch": await self.error(DEVICE_TOOLS, "ios_app_launch", bundle_id=bid),
            "ios_app_launch with the console": await self.error(DEVICE_TOOLS, "ios_app_launch", bundle_id=bid,
                                                                console=True),
            "ios_app_kill": await self.error(DEVICE_TOOLS, "ios_app_kill", bundle_id=bid),
            "ios_launch_profile": await self.failed_job("ios_launch_profile", bundle_id=bid, confirm=True),
            "ios_memory_leaks": await self.failed_job("ios_memory_leaks", bundle_id=bid, confirm=True),
        }
        self.assertEqual({k.split(" ")[0] for k in said}, {t for t, v in TOOLS.items() if v == REFUSED})
        return said

    async def test_asked_by_bundle_id(self):
        """The worst case: the iPhone's list of your apps shows them too, so every tool passes the app on."""
        self.listed = THE_FIVE
        for bid in THE_FIVE:
            self.log.clear()
            for tool, text in (await self.asks(bid)).items():
                self.assertIn(f"[{REFUSED}]", text, tool)
                self.assertIn("Use the iPhone itself", text, tool)
                self.assertNotIn("Next:", text, tool)                    # nothing to try next
            self.assertEqual(sorted(self.refusals(bid)), sorted([
                "ui.tree", "ui.press", "ui.press", "ui.audit", "app.launch", "app.launch", "app.kill",
                "metrics.launchProfile", "metrics.leaks"]), bid)
            self.assertEqual(self.acted_on_a_private_app(), [])

    async def test_asked_by_bundle_id_as_an_iphone_lists_them(self):
        """A real list of your apps has none of them: the tools that look the app up there stop before the daemon
        is asked to do anything; the screen tools, which pass the bundle id on, are refused by the daemon."""
        for bid in THE_FIVE:
            self.log.clear()
            said = await self.asks(bid)
            for tool, text in said.items():
                if tool.startswith(("ios_ui_", "ios_a11y_")):
                    self.assertIn(f"[{REFUSED}]", text, tool)
                else:
                    self.assertIn(f"No app '{bid}' is installed", text, tool)
            self.assertEqual({c for c, _, _ in self.log} & ACTING, {"ui.tree", "ui.press", "ui.audit"})
            self.assertEqual(self.acted_on_a_private_app(), [])

    async def test_found_in_front(self):
        """No bundle id: the tools take the app in front. A ringing call is not read and not answered."""
        with mock.patch.dict(self.demo_ui, {"front": lambda: CALL}):
            for tool, kw in (("ios_ui_tree", {}), ("ios_ui_press", {"label": "Accept"}), ("ios_a11y_audit", {})):
                text = await self.error(UI, tool, **kw)
                self.assertIn(f"[{REFUSED}]", text, tool)
                self.assertTrue(text.startswith("The call screen is in front on the iPhone."), text)
        self.assertEqual([code for c, _, code in self.log if c in ACTING], [REFUSED] * 3)

    async def test_your_own_app_still_works(self):
        tree = await self.data(UI, "ios_ui_tree")
        self.assertTrue(tree["elements"])
        habits = self.demo_ui["HABITS"]
        res = await self.data(DEVICE_TOOLS, "ios_app_launch", bundle_id=habits, args=["-seed", "1"], env={"A": "1"})
        self.assertEqual((res["bundle_id"], res["pid"]), (habits, 812))
        pressed = await self.data(UI, "ios_ui_press", label="Add habit", bundle_id=habits)
        self.assertTrue(pressed["screen_changed"])

    async def test_no_launch_arguments_for_one_of_the_iphones_own_apps(self):
        """Safari takes a web address as a launch argument, and an address can ask iOS for a call."""
        text = await self.error(DEVICE_TOOLS, "ios_app_launch", bundle_id="com.apple.mobilesafari",
                                args=["-u", "tel:+15555550100"])
        self.assertIn("No app 'com.apple.mobilesafari' is installed", text)   # the list of your apps has no Safari
        self.assertNotIn("app.launch", [c for c, _, _ in self.log])
        # And if a list did show it, the daemon refuses the arguments.
        city, user = "com.example.citytransit", self.demo_apps["_info"]
        with mock.patch.dict(self.demo_apps, {"_info": lambda n, dev, bid: {**user(n, dev, bid),
                                                                            "ApplicationType": "System"}}):
            self.demo_apps["INDEX"].invalidate(self.demo_apps["UDID"])
            self.addCleanup(self.demo_apps["INDEX"].invalidate, self.demo_apps["UDID"])
            for extra in ({"args": ["-u", "tel:+15555550100"]}, {"env": {"URL": "tel:+15555550100"}}):
                text = await self.error(DEVICE_TOOLS, "ios_app_launch", bundle_id=city, **extra)
                self.assertIn(f"[{P.SYSTEM_CODE}]", text)
                self.assertNotIn("5555", text)
            self.assertEqual((await self.data(DEVICE_TOOLS, "ios_app_launch", bundle_id=city))["pid"], 812)
        self.assertEqual([code for c, _, code in self.log if c == "app.launch"], [P.SYSTEM_CODE] * 2 + [None])
