"""What the developer disk image commands share between real.py and demo.py (stdlib only)."""
from __future__ import annotations

from iosstudio.core.output import fix
from iosstudio.device.kit import maybe_await
from iosstudio.device.protocol import DeviceError

# Held resources (kit.Resources keys, or their part before ":") that don't run on the image.
FREE = frozenset({"pcap"})
LABELS = {"mirror": "screen mirroring", "record": "a screen recording", "debug": "the debugger",
          "debug.symbols": "the symbol download", "metrics": "performance monitoring",
          "location.route": "the simulated location", "sysdiagnose": "the sysdiagnose",
          "condition": "a network condition", "appearance": "a temporary change of the display settings"}


async def in_use(ctx, location) -> list[str]:
    """What replacing the image would cut off, in plain words. A resource without a label here counts too, so a
    new feature is safe by default."""
    found = []
    for r in ctx.resources.describe():
        key = str(r["key"])
        kind = key.split(":", 1)[0]
        if kind not in FREE:
            found.append(LABELS.get(kind, f"“{kind}”"))
    if location:
        found.append("the simulated location")
    consoles = ctx.registry.lookup("console.list")
    if consoles is not None and any(c.get("running") for c in (await maybe_await(consoles(ctx, {})))["sessions"]):
        found.append("an app's console")
    return list(dict.fromkeys(found))


def busy(users: list[str]) -> DeviceError:
    what = users[0] if len(users) == 1 else f"{', '.join(users[:-1])} and {users[-1]}"
    return DeviceError("busy", f"Updating the developer image would cut off {what}. Stop "
                       f"{'it' if len(users) == 1 else 'them'} first, then update.", fix("Open iPhone", "device"))
