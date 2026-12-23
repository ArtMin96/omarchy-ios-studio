"""No test reaches the real root or the user's D-Bus (support/real_system.py, IOSSTUDIO_NO_ROOT). The pkexec here is
always support/fake_root.py's stand-in, called by its absolute path."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

import pytest

from iosstudio.core import appdirs
from iosstudio.core.output import HelperError
from iosstudio.features.setup import runtime as rt
from support import real_system
from support.fake_root import FakeRoot

SHOW = [sys.executable, "-c", "import json, os; print(json.dumps(dict(os.environ)))"]


@pytest.fixture
def root(tmp_path, monkeypatch):
    return FakeRoot(tmp_path, monkeypatch)


def test_run_root_refuses_before_anything_starts(root, monkeypatch):
    def started(*_args, **_kwargs):
        raise AssertionError("something was started")
    rt.run_root(["--udev-trigger"], "usbmuxd", "Configuring the USB service")
    assert root.read("pkexec.argv")                          # the stand-in works, so the refusal below means something
    (root.system / "pkexec.argv").unlink()
    monkeypatch.setenv("IOSSTUDIO_NO_ROOT", "1")
    with monkeypatch.context() as m:
        m.setattr(rt, "run_stream", started)
        m.setattr(rt.subproc, "run_cmd", started)
        with pytest.raises(HelperError) as err:
            rt.run_root(["--packages", "zip"], "packages", "System packages")
    assert err.value.code == "no-root" and not root.read("pkexec.argv")


@pytest.mark.parametrize("env", [None, {}, {"PATH": "/usr/bin"}])
def test_every_process_gets_the_guard(env, monkeypatch):
    for name in real_system.GUARD:
        monkeypatch.delenv(name)                             # as mock.patch.dict(os.environ, …, clear=True) does
    out = json.loads(subprocess.run(SHOW, env=env, capture_output=True, check=True).stdout)

    async def in_asyncio() -> bytes:
        proc = await asyncio.create_subprocess_exec(*SHOW, env=env, stdout=subprocess.PIPE)
        return (await proc.communicate())[0]
    for seen in (out, json.loads(asyncio.run(in_asyncio()))):
        assert {k: seen.get(k) for k in real_system.GUARD} == real_system.GUARD


def test_this_process_is_guarded_and_a_private_bus_wins():
    assert {k: os.environ[k] for k in real_system.GUARD} == real_system.GUARD
    own = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/mine"}
    out = subprocess.run(SHOW, env=own, capture_output=True, check=True).stdout
    assert json.loads(out)["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/tmp/mine"


def test_the_systems_pkexec_is_told_from_a_stand_in(root):
    """Asks only; nothing is started, so a broken check can't open a password prompt."""
    fakes = {"PATH": f"{root.system}/bin:/usr/bin"}
    assert not real_system.is_real_root([str(root.pkexec), "true"], {"PATH": "/usr/bin"})
    assert not real_system.is_real_root(["pkexec", "true"], fakes)
    assert real_system.is_real_root(["/usr/bin/pkexec", "true"], fakes)
    assert not real_system.is_real_root(["ls", "sudo"], fakes)
    assert not real_system.is_real_root(["env", "A=1", "pkexec", "true"], fakes)


@pytest.mark.parametrize("command", [
    ["env", "pkexec", "true"], ["env", "-i", "A=1", "/usr/bin/pkexec", "true"], ["timeout", "5", "pkexec", "true"],
    ["bash", "-c", "cd /; pkexec true"], ["/bin/sh", "-ec", "true&&pkexec"], ["setsid", "timeout", "5", "sh", "-c", "pkexec true"],
    ["nice", "-n", "5", "pkexec"], ["xargs", "pkexec"], "true; pkexec true"])
def test_a_wrapped_root_program_is_recognised(command, monkeypatch):
    monkeypatch.setattr(real_system, "_which", lambda word, path=None: f"/usr/bin/{os.path.basename(word)}")   # CI has no pkexec
    assert real_system.is_real_root(command, {"PATH": "/usr/bin"}, shell=isinstance(command, str)) == "become root"


@pytest.mark.skipif(not os.path.exists("/usr/bin/swift"), reason="needs /usr/bin/swift")
def test_the_users_swift_sdks_are_not_changed():
    path = {"PATH": "/usr/bin"}
    for command in (["/usr/bin/swift", "sdk", "remove", "darwin"], ["env", "swift", "sdk", "install", "x"]):
        assert real_system.is_real_root(command, path)
    assert not real_system.is_real_root(["swift", "sdk", "list"], path)
    assert not real_system.is_real_root(["swift", "sdk", "install", "x", "--swift-sdks-path", "/tmp/x"], path)


def test_nothing_a_test_starts_can_gain_rights():
    """Whatever is_real_root() doesn't recognise. `no_new_privs` in /proc is what the kernel goes by."""
    seen = subprocess.run(["sh", "-c", "grep NoNewPrivs /proc/self/status"], capture_output=True, text=True).stdout
    assert seen.split() == ["NoNewPrivs:", "1"]


def test_home_is_the_runs_own():
    home = os.environ["HOME"]
    assert home == real_system.GUARD["HOME"] != str(real_system.real_home())
    assert str(appdirs.HOME) == home
    out = subprocess.run(["sh", "-c", "echo ~"], env={"PATH": "/usr/bin"}, capture_output=True, text=True).stdout
    assert out.strip() == home
