"""The wire format of calls.sock (docs/calls-protocol.md): limits, errors, and text that comes from the network."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

MAX_LINE = 16 * 1024          # bytes per line, both ways
MAX_CLIENTS = 8
MAX_ID = 64                   # characters of a command's id
MAX_TEXT = 80                 # characters of a number or a name
MAX_MARKS = 6                 # accents on one letter; Burmese needs 5
MAX_PHONES, MAX_CALLS = 4, 12  # what fits one state line even when every text is as long as it can be
PHONE_TIMEOUT = 10.0          # seconds the iPhone has to answer a command

# Letters and symbols that draw nothing: Hangul fillers, the empty Braille pattern, an empty note head.
_BLANK = dict.fromkeys(map(ord, "\u115f\u1160\u3164\uffa0\u2800\U0001d159"), " ")
_DIAL_JUNK = re.compile(r"[\s\-.()\[\]\u2010-\u2015]")
_DIAL = re.compile(r"(?=.*[0-9])[0-9+*#]{1,40}")
_TONES = re.compile(r"[0-9*#]{1,32}")


class Refused(Exception):
    """A command that wasn't carried out: a code of the protocol and a message for people. Never holds a number,
    a name or a raw error text: both end up in replies and could end up in a log."""

    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code = code
        self.message = message


def socket_path() -> Path:
    """`calls.sock` in a folder of our own, as the device daemon has it: `ios-studio/`, for a demo `ios-studio-demo/`, in
    $XDG_RUNTIME_DIR, or in $IOSSTUDIO_RUNTIME_DIR when that is set. The listener closes this folder to everybody else and
    deletes in it: it is never the folder that a variable names, which can hold what isn't ours."""
    base = os.environ.get("IOSSTUDIO_RUNTIME_DIR") or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(base) / ("ios-studio-demo" if demo() else "ios-studio") / "calls.sock"


def demo() -> bool:
    return bool(os.environ.get("IOSSTUDIO_DEMO_CALLS") or os.environ.get("IOSSTUDIO_DEMO"))


def clean_text(value: Any, limit: int = MAX_TEXT) -> str:
    """A number or name from the network, safe to show: no control, bidi or other invisible characters, no line
    breaks, runs of spaces as one, no pile of accents, at most `limit` characters. Empty when nothing of it is visible."""
    if not isinstance(value, str):
        return ""
    out: list[str] = []
    marks = MAX_MARKS                # an accent needs a letter in front of it
    for ch in value[:limit * 8].translate(_BLANK):     # never walk through megabytes
        cat = unicodedata.category(ch)
        if cat[0] == "M":
            marks += 1
            if marks <= MAX_MARKS:
                out.append(ch)
            continue
        if cat[0] != "C":
            marks = 0 if cat[0] != "Z" else MAX_MARKS
        if cat[0] == "Z":            # every kind of space, and the line and paragraph separators
            out.append(" ")
        elif cat[0] != "C":          # Cc control, Cf format (bidi, zero width), Cs surrogate, Co private, Cn unassigned
            out.append(ch)
        elif ch in "\t\n\r":
            out.append(" ")
    return " ".join("".join(out).split())[:limit].rstrip()


def dial_number(value: Any) -> str | None:
    """The number to dial without spaces, dashes, dots and brackets, or None when it isn't one."""
    if not isinstance(value, str) or len(value) > 200:
        return None
    number = _DIAL_JUNK.sub("", value)
    return number if _DIAL.fullmatch(number) else None


def tones(value: Any) -> str | None:
    return value if isinstance(value, str) and _TONES.fullmatch(value) else None


def message_id(msg: dict) -> int | str | None:
    """The `id` of a command as its answer repeats it, or None when it isn't one: an integer of 64 bits, or at most
    MAX_ID characters that can be sent back (JSON can hold half a surrogate pair, UTF-8 can't)."""
    value = msg.get("id")
    if isinstance(value, int) and not isinstance(value, bool):
        return value if -1 << 63 <= value < 1 << 63 else None
    if isinstance(value, str) and len(value) <= MAX_ID and not any("\ud800" <= ch <= "\udfff" for ch in value):
        return value
    return None


def encode(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"


def decode(line: bytes) -> dict | None:
    """One command line, or None when it isn't a JSON object."""
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) else None
