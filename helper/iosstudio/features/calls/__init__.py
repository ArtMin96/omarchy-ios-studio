"""Phone calls in the helper: `calls status | enable | disable | restart | contacts | refresh`. The listener itself is
iosstudio/calls/."""
from __future__ import annotations

from iosstudio.features.calls import commands

GROUPS = {"calls": {"status": commands.status, "enable": commands.enable, "disable": commands.disable,
                    "restart": commands.restart, "contacts": commands.contacts, "refresh": commands.refresh}}
