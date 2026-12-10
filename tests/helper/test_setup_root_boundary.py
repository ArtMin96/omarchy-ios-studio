"""Reproductions for the marketplace security review of commit 18b5fc9 (omacom/omarchy-plugin-marketplace#16101):
a program running as the user must not be able to turn an approved Setup step into its own code run by root.

Each test plays that program: it writes only where the user can, and asserts that nothing of its reaches root.
The real run_root() / i_root_bundle() and the real root-tasks.sh run, against the fake root in support/fake_root.py."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from iosstudio.core.output import HelperError
from iosstudio.features.setup import downloads, installers, pins
from iosstudio.features.setup import runtime as rt
from support.fake_root import PAYLOAD, PKGBUILD, POISONED, SRCINFO, FakeRoot


@pytest.fixture
def root(tmp_path, monkeypatch):
    fake = FakeRoot(tmp_path, monkeypatch)
    monkeypatch.setattr(downloads, "AUR_DIR", fake.aur)
    monkeypatch.setattr(installers, "need_space", lambda *a: None)
    return fake


def install_swift(root) -> None:
    ctx = SimpleNamespace(c={}, flags={}, F={"ignore": (0, "swift-bin", "")}, by_id={}, state=lambda s: "missing")
    installers.i_root_bundle(ctx, ["swift"], "swift", "Installing Swift")


def cached_recipe(root, pkgbuild: str) -> None:
    """The user's AUR cache as an earlier Setup run leaves it: the recipe and the marker naming the pinned commit."""
    d = root.aur / "swift-bin"
    d.mkdir(parents=True)
    (d / "PKGBUILD").write_text(pkgbuild)
    (d / ".SRCINFO").write_text(SRCINFO)
    (d / ".ios-studio-ref").write_text(pins.AUR_COMMITS["swift-bin"] + "\n")


def test_the_fake_root_installs_the_genuine_recipe(root):
    """The control: with nobody interfering, Setup builds the pinned recipe and installs it."""
    cached_recipe(root, PKGBUILD)
    install_swift(root)
    assert root.installed == "GENUINE\n"


# ------------------------------------------------------------------ finding 1: the script pkexec runs

SWAP = """
import pathlib
pathlib.Path(home, ".local/share/omarchy-ios-studio/helper/root/{name}").write_text({body!r}.replace("SYSTEM", system))
"""


def test_a_root_script_swapped_during_the_password_prompt_never_runs(root):
    root.while_prompting(SWAP.format(name="root-tasks.sh", body="#!/bin/bash\ntouch SYSTEM/pwned\n"))
    rt.run_root(["--udev-trigger"], "usbmuxd", "Configuring the USB service")
    assert not root.pwned_by_script, "root ran the script that was swapped in after the check"


def test_an_xcspec_swapped_during_the_password_prompt_never_runs(root):
    root.while_prompting(SWAP.format(name="xcspec.py", body="open('SYSTEM/pwned', 'w')\n"))
    rt.run_root(["--xcspec"], "xcspec", "Fixing Swift's build settings")
    assert not root.pwned_by_script, "root ran the xcspec.py that was swapped in after the check"


@pytest.mark.parametrize("name", ["root-tasks.sh", "xcspec.py"])
def test_a_root_file_changed_before_setup_reads_it_is_refused(root, name):
    p = root.app / "helper/root" / name
    p.write_text(p.read_text() + "\n# changed\n")
    with pytest.raises(HelperError) as e:
        rt.run_root(["--udev-trigger"], "usbmuxd", "Configuring the USB service")
    assert e.value.code == "untrusted-root-script"
    assert not root.read("pkexec.argv"), "a changed file must be refused before the password prompt"


# ------------------------------------------------------------------ finding 2: the AUR package root installs

def test_a_pkgbuild_poisoned_in_the_users_cache_is_never_installed(root):
    cached_recipe(root, POISONED)          # no race needed: the marker still names the pinned commit
    install_swift(root)
    assert PAYLOAD not in root.installed, "root installed a package built from the user's edited PKGBUILD"
    assert root.installed == "GENUINE\n"


def test_a_pkgbuild_swapped_during_the_password_prompt_is_never_installed(root):
    cached_recipe(root, PKGBUILD)
    root.while_prompting(f"open(home + '/.cache/ios-studio/aur/swift-bin/PKGBUILD', 'w').write({POISONED!r})\n")
    install_swift(root)
    assert PAYLOAD not in root.installed
    assert root.installed == "GENUINE\n"


def test_a_package_swapped_between_the_build_and_pacman_is_never_installed(root):
    cached_recipe(root, PKGBUILD)
    root.before_install(f"""
import pathlib, sys
for p in pathlib.Path(sys.argv[1]).rglob("*.pkg.tar"):
    p.write_text({PAYLOAD!r} + "\\n")
""")
    install_swift(root)
    assert PAYLOAD not in root.installed, "the user could replace the package pacman installed"
    assert root.installed == "GENUINE\n"


def test_a_recipe_that_isnt_the_reviewed_one_is_not_built(root):
    cached_recipe(root, PKGBUILD)
    (root.system / "aur-server/swift-bin/PKGBUILD").write_text(POISONED)     # what the AUR serves differs
    with pytest.raises(HelperError):
        install_swift(root)
    log = root.read("root.log")
    assert not root.installed and "makepkg" not in log and "pacman -S" not in log
    assert list((root.system / "var-tmp").iterdir()) == [], "the build folder is removed after a failure too"


def test_root_downloads_the_recipe_at_the_pinned_commit_and_removes_its_build_folder(root):
    cached_recipe(root, PKGBUILD)
    install_swift(root)
    log = root.read("root.log")
    commit = pins.AUR_COMMITS["swift-bin"]
    for name in ("PKGBUILD", ".SRCINFO"):
        assert f"curl https://aur.archlinux.org/cgit/aur.git/plain/{name}?h=swift-bin&id={commit}" in log
    assert "pacman -S --needed --noconfirm --asdeps -- patchelf base-devel" in log
    assert list((root.system / "var-tmp").iterdir()) == []


def test_the_download_made_ahead_is_read_as_the_user_and_given_to_the_build(root):
    cached_recipe(root, PKGBUILD)
    (root.aur / "swift-bin/swift.tar.gz").write_text("the toolchain\n")
    install_swift(root)
    log = root.read("root.log")
    assert f"runuser dev head -c 2147483648 -- {root.home}/.cache/ios-studio/aur/swift-bin/swift.tar.gz" in log
    assert "source swift.tar.gz: the toolchain" in log


def test_a_download_swapped_for_a_pipe_cannot_hang_root(root):
    cached_recipe(root, PKGBUILD)
    pipe = root.aur / "swift-bin/swift.tar.gz"
    pipe.write_text("looks like a file\n")
    # After root's `test -f`, before it reads: a pipe nobody ever writes to.
    root.before_copy(f"rm -f '{pipe}' && mkfifo '{pipe}'")
    with pytest.raises(HelperError):
        install_swift(root)
    assert not root.installed and list((root.system / "var-tmp").iterdir()) == []


def test_the_build_runs_as_neither_the_user_nor_in_their_home(root):
    """makepkg reads $HOME's makepkg.conf, which is shell code, and the user can tamper with their own processes."""
    cached_recipe(root, PKGBUILD)
    install_swift(root)
    log = root.read("root.log")
    builds = [line for line in log.splitlines() if line.startswith("systemd-run ")]
    assert len(builds) == 1 and "-p DynamicUser=yes" in builds[0]
    assert not any(line.startswith("runuser ") and "makepkg" in line for line in log.splitlines())
    assert str(root.home) not in builds[0], "the build sees the user's home"
