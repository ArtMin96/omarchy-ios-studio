"""The desktop around the app (stdlib only): show a file or folder in the file manager, and ask for a file or folder
with the desktop's chooser. Every way is feature-detected, so it works on any Omarchy version and on other desktops.

show_in_folder  the freedesktop FileManager1 D-Bus call (Folio on Omarchy 4.6, Nautilus before it, Dolphin, …;
                ShowItems selects the file), else nautilus, else xdg-open on the folder.
choose          the xdg-desktop-portal FileChooser (portal_chooser.py under the system Python with PyGObject),
                else zenity, else kdialog; HelperError "no-picker" when there's none.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from iosstudio.core import subproc
from iosstudio.core.output import HelperError, fix

DBUS_TIMEOUT = 10        # seconds: D-Bus activation starts the file manager if it isn't running
CHOOSER_TIMEOUT = 600    # seconds: nobody answers a dialog for longer than this
FM_DEST, FM_PATH, FM_IFACE = "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1"
PORTAL_SCRIPT = Path(__file__).with_name("portal_chooser.py")


# ================================================================ show in the file manager

def _file_manager_call(method: str, uri: str) -> list[str] | None:
    """The FileManager1 call that worked (gdbus or busctl), or None when no file manager answers on D-Bus."""
    calls = []
    if subproc.which("gdbus"):
        # The URI is percent-encoded (Path.as_uri), so it has no quote that could end the GVariant string.
        calls.append(["gdbus", "call", "--session", "--timeout", str(DBUS_TIMEOUT), "--dest", FM_DEST,
                      "--object-path", FM_PATH, "--method", f"{FM_IFACE}.{method}", f"['{uri}']", "''"])
    if subproc.which("busctl"):
        calls.append(["busctl", "--user", f"--timeout={DBUS_TIMEOUT}", "call", FM_DEST, FM_PATH, FM_IFACE, method,
                      "ass", "1", uri, ""])
    for argv in calls:
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=DBUS_TIMEOUT + 5,
                               stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return argv
    return None


def _spawn(argv: list[str]) -> None:
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def show_in_folder(path: Path) -> dict:
    """Open the file manager on `path`: a folder opens, a file is selected in its folder. {"via": …}."""
    path = Path(path)
    is_dir = path.is_dir()
    if _file_manager_call("ShowFolders" if is_dir else "ShowItems", path.as_uri()):
        return {"via": "file-manager1", "selected": not is_dir}
    nautilus = subproc.which("nautilus")
    if nautilus:
        _spawn([nautilus, str(path)] if is_dir else [nautilus, "--select", str(path)])
        return {"via": "nautilus", "selected": not is_dir}
    opener = subproc.which("xdg-open")
    if opener:
        _spawn([opener, str(path if is_dir else path.parent)])
        return {"via": "xdg-open", "selected": False}
    raise HelperError("no-file-manager", "No file manager is installed, so the folder can't be shown.",
                      detail=str(path))


# ================================================================ choose a file or folder

def portal_python() -> str:
    """The Python with PyGObject: the system one (the helper may run from a venv). Tests point it at a fake."""
    return os.environ.get("IOSSTUDIO_PORTAL_PYTHON") or "/usr/bin/python3"


def _run(argv: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=CHOOSER_TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 1, "", "")   # unanswered: the same as cancelled
    except OSError:
        return None


def _zenity_argv(title: str, start: str, directory: bool, exts: list[str]) -> list[str]:
    argv = ["zenity", "--file-selection", f"--title={title}", f"--filename={start.rstrip('/')}/"]
    if directory:
        return argv + ["--directory"]
    if exts:
        pats = " ".join(f"*.{e} *.{e.upper()}" for e in exts)
        argv += [f"--file-filter={' '.join('*.' + e for e in exts)} | {pats}", "--file-filter=All files | *"]
    return argv


def _kdialog_argv(title: str, start: str, directory: bool, exts: list[str]) -> list[str]:
    if directory:
        return ["kdialog", "--getexistingdirectory", start, "--title", title]
    pats = " ".join(f"*.{e} *.{e.upper()}" for e in exts)
    return ["kdialog", "--getopenfilename", start] + ([f"{pats}|Files"] if exts else []) + ["--title", title]


def choose(title: str, start: str, directory: bool = False, extensions: tuple[str, ...] = (),
           missing_fix: dict | None = None, what: str = "folder") -> tuple[str | None, str]:
    """Ask for one file (or folder) with the desktop's chooser. (path or None when cancelled, the chooser used)."""
    exts = [e.lstrip(".").lower() for e in extensions]
    py = portal_python()
    if os.access(py, os.X_OK) and PORTAL_SCRIPT.is_file():
        argv = [py, "-I", str(PORTAL_SCRIPT), "--title", title, "--start", start]
        argv += ["--directory"] if directory else []
        argv += ["--extensions", " ".join(exts)] if exts else []
        r = _run(argv)
        if r is not None and r.returncode in (0, 1):   # 2: no PyGObject, portal or session bus; try the next
            return (r.stdout.strip() or None) if r.returncode == 0 else None, "portal"
    for tool, build in (("zenity", _zenity_argv), ("kdialog", _kdialog_argv)):
        if subproc.which(tool):
            r = _run(build(title, start, directory, exts))
            if r is None:
                continue
            return (r.stdout.strip() or None) if r.returncode == 0 else None, tool
    raise HelperError("no-picker", f"This desktop has no {what} chooser. Type the {what}'s path instead.",
                      missing_fix)


def type_path_fix(label: str = "Type the folder in Settings") -> dict:
    """Where to type a path when there's no chooser: Settings › Project folders."""
    return {**fix(label, "settings"), "section": "projects"}
