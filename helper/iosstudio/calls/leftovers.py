"""What the listener keeps about people in its runtime folder, by name, and the deleting of what a crash left there.

The listener clears it when it starts and stops, and the helper when calls are turned off (features/calls/unit.py). So
this module stays small: no asyncio, no parser, nothing a `calls` command of the helper would have to load for it.
"""
from __future__ import annotations

import contextlib
import re
import shutil
from pathlib import Path

PHOTOS = "call-photos"          # contacts.CallPhotos: the pictures of running calls and of the Calls page
TRANSFERS = "phonebook-"        # phonebook.Target: a folder of its own for each file that obexd writes,
_TRANSFER = re.compile(re.escape(TRANSFERS) + r"[0-9a-f]{16}")      # named with secrets.token_hex(8)


def clear_photos(folder: Path) -> None:
    photos = folder / PHOTOS
    with contextlib.suppress(OSError):
        if photos.is_symlink():
            photos.unlink()
    shutil.rmtree(photos, ignore_errors=True)


def clear(folder: Path) -> None:
    """Everything about people that a crash can leave in the runtime folder: only what has a name that this code gives,
    never a folder of the user's that begins like one."""
    clear_photos(folder)
    for left in folder.glob(f"{TRANSFERS}*"):
        if _TRANSFER.fullmatch(left.name):
            shutil.rmtree(left, ignore_errors=True)
