"""The iPhone's display settings: light/dark, text size, contrast, motion, transparency, borders, colour filter and
Liquid Glass, through the shared device daemon (appearance.* in docs/deviced-protocol.md).

A change stays until ios_appearance_set(restore=true) or Restore in the iOS Studio window; the daemon remembers the
user's own values on disk. ios_screenshot_matrix varies the same settings and puts them back by itself.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..backends import appearance as A
from ..core.params import Udid
from ..core.registry import MAX_WAIT, tool
from ..models import Out
from ..state import get_state

# the daemon's setting -> this tool's parameter
NAMES = {"style": "style", "textSize": "text_size", "increaseContrast": "increase_contrast",
         "reduceMotion": "reduce_motion", "reduceTransparency": "reduce_transparency", "showBorders": "show_borders",
         "colorFilter": "color_filter", "liquidGlass": "liquid_glass_opacity"}


class Changed(Out):
    setting: str
    own: Any = Field(None, description="The user's own value; null = the iPhone can't report it")


class AppearanceState(Out):
    style: str | None = None
    text_size: str | None = None
    increase_contrast: bool | None = Field(None, description="Last value set here; null = unknown (iOS can't report it)")
    reduce_motion: bool | None = None
    reduce_transparency: bool | None = None
    show_borders: bool | None = None
    color_filter: str | None = None
    liquid_glass_opacity: float | None = Field(None, description="Last value set here; null = unknown")
    changed: list[Changed] = Field(default_factory=list, description="Settings that differ from the user's own")
    unavailable: list[str] = Field(default_factory=list, description="Not offered by this iPhone's iOS")
    message: str = ""
    next_steps: list[str] = Field(default_factory=list)


def _state(d: dict, message: str = "") -> AppearanceState:
    rows = [r for r in d.get("settings") or [] if r.get("key") in NAMES]
    changed = [Changed(setting=NAMES[r["key"]], own=r.get("original")) for r in rows if r.get("changed")]
    return AppearanceState(
        **{NAMES[r["key"]]: r.get("value") for r in rows}, changed=changed,
        unavailable=[NAMES[r["key"]] for r in rows if not r.get("available", True)], message=message,
        next_steps=["When done testing, call ios_appearance_set(restore=true)."] if changed else [])


def _names(keys: list | None) -> str:
    return ", ".join(NAMES.get(k, str(k)) for k in keys or [])


def register(mcp: MCPServer) -> None:
    @tool(mcp, "iPhone display settings", kind="read_remote")
    async def ios_appearance_get(ctx: Context, udid: Udid = None) -> AppearanceState:
        """The iPhone's light/dark appearance, text size, contrast, motion, transparency, layout borders, colour
        filter and Liquid Glass settings, and which ones differ from the user's own. Change them with
        ios_appearance_set."""
        return _state(await A.call(get_state(ctx), "get", udid=udid, timeout=MAX_WAIT))

    @tool(mcp, "Change iPhone display settings", kind="write", idempotent=True, open_world=True)
    async def ios_appearance_set(
        ctx: Context,
        style: A.Style | None = None,
        text_size: Annotated[A.TextSize | None, Field(description="iOS default: large")] = None,
        increase_contrast: bool | None = None,
        reduce_motion: bool | None = None,
        reduce_transparency: bool | None = None,
        show_borders: Annotated[bool | None, Field(description="Outline every view's layout")] = None,
        color_filter: Literal["off", "Protanopia"] | None = None,
        liquid_glass_opacity: Annotated[float | None, Field(ge=0, le=1)] = None,
        restore: Annotated[bool, Field(description="Put the user's own settings back (nothing else with it)")] = False,
        udid: Udid = None,
    ) -> AppearanceState:
        """Change the whole iPhone's display settings to test an app: dark mode, large text, contrast, etc. Only the
        ones passed change, and they stay until restore=true, so restore when done. iOS can't report contrast and
        Liquid Glass: restore sets those to off and 1.0. Then look with ios_screenshot or ios_a11y_audit."""
        state = get_state(ctx)
        given = {"style": style, "textSize": text_size, "increaseContrast": increase_contrast,
                 "reduceMotion": reduce_motion, "reduceTransparency": reduce_transparency,
                 "showBorders": show_borders, "colorFilter": color_filter, "liquidGlass": liquid_glass_opacity}
        values = {k: v for k, v in given.items() if v is not None}
        if restore:
            if values:
                raise ToolError("Pass restore=true alone, without settings to change.")
            d = await A.call(state, "reset", udid=udid, timeout=MAX_WAIT)
            back = _names(d.get("restored"))
            msg = f"Back to the user's own: {back}." if back else "Nothing to restore."
            if d.get("assumed"):
                msg += (f" iOS can't report {_names([x['key'] for x in d['assumed']])}, so iOS's defaults were set; "
                        "tell the user in case theirs were different.")
            if d.get("failed"):
                msg += f" Not restored: {_names(d['failed'])}; ask the user to check these in Settings."
            return _state(d, msg)
        if not values:
            raise ToolError("Pass at least one setting to change, or restore=true.")
        d = await A.call(state, "set", {"values": values}, udid=udid, timeout=MAX_WAIT)
        msg = f"Changed {_names(list(values))} on the iPhone."
        if d.get("unconfirmed"):
            msg += f" The iPhone doesn't report the new value yet for: {_names(d['unconfirmed'])}."
        return _state(d, msg)
