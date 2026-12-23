"""Where the calls listener's socket is (helper/iosstudio/calls/protocol.py: socket_path). The helper, the listener and
the demo's listener all ask this one function; the popup and the app have the rule again in services/CallSocket.qml, and
tests/qml/test_calls_popup_window.py starts the real popup against it. Here: every case of the rule, also the one that no
window can have (no XDG_RUNTIME_DIR), and that the folder which the listener closes and clears is always one of its own."""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from iosstudio.calls import protocol, server
from iosstudio.calls.phonebook import clear

RUN = f"/run/user/{os.getuid()}"
VARIABLES = ("XDG_RUNTIME_DIR", "IOSSTUDIO_RUNTIME_DIR", "IOSSTUDIO_DEMO", "IOSSTUDIO_DEMO_CALLS")


@pytest.mark.parametrize("env, path", [
    ({"XDG_RUNTIME_DIR": "/x"}, "/x/ios-studio/calls.sock"),
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_DEMO": "ready"}, "/x/ios-studio-demo/calls.sock"),      # a demo keeps out of the
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_DEMO_CALLS": "ring"}, "/x/ios-studio-demo/calls.sock"),  # real listener's folder
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_DEMO": "", "IOSSTUDIO_DEMO_CALLS": ""}, "/x/ios-studio/calls.sock"),
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_RUNTIME_DIR": "/y"}, "/y/ios-studio/calls.sock"),        # a named folder only
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_RUNTIME_DIR": "/y", "IOSSTUDIO_DEMO": "ready"}, "/y/ios-studio-demo/calls.sock"),
    ({"IOSSTUDIO_RUNTIME_DIR": "/y", "IOSSTUDIO_DEMO_CALLS": "ring"}, "/y/ios-studio-demo/calls.sock"),   # replaces the base
    ({"IOSSTUDIO_RUNTIME_DIR": "/y/"}, "/y/ios-studio/calls.sock"),
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_RUNTIME_DIR": ""}, "/x/ios-studio/calls.sock"),          # empty is not set
    ({}, f"{RUN}/ios-studio/calls.sock"),                                                          # where systemd puts it
    ({"XDG_RUNTIME_DIR": ""}, f"{RUN}/ios-studio/calls.sock"),
    ({"IOSSTUDIO_DEMO": "1"}, f"{RUN}/ios-studio-demo/calls.sock"),
])
def test_where_the_socket_is(monkeypatch, env, path):
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert protocol.socket_path() == Path(path)
    assert protocol.demo() is bool(env.get("IOSSTUDIO_DEMO") or env.get("IOSSTUDIO_DEMO_CALLS"))


@pytest.mark.parametrize("demo", ["", "ready"])
def test_a_folder_that_a_variable_names_is_left_as_it_is(monkeypatch, tmp_path, demo):
    """What the listener does to its folder at every start and stop, and `calls disable` after it: close it to everybody
    else, and delete what a crash can leave there. The named folder is somebody's own, with its own things in it."""
    theirs = tmp_path / "named"
    kept = [theirs / "phonebook-0123456789abcdef/family.vcf", theirs / "call-photos/holiday.jpg", theirs / "notes.txt"]
    for file in kept:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("theirs")
    theirs.chmod(0o755)
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("IOSSTUDIO_RUNTIME_DIR", str(theirs))
    monkeypatch.setenv("IOSSTUDIO_DEMO", demo)
    folder = protocol.socket_path().parent
    server.prepare_dir(folder)
    clear(folder)
    assert folder.parent == theirs and stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert all(file.read_text() == "theirs" for file in kept)
    assert stat.S_IMODE(theirs.stat().st_mode) == 0o755
    assert sorted(p.name for p in theirs.iterdir()) == sorted({folder.name, "phonebook-0123456789abcdef", "call-photos", "notes.txt"})
