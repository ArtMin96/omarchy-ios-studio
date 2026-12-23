"""What phone calls need on this computer. Read-only and quick: `calls status` runs whenever Settings opens.

`fix` is the button the app's step for it has (lib/CallSetup.js, done by services/CallSetupService.qml): "update",
"bluetooth-on", "contacts-install" (`calls contacts --install`) and "contacts-watch" (the listener asks the iPhone again).
"""
from __future__ import annotations

import importlib.util
import mmap
import re
from pathlib import Path

from iosstudio.core import subproc
from iosstudio.core.output import HelperError

BUSCTL_TIMEOUT = 3       # seconds for BlueZ to answer busctl
BUSCTL_GRACE = 1         # and for busctl to say that it didn't
SPA_DIRS = ("/usr/lib/spa-0.2", "/usr/lib64/spa-0.2", "/usr/lib/x86_64-linux-gnu/spa-0.2",
            "/usr/lib/aarch64-linux-gnu/spa-0.2")
BLUETOOTH = Path("/sys/class/bluetooth")
UPDATE = {"label": "Update Omarchy", "action": "update"}


def check() -> list[dict]:
    adapters = _adapters()
    return answers(any(_has_telephony(Path(d) / "bluez5/libspa-bluez5.so") for d in SPA_DIRS), bool(adapters),
                   _any_powered(adapters), importlib.util.find_spec("gi") is not None)


def answers(telephony: bool, adapter: bool, powered: bool | None, pygobject: bool) -> list[dict]:
    """The same texts for the real check and the demo. Whether PipeWire's telephony service runs is the listener's
    `service`; the helper runs under the same /usr/bin/python3 -I as the listener, so PyGObject is there for both.
    `powered` None: nobody could say. That isn't "off": the listener's `service` says `no-bluetooth` when it is."""
    return [
        _item("pipewire", telephony, "PipeWire can pass on phone calls.", "This computer's PipeWire can't pass on phone "
              "calls yet. It needs version 1.4 or newer, with Bluetooth support.", UPDATE),
        _item("bluetooth", powered is not False, "Bluetooth is on." if powered else "This computer has Bluetooth.",
              "Bluetooth is off.", {"label": "Turn on Bluetooth", "action": "bluetooth-on"}) if adapter else
        _item("bluetooth", False, "", "This computer has no Bluetooth, or its adapter isn't working.", None),
        _item("pygobject", pygobject, "The D-Bus library is there.", "A part of Omarchy that iOS Studio needs for calls "
              "is missing (python-gobject).", UPDATE),
    ]


def for_contacts(obexd: bool, on: bool, allowed: bool) -> list[dict]:
    """What names and photos need on top. Calls work without them. The package is listed with contacts off too: the page says
    beforehand that a password will be asked. `allowed`: False when the iPhone refused or reported nothing at all, which an
    iPhone without contacts and calls does too."""
    needs = [
        _item("obex", obexd, "The part of Bluetooth that reads contacts is there.", "The part of Bluetooth that reads contacts "
              "isn't installed yet (bluez-obex).", {"label": "Install", "action": "contacts-install"}),
        _item("sync-contacts", allowed, "Your iPhone hasn't refused to share its contacts.", "Your iPhone hasn't sent any "
              "contacts or calls yet. If it has some, open Settings › Bluetooth on it, tap ⓘ next to this computer's name and turn "
              "on Sync Contacts. If the switch isn't there, close that page and open it again: it can take a few minutes to appear.",
              {"label": "Check again", "action": "contacts-watch"}),
    ]
    return needs if on else needs[:1]


def _item(req_id: str, ok: bool, good: str, bad: str, fix: dict | None) -> dict:
    return {"id": req_id, "ok": ok, "message": good if ok else bad, "fix": None if ok else fix}


def _has_telephony(plugin: Path) -> bool:
    try:
        with plugin.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return data.find(b"org.pipewire.Telephony") >= 0
    except (OSError, ValueError):       # not there, or empty
        return False


def _adapters() -> list[str]:
    try:
        return sorted(p.name for p in BLUETOOTH.iterdir() if re.fullmatch(r"hci\d+", p.name))
    except OSError:
        return []


def _any_powered(adapters: list[str]) -> bool | None:
    """True when one is on, False when BlueZ says that none is, None when it couldn't be asked. One that is on ends the
    asking, and so does a question without an answer: the next adapter would be asked of the same BlueZ, with the same
    wait, and a second adapter must not double the time that `calls status` takes when Bluetooth hangs."""
    for adapter in adapters:
        powered = _powered(adapter)
        if powered is not False:
            return powered
    return False


def _powered(adapter: str) -> bool | None:
    """What BlueZ says, False also when BlueZ isn't there to say it. None when it couldn't be asked at all."""
    try:
        r = subproc.run_cmd(["busctl", "--system", "--auto-start=no", f"--timeout={BUSCTL_TIMEOUT}", "get-property",
                             "org.bluez", f"/org/bluez/{adapter}", "org.bluez.Adapter1", "Powered"],
                            timeout=BUSCTL_TIMEOUT + BUSCTL_GRACE)
    except (OSError, HelperError):      # no busctl, or it didn't answer in time
        return None
    return r.stdout.strip() == "b true"
