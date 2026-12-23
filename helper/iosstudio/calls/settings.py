"""What the listener remembers: where the call's sound goes, and whether to read the iPhone's contacts. No numbers, names
or call times are ever kept. The contacts' switch has a file of its own: the helper writes it too, and can't undo a change
of the sound that way."""
from __future__ import annotations

import os
from pathlib import Path

from iosstudio.calls.model import COMPUTER, IPHONE
from iosstudio.core import appdirs, fileio


def unit_file() -> Path:
    """The listener's systemd user unit (features/calls/unit.py writes it)."""
    return appdirs.config_home() / "systemd/user/ios-studio-calls.service"


def gave_up_file() -> Path:
    """The unit that systemd starts when the listener has failed for good (calls/gave_up.py), next to the listener's."""
    return unit_file().with_name("ios-studio-calls-failed.service")


def _file(demo: bool, contacts: bool = False) -> Path:
    return appdirs.state_dir() / f"{'demo-' if demo else ''}calls{'-contacts' if contacts else ''}.json"


def _load(file: Path) -> dict:
    data = fileio.load_json(file, {})
    return data if isinstance(data, dict) else {}


def load(demo: bool = False) -> dict:
    return _load(_file(demo))


def save(demo: bool = False, **values) -> None:
    if "contacts" in values:
        fileio.save_json(_file(demo, contacts=True), {"contacts": values.pop("contacts")})
    if values:
        fileio.save_json(_file(demo), {**load(demo), **values})


def sound(demo: bool = False) -> str:
    return IPHONE if load(demo).get("sound") == IPHONE else COMPUTER


def contacts(demo: bool = False) -> bool:
    """Off until the user turns it on: only a saved `true` is a yes, so a damaged file ("false", 1, a list) reads nobody's
    contacts. A demo with calls starts with names and photos, except the one of the setup."""
    calls = os.environ.get("IOSSTUDIO_DEMO_CALLS") or "off"
    names = os.environ.get("IOSSTUDIO_DEMO_CONTACTS") or ("off" if calls == "setup" else "ready")
    return _load(_file(demo, contacts=True)).get("contacts", demo and "off" not in (calls, names)) is True
