"""`location pick-gpx`: the desktop's file chooser for a GPX route. The device daemon reads the file (location.check,
location.play in docs/deviced-protocol.md)."""
from __future__ import annotations

import os

from iosstudio.core import appdirs, desktop, output


def cmd_pick_gpx(flags: dict) -> int:
    """{"path": str|None} (None = cancelled). --start: the folder to open, else Downloads."""
    downloads = appdirs.HOME / "Downloads"
    start = flags.get("start") if isinstance(flags.get("start"), str) else None
    if not start:
        start = str(downloads if downloads.is_dir() else appdirs.HOME)
    path, _ = desktop.choose("Choose a GPX route", os.path.expanduser(start), extensions=("gpx",), what="file")
    return output.ok({"path": path})


GROUPS = {"location": {"pick-gpx": cmd_pick_gpx}}
