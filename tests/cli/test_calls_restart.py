"""`calls restart`, the Calls page's "Start it again" for a service that is on and doesn't answer: one command that starts
the listener anew and leaves the switch on. What it fails with is about starting, in a plain sentence with the way back
to Settings › Phone calls. systemctl is a stand-in at the process boundary; the demo's listener is the real program."""
from __future__ import annotations

import os
import shutil
import signal
import socket
import struct
from dataclasses import dataclass
from pathlib import Path

import pytest

from iosstudio.demo import calls_demo
from iosstudio.features.calls import unit
from support import helper_json, isolated_env, write_exe
from support.calls import alive
from support.short_dir import short_dir

# `systemctl --user …`. Files in $FAKE_SYSTEMD say how it misbehaves: `refuse-<verb>`.
SYSTEMCTL = """#!/bin/sh
shift
d="$FAKE_SYSTEMD"
echo "$*" >> "$d/calls"
[ -f "$d/refuse-$1" ] && { echo "Failed to $1 the unit" >&2; exit 1; }
case "$1" in
  enable) : > "$d/enabled" ;;
  disable) rm -f "$d/enabled" "$d/active" ;;
  start|restart) : > "$d/active" ;;
  show) [ -f "$d/enabled" ] && echo UnitFileState=enabled || echo UnitFileState=disabled
        [ -f "$d/active" ] && echo ActiveState=active || echo ActiveState=inactive ;;
esac
"""
BACK = {"label": "Open Settings", "page": "settings", "section": "calls"}       # pages/SettingsPage.qml scrolls to it
SHAPE = {"enabled", "running", "sound", "contacts", "requirements"}             # of `calls status`


@dataclass
class Machine:
    env: dict
    systemd: Path
    tools: Path
    units: tuple[Path, Path]

    def said(self) -> list[str]:
        """What systemctl was asked since the last look."""
        log = self.systemd / "calls"
        out = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return out

    def without_systemctl(self) -> dict:
        """The same computer without systemd: a PATH with nothing but what the helper's launcher needs."""
        bare = self.tools.with_name("bare")
        bare.mkdir(exist_ok=True)
        for name in ("dirname", "readlink", "busctl"):
            (bare / name).symlink_to(self.tools / name if (self.tools / name).exists() else shutil.which(name))
        return {**self.env, "PATH": str(bare)}


@pytest.fixture
def machine(tmp_path) -> Machine:
    tools, systemd = tmp_path / "bin", tmp_path / "systemd"
    tools.mkdir()
    systemd.mkdir()
    write_exe(tools / "systemctl", SYSTEMCTL)
    write_exe(tools / "busctl", "#!/bin/sh\necho 'b true'\n")
    folder = tmp_path / "xdg_config_home/systemd/user"
    env = isolated_env(tmp_path, FAKE_SYSTEMD=str(systemd), PATH=f"{tools}:/usr/bin:/bin")
    return Machine(env, systemd, tools, (folder / unit.UNIT, folder / unit.GAVE_UP))


def data(reply) -> dict:
    assert reply["ok"], reply
    return reply["data"]


def error(reply) -> dict:
    assert not reply["ok"], reply
    return reply["error"]


# ---------------------------------------------------------------- the real command

def test_it_starts_the_listener_anew_and_leaves_the_switch_on(machine):
    """Also out of a start limit, and instead of a process that hangs: `restart`, after `reset-failed`."""
    on = data(helper_json("calls", "enable", env=machine.env))
    (machine.systemd / "active").unlink()                               # the listener is gone, systemd has given up
    machine.said()
    again = data(helper_json("calls", "restart", env=machine.env))
    asked = machine.said()
    assert asked[:2] == [f"reset-failed {unit.UNIT}", f"restart {unit.UNIT}"]
    assert not any(line.split()[0] in ("disable", "enable", "stop", "daemon-reload") for line in asked), asked
    assert (again["enabled"], again["running"]) == (True, True) and set(again) == set(on) == SHAPE
    assert all(file.exists() for file in machine.units)


def test_a_unit_from_another_folder_is_written_anew_first(machine):
    """An app folder that moved: the unit that is there starts nothing (its ConditionPathExists)."""
    data(helper_json("calls", "enable", env=machine.env))
    machine.units[0].write_text(machine.units[0].read_text().replace("helper/run.py", "elsewhere/run.py"))
    machine.said()
    data(helper_json("calls", "restart", env=machine.env))
    assert machine.said()[:3] == ["daemon-reload", f"reset-failed {unit.UNIT}", f"restart {unit.UNIT}"]
    assert "elsewhere" not in machine.units[0].read_text() and machine.units[0].read_text() == unit.text()


def test_what_fails_is_the_start_and_calls_stay_on(machine):
    """"Start it again" never answers with "Couldn't turn off phone calls.": nothing is turned off on the way."""
    data(helper_json("calls", "enable", env=machine.env))
    (machine.systemd / "active").unlink()
    (machine.systemd / "refuse-restart").touch()
    machine.said()
    failed = error(helper_json("calls", "restart", env=machine.env))
    assert (failed["code"], failed["message"], failed["fix"]) == ("systemd", "The background service for calls didn't start.", BACK)
    assert "Failed to restart" in failed["detail"]                      # systemd's own words, for a bug report
    assert not any(line.startswith("disable") for line in machine.said())
    assert all(file.exists() for file in machine.units)
    still = data(helper_json("calls", "status", env=machine.env))
    assert (still["enabled"], still["running"]) == (True, False)
    (machine.systemd / "refuse-restart").unlink()                       # and the next try is the same one command
    assert data(helper_json("calls", "restart", env=machine.env))["running"] is True


def test_nothing_when_calls_are_off(machine):
    """A restart doesn't turn anything on: that is the switch's."""
    off = data(helper_json("calls", "restart", env=machine.env))
    assert (off["enabled"], off["running"]) == (False, False) and set(off) == SHAPE
    assert machine.said() == [] and not any(file.exists() for file in machine.units)


def test_without_systemd_it_says_so(machine):
    data(helper_json("calls", "enable", env=machine.env))
    failed = error(helper_json("calls", "restart", env=machine.without_systemctl()))
    assert failed["code"] == "no-systemd" and "fix" not in failed       # no button can add it
    assert all(file.exists() for file in machine.units)                 # and the switch is as it was


# ---------------------------------------------------------------- the demo

def listener_at(folder: Path) -> int | None:
    """The pid of whoever listens at the folder's calls.sock."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.connect(str(folder / "calls.sock"))
        except OSError:
            return None
        return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]


@pytest.fixture
def demo(tmp_path):
    """A demo in folders of its own: (environment, the folder of its socket)."""
    base = short_dir("r-")                                              # of this test run, and short: a socket goes there
    folder = base / "ios-studio-demo"                                   # a demo's own folder in it
    env = isolated_env(tmp_path, IOSSTUDIO_DEMO="ready", IOSSTUDIO_RUNTIME_DIR=str(base), PATH="/usr/bin:/bin")
    env.pop("IOSSTUDIO_DEMO_CALLS", None)
    yield env, folder
    left = listener_at(folder)
    if left and calls_demo.MODULE.encode() in Path(f"/proc/{left}/cmdline").read_bytes().split(b"\0"):
        os.kill(left, signal.SIGKILL)                                    # a test that failed half-way
    shutil.rmtree(base, ignore_errors=True)


def test_the_demo_answers_in_the_same_shape(demo):
    """Off: nothing. On: another listener in place of the one that ran, and the switch stays on."""
    env, folder = demo
    off = data(helper_json("calls", "restart", env=env))
    assert (off["enabled"], off["running"]) == (False, False) and set(off) == SHAPE and listener_at(folder) is None
    data(helper_json("calls", "enable", env=env))
    first = listener_at(folder)
    again = data(helper_json("calls", "restart", env=env))
    assert (again["enabled"], again["running"]) == (True, True) and set(again) == SHAPE
    second = listener_at(folder)
    assert first and second and second != first and not alive(first)    # the old one had ended when it answered
    data(helper_json("calls", "disable", env=env))
    assert listener_at(folder) is None


def test_the_demo_starts_one_that_is_gone(demo):
    """The page's step "The calls service isn't running": calls count as on, and nothing answers."""
    env, folder = demo
    scenario = {**env, "IOSSTUDIO_DEMO_CALLS": "none"}
    asked = data(helper_json("calls", "status", env=scenario))
    assert (asked["enabled"], asked["running"]) == (True, False) and listener_at(folder) is None
    again = data(helper_json("calls", "restart", env=scenario))
    assert (again["enabled"], again["running"]) == (True, True) and listener_at(folder)
    data(helper_json("calls", "disable", env=scenario))
    assert listener_at(folder) is None
