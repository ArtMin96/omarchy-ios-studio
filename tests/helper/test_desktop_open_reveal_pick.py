"""Open in editor, show in folder and the choosers, in process (the CLI with fake tools and a private D-Bus:
tests/cli/test_desktop_open_reveal_pick_cli.py).

- omarchy_editor(): the editor file wins; no file means Plain on Omarchy 4.6+ (installed) and nothing before it.
- editor_argv(): each editor family gets the line the way it takes it; Plain gets `+LINE --`; fresh runs in a
  terminal without a line; an unknown Omarchy editor goes to omarchy-launch-editor.
- choose(): the portal first, then zenity, then kdialog, then a "no-picker" error that links to Settings.
"""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from iosstudio.core import appdirs, desktop
from iosstudio.core.output import HelperError
from iosstudio.features.projects import commands as C
from support import write_exe


class Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.home = self.tmp / "home"
        (self.home / ".local/state/omarchy/defaults").mkdir(parents=True)
        for p in (mock.patch.dict(os.environ, {"PATH": str(self.bin)}),
                  mock.patch.object(appdirs, "HOME", self.home),
                  mock.patch.object(appdirs, "LOCAL_BIN", self.home / ".local/bin")):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def tool(self, *names: str) -> None:
        for n in names:
            write_exe(self.bin / n, "#!/bin/sh\nexit 0\n")

    def editor_file(self, text: str) -> None:
        (self.home / ".local/state/omarchy/defaults/editor").write_text(text)


class OmarchyEditor(Tmp):
    def test_the_editor_file_wins(self):
        self.tool("plain", "zeditor")
        self.editor_file("zeditor\n")
        self.assertEqual(C.omarchy_editor(), "zeditor")

    def test_sublime_text_means_subl(self):
        self.tool("subl")
        self.editor_file("sublime_text\n")
        self.assertEqual(C.omarchy_editor(), "subl")

    def test_no_file_is_plain_on_4_6(self):
        self.tool("plain")
        self.assertEqual(C.omarchy_editor(), "plain")

    def test_no_file_and_no_plain_before_4_6_falls_back(self):
        self.tool("code")
        self.assertIsNone(C.omarchy_editor())
        with mock.patch.object(appdirs, "settings", return_value={}):
            self.assertEqual(C._editor_cmd(), (["code"], "fallback"))

    def test_an_editor_that_isnt_installed_or_an_empty_file(self):
        self.editor_file("helix\n")
        self.assertIsNone(C.omarchy_editor())
        self.tool("plain")
        self.editor_file("")
        self.assertIsNone(C.omarchy_editor())

    def test_the_settings_command_beats_omarchy(self):
        self.tool("plain")
        with mock.patch.object(appdirs, "settings", return_value={"editorCommand": "code --new-window"}):
            self.assertEqual(C._editor_cmd(), (["code", "--new-window"], "settings"))
        with mock.patch.object(appdirs, "settings", return_value={"editorCommand": ""}):
            self.assertEqual(C._editor_cmd(), (["plain"], "omarchy"))


class EditorArgv(Tmp):
    P, F = "/home/u/Dev/App", "/home/u/Dev/App/Sources/App/Main.swift"

    def test_plain_takes_plus_line_and_double_dash(self):
        self.assertEqual(C.editor_argv(["plain"], "omarchy", self.P, self.F, "12", "4"),
                         (["plain", "+12", "--", self.F], True))
        self.assertEqual(C.editor_argv(["plain"], "omarchy", self.P, None, "", ""), (["plain", "--", self.P], True))

    def test_zed_and_code_open_the_project_and_the_file_at_line_col(self):
        self.assertEqual(C.editor_argv(["zeditor"], "omarchy", self.P, self.F, "12", "4"),
                         (["zeditor", self.P, self.F + ":12:4"], True))
        self.assertEqual(C.editor_argv(["code"], "settings", self.P, self.F, "12", ""),
                         (["code", self.P, "-g", self.F + ":12"], True))

    def test_terminal_editors_run_in_omarchy_launch_tui(self):
        self.tool("omarchy-launch-tui")
        launch = str(self.bin / "omarchy-launch-tui")
        self.assertEqual(C.editor_argv(["nvim"], "omarchy", self.P, self.F, "12", ""),
                         ([launch, "nvim", "+12", self.F], False))
        self.assertEqual(C.editor_argv(["fresh"], "omarchy", self.P, self.F, "12", ""),
                         ([launch, "fresh", self.F], False))

    def test_terminal_editors_without_omarchy_use_xdg_terminal_exec(self):
        self.assertEqual(C.editor_argv(["hx"], "settings", self.P, None, "", "")[0], ["xdg-terminal-exec", "hx", self.P])

    def test_other_omarchy_editors_go_to_omarchy_launch_editor(self):
        self.tool("omarchy-launch-editor")
        self.assertEqual(C.editor_argv(["subl"], "omarchy", self.P, self.F, "12", ""),
                         ([str(self.bin / "omarchy-launch-editor"), self.F], False))

    def test_other_editors_without_the_launcher_or_from_settings_run_directly(self):
        self.assertEqual(C.editor_argv(["subl"], "omarchy", self.P, self.F, "", ""), (["subl", self.F], True))
        self.tool("omarchy-launch-editor")
        self.assertEqual(C.editor_argv(["kate", "-n"], "settings", self.P, None, "", ""), (["kate", "-n", self.P], True))


class Choose(Tmp):
    def setUp(self):
        super().setUp()
        self.log = self.tmp / "argv.log"
        p = mock.patch.dict(os.environ, {"IOSSTUDIO_PORTAL_PYTHON": "/nonexistent"})
        p.start()
        self.addCleanup(p.stop)

    def fake(self, name: str, rc: int, out: str = "") -> Path:
        return write_exe(self.bin / name, f'#!/bin/sh\necho "$@" >> {self.log}\nprintf "{out}"\nexit {rc}\n')

    def test_the_portal_comes_first_and_its_cancel_is_final(self):
        os.environ["IOSSTUDIO_PORTAL_PYTHON"] = str(self.fake("py", 0, "/picked/dir\\n"))
        self.fake("zenity", 0, "/zenity/dir\\n")
        self.assertEqual(desktop.choose("T", "/start", directory=True), ("/picked/dir", "portal"))
        args = self.log.read_text()
        self.assertIn("portal_chooser.py --title T --start /start --directory", args)
        os.environ["IOSSTUDIO_PORTAL_PYTHON"] = str(self.fake("py", 1))
        self.assertEqual(desktop.choose("T", "/start", directory=True), (None, "portal"))

    def test_no_portal_falls_to_zenity_then_kdialog(self):
        os.environ["IOSSTUDIO_PORTAL_PYTHON"] = str(self.fake("py", 2))
        self.fake("kdialog", 0, "/kd/dir\\n")
        self.assertEqual(desktop.choose("T", "/start", directory=True), ("/kd/dir", "kdialog"))
        self.assertIn("--getexistingdirectory /start --title T", self.log.read_text())
        self.fake("zenity", 1)
        self.assertEqual(desktop.choose("T", "/start", directory=True), (None, "zenity"))

    def test_zenity_and_kdialog_argv_for_pictures(self):
        z = desktop._zenity_argv("Pick", "/home/u/Pictures", False, ["png", "heic"])
        self.assertEqual(z[:2], ["zenity", "--file-selection"])
        self.assertIn("--filename=/home/u/Pictures/", z)
        self.assertIn("--file-filter=*.png *.heic | *.png *.PNG *.heic *.HEIC", z)
        self.assertIn("--directory", desktop._zenity_argv("Pick", "/s", True, []))
        k = desktop._kdialog_argv("Pick", "/home/u", False, ["png"])
        self.assertEqual(k, ["kdialog", "--getopenfilename", "/home/u", "*.png *.PNG|Files", "--title", "Pick"])

    def test_no_chooser_at_all_says_so_and_links_to_settings(self):
        with self.assertRaises(HelperError) as cm:
            desktop.choose("T", "/start", directory=True, missing_fix=desktop.type_path_fix())
        e = cm.exception
        self.assertEqual(e.code, "no-picker")
        self.assertNotIn("terminal", e.message.lower())
        self.assertEqual(e.fix, {"label": "Type the folder in Settings", "page": "settings", "section": "projects"})


class ShowInFolder(Tmp):
    def setUp(self):
        super().setUp()
        self.log = self.tmp / "argv.log"
        self.file = self.tmp / "proj" / "a b's.swift"
        self.file.parent.mkdir()
        self.file.write_text("")

    def fake(self, name: str, rc: int) -> None:
        write_exe(self.bin / name, f'#!/bin/sh\necho "{name} $*" >> {self.log}\nexit {rc}\n')

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    def spawned(self, line: str) -> None:
        """Wait for a detached fake (nautilus, xdg-open) to log `line`: it runs on after show_in_folder returns,
        and one still writing when the test ends races the temp folder's removal."""
        deadline = time.monotonic() + 10
        while line not in self.calls() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIn(line, self.calls())

    def test_gdbus_show_items_selects_a_file(self):
        self.fake("gdbus", 0)
        self.assertEqual(desktop.show_in_folder(self.file), {"via": "file-manager1", "selected": True})
        [call] = self.calls()
        self.assertIn("--method org.freedesktop.FileManager1.ShowItems", call)
        self.assertIn(f"['{self.file.as_uri()}']", call)
        self.assertNotIn("'s.swift", call)   # the quote is percent-encoded

    def test_busctl_when_gdbus_fails_and_show_folders_for_a_folder(self):
        self.fake("gdbus", 1)
        self.fake("busctl", 0)
        self.assertEqual(desktop.show_in_folder(self.file.parent), {"via": "file-manager1", "selected": False})
        self.assertIn("ShowFolders ass 1 " + self.file.parent.as_uri(), self.calls()[-1])

    def test_no_file_manager_on_dbus_falls_to_nautilus_then_xdg_open(self):
        self.fake("gdbus", 1)
        self.fake("busctl", 1)
        self.fake("xdg-open", 0)
        self.assertEqual(desktop.show_in_folder(self.file), {"via": "xdg-open", "selected": False})
        self.spawned(f"xdg-open {self.file.parent}")
        self.fake("nautilus", 0)
        self.assertEqual(desktop.show_in_folder(self.file), {"via": "nautilus", "selected": True})
        self.spawned(f"nautilus --select {self.file}")

    def test_nothing_at_all(self):
        with self.assertRaises(HelperError) as cm:
            desktop.show_in_folder(self.file)
        self.assertEqual(cm.exception.code, "no-file-manager")


if __name__ == "__main__":
    unittest.main()
