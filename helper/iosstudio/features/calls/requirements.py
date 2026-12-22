"""What phone calls need on this computer. Read-only and quick: `calls status` runs whenever Settings opens.

`fix.action` names a button the app has (services/CallSetupService.qml): "update", "bluetooth-on",
"contacts-install" (`calls contacts --install`) and "contacts-retry" (`calls contacts --on` again).
"""
from __future__ import annotations

import importlib.util
import mmap
import re
import shutil
import subprocess
from pathlib import Path

BUSCTL_TIMEOUT = 3
SPA_DIRS = ("/usr/lib/spa-0.2", "/usr/lib64/spa-0.2", "/usr/lib/x86_64-linux-gnu/spa-0.2",
            "/usr/lib/aarch64-linux-gnu/spa-0.2")
BLUETOOTH = Path("/sys/class/bluetooth")
UPDATE = {"label": "Update Omarchy", "action": "update"}


def check() -> list[dict]:
    adapters = _adapters()
    return answers(any(_has_telephony(Path(d) / "bluez5/libspa-bluez5.so") for d in SPA_DIRS), bool(adapters),
                   any(_powered(a) for a in adapters), importlib.util.find_spec("gi") is not None)


def answers(telephony: bool, adapter: bool, powered: bool, pygobject: bool) -> list[dict]:
    """The same texts for the real check and the demo. Whether PipeWire's telephony service runs is the listener's
    `service`; the helper runs under the same /usr/bin/python3 -I as the listener, so PyGObject is there for both."""
    return [
        _item("pipewire", telephony, "PipeWire can pass on phone calls.", "This computer's PipeWire can't pass on phone "
              "calls yet. It needs version 1.4 or newer, with Bluetooth support.", UPDATE),
        _item("bluetooth", powered, "Bluetooth is on.", "Bluetooth is off.",
              {"label": "Turn on Bluetooth", "action": "bluetooth-on"}) if adapter else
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
              {"label": "Try again", "action": "contacts-retry"}),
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


def _powered(adapter: str) -> bool:
    if not shutil.which("busctl"):
        return False
    try:
        r = subprocess.run(["busctl", "--system", "--auto-start=no", f"--timeout={BUSCTL_TIMEOUT}", "get-property",
                            "org.bluez", f"/org/bluez/{adapter}", "org.bluez.Adapter1", "Powered"],
                           capture_output=True, text=True, timeout=BUSCTL_TIMEOUT + 1, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.stdout.strip() == "b true"
