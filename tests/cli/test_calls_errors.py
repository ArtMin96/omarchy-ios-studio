"""The `calls` commands when something is in the way: every error is a plain sentence with a way back to Settings › Phone
calls, nothing is left half done, and a program that doesn't answer is ended. systemctl, busctl and the listener are
stand-ins at the process boundary."""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

from iosstudio.core import appdirs
from iosstudio.core.output import HelperError
from iosstudio.features.calls import commands, contacts, requirements, unit
from iosstudio.features.setup import runtime
from support import HELPER, ROOT, helper_json, isolated_env, write_exe
from support.calls import alive
from support.short_dir import short_dir

# `systemctl --user …`. Files in $FAKE_SYSTEMD say how it misbehaves: `hang`, or `refuse-<verb>`.
SYSTEMCTL = """#!/bin/sh
shift
d="$FAKE_SYSTEMD"
echo "$*" >> "$d/calls"
[ -f "$d/hang" ] && { echo $$ > "$d/pid"; exec sleep 600; }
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

    def without(self, tool: str) -> dict:
        """The same computer, where `tool` isn't installed: a PATH with nothing but what the helper's launcher needs."""
        bare = self.tools.with_name("bare")
        bare.mkdir(exist_ok=True)
        for name in {"dirname", "readlink", "systemctl", "busctl"} - {tool}:
            if not (bare / name).exists():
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


def plain(message: str) -> bool:
    """For people: a sentence, and nothing to type into a terminal."""
    return message.endswith(".") and not any(word in message for word in ("`", "systemctl", "busctl", "sudo", "terminal",
                                                                          "command"))


def test_every_program_is_started_through_the_helpers_own_runner():
    """core/subproc.py gives each a time limit and the tools' environment (.claude/rules/python-helper.md)."""
    helper = ROOT / "helper/iosstudio"
    files = [*(helper / "features/calls").glob("*.py"), helper / "demo/calls_demo.py", helper / "calls/gave_up.py"]
    assert len(files) >= 7
    for file in files:
        assert not re.search(r"\bsubprocess\.\w+\(|\bPopen\(|\bos\.(system|popen|spawn\w*|exec\w*)\(", file.read_text()), file.name


# ---------------------------------------------------------------- systemd isn't there, or doesn't answer

def test_without_systemd_nothing_is_written(machine):
    """The unit files alone read as "on": a switch that says so while nothing can run."""
    env = machine.without("systemctl")
    failed = error(helper_json("calls", "enable", env=env))
    assert failed["code"] == "no-systemd" and plain(failed["message"]) and "fix" not in failed       # no button can add it
    assert not any(file.exists() for file in machine.units)
    off = data(helper_json("calls", "status", env=env))
    assert (off["enabled"], off["running"]) == (False, False)


def test_a_systemctl_that_hangs_is_ended(machine, monkeypatch):
    """It never answers here, so the limit is what ends it, however short."""
    for name in ("PATH", "FAKE_SYSTEMD"):
        monkeypatch.setenv(name, machine.env[name])
    monkeypatch.setattr(unit, "SYSTEMCTL_TIMEOUT", 0.2)
    (machine.systemd / "hang").touch()
    with pytest.raises(HelperError) as failed:
        unit.systemctl("show", unit.UNIT)
    assert failed.value.code == "systemd-timeout" and plain(failed.value.message) and failed.value.fix == BACK
    assert not alive(int((machine.systemd / "pid").read_text()))


def test_status_answers_whatever_systemctl_does(machine):
    data(helper_json("calls", "enable", env=machine.env))
    (machine.systemd / "refuse-show").touch()
    on = data(helper_json("calls", "status", env=machine.env))
    assert (on["enabled"], on["running"]) == (True, False)              # the file says it is on; nobody says it runs
    assert set(on) == {"enabled", "running", "sound", "contacts", "requirements"}
    gone = data(helper_json("calls", "status", env=machine.without("systemctl")))
    assert (gone["enabled"], gone["running"]) == (True, False)


# ---------------------------------------------------------------- systemd refuses

def test_turning_off_that_systemd_refuses_keeps_the_switch(machine):
    """Without its unit file the next try would find nothing to turn off, and the service would run with no switch."""
    data(helper_json("calls", "enable", env=machine.env))
    (machine.systemd / "refuse-disable").touch()
    machine.said()
    failed = error(helper_json("calls", "disable", env=machine.env))
    assert (failed["code"], failed["message"], failed["fix"]) == ("systemd", "Couldn't turn off phone calls.", BACK)
    assert machine.said() == [f"disable --now {unit.UNIT}"] and all(file.exists() for file in machine.units)
    assert data(helper_json("calls", "status", env=machine.env))["enabled"]
    (machine.systemd / "refuse-disable").unlink()
    assert not data(helper_json("calls", "disable", env=machine.env))["enabled"]
    assert not any(file.exists() for file in machine.units)


@pytest.mark.parametrize("command, refused, message", [
    ("enable", "enable", "Couldn't turn on phone calls."),
    ("enable", "restart", "The background service for calls didn't start."),
    ("refresh", "try-restart", "The background service for calls didn't restart."),
    ("disable", "disable", "Couldn't turn off phone calls.")])
def test_every_error_of_systemd_leads_back_to_the_switch(machine, command, refused, message):
    if command != "enable":
        data(helper_json("calls", "enable", env=machine.env))
    (machine.systemd / f"refuse-{refused}").touch()
    failed = error(helper_json("calls", command, env=machine.env))
    assert (failed["code"], failed["message"], failed["fix"]) == ("systemd", message, BACK) and plain(message)
    assert "Failed to" in failed["detail"]                              # systemd's own words, for a bug report


def test_a_folder_that_systemd_cant_name(monkeypatch, tmp_path):
    monkeypatch.setattr(appdirs, "REPO", tmp_path / 'a"b')
    for text in (unit.text, unit.gave_up_text):
        with pytest.raises(HelperError) as failed:
            text()
        assert failed.value.code == "unsafe-path" and plain(failed.value.message) and failed.value.fix == BACK


# ---------------------------------------------------------------- a listener that doesn't follow

@pytest.fixture
def stubborn(machine):
    """Something at calls.sock that says contacts are on, and refuses to turn them off."""
    folder = short_dir("c-")                                            # of this test run, and short: a socket goes there
    machine.env["IOSSTUDIO_RUNTIME_DIR"] = str(folder)
    (folder / "ios-studio").mkdir(mode=0o700)                           # the listener's own folder in it,
    (folder / "ios-studio-demo").symlink_to("ios-studio")               # and a demo's: both meet this one
    server = socket.create_server(str(folder / "ios-studio/calls.sock"), family=socket.AF_UNIX)

    def serve():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:                                              # closed: the test is over
                return
            with conn, conn.makefile("rwb") as stream:
                stream.write(b'{"event":"state","contacts":"ready"}\n')
                stream.flush()
                if stream.readline():
                    stream.write(b'{"id":1,"ok":false,"error":{"code":"failed","message":"x"}}\n')
    thread = threading.Thread(target=serve)
    thread.start()
    yield machine
    server.shutdown(socket.SHUT_RDWR)
    server.close()
    thread.join()
    shutil.rmtree(folder)


def test_a_listener_that_doesnt_follow_names_the_switch(stubborn):
    data(helper_json("calls", "enable", env=stubborn.env))
    failed = error(helper_json("calls", "contacts", "--off", env=stubborn.env))
    assert failed["code"] == "not-told" and plain(failed["message"]) and failed["fix"] == BACK
    (stubborn.systemd / "refuse-try-restart").touch()
    failed = error(helper_json("calls", "contacts", "--off", env=stubborn.env))
    assert (failed["code"], failed["fix"]) == ("systemd", BACK)


def test_the_demo_fails_in_the_same_words(stubborn):
    """A demo has no systemd, and the same switches: what they refuse reads the same, never "Demo mode failed"."""
    demo = {**stubborn.env, "IOSSTUDIO_DEMO": "ready"}
    for flags in ((), ("--on", "--off"), ("--off",)):
        real, made_up = (error(helper_json("calls", "contacts", *flags, env=env)) for env in (stubborn.env, demo))
        assert real == made_up and real["code"] == ("not-told" if flags == ("--off",) else "bad-args"), flags


@pytest.fixture
def silent(machine):
    """Something at calls.sock that takes every connection and never says a word."""
    folder = short_dir("c-")                                            # of this test run, and short: a socket goes there
    machine.env["IOSSTUDIO_RUNTIME_DIR"] = str(folder)
    (folder / "ios-studio").mkdir(mode=0o700)                           # the listener's own folder in it,
    (folder / "ios-studio-demo").symlink_to("ios-studio")               # and a demo's: both meet this one
    server = socket.create_server(str(folder / "ios-studio/calls.sock"), family=socket.AF_UNIX, backlog=16)
    yield machine
    server.close()
    shutil.rmtree(folder)


def test_a_listener_that_never_answers_is_waited_for_as_long_as_the_limits_say(silent):
    """It stays silent, so each wait ends at its limit, however short: the test needn't sit through 1 s and 5 s."""
    env = {**silent.env, "IOSSTUDIO_CALLS_STATUS_TIMEOUT": "0.1", "IOSSTUDIO_CALLS_COMMAND_TIMEOUT": "0.1"}
    data(helper_json("calls", "enable", env=env))
    silent.said()
    failed = error(helper_json("calls", "contacts", "--off", env=env))
    assert failed["code"] == "not-told" and failed["fix"] == BACK and f"try-restart {unit.UNIT}" in silent.said()


def test_a_demo_install_that_fails_still_ends_its_stream(silent):
    env = {**silent.env, "IOSSTUDIO_DEMO": "ready", "IOSSTUDIO_DEMO_DELAY": "0", "IOSSTUDIO_CALLS_STATUS_TIMEOUT": "0.1",
           "IOSSTUDIO_CALLS_COMMAND_TIMEOUT": "0.1"}
    assert error(helper_json("calls", "contacts", "--on", env=env))["code"] == "not-told"      # saved, and nobody took it
    out = subprocess.run([str(HELPER), "calls", "contacts", "--install"], env=env, capture_output=True, text=True,
                         timeout=60).stdout.splitlines()
    events = [json.loads(line) for line in out]
    assert [e["state"] for e in events if e["event"] == "step"] == ["running", "failed"]
    assert (events[-1]["event"], events[-1]["ok"], events[-1]["error"]["code"], events[-1]["error"]["fix"]) == (
        "done", False, "not-told", BACK)


def test_the_limits_take_a_time_and_nothing_else(monkeypatch):
    def limits() -> tuple[float, float]:
        return (contacts.limit("IOSSTUDIO_CALLS_STATUS_TIMEOUT", contacts.STATUS_TIMEOUT),
                contacts.limit("IOSSTUDIO_CALLS_COMMAND_TIMEOUT", contacts.COMMAND_TIMEOUT))
    monkeypatch.delenv("IOSSTUDIO_CALLS_STATUS_TIMEOUT", raising=False)
    monkeypatch.delenv("IOSSTUDIO_CALLS_COMMAND_TIMEOUT", raising=False)
    assert limits() == (1.0, 5.0)
    for said, both in (("0.25", (0.25, 0.25)), ("12", (12.0, 12.0)), ("0", (0.05, 0.05)), ("-3", (0.05, 0.05)),
                       ("1e9", (60.0, 60.0)), ("inf", (1.0, 5.0)), ("nan", (1.0, 5.0)), ("soon", (1.0, 5.0)), ("", (1.0, 5.0))):
        monkeypatch.setenv("IOSSTUDIO_CALLS_STATUS_TIMEOUT", said)
        monkeypatch.setenv("IOSSTUDIO_CALLS_COMMAND_TIMEOUT", said)
        assert limits() == both, said


# ---------------------------------------------------------------- contact names: the package

def test_a_package_that_installs_without_its_service(monkeypatch, tmp_path, capsys):
    """pkexec said yes and obexd's service file still isn't there: not "done", and the button tries again."""
    started = []
    monkeypatch.delenv("IOSSTUDIO_NO_ROOT")                              # run_stream below only records
    monkeypatch.setattr(contacts, "SERVICE", tmp_path / "org.bluez.obex.service")
    monkeypatch.setattr(runtime, "run_stream", lambda argv, *_args, **_kwargs: started.append(argv) or 0)
    monkeypatch.setattr(runtime, "polkit_reason", lambda *_: None)
    monkeypatch.setattr(runtime.shutil, "which", lambda name: f"/fake/{name}")
    monkeypatch.setattr(runtime, "Path", lambda path: tmp_path / "none" if "db.lck" in str(path) else Path(path))
    monkeypatch.setattr(contacts.subproc, "run_cmd", lambda argv, **_: started.append(argv))
    monkeypatch.setattr(runtime.signal, "signal", lambda *_: None)
    commands.contacts({"install": True})
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    failed = out[-1]["error"]
    assert out[-1]["event"] == "done" and not out[-1]["ok"] and failed["code"] == "not-installed"
    assert "bluez-obex" in failed["message"] and plain(failed["message"])
    assert failed["fix"] == {"label": "Try again", "page": "settings", "action": "contacts-install"}
    assert [e["state"] for e in out if e["event"] == "step"] == ["running", "failed"]
    assert [argv[0] for argv in started] == ["pkexec", "busctl"]         # asked once, and the session bus was told


# ---------------------------------------------------------------- Bluetooth that can't be asked

@pytest.fixture
def bluetooth(monkeypatch, tmp_path):
    """One adapter, and a busctl that the test writes (or leaves out)."""
    spa, adapters, tools = tmp_path / "spa", tmp_path / "bluetooth", tmp_path / "bin"
    (spa / "bluez5").mkdir(parents=True)
    (spa / "bluez5/libspa-bluez5.so").write_bytes(b"..org.pipewire.Telephony..")
    (adapters / "hci0").mkdir(parents=True)
    tools.mkdir()
    monkeypatch.setattr(requirements, "SPA_DIRS", (str(spa),))
    monkeypatch.setattr(requirements, "BLUETOOTH", adapters)
    monkeypatch.setenv("PATH", str(tools))

    def check(busctl: str | None) -> dict:
        (tools / "busctl").unlink(missing_ok=True)
        if busctl is not None:
            write_exe(tools / "busctl", busctl)
        return next(r for r in requirements.check() if r["id"] == "bluetooth")
    return check


def test_bluetooth_that_cant_be_asked_isnt_reported_as_off(bluetooth, monkeypatch, tmp_path):
    """"Bluetooth is off" with a button that turns it on is only right when BlueZ said so."""
    unknown = {"id": "bluetooth", "ok": True, "message": "This computer has Bluetooth.", "fix": None}
    assert bluetooth(None) == unknown                                    # no busctl
    monkeypatch.setattr(requirements, "BUSCTL_TIMEOUT", 0.1)             # it never answers: the limit ends it, however short
    monkeypatch.setattr(requirements, "BUSCTL_GRACE", 0.1)
    assert bluetooth(f"#!/bin/sh\necho $$ > {tmp_path}/pid\nexec /usr/bin/sleep 600\n") == unknown
    assert not alive(int((tmp_path / "pid").read_text()))


def test_bluetooth_that_bluez_reports(bluetooth):
    assert bluetooth("#!/bin/sh\necho 'b true'\n")["message"] == "Bluetooth is on."
    for said in ("echo 'b false'", "echo 'Failed to get property' >&2; exit 1"):       # off, or BlueZ isn't running
        off = bluetooth(f"#!/bin/sh\n{said}\n")
        assert (off["ok"], off["message"], off["fix"]["action"]) == (False, "Bluetooth is off.", "bluetooth-on")
