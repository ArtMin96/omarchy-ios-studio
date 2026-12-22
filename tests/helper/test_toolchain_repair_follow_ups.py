"""Follow-ups of the xtool sign-in fix and the SDK version repair: an xtool that signs only part of the time is an
update that offers Repair (nothing is blocked), Toolchain › Updates lists and installs the same repair, a cached
"latest" older than the tested pin is never offered, and a rollback and a build repair the SDK's linker script.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from iosstudio.core import appdirs
from iosstudio.features.projects import build
from iosstudio.features.setup import channel, facts, installers, pins, sdk_version, steps, toolchain
from iosstudio.features.setup import runtime as rt
from iosstudio.features.updates import apply as upd_apply
from iosstudio.features.updates import model
from iosstudio.features.updates.commands import cmd_apply
from support import ROOT, isolated_env
from support.setup_upgrade import OLD_SERVER, git, setup_machine

SCRIPT = (Path(__file__).parents[1] / "fixtures/setup/xtool-ld64.lld").read_text()


def write_exe(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def add_linker(bundle: Path) -> Path:
    write_exe(bundle / sdk_version.LINKER, SCRIPT)
    settings = bundle / "Developer/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk/SDKSettings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"Version": "27.1"}))
    return bundle


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A machine at the tested commits whose xtool an earlier iOS Studio built without the sign-in server fix."""
    m = setup_machine(tmp_path / "m", monkeypatch)
    for k in ("STATE", "CACHE"):
        monkeypatch.setenv(f"XDG_{k}_HOME", str(tmp_path / k.lower()))
    monkeypatch.setattr(appdirs, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(appdirs, "SETTINGS_FILE", tmp_path / "config/settings.json")
    monkeypatch.setattr(facts, "SETUP_STATE", tmp_path / "state/setup.json")
    monkeypatch.setattr(model, "DEFAULT_XTOOL_SHA", m.x_new)
    git("fetch", "-q", f"file://{m.root / 'remotes/omarchy-apple-dev'}", m.ad_new, cwd=m.apple_dev)
    git("checkout", "-q", "--detach", m.ad_new, cwd=m.apple_dev)
    d = m.lib / f"xtool-{m.x_new}"
    write_exe(d / "xtool", (m.root / "xtool-template").read_text() + OLD_SERVER)
    (d / "libswiftCore.so").write_text("runtime")
    link = m.local_bin / "xtool"
    link.unlink()
    link.symlink_to(d / "xtool")
    os.utime(m.bundle / facts.ACTOOL_IN_SDK, (2**31, 2**31))            # the SDK's build tools are current
    return m


def xtool_of(status: dict) -> dict:
    return next(c for c in status["components"] if c["id"] == "xtool")


# ================================================================ an xtool that signs part of the time

def test_the_setup_row_offers_repair_without_blocking(machine):
    rows = steps.build_steps(steps.gather())[0]
    row = next(r for r in rows if r["id"] == "xtool")
    assert (row["state"], row["update"], row["action"]["label"], row["canAutoInstall"]) == ("broken", True, "Repair", True)
    s = steps.summarize(rows)
    assert s["updates"] == ["xtool"] and "xtool" not in s["broken"] and s["level"] == "info"
    assert next(i for i in toolchain.info()["items"] if i["id"] == "xtool")["status"] == "update"


def test_an_xtool_that_does_not_start_is_still_a_fault(machine):
    F = {**steps.gather(), "xtool_ver": (1, "", "")}
    row = next(r for r in steps.build_steps(F)[0] if r["id"] == "xtool")
    assert row["state"] == "broken" and not row["update"]


@pytest.mark.parametrize("ch", ["tested", "latest"])
def test_updates_lists_the_same_repair(machine, ch):
    st = model.status(ch)
    c = xtool_of(st)
    assert (c["state"], c["applicable"], c["installed"], c["target"]) == ("update", True, machine.x_new[:7], machine.x_new[:7])
    assert c["repairReason"] == model.XTOOL_REPAIR and st["count"] == 1


def test_applying_it_rebuilds_the_same_commit(machine, capsys, monkeypatch):
    monkeypatch.setattr(upd_apply, "phone_sessions", lambda: [])
    cmd_apply({"component": "xtool", "yes": True})
    d = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert d["ok"], d
    assert d["data"]["applied"] == ["xtool"] and d["data"]["rolledBack"] == []
    c = xtool_of(d["data"]["status"])
    assert (c["state"], c["repairReason"]) == ("current", None)
    assert not facts.installed_xtool_has_old_server()


# ================================================================ a cached "latest" older than the tested pin

def cached(**facts_by_id) -> dict:
    return {**model.empty_cache(), "components": [{"id": k.replace("_", "-"), **v} for k, v in facts_by_id.items()]}


def test_a_cached_latest_older_than_tested_is_not_offered(machine):
    cache = cached(pymobiledevice3={"latest": "11.49.0", "sha256": "0" * 64}, ipsw={"latest": "3.1.700", "sha256": "0" * 64},
                   rcodesign={"latest": "0.28.0", "sha256": "0" * 64},
                   apple_dev={"latest": "a" * 40, "commit": "a" * 40, "tag": "v0.4.8"},
                   xtool={"latest": "b" * 40, "commit": "b" * 40})
    tested = channel.tested_pins()
    by = {r.id: r for r in model.rows("latest", cache)}
    assert all(r.latest is None for r in by.values())
    assert (by["pymobiledevice3"].target, by["ipsw"].target, by["rcodesign"].target, by["apple-dev"].target) == (
        tested.pymd3_version, tested.ipsw_version, tested.rcodesign_version, tested.apple_dev_commit)
    assert by["ipsw"].pin["sha256"] == tested.ipsw_sha                  # the tested version keeps its own checksum


def test_a_newer_cached_latest_still_is(machine):
    cache = cached(pymobiledevice3={"latest": "99.0.0"}, ipsw={"latest": pins.IPSW_VERSION, "sha256": "0" * 64},
                   apple_dev={"latest": "a" * 40, "commit": "a" * 40, "tag": "v0.10.0"})
    by = {r.id: r for r in model.rows("latest", cache)}
    assert (by["pymobiledevice3"].target, by["apple-dev"].target) == ("99.0.0", "a" * 40)
    assert by["ipsw"].latest == pins.IPSW_VERSION


# ================================================================ the SDK's linker script

@pytest.fixture
def bundle(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config-home"))
    return add_linker(sdk_version.installed_bundle())


def test_an_sdk_repair_corrects_the_script_itself(bundle, tmp_path, monkeypatch, capsys):
    """A rollback calls run_sdk_repair and nothing after it (channel._AppleDevBackup.restore)."""
    write_exe(tmp_path / "install-toolchain.sh", "#!/bin/sh\n")
    monkeypatch.setattr(rt, "DRY", True)
    installers.run_sdk_repair(tmp_path, "sdk")
    assert sdk_version.state(bundle) == sdk_version.NEEDED
    monkeypatch.setattr(rt, "DRY", False)
    installers.run_sdk_repair(tmp_path, "sdk")
    assert sdk_version.state(bundle) == sdk_version.OK
    assert sdk_version.REPAIRED in capsys.readouterr().out


def test_the_repair_before_a_build_never_raises(monkeypatch):
    def broken():
        raise RuntimeError("anything")
    monkeypatch.setattr(sdk_version, "repair", broken)
    build.repair_sdk_version()


FAKE_XTOOL = """#!/bin/sh
case "$1" in dev) grep -q "SDK version: begin" "$LINKER" && echo "script repaired"; echo "Build complete! (0.1 secs)";; esac
"""


@pytest.mark.parametrize("writable", [True, False])
def test_a_build_repairs_the_script_first(tmp_path, writable):
    env = isolated_env(tmp_path)
    b = add_linker(Path(env["XDG_CONFIG_HOME"]) / "swiftpm/swift-sdks/darwin.artifactbundle")
    env |= {"IOS_STUDIO_XTOOL": str(write_exe(tmp_path / "xtool", FAKE_XTOOL)), "LINKER": str(b / sdk_version.LINKER)}
    env.pop("IOSSTUDIO_DEMO", None)
    proj = tmp_path / "App"
    proj.mkdir()
    (proj / "Package.swift").write_text('// swift-tools-version: 6.0\nlet package = Package(name: "App")\n')
    (proj / "xtool.yml").write_text("version: 1\nbundleID: com.example.app\nproduct: App\n")
    folder = (b / sdk_version.LINKER).parent
    folder.chmod(0o755 if writable else 0o555)
    try:
        r = subprocess.run([str(ROOT / "bin/iosstudio-helper"), "build", "compile", "--path", str(proj)], env=env,
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    finally:
        folder.chmod(0o755)
    assert json.loads(r.stdout.splitlines()[-1])["ok"], r.stdout
    assert ("script repaired" in r.stdout) is writable
