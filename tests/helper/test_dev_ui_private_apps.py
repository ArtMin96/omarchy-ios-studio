"""The iPhone's own apps for calls, contacts and messages are off limits for the device daemon (SECURITY.md, "Phone
calls"; helper/iosstudio/device/features/apps/private.py): no command starts, stops, reads or presses in them, asked
for by bundle id or found in front, on the real side and in demo mode, with the same error.

The real side runs in a real Daemon with a connected Session. The iPhone is a fake at the service boundary: the app
list (installation_proxy), the process list and app launcher (AppServiceService) and the accessibility service
(AccessibilityAudit), which behaves like iOS 27: it answers only for the process it was pointed at, and only while that
process is the app in front. Elements of every process on screen come back in VoiceOver order, so a call's banner over
an app is there too.

    .venv/bin/pytest -q tests/helper/test_dev_ui_private_apps.py
    cd tests && PYTHONPATH=../helper:. ~/pymobile3-venv/bin/python -m unittest helper.test_dev_ui_private_apps
"""
from __future__ import annotations

import asyncio
import enum
import re
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from support import devtest
from support.pmd3_stub import stub_pmd3

devtest.isolate()

from iosstudio.core.output import HelperError  # noqa: E402
from iosstudio.device.features.apps import private as P  # noqa: E402
from iosstudio.features import ui_inspect as U  # noqa: E402

UDID = "00008150-PRIVATEAPPS"
OWN = "XTL-TEAM1.com.example.habits"
SAFARI = "com.apple.mobilesafari"
SETTINGS = "com.apple.Preferences"
# As the iPhone spells them (an iOS 27 app list), and what each is.
PHONE, CALL, CONTACTS, FACETIME, MESSAGES = ("com.apple.mobilephone", "com.apple.InCallService",
                                             "com.apple.MobileAddressBook", "com.apple.facetime", "com.apple.MobileSMS")
THE_FIVE = (PHONE, CALL, CONTACTS, FACETIME, MESSAGES)
SPELLINGS = (*THE_FIVE, "COM.APPLE.MOBILEPHONE", "com.apple.incallservice", " com.apple.MobileSMS ",
             "XTL-TEAM1.com.apple.mobilephone", "com.apple.PeopleViewService", "com.apple.mobilesms.compose",
             "com.apple.Spotlight", "com.apple.springboard")
PIDS = {OWN: 900, SAFARI: 300, SETTINGS: 310, PHONE: 501, CALL: 950, CONTACTS: 503, FACETIME: 505, MESSAGES: 504}
_SLEEP = asyncio.sleep


def app_dir(bid: str) -> str:
    name = bid.rsplit(".", 1)[-1]
    return f"/private/var/containers/Bundle/Application/{name}/{name}.app" if bid == OWN else f"/Applications/{name}.app"


def info(bid: str) -> dict:
    name = bid.rsplit(".", 1)[-1]
    return {"CFBundleDisplayName": name, "CFBundleExecutable": name, "Path": app_dir(bid),
            "ApplicationType": "User" if bid == OWN else "System",
            "SignerIdentity": "Apple Development: Alex (TEAM1)" if bid == OWN else "",
            "Entitlements": {"get-task-allow": bid == OWN}}


def proc(bid: str) -> dict:
    name = bid.rsplit(".", 1)[-1]
    return {"processIdentifier": PIDS[bid], "executableURL": {"relative": f"file://{app_dir(bid)}/{name}"}}


SPRINGBOARD = {"processIdentifier": 990,
               "executableURL": {"relative": "file:///System/Library/CoreServices/SpringBoard.app/SpringBoard"}}


class Direction(enum.Enum):
    Previous = 3
    Next = 4
    First = 5
    Last = 6


class Phone:
    """What is on the fake iPhone and what was done to it."""

    def __init__(self):
        self.apps = {b: info(b) for b in PIDS}
        self.procs = [proc(OWN), proc(SAFARI), proc(SETTINGS)]
        self.front: int | None = PIDS[OWN]
        self.screen: list[tuple[int, str]] = [(PIDS[OWN], "Habits"), (PIDS[OWN], "Add habit")]
        self.launched: list = []
        self.signals: list = []
        self.pressed: list[str] = []
        self.ax_opened = 0
        self.targeted: list[int] = []

    def show(self, bid: str, *labels: str) -> None:
        """`bid` runs and is the app in front, with these elements."""
        if proc(bid) not in self.procs:
            self.procs.append(proc(bid))
        self.front = PIDS[bid]
        self.screen = [(PIDS[bid], x) for x in labels]

    def element(self, i: int) -> bytes:
        return self.screen[i][0].to_bytes(4, "little") + i.to_bytes(4, "little")

    def label_of(self, b: bytes) -> str:
        return self.screen[int.from_bytes(b[4:8], "little")][1]


def services(phone: Phone, focus_event: str):
    class InstallationProxyService(devtest.Svc):
        async def lookup(self, opts):
            ids, kind = opts.get("BundleIDs"), opts.get("ApplicationType", "Any")
            return {k: v for k, v in phone.apps.items()
                    if (ids is None or k in ids) and (kind == "Any" or v.get("ApplicationType") == kind)}

    class AppServiceService(devtest.Svc):
        async def list_processes(self):
            return list(phone.procs)

        async def launch_application(self, bid, args, kill_existing, start_suspended, env, **kw):
            phone.launched.append((bid, list(args), dict(env)))
            return {"processToken": {"processIdentifier": 4242}}

        async def send_signal_to_process(self, pid, sig):
            phone.signals.append(pid)

    class AccessibilityAudit(devtest.Svc):
        def __init__(self, rsd=None, *a, **k):
            super().__init__(rsd, *a, **k)
            phone.ax_opened += 1
            self._event_queue: asyncio.Queue = asyncio.Queue()
            self.pid = None
            self.at = None

        async def _invoke(self, selector, *args, expects_reply=True):
            if selector == "deviceSetAuditTargetPid:":
                self.pid, self.at = int(args[0]), None
                phone.targeted.append(self.pid)
            elif selector == "deviceElement:performAction:withValue:":
                phone.pressed.append(phone.label_of(args[0]))

        @staticmethod
        def _serialize_element(b):
            return b

        @staticmethod
        def _extract_event_payload(args):
            return args[0] if args else None

        async def set_app_monitoring_enabled(self, on):
            pass

        async def set_monitored_event_type(self, kind=None):
            pass

        async def move_focus(self, direction):
            if self.pid != phone.front or not phone.screen:     # iOS 27: silent for an app that isn't in front
                return
            n = len(phone.screen)
            new = {"First": 0, "Last": n - 1, "Next": 0 if self.at is None else (self.at + 1) % n,
                   "Previous": n - 1 if self.at is None else (self.at - 1) % n}[direction.name]
            if new == self.at:
                return
            self.at = new
            self._event_queue.put_nowait((focus_event, [{"ElementValue_v1": {"PlatformElementValue_v1": {
                "_bytes": phone.element(new).hex()}}}]))

        async def element_attribute(self, b, name):
            return phone.label_of(b) if name == "Label" else None

        async def supported_audits_types(self):
            return [12, 100]

        async def run_audit(self, run):
            return []

    return InstallationProxyService, AppServiceService, AccessibilityAudit


class RealCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        stub = stub_pmd3()
        stub.__enter__()
        self.addCleanup(stub.__exit__, None, None, None)
        from iosstudio.device.real import core, daemon
        self.phone = Phone()
        self.ui = None
        ip, apps, ax = services(self.phone, "hostInspectorCurrentElementChanged:")
        self.patch(mock.patch.object(core, "BROKER", types.SimpleNamespace(emit=lambda n, d: None, syslog=None)))
        self.d = daemon.Daemon(types.SimpleNamespace(
            version="fake", iter_remote_pair_records_by_identifier=lambda: iter(()), InstallationProxyService=ip,
            AppServiceService=apps, exceptions=types.SimpleNamespace(CoreDeviceError=type("CoreDeviceError", (Exception,), {}))))
        self.addAsyncCleanup(self.d.shutdown)
        self.ui = self.d.registry.lookup("ui.tree").__globals__
        index = self.ui["INDEX"]
        for p in (mock.patch.object(index, "cache_dir", self.tmp), mock.patch.object(index, "_devs", {}),
                  mock.patch.object(index, "_tasks", {}), mock.patch.object(index, "_gen", {})):
            self.patch(p)

        async def next_focus(ax_, wait):
            """real._next_focus without its wait: the fake iPhone has answered before move_focus returns."""
            while not ax_._event_queue.empty():
                name, args = ax_._event_queue.get_nowait()
                data = self.ui["_focus_payload"](ax_, args) if name == self.ui["FOCUS_EVENT"] else None
                if data is not None:
                    return U.to_plain(data)
            return None

        async def no_sleep(delay, result=None):
            return await _SLEEP(0, result)

        self.patch(mock.patch.dict(self.ui, {"AccessibilityAudit": ax, "Direction": Direction,
                                             "deserialize_object": lambda x: x, "_next_focus": next_focus}))
        self.patch(mock.patch("asyncio.sleep", no_sleep))
        s = daemon.Session(self.d, UDID)
        s.rsd = types.SimpleNamespace(udid=UDID, all_values={})
        s.where = {"transport": "wifi"}
        s.connected.set()

        async def ensure_ddi(*a, **k):
            return None
        s.ensure_ddi = ensure_ddi
        self.d.session = s

    def patch(self, p):
        p.start()
        self.addCleanup(p.stop)

    async def refused(self, cmd: str, args: dict, code: str = P.CODE) -> HelperError:
        with self.assertRaises(HelperError) as cm:
            await self.d.dispatch(cmd, args)
        self.assertEqual(cm.exception.code, code, f"{cmd} {args}: {cm.exception.message}")
        return cm.exception

    def untouched(self):
        ph = self.phone
        self.assertEqual((ph.launched, ph.signals, ph.pressed, ph.ax_opened), ([], [], [], 0))


FEATURES = Path(__file__).resolve().parents[2] / "helper" / "iosstudio" / "device" / "features"
TAKES_AN_APP = re.compile(r'\ba(rgs)?(\.get\(|\[)"bundleId"')
OWN_BUILDS = "iOS opens an app's container for development builds (files: also apps that share them) only"
# feature folder -> what happens when the app is one for calls, contacts or messages
DECIDED = {
    "apps": "app.launch and app.kill refuse; installing or removing an app neither shows nor uses it",
    "ui": "ui.tree, ui.press and ui.audit refuse, asked for or found in front",
    "console": "console.launch refuses; the other commands read what an app printed that was started here",
    "metrics": "launchProfile (ends and starts the app) and leaks (reads its memory) refuse; start samples numbers",
    "debug": "development builds only (not-debuggable), checked before anything is started",
    "cameratest": "development builds only (not-dev-app), and it starts the app with app.launch",
    "appdata": OWN_BUILDS, "files": OWN_BUILDS, "hotreload": OWN_BUILDS,
    "pcap": "a filter on network packets",
}


class EveryFeatureThatTakesAnApp(unittest.TestCase):
    def test_is_decided(self):
        """A new feature with a `bundleId` argument fails here until it is added to DECIDED: the moment to ask
        whether it starts, stops, reads or presses in an app, and then has to call refuse_private()."""
        found = {p.parent.name for p in FEATURES.glob("*/*.py") if TAKES_AN_APP.search(p.read_text())}
        self.assertEqual(found, set(DECIDED))

    def test_the_guard_is_where_the_table_says(self):
        for folder, files in {"apps": ("real.py", "demo.py"), "ui": ("real.py", "demo.py"), "console": ("core.py",),
                              "metrics": ("core.py",)}.items():
            for name in files:
                self.assertIn("refuse_private(", (FEATURES / folder / name).read_text(), f"{folder}/{name}")


class TheList(unittest.TestCase):
    def test_the_apps_for_calls_contacts_and_messages_are_on_it(self):
        for bid in SPELLINGS:
            self.assertIsNotNone(P.private_name(bid), bid)
        self.assertEqual(P.private_name(PHONE), "Phone")
        self.assertEqual(set(P.PRIVATE_APPS), {k.casefold() for k in P.PRIVATE_APPS})     # looked up without case

    def test_apps_for_development_are_not(self):
        for bid in (OWN, "com.example.habits", SAFARI, SETTINGS, "com.apple.mobilemail", "com.apple.shortcuts",
                    "com.apple.mobilephone.extra", "com.example.com.apple.mobilephone", "", None):
            self.assertIsNone(P.private_name(bid), bid)

    def test_the_error_is_plain_and_has_no_terminal_command(self):
        with self.assertRaises(HelperError) as cm:
            P.refuse_private(CALL, in_front=True)
        e = cm.exception.to_json()
        self.assertEqual(set(e), {"code", "message"})                   # nowhere in the app to send people: no fix
        self.assertTrue(e["message"].startswith("The call screen is in front on the iPhone."))
        self.assertNotRegex(e["message"], r"`|\$|sudo|python|terminal|com\.apple")
        with self.assertRaises(HelperError) as cm:
            P.refuse_private(PHONE)
        self.assertEqual(cm.exception.to_json(), {"code": "private-app", "message": (
            "iOS Studio never starts, stops, reads or presses in Phone: calls, contacts and messages on the iPhone "
            "are yours alone. Use the iPhone itself for that.")})
        P.refuse_private(OWN)
        P.refuse_private(None, in_front=True)


class AskedByBundleId(RealCase):
    async def test_the_screen_tools_refuse(self):
        self.phone.show(PHONE, "Recents", "Alex Example, mobile", "Keypad")
        for bid in SPELLINGS:
            for cmd, args in (("ui.tree", {}), ("ui.press", {"label": "Keypad"}), ("ui.press", {"id": "e1"}),
                              ("ui.audit", {})):
                e = await self.refused(cmd, {"bundleId": bid, **args})
                self.assertIsNone(e.fix)
                self.assertNotIn("Alex", e.message + str(e.detail))
        self.untouched()                                                 # not even an accessibility session

    async def test_launch_and_stop_refuse(self):
        self.phone.procs.append(proc(PHONE))
        for bid in SPELLINGS:
            await self.refused("app.launch", {"bundleId": bid})
            await self.refused("app.launch", {"bundleId": bid, "console": True})
            await self.refused("console.launch", {"bundleId": bid})
            await self.refused("app.kill", {"bundleId": bid})
            await self.refused("metrics.launchProfile", {"bundleId": bid})
            await self.refused("metrics.leaks", {"bundleId": bid})
        self.untouched()
        self.assertEqual((await self.d.dispatch("console.list", {})).get("sessions"), [])

    async def test_your_app_safari_and_settings_still_work(self):
        tree = await self.d.dispatch("ui.tree", {"bundleId": "com.example.habits"})
        self.assertEqual([e["label"] for e in tree["elements"]], ["Habits", "Add habit"])
        self.assertEqual(tree["bundleId"], OWN)
        for bid, label in ((SAFARI, "Address"), (SETTINGS, "General")):
            self.phone.show(bid, label)
            tree = await self.d.dispatch("ui.tree", {"bundleId": bid})
            self.assertEqual([e["label"] for e in tree["elements"]], [label])
            out = await self.d.dispatch("ui.press", {"bundleId": bid, "label": label})
            self.assertEqual(out["pressed"]["label"], label)
            self.assertEqual((await self.d.dispatch("app.launch", {"bundleId": bid}))["pid"], 4242)
            self.assertEqual((await self.d.dispatch("app.kill", {"bundleId": bid}))["killed"], [PIDS[bid]])
        self.assertEqual(self.phone.pressed, ["Address", "General"])


class FoundInFront(RealCase):
    async def test_a_ringing_call_is_not_read_and_not_answered(self):
        self.phone.show(CALL, "Alex Example", "Decline", "Accept")       # newer than your app, which is behind it
        for cmd, args in (("ui.tree", {}), ("ui.press", {"label": "Accept"}), ("ui.audit", {})):
            e = await self.refused(cmd, args)
            self.assertTrue(e.message.startswith("The call screen is in front on the iPhone."), e.message)
            self.assertNotIn("Alex", e.message + str(e.detail))
        self.assertEqual(self.phone.pressed, [])
        self.assertNotIn(PIDS[OWN], self.phone.targeted)                 # it didn't go on to the app behind the call

    async def test_each_of_the_five_in_front(self):
        for bid in THE_FIVE:
            self.phone.procs = [proc(OWN), proc(SAFARI)]
            self.phone.show(bid, "Alex Example", "Call")
            await self.refused("ui.tree", {})
            await self.refused("ui.press", {"label": "Call"})
        self.assertEqual(self.phone.pressed, [])

    async def test_an_id_from_an_earlier_read_can_not_reach_a_call(self):
        tree = await self.d.dispatch("ui.tree", {})
        self.assertEqual(tree["bundleId"], OWN)
        self.phone.show(CALL, "Alex Example", "Accept")
        await self.refused("ui.press", {"id": "e2"}, "wrong-app")        # the id's app is no longer in front
        self.assertEqual(self.phone.pressed, [])

    async def test_a_call_behind_your_app_changes_nothing(self):
        self.phone.procs.append(proc(PHONE))                             # Phone runs, as it mostly does; it isn't in front
        tree = await self.d.dispatch("ui.tree", {})
        self.assertEqual((tree["bundleId"], [e["label"] for e in tree["elements"]]), (OWN, ["Habits", "Add habit"]))

    async def test_the_home_screen_is_never_picked(self):
        """SpringBoard is not in the iPhone's app list, so it is no candidate: its widgets, the Lock Screen and a
        call's banner there are not read."""
        self.phone.procs = [SPRINGBOARD]
        self.phone.front, self.phone.screen = 990, [(990, "Phone"), (990, "Alex Example, widget")]
        await self.refused("ui.tree", {}, "no-app-in-front")
        await self.refused("ui.tree", {"bundleId": "com.apple.springboard"})
        self.assertEqual(self.phone.targeted, [])


class ACallOverYourApp(RealCase):
    """The banner of an incoming call belongs to another process than the app under it."""

    async def test_a_banner_first_in_reading_order_stops_the_tools(self):
        self.phone.procs.append(proc(CALL))
        self.phone.screen = [(PIDS[CALL], "Alex Example"), (PIDS[CALL], "Accept"), *self.phone.screen]
        await self.refused("ui.tree", {}, "no-app-in-front")
        await self.refused("ui.press", {"bundleId": OWN, "label": "Accept"}, "wrong-app")
        self.assertEqual(self.phone.pressed, [])

    async def test_a_banner_later_in_reading_order_is_left_out_and_can_not_be_pressed(self):
        self.phone.procs.append(proc(CALL))
        self.phone.screen = [*self.phone.screen, (PIDS[CALL], "Alex Example"), (PIDS[CALL], "Accept")]
        tree = await self.d.dispatch("ui.tree", {"raw": True})
        self.assertEqual([e["label"] for e in tree["elements"]], ["Habits", "Add habit"])
        self.assertEqual(tree["otherProcessElements"], 2)
        self.assertNotIn("Alex", repr(tree))
        for args in ({"label": "Accept"}, {"label": "accept", "match": "contains"}, {"label": "Alex Example"}):
            await self.refused("ui.press", args, "no-element")
        await self.refused("ui.press", {"id": "e4"}, "stale-element")
        self.assertEqual(self.phone.pressed, [])
        out = await self.d.dispatch("ui.press", {"label": "Add habit"})
        self.assertEqual((out["pressed"]["label"], self.phone.pressed), ("Add habit", ["Add habit"]))
        self.assertNotIn("Alex", repr(out))


class LaunchOptions(RealCase):
    async def test_arguments_and_environment_only_go_to_apps_you_installed(self):
        for extra in ({"args": ["-u", "tel:+15555550100"]}, {"env": {"URL": "tel:+15555550100"}}):
            for bid in (SAFARI, SETTINGS):
                e = await self.refused("app.launch", {"bundleId": bid, **extra}, P.SYSTEM_CODE)
                self.assertNotIn("5555", e.message + str(e.detail))
                await self.refused("app.launch", {"bundleId": bid, "console": True, **extra}, P.SYSTEM_CODE)
        self.assertEqual(self.phone.launched, [])
        await self.d.dispatch("app.launch", {"bundleId": OWN, "args": ["-seed", "1"], "env": {"A": "1"}})
        await self.d.dispatch("app.launch", {"bundleId": SAFARI})
        await self.d.dispatch("app.launch", {"bundleId": SAFARI, "args": [], "env": {}})
        self.assertEqual(self.phone.launched, [(OWN, ["-seed", "1"], {"A": "1"}), (SAFARI, [], {}), (SAFARI, [], {})])


# The same request to the real and to the demo side: the same error, word for word.
BOTH_SIDES = (("ui.tree", {}), ("ui.press", {"label": "Call"}), ("ui.press", {"id": "e1"}), ("ui.audit", {}),
              ("app.launch", {}), ("app.launch", {"console": True}), ("console.launch", {}), ("app.kill", {}),
              ("metrics.launchProfile", {}), ("metrics.leaks", {}))


class Demo(RealCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from iosstudio.device.demo import core as dcore
        from iosstudio.device.demo.daemon import DemoBackend
        self.patch(mock.patch.object(dcore, "BROKER", types.SimpleNamespace(emit=lambda n, d: None)))
        self.patch(mock.patch.object(dcore, "running", set(dcore.running)))
        self.b = DemoBackend(None)
        self.addAsyncCleanup(self.b.shutdown)
        self.demo_ui = self.b.registry.lookup("ui.tree").__globals__

    async def demo_refused(self, cmd: str, args: dict, code: str = P.CODE) -> HelperError:
        with self.assertRaises(HelperError) as cm:
            await self.b.dispatch(cmd, args)
        self.assertEqual(cm.exception.code, code, f"{cmd} {args}: {cm.exception.message}")
        return cm.exception

    async def test_the_same_commands_exist_on_both_sides(self):
        for cmd, _ in BOTH_SIDES:
            self.assertTrue(self.d.registry.has(cmd) and self.b.registry.has(cmd), cmd)

    async def test_asked_by_bundle_id_demo_answers_like_the_real_side(self):
        before = set(self.demo_ui["running"])
        for bid in SPELLINGS:
            for cmd, args in BOTH_SIDES:
                real = await self.refused(cmd, {"bundleId": bid, **args})
                demo = await self.demo_refused(cmd, {"bundleId": bid, **args})
                self.assertEqual(demo.to_json(), real.to_json(), f"{cmd} {bid}")
        self.assertEqual(set(self.demo_ui["running"]), before)           # nothing was started or stopped
        self.assertEqual((await self.b.dispatch("console.list", {})).get("sessions"), [])

    async def test_found_in_front_demo_answers_like_the_real_side(self):
        self.phone.show(CALL, "Alex Example", "Accept")
        with mock.patch.dict(self.demo_ui, {"front": lambda: CALL}):
            for cmd, args in (("ui.tree", {}), ("ui.press", {"label": "Accept"}), ("ui.audit", {})):
                real = await self.refused(cmd, args)
                demo = await self.demo_refused(cmd, args)
                self.assertEqual(demo.to_json(), real.to_json(), cmd)

    async def test_the_demo_apps_still_work(self):
        tree = await self.b.dispatch("ui.tree", {})
        self.assertTrue(tree["elements"] and tree["bundleId"] == self.demo_ui["front"]())
        out = await self.b.dispatch("app.launch", {"bundleId": self.demo_ui["HABITS"], "args": ["-x"], "env": {"A": "1"}})
        self.assertEqual(out["bundleId"], self.demo_ui["HABITS"])
        self.assertEqual((await self.b.dispatch("app.kill", {"bundleId": self.demo_ui["HABITS"]}))["killed"], [812])

    async def test_launch_options_for_a_system_app_demo_answers_like_the_real_side(self):
        apps = self.b.registry.lookup("app.launch").__globals__
        city = "com.example.citytransit"
        self.phone.apps[city] = {**info(SAFARI), "CFBundleDisplayName": "City Transit"}
        user = apps["_info"]
        self.patch(mock.patch.dict(apps, {"_info": lambda name, dev, bid: {**user(name, dev, bid),
                                                                           "ApplicationType": "System"}}))
        apps["INDEX"].invalidate(apps["UDID"])
        self.addCleanup(apps["INDEX"].invalidate, apps["UDID"])
        args = {"bundleId": city, "args": ["-u", "tel:+15555550100"]}
        real = await self.refused("app.launch", args, P.SYSTEM_CODE)
        demo = await self.demo_refused("app.launch", args, P.SYSTEM_CODE)
        self.assertEqual(demo.to_json(), real.to_json())
        self.assertEqual((await self.b.dispatch("app.launch", {"bundleId": city}))["bundleId"], city)


if __name__ == "__main__":
    unittest.main()
