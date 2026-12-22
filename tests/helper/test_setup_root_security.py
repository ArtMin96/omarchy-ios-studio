"""Setup's root work after the security review: the root script's arguments, where it runs from, its pinned AUR
recipes and what removing the toolchain undoes (helper/root/root-tasks.sh, setup/installers.py, runtime.py,
toolchain.py). The root script runs here only with --dry-run, which prints each command instead of running it;
test_setup_root_boundary.py runs it against a fake root."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from iosstudio.core.output import HelperError
from iosstudio.features.setup import downloads, facts, installers, pins, toolchain
from iosstudio.features.setup import runtime as rt

REPO = Path(__file__).resolve().parents[2]
ROOT_TASKS = REPO / "helper/root/root-tasks.sh"


def dry(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", rt.root_program(), "ios-studio-root", *args, "--dry-run"],
                          capture_output=True, text=True, timeout=30, env={**os.environ, **(env or {})})


def commands(out: str) -> list[str]:
    return [line[2:] for line in out.splitlines() if line.startswith("+ ")]


# ------------------------------------------------------------------ 1. --packages / --aur-build add up

@pytest.fixture
def bundle(tmp_path, monkeypatch):
    """i_root_bundle with the AUR, the disk, pacman and pkexec faked; returns the root-tasks.sh arguments."""
    fetched: list[tuple[str, str]] = []
    calls: list[list[str]] = []

    def fake_fetch(pkg, ref, step_id):
        fetched.append((pkg, ref))
        d = tmp_path / "aur" / pkg
        d.mkdir(parents=True, exist_ok=True)
        return d

    monkeypatch.setattr(rt, "DRY", False)
    monkeypatch.setattr(installers, "aur_fetch", fake_fetch)
    monkeypatch.setattr(installers, "need_space", lambda *a: None)
    monkeypatch.setattr(installers, "prefetch_swift_sources", lambda *a: None)
    monkeypatch.setattr(installers, "probe", lambda argv, **kw: (1, "", ""))   # gst pieces missing, avahi off
    monkeypatch.setattr(installers.shutil, "which", lambda name, *a, **k: None)
    monkeypatch.setattr(installers, "run_root", lambda args, sid, label: calls.append(list(args)))
    monkeypatch.setattr(facts, "SETUP_STATE", tmp_path / "setup.json")

    def run(ids: list[str], **ctx_over) -> list[str]:
        states = {"swift": "missing", "xcspec": "missing", "usbmuxd": "done", "debugger": "optional"}
        ctx = SimpleNamespace(c={"missing_pkgs": ["zip", "git"]}, flags={}, F={"ignore": (0, "", "")},
                              by_id={"debugger": {"pkg": "python312"}}, state=lambda s: states.get(s, "missing"))
        for k, v in ctx_over.items():
            setattr(ctx, k, v)
        installers.i_root_bundle(ctx, ids, ids[0], "Installing system pieces")
        assert len(calls) == 1
        return calls.pop()

    run.fetched = fetched
    return run


def test_install_everything_keeps_every_steps_packages_and_recipes(bundle):
    args = bundle(["packages", "swift", "uxplay", "debugger", "wireshark"])
    assert args.count("--aur-build") == 3 and args.count("--packages") == 3     # no merging in Python
    assert [args[i + 1] for i, a in enumerate(args) if a == "--aur-build"] == ["swift-bin", "uxplay", "python312"]
    r = dry(*args)
    assert r.returncode == 0, r.stdout + r.stderr
    cmds = commands(r.stdout)
    pkgs = next(c for c in cmds if c.startswith("pacman -S --needed --noconfirm -- "))
    assert pkgs.split(" -- ")[1].split() == ["zip", "git", "gst-plugins-bad", "gst-plugin-va", "wireshark-qt"]
    for pkg, commit in pins.AUR_COMMITS.items():
        assert f"download the {pkg} recipe at AUR commit {commit} and check each file's sha256" in cmds
    builds = [c for c in cmds if "makepkg" in c]
    assert len(builds) == 3 and all(c.startswith("systemd-run -p DynamicUser=yes -- ") and "--skippgpcheck" not in c
                                    for c in builds)
    assert "systemctl enable --now avahi-daemon.service" in cmds
    # The helper only reads Swift's recipe, to download Swift ahead; root fetches the recipes it builds.
    assert bundle.fetched == [("swift-bin", pins.SWIFT_AUR_COMMIT)]


def test_installers_no_longer_merge_package_flags():
    src = (REPO / "helper/iosstudio/features/setup/installers.py").read_text()
    assert 'args.index("--packages")' not in src


# ------------------------------------------------------------------ 4. no option injection

@pytest.mark.parametrize("words", ["zip --config=/tmp/evil.conf", "-x", "zip --dbpath /tmp", "--"])
def test_package_words_starting_with_a_dash_are_refused(words):
    r = dry("--packages", words)
    assert r.returncode == 2 and "bad" in r.stderr
    assert "pacman" not in r.stdout


def test_package_lists_follow_a_double_dash():
    r = dry("--packages", "zip")
    assert "pacman -S --needed --noconfirm -- zip" in commands(r.stdout)


@pytest.mark.parametrize("name", ["/home/me/.cache/ios-studio/aur/swift-bin", "yay", "../swift-bin", "", "swift-bin x"])
def test_aur_build_takes_only_a_pinned_recipes_name(name):
    r = dry("--aur-build", name)
    assert r.returncode == 2 and "no pinned AUR recipe" in r.stderr
    assert "pacman" not in r.stdout


@pytest.mark.parametrize("flag", ["--deps", "--xcspec-source"])
def test_flags_that_took_the_callers_input_are_gone(flag):
    assert dry(flag, "cmake").returncode == 2


# ------------------------------------------------------------------ 2. xcspec.py is never a caller-given path

def test_xcspec_takes_no_path():
    r = dry("--xcspec", "/tmp/evil.py")
    assert r.returncode == 2 and "unknown argument '/tmp/evil.py'" in r.stderr


def test_the_script_runs_the_xcspec_it_was_given_and_opens_nothing_next_to_itself():
    r = dry("--xcspec")
    assert r.returncode == 0, r.stderr
    assert any(c.startswith("/usr/bin/python3 -I -c <xcspec.py> apply ") for c in commands(r.stdout))
    code = [line for line in ROOT_TASKS.read_text().splitlines() if not line.lstrip().startswith("#")]
    assert not [line for line in code if re.search(r"\"\$0\"|BASH_SOURCE|xcspec_py|/xcspec\.py", line)]


def test_xcspec_without_its_source_is_refused():
    r = subprocess.run(["bash", str(ROOT_TASKS), "--xcspec", "--dry-run"], capture_output=True, text=True, timeout=30,
                       env={k: v for k, v in os.environ.items() if k != "XCSPEC_SOURCE"})
    assert r.returncode == 2 and "wasn't passed in" in r.stderr


def test_install_passes_xcspec_as_a_bare_flag(bundle):
    args = bundle(["xcspec"])
    assert args == ["--xcspec"]


# ------------------------------------------------------------------ 3. the program pkexec runs

@pytest.mark.parametrize("name", ["root-tasks.sh", "xcspec.py"])
def test_the_root_files_match_their_pins(name):
    got = hashlib.sha256((REPO / "helper/root" / name).read_bytes()).hexdigest()
    assert pins.ROOT_SHA256[name] == got, f"{name} changed: set pins.ROOT_SHA256[{name!r}] = {got!r}"
    assert set(pins.ROOT_SHA256) == {"root-tasks.sh", "xcspec.py"}


def test_the_root_program_is_valid_bash_that_fits_in_one_argument():
    program = rt.root_program()
    assert subprocess.run(["bash", "-n", "-c", program], timeout=30).returncode == 0
    assert len(program.encode()) < 100_000                  # Linux caps one argument at 128 KiB
    # xcspec.py arrives byte for byte.
    out = subprocess.run(["bash", "-c", program.split("\n#!/usr/bin/env bash\n")[0] + '\nprintf %s "$XCSPEC_SOURCE"'],
                         capture_output=True, timeout=30, check=True).stdout
    assert out == (REPO / "helper/root/xcspec.py").read_bytes()


def test_run_root_passes_pkexec_the_text_and_no_path_of_ours(monkeypatch):
    ran: list[list[str]] = []
    monkeypatch.setattr(rt, "DRY", False)
    monkeypatch.delenv("IOSSTUDIO_NO_ROOT")                  # nothing is started: run_stream only records
    monkeypatch.setattr(rt.shutil, "which", lambda name, *a, **k: "/usr/bin/pkexec" if name == "pkexec" else None)
    monkeypatch.setattr(rt, "run_stream", lambda argv, *a, **kw: ran.append(argv) or 0)
    rt.run_root(["--avahi"], "uxplay", "Installing UxPlay")
    assert ran == [["pkexec", "/usr/bin/bash", "--noprofile", "--norc", "-c", rt.root_program(),
                    "ios-studio-root", "--avahi"]]


def test_a_missing_root_file_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "ROOT_SCRIPT", tmp_path / "root-tasks.sh")
    with pytest.raises(HelperError) as e:
        rt.root_program()
    assert e.value.code == "untrusted-root-script" and e.value.fix["page"] == "setup"


# ------------------------------------------------------------------ 5. pinned AUR recipes

def root_recipes() -> dict[str, tuple[str, list[str]]]:
    """aur_recipe() of root-tasks.sh: name -> (commit, files whose sha256 it checks)."""
    body = ROOT_TASKS.read_text().split("aur_recipe() {", 1)[1].split("\n}\n", 1)[0]
    return {name: (re.search(r"commit=([0-9a-f]{40})", block).group(1),
                   re.findall(r"[0-9a-f]{64}  ([\w.]+)", block))
            for name, block in re.findall(r"^    ([\w-]+)\)\n(.*?);;", body, re.S | re.M)}


def test_the_root_script_pins_the_same_commits_and_every_recipe_file():
    recipes = root_recipes()
    assert {name: commit for name, (commit, _) in recipes.items()} == pins.AUR_COMMITS
    for name, (_, files) in recipes.items():
        assert {"PKGBUILD", ".SRCINFO"} <= set(files), name
    assert "uxplay.desktop" in recipes["uxplay"][1]          # a local file of that PKGBUILD


def test_every_aur_recipe_is_pinned():
    assert set(pins.AUR_COMMITS) == {"swift-bin", "uxplay", "python312"}
    for c in pins.AUR_COMMITS.values():
        assert re.fullmatch(r"[0-9a-f]{40}", c)
    assert not hasattr(pins, "AUR_SNAPSHOT_HEAD")
    assert "--skippgpcheck" not in ROOT_TASKS.read_text().split("No --skippgpcheck")[1]


def test_aur_fetch_needs_a_pinned_commit(monkeypatch, capsys):
    with pytest.raises(HelperError):
        downloads.aur_fetch("uxplay", None, "uxplay")
    monkeypatch.setattr(rt, "DRY", True)
    downloads.aur_fetch("uxplay", pins.UXPLAY_AUR_COMMIT, "uxplay")
    assert f"snapshot/aur-{pins.UXPLAY_AUR_COMMIT}.tar.gz" in capsys.readouterr().out


def test_aur_fetch_unpacks_the_pinned_snapshot(tmp_path, monkeypatch):
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (("PKGBUILD", b"pkgname=uxplay\n"), (".SRCINFO", b"pkgbase = uxplay\n")):
            info = tarfile.TarInfo(f"aur-{pins.UXPLAY_AUR_COMMIT}/{name}")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    snap = tmp_path / "snap.tar.gz"
    snap.write_bytes(buf.getvalue())
    monkeypatch.setattr(downloads, "AUR_DIR", tmp_path / "aur")
    urls = []
    real_download = downloads.download
    monkeypatch.setattr(downloads, "download", lambda url, dest, *a, **k: urls.append(url) or real_download(snap.as_uri(), dest, *a, **k))
    d = downloads.aur_fetch("uxplay", pins.UXPLAY_AUR_COMMIT, "uxplay")
    assert (d / "PKGBUILD").read_text() == "pkgname=uxplay\n"
    assert (d / ".ios-studio-ref").read_text().strip() == pins.UXPLAY_AUR_COMMIT
    assert pins.UXPLAY_AUR_COMMIT in urls[0]
    downloads.aur_fetch("uxplay", pins.UXPLAY_AUR_COMMIT, "uxplay")    # the same pin: no second download
    assert len(urls) == 1


def test_debugger_for_an_unpinned_python_is_refused(bundle):
    with pytest.raises(HelperError) as e:
        bundle(["debugger"], by_id={"debugger": {"pkg": "python399"}})
    assert e.value.code == "unsupported" and "python399" in e.value.message
    assert bundle.fetched == []


# ------------------------------------------------------------------ 6. uninstall undoes what Setup changed

def test_uxplay_remembers_that_setup_turned_avahi_on(bundle, tmp_path):
    args = bundle(["uxplay"])
    assert "--avahi" in args
    assert json.loads((tmp_path / "setup.json").read_text())["avahiEnabledBySetup"] is True


def test_avahi_that_was_already_on_is_not_claimed(bundle, tmp_path, monkeypatch):
    monkeypatch.setattr(installers, "probe", lambda argv, **kw: (0 if "is-enabled" in argv else 1, "", ""))
    bundle(["uxplay"])
    assert "avahiEnabledBySetup" not in facts.load_state()


@pytest.fixture
def remove_all(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(facts, "SETUP_STATE", tmp_path / "setup.json")
    monkeypatch.setattr(toolchain, "run_root", lambda args, sid, label: calls.append(list(args)))
    monkeypatch.setattr(toolchain, "run_stream", lambda *a, **k: 0)
    monkeypatch.setattr(toolchain, "do_rmtree", lambda *a, **k: 0)
    monkeypatch.setattr(toolchain, "do_unlink", lambda *a, **k: None)
    monkeypatch.setattr(toolchain.appdirs, "sdk_bundles", lambda: [])

    def run(state: dict, dry_run: bool = False) -> list[str]:
        facts.fileio.save_json(tmp_path / "setup.json", state)
        monkeypatch.setattr(rt, "DRY", dry_run)
        toolchain.remove_all({"yes": True, "dry_run": dry_run})
        return calls.pop()
    return run


def test_remove_all_closes_the_firewall_and_turns_off_avahi_only_if_setup_turned_it_on(remove_all, tmp_path):
    args = remove_all({"avahiEnabledBySetup": True})
    assert "--remove-ufw-uxplay" in args and "--disable-avahi" in args
    assert facts.load_state().get("avahiEnabledBySetup") is None    # forgotten once undone
    args = remove_all({})
    assert "--remove-ufw-uxplay" in args and "--disable-avahi" not in args


def test_remove_all_args_are_accepted_by_the_root_script(remove_all):
    args = remove_all({"avahiEnabledBySetup": True}, dry_run=True)
    r = dry(*args)
    assert r.returncode == 0, r.stderr
    cmds = commands(r.stdout)
    assert "systemctl disable --now avahi-daemon.service" in cmds
    deletes = [c for c in cmds if c.startswith("ufw delete allow from ")]
    assert len(deletes) == 9 and all(" comment iOS Studio " in c for c in deletes)
    # The exact rules --ufw-uxplay adds, comments included, so ufw deletes only ours.
    text = ROOT_TASKS.read_text()
    added = re.findall(r"run ufw allow (.+)$", text, re.M)
    removed = [x.removesuffix(" || true") for x in re.findall(r"run ufw delete allow (.+)$", text, re.M)]
    assert added and removed == added


def test_hold_and_unhold_keep_only_the_newest_three_backups(tmp_path):
    conf = tmp_path / "pacman.conf"
    conf.write_text("[options]\nHoldPkg = pacman glibc\n")
    old = [tmp_path / f"pacman.conf.bak-ios-studio-2026010{i}-120000" for i in range(1, 5)]
    for p in old:
        p.write_text("old\n")
    r = dry("--hold-swift", env={"IOSSTUDIO_TEST_PACMAN_CONF": str(conf)})
    assert r.returncode == 0, r.stderr
    cmds = commands(r.stdout)
    assert any(c.startswith(f"cp -a {conf} {conf}.bak-ios-studio-") for c in cmds)
    removed = [c.split(" -- ", 1)[1] for c in cmds if c.startswith("rm -f -- ")]
    assert removed == [str(old[0]), str(old[1])]          # 4 old + the new one: the 2 oldest go


def test_a_real_run_ignores_the_test_pacman_conf():
    text = ROOT_TASKS.read_text()
    assert '[[ "$dry" == 1 && -n "${IOSSTUDIO_TEST_PACMAN_CONF:-}" ]]' in text


# ------------------------------------------------------------------ 7. one AUR folder for the helper and the root script

def test_aur_dir_is_home_cache_whatever_xdg_cache_home_says(tmp_path):
    code = "from iosstudio.features.setup import pins; from pathlib import Path; print(pins.AUR_DIR)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, check=True,
                         env={**os.environ, "XDG_CACHE_HOME": str(tmp_path / "xdg-cache"),
                              "PYTHONPATH": str(REPO / "helper")}).stdout.strip()
    assert out == str(Path.home() / ".cache/ios-studio/aur")
    assert 'cache="$home_real/.cache/ios-studio/aur/$pkg"' in ROOT_TASKS.read_text()
