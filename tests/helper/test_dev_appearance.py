"""The iPhone's display settings (helper/iosstudio/device/features/appearance/{core,real,demo}.py): what is read,
changed, remembered and put back.

The real side runs in a real Daemon with a connected Session; ConfigurationService is a fake with the answers of
pymobiledevice3 11.82's (same method names, no getter for contrast and Liquid Glass), backed by one made-up phone.

    .venv/bin/pytest -q tests/helper/test_dev_appearance.py
    cd tests && PYTHONPATH=../helper:. ~/pymobile3-venv/bin/python -m unittest helper.test_dev_appearance
"""
from __future__ import annotations

import asyncio
import inspect
import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from support import devtest
from support.pmd3_stub import have_pmd3, stub_pmd3

devtest.isolate()

from iosstudio.core.output import HelperError  # noqa: E402
from iosstudio.device.features.appearance import core  # noqa: E402

UDID = "00008150-APPEARANCE"
OFF = {"enabled": False}
_SLEEP = asyncio.sleep


async def fast_sleep(delay, result=None):
    return await _SLEEP(0, result)


class Client:
    def __init__(self, name):
        self.name = name


class Phone:
    """The made-up phone, and the ConfigurationService class that talks to it."""

    def __init__(self):
        self.v = {"user_interface_style": "light", "device_text_size": "medium", "increase_contrast": True,
                  "reduce_motion": False, "reduce_transparency": False, "show_borders": False, "color_filter": OFF,
                  "liquid_glass_opacity": 0.4}
        self.sets: list = []
        self.refuse: set = set()
        self.gone = False
        self.open = 0
        self.opened = 0

    def service(self, core_device_error):
        phone = self

        def getter(name):
            async def get(self):
                if name in phone.refuse:
                    raise core_device_error("Failed to invoke: unsupported (code 1)")
                return phone.v[name]
            return get

        def setter(name):
            async def set_(self, *args):
                if phone.gone:
                    raise ConnectionError("gone")
                if name in phone.refuse:
                    raise core_device_error("Failed to invoke: unsupported (code 1)")
                value = args[0]
                if name == "color_filter":
                    enabled, kind, intensity = args
                    value = {"enabled": True, "filterType": {"name": kind}, "intensity": intensity} if enabled else OFF
                phone.v[name] = value
                phone.sets.append((name, value))
            return set_

        class ConfigurationService(devtest.Svc):
            async def __aenter__(self):
                if phone.gone:
                    raise ConnectionError("gone")
                phone.open += 1
                phone.opened += 1
                return self

            async def __aexit__(self, *exc):
                phone.open -= 1
                return False
        for name in self.v:
            setattr(ConfigurationService, f"set_{name}", setter(name))
            if name not in ("increase_contrast", "liquid_glass_opacity"):
                setattr(ConfigurationService, f"get_{name}", getter(name))
        return ConfigurationService


class Case(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        stub = stub_pmd3()
        stub.__enter__()
        self.addCleanup(stub.__exit__, None, None, None)
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        from iosstudio.device.real import core as real_core
        from iosstudio.device.real import daemon
        self.daemon_mod = daemon
        self.events: list = []
        for p in (mock.patch.object(real_core, "BROKER", types.SimpleNamespace(
                      emit=lambda n, d: self.events.append((n, d)), syslog=None)),
                  mock.patch("asyncio.sleep", fast_sleep)):
            p.start()
            self.addCleanup(p.stop)
        self.phone = Phone()
        self.who = Client("mcp")
        self.start_daemon()

    def start_daemon(self):
        d = self.d = self.daemon_mod.Daemon(types.SimpleNamespace(
            version="fake", iter_remote_pair_records_by_identifier=lambda: iter(())))
        d.client = lambda: self.who
        info = next(fn for fn, mod in d.registry.infos if mod == "appearance")
        self.g = info.__globals__
        p = mock.patch.dict(self.g, {"ConfigurationService": self.phone.service(self.g["CoreDeviceError"])})
        p.start()
        self.addCleanup(p.stop)
        self.ap = d.registry.lookup("appearance.get").__self__
        self.ap.store = core.Store(self.folder)
        d.session = self.s = self.daemon_mod.Session(d, UDID)
        self.plug_in(self.s)
        self.addAsyncCleanup(d.shutdown)

    def plug_in(self, s):
        s.rsd = types.SimpleNamespace(udid=UDID, all_values={}, peer_info={"Services": {self.g["SERVICE"]: {}}})
        s.where = {"transport": "usb"}

        async def mounted():
            pass
        s.ensure_ddi = mounted
        s.connected.set()

    async def retries_done(self):
        await asyncio.wait_for(asyncio.gather(*(t for _s, t in self.ap.retries.values())), 5)

    async def call(self, cmd, **a):
        return await self.d.dispatch(cmd, a)

    async def set(self, hold=False, **values):
        return await self.call("appearance.set", values=values, hold=hold)

    def row(self, view, key):
        return next(r for r in view["settings"] if r["key"] == key)

    def saved(self):
        f = self.folder / f"{UDID}.json"
        return json.loads(f.read_text()) if f.exists() else None

    async def fails(self, code, coro):
        with self.assertRaises(HelperError) as cm:
            await coro
        self.assertEqual(cm.exception.code, code)
        return cm.exception


class Reading(Case):
    async def test_get(self):
        out = await self.call("appearance.get")
        self.assertEqual([r["key"] for r in out["settings"]], list(core.SETTINGS))
        self.assertEqual(self.row(out, "style"), {"key": "style", "value": "light", "readable": True, "available": True,
                                                  "changed": False, "original": None})
        self.assertEqual(self.row(out, "colorFilter")["value"], "off")
        # no getter: the value is unknown, never a guess
        contrast = self.row(out, "increaseContrast")
        self.assertEqual((contrast["value"], contrast["readable"], contrast["changed"]), (None, False, False))
        self.assertEqual((out["changed"], out["heldBy"], self.phone.sets, self.phone.open), (0, None, [], 0))
        self.assertIsNone(self.saved())

    async def test_a_setting_this_ios_lacks(self):
        self.phone.refuse = {"show_borders"}
        out = await self.call("appearance.get")
        self.assertFalse(self.row(out, "showBorders")["available"])
        await self.fails("not-supported", self.set(style="dark", showBorders=True))
        self.assertEqual(self.phone.sets, [])          # refused before anything changed

    async def test_service_missing(self):
        async def missing(name, what):
            raise HelperError("ddi-outdated", f"{name} {what}", {"action": "ddi-update"})
        with mock.patch.object(self.s, "require_ddi_service", missing):
            e = await self.fails("ddi-outdated", self.call("appearance.get"))
        self.assertEqual(e.message, "com.apple.coredevice.configuration appearance settings")

        async def off():
            raise HelperError("developer-mode-off", "Developer Mode is off on your iPhone.")
        self.s.ensure_ddi = off
        self.s.rsd.peer_info = {"Services": {}}      # not offered yet: only then is the iPhone asked
        await self.fails("developer-mode-off", self.set(style="dark"))

    async def test_bad_values(self):
        for values in ({}, {"style": "blue"}, {"textSize": "huge"}, {"reduceMotion": 1}, {"liquidGlass": 1.5},
                       {"liquidGlass": True}, {"colorFilter": "Sepia"}, {"nope": True}):
            await self.fails("bad-args", self.set(**values))
        await self.fails("bad-args", self.call("appearance.set"))


class Changing(Case):
    async def test_set_remembers_and_reset_restores(self):
        out = await self.set(style="dark", textSize="accessibilityLarge", colorFilter="Protanopia")
        self.assertEqual((out["changed"], out["unconfirmed"]), (3, []))
        self.assertEqual(self.row(out, "style")["original"], "light")
        self.assertEqual(self.phone.v["color_filter"]["filterType"], {"name": "Protanopia"})
        self.assertEqual(self.events[-1][0], "appearance")
        # a second change keeps the first original
        await self.set(textSize="small")
        self.assertEqual(self.saved()["original"], {"style": "light", "textSize": "medium",
                                                    "colorFilter": {"enabled": False, "type": None, "intensity": None}})
        out = await self.call("appearance.reset")
        self.assertEqual(sorted(out["restored"]), ["colorFilter", "style", "textSize"])
        self.assertEqual((out["changed"], out["assumed"], out["failed"]), (0, [], []))
        self.assertEqual((self.phone.v["user_interface_style"], self.phone.v["device_text_size"],
                          self.phone.v["color_filter"]), ("light", "medium", OFF))
        self.assertIsNone(self.saved())

    async def test_originals_are_on_disk_before_the_phone_changes_and_survive_a_crash(self):
        seen = []
        real = self.g["Phone"].write

        async def write(ph, s, key, value):
            seen.append(self.saved()["original"])
            await real(ph, s, key, value)
        with mock.patch.object(self.g["Phone"], "write", write):
            await self.set(style="dark")
        self.assertEqual(seen, [{"style": "light"}])
        self.start_daemon()                       # the old one never shut down
        self.assertEqual(self.d.registry.info(self.d, self.s)["appearanceChanged"], 1)
        out = await self.call("appearance.get")
        self.assertEqual(self.row(out, "style")["original"], "light")
        await self.call("appearance.reset")
        self.assertEqual(self.phone.v["user_interface_style"], "light")

    async def test_nothing_changes_when_originals_cant_be_saved(self):
        with mock.patch.object(core.fileio, "save_json", side_effect=OSError("full")):
            await self.fails("failed", self.set(style="dark"))
        self.assertEqual(self.phone.sets, [])

    async def test_a_damaged_file_loses_only_its_bad_values(self):
        file = self.folder / f"{UDID}.json"
        good = {"style": "dark", "textSize": "aSizeOfALaterIOS", "colorFilter": {"enabled": True, "type": "Tritanopia",
                "intensity": 0.5}, "reduceMotion": True, "liquidGlass": None}
        bad = [{"style": v} for v in ("purple", {"a": 1}, 5, None, [])]
        bad += [{"colorFilter": v} for v in ("x", {}, {"enabled": 1}, {"enabled": True}, {"enabled": True, "type": [1]},
                                             {"enabled": True, "type": "Tritanopia", "intensity": "1"})]
        bad += [{"textSize": 5}, {"textSize": ""}, {"textSize": "x" * 10_000}, {"reduceMotion": "yes"},
                {"liquidGlass": "zz"}, {"unknown": True}]
        texts = [json.dumps({"original": {**good, **b}, "hold": {**good, **b}, "written": {"liquidGlass": 0.5, "style": 1},
                             "at": at}) for b in bad for at in (float("nan"), 1e300, "x")]
        texts += ["[" * 200_000, "[1]", '{"original":', '{"original": [], "hold": 3, "written": "x"}', "\0"]
        for text in texts:
            with self.subTest(text[:150]):
                file.write_text(text)
                saved = core.Store(self.folder).load(UDID)
                for part in ("original", "hold"):
                    for key, value in saved[part].items():
                        self.assertEqual(value, good[key])
                if text.startswith('{"original": {'):
                    self.assertGreaterEqual(len(saved["original"]), len(good) - 1)
                    self.assertEqual((saved["written"], saved["at"]), ({"liquidGlass": 0.5}, 0.0))
                self.ap.store = core.Store(self.folder)
                for cmd, args in (("get", {}), ("set", {"values": {"style": "dark"}}), ("reset", {})):
                    await self.call(f"appearance.{cmd}", **args)
                self.assertIsNone(self.saved())

    async def test_write_only_settings_are_never_guessed(self):
        out = await self.set(increaseContrast=False, liquidGlass=0.2)
        row = self.row(out, "increaseContrast")
        self.assertEqual((row["value"], row["changed"], row["original"]), (False, True, None))
        out = await self.call("appearance.reset")
        self.assertEqual(out["assumed"], [{"key": "increaseContrast", "value": False},
                                          {"key": "liquidGlass", "value": 1.0}])
        self.assertIsNone(self.row(out, "increaseContrast")["value"])     # unknown again

    async def test_back_to_the_users_own_value_forgets_it(self):
        await self.set(style="dark")
        out = await self.set(style="light")
        self.assertEqual(out["changed"], 0)
        self.assertIsNone(self.saved())

    async def test_changed_back_on_the_phone(self):
        await self.set(style="dark")
        self.phone.v["user_interface_style"] = "light"
        await self.call("appearance.get")
        self.assertIsNotNone(self.saved())        # too soon: iOS may be reporting the value from before
        with mock.patch.object(core, "FORGET_S", -1):
            await self.call("appearance.get")
        self.assertIsNone(self.saved())

    async def test_the_users_own_filter_comes_back_as_it_was(self):
        own = {"enabled": True, "filterType": {"name": "Tritanopia"}, "intensity": 0.5}
        self.phone.v["color_filter"] = own
        self.assertEqual(self.row(await self.call("appearance.get"), "colorFilter")["value"], "Tritanopia")
        await self.set(colorFilter="off")
        await self.call("appearance.reset")
        self.assertEqual(self.phone.v["color_filter"], own)
        self.phone.v["color_filter"] = {"enabled": True}
        await self.fails("not-supported", self.set(colorFilter="off"))

    async def test_a_change_the_phone_ignores_is_reported(self):
        with mock.patch.object(self.g["Phone"], "write", mock.AsyncMock()):
            out = await self.set(style="dark")
        self.assertEqual(out["unconfirmed"], ["style"])

    async def test_refused_halfway(self):
        self.phone.refuse = {"increase_contrast"}
        await self.fails("not-supported", self.set(style="dark", increaseContrast=True))
        self.assertEqual(self.saved()["original"], {"style": "light"})    # nothing to restore for the refused one


class Connections(Case):
    """Every read and write opens a connection to the iPhone, so none is made for what is known."""

    async def opened(self, coro) -> int:
        before = self.phone.opened
        self.last = await coro
        return self.phone.opened - before

    async def test_only_what_a_command_is_about(self):
        self.assertEqual(await self.opened(self.call("appearance.get")), 6)
        self.assertEqual(await self.opened(self.set(style="dark")), 3)                     # before, change, after
        self.assertEqual(self.row(self.last, "textSize")["value"], "medium")
        self.assertEqual(await self.opened(self.call("appearance.reset")), 2)
        self.assertEqual((self.row(self.last, "style")["value"], self.last["restored"]), ("light", ["style"]))
        self.assertEqual(await self.opened(self.call("appearance.get")), 6)                # asked for: read again

    async def test_a_hold_and_its_end(self):
        self.assertEqual(await self.opened(self.set(hold=True, style="dark")), 8)
        self.assertEqual(await self.opened(self.set(hold=True, textSize="small")), 5)      # and the style back
        self.assertEqual(await self.opened(self.call("appearance.release")), 4)       # both put back and read

    async def test_nothing_old_is_shown_or_remembered(self):
        await self.call("appearance.get")
        self.phone.v.update(user_interface_style="dark", device_text_size="large")         # changed on the iPhone
        out = await self.set(style="light")
        self.assertEqual(self.row(out, "style")["original"], "dark")                       # never from the last read
        self.ap.seen = (UDID, self.ap.seen[1] - core.FRESH_S - 1, self.ap.seen[2])
        self.assertEqual(self.row(await self.set(style="dark"), "textSize")["value"], "large")

    async def test_a_change_without_an_answer_is_read_again(self):
        await self.call("appearance.get")
        write = self.g["Phone"].write

        async def lost(ph, s, key, value):
            await write(ph, s, key, value)
            raise ConnectionError("gone after the change")
        with mock.patch.object(self.g["Phone"], "write", lost), self.assertRaises(ConnectionError):
            await self.set(style="dark")
        self.assertEqual(self.row(await self.set(textSize="small"), "style")["value"], "dark")


class Holding(Case):
    async def test_a_hold_replaces_itself_and_returns_to_what_was_there_before(self):
        await self.set(style="dark", increaseContrast=True)                       # the user's pick in the window
        out = await self.set(hold=True, style="light", textSize="extraSmall", liquidGlass=0.0)
        self.assertEqual(out["heldBy"], "mcp")
        await self.set(hold=True, increaseContrast=False)
        self.assertEqual((self.phone.v["user_interface_style"], self.phone.v["device_text_size"],
                          self.phone.v["liquid_glass_opacity"]), ("dark", "medium", 1.0))
        self.assertEqual(await self.call("appearance.release"), {"released": True, "restored": True})
        self.assertEqual((self.phone.v["user_interface_style"], self.phone.v["increase_contrast"]), ("dark", True))
        out = await self.call("appearance.get")
        self.assertEqual((out["heldBy"], self.row(out, "style")["original"]), (None, "light"))
        self.assertEqual(self.row(out, "increaseContrast")["value"], True)
        self.assertIsNone(self.row(out, "liquidGlass")["value"])
        self.assertFalse(self.d.resources.held("appearance"))
        self.assertEqual((await self.call("appearance.release"))["released"], False)

    async def test_others_wait_while_it_is_held_but_reset_works(self):
        await self.set(hold=True, style="dark")
        await self.fails("busy", self.set(style="light"))
        self.who = Client("gui")
        await self.fails("busy", self.set(hold=True, style="light"))
        await self.call("appearance.reset")
        self.assertEqual(self.phone.v["user_interface_style"], "light")
        self.assertIsNone(self.saved())

    async def test_release_waits_for_a_set_still_running(self):
        running = asyncio.create_task(self.set(hold=True, style="dark"))
        await asyncio.sleep(0)
        out = await self.call("appearance.release")
        await running
        self.assertEqual((out["released"], self.phone.v["user_interface_style"]), (True, "light"))
        self.assertFalse(self.d.resources.held("appearance"))

    async def test_client_gone(self):
        await self.set(hold=True, style="dark", textSize="small")
        await self.d.resources.client_gone(self.who)
        self.assertEqual((self.phone.v["user_interface_style"], self.phone.v["device_text_size"]), ("light", "medium"))
        self.assertIsNone(self.saved())
        self.assertEqual(self.events[-1][1]["heldBy"], None)

    async def test_shutdown(self):
        await self.set(hold=True, style="dark")
        await self.d.shutdown()
        self.assertEqual(self.phone.v["user_interface_style"], "light")

    async def test_put_back_later_when_the_phone_is_gone(self):
        await self.set(hold=True, style="dark")
        self.phone.gone = True
        self.s.connected.clear()
        self.assertEqual(await self.call("appearance.release"), {"released": True, "restored": False})
        self.assertEqual(self.saved()["hold"], {"style": "light"})
        self.phone.gone = False
        self.s.connected.set()
        await self.retries_done()
        self.assertEqual(self.phone.v["user_interface_style"], "light")
        self.assertIsNone(self.saved())

    async def test_a_put_back_waiting_for_the_phone_moves_to_its_next_session(self):
        await self.set(hold=True, style="dark")
        self.phone.gone = True
        self.s.connected.clear()
        await self.call("appearance.release")
        old, (_s, waiting) = self.s, self.ap.retries[UDID]
        for _ in range(5):
            await asyncio.sleep(0)
        self.assertFalse(waiting.done())                  # it waits for the phone
        with mock.patch.object(self.daemon_mod.Session, "start"):
            await self.d.select("00008150-ANOTHER")
            for _ in range(5):
                await asyncio.sleep(0)
            self.assertTrue(waiting.cancelled())
            self.assertEqual((self.ap.retries, self.saved()["hold"]), ({}, {"style": "light"}))
            self.s = await self.d.select(UDID)
        self.phone.gone = False
        self.plug_in(self.s)
        self.d.registry.info(self.d, self.s)              # deviceInfo of the new session
        await self.retries_done()
        self.assertEqual((self.phone.v["user_interface_style"], self.saved()), ("light", None))
        # one that starts when its session is already over (a release that was still running) ends at once
        self.ap.retry(self.d, old)
        with self.assertRaises(asyncio.CancelledError):
            await self.retries_done()

    async def test_a_put_back_waits_for_the_developer_image(self):
        await self.set(hold=True, style="dark")
        self.phone.gone = True                       # it restarted: the image, and with it the service, is gone
        await self.call("appearance.release")
        answers = [HelperError(code, "This computer hasn't got the image yet.")
                   for code in (*["ddi-downloading"] * 9, *["ddi-download"] * 9, "ddi-downloading")]
        waits = []

        async def ready(_d, _s):
            waits.append(self.saved()["hold"])
            if answers:
                raise answers.pop(0)
            self.phone.gone = False
        with mock.patch.object(self.ap, "ready", ready):
            await self.retries_done()
        self.assertEqual(waits, [{"style": "light"}] * 20)       # far more than RETRY_S, and nothing was lost
        self.assertEqual((self.phone.v["user_interface_style"], self.saved()), ("light", None))

    async def test_a_late_retry_of_the_old_session_gives_way(self):
        old = types.SimpleNamespace(udid=UDID, connected=asyncio.Event(), closing=False)
        self.ap.retry(self.d, old)
        self.ap.store.save(UDID, {"original": {"style": "light"}, "written": {}, "hold": {"style": "light"}, "at": 0.0})
        self.phone.v["user_interface_style"] = "dark"
        self.ap.recover(self.d, self.s)
        await self.retries_done()
        self.assertEqual(self.phone.v["user_interface_style"], "light")
        await asyncio.sleep(0)
        self.assertEqual(self.ap.retries, {})

    async def test_the_next_daemon_puts_a_crashed_ones_hold_back(self):
        await self.set(textSize="large")
        await self.set(hold=True, style="dark", textSize="small")
        self.start_daemon()
        self.d.registry.info(self.d, self.s)      # the first deviceInfo of the session
        await self.retries_done()
        self.assertEqual((self.phone.v["user_interface_style"], self.phone.v["device_text_size"]), ("light", "large"))
        self.assertEqual(self.saved()["original"], {"textSize": "medium"})


class Demo(unittest.IsolatedAsyncioTestCase):
    async def test_same_replies_as_the_real_one(self):
        from iosstudio.device.demo import daemon
        d = daemon.DemoBackend(None)
        self.addAsyncCleanup(d.shutdown)
        out = await d.dispatch("appearance.set", {"values": {"style": "dark", "increaseContrast": True}})
        self.assertEqual((out["changed"], out["unconfirmed"]), (2, []))
        self.assertEqual(d.registry.info(d, None)["appearanceChanged"], 2)
        out = await d.dispatch("appearance.reset", {})
        self.assertEqual((out["changed"], out["restored"]), (0, ["style", "increaseContrast"]))


class Upstream(unittest.TestCase):
    @unittest.skipUnless(have_pmd3(), "needs pymobiledevice3")
    def test_the_methods_exist(self):
        from pymobiledevice3.remote.core_device.configuration_service import ConfigurationService as C

        from iosstudio.device.features.appearance import real
        self.assertEqual(C.SERVICE_NAME, real.SERVICE)
        for key, name in real.METHODS.items():
            self.assertTrue(inspect.iscoroutinefunction(getattr(C, f"set_{name}")))
            self.assertEqual(hasattr(C, f"get_{name}"), key in core.READABLE, key)


if __name__ == "__main__":
    unittest.main()
