"""Since when the running calls are active, for a listener that has to start again in the middle of one.

`call-times.json` in the runtime folder (memory-backed, gone with the call): PipeWire's name on the bus, and its path and
start time for each call. No number, no name. PipeWire itself doesn't tell when a call was answered. Its paths count up
from 1 again, so a file only counts for the same PipeWire. One case can't be told apart: the call ended while no listener
ran, and another one took its path and was answered in that time. Its clock would show the first one's start."""
from __future__ import annotations

import json
import math
from pathlib import Path

from iosstudio.core import fileio

NAME = "call-times.json"


def load(folder: Path) -> dict[tuple[str, str], float]:
    data = fileio.load_json(folder / NAME, {})
    source, times = (data.get("source"), data.get("since")) if isinstance(data, dict) else (None, None)
    if not isinstance(source, str) or not isinstance(times, dict):
        return {}
    return {(source, path): float(since) for path, since in times.items() if isinstance(since, (int, float)) and math.isfinite(since)}


def save(folder: Path, source: str, times: dict[str, float]) -> None:
    if times:
        fileio.atomic_write(folder / NAME, json.dumps({"source": source, "since": times}), 0o600)
    else:
        clear(folder)


def clear(folder: Path) -> None:
    (folder / NAME).unlink(missing_ok=True)
