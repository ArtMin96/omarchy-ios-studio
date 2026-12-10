"""`projects open`, `projects reveal`, `projects pick-folder` and `projects pick-file` through bin/iosstudio-helper.

Fakes at the process boundary: plain, omarchy-launch-editor, uwsm-app, gdbus and zenity are shell scripts on a
PATH that holds nothing else of the desktop's. The real-path tests start a private D-Bus bus with a fake file
manager and a fake portal (tests/support/fake_desktop_bus.py) and run the real gdbus and portal_chooser.py against
it, with no display, so no window can open.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from support import helper_json, isolated_env, write_exe
from support.fake_desktop_bus import DesktopBus


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(os.path.realpath(self._tmp.name))
        self.bin = self.tmp / "bin"
        self.sys = self.tmp / "sysbin"
        self.bin.mkdir()
        self.sys.mkdir()
        for tool in ("dirname", "readlink", "setsid"):   # what bin/iosstudio-helper and the spawn need
            found = shutil.which(tool)
            if found:
                (self.sys / tool).symlink_to(found)
        self.home = self.tmp / "home"
        (self.home / ".local/state/omarchy/defaults").mkdir(parents=True)
        self.log = self.tmp / "argv.log"
        self.proj = self.tmp / "Dev" / "Glow"
        (self.proj / "Sources").mkdir(parents=True)
        (self.proj / "Package.swift").write_text("// swift-tools-version: 6.0\n")
        (self.proj / "xtool.yml").write_text("version: 1\nbundleID: com.example.Glow\nproduct: Glow\n")
        self.swift = self.proj / "Sources" / "Main.swift"
        self.swift.write_text("")

    def tearDown(self):
        self._tmp.cleanup()

    def fake(self, name: str, rc: int = 0, out: str = "") -> None:
        write_exe(self.bin / name, f'#!/bin/sh\necho "{name} $*" >> {self.log}\nprintf "{out}"\nexit {rc}\n')

    def env(self, **extra: str) -> dict:
        return isolated_env(self.tmp, HOME=str(self.home), PATH=f"{self.bin}:{self.sys}",
                            IOSSTUDIO_RUNTIME_DIR=str(self.tmp / "run"), **extra)

    def helper(self, *args: str, **extra: str) -> dict:
        return helper_json("projects", *args, env=self.env(**extra))

    def logged(self, want: int = 1) -> list[str]:
        """The fakes' calls; waits for detached ones."""
        for _ in range(100):
            lines = self.log.read_text().splitlines() if self.log.exists() else []
            if len(lines) >= want:
                return lines
            time.sleep(0.05)
        return lines


class OpenInEditor(Base):
    def test_new_omarchy_4_6_install_opens_plain_at_the_line(self):
        self.fake("plain")
        self.fake("uwsm-app")
        out = self.helper("open", "--path", str(self.proj), "--file", "Sources/Main.swift", "--line", "7", "--col", "3")
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["data"]["editor"], "plain")
        self.assertEqual(out["data"]["argv"], ["plain", "+7", "--", str(self.swift)])
        self.assertEqual(self.logged(), [f"uwsm-app -- plain +7 -- {self.swift}"])

    def test_an_omarchy_editor_without_line_support_goes_to_omarchy_launch_editor(self):
        (self.home / ".local/state/omarchy/defaults/editor").write_text("subl\n")
        self.fake("subl")
        self.fake("omarchy-launch-editor")
        self.fake("uwsm-app")
        out = self.helper("open", "--path", str(self.proj))
        self.assertEqual(out["data"]["editor"], "subl")
        self.assertEqual(self.logged(), [f"omarchy-launch-editor {self.proj}"])

    def test_fresh_runs_in_a_terminal(self):
        (self.home / ".local/state/omarchy/defaults/editor").write_text("fresh\n")
        self.fake("fresh")
        self.fake("omarchy-launch-tui")
        out = self.helper("open", "--path", str(self.proj), "--file", str(self.swift), "--line", "2")
        self.assertEqual(out["data"]["editor"], "fresh")
        self.assertEqual(self.logged(), [f"omarchy-launch-tui fresh {self.swift}"])


class Reveal(Base):
    def test_fake_gdbus_selects_the_file(self):
        self.fake("gdbus")
        out = self.helper("reveal", "--path", str(self.proj), "--file", "Sources/Main.swift")
        self.assertEqual(out["data"], {"path": str(self.swift), "via": "file-manager1", "selected": True})
        [call] = self.logged()
        self.assertIn(f"ShowItems ['{self.swift.as_uri()}'] ''", call)

    def test_no_file_manager_on_dbus_opens_the_folder_with_xdg_open(self):
        self.fake("gdbus", 1)
        self.fake("xdg-open")
        out = self.helper("reveal", "--path", str(self.proj))
        self.assertEqual(out["data"]["via"], "xdg-open")
        self.assertEqual(self.logged(2)[-1], f"xdg-open {self.proj}")

    def test_a_missing_file(self):
        out = self.helper("reveal", "--path", str(self.proj), "--file", "Gone.swift")
        self.assertEqual(out["error"]["code"], "not-found")

    def test_real_gdbus_on_a_private_bus(self):
        if not shutil.which("gdbus"):
            self.skipTest("needs gdbus")
        (self.sys / "gdbus").symlink_to(shutil.which("gdbus"))
        with DesktopBus(self.tmp) as bus:
            out = self.helper("reveal", "--path", str(self.proj), "--file", str(self.swift), **bus.env)
            self.assertEqual(out["data"]["via"], "file-manager1", out)
            out = self.helper("reveal", "--path", str(self.proj), **bus.env)
            self.assertEqual(out["data"]["via"], "file-manager1", out)
            self.assertEqual(bus.calls(), [{"method": "ShowItems", "uris": [self.swift.as_uri()], "startup": ""},
                                           {"method": "ShowFolders", "uris": [self.proj.as_uri()], "startup": ""}])


class Pickers(Base):
    def test_no_chooser_is_a_plain_error_with_a_settings_link(self):
        out = self.helper("pick-folder")
        self.assertFalse(out["ok"])
        err = out["error"]
        self.assertEqual(err["code"], "no-picker")
        self.assertEqual(err["fix"], {"label": "Type the folder in Settings", "page": "settings", "section": "projects"})
        self.assertNotIn("terminal", err["message"].lower())

    def test_zenity_when_there_is_no_portal(self):
        self.fake("zenity", 0, f"{self.proj}\\n")
        out = self.helper("pick-folder", "--start", str(self.tmp))
        self.assertEqual(out["data"], {"path": str(self.proj), "isProject": True, "isPackage": True})
        self.assertIn("--directory", self.logged()[0])

    def test_real_portal_chooser_on_a_private_bus(self):
        with DesktopBus(self.tmp, pick=str(self.proj)) as bus:
            out = self.helper("pick-folder", "--start", str(self.tmp / "Dev"), "--title", "Add a project", **bus.env)
            self.assertEqual(out["data"], {"path": str(self.proj), "isProject": True, "isPackage": True}, out)
            [call] = bus.calls()
            self.assertEqual(call, {"method": "OpenFile", "title": "Add a project", "directory": True,
                                    "current_folder": str(self.tmp / "Dev"), "filters": []})
            out = self.helper("pick-file", "--start", str(self.tmp), **bus.env)
            self.assertEqual(out["data"], {"path": str(self.proj)}, out)
            self.assertEqual(bus.calls()[-1]["filters"][0].split()[0], "*.png")

    def test_real_portal_chooser_cancelled(self):
        with DesktopBus(self.tmp) as bus:
            self.fake("zenity", 0, "/never\\n")   # a cancel in the portal is final: no second dialog
            out = self.helper("pick-folder", **bus.env)
            self.assertEqual(out["data"]["path"], None, out)
            self.assertFalse(self.log.exists())

    def test_no_portal_on_the_bus_falls_back_to_zenity(self):
        dead = {"DBUS_SESSION_BUS_ADDRESS": f"unix:path={self.tmp}/no-bus", "IOSSTUDIO_PORTAL_PYTHON": "/usr/bin/python3",
                "WAYLAND_DISPLAY": "", "DISPLAY": ""}
        self.fake("zenity", 0, "/z/picked\\n")
        out = self.helper("pick-folder", **dead)
        self.assertEqual(out["data"]["path"], "/z/picked", out)
        self.assertEqual(json.dumps(out["data"]["isProject"]), "false")


if __name__ == "__main__":
    unittest.main()
