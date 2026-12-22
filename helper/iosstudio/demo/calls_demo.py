"""Demo answers of the `calls` group: the switches work, nothing is installed. IOSSTUDIO_DEMO_CALLS=off (or not set),
old-pipewire, no-adapter or no-bluetooth; the other values are the listener's (iosstudio/calls/demo.py): calls are on. With
setup both switches start off and the package is missing.
IOSSTUDIO_DEMO_CONTACTS=not-allowed or unavailable (the package is missing) for what contact names need."""
from __future__ import annotations

import os
import time

from iosstudio.calls import settings
from iosstudio.core import output
from iosstudio.core.output import HelperError
from iosstudio.core.subproc import demo_delay
from iosstudio.features.calls import contacts, requirements


def run(action: str, flags: dict) -> int:
    if action == "contacts":
        asked = [name for name in ("on", "off", "install") if flags.get(name)]
        if len(asked) != 1:
            raise HelperError("bad-args", "Use one of --on, --off and --install.")
        if asked == ["install"]:
            output.step(*contacts.STEP, "running")
            output.progress(None, "Installing system packages")
            time.sleep(demo_delay(1.5))
            settings.save(demo=True, obex=True)
            if settings.contacts(demo=True):
                contacts.turn(True, demo=True)
            output.step(*contacts.STEP, "done")
            return output.done(True, state())
        contacts.turn(asked == ["on"], demo=True)
    elif action in ("enable", "disable"):
        settings.save(demo=True, enabled=action == "enable")
    return output.ok(state())


def state() -> dict:
    kind = os.environ.get("IOSSTUDIO_DEMO_CALLS") or "off"
    saved, names = settings.load(demo=True), settings.contacts(demo=True)
    on = saved.get("enabled", kind not in ("off", "old-pipewire", "no-adapter", "setup"))
    needs = requirements.answers(kind != "old-pipewire", kind != "no-adapter", kind != "no-bluetooth", True)
    why = os.environ.get("IOSSTUDIO_DEMO_CONTACTS") or ("unavailable" if kind == "setup" else "")
    needs += requirements.for_contacts(why != "unavailable" or bool(saved.get("obex")), names,
                                       why != "not-allowed" and not (names and contacts.live() == "not-allowed"))
    return {"enabled": on, "running": on, "sound": settings.sound(demo=True), "contacts": names, "requirements": needs}
