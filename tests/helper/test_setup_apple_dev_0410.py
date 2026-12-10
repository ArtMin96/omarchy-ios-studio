"""omarchy-apple-dev v0.4.10 (acc1ece): the pin moves; xtool, the SDK stamp, ipsw and rcodesign stay.

What changed for iOS Studio: the darwin-tools (actool, ibtool) and a macro server patch that `install-toolchain.sh
--repair` installs, so an SDK installed before them is marked for a quick repair; and survive_status's sign-in lines,
which now look in ~/.config/xtool/data and are still left out of the log (Setup's Apple ID row says how it stands).
"""
from __future__ import annotations

import json
import os
import shlex
import stat
import time
from pathlib import Path

from iosstudio.features.setup import facts, installers, pins
from support.setup_upgrade import ACTOOL, make_bundle

DASH = "—"
HOME = "/home/someone"
OAM_PATCH = "patches/OpenAppleMacros-backticked-state.patch"


def test_pins_follow_apple_dev_v0410():
    assert pins.APPLE_DEV_COMMIT == "acc1ece48ca05a67d2e185b0114cce2d060056f4"
    # install-toolchain.sh at acc1ece pins the same xtool, SDK stamp, ipsw and rcodesign as v0.4.8
    assert pins.DEFAULT_XTOOL_SHA == "7cc56c391a67652e86d164eddbbd62065a26599f"
    assert pins.DEFAULT_SDK_STAMP == "epoch=4,darwinTools=1.1.0,oam=1.4.1"
    assert pins.IPSW_VERSION == "3.1.743" and pins.RCODESIGN_VERSION == "0.29.0"


# ------------------------------------------------------------------ the macro server patch marks the SDK stale

def _checkout(tmp_path: Path) -> tuple[Path, Path]:
    ad, bundle = tmp_path / "ad", make_bundle(tmp_path / "sdk")
    for rel in ("tools/ibtool", OAM_PATCH, "patches/usbmuxd-usbipd-safe.patch"):
        (ad / rel).parent.mkdir(parents=True, exist_ok=True)
        (ad / rel).write_text("x")
    past = time.time() - 100
    for d, _, fs in os.walk(ad):
        for f in fs:
            os.utime(Path(d, f), (past, past))
    os.utime(bundle / ACTOOL, (past + 50, past + 50))
    return ad, bundle


def test_a_new_macro_server_patch_needs_the_sdk_repair(tmp_path):
    ad, bundle = _checkout(tmp_path)
    assert facts.darwin_tools_stale(ad, bundle) is False
    os.utime(ad / OAM_PATCH, None)                 # the update rewrote the patch install_oam applies
    assert facts.darwin_tools_stale(ad, bundle) is True


def test_other_patches_do_not(tmp_path):
    ad, bundle = _checkout(tmp_path)
    os.utime(ad / "patches/usbmuxd-usbipd-safe.patch", None)   # usbmuxd's, not installed by --repair
    assert facts.darwin_tools_stale(ad, bundle) is False


# ------------------------------------------------------------------ survive_status at acc1ece

SURVIVE_SIGNED_IN = ["-- Survive status --",
                     f"SDK: re-registered from {HOME}/.cache/xtool/darwin-iPhoneOS27.1.xtoolsdk",
                     f"pairing: intact at {HOME}/.pymobiledevice3",
                     f"auth: token file at {HOME}/.config/xtool/data/XTLAuthToken",
                     f"auth: {HOME}/.local/share/xtool is an older xtool's sign-in, not read by this one"]
SURVIVE_SIGNED_OUT = ["-- Survive status --",
                      f"SDK: re-registered from {HOME}/.cache/xtool/darwin-iPhoneOS27.1.xtoolsdk",
                      "pairing: no records yet (plug the iPhone once; nothing is lost here by a swap)",
                      f"auth: missing {DASH} run: {HOME}/.local/bin/xtool auth"]


def test_v0410_sign_in_lines_stay_out_of_the_log():
    for block in (SURVIVE_SIGNED_IN, SURVIVE_SIGNED_OUT):
        st: dict = {}
        assert [ln for ln in block if not installers.survive_noise(ln, st)] == block[:2]


def test_the_new_lines_outside_the_block_are_kept():
    st: dict = {}
    assert not installers.survive_noise(SURVIVE_SIGNED_IN[3], st)
    assert not installers.survive_noise(SURVIVE_SIGNED_IN[4], st)


def test_sdk_repair_log_through_the_script_boundary(tmp_path: Path, capsys):
    """run_sdk_repair runs a fake install-toolchain.sh that prints the tail of the real one at acc1ece."""
    script = tmp_path / "install-toolchain.sh"
    body = ["Building OpenAppleMacrosServer cb003a1763b08947dd37376ed8240cbfb4745c32 (first run: about 5 minutes)",
            *SURVIVE_SIGNED_IN]
    script.write_text("#!/bin/sh\n" + "".join(f"printf '%s\\n' {shlex.quote(ln)}\n" for ln in body), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    installers.run_sdk_repair(tmp_path, "sdk")
    logs = [e["text"] for e in map(json.loads, capsys.readouterr().out.splitlines()) if e.get("event") == "log"]
    assert logs == [body[0], *SURVIVE_SIGNED_IN[:2]]
