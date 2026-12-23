"""Says, once, that the calls listener has failed for good: `run.py iosstudio.calls.gave_up`, the systemd user unit
ios-studio-calls-failed.service, which the listener's unit names in OnFailure=.

Without it nobody would know: the popup goes with the listener, and a microphone that was muted in a call stays muted
(mic.py). The text is the same every time and has no number and no name, so a command line can carry it.
"""
from __future__ import annotations

import sys

from iosstudio.core import subproc
from iosstudio.features.calls import unit

TITLE = "Phone calls stopped working"
BODY = ("The background service for calls kept failing, so it was stopped. To start it again, open iOS Studio › Settings › "
        "Phone calls. A call that you muted on this computer stays muted: to be heard, move its sound to your iPhone.")
BUS_TIMEOUT = 5          # seconds for the desktop to take the notification
CRITICAL = "2"           # it stays until it is read: calls don't show up any more


def argv() -> list[str]:
    """org.freedesktop.Notifications.Notify as busctl wants it: app, replaces, icon, title, body, actions, hints, timeout.
    Not `transient`: it belongs in the history of somebody who wasn't looking. `--`: the last argument is -1."""
    return ["busctl", "--user", f"--timeout={BUS_TIMEOUT}", "--", "call", "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify", "susssasa{sv}i",
            "iOS Studio", "0", "ios-studio", TITLE, BODY, "0", "1", "urgency", "y", CRITICAL, "-1"]


def main() -> int:
    """0 when it was said, or when there is nothing to say: calls were turned off meanwhile, and a listener that had to
    be killed for that counts as failed too."""
    if not unit.state()["enabled"]:
        return 0
    return 0 if subproc.run_cmd(argv(), timeout=BUS_TIMEOUT + 2, check=False).returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
