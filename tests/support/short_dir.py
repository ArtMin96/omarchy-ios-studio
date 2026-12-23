"""Folders with a short path, for sockets: a Unix socket's path ends at 107 bytes, and pytest's `tmp_path` is too long
for one. They are inside the test run's own runtime folder (tests/conftest.py makes it, short, in pytest's rotated temp
folder), never loose in /tmp: what a killed run leaves there goes with the run's folder.

    folder = short_dir("calls-")        # a new, empty folder of this test; remove it when the test is over
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path


def _of_the_run() -> Path | None:
    """IOSSTUDIO_RUNTIME_DIR as conftest.py set it for this run (IOSSTUDIO_TESTS_TMP says that it did)."""
    if os.environ.get("IOSSTUDIO_TESTS_TMP") and os.environ.get("IOSSTUDIO_RUNTIME_DIR"):
        return Path(os.environ["IOSSTUDIO_RUNTIME_DIR"])
    return None


_root = _of_the_run()       # now, while the variable is conftest's: a test may point it somewhere else later


def use(root: Path) -> None:
    """conftest.py says which folder it is, once it has chosen the run's runtime folder: nothing is guessed from a
    variable that a test has changed by the time the first folder is asked for."""
    global _root
    _root = root


def short_root() -> Path:
    """The folder that holds them. Without conftest (a test file run with plain unittest) one that goes when Python
    ends."""
    global _root
    if _root is None:
        _root = _of_the_run()
    if _root is None:
        _root = in_tmp("iost-short-")
    _root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return _root


def in_tmp(prefix: str) -> Path:
    """The one folder that is in /tmp itself, for a run whose own folder has too long a path (tests/conftest.py, with a
    long --basetemp) or that has none. It goes when Python ends. Everything else is made inside it, with short_dir()."""
    folder = Path(tempfile.mkdtemp(prefix=prefix, dir="/tmp"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


def short_dir(prefix: str = "t-") -> Path:
    """A new folder of your own (mode 0700) with a path short enough for a socket in it."""
    return Path(tempfile.mkdtemp(prefix=prefix, dir=short_root()))
