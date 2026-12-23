"""What the calls popup reads when it starts. How soon a ringing call is seen is the time `qs -n -p calls.qml` takes to its
first picture, and Quickshell reads every file of every folder that a file it reads imports, before the first line of
QML runs: with `import "../common"` in the popup's files that was 153 files in an installed iOS Studio (the 50 of
components/common and, through those, the 42 of Omarchy's Ui kit), 75 ms of a start of 390.

So the popup's files import small folders only. The four parts of components/common it uses come through
components/base, a folder with nothing but a `qmldir` that names them; components/common names its own files in a
`qmldir` too, so that those four find each other when the folder itself was never read.

The first tests read the files and need nothing. The last starts the real popup on a compositor without a screen
(support/headless.py) in a copy of the app's QML, and takes the kernel's word (inotify) for which files were opened.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import struct
from collections import Counter
from pathlib import Path

import pytest
from test_calls_popup_window import MISSING, REQUIRED, Desk, compositor, ringing

from support import ROOT

POPUP = [ROOT / "calls.qml", *sorted((ROOT / "components/calls").glob("*.qml"))]
# The folders a file of the popup may import. Each is read whole at every call: one more costs every caller time.
MAY_IMPORT = {"components/calls", "components/base", "core", "services"}
APP = ("components", "core", "lib", "pages", "services")        # every folder with QML of the app
# The parts of components/common in the popup. Another one is a line in components/base/qmldir and a name here.
SHARED = {"AppText", "Icon", "IconBadge", "Theme"}


def folder_imports(file: Path) -> set[str]:
    """The folders a QML file imports, from the app's folder; `qs.Ui` for a module of Omarchy's kit."""
    out = set()
    for line in file.read_text().splitlines():
        if line.lstrip().startswith(("import", "//")) or not line.strip():
            if found := re.match(r'\s*import\s+"([^"]+)"', line):
                if not found[1].endswith(".js"):
                    out.add(os.path.relpath(file.parent / found[1], ROOT))
            elif found := re.match(r"\s*import\s+qs\.(\S+)", line):
                out.add("qs." + found[1])
            continue
        if "{" in line:
            break                                               # the imports are over
    return out


def entries(qmldir: Path) -> dict[str, tuple[bool, str]]:
    """A qmldir's types: name -> (singleton, file)."""
    out = {}
    for line in qmldir.read_text().splitlines():
        words = line.split()
        if words and words[0] not in ("module", "#"):
            single = words[0] == "singleton"
            name, _version, file = words[1:] if single else words
            out[name] = single, file
    return out


def is_singleton(file: Path) -> bool:
    return any(line.strip() == "pragma Singleton" for line in file.read_text().splitlines()[:5])


# ------------------------------------------------------------ the imports, as written

@pytest.mark.parametrize("file", POPUP, ids=lambda f: f.name)
def test_a_file_of_the_popup_imports_small_folders_only(file):
    """Not components/common, not pages, not Omarchy's Ui kit: Quickshell would read all of each at every call."""
    assert folder_imports(file) - {"qs.Commons"} <= MAY_IMPORT


def test_components_common_names_each_of_its_files():
    """Its qmldir is what Quickshell would write by itself for the folder, kept by hand: a part that isn't in it isn't
    found by the app. Add `Name 1.0 Name.qml` (with `singleton` before it for a `pragma Singleton` file)."""
    folder = ROOT / "components/common"
    wanted = [f"{'singleton ' if is_singleton(f) else ''}{f.stem} 1.0 {f.name}" for f in folder.glob("*.qml")]
    module, *lines = (folder / "qmldir").read_text().splitlines()
    assert module == "module qs.components.common" and sorted(lines) == sorted(wanted)


def test_components_base_names_parts_of_components_common_as_that_folder_does():
    """The same file as the same kind of type from both folders, or the popup would have a Theme of its own."""
    base, common = entries(ROOT / "components/base/qmldir"), entries(ROOT / "components/common/qmldir")
    assert set(base) == SHARED
    assert not list((ROOT / "components/base").glob("*.qml"))   # a file there would be a second home for parts
    for name, (single, file) in base.items():
        assert (file, single) == (f"../common/{name}.qml", common[name][0])
        assert (ROOT / "components/common" / f"{name}.qml").is_file()


@pytest.mark.parametrize("name", sorted(SHARED))
def test_a_part_the_popup_shares_brings_no_folder_along(name):
    """Such a file isn't read before it is used, so Quickshell never sees its imports: a folder it imports would be
    unknown in the popup (and, once known, read whole). Omarchy's Commons has a qmldir of its own and is read anyway."""
    assert folder_imports(ROOT / "components/common" / f"{name}.qml") <= {"qs.Commons"}


# ------------------------------------------------------------ the files, as opened

class Opened:
    """How often each file of some folders was opened since this was made: inotify, spoken directly."""
    OPEN, IS_DIR = 0x20, 0x40000000

    def __init__(self, folders: list[Path]):
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        assert self.fd >= 0, os.strerror(ctypes.get_errno())
        self.folders = {}
        for folder in folders:
            watch = self.libc.inotify_add_watch(self.fd, os.fsencode(folder), self.OPEN)
            assert watch >= 0, f"{folder}: {os.strerror(ctypes.get_errno())}"
            self.folders[watch] = folder

    def counts(self) -> Counter[Path]:
        """Everything up to now. Events wait in the kernel in the order they happened, so nothing here is timed."""
        out, data = Counter(), b""
        while True:
            try:
                data += os.read(self.fd, 1 << 16)
            except BlockingIOError:
                break
        at = 0
        while at < len(data):
            watch, mask, _cookie, size = struct.unpack_from("iIII", data, at)
            name = data[at + 16:at + 16 + size].rstrip(b"\0").decode()
            at += 16 + size
            if name and not mask & self.IS_DIR:
                out[self.folders[watch] / name] += 1
        return out

    def close(self) -> None:
        os.close(self.fd)


@pytest.fixture
def installed(tmp_path) -> Path:
    """The app's folder as Quickshell finds it where iOS Studio is installed: calls.qml beside shell.qml and
    AppState.qml, every folder whole. A copy, so that nothing but this popup opens its files, with the stand-ins for
    Omarchy's kit where install.sh links the real one."""
    root = tmp_path / "app"
    root.mkdir()
    for name in APP:
        shutil.copytree(ROOT / name, root / name)
    for file in ROOT.glob("*.qml"):
        shutil.copy(file, root)
    for name in ("Commons", "Ui"):
        shutil.copytree(ROOT / "tests/support/qml/qs" / name, root / name)
    return root


@pytest.mark.skipif(bool(MISSING) and not REQUIRED, reason=f"needs {MISSING}")
def test_a_ringing_call_is_shown_after_reading_these_files_and_no_others(installed, tmp_path):
    def names(folder: str, kind: str = "*.qml") -> set[str]:
        return {f"{folder}/{file.name}" for file in (installed / folder).glob(kind)}

    folders = [installed, *(path for path in installed.rglob("*") if path.is_dir())]
    screen = compositor()
    opened = Opened(folders)
    desk = None
    try:
        desk = Desk(screen, installed / "calls.qml", tmp_path)
        ringing(desk)                                           # returns when the card is on the screen
        counts = {str(path.relative_to(installed)): n for path, n in opened.counts().items()}
        assert not desk.errors(), "\n".join(desk.errors()[:20])
    finally:
        if desk:
            desk.close()
        opened.close()
        screen.close()

    # Omarchy's kit is read as Omarchy made it. Everything else is the app's, and Ui/ would be among it.
    read = {name for name in counts if not name.startswith("Commons/")}
    twice = {name for name, n in counts.items() if n > 1}       # found in a folder that was read, then loaded
    # Its own parts, the bottom layer, and the two files of the socket. AppState.qml is read because it lies beside
    # calls.qml, and it imports services/ and core/: that is why those two are read whole.
    assert read == (
        {"calls.qml", "AppState.qml", "lib/Calls.js", "lib/Model.js", "components/base/qmldir", "components/common/qmldir"}
        | {f"components/common/{name}.qml" for name in SHARED}
        | names("components/calls") | names("core") | names("services")
    )
    # What it loads of the two folders it only shares with the app. core's three singletons come with the folder.
    assert {name for name in twice if name.startswith("services/")} == {"services/CallService.qml", "services/CallSocket.qml"}
    assert {name for name in twice if name.startswith("core/")} == {f"core/{name}.qml" for name in ("Clock", "CommandCheck", "Host", "ThemeWatcher")}
