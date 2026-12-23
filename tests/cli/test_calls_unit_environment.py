"""What the two calls units run with, whatever the session left in the service manager's environment
(helper/iosstudio/features/calls/unit.py: tools_path, CLEAN).

PATH: Omarchy's session hands its own PATH to the manager, with folders of the home directory before /usr/bin. A file
there that is named like one of the listener's tools (a version manager's shim, a wrapper script) would run in the
listener, with the caller on its socket and the microphone's switch in its hands. The units name their own PATH.

Switches: with IOSSTUDIO_DEMO in the session the real unit would run the made-up iPhone, and real calls would never show.
The units take every switch of demos and tests out of their environment.

The rules are tested as they are written, and both unit files under the real systemd, with names of their own."""
from __future__ import annotations

import os
import re
import shutil
import subprocess

import pytest
import test_calls_gave_up
import test_calls_unit_limits

from iosstudio.features.calls import unit
from support import ROOT, write_exe
from support.calls import IPHONE, CallsBus, until

KEPT = "IOSSTUDIO_RUNTIME_DIR"          # where the socket is: the app, the helper and the listener have to agree on it
TOOL = "#!/bin/sh\n"


def service(text: str) -> list[str]:
    return test_calls_gave_up.section(text, "Service")


def path_of(line: str) -> list[str]:
    """The folders of an Environment="PATH=…" line, as systemd reads them."""
    assert re.fullmatch(r'Environment="PATH=[^"\\\n]+"', line), line
    return line[len('Environment="PATH='):-1].replace("%%", "%").split(":")


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """(the system's folder, with every tool; a folder of the user's, first in the session's PATH, empty)."""
    system, own = tmp_path / "usr/bin", tmp_path / "home/.local/bin"
    for folder in (system, own):
        folder.mkdir(parents=True)
        folder.chmod(0o755)
    for tool in unit.TOOLS:
        write_exe(system / tool, TOOL)
    monkeypatch.setattr(unit, "SYSTEM_PATH", (str(system),))
    monkeypatch.setenv("PATH", f"{own}:{system}")
    return system, own


# ---------------------------------------------------------------- PATH

def test_the_units_tools_are_the_ones_that_are_started_by_name():
    """A program that the listener starts by name and that isn't in TOOLS would never be looked for outside the system's
    folders."""
    calls = ROOT / "helper/iosstudio/calls"
    code = "".join(file.read_text() for file in [*calls.glob("*.py"), calls.parent / "features/calls/unit.py"])
    named = set(re.findall(r'create_subprocess_exec\(\s*"([\w-]+)"', code)) | set(re.findall(r'which\("([\w-]+)"\)', code))
    named |= set(re.findall(r'\["([\w-]+)", "--user"', code))
    assert {"qs", "setpriv", "pw-dump", "busctl", "systemctl"} <= named <= set(unit.TOOLS), named
    assert all(f'"{tool}"' in code for tool in unit.TOOLS)               # and none is listed that nothing starts


def test_a_file_of_the_users_named_like_a_tool_doesnt_stand_in_for_it(folders):
    system, own = folders
    for tool in unit.TOOLS:
        write_exe(own / tool, TOOL)                                      # all of them, and first in the session's PATH
    assert shutil.which("pw-cli") == str(own / "pw-cli")                 # what the listener ran before
    line = unit.tools_path()
    assert path_of(line) == [str(system)]
    for text in (unit.text(), unit.gave_up_text()):
        assert service(text).count(line) == 1 and sum("PATH=" in entry for entry in service(text)) == 1
    for tool in unit.TOOLS:
        assert shutil.which(tool, path=":".join(path_of(line))) == str(system / tool)


def test_a_tool_that_the_system_lacks_is_found_where_the_user_has_it(folders, monkeypatch):
    """Quickshell that somebody built: its folder comes after the system's, so nothing else in it stands in for a tool."""
    system, own = folders
    (system / "qs").unlink()
    for tool in ("qs", "pw-cli"):
        write_exe(own / tool, TOOL)
    found = path_of(unit.tools_path())
    assert found == [str(system), str(own)]
    assert shutil.which("qs", path=":".join(found)) == str(own / "qs")
    assert shutil.which("pw-cli", path=":".join(found)) == str(system / "pw-cli")
    # The listener writes its unit again after an update, with the unit's PATH as its own: the answer is the same.
    monkeypatch.setenv("PATH", ":".join(found))
    assert path_of(unit.tools_path()) == found


def test_a_tool_that_is_nowhere_adds_nothing(folders):
    system, _own = folders
    (system / "qs").unlink()
    assert path_of(unit.tools_path()) == [str(system)]


@pytest.mark.parametrize("make", ["others can write to it", "its group can write to it", "a quote in its name",
                                  "a backslash in its name", "not a full path"])
def test_a_folder_that_isnt_safe_is_left_out(folders, tmp_path, monkeypatch, make):
    """Then the popup can't be started, and the listener says so with a notification: better than a program that
    anybody could have put there, or a unit file that systemd can't read."""
    system, _own = folders
    (system / "qs").unlink()
    name = {"a quote in its name": 'my "tools"', "a backslash in its name": "my\\tools"}.get(make, "tools")
    odd = tmp_path / name
    odd.mkdir()
    odd.chmod({"others can write to it": 0o777, "its group can write to it": 0o775}.get(make, 0o755))
    write_exe(odd / "qs", TOOL)
    if make == "not a full path":
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("PATH", f"tools:{system}")
    else:
        monkeypatch.setenv("PATH", f"{odd}:{system}")
    assert shutil.which("qs")                                            # the session would find it
    assert path_of(unit.tools_path()) == [str(system)]


def test_the_systems_folders_come_first_on_this_computer_too():
    """Not made up: what `calls enable` writes here, with this test run's PATH."""
    assert path_of(unit.tools_path())[:3] == ["/usr/local/bin", "/usr/bin", "/bin"] == list(unit.SYSTEM_PATH)


# ---------------------------------------------------------------- the switches of demos and tests

def unset(text: str) -> set[str]:
    [line] = [line for line in text.splitlines() if line.startswith("UnsetEnvironment=")]
    return set(line.partition("=")[2].split())


def test_every_switch_that_the_units_code_reads_is_taken_out():
    """Every IOSSTUDIO_ variable in the code that the two units can load: the listener, this group's commands and core/.
    And in the popup, which the listener starts with its own environment. A new switch has to be added to the units."""
    helper = ROOT / "helper/iosstudio"
    python = [*(helper / "calls").glob("*.py"), *(helper / "features/calls").glob("*.py"), *(helper / "core").glob("*.py")]
    read = {name for file in python for name in re.findall(r"\bIOSSTUDIO_[A-Z0-9_]+\b", file.read_text())}
    qml = [ROOT / "calls.qml", *(ROOT / "components/calls").glob("*.qml"), *(ROOT / "components/common").glob("*.qml"),
           *(ROOT / "core").glob("*.qml"), *(ROOT / "services").glob("Call*.qml")]
    popup = {name for file in qml for name in re.findall(r'env\("(IOSSTUDIO_[A-Z0-9_]+)"\)', file.read_text())}
    assert len(python) > 30 and len(qml) > 10 and KEPT in read and KEPT in popup
    for text in (unit.SERVICE, unit.GAVE_UP_SERVICE, unit.text(), unit.gave_up_text()):
        assert unset(text) == read - {KEPT}
        assert popup <= unset(text) | {KEPT}
    assert {"IOSSTUDIO_DEMO", "IOSSTUDIO_DEMO_CALLS", "IOSSTUDIO_DEMO_CONTACTS", "IOSSTUDIO_DEMO_POPUP"} <= unset(unit.SERVICE)


# ---------------------------------------------------------------- under the real systemd

@pytest.fixture
def systemd():
    systemd = test_calls_gave_up.Systemd()
    yield systemd
    systemd.remove()


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
def test_systemd_reads_both_units_with_a_folder_of_any_name(folders, tmp_path, monkeypatch):
    system, _own = folders
    (system / "qs").unlink()
    odd = tmp_path / "my $tools 100% 'here'"
    odd.mkdir()
    odd.chmod(0o755)
    write_exe(odd / "qs", TOOL)
    monkeypatch.setenv("PATH", f"{odd}:{system}")
    assert path_of(unit.tools_path()) == [str(system), str(odd)]
    (tmp_path / "units").mkdir()
    files = [tmp_path / "units" / unit.UNIT, tmp_path / "units" / unit.GAVE_UP]
    files[0].write_text(unit.text())
    files[1].write_text(unit.gave_up_text())
    r = subprocess.run(["systemd-analyze", "--user", "verify", "--man=no", *map(str, files)], capture_output=True, text=True,
                       timeout=60, env={**os.environ, "PATH": "/usr/bin:/bin", "SYSTEMD_UNIT_PATH": f"{tmp_path / 'units'}:"})
    assert r.returncode == 0 and "ios-studio-calls" not in r.stderr, r.stderr


# What a unit's process finds: its environment, one variable per line, written whole.
SHOWS = """#!/bin/sh
/usr/bin/env > "{out}.new" && /usr/bin/mv "{out}.new" "{out}"
"""
# What a session could have left in the manager's environment, here as the unit's own lines: UnsetEnvironment= is applied
# after everything else, wherever a variable comes from.
LEFT = {"IOSSTUDIO_DEMO": "ready", "IOSSTUDIO_DEMO_CALLS": "incoming", "IOSSTUDIO_DEMO_CONTACTS": "not-allowed",
        "IOSSTUDIO_DEMO_POPUP": "1", "IOSSTUDIO_DEMO_DELAY": "0", "IOSSTUDIO_CALLS_STATUS_TIMEOUT": "60",
        "IOSSTUDIO_CALLS_COMMAND_TIMEOUT": "60", "IOSSTUDIO_PORTAL_PYTHON": "/nonexistent", KEPT: "/somewhere"}


def test_both_units_run_with_their_own_path_and_without_the_switches(systemd, folders, tmp_path, monkeypatch):
    """Both files as `calls enable` writes them, with only this changed: their names, a program that writes down its
    environment instead of the listener, and the switches set. The folder's name has what a unit file reads specially."""
    system, _own = folders
    (system / "qs").unlink()
    odd = tmp_path / "my $HOME 100% tools"
    odd.mkdir()
    odd.chmod(0o755)
    write_exe(odd / "qs", TOOL)
    monkeypatch.setenv("PATH", f"{odd}:{system}")
    assert LEFT.keys() - {KEPT} == unset(unit.SERVICE)
    outs = tmp_path / "listener.env", tmp_path / "gave-up.env"
    texts = []
    for text, out in zip((unit.text(), unit.gave_up_text()), outs):
        [start] = [line for line in text.splitlines() if line.startswith("ExecStart=")]
        script = write_exe(out.with_suffix(".sh"), SHOWS.format(out=out))
        left = "".join(f"Environment={name}={value}\n" for name, value in LEFT.items())
        text = text.replace(start, f"ExecStart={script}\n{left}".rstrip("\n")).replace("Type=notify", "Type=oneshot")
        texts.append(text.replace(f"OnFailure={unit.GAVE_UP}\n", "").replace("Restart=on-failure\n", ""))
        assert str(script) in texts[-1] and "IOSSTUDIO_DEMO=ready" in texts[-1] and "UnsetEnvironment=" in texts[-1]
    systemd.write(*texts)
    for name, out in zip(systemd.names, outs):
        started = systemd.ctl("start", name)
        assert started.returncode == 0, started.stderr
        until(out.exists, "the unit's program to write down its environment")
        env = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
        assert env["PATH"] == f"{system}:{odd}"                          # not the manager's own
        assert {name: value for name, value in env.items() if name.startswith("IOSSTUDIO_")} == {KEPT: "/somewhere"}


class RealUnderSystemd(test_calls_unit_limits.UnderSystemd):
    """Started with a demo's switch in its environment; where it listens is where the real one does."""

    def start(self) -> None:
        self.runtime = self.base / "ios-studio"
        self.runtime.mkdir(mode=0o700, exist_ok=True)
        self.socket = self.runtime / "calls.sock"
        super().start()


@pytest.fixture
def transient():
    systemd = test_calls_unit_limits.Systemd()
    yield systemd
    systemd.ctl("stop", systemd.name)
    until(lambda: "LoadState=not-found" in systemd.ctl("show", systemd.name, "-p", "LoadState").stdout, "the unit to go")


def test_the_listener_under_its_unit_is_the_real_one_whatever_the_session_says(transient, tmp_path):
    """IOSSTUDIO_DEMO_CALLS=incoming would make it a demo with a call that rings. Under the unit's own settings it takes
    the bus (the test's), finds the iPhone that is there, and has no call."""
    assert any(line.startswith("UnsetEnvironment=") for line in test_calls_unit_limits.PROPERTIES)
    bus = CallsBus()
    listener = None
    try:
        bus.op("bluez", names={IPHONE: "The bus's iPhone"})
        bus.op("service")
        bus.op("connect")
        listener = RealUnderSystemd(transient, tmp_path, bus, IOSSTUDIO_DEMO_CALLS="incoming", IOSSTUDIO_DEMO="ready")
        client = listener.client()
        state = client.until(lambda s: [phone["name"] for phone in s["phones"]] == ["The bus's iPhone"])
        assert state["service"] == "ready" and state["calls"] == []
        assert list((listener.base / "ios-studio-demo").iterdir()) == []
    finally:
        if listener:
            listener.stop()
        bus.close()

