"""A listener that has failed for good says so, once: the unit that systemd starts then (OnFailure=), the program it runs
(calls/gave_up.py), and that both units come and go together. The real systemd decides when "for good" is, so the test that
counts runs under it, with units of a name of their own; busctl and the desktop are stand-ins."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest
import test_calls_unit_limits

from iosstudio.calls import gave_up
from iosstudio.core import appdirs
from iosstudio.features.calls import unit
from support import ROOT, helper_json, isolated_env, write_exe
from support.calls import SYSTEM_PYTHON, CallsBus, until
from support.real_system import NOWHERE

# `systemctl --user …` as far as these tests need it. $FAKE_SYSTEMD/off: calls were turned off.
SYSTEMCTL = """#!/bin/sh
shift
echo "$*" >> "$FAKE_SYSTEMD/calls"
case "$1" in
  show) [ -f "$FAKE_SYSTEMD/off" ] && echo UnitFileState=disabled || echo UnitFileState=enabled
        echo ActiveState=failed ;;
esac
"""
# busctl: one line per call, its arguments as JSON.
BUSCTL = f"""#!{SYSTEM_PYTHON} -I
import json, os, sys
with open(os.environ["FAKE_SYSTEMD"] + "/bus", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
"""
RUN = [SYSTEM_PYTHON, "-I", str(ROOT / "helper/run.py"), "iosstudio.calls.gave_up"]


class Machine:
    def __init__(self, tmp: Path):
        self.tools, self.systemd = tmp / "bin", tmp / "systemd"
        self.tools.mkdir()
        self.systemd.mkdir()
        write_exe(self.tools / "systemctl", SYSTEMCTL)
        write_exe(self.tools / "busctl", BUSCTL)
        self.env = isolated_env(tmp, FAKE_SYSTEMD=str(self.systemd), PATH=f"{self.tools}:/usr/bin:/bin")
        folder = tmp / "xdg_config_home/systemd/user"
        self.units = folder / unit.UNIT, folder / unit.GAVE_UP

    def said(self) -> list[str]:
        """What systemctl was asked since the last look."""
        log = self.systemd / "calls"
        out = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return out

    def notified(self) -> list[list[str]]:
        """Every notification so far, as busctl was given it. (`calls status` asks BlueZ with busctl too.)"""
        log = self.systemd / "bus"
        sent = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return [argv for argv in sent if "Notify" in argv]


@pytest.fixture
def machine(tmp_path) -> Machine:
    return Machine(tmp_path)


def data(reply) -> dict:
    assert reply["ok"], reply
    return reply["data"]


def section(text: str, name: str) -> list[str]:
    """The lines of one [Section] of a unit file, comments aside."""
    lines = text.split(f"[{name}]\n")[1].split("\n[")[0].splitlines()
    return [line for line in lines if line and not line.startswith("#")]


# ---------------------------------------------------------------- the two unit files

def test_the_listeners_unit_names_who_says_that_it_gave_up():
    text = unit.text()
    assert f"OnFailure={unit.GAVE_UP}" in section(text, "Unit") and unit.GAVE_UP == "ios-studio-calls-failed.service"
    assert {"Restart=on-failure", "RestartMode=direct"} <= set(section(text, "Service"))     # not at every restart
    said = unit.gave_up_text()
    run = f'ExecStart=/usr/bin/python3 -I -X pycache_prefix=%C/ios-studio/pycache "{ROOT}/helper/run.py" iosstudio.calls.gave_up'
    assert {"Type=oneshot", run} <= set(section(said, "Service"))
    assert "[Install]" not in said and "Restart" not in said             # nothing starts it but the listener's failure
    assert f"ConditionPathExists={ROOT}/helper/run.py" in section(said, "Unit")


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
def test_both_units_pass_systemds_own_check(monkeypatch, tmp_path):
    repo = tmp_path / "my $app 100%"
    (repo / "helper").mkdir(parents=True)
    (repo / "helper/run.py").touch()
    monkeypatch.setattr(appdirs, "REPO", repo)
    (tmp_path / "units").mkdir()
    files = [tmp_path / "units" / unit.UNIT, tmp_path / "units" / unit.GAVE_UP]
    files[0].write_text(unit.text())
    files[1].write_text(unit.gave_up_text())
    r = subprocess.run(["systemd-analyze", "--user", "verify", "--man=no", *map(str, files)], capture_output=True, text=True,
                       timeout=60, env={**os.environ, "SYSTEMD_UNIT_PATH": f"{tmp_path / 'units'}:"})
    assert r.returncode == 0 and "ios-studio-calls" not in r.stderr, r.stderr


def test_both_units_come_and_go_with_the_switch(machine):
    data(helper_json("calls", "enable", env=machine.env))
    assert [file.read_text() for file in machine.units] == [unit.text(), unit.gave_up_text()]
    assert machine.said()[0] == "daemon-reload"
    data(helper_json("calls", "disable", env=machine.env))
    assert not any(file.exists() for file in machine.units)
    assert machine.said()[-2:] == ["daemon-reload", f"reset-failed {unit.UNIT} {unit.GAVE_UP}"]


def test_an_update_adds_the_second_unit(machine):
    """Calls were turned on before this unit existed: install.sh's `calls refresh` brings it, and the new OnFailure= line."""
    listener, said = machine.units
    data(helper_json("calls", "enable", env=machine.env))
    listener.write_text(unit.text().replace(f"OnFailure={unit.GAVE_UP}\n", "").replace("RestartMode=direct\n", ""))
    said.unlink()
    machine.said()
    data(helper_json("calls", "refresh", env=machine.env))
    assert [file.read_text() for file in machine.units] == [unit.text(), unit.gave_up_text()]
    assert machine.said()[0] == "daemon-reload"
    said.write_text("an older one")                                      # only this one: the listener isn't started again
    data(helper_json("calls", "enable", env=machine.env))
    assert said.read_text() == unit.gave_up_text()
    assert machine.said()[:4] == ["daemon-reload", f"reset-failed {unit.UNIT}", f"enable {unit.UNIT}", f"start {unit.UNIT}"]


# ---------------------------------------------------------------- what it says

def test_the_words_are_for_people_and_name_nobody():
    for text in (gave_up.TITLE, gave_up.BODY):
        assert not any(ch.isdigit() for ch in text) and "`" not in text and "systemctl" not in text
        assert "<" not in text and "&" not in text                       # the body is markup to the desktop
    assert "iOS Studio › Settings › Phone calls" in gave_up.BODY         # the way back
    assert "stays muted" in gave_up.BODY and "your iPhone" in gave_up.BODY
    assert len(gave_up.TITLE) <= 40 and len(gave_up.BODY) <= 300


def test_it_says_so_once_and_only_while_calls_are_on(machine):
    data(helper_json("calls", "enable", env=machine.env))
    r = subprocess.run(RUN, env=machine.env, capture_output=True, text=True, timeout=60)
    assert (r.returncode, r.stdout) == (0, ""), r.stderr
    [sent] = machine.notified()
    assert sent[:4] == ["--user", "--timeout=5", "--", "call"] and sent[4:8] == [
        "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify"]
    assert sent[8:] == ["susssasa{sv}i", "iOS Studio", "0", "ios-studio", gave_up.TITLE, gave_up.BODY, "0", "1", "urgency",
                        "y", "2", "-1"]
    (machine.systemd / "off").touch()                                    # `disable --now` had to kill a listener that hung
    assert subprocess.run(RUN, env=machine.env, capture_output=True, timeout=60).returncode == 0
    data(helper_json("calls", "disable", env=machine.env))               # or the unit is gone altogether
    assert subprocess.run(RUN, env=machine.env, capture_output=True, timeout=60).returncode == 0
    assert len(machine.notified()) == 1


def test_a_desktop_that_doesnt_take_it_is_a_failure_of_that_unit(machine):
    """So the journal has it; nothing waits for it and nothing tries again."""
    data(helper_json("calls", "enable", env=machine.env))
    write_exe(machine.tools / "busctl", "#!/bin/sh\necho 'Call failed' >&2\nexit 1\n")
    assert subprocess.run(RUN, env=machine.env, capture_output=True, timeout=60).returncode == 1
    (machine.tools / "busctl").unlink()
    assert subprocess.run(RUN, env={**machine.env, "PATH": str(machine.tools)}, capture_output=True, timeout=60).returncode == 1


@pytest.mark.skipif(not shutil.which("busctl"), reason="needs busctl")
def test_the_real_busctl_reaches_the_desktop(machine):
    """The arguments are in busctl's own notation, which only busctl can check: here on a bus of the test's own."""
    bus = CallsBus()
    try:
        (machine.tools / "busctl").unlink()
        data(helper_json("calls", "enable", env=machine.env))
        r = subprocess.run(RUN, env={**machine.env, "DBUS_SESSION_BUS_ADDRESS": bus.address}, capture_output=True, text=True,
                           timeout=60)
        assert r.returncode == 0, r.stderr
        assert [entry for entry in bus.op("log") if entry[0] == "notify"] == [
            ["notify", "iOS Studio", gave_up.TITLE, gave_up.BODY, False]]          # not transient: it stays in the history
    finally:
        bus.close()


# ---------------------------------------------------------------- under the real systemd

class Systemd:
    """The user's real service manager, for two units with names of their own that are gone afterwards. Their files are in the
    manager's runtime folder, which it reads without being told to load anything again. conftest.py keeps the real runtime
    folder away from every test; only this class asks for it, by name."""

    def __init__(self):
        runtime = f"/run/user/{os.getuid()}"
        self.env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": runtime, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus"}
        mark = secrets.token_hex(6)
        self.names = f"iosstudio-test-{mark}.service", f"iosstudio-test-{mark}-failed.service"
        self.folder = Path(runtime) / "systemd/user"
        if not shutil.which("systemctl") or self.ctl("show", "-p", "Version").returncode != 0:
            test_calls_unit_limits.no_user_manager()

    def ctl(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["systemctl", "--user", *args], env=self.env, capture_output=True, text=True, timeout=60)

    def shown(self, name: str, *properties: str) -> dict[str, str]:
        out = self.ctl("show", name, *(f"--property={p}" for p in properties)).stdout
        return dict(line.split("=", 1) for line in out.splitlines())

    def write(self, *texts: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for name, text in zip(self.names, texts):
            (self.folder / name).write_text(text)

    def remove(self) -> None:
        self.ctl("stop", *self.names)
        self.ctl("reset-failed", *self.names)
        for name in self.names:
            (self.folder / name).unlink(missing_ok=True)
        until(lambda: all(self.shown(name, "LoadState") == {"LoadState": "not-found"} for name in self.names), "the units to go")


@pytest.fixture
def systemd():
    systemd = Systemd()
    yield systemd
    systemd.remove()


@pytest.mark.parametrize("manager", [Systemd, test_calls_unit_limits.Systemd], ids=["these tests", "the limits' tests"])
def test_no_user_manager_is_a_skip_and_where_one_has_to_be_an_error(monkeypatch, manager):
    """CI has one and says so (IOSSTUDIO_TESTS_SYSTEMD=required): there the tests under the real systemd can't go missing
    without anybody noticing."""
    def without() -> str:
        try:
            manager()
        except pytest.skip.Exception as skipped:            # caught here: it would skip this test too
            return f"skipped: {skipped.msg}"
        except RuntimeError as error:
            return f"error: {error}"
        return "there is one"
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.delenv("IOSSTUDIO_TESTS_SYSTEMD", raising=False)
    assert without() == "skipped: no systemd user manager"
    monkeypatch.setenv("IOSSTUDIO_TESTS_SYSTEMD", "required")
    assert without() == "error: no systemd user manager (IOSSTUDIO_TESTS_SYSTEMD=required)"


# The listener's stand-in: it fails at once. A notice that an earlier failure has started is waited for first, so that it
# counts: with one notice per failure there would be as many as starts, however quick the restarts are.
LISTENER = """#!/bin/sh
while [ "$({systemctl} --user is-active {notice})" = activating ]; do sleep 0.02; done
echo run >> {ran}
exit {code}
"""


@pytest.mark.parametrize("code, runs", [(1, 5), (78, 1)])
def test_systemd_starts_it_once_when_the_listener_has_failed_for_good(systemd, machine, tmp_path, code, runs):
    """Both unit files as `calls enable` writes them, with only this changed: their names, a listener that fails at once
    with `code`, no pause between its restarts, and the folders and stand-ins of this test for the program that says so.
    `runs`: as often as the start limit allows, or once for the exit status that nothing helps against. The unit's `Result`
    isn't looked at: after the start limit systemd 260 says start-limit-hit, an older one the exit-code of the last run."""
    ran = tmp_path / "ran"
    script = write_exe(tmp_path / "listener", LISTENER.format(systemctl=shutil.which("systemctl"), notice=systemd.names[1],
                                                              ran=ran, code=code))
    listener = unit.text().replace(f"OnFailure={unit.GAVE_UP}", f"OnFailure={systemd.names[1]}").replace("RestartSec=2", "RestartSec=0")
    [start] = [line for line in listener.splitlines() if line.startswith("ExecStart=")]
    listener = listener.replace(start, f"ExecStart={script}")
    kept = ("PATH", "FAKE_SYSTEMD", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME")
    env = {**{name: machine.env[name] for name in kept}, "HOME": str(tmp_path), "DBUS_SESSION_BUS_ADDRESS": NOWHERE,
           "DBUS_SYSTEM_BUS_ADDRESS": NOWHERE}
    assert all(" " not in value and '"' not in value for value in env.values())
    said = unit.gave_up_text().replace("%C/ios-studio/pycache", str(tmp_path / "pycache"))
    said += "".join(f"Environment={name}={value}\n" for name, value in env.items())
    assert listener.count(systemd.names[1]) == 1 and listener.count(str(script)) == 1 and str(tmp_path / "pycache") in said
    data(helper_json("calls", "enable", env=machine.env))                # "on", as far as the program can tell
    systemd.write(listener, said)

    assert systemd.ctl("start", systemd.names[0]).returncode != 0        # with RestartMode=direct: after the last try
    until(machine.notified, "the notification")
    until(lambda: systemd.shown(systemd.names[1], "ActiveState")["ActiveState"] == "inactive", "that unit to end")
    ended = systemd.shown(systemd.names[0], "ActiveState", "SubState")
    assert ended == {"ActiveState": "failed", "SubState": "failed"}      # for good: no restart is waited for any more
    assert ran.read_text().count("run") == runs                          # it was started again and again
    [sent] = machine.notified()                                          # and said so once, not once per start
    assert sent[9:12] == ["iOS Studio", "0", "ios-studio"] and sent[12:14] == [gave_up.TITLE, gave_up.BODY]
    assert systemd.shown(systemd.names[1], "Result", "ExecMainStatus") == {"Result": "success", "ExecMainStatus": "0"}
