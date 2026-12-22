"""The SDK version apps record, repaired in the SDK bundle's linker script.

iOS reads the SDK an app was built with from its executable (LC_BUILD_VERSION) and shows apps built with an SDK
older than 26 in the pre-iOS 26 design. swiftc hands clang the SDK as --sysroot, but clang takes the version for the
linker's -platform_version only from -isysroot or SDKROOT; without it it passes the deployment target twice, so every
app says it was built with, say, SDK 17.0 (xtool-org/xtool#351, joshuaswarren/omarchy-apple-dev#170; xtool 1.x has
no fix).

The bundle's `toolset/bin/ld64.lld` is a small shell script by xtool that starts the real linker, and every link goes
through it. repair() adds a marked block to it that puts the real version back when clang passed the same version twice.
The versions are read from the bundle's SDKSettings.json here, once, so a link costs one more loop over its arguments
(and a grep when they come in a file). Only the script xtool is known to write is changed. An SDK rebuild or repair writes xtool's
script again; it is then repaired again (steps.check, steps.Ctx, installers.run_sdk_repair, and projects/build.py
before a build).

Replacing the script is also what makes apps built before relink: SwiftBuild compares the linker file's inode and
mtime, so the next build redoes the link, and only the link.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path

from iosstudio.core import appdirs, fileio

LINKER = "toolset/bin/ld64.lld"
# The script as xtool writes it (SDKBuilder.swift), the same text in every version that has one, from
# e7b0c1d (2026-09-20) to our pinned 7cc56c3 and the fork's main.
KNOWN_SCRIPTS = {"2e59a7c5c3e371ee0e8f8409a14e4082289503be8ec1f9b55970b9c689bb9b06"}
MAX_SCRIPT = 64 * 1024
EXEC_LINE = 'exec "$bin_dir/orig/ld64.lld" "$@"'
BEGIN, END = "# iOS Studio SDK version: begin", "# iOS Studio SDK version: end"
# The linker's platform name and number -> the SDK in the bundle.
PLATFORMS = {("ios", 2): "iPhoneOS", ("ios-simulator", 7): "iPhoneSimulator", ("macos", 1): "MacOSX"}

ABSENT = "absent"      # no bundle, no linker script, or no SDK version to put in it
NEEDED = "needed"      # xtool's script (or our block with other versions): repair() fixes it
OK = "ok"              # repaired, or a newer xtool's script that sets the version itself
UNKNOWN = "unknown"    # a script we don't know: left alone
REPAIRED = "Corrected the SDK version that apps record (the SDK's linker script)"     # the installers' log line

BLOCK = """\
# clang passes the deployment target as the SDK version here, and iOS then shows the app in the old design. Pass the
# real version once more (the linker takes the last one). iOS Studio adds this block again if it's removed.
version_next=
version_platform=
version_minimum=
version_sdk=
response_file=
read_version() {
    for argument do
        case "$version_next:$argument" in
            :-platform_version | ':"-platform_version"') version_next=platform ;;
            :@*) if [ -f "${argument#@}" ]; then response_file="${argument#@}"; fi ;;
            :*) ;;
            platform:*) version_platform="$argument"; version_next=minimum ;;
            minimum:*) version_minimum="$argument"; version_next=sdk ;;
            sdk:*) version_sdk="$argument"; version_next= ;;
        esac
    done
}
read_version "$@"
# A command line too long for clang (about 64 KB) arrives as one @file: a single line of quoted arguments, often over
# 1 MB. grep picks out what is needed (the shell takes 0.2 s for 10,000 arguments); the second one is for other files.
if [ -z "$version_sdk" ] && [ -n "$response_file" ]; then
    version_words="$(LC_ALL=C /usr/bin/grep -ao '"-platform_version" "[^"]*" "[^"]*" "[^"]*"' "$response_file" ||
        LC_ALL=C /usr/bin/grep -aEA3 '(^|[" ])-platform_version([" ]|$)' "$response_file")" || version_words=
    set -f
    read_version $version_words
    set +f
    version_platform="${version_platform#\\"}"
    version_platform="${version_platform%\\"}"
    version_minimum="${version_minimum#\\"}"
    version_minimum="${version_minimum%\\"}"
    version_sdk="${version_sdk#\\"}"
    version_sdk="${version_sdk%\\"}"
fi
if [ -n "$version_sdk" ] && [ "$version_sdk" = "$version_minimum" ]; then
    case "$version_platform" in
@CASES@
        *) version_sdk= ;;
    esac
    if [ -n "$version_sdk" ]; then
        set -- "$@" -platform_version "$version_platform" "$version_minimum" "$version_sdk"
    fi
fi
"""


def installed_bundle() -> Path:
    """The SDK bundle SwiftPM uses with this environment, the only one that is repaired: a run with its own
    XDG_CONFIG_HOME (tests, demo) never reaches the user's."""
    return appdirs.config_home() / "swiftpm/swift-sdks/darwin.artifactbundle"


def sdk_versions(bundle: Path) -> dict[str, str]:
    """{"iPhoneOS": "27.1", …} from each SDK's SDKSettings.json; an SDK without a usable one is left out."""
    out = {}
    for name in PLATFORMS.values():
        settings = bundle / f"Developer/Platforms/{name}.platform/Developer/SDKs/{name}.sdk/SDKSettings.json"
        try:
            version = json.loads(settings.read_bytes())["Version"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(version, str) and re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,2}", version):   # it goes into a shell script
            out[name] = version
    return out


def _render(original: str, versions: dict[str, str]) -> str:
    cases = "\n".join(f"        {name}|{number}) version_sdk={versions[sdk]} ;;"
                      for (name, number), sdk in PLATFORMS.items() if sdk in versions)
    head, _, tail = original.rpartition(EXEC_LINE)
    return f"{head}{BEGIN}\n{BLOCK.replace('@CASES@', cases)}{END}\n\n{EXEC_LINE}{tail}"


def _plan(bundle: Path) -> tuple[str, str | None]:
    """(state, the repaired script when the state is NEEDED)."""
    try:
        with open(bundle / LINKER, "rb") as fh:
            text = fh.read(MAX_SCRIPT + 1).decode()
    except OSError:
        return ABSENT, None
    except UnicodeDecodeError:          # a linker program, no script
        return UNKNOWN, None
    before, _, block = text.partition(f"{BEGIN}\n")
    _, end, after = block.partition(f"{END}\n\n")
    original = before + after if end else text
    if hashlib.sha256(original.encode()).hexdigest() not in KNOWN_SCRIPTS:
        return (OK if BEGIN not in text and "-platform_version" in text else UNKNOWN), None
    versions = sdk_versions(bundle)
    if not versions:
        return ABSENT, None
    fixed = _render(original, versions)
    return (OK, None) if fixed == text else (NEEDED, fixed)


def state(bundle: Path) -> str:
    """ABSENT, NEEDED, OK or UNKNOWN. Reads the script and three small files."""
    return _plan(bundle)[0]


def repairable(bundle: Path) -> bool:
    """Is `bundle` the one repair() works on, and does it need it?"""
    return os.path.realpath(bundle) == os.path.realpath(installed_bundle()) and state(bundle) == NEEDED


def repair() -> bool:
    """Repair the installed SDK's linker script if it needs it (atomic, keeps the mode). True if it was changed. A
    script that can't be written stays as it is; the Setup row then says so. Demo mode runs the real `setup check`
    and must change nothing."""
    if os.environ.get("IOSSTUDIO_DEMO"):
        return False
    linker = installed_bundle() / LINKER
    fixed = _plan(installed_bundle())[1]
    if fixed is None:
        return False
    try:
        fileio.atomic_write(linker, fixed, mode=stat.S_IMODE(linker.stat().st_mode))
    except OSError:
        return False
    return True
