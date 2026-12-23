"""How long the `calls` commands wait for systemd and for Bluetooth when one of them hangs: less than the app waits
for the command (services/CallSetupService.qml). Past its own limit the app ends the helper, and then the helper's
reason and its way out never arrive: the app can only say that it took too long.

Three rules, in helper/iosstudio/features/calls: a question to systemd has a short limit of its own; Bluetooth is asked
beside systemd, not after it, and of one adapter that doesn't answer only; and everything that one command asks of
systemd has one time together. The tools are stand-ins that the tests write."""
from __future__ import annotations

import re
import subprocess
import types

import pytest

from iosstudio.calls import settings
from iosstudio.core.output import HelperError
from iosstudio.features.calls import commands, requirements, unit
from iosstudio.features.calls import contacts as people
from support import ROOT, write_exe


def app_limits() -> tuple[float, float]:
    """Seconds the app waits for `calls status`, and for a command that changes something."""
    qml = (ROOT / "services/CallSetupService.qml").read_text()
    [status] = re.findall(r'fetcher\(\["calls", "status"\], "", \{ timeout: (\d+) \}\)', qml)
    [action] = re.findall(r'\["calls"\]\.concat\(action\).*?\{ timeout: (\d+) \}\)', qml, re.S)
    return int(status) / 1000, int(action) / 1000


def test_the_limits_together_are_under_the_apps():
    """The worst case of each, added up as the code runs them."""
    status, action = app_limits()
    bluetooth = requirements.BUSCTL_TIMEOUT + requirements.BUSCTL_GRACE
    start = 1                                                   # for Python and the helper to start: 0.15 s measured
    assert start + max(unit.SHOW_TIMEOUT + people.STATUS_TIMEOUT, bluetooth) < status
    # After systemd's time the answer is made: the listener's state, and Bluetooth, asked from when the answer begins.
    assert start + unit.ACTION_TIME + people.STATUS_TIMEOUT + bluetooth < action
    assert unit.SHOW_TIMEOUT < unit.SYSTEMCTL_TIMEOUT <= unit.ACTION_TIME - people.COMMAND_TIMEOUT    # a start keeps its time


# ---------------------------------------------------------------- a question has a short limit

@pytest.fixture
def asked(monkeypatch):
    """Every `systemctl` that is run, as (its arguments, its limit); none is really started."""
    calls = []

    def run(argv, timeout=60, **_more):
        calls.append((argv[2:], timeout))
        return subprocess.CompletedProcess(argv, 0, "UnitFileState=enabled\nActiveState=active\n", "")
    monkeypatch.setattr(unit.subproc, "run_cmd", run)
    return calls


@pytest.fixture
def on():
    """Calls are on, as far as the files say."""
    file = settings.unit_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("[Service]\n")
    yield file
    file.unlink(missing_ok=True)
    settings.gave_up_file().unlink(missing_ok=True)


def test_asking_systemd_has_its_own_short_limit(asked, on):
    assert unit.state() == {"enabled": True, "running": True}
    unit.systemctl("restart", unit.UNIT)
    assert [(args[0], limit) for args, limit in asked] == [("show", unit.SHOW_TIMEOUT), ("restart", unit.SYSTEMCTL_TIMEOUT)]
    assert unit.SHOW_TIMEOUT <= 5 and unit.SYSTEMCTL_TIMEOUT >= 25    # the unit's own TimeoutStopSec and TimeoutStartSec


# ---------------------------------------------------------------- Bluetooth beside systemd

@pytest.fixture
def machine(tmp_path, monkeypatch, on):
    """adapters(*names): a computer with these Bluetooth adapters, and tools that the test writes into the folder."""
    spa, sys_class, tools = tmp_path / "spa", tmp_path / "bluetooth", tmp_path / "bin"
    (spa / "bluez5").mkdir(parents=True)
    (spa / "bluez5/libspa-bluez5.so").write_bytes(b"..org.pipewire.Telephony..")
    tools.mkdir()
    sys_class.mkdir()
    monkeypatch.setattr(requirements, "SPA_DIRS", (str(spa),))
    monkeypatch.setattr(requirements, "BLUETOOTH", sys_class)
    monkeypatch.setenv("PATH", str(tools))

    def adapters(*names: str):
        for name in names:
            (sys_class / name).mkdir()
        return tools
    return adapters


# Each waits until the other one was started too, then answers. One after the other, the first would wait for ever.
MEETS = """#!/bin/sh
: > "{here}/{me}"
while [ ! -e "{here}/{other}" ]; do /usr/bin/sleep 0.01; done
{answer}
"""


def test_bluetooth_is_asked_while_systemd_is(machine, tmp_path):
    """Two parts of the system that don't depend on each other: when both are slow, or hang, the helper waits for the
    slower one, not for one after the other. Here each answers only once the other has been asked as well."""
    tools = machine("hci0")
    write_exe(tools / "systemctl", MEETS.format(here=tmp_path, me="systemd-asked", other="bluetooth-asked",
                                                answer="echo UnitFileState=enabled; echo ActiveState=active"))
    write_exe(tools / "busctl", MEETS.format(here=tmp_path, me="bluetooth-asked", other="systemd-asked", answer="echo 'b true'"))
    state = commands.state()
    assert (state["enabled"], state["running"]) == (True, True)         # systemd answered within its limit
    assert next(r for r in state["requirements"] if r["id"] == "bluetooth")["message"] == "Bluetooth is on."


def test_an_error_of_the_check_beside_is_the_commands_error(monkeypatch, asked, on):
    def broken() -> list:
        raise HelperError("made-up", "Made up.")
    monkeypatch.setattr(requirements, "check", broken)
    with pytest.raises(HelperError) as failed:
        commands.state()
    assert failed.value.code == "made-up"


# ---------------------------------------------------------------- one adapter that doesn't answer is enough

LOGS = """#!/bin/sh
echo "$@" >> "{log}"
"""


def bluetooth(tools, log, script: str) -> tuple[dict, list[str]]:
    """The Bluetooth requirement with this busctl, and the adapters that were asked."""
    log.unlink(missing_ok=True)
    write_exe(tools / "busctl", LOGS.format(log=log) + script)
    found = next(r for r in requirements.check() if r["id"] == "bluetooth")
    return found, re.findall(r"/org/bluez/(hci\d+)", log.read_text())


def test_bluetooth_that_hangs_is_asked_once_however_many_adapters(machine, tmp_path, monkeypatch):
    tools, log = machine("hci0", "hci1", "hci2"), tmp_path / "asked"
    monkeypatch.setattr(requirements, "BUSCTL_TIMEOUT", 0.1)             # it never answers: the limit ends it, however short
    monkeypatch.setattr(requirements, "BUSCTL_GRACE", 0.1)
    found, asked = bluetooth(tools, log, "exec /usr/bin/sleep 600\n")
    assert asked == ["hci0"]
    assert found == {"id": "bluetooth", "ok": True, "message": "This computer has Bluetooth.", "fix": None}   # not "off"


def test_the_adapters_are_asked_until_one_is_on(machine, tmp_path):
    tools, log = machine("hci0", "hci1", "hci2"), tmp_path / "asked"
    found, asked = bluetooth(tools, log, 'case "$*" in *hci1*) echo "b true";; *) echo "b false";; esac\n')
    assert asked == ["hci0", "hci1"] and found["message"] == "Bluetooth is on."
    found, asked = bluetooth(tools, log, "echo 'b false'\n")
    assert asked == ["hci0", "hci1", "hci2"] and (found["ok"], found["message"]) == (False, "Bluetooth is off.")


# ---------------------------------------------------------------- one time for all of a command

class Clock:
    """Time that only passes while systemd is asked: each `systemctl` takes `each` seconds, or runs into its limit."""

    def __init__(self, monkeypatch, each: float):
        self.now, self.each, self.limits = 1000.0, each, []
        monkeypatch.setattr(unit, "time", types.SimpleNamespace(monotonic=lambda: self.now))      # unit.py's clock only
        monkeypatch.setattr(unit.subproc, "run_cmd", self.run)
        monkeypatch.setattr(unit.subproc, "which", lambda name: f"/usr/bin/{name}")

    def run(self, argv, timeout=60, **_more):
        self.limits.append((argv[2], timeout))
        self.now += min(self.each, timeout)
        if self.each > timeout:
            raise HelperError("timeout", "systemctl took too long to respond.")
        return subprocess.CompletedProcess(argv, 0, "", "")


def test_all_that_a_command_asks_of_systemd_has_one_time_together(monkeypatch, on):
    """A systemd that takes 20 s for each answer: every one is within its own limit of 25 s, and `calls enable` asks
    four times. With one time for all of them the helper gives its reason while the app still listens."""
    clock = Clock(monkeypatch, each=20)
    with pytest.raises(HelperError) as failed, unit.patience():
        unit.enable()
    assert failed.value.code == "systemd-timeout" and failed.value.fix == unit.SETTINGS
    assert clock.now - 1000 == unit.ACTION_TIME < app_limits()[1]
    assert clock.limits == [("daemon-reload", 25), ("reset-failed", unit.ACTION_TIME - 20)]
    with pytest.raises(HelperError) as failed, unit.patience():
        clock.now += unit.ACTION_TIME                                   # the time is up before systemd is asked at all
        unit.systemctl("show", unit.UNIT)
    assert failed.value.code == "systemd-timeout" and len(clock.limits) == 2
    unit.systemctl("show", unit.UNIT)                                   # and the next command has its own
    assert clock.limits[-1] == ("show", 25)


@pytest.mark.parametrize("command, flags, does", [("enable", {}, "enable"), ("disable", {}, "disable"),
                                                  ("restart", {}, "start_again"), ("contacts", {"on": True}, "turn")])
def test_every_command_of_the_app_runs_within_that_time(monkeypatch, command, flags, does):
    """What it does, and the answer after it: `calls status` again, which asks systemd too."""
    seen = []
    monkeypatch.setattr(unit, "time", types.SimpleNamespace(monotonic=lambda: 1000.0))
    monkeypatch.setattr(people if does == "turn" else unit, does, lambda *_args: seen.append(("done", unit._until)))
    monkeypatch.setattr(commands, "answer", lambda: seen.append(("answered", unit._until)) or 0)
    assert getattr(commands, command)(flags) == 0
    assert seen == [("done", 1000.0 + unit.ACTION_TIME), ("answered", 1000.0 + unit.ACTION_TIME)]
    assert unit._until == float("inf")
