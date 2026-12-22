"""Shared rules of the controls feature (stdlib only): the clipboard's text and limits, orientation names, what
keeps the iPhone from being restarted, and notification names. Clipboard text never goes into a log line, an
event or an error."""
from __future__ import annotations

import asyncio
import time

from iosstudio.core.output import fix
from iosstudio.device.protocol import DeviceError

CLIP_MAX = 1 << 20            # bytes of UTF-8, both ways
TEXT_UTIS = ("public.utf8-plain-text", "public.plain-text", "public.text")
TEXT_LIKE = (*TEXT_UTIS, "public.url")          # a copied link may carry only its URL
OBJECT_MARK = "\ufffc"                         # the stand-in for a picture inside copied text

ROTATE = ("left", "right")
# SpringBoard's interface orientation, as the name the rotate service uses for the same way of holding the phone.
ORIENTATIONS = {1: "portrait", 2: "portraitUpsideDown", 3: "landscapeLeft", 4: "landscapeRight"}

NAMES_MAX = 20
NAME_MAX_CHARS = 200
OBSERVE_MAX_S = 120
OBSERVE_MAX_EVENTS = 500

# resource key (or its part before ":") -> what is running, for "Your iPhone is busy with …"
BUSY = {"record": "a screen recording", "pcap": "a packet capture", "debug": "a debug session",
        "debug.symbols": "a debug symbols download", "metrics": "a performance recording",
        "sysdiagnose": "a sysdiagnose"}


# ---------------------------------------------------------------- clipboard

def clip_text(args: dict) -> str:
    text = args.get("text")
    if not isinstance(text, str) or not text:
        raise DeviceError("bad-args", "There is no text to copy.")
    if len(text.encode("utf-8", "surrogatepass")) > CLIP_MAX:
        raise DeviceError("too-big", f"That text is too long to send. The limit is {CLIP_MAX >> 20} MB.")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise DeviceError("bad-args", "That text isn't valid.") from None
    return text


def clip_view(snapshot: dict) -> dict:
    """{kind, text, bytes, truncated} for a pasteboard snapshot. `kind`: text, empty, other (a picture, a
    file), or slow: there is text, but this quick read only got a promise of it."""
    board = snapshot.get("pasteboard")
    items = (board if isinstance(board, dict) else snapshot).get("items") or []
    promised = False
    for item in items:
        data = item.get("data") or {}
        for uti in TEXT_LIKE:
            raw = (data.get(uti) or {}).get("data") if isinstance(data.get(uti), dict) else None
            if isinstance(raw, str):
                raw = raw.encode("utf-8", "replace")
            if isinstance(raw, (bytes, bytearray)) and raw:
                try:
                    text = bytes(raw).decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if OBJECT_MARK in text and not text.strip(OBJECT_MARK + " \t\r\n"):
                    continue
                cut = bytes(raw[:CLIP_MAX]).decode("utf-8", "ignore") if len(raw) > CLIP_MAX else text
                return {"kind": "text", "text": cut, "bytes": len(raw), "truncated": len(raw) > CLIP_MAX}
            promised = promised or (raw is None and uti in (item.get("types") or []))
    kind = "slow" if promised else "other" if items else "empty"
    return {"kind": kind, "text": None, "bytes": 0, "truncated": False}


def text_first(snapshot: dict) -> bool:
    """Is text the first type of any item, the one the quick read loads?"""
    board = snapshot.get("pasteboard")
    items = (board if isinstance(board, dict) else snapshot).get("items") or []
    return any((item.get("types") or [""])[0] in TEXT_LIKE for item in items)


# ---------------------------------------------------------------- rotate, restart

def direction(args: dict) -> str:
    way = str(args.get("direction") or "left")
    if way not in ROTATE:
        raise DeviceError("bad-args", "Rotate left or right.")
    return way


def is_running(handler) -> bool:
    """Whether a command handler (a coroutine function) is being awaited right now, by any task. Installs hold no
    resource, so this is how one is noticed, whoever started it."""
    code = getattr(handler, "__code__", None)
    for task in asyncio.all_tasks():
        co = task.get_coro()
        while co is not None:
            if getattr(co, "cr_code", None) is code:
                return True
            co = getattr(co, "cr_await", None)
    return False


def busy_with(ctx) -> list[str]:
    """What a restart would interrupt: held resources, file copies and app installs."""
    resources, registry = ctx.resources, ctx.registry
    out = [BUSY.get(r["key"]) or BUSY.get(r["key"].split(":")[0]) for r in resources.describe()]
    if getattr(registry.provided.get("transfers"), "running", None):
        out.append("a file copy")
    if is_running(registry.lookup("app.install")):
        out.append("an app install")
    return list(dict.fromkeys(x for x in out if x))


def refuse_if_busy(busy: list[str]) -> None:
    if busy:
        what = busy[0] if len(busy) == 1 else ", ".join(busy[:-1]) + " and " + busy[-1]
        raise DeviceError("iphone-busy", f"Your iPhone is busy with {what}. Stop that first, then restart it.",
                          fix("Open iPhone", "device"))


# ---------------------------------------------------------------- Darwin notifications

def note_name(value) -> str:
    name = str(value or "").strip()
    if not name or len(name) > NAME_MAX_CHARS or not name.isprintable():
        raise DeviceError("bad-args", "A notification needs a name such as com.example.app.refresh "
                                      f"(at most {NAME_MAX_CHARS} characters).")
    return name


def observe_args(args: dict) -> tuple[list[str], float]:
    raw = args.get("names")
    if not isinstance(raw, list) or not 1 <= len(raw) <= NAMES_MAX:
        raise DeviceError("bad-args", f"Name 1 to {NAMES_MAX} notifications to watch.")
    try:
        seconds = float(args.get("seconds", 15))
    except (TypeError, ValueError):
        raise DeviceError("bad-args", "seconds must be a number.") from None
    return list(dict.fromkeys(note_name(n) for n in raw)), max(1.0, min(seconds, OBSERVE_MAX_S))


def seen(name: str, state: int | None = None) -> dict:
    """One observed notification. Its state is a string: 64 bits don't fit a JSON number everywhere."""
    return {"name": name, "ts": round(time.time(), 3), **({} if state is None else {"state": str(state)})}
