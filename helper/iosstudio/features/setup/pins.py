"""Pinned versions, checksums and the paths Setup reads and writes (one place)."""
from __future__ import annotations

import os
from pathlib import Path

from iosstudio.core.appdirs import HOME, LOCAL_BIN, REPO, STATE_DIR

# omarchy-apple-dev v0.4.10 (2026-12-09). Its install-toolchain.sh pins xtool 7cc56c3 (xtool main after 1.24.0,
# which already carries the Apple sign-in fix xtool-org/xtool#406 and the release-build fix #432, plus the
# fork's packaging fixes), the same SDK stamp, ipsw and rcodesign as v0.4.8, and newer darwin-tools (actool:
# tvOS .brandassets and Game Center flags; ibtool: iPad-only storyboards) and a macro server patch (@State on a
# backticked property, #210) that a quick SDK repair installs.
APPLE_DEV_REPO = "https://github.com/joshuaswarren/omarchy-apple-dev"
APPLE_DEV_COMMIT = "acc1ece48ca05a67d2e185b0114cce2d060056f4"
APPLE_DEV_TAG = "v0.4.10"      # its release: tells whether a cached "latest" is older (commits have no order)
# Where a fresh machine gets it: the same path as Omarchy PR #14255 (Install > Development > iOS).
APPLE_DEV_HOME = HOME / ".local/share/omarchy-apple-dev"

# Fallbacks when no checkout is present yet (the values at APPLE_DEV_COMMIT).
DEFAULT_XTOOL_REPO = "https://github.com/joshuaswarren/xtool"
DEFAULT_XTOOL_SHA = "7cc56c391a67652e86d164eddbbd62065a26599f"
DEFAULT_SDK_STAMP = "epoch=4,darwinTools=1.1.0,oam=1.4.1"

# An xtool binary that still contains the old GSA user agent lacks xtool-org/xtool#406: `xtool auth` gets
# HTTP 503 (#404). Every pin since omarchy-apple-dev v0.4.8 contains the fix; this check verifies the build.
XTOOL_OLD_UA = b"akd/1.0 CFNetwork/808.1.4"

# Upstream xtool fixes the pinned fork commit doesn't have yet, applied to its source before Setup builds it. Kept as
# backports rather than moving to xtool 1.26.0: 1.26.0 lacks the fork's 11 commits (embedding dynamic libraries,
# app extensions, the build server for editors, Swift runtime paths) and omarchy-apple-dev's SDK repair is tested
# with this xtool, while the three patches apply to 7cc56c3 unchanged. Each file is upstream's commit for
# Sources/ as `git diff` wrote it. (file, sha256, text its Sources/ have once they contain the fix): a pin that already
# has the text skips that patch, so a newer pin needs no change here. Read a new patch before adding it.
XTOOL_PATCH_DIR = REPO / "helper/patches/xtool"
XTOOL_PATCHES = (
    ("522-storage-permissions.patch",          # 8c65edf (1.25.1): the saved sign-in is readable by its owner only
     "dde61319f6738eb228239b2ea23534cf3263d4093225906959c8cbd3cc415560", "securedDirectories"),
    ("539-anisette-server.patch",              # b0b9e66 (1.26.0): default server ani.sidestore.io, XTL_OMNISETTE_URL
     "66d4410b6e8e76a89859e0f79c06a016ffb80cc864e1bf5907eca513dfe9f872", "XTL_OMNISETTE_URL"),
    ("540-grandslam-retry.patch",              # 6aa880a (1.26.0): retries Apple's sign-in service on HTTP 503
     "2e56d8d9826957fec82007bc9953493a8d80007403fc69962aa798679567ed64", "retryTransient"),
)
# An xtool binary with the old default sign-in helper server and no way to choose another lacks #539: signing stops
# whenever that server is down (xtool-org/xtool#525).
XTOOL_OLD_SERVER = b"mac-ani.jkcoxson.com"
XTOOL_SERVER_ENV = b"XTL_OMNISETTE_URL"

# AUR recipes, each pinned to a commit of its AUR git repo (never the AUR's HEAD). root-tasks.sh holds the same
# commits with the sha256 of every recipe file, and downloads and checks them itself; the PKGBUILD pins its sources
# with sha256sums. Before moving a pin, read every file at the new commit (git ls-remote
# https://aur.archlinux.org/<pkg>.git gives HEAD), then change both places.
SWIFT_AUR_COMMIT = "f78c5ec6f5be1052fa6ffd3bf78ee44b3fb607a0"       # swift-bin 6.4.2-2
UXPLAY_AUR_COMMIT = "f387a2cdc0e6f98507f4059f55ed440baf0ac771"      # uxplay 1:1.73.7-1 (Screen mirroring)
PYTHON312_AUR_COMMIT = "f7df439e17ebed7f3f853b2e7825a7958ee54c66"   # python312 3.12.16-2 (Debugger support)
AUR_COMMITS = {"swift-bin": SWIFT_AUR_COMMIT, "uxplay": UXPLAY_AUR_COMMIT, "python312": PYTHON312_AUR_COMMIT}
AUR_SNAPSHOT = "https://aur.archlinux.org/cgit/aur.git/snapshot/aur-{ref}.tar.gz"

PYMD3_VERSION = "11.82.0"

RCODESIGN_VERSION = "0.29.0"
RCODESIGN_SHA = {
    "aarch64": "4af92c87ddf52f5f2d1258a3b4e56c7dcb8f1b2468df744976c5f139e031961f",
    "x86_64": "dbe85cedd8ee4217b64e9a0e4c2aef92ab8bcaaa41f20bde99781ff02e600002",
}
IPSW_VERSION = "3.1.743"   # the same pin and checksums as install-toolchain.sh at APPLE_DEV_COMMIT
IPSW_SHA = {
    "aarch64": ("arm64", "c7976f40d648ede62bc2d8bb80b5e57ab6365d5ba531a917a3515466a753c21e"),
    "x86_64": ("x86_64", "56e9ba754781dfeaa3b84f733ad25e63ef8e2683214a321e06b31a0d85f95e4c"),
}

PACKAGES = ["usbmuxd", "zip", "base-devel", "git", "libimobiledevice", "openssl", "poppler", "libheif",
            "python", "curl", "ffmpeg"]
# GStreamer pieces UxPlay's mirror needs at run time: the H.264/H.265 parsers (bad) and hardware decode (va)
UXPLAY_RUNTIME = ["gst-plugins-bad", "gst-plugin-va"]

# Swift major.minor -> (Xcode we recommend, Xcode major that works, approx .xip bytes)
XCODE_FOR_SWIFT = {"6.4": ("27.1", "27", 2_027_369_056), "6.3": ("26", "26", 3_000_000_000)}
XIP_MIN_BYTES = 1_000_000_000

SDK_CACHE = HOME / ".cache/xtool"
APPLE_DEV_CACHE = HOME / ".cache/omarchy-apple-dev"
APPLE_DEV_LIB = HOME / ".local/lib/omarchy-apple-dev"
LEGACY_VENV = HOME / "pymobile3-venv"   # omarchy-apple-dev's venv path (its scripts expect it)
# Where Swift's download waits for the root step. Fixed under ~/.cache, not $XDG_CACHE_HOME: root-tasks.sh looks in
# ~/.cache/ios-studio/aur/ (it can't see the caller's environment through pkexec).
AUR_DIR = HOME / ".cache/ios-studio/aur"
SETUP_STATE = STATE_DIR / "setup.json"
OMARCHY_HOOK = HOME / ".config/omarchy/hooks/pre-refresh-pacman.d/ios-studio-hold-swift-bin"
DESKTOP_FILE = HOME / ".local/share/applications/ios-studio.desktop"
LAUNCHER = LOCAL_BIN / "ios-studio"
ROOT_SCRIPT = REPO / "helper/root/root-tasks.sh"
# The files that run as root. runtime.root_program() refuses any other content; a change to either file needs its
# new sha256 here (tests/helper/test_setup_root_security.py prints it).
ROOT_SHA256 = {
    "root-tasks.sh": "5b1e4a7e6ea9ee19bc864b77e9a15dc0b75e34b63220dd8e42525acb221667bb",
    "xcspec.py": "3a32266801101de44d2af1764a69c1ceb2f579ad9fabc7dc49ea497ce3101b4d",
}
AUR_BUILD_ROOT = Path("/var/lib")   # where root-tasks.sh's build unit keeps its StateDirectory
XCSPEC_PY = REPO / "helper/root/xcspec.py"
HOOK_SRC = REPO / "helper/root/hold-swift-bin-hook.sh"
DOWNLOADS = Path(os.environ.get("XDG_DOWNLOAD_DIR", HOME / "Downloads"))
XTOOL_CONFIG = HOME / ".config/xtool"
DOWNLOAD_PAGE = "https://developer.apple.com/download/all/?q=Xcode%20{v}"
DIRECT_XIP = "https://download.developer.apple.com/Developer_Tools/Xcode_{v}/Xcode_{v}.xip"
