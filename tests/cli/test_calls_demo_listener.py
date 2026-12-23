"""Plain demo mode (`ios-studio --demo`, IOSSTUDIO_DEMO alone) has calls that work: turning them on starts the demo's
listener, turning them off ends it, and it never outlives the program that turned it on. The helper and the listener are the
real programs, in folders of the test."""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from iosstudio.demo import calls_demo
from support import HELPER, ROOT, helper_json, isolated_env
from support.calls import Client, ListenerProcess, alive, until
from support.short_dir import short_dir

BACK = {"label": "Open Settings", "page": "settings", "section": "calls"}
NOT_STARTED = {"code": "systemd", "message": "The background service for calls didn't start.", "fix": BACK}

# A program that starts the helper as the app does, as its own child, and has ended before the helper looks for it. Its
# child waits for exactly that end, and only then becomes the helper: nothing here depends on who is faster.
GONE = """
import os, select, sys
app = os.pidfd_open(os.getpid())                 # the child's copy can be read once this process has ended
if os.fork():
    os._exit(0)
select.select([app], [], [])
os.execv(sys.argv[1], sys.argv[1:])
"""


def listener_at(folder: Path) -> int | None:
    """The pid of whoever listens at the folder's calls.sock."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.connect(str(folder / "calls.sock"))
        except OSError:
            return None
        return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]


def started_by_the_helper(pid: int) -> bool:
    return calls_demo.MODULE.encode() in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")


@pytest.fixture
def demo(tmp_path):
    """A demo with nothing set but IOSSTUDIO_DEMO, in folders of its own: (environment, the folder of its socket)."""
    base = short_dir("d-")                                              # of this test run, and short: a socket goes there
    folder = base / "ios-studio-demo"                                   # a demo's own folder in it
    env = isolated_env(tmp_path, IOSSTUDIO_DEMO="ready", IOSSTUDIO_RUNTIME_DIR=str(base), PATH="/usr/bin:/bin")
    env.pop("IOSSTUDIO_DEMO_CALLS", None)
    yield env, folder
    left = listener_at(folder)
    if left and started_by_the_helper(left):                             # a test that failed half-way
        os.kill(left, signal.SIGKILL)
    shutil.rmtree(base, ignore_errors=True)


def data(reply) -> dict:
    assert reply["ok"], reply
    return reply["data"]


def left_alone(env: dict, *args: str) -> dict:
    """What the helper answers when the program that started it has ended already."""
    app = subprocess.Popen([sys.executable, "-c", GONE, str(HELPER), *args], env=env, text=True, start_new_session=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        out, _ = app.communicate(timeout=60)                             # to the end of the output: the helper has ended
    except subprocess.TimeoutExpired:
        os.killpg(app.pid, signal.SIGKILL)                               # the helper: it is still of the app's group
        app.communicate()
        raise
    return json.loads(out.splitlines()[-1])


def test_turning_calls_on_starts_the_demos_listener_and_off_ends_it(demo):
    env, folder = demo
    off = data(helper_json("calls", "status", env=env))
    assert (off["enabled"], off["running"]) == (False, False) and listener_at(folder) is None
    on = data(helper_json("calls", "enable", env=env))                  # it returns: the listener keeps nothing of it open
    assert (on["enabled"], on["running"]) == (True, True) and set(on) == set(off)
    pid = listener_at(folder)
    assert pid and started_by_the_helper(pid) and os.getsid(pid) == pid  # a process of its own
    client = Client(folder / "calls.sock")
    try:
        first = client.until(lambda s: s["phones"])                     # the made-up iPhone, as with a listener started by hand
        assert (first["service"], first["iphone"], first["calls"], first["contacts"]) == ("ready", "ready", [], "off")
        assert data(helper_json("calls", "contacts", "--on", env=env))["contacts"] is True
        client.until(lambda s: s["contacts"] == "ready")
        listed = client.command("contacts", query="", offset=0, limit=5)
        assert listed["ok"] and len(listed["items"]) == 5
    finally:
        client.close()
    assert data(helper_json("calls", "enable", env=env))["running"] and listener_at(folder) == pid       # the same one
    gone = data(helper_json("calls", "disable", env=env))
    assert (gone["enabled"], gone["running"]) == (False, False)
    assert not alive(pid) and not (folder / "calls.sock").exists()       # it had ended when `disable` answered
    assert data(helper_json("calls", "status", env=env))["running"] is False and listener_at(folder) is None


def test_it_ends_with_the_program_that_turned_calls_on(demo):
    """The app, when its window closes: here a shell that waits for a line."""
    env, folder = demo
    owner = subprocess.Popen(["/bin/sh", "-c", f'"{HELPER}" calls enable >/dev/null; read line'], env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        pid = until(lambda: listener_at(folder), "the listener")
        assert alive(pid) and alive(owner.pid)
        owner.stdin.close()                                              # the shell ends
        owner.wait(15)
        until(lambda: not alive(pid), "the listener to end with its owner")
        assert not (folder / "calls.sock").exists()                      # in its own time: it cleaned up
    finally:
        owner.kill()
        owner.wait()


@pytest.mark.parametrize("asked", ["enable", "status"])
def test_nothing_is_started_for_a_program_that_has_ended(demo, asked):
    """The app closes while its helper still runs. That helper's parent is then the process that adopts what programs leave
    behind, and that one lives as long as the login: a listener that ended with it would stay."""
    env, folder = demo
    if asked == "status":                                                # the switch is on, from an earlier session
        data(helper_json("calls", "enable", env=env))
        earlier = listener_at(folder)
        os.kill(earlier, signal.SIGKILL)
        until(lambda: not alive(earlier), "the listener to be gone")
    reply = left_alone(env, "calls", asked)
    assert listener_at(folder) is None
    if asked == "enable":
        assert not reply["ok"] and reply["error"] == NOT_STARTED
    else:
        assert (data(reply)["enabled"], data(reply)["running"]) == (True, False)


def test_its_owner_is_one_process_and_no_later_one_with_that_pid(demo):
    """A pid alone is given to another process once its own has ended. The owner is named by when it started too."""
    env, folder = demo
    argv = [sys.executable, "-I", str(ROOT / "helper/run.py"), calls_demo.MODULE, str(os.getpid())]
    quiet = {"env": env, "timeout": 60, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    assert subprocess.run([*argv, "1"], **quiet).returncode == 1 and listener_at(folder) is None
    assert subprocess.run([*argv, calls_demo.started(os.getpid())], **quiet).returncode == 0
    pid = listener_at(folder)
    assert pid and started_by_the_helper(pid)
    data(helper_json("calls", "disable", env=env))
    assert not alive(pid) and listener_at(folder) is None


def test_a_switch_that_is_on_means_a_listener_that_runs(demo):
    """As after a login: `calls status` is the first thing the app asks. Before the switch was ever turned on nothing starts,
    whatever the demo's scenario says."""
    env, folder = demo
    scenario = {**env, "IOSSTUDIO_DEMO_CALLS": "none"}                   # calls count as on, nobody turned them on
    asked = data(helper_json("calls", "status", env=scenario))
    assert (asked["enabled"], asked["running"]) == (True, False) and listener_at(folder) is None
    data(helper_json("calls", "enable", env=env))
    first = listener_at(folder)
    os.kill(first, signal.SIGKILL)                                       # the demo of an earlier session is long gone
    until(lambda: not alive(first), "the listener to be gone")
    assert data(helper_json("calls", "status", env=env))["running"] is True
    again = listener_at(folder)
    assert again and again != first and started_by_the_helper(again)
    data(helper_json("calls", "disable", env=env))
    assert data(helper_json("calls", "status", env=env))["running"] is False and listener_at(folder) is None


def test_a_listener_that_was_started_by_hand_is_used_and_left_alone(demo, tmp_path):
    env, _folder = demo
    (tmp_path / "hand").mkdir()
    listener = ListenerProcess(tmp_path / "hand", None, IOSSTUDIO_DEMO="ready")
    try:
        env = {**env, "IOSSTUDIO_RUNTIME_DIR": str(listener.base)}
        assert data(helper_json("calls", "status", env=env))["running"] is False        # it is there, the switch is off
        assert data(helper_json("calls", "enable", env=env))["running"] is True
        assert listener_at(listener.runtime) == listener.proc.pid
        assert data(helper_json("calls", "disable", env=env))["enabled"] is False
        assert listener.proc.poll() is None and listener_at(listener.runtime) == listener.proc.pid
    finally:
        assert listener.stop() == 0


def test_a_demo_listener_that_cant_start_says_what_the_real_one_says(demo, tmp_path):
    env, _folder = demo
    env = {**env, "IOSSTUDIO_RUNTIME_DIR": str(tmp_path / ("far" * 40))}  # no socket's name can be that long
    reply = helper_json("calls", "enable", env=env)
    assert not reply["ok"] and reply["error"] == NOT_STARTED
    after = data(helper_json("calls", "status", env=env))                # on, and not running: the page offers to start it
    assert (after["enabled"], after["running"]) == (True, False)
    assert data(helper_json("calls", "disable", env=env))["enabled"] is False
