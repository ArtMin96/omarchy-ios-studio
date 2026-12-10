"""The AUR build's identity and the package hand-over (follow-up to the marketplace review of PR #57), and the
reason Setup gives its password prompt.

The build runs as a throwaway DynamicUser in a transient systemd unit, never as the shared `nobody`; root copies
the packages it names into a new root-only folder and installs only those copies, refusing links and anything that
isn't a plain file. The real run_root() / i_root_bundle() and root-tasks.sh run against support/fake_root.py."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from iosstudio.core.output import HelperError
from iosstudio.features.setup import downloads, installers, pins
from iosstudio.features.setup import runtime as rt
from support import write_exe
from support.fake_root import PAYLOAD, PKGBUILD, SRCINFO, FakeRoot

REPO = Path(__file__).resolve().parents[2]
ROOT_TASKS = REPO / "helper/root/root-tasks.sh"
PKG = "swift-bin-1-1-any.pkg.tar"


@pytest.fixture
def root(tmp_path, monkeypatch):
    fake = FakeRoot(tmp_path, monkeypatch)
    monkeypatch.setattr(downloads, "AUR_DIR", fake.aur)
    monkeypatch.setattr(installers, "need_space", lambda *a: None)
    d = fake.aur / "swift-bin"
    d.mkdir(parents=True)
    (d / "PKGBUILD").write_text(PKGBUILD)
    (d / ".SRCINFO").write_text(SRCINFO)
    (d / ".ios-studio-ref").write_text(pins.AUR_COMMITS["swift-bin"] + "\n")
    return fake


def install_swift() -> None:
    ctx = SimpleNamespace(c={}, flags={}, F={"ignore": (0, "swift-bin", "")}, by_id={}, state=lambda s: "missing")
    installers.i_root_bundle(ctx, ["swift"], "swift", "Installing Swift")


def leftovers(root) -> list[str]:
    return [p.name for d in ("var-tmp", "var-lib", "var-lib/private") for p in (root.system / d).iterdir()
            if p.name != "private"]


# ------------------------------------------------------------------ who builds

def test_the_build_never_runs_as_nobody(root):
    install_swift()
    log = root.read("root.log").splitlines()
    assert not [line for line in log if line.startswith("runuser nobody")], "something ran as the shared nobody"
    [build] = [line for line in log if line.startswith("systemd-run ")]
    for prop in ("DynamicUser=yes", "NoNewPrivileges=yes", "KillMode=control-group", "PrivateTmp=yes"):
        assert f"-p {prop}" in build
    assert re.search(r"-p StateDirectory=ios-studio-aur-\S+", build)
    assert re.search(r"-p BindReadOnlyPaths=\S+/recipe:/run/ios-studio-aur-input", build)
    assert "--wait" in build and "--collect" in build
    assert root.installed == "GENUINE\n"


def test_the_root_script_has_no_nobody_build_left():
    text = ROOT_TASKS.read_text()
    assert "nobody" not in text
    assert not re.search(r"runuser[^\n]*makepkg", text)
    assert "DynamicUser=yes" in text


def test_root_checks_the_build_has_stopped_before_reading_its_output(root):
    install_swift()
    log = root.read("root.log")
    build_at = log.index("systemd-run ")
    assert log.index("systemctl is-active", build_at) < log.index("pacman -U", build_at)


# ------------------------------------------------------------------ where root reads the packages

def test_root_installs_copies_from_its_own_folder_not_the_build_users(root):
    install_swift()
    [line] = [x for x in root.read("root.log").splitlines() if x.startswith("pacman -U")]
    paths = line.split(" -- ", 1)[1].split()
    assert paths and all(re.fullmatch(re.escape(str(root.system / "var-tmp")) + r"/ios-studio-aur\.\w+/pkgs/" + PKG, p)
                         for p in paths), paths
    assert str(root.system / "var-lib") not in line
    assert leftovers(root) == [], "the work folder, the state folder and its link are removed"


def root_only_dir(path: Path) -> int:
    """root-tasks.sh's own root_only_dir() on `path` (the caller owns it here, standing in for root)."""
    fn = re.search(r"^root_only_dir\(\) \{\n.*?^\}\n", ROOT_TASKS.read_text(), re.S | re.M).group(0)
    return subprocess.run(["bash", "-c", fn + 'root_only_dir "$1"', "t", str(path)], timeout=10).returncode


def test_root_only_dir_refuses_folders_others_can_reach(tmp_path):
    good = tmp_path / "good"
    good.mkdir(mode=0o700)
    good.chmod(0o700)
    assert root_only_dir(good) == 0
    for mode in (0o755, 0o711, 0o770):
        bad = tmp_path / f"m{mode:o}"
        bad.mkdir()
        bad.chmod(mode)
        assert root_only_dir(bad) != 0, oct(mode)
    link = tmp_path / "link"
    link.symlink_to(good)
    assert root_only_dir(link) != 0, "a link to a private folder isn't one"
    assert root_only_dir(tmp_path / "missing") != 0


def test_root_checks_its_folders_are_private_before_using_them():
    script = ROOT_TASKS.read_text()
    assert 'mkdir -m 0700 -- "$pkgs"' in script and 'root_only_dir "$pkgs" ||' in script
    assert 'root_only_dir "$aur_work" ||' in script


def test_root_writes_the_users_download_only_into_its_own_folder():
    """Root's redirects in the AUR build all land in the root-only recipe folder, never in the build's."""
    body = re.search(r"^aur_build\(\) \{\n(.*?)^\}\n", ROOT_TASKS.read_text(), re.S | re.M).group(1)
    targets = re.findall(r'\s>"([^"]+)"', body)
    assert targets and all(t.startswith("$recipe/") for t in targets), targets


# ------------------------------------------------------------------ what the build user leaves behind

def plant(root, code: str) -> None:
    root.after_build(f"""
import os, pathlib
out = pathlib.Path(state, "out")
pkg = out / {PKG!r}
evil = pathlib.Path(system, "evil.pkg.tar")
evil.write_text({PAYLOAD!r} + "\\n")
{code}
""")


@pytest.mark.parametrize("code", [
    "pkg.unlink(); pkg.symlink_to(evil)",                    # a link to a file of the attacker's
    "pkg.unlink(); os.mkfifo(pkg)",                          # a pipe: would hang or feed pacman
    "pkg.unlink(); pkg.mkdir()",                             # a folder
    "pkg.unlink(); os.link(evil, pkg)",                      # a second name for a file someone else holds
], ids=["symlink", "fifo", "directory", "hardlink"])
def test_a_package_that_isnt_a_plain_file_is_refused(root, code):
    plant(root, code)
    with pytest.raises(HelperError) as e:
        install_swift()
    assert "something other than a plain file" in (e.value.detail or "")
    assert PAYLOAD not in root.installed and not root.installed
    assert "pacman -U" not in root.read("root.log")
    assert leftovers(root) == []


def test_a_linked_output_folder_is_refused(root):
    plant(root, "import shutil; shutil.rmtree(out); evil_dir = pathlib.Path(system, 'evil-out'); evil_dir.mkdir(); "
                f"(evil_dir / {PKG!r}).write_text({PAYLOAD!r}); out.symlink_to(evil_dir)")
    with pytest.raises(HelperError):
        install_swift()
    assert not root.installed


def test_only_the_packages_the_recipe_names_are_installed(root):
    plant(root, f"(out / 'swift-bin-debug-1-1-any.pkg.tar').write_text({PAYLOAD!r}); "
                f"(out / 'other-1-1-any.pkg.tar').write_text({PAYLOAD!r}); (out / 'notes.txt').write_text('x')")
    install_swift()
    assert root.installed == "GENUINE\n"


def test_a_build_that_names_no_expected_package_installs_nothing(root):
    plant(root, "pkg.rename(out / 'something-else-1-1-any.pkg.tar')")
    with pytest.raises(HelperError):
        install_swift()
    assert not root.installed


# ------------------------------------------------------------------ the password prompt's reason

def test_prompt_line_cuts_like_pkexec():
    assert rt.prompt_line(["/usr/bin/true"]) == "/usr/bin/true"
    long = ["/usr/bin/bash", "--noprofile", "--norc", "-c", "x" * 500, "ios-studio-root", "--udev-trigger"]
    line = rt.prompt_line(long)
    joined = " ".join(long)
    assert len(line) == 80 and line == f"{joined[:38]} ... {joined[-37:]}"
    assert rt.prompt_line([line]) == line          # a cut line is its own cut, so it can be sent in place of the program


@pytest.fixture
def omarchy_shell(root, tmp_path, monkeypatch):
    calls = tmp_path / "omarchy-shell.calls"
    shell = write_exe(tmp_path / "omarchy-shell",
                      f'#!/bin/bash\nprintf "%s\\0" "$@" >>"{calls}"\nprintf "\\036" >>"{calls}"\nexit "${{FAIL:-0}}"\n')
    monkeypatch.setattr(rt.shutil, "which", lambda name, *a, **k:
                        str(root.pkexec) if name == "pkexec" else str(shell) if name == "omarchy-shell" else None)
    return calls


def test_the_prompt_gets_a_reason_when_omarchy_offers_one(root, omarchy_shell):
    rt.run_root(["--udev-trigger"], "usbmuxd", "Configuring the USB service")
    [call] = [c for c in omarchy_shell.read_text().split("\x1e") if c]
    args = call.split("\0")[:-1]
    pkexec_argv = root.read("pkexec.argv").split("\0")
    assert args == ["-q", "omarchy.polkit", "expect", rt.prompt_line(pkexec_argv),
                    "iOS Studio Setup: Configuring the USB service"]
    assert args[3].startswith("/usr/bin/bash --noprofile --norc -c ") and args[3].endswith("ios-studio-root --udev-trigger")
    assert "\n" not in args[3], "the prompt's command line stays on one line"


def test_a_failing_reason_call_doesnt_stop_setup(root, omarchy_shell, monkeypatch):
    monkeypatch.setenv("FAIL", "1")
    rt.run_root(["--udev-trigger"], "usbmuxd", "Configuring the USB service")
    assert root.read("pkexec.argv")


def test_without_omarchy_shell_the_prompt_just_has_no_reason(root):
    rt.run_root(["--udev-trigger"], "usbmuxd", "Configuring the USB service")   # FakeRoot's which() finds no shell
    assert root.read("pkexec.argv")


def test_the_reason_is_set_right_before_pkexec():
    src = (REPO / "helper/iosstudio/features/setup/runtime.py").read_text()
    body = src[src.index("def run_root("):]
    assert body.index("polkit_reason(argv, label)") < body.index("run_stream(argv")
