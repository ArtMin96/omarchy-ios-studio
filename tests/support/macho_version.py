"""The LC_BUILD_VERSION of a Mach-O 64 file, as iOS reads it: which platform, minimum iOS and SDK it says."""
from __future__ import annotations

import struct
from pathlib import Path
from typing import NamedTuple

MH_MAGIC_64, FAT_MAGIC = 0xFEEDFACF, 0xCAFEBABE
LC_BUILD_VERSION = 0x32
PLATFORMS = {1: "macos", 2: "ios", 7: "ios-simulator"}


class BuildVersion(NamedTuple):
    platform: str
    minos: str
    sdk: str


def _version(packed: int) -> str:
    major, minor, patch = packed >> 16, packed >> 8 & 0xFF, packed & 0xFF
    return f"{major}.{minor}" + (f".{patch}" if patch else "")


def build_version(path: Path) -> BuildVersion:
    """The first slice's version of a thin or fat file; ValueError when there is none."""
    data = path.read_bytes()
    base = 0
    if struct.unpack_from(">I", data)[0] == FAT_MAGIC:
        base = struct.unpack_from(">I", data, 8 + 8)[0]          # fat_arch[0].offset
    magic, _cpu, _sub, _type, ncmds = struct.unpack_from("<5I", data, base)
    if magic != MH_MAGIC_64:
        raise ValueError(f"{path} is not a 64-bit Mach-O file")
    at = base + 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, at)
        if cmd == LC_BUILD_VERSION:
            platform, minos, sdk = struct.unpack_from("<III", data, at + 8)
            return BuildVersion(PLATFORMS.get(platform, str(platform)), _version(minos), _version(sdk))
        at += size
    raise ValueError(f"{path} has no LC_BUILD_VERSION")
