"""What the helper's `calls` commands load. The Calls page and the Settings section wait for `calls status` when they
open, and most of a helper call is Python importing: the listener's own code (asyncio for its phonebook, the parser of
vCards, the model of phones and calls) has no business in it.

Each command runs in a fresh Python as bin/iosstudio-helper runs it, with a stand-in for systemctl and busctl, and says
which modules it had loaded when it ended. A count of names: no time is measured here.
"""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from support import ROOT, isolated_env, write_exe

# helper/run.py, and at the end the names of everything that was imported
PROBE = """
import atexit, json, runpy, sys
helper, out, *command = sys.argv[1:]
atexit.register(lambda: open(out, "w").write(json.dumps(sorted(sys.modules))))
sys.path.insert(0, helper)
sys.argv = [helper + "/run.py", *command]
runpy.run_module("iosstudio", run_name="__main__", alter_sys=True)
"""
SYSTEMCTL = """#!/bin/sh
case "$2" in
  show) echo UnitFileState=enabled; echo ActiveState=inactive ;;
esac
"""
# asyncio with what it brings, and the listener's modules that need it or are only the listener's
LISTENERS = {"asyncio", "concurrent.futures", "logging", "ssl", "iosstudio.calls.phonebook", "iosstudio.calls.contacts",
             "iosstudio.calls.model", "iosstudio.calls.lists", "iosstudio.calls.sdp", "iosstudio.calls.listener"}
# the build machinery, which the units' quoting rules once lived with (now core/unitfile.py)
PROJECTS = {"iosstudio.features.projects", "iosstudio.features.projects.renew", "iosstudio.features.projects.build",
            "iosstudio.features.projects.store"}


@pytest.fixture
def loaded(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    write_exe(tools / "systemctl", SYSTEMCTL)
    write_exe(tools / "busctl", "#!/bin/sh\necho 'b true'\n")
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)

    def run(*command: str, **env: str) -> set[str]:
        out = tmp_path / "modules.json"
        done = subprocess.run(
            [sys.executable, "-I", "-c", PROBE, str(ROOT / "helper"), str(out), *command], capture_output=True, text=True,
            timeout=60, env=isolated_env(tmp_path, PATH=f"{tools}:/usr/bin:/bin", IOSSTUDIO_RUNTIME_DIR=str(runtime), **env))
        assert json.loads(done.stdout.splitlines()[-1])["ok"], done.stdout + done.stderr
        return set(json.loads(out.read_text()))
    return run


@pytest.mark.parametrize("action", ["status", "enable", "restart", "refresh", "disable"])
def test_a_calls_command_loads_nothing_of_the_listener_or_of_projects(loaded, action):
    if action in ("restart", "refresh", "disable"):
        loaded("calls", "enable")                          # there is something to start again, and to turn off
    modules = loaded("calls", action)
    assert "iosstudio.features.calls.unit" in modules       # the command's own code did run
    assert sorted(modules & (LISTENERS | PROJECTS)) == []


def test_the_status_of_a_demo_loads_nothing_of_the_listener(loaded):
    modules = loaded("calls", "status", IOSSTUDIO_DEMO="1")
    assert "iosstudio.demo.calls_demo" in modules
    assert sorted(modules & LISTENERS) == []


def test_turning_calls_off_still_deletes_what_a_listener_left(loaded, tmp_path):
    """The one thing the commands needed the phonebook's module for."""
    loaded("calls", "enable")
    folder = tmp_path / "run/ios-studio"                   # the listener's own, in the folder that the variable names
    photos, transfer, times = folder / "call-photos", folder / "phonebook-0123456789abcdef", folder / "call-times.json"
    photos.mkdir(parents=True)
    transfer.mkdir()
    for file in (photos / "placeholder.jpg", transfer / "pb.vcf", times):
        file.write_bytes(b"placeholder")
    loaded("calls", "disable")
    assert not photos.exists() and not transfer.exists() and not times.exists()
