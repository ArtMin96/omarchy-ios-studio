"""The iPhone's display settings through the device daemon (appearance.* in docs/deviced-protocol.md), for
tools/appearance.py and the screenshot matrix (tools/screenshots.py)."""
from __future__ import annotations

from typing import Any, Literal

from ..state import AppState
from .device import dcall

Style = Literal["light", "dark"]
TextSize = Literal["extraSmall", "small", "medium", "large", "extraLarge", "extraExtraLarge", "extraExtraExtraLarge",
                   "accessibilityMedium", "accessibilityLarge", "accessibilityExtraLarge",
                   "accessibilityExtraExtraLarge", "accessibilityExtraExtraExtraLarge"]

TIMEOUT = 40.0
RESTORE_HINT = "try ios_appearance_set(restore=true), or the user presses Restore in iPhone › Appearance"
HINTS = {
    "busy": "a screenshot matrix is changing these settings; wait for it (ios_job_status) or cancel it.",
    "appearance-unavailable": "ask the user to unlock the iPhone, then retry.",
    "ddi-outdated": "ask the user, then ios_device_prepare(update_image=true) and retry.",
    "not-supported": "leave that setting out; ios_appearance_get shows what this iPhone offers.",
    "bad-args": "check the values against the tool's schema.",
}


async def call(state: AppState, cmd: str, args: dict | None = None, *, udid: str | None = None,
               timeout: float = TIMEOUT) -> dict[str, Any]:
    return await dcall(state, f"appearance.{cmd}", args, udid=udid, timeout=timeout, hints=HINTS) or {}


async def hold(state: AppState, values: dict, udid: str | None) -> dict:
    """Change settings only for as long as this server wants: the daemon puts them back on release(), when the server
    goes away, or after half an hour. A second hold replaces the first one's values."""
    return await call(state, "set", {"values": values, "hold": True}, udid=udid)


async def release(state: AppState, udid: str | None) -> bool:
    """End the hold. False: the iPhone couldn't be reached; the daemon puts the settings back once it can be."""
    return bool((await call(state, "release", udid=udid)).get("restored"))
