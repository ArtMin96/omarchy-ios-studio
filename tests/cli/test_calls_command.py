"""`iosstudio-helper calls status | enable | disable | refresh` with a fake systemctl, and what install.sh does with the
unit. The unit file is checked by the real `systemd-analyze --user verify` where there is one."""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import threading
from pathlib import Path

import pytest
import test_omarchy_plugin as plug

from iosstudio.core import appdirs, subproc
from iosstudio.core.output import HelperError
from iosstudio.features.calls import commands, contacts, requirements, unit
from iosstudio.features.setup import runtime
from support import HELPER, ROOT, helper_json, isolated_env, write_exe
from support.short_dir import short_dir

home = plug.home
SWITCH = {"label": "Open Settings", "page": "settings", "section": "calls"}     # where the switch for phone calls is

SYSTEMCTL = """#!/bin/sh
shift                                  # --user
echo "$*" >> "$FAKE_SYSTEMD/calls"
d="$FAKE_SYSTEMD"
case "$1" in
  enable) : > "$d/enabled" ;;
  disable) [ -f "$d/stuck" ] && { echo "Failed" >&2; exit 1; }; rm -f "$d/enabled" "$d/active" ;;
  start|restart) rm -f "$d/failed"; [ -f "$d/broken" ] && { echo "Job failed" >&2; exit 1; }; : > "$d/active" ;;
  show) [ -f "$d/enabled" ] && echo UnitFileState=enabled || echo UnitFileState=disabled
        [ -f "$d/failed" ] && { echo ActiveState=failed; exit; }
        [ -f "$d/active" ] && echo ActiveState=active || echo ActiveState=inactive ;;
esac
"""


@pytest.fixture
def machine(tmp_path):
    tools, systemd = tmp_path / "bin", tmp_path / "systemd"
    tools.mkdir()
    systemd.mkdir()
    write_exe(tools / "systemctl", SYSTEMCTL)
    write_exe(tools / "busctl", "#!/bin/sh\necho 'b true'\n")
    env = isolated_env(tmp_path, FAKE_SYSTEMD=str(systemd), PATH=f"{tools}:/usr/bin:/bin")

    def calls() -> list[str]:
        log = systemd / "calls"
        out = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return out
    return env, systemd, calls, tmp_path / "xdg_config_home/systemd/user" / unit.UNIT


def data(reply):
    assert reply["ok"], reply
    return reply["data"]


def test_enable_status_disable(machine):
    env, _, calls, file = machine
    off = data(helper_json("calls", "status", env=env))
    assert (off["enabled"], off["running"], off["sound"]) == (False, False, "computer") and calls() == []
    assert [r["id"] for r in off["requirements"]] == ["pipewire", "bluetooth", "pygobject", "obex"]
    on = data(helper_json("calls", "enable", env=env))
    assert on["enabled"] and on["running"] and set(on) == set(off)
    assert calls() == ["daemon-reload", f"reset-failed {unit.UNIT}", f"enable {unit.UNIT}", f"restart {unit.UNIT}",
                       f"show {unit.UNIT} -p UnitFileState -p ActiveState"]
    assert str(ROOT / "helper/run.py") in file.read_text()
    assert data(helper_json("calls", "enable", env=env))["running"]
    assert "daemon-reload" not in calls()                       # nothing changed: the running listener stays
    gone = data(helper_json("calls", "disable", env=env))
    assert not gone["enabled"] and not file.exists()
    assert calls()[:2] == [f"disable --now {unit.UNIT}", "daemon-reload"]
    data(helper_json("calls", "disable", env=env))
    assert calls() == []


def test_a_service_that_doesnt_start(machine):
    env, systemd, _, _ = machine
    (systemd / "broken").touch()
    reply = helper_json("calls", "enable", env=env)
    assert reply["error"]["code"] == "systemd" and "didn't start" in reply["error"]["message"]
    assert reply["error"]["fix"] == SWITCH
    status = data(helper_json("calls", "status", env=env))
    assert status["enabled"] and not status["running"]


def test_refresh_only_touches_a_unit_that_is_there(machine):
    env, _, calls, file = machine
    assert not data(helper_json("calls", "refresh", env=env))["enabled"]
    assert calls() == [] and not file.exists()
    data(helper_json("calls", "enable", env=env))
    calls()
    good = file.read_text()
    file.write_text(good.replace(str(ROOT), "/old/folder"))     # iOS Studio moved
    data(helper_json("calls", "refresh", env=env))
    assert file.read_text() == good
    asked = f"show {unit.UNIT} -p ActiveState"
    assert calls()[:4] == ["daemon-reload", asked, f"reset-failed {unit.UNIT}", f"try-restart {unit.UNIT}"]


def test_refresh_starts_a_unit_that_failed(machine):
    """An update that fixes a crash loop: try-restart would leave calls off until the next login."""
    env, systemd, calls, _ = machine
    data(helper_json("calls", "enable", env=env))
    (systemd / "active").unlink()
    (systemd / "failed").touch()
    calls()
    assert data(helper_json("calls", "refresh", env=env))["running"]
    assert calls()[1:3] == [f"reset-failed {unit.UNIT}", f"start {unit.UNIT}"]


def test_install_and_uninstall(home):
    """Not turned on: installing leaves systemd alone. Turned on: the unit follows the app folder, and goes with it."""
    systemd = home["home"] / "systemd"
    systemd.mkdir()
    home["env"]["FAKE_SYSTEMD"] = str(systemd)
    write_exe(home["home"].parent / "bin/systemctl", SYSTEMCTL)
    folder = plug.plugin_folder(home)
    assert plug.run(home, folder / "install.sh").returncode == 0
    log = systemd / "calls"
    file = home["home"] / ".config/systemd/user" / unit.UNIT
    assert not file.exists() and not (log.exists() and unit.UNIT in log.read_text())
    app = home["app"]
    assert plug.run(home, app / "bin/iosstudio-helper", "calls", "enable").returncode == 0
    log.unlink()
    assert plug.run(home, app / "install.sh").returncode == 0
    assert f"try-restart {unit.UNIT}" in log.read_text()
    assert str(app / "helper/run.py") in file.read_text()
    (systemd / "stuck").touch()
    said = plug.run(home, app / "install.sh", "--uninstall").stdout
    assert file.exists() and "couldn't turn off iPhone calls" in said and "turned off iPhone calls" not in said
    (systemd / "stuck").unlink()
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0 and "turned off iPhone calls" in done.stdout
    assert not file.exists() and f"disable --now {unit.UNIT}" in log.read_text()


# ---------------------------------------------------------------- the unit file

@pytest.fixture
def unit_text(monkeypatch):
    def make(repo) -> str:
        monkeypatch.setattr(appdirs, "REPO", repo)
        return unit.text()
    return make


def test_unit_quotes_the_app_folder(unit_text, tmp_path):
    text = unit_text(tmp_path / "my $HOME 100%")
    [line] = [ln for ln in text.splitlines() if ln.startswith("ExecStart=")]
    assert f'"{tmp_path}/my $$HOME 100%%/helper/run.py" iosstudio.calls.listener' in line
    assert f"ConditionPathExists={tmp_path}/my $HOME 100%%/helper/run.py\n" in text
    for bad in ('a"b', "a\\b", "a\nb"):
        with pytest.raises(HelperError) as failed:
            unit_text(tmp_path / bad)
        assert failed.value.code == "unsafe-path" and "calls" in failed.value.message


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
def test_unit_passes_systemds_own_check(unit_text, tmp_path):
    (tmp_path / "my $app 100%/helper").mkdir(parents=True)
    (tmp_path / "my $app 100%/helper/run.py").touch()
    file = tmp_path / unit.UNIT
    file.write_text(unit_text(tmp_path / "my $app 100%"))
    r = subprocess.run(["systemd-analyze", "--user", "verify", "--man=no", str(file)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0 and unit.UNIT not in r.stderr, r.stderr


# ---------------------------------------------------------------- what is missing

@pytest.fixture
def req(monkeypatch, tmp_path):
    spa, bluetooth = tmp_path / "spa", tmp_path / "bluetooth"
    (spa / "bluez5").mkdir(parents=True)
    bluetooth.mkdir()
    monkeypatch.setattr(requirements, "SPA_DIRS", (str(spa),))
    monkeypatch.setattr(requirements, "BLUETOOTH", bluetooth)

    def check(plugin=b"..org.pipewire.Telephony..", adapters=("hci0", "hci0:12"), powered="b true"):
        (spa / "bluez5/libspa-bluez5.so").write_bytes(plugin)
        for name in adapters:
            (bluetooth / name).mkdir(exist_ok=True)
        (tmp_path / "bin").mkdir(exist_ok=True)
        write_exe(tmp_path / "bin/busctl", f'#!/bin/sh\ncase "$*" in *hci0:*) exit 9;; esac\necho "{powered}"\n')
        monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
        return {r["id"]: r for r in requirements.check()}
    return check


def test_requirements(req):
    ready = req()
    assert ready["pipewire"]["ok"] and ready["bluetooth"]["ok"] and ready["bluetooth"]["fix"] is None
    for plugin in (b"", b"an older one"):
        old = req(plugin=plugin)["pipewire"]
        assert not old["ok"] and "1.4" in old["message"] and old["fix"]["action"] == "update"
    off = req(powered="b false")["bluetooth"]
    assert (off["ok"], off["message"], off["fix"]["action"]) == (False, "Bluetooth is off.", "bluetooth-on")


def test_no_adapter(req):
    none = req(adapters=())["bluetooth"]
    assert not none["ok"] and none["fix"] is None and "no Bluetooth" in none["message"]


def test_no_fix_is_a_terminal_command():
    for item in (requirements.answers(False, True, False, False) + requirements.answers(False, False, False, False)
                 + requirements.for_contacts(False, True, False)):
        assert set(item) == {"id", "ok", "message", "fix"} and "`" not in item["message"]
        assert item["fix"] is None or set(item["fix"]) == {"label", "action"}


# ---------------------------------------------------------------- contact names and photos

@pytest.fixture
def listener(machine, tmp_path):
    """Something at calls.sock that says `contacts` and answers like the listener. It is a thread of this process: on a
    busy computer it may take longer to answer than the helper waits for the real one, so the helper waits longer here."""
    env = machine[0]
    folder = short_dir("calls-")                                        # short: a socket goes there
    env.update(IOSSTUDIO_RUNTIME_DIR=str(folder), IOSSTUDIO_CALLS_STATUS_TIMEOUT="60", IOSSTUDIO_CALLS_COMMAND_TIMEOUT="60")
    asked, stop = [], threading.Event()
    (folder / "ios-studio").mkdir(mode=0o700)                           # the listener's own folder in it
    server = socket.create_server(str(folder / "ios-studio/calls.sock"), family=socket.AF_UNIX)
    server.settimeout(0.05)
    asked.append({"contacts": "ready"})                               # [0]: what it says

    def serve():
        while not stop.is_set():
            try:
                conn, _ = server.accept()
            except TimeoutError:
                continue
            with conn, conn.makefile("rwb") as stream:
                stream.write(json.dumps({"event": "state", **asked[0]}).encode() + b"\n")
                stream.flush()
                for line in stream:
                    asked.append(json.loads(line))
                    if answer := asked[0].get("answer"):
                        if answer == "restart helps":                 # what the new process says
                            asked[0] = {"contacts": "off"}
                        elif answer == "refuse":
                            stream.write(b'{"id":1,"ok":false,"error":{"code":"failed","message":"x"}}\n')
                        break
                    stream.write(b'{"event":"state","contacts":"loading"}\n{"id":1,"ok":true}\n')
                    stream.flush()
    thread = threading.Thread(target=serve)
    thread.start()
    yield asked
    stop.set()
    thread.join()
    server.close()
    shutil.rmtree(folder)


def remembered(tmp_path) -> dict:
    file = tmp_path / "xdg_state_home/ios-studio/calls-contacts.json"
    return json.loads(file.read_text()) if file.exists() else {}


def needs(reply) -> dict:
    return {r["id"]: r for r in reply["requirements"]}


def test_contacts_without_a_listener(machine, tmp_path):
    env = {**machine[0], "IOSSTUDIO_RUNTIME_DIR": str(tmp_path)}
    off = data(helper_json("calls", "status", env=env))
    assert off["contacts"] is False and list(needs(off)) == ["pipewire", "bluetooth", "pygobject", "obex"]
    on = data(helper_json("calls", "contacts", "--on", env=env))
    assert on["contacts"] is True and list(needs(on)) == ["pipewire", "bluetooth", "pygobject", "obex", "sync-contacts"]
    assert needs(on)["sync-contacts"]["ok"] and remembered(tmp_path) == {"contacts": True}
    assert data(helper_json("calls", "contacts", "--off", env=env))["contacts"] is False
    for flags in ((), ("--on", "--off"), ("--what",)):
        assert helper_json("calls", "contacts", *flags, env=env)["error"]["code"] == "bad-args"


def test_contacts_tells_the_listener(machine, listener, tmp_path):
    env = machine[0]
    data(helper_json("calls", "contacts", "--on", env=env))
    data(helper_json("calls", "contacts", "--off", env=env))
    assert listener[1:] == [{"id": 1, "cmd": "book-switch", "on": True}, {"id": 1, "cmd": "book-switch", "on": False}]
    assert remembered(tmp_path) == {"contacts": False}


def test_refresh_leaves_a_call_alone(machine, listener):
    """Also with a new unit file: the listener starts again by itself after the last call."""
    env, _, calls, file = machine
    data(helper_json("calls", "enable", env=env))
    file.write_text("old")
    calls()
    listener[0] = {"contacts": "off", "calls": [{"id": "a"}]}
    data(helper_json("calls", "refresh", env=env))
    assert file.read_text() != "old" and calls()[:2] == ["daemon-reload", f"show {unit.UNIT} -p ActiveState"]
    listener[0]["calls"] = []
    data(helper_json("calls", "refresh", env=env))
    assert f"try-restart {unit.UNIT}" in calls()


@pytest.mark.parametrize("answer", ["hang up", "refuse", "restart helps"])
def test_a_listener_that_cant_be_told_is_restarted(machine, listener, tmp_path, answer):
    """And when that doesn't help either, the switch says so instead of reporting success."""
    env, _, calls, _ = machine
    data(helper_json("calls", "enable", env=env))
    calls()
    listener[0] = {"contacts": "ready", "answer": answer}
    reply = helper_json("calls", "contacts", "--off", env=env)
    assert f"try-restart {unit.UNIT}" in calls() and remembered(tmp_path) == {"contacts": False}
    if answer == "restart helps":
        assert data(reply)["contacts"] is False
    else:
        assert reply["error"]["code"] == "not-told" and reply["error"]["fix"] == SWITCH
        assert data(helper_json("calls", "status", env=env))["contacts"] is True       # what the listener says counts


def test_turning_calls_off_removes_what_a_crash_left(machine, tmp_path):
    """In the listener's own folder. The folder that the variable names can be anybody's: nothing in it is touched."""
    env = {**machine[0], "IOSSTUDIO_RUNTIME_DIR": str(tmp_path / "run")}
    names = ("call-photos/1.jpg", "phonebook-0123456789abcdef/pb.vcf", "phonebook-backup-2026/pb.vcf", "other/1.jpg",
             "call-times.json")
    for left in (*names, *(f"ios-studio/{name}" for name in names)):
        (tmp_path / "run" / left).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "run" / left).touch()
    (tmp_path / "run").chmod(0o755)
    data(helper_json("calls", "enable", env=env))
    data(helper_json("calls", "disable", env=env))
    assert sorted(p.name for p in (tmp_path / "run/ios-studio").iterdir()) == ["other", "phonebook-backup-2026"]
    assert sorted(str(p.relative_to(tmp_path / "run")) for p in (tmp_path / "run").rglob("*") if p.is_file()) == [
        "call-photos/1.jpg", "call-times.json", "ios-studio/other/1.jpg", "ios-studio/phonebook-backup-2026/pb.vcf",
        "other/1.jpg", "phonebook-0123456789abcdef/pb.vcf", "phonebook-backup-2026/pb.vcf"]
    assert (tmp_path / "run").stat().st_mode & 0o777 == 0o755


def test_sync_contacts_off_is_a_requirement(machine, listener, tmp_path):
    env = machine[0]
    (tmp_path / "xdg_state_home/ios-studio").mkdir(parents=True)
    (tmp_path / "xdg_state_home/ios-studio/calls-contacts.json").write_text('{"contacts": true}')
    data(helper_json("calls", "enable", env=env))
    assert needs(data(helper_json("calls", "status", env=env)))["sync-contacts"]["ok"]
    listener[0] = {"contacts": "not-allowed"}
    refused = needs(data(helper_json("calls", "status", env=env)))["sync-contacts"]
    assert not refused["ok"] and refused["fix"]["action"] == "contacts-watch" and "Sync Contacts" in refused["message"]


def events(env, *args) -> list[dict]:
    r = subprocess.run([str(HELPER), *args], capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL)
    return [json.loads(line) for line in r.stdout.splitlines()]


@pytest.fixture
def install(monkeypatch, tmp_path, capsys):
    """`calls contacts --install` in process, with every program it would start replaced: `run_stream` starts programs with
    /usr/bin first on PATH, so a fake pkexec on PATH would NOT be used and the real one would ask for a password."""
    started = []
    service = tmp_path / "org.bluez.obex.service"

    def stream(argv, *_args, **_kwargs):
        started.append(argv)
        if install.code == 0:
            service.touch()
        return install.code

    def install(code=0, **flags) -> list[dict]:
        install.code = code
        started.clear()
        commands.contacts({"install": True, **flags})
        return [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    install.started = started
    monkeypatch.delenv("IOSSTUDIO_NO_ROOT")                  # run_stream below only records
    monkeypatch.setattr(contacts, "SERVICE", service)
    monkeypatch.setattr(runtime, "run_stream", stream)
    monkeypatch.setattr(runtime, "polkit_reason", lambda *_: None)
    monkeypatch.setattr(runtime.shutil, "which", lambda name: f"/fake/{name}")
    monkeypatch.setattr(runtime, "Path", lambda path: tmp_path / "none" if "db.lck" in str(path) else Path(path))
    monkeypatch.setattr(subproc, "run_cmd", lambda argv, **_: started.append(argv))
    monkeypatch.setattr(commands, "state", lambda: {"contacts": True})
    monkeypatch.setattr(contacts.settings, "contacts", lambda: True)
    monkeypatch.setattr(contacts, "turn", lambda on: started.append(["turn", on]))
    monkeypatch.setattr(runtime.signal, "signal", lambda *_: None)
    return install


def test_contacts_install_is_one_password_for_one_package(install):
    out = install()
    root, reload, turn = install.started
    assert root[:2] == ["pkexec", "/usr/bin/bash"] and root[-2:] == ["--packages", "bluez-obex"]
    assert reload[:2] == ["busctl", "--user"] and reload[-1] == "ReloadConfig" and turn == ["turn", True]
    assert out[-1] == {"event": "done", "ok": True, "data": {"contacts": True}}
    assert [e["state"] for e in out if e["event"] == "step"] == ["running", "done"]
    assert install()[-1]["ok"] and install.started == []             # it is there: no password


def test_contacts_install_that_is_cancelled_or_a_dry_run(install):
    out = install(126)
    assert out[-1]["error"]["code"] == "auth-cancelled" and out[-1]["error"]["fix"]["action"] == "contacts-install"
    assert [e["state"] for e in out if e["event"] == "step"] == ["running", "failed"] and len(install.started) == 1
    install(dry_run=True)
    assert [argv[0] for argv in install.started] == ["bash"] and install.started[0][-1] == "--dry-run"


def test_demo_contacts(machine):
    env = {**machine[0], "IOSSTUDIO_DEMO": "ready", "IOSSTUDIO_DEMO_CALLS": "none", "IOSSTUDIO_DEMO_DELAY": "0"}
    status = data(helper_json("calls", "status", env=env))
    assert status["contacts"] and all(r["ok"] for r in status["requirements"]) and len(status["requirements"]) == 5
    assert not needs(data(helper_json("calls", "status", env={**env, "IOSSTUDIO_DEMO_CONTACTS": "not-allowed"})))["sync-contacts"]["ok"]
    env["IOSSTUDIO_DEMO_CONTACTS"] = "unavailable"
    assert not needs(data(helper_json("calls", "status", env=env)))["obex"]["ok"]
    done = events(env, "calls", "contacts", "--install")[-1]
    assert done["event"] == "done" and needs(done["data"])["obex"]["ok"]
    assert not data(helper_json("calls", "contacts", "--off", env=env))["contacts"]
    left = needs(data(helper_json("calls", "status", env=env)))
    assert "obex" in left and "sync-contacts" not in left               # the page can say beforehand what will be installed


# ---------------------------------------------------------------- demo

def test_demo_has_the_same_shape_and_a_working_switch(machine):
    env, _, calls, _ = machine
    real = data(helper_json("calls", "status", env=env))
    calls()
    env = {**env, "IOSSTUDIO_DEMO": "ready"}
    demo = data(helper_json("calls", "status", env=env))
    assert set(demo) == set(real) and not demo["enabled"]
    assert [set(r) for r in demo["requirements"]] == [set(r) for r in real["requirements"]]
    assert data(helper_json("calls", "enable", env=env))["running"]
    assert data(helper_json("calls", "status", env=env))["enabled"]
    assert not data(helper_json("calls", "disable", env=env))["enabled"]
    assert data(helper_json("calls", "status", env={**env, "IOSSTUDIO_DEMO_CALLS": "old-pipewire"}))["requirements"][0]["fix"]
    assert calls() == []
