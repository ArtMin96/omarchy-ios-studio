"""Setup's repair of the SDK version apps record (setup/sdk_version.py): the block added to xtool's ld64.lld script,
when it is added, and what the linker then gets.

The script under test is the real one xtool 7cc56c3 writes (fixtures/setup/xtool-ld64.lld), run by /bin/sh with a
fake linker behind it. The last test links with the SDK installed on this computer, where there is one.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

from iosstudio.features.setup import facts, installers, sdk_version, steps
from iosstudio.features.setup import runtime as rt
from support import real_system
from support.macho_version import BuildVersion, build_version
from support.setup_upgrade import setup_machine

SCRIPT = (Path(__file__).parents[1] / "fixtures/setup/xtool-ld64.lld").read_text()
FAKE_LINKER = '#!/bin/sh\nfor a do printf "%s\\n" "$a"; done\n'
VERSIONS = {"iPhoneOS": "27.1", "iPhoneSimulator": "27.2", "MacOSX": "27.0"}


def _exe(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def add_linker(bundle: Path, versions: dict[str, str] = VERSIONS, script: str = SCRIPT) -> Path:
    _exe(bundle / sdk_version.LINKER, script)
    _exe(bundle / "toolset/bin/orig/ld64.lld", FAKE_LINKER)
    _exe(bundle / "toolset/bin/llvm-lib", FAKE_LINKER)
    for name, version in versions.items():
        settings = bundle / f"Developer/Platforms/{name}.platform/Developer/SDKs/{name}.sdk/SDKSettings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"Version": version, "CanonicalName": name.lower() + version}))
    return bundle


@pytest.fixture
def bundle(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "with space"))
    return add_linker(sdk_version.installed_bundle())


def link(bundle: Path, *args: str) -> list[str]:
    """What the real linker gets for these arguments."""
    r = subprocess.run([str(bundle / sdk_version.LINKER), *args], capture_output=True, text=True, timeout=20,
                       env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr
    return r.stdout.splitlines()


# ------------------------------------------------------------------ what the linker gets

@pytest.mark.parametrize("platform, sdk", [("ios", "27.1"), ("2", "27.1"), ("ios-simulator", "27.2"), ("7", "27.2"),
                                           ("macos", "27.0")])
def test_the_real_sdk_version_replaces_a_repeated_minimum(bundle, platform, sdk):
    assert sdk_version.repair()
    args = ["-dylib", "-platform_version", platform, "17.0.0", "17.0.0", "-o", "/tmp/My App", "a b.o", "", "$x `y` *"]
    # the linker takes the last -platform_version; every other argument arrives as it was
    assert link(bundle, *args) == [*args, "-platform_version", platform, "17.0.0", sdk]


@pytest.mark.parametrize("args", [
    ["-platform_version", "ios", "17.0.0", "27.1", "a.o"],             # clang knew the SDK
    ["-platform_version", "xros", "2.0", "2.0", "a.o"],                # a platform the bundle has no SDK for
    ["-platform_version", "ios", "17.0.0"],                            # cut short: the linker reports it
    ["--version"],
    [],
    ["-rpath", "@loader_path", "@missing-file", "a.o"],
])
def test_other_links_are_unchanged(bundle, args):
    sdk_version.repair()
    assert link(bundle, *args) == args


def test_a_minimum_equal_to_the_sdk_stays(bundle):
    sdk_version.repair()
    assert link(bundle, "-platform_version", "ios", "27.1", "27.1")[-4:] == ["-platform_version", "ios", "27.1", "27.1"]


def test_an_sdk_without_settings_leaves_its_links_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    b = add_linker(sdk_version.installed_bundle(), {"iPhoneOS": "27.1", "MacOSX": "27.0; rm -rf /"})
    assert sdk_version.sdk_versions(b) == {"iPhoneOS": "27.1"}          # nothing but a version gets into the script
    assert sdk_version.repair()
    sim = ["-platform_version", "ios-simulator", "17.0", "17.0"]
    assert link(b, *sim) == sim
    assert link(b, "-platform_version", "ios", "17.0", "17.0")[-1] == "27.1"


@pytest.mark.parametrize("separator", [" ", "\n"])
def test_a_response_file(bundle, tmp_path, separator):
    sdk_version.repair()
    words = ["-dylib", "/tmp/a dir/*.o", 'quo\\"te', "-platform_version", "ios", "17.0.0", "17.0.0", "-o", "out"]
    rsp = tmp_path / "response file.txt"
    rsp.write_text(separator.join(f'"{w}"' for w in words))             # no newline at the end, as clang writes it
    assert link(bundle, f"@{rsp}") == [f"@{rsp}", "-platform_version", "ios", "17.0.0", "27.1"]
    rsp.write_text(rsp.read_text().replace('"17.0.0"' + separator + '"-o"', '"26.0"' + separator + '"-o"'))
    assert link(bundle, f"@{rsp}") == [f"@{rsp}"]


@pytest.mark.parametrize("separator", [" ", "\n"])
@pytest.mark.parametrize("again, sdk", [((), "27.1"),
                                        (("-platform_version", "ios", "18.0", "18.0"), "27.1"),
                                        (("-platform_version", "ios", "17.0.0", "26.0"), None)])     # the user's own: the last one counts
def test_a_long_response_file(bundle, tmp_path, separator, again, sdk):
    sdk_version.repair()
    objects = [f"/tmp/build/a long folder/-platform_version/Objects-{i:06}.o" for i in range(30_000)]
    words = ["-dylib", "-platform_version", "ios", "17.0.0", "17.0.0", 'an \\"-platform_version\\" "', *objects, *again]
    rsp = tmp_path / "long.rsp"
    rsp.write_bytes(separator.join(f'"{w}"' for w in words).encode() + separator.encode() + b'"\xff.o"')
    took = []
    for _ in range(3):
        start = time.perf_counter()
        got = link(bundle, f"@{rsp}")
        took.append(time.perf_counter() - start)
    assert min(took) < 0.3                                             # reading every word took over 0.6 s
    minimum = again[2] if again else "17.0.0"
    assert got == [f"@{rsp}", *(("-platform_version", "ios", minimum, sdk) if sdk else ())]


def test_combining_objects_still_runs_the_librarian(bundle):
    args = ["-r", "-filelist", "f", "-dependency_info", "d", "-o", "o", "-platform_version", "ios", "17.0", "17.0"]
    before = link(bundle, *args)
    assert before[0] == "-static"
    sdk_version.repair()
    assert link(bundle, *args) == before


# ------------------------------------------------------------------ when it is repaired

def test_repair_is_done_once_and_replaces_the_file(bundle):
    script = bundle / sdk_version.LINKER
    script.chmod(0o775)
    before = script.stat()
    assert sdk_version.state(bundle) == sdk_version.NEEDED
    assert sdk_version.repair() is True
    after = script.stat()
    assert stat.S_IMODE(after.st_mode) == 0o775
    assert after.st_ino != before.st_ino                 # what makes SwiftBuild link again
    assert sdk_version.state(bundle) == sdk_version.OK and sdk_version.repair() is False
    assert script.stat().st_mtime_ns == after.st_mtime_ns
    assert sorted(p.name for p in script.parent.iterdir()) == ["ld64.lld", "llvm-lib", "orig"]


def test_a_new_sdk_version_and_a_rebuilt_sdk_need_it_again(bundle):
    sdk_version.repair()
    add_linker(bundle, {**VERSIONS, "iPhoneOS": "27.3"}, (bundle / sdk_version.LINKER).read_text())
    assert sdk_version.repair() is True
    text = (bundle / sdk_version.LINKER).read_text()
    assert text.count(sdk_version.BEGIN) == 1 and "version_sdk=27.3" in text and "27.1" not in text
    add_linker(bundle)                                   # xtool wrote its own script again
    assert sdk_version.state(bundle) == sdk_version.NEEDED


def test_a_script_with_our_previous_block_gets_the_new_one(bundle):
    script = bundle / sdk_version.LINKER
    _exe(script, (Path(__file__).parents[1] / "fixtures/setup/xtool-ld64-repaired-1.lld").read_text())
    assert sdk_version.state(bundle) == sdk_version.NEEDED and sdk_version.repair() is True
    assert script.read_text() == sdk_version._render(SCRIPT, VERSIONS)
    assert sdk_version.repair() is False


@pytest.mark.parametrize("script, state", [
    (SCRIPT.replace("set -eu", "set -e"), sdk_version.UNKNOWN),
    (SCRIPT.replace("exec ", "# rewrites -platform_version itself\nexec "), sdk_version.OK),
])
def test_a_script_we_do_not_know_is_left_alone(bundle, script, state):
    _exe(bundle / sdk_version.LINKER, script)
    assert sdk_version.state(bundle) == state and sdk_version.repair() is False
    assert (bundle / sdk_version.LINKER).read_text() == script


def test_a_linker_program_and_no_sdk(bundle, tmp_path):
    (bundle / sdk_version.LINKER).write_bytes(b"\x7fELF\xff\xfe" * 100)
    assert sdk_version.state(bundle) == sdk_version.UNKNOWN and sdk_version.repair() is False
    shutil.rmtree(bundle)
    assert sdk_version.state(bundle) == sdk_version.ABSENT and sdk_version.repair() is False
    assert not bundle.exists()


def test_demo_mode_changes_nothing(bundle, monkeypatch):
    monkeypatch.setenv("IOSSTUDIO_DEMO", "1")
    assert sdk_version.repair() is False and (bundle / sdk_version.LINKER).read_text() == SCRIPT


# ------------------------------------------------------------------ Setup

@pytest.fixture
def machine(tmp_path, monkeypatch):
    m = setup_machine(tmp_path / "m", monkeypatch)
    monkeypatch.setattr(facts, "SETUP_STATE", tmp_path / "state/setup.json")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(m.home / ".config"))
    add_linker(m.bundle)
    return m


def sdk_row(rows: list[dict]) -> dict:
    return next(r for r in rows if r["id"] == "sdk")


def test_setup_check_repairs_an_sdk_installed_before(machine):
    assert sdk_row(steps.check()["steps"])["state"] == "done"
    assert sdk_version.state(machine.bundle) == sdk_version.OK


def test_the_repair_follows_an_sdk_repair(machine, monkeypatch, capsys):
    def reinstall(ad, step_id):                          # install-toolchain.sh --repair copies the spare SDK in
        add_linker(machine.bundle)
        (machine.bundle / facts.ACTOOL_IN_SDK).touch()
    monkeypatch.setattr(installers, "run_sdk_repair", reinstall)
    assert installers.install({"step": "apple-dev", "yes": True}) == 0       # its follow-ups include the SDK
    assert "sdk" in json.loads(capsys.readouterr().out.splitlines()[-1])["data"]["installed"]
    assert sdk_version.state(machine.bundle) == sdk_version.OK


def test_a_dry_run_does_not_write(machine, monkeypatch):
    monkeypatch.setattr(rt, "DRY", True)
    steps.Ctx({})
    assert sdk_version.state(machine.bundle) == sdk_version.NEEDED


def test_the_row_when_the_script_could_not_be_written_or_is_unknown(machine, monkeypatch):
    monkeypatch.setattr(sdk_version, "repair", lambda: False)
    row = sdk_row(steps.check()["steps"])
    assert (row["state"], row["canAutoInstall"], row["time"]) == ("broken", True, "seconds")
    assert "older iOS design" in row["detail"] and "Xcode" not in row["detail"]
    _exe(machine.bundle / sdk_version.LINKER, "#!/bin/sh\nexec something-new\n")
    row = sdk_row(steps.check()["steps"])
    assert row["state"] == "done" and "left it alone" in row["detail"]


# ------------------------------------------------------------------ a real link

REAL = real_system.real_home() / ".config/swiftpm/swift-sdks/darwin.artifactbundle"
CLANG = Path(os.path.realpath("/usr/bin/swift")).parent / "clang"


@pytest.mark.slow
@pytest.mark.skipif(not ((REAL / "toolset/bin/orig/ld64.lld").is_file() and CLANG.is_file()),
                    reason="needs Swift and the iOS SDK installed")
def test_a_real_link_records_the_sdk(tmp_path, monkeypatch):
    """The installed SDK is only read: the bundle here has its own copy of the script and links to the rest."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    b = sdk_version.installed_bundle()
    _exe(b / sdk_version.LINKER, SCRIPT)
    (b / "toolset/bin/orig").symlink_to(REAL / "toolset/bin/orig")
    (b / "Developer").symlink_to(REAL / "Developer")
    (tmp_path / "a.c").write_text("int f(void) { return 1; }\n")
    out = tmp_path / "a.dylib"

    def clang_link() -> BuildVersion:
        subprocess.run([str(CLANG), "--target=arm64-apple-ios17.0", "-dynamiclib", "-nostdlib",
                        f"--sysroot={b / 'Developer/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk'}",
                        "-fuse-ld=lld", f"-B{(b / sdk_version.LINKER).parent}", "-o", str(out), str(tmp_path / "a.c")],
                       check=True, capture_output=True, timeout=60)
        return build_version(out)

    assert clang_link() == ("ios", "17.0", "17.0")                      # the bug: --sysroot alone
    assert sdk_version.repair()
    assert clang_link() == ("ios", "17.0", sdk_version.sdk_versions(b)["iPhoneOS"])
