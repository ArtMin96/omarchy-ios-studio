"""Hyprland edits roll back whenever Hyprland doesn't clearly accept them (helper/iosstudio/features/appconfig.py,
`_replace`): a failed reload, a `configerrors` that fails, times out or can't be read, and new errors all put the
exact old bytes back and reload again; errors that were there before don't count. Backups are unique and capped,
a crash mid-write leaves the file alone, and without a running Hyprland the change is checked first with
`Hyprland --verify-config` on a temp copy. Runs against a fake `hyprctl` / `Hyprland` on PATH.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import support
from iosstudio.core import fileio
from iosstudio.core.output import HelperError
from iosstudio.features import appconfig as ac

# Flag files in $FAKE_HYPR steer it: reload-fails, slow (configerrors hangs after a reload), garbled (configerrors
# answers like a hyprctl that can't reach Hyprland, exit 0), reject (our block is an error), preexisting (an old
# error naming the file's last line, so it moves when our block is added).
FAKE_HYPRCTL = r"""#!/bin/sh
d="$FAKE_HYPR"
echo "$*" >> "$d/calls"
case "$1" in
  reload)
    if [ -f "$d/reload-fails" ]; then echo "error reloading" >&2; exit 3; fi
    : > "$d/errors"
    if [ -f "$d/preexisting" ]; then
      echo "Config error in file $d/hyprland.lua at line $(wc -l < "$d/hyprland.lua"): $(cat "$d/preexisting")" >> "$d/errors"
    fi
    if [ -f "$d/reject" ] && grep -q "ios-studio:" "$d/hyprland.lua"; then
      echo "Config error in file $d/hyprland.lua at line 99: bad window rule" >> "$d/errors"
    fi
    touch "$d/reloaded"
    echo ok ;;
  configerrors)
    if [ -f "$d/slow" ] && [ -f "$d/reloaded" ]; then sleep 5; fi
    if [ -f "$d/garbled" ] && [ -f "$d/reloaded" ]; then echo "Couldn't connect to /run/hypr/x/.socket.sock. (4)"; exit 0; fi
    cat "$d/errors" 2>/dev/null || true ;;
esac
"""

# `Hyprland --verify-config -c FILE`: "config ok", or an error when the copied folder holds our block and $d/reject.
FAKE_VERIFY = r"""#!/bin/sh
d="$FAKE_HYPR"
echo "$*" >> "$d/verify-calls"
cfg="$3"
printf '\n======== Config parsing result:\n\n'
if [ -f "$d/reject" ] && grep -qs "ios-studio:" "$(dirname "$cfg")"/*.lua; then
  echo "$(dirname "$cfg")/helpers.lua:404: hl.window_rule: unknown field 'bogus'"; exit 1
fi
echo "config ok"
"""

ORIGINAL = b"-- mine\r\no.broken_but_kept()\n-- \xc3\xa9t\xc3\xa9, no newline at the end"


@pytest.fixture
def hypr(tmp_path, monkeypatch):
    """Temp Hyprland files, backups and HOME; fake hyprctl and Hyprland first on PATH; a running session."""
    h = tmp_path / "hypr"
    h.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    support.write_exe(bin_dir / "hyprctl", FAKE_HYPRCTL)
    support.write_exe(bin_dir / "Hyprland", FAKE_VERIFY)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.setenv("FAKE_HYPR", str(h))
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "test")
    monkeypatch.setattr(ac, "BINDINGS", h / "bindings.lua")
    monkeypatch.setattr(ac, "HYPRLAND", h / "hyprland.lua")
    monkeypatch.setattr(ac, "BACKUPS", tmp_path / "backups")
    monkeypatch.setattr(ac.appdirs, "HOME", tmp_path / "home")
    real_which = ac.subproc.which
    monkeypatch.setattr(ac.subproc, "which", lambda name: None if name == "omarchy" else real_which(name))
    ac.HYPRLAND.write_bytes(ORIGINAL)
    ac.HYPRLAND.chmod(0o600)
    return h


def calls(h: Path, name: str = "calls") -> list[str]:
    f = h / name
    return f.read_text().splitlines() if f.exists() else []


def rolled_back(h: Path) -> None:
    assert ac.HYPRLAND.read_bytes() == ORIGINAL
    assert ac.HYPRLAND.stat().st_mode & 0o777 == 0o600
    assert not list(h.glob(".hyprland.lua.*.tmp"))


def test_a_failed_reload_is_rolled_back(hypr):
    (hypr / "reload-fails").touch()
    with pytest.raises(HelperError) as ei:
        ac.opacity({"opaque": "on"})
    assert ei.value.code == "hypr-config" and "put your config back" in ei.value.message
    assert ei.value.fix == {"label": "Try again", "page": "settings"} and "hyprctl reload" in ei.value.detail
    rolled_back(hypr)
    assert calls(hypr) == ["configerrors", "reload", "reload"]     # the second reload is after the restore


def test_a_configerrors_timeout_is_rolled_back(hypr, monkeypatch):
    monkeypatch.setattr(ac, "HYPRCTL_TIMEOUT", 1)
    (hypr / "slow").touch()
    with pytest.raises(HelperError) as ei:
        ac.window_rule({"mode": "float"})
    assert ei.value.code == "hypr-config" and "didn't answer in time" in ei.value.detail
    rolled_back(hypr)
    assert calls(hypr) == ["configerrors", "reload", "configerrors", "reload"]


def test_an_unreadable_configerrors_answer_is_rolled_back(hypr):
    (hypr / "garbled").touch()
    with pytest.raises(HelperError) as ei:
        ac.titlebar({"hide": "on"})
    assert "Couldn't connect" in ei.value.detail
    rolled_back(hypr)


def test_a_failed_snapshot_changes_nothing(hypr, monkeypatch):
    monkeypatch.setattr(ac, "_hyprctl", lambda *a: (_ for _ in ()).throw(ac._Unchecked("hyprctl configerrors failed")))
    with pytest.raises(HelperError) as ei:
        ac.opacity({"opaque": "on"})
    assert ei.value.code == "hypr-config" and "didn't change it" in ei.value.message
    assert ac.HYPRLAND.read_bytes() == ORIGINAL and not ac.BACKUPS.exists()


def test_new_errors_restore_the_exact_bytes(hypr):
    (hypr / "reject").touch()
    with pytest.raises(HelperError) as ei:
        ac.opacity({"opaque": "on"})
    assert "bad window rule" in ei.value.detail
    rolled_back(hypr)
    backups = list(ac.BACKUPS.glob("hyprland.lua.*"))
    assert len(backups) == 1 and backups[0].read_bytes() == ORIGINAL


def test_errors_from_before_the_change_do_not_block_it(hypr):
    (hypr / "preexisting").write_text("unknown function broken_but_kept")
    subprocess.run(["hyprctl", "reload"], check=True, capture_output=True)   # Hyprland already shows it
    (hypr / "calls").unlink()
    ac.opacity({"opaque": "on"})
    assert ac.HYPRLAND.read_bytes().startswith(ORIGINAL) and ac.OPAQUE_RULE in ac.HYPRLAND.read_text()
    assert ac.HYPRLAND.stat().st_mode & 0o777 == 0o600                 # the edit keeps the file's mode
    assert calls(hypr) == ["configerrors", "reload", "configerrors"]


def test_a_failed_restore_says_where_the_backup_is(hypr, monkeypatch):
    (hypr / "reject").touch()
    real = fileio.atomic_write
    writes = []

    def flaky(path, data, *a, **kw):
        writes.append(path)
        if len(writes) == 2:
            raise OSError(28, "No space left on device")
        return real(path, data, *a, **kw)
    monkeypatch.setattr(ac.fileio, "atomic_write", flaky)
    with pytest.raises(HelperError) as ei:
        ac.opacity({"opaque": "on"})
    backup = next(ac.BACKUPS.glob("hyprland.lua.*"))
    assert "couldn't put your config back" in ei.value.message and str(backup) in ei.value.message
    assert "No space left" in ei.value.detail and backup.read_bytes() == ORIGINAL


def test_two_backups_in_the_same_second_do_not_collide(hypr, monkeypatch):
    monkeypatch.setattr(ac.time, "time_ns", lambda: 1_796_990_400_000_000_042)   # the very same instant twice
    a = ac._backup(ac.HYPRLAND, b"first")
    b = ac._backup(ac.HYPRLAND, b"second")
    assert a != b and a.read_bytes() == b"first" and b.read_bytes() == b"second"


def test_backup_names_sort_by_time_across_a_second(hypr, monkeypatch):
    ticks = iter([1_796_990_400_999_999_999, 1_796_990_401_000_000_001])   # the second ends between two backups
    monkeypatch.setattr(ac.time, "time_ns", lambda: next(ticks))
    first, second = ac._backup(ac.HYPRLAND, b"1"), ac._backup(ac.HYPRLAND, b"2")
    assert sorted([second.name, first.name]) == [first.name, second.name]


def test_backups_are_pruned(hypr):
    for i in range(ac.KEEP_BACKUPS + 3):
        ac.window_rule({"mode": "float", "width": str(900 + i)})
    backups = sorted(ac.BACKUPS.glob("hyprland.lua.*"))
    assert len(backups) == ac.KEEP_BACKUPS
    assert b"{ 911, 780 }" in backups[-1].read_bytes()                 # from before the last edit
    assert b"{ 902, 780 }" in backups[0].read_bytes()                  # the original and the first two were pruned


def test_a_crash_mid_write_leaves_the_original(hypr, monkeypatch):
    def crash(src, dst):
        raise KeyboardInterrupt                                         # killed between the temp write and the rename
    monkeypatch.setattr(fileio.os, "replace", crash)
    with pytest.raises(KeyboardInterrupt):
        ac.opacity({"opaque": "on"})
    rolled_back(hypr)
    assert calls(hypr) == ["configerrors"]                              # never reloaded with a half-written file


# --- no running Hyprland --------------------------------------------------------------------------------------------

def test_without_a_session_the_change_is_verified_on_a_copy(hypr, monkeypatch, capsys):
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE")
    ac.opacity({"opaque": "on"})
    assert ac.OPAQUE_RULE in ac.HYPRLAND.read_text() and calls(hypr) == []
    assert '"note"' not in capsys.readouterr().out
    verified = calls(hypr, "verify-calls")
    assert len(verified) == 2 and all(str(hypr) not in v for v in verified)   # a temp copy, before and after


def test_without_a_session_a_rejected_change_is_not_made(hypr, monkeypatch):
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE")
    (hypr / "reject").touch()
    with pytest.raises(HelperError) as ei:
        ac.opacity({"opaque": "on"})
    assert ei.value.code == "hypr-config" and "didn't make it" in ei.value.message and "bogus" in ei.value.detail
    rolled_back(hypr)
    assert not ac.BACKUPS.exists()


def test_without_hyprland_the_change_is_made_with_a_note(hypr, monkeypatch, capsys):
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE")
    monkeypatch.setattr(ac.subproc, "which", lambda name: None)
    ac.opacity({"opaque": "on"})
    assert ac.OPAQUE_RULE in ac.HYPRLAND.read_text()
    assert "will be checked when it starts" in capsys.readouterr().out
