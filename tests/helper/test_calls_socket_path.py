"""Where the calls listener's socket is (helper/iosstudio/calls/protocol.py: socket_path). The helper, the listener and
the demo's listener all ask this one function; the popup and the app have the rule again in services/CallSocket.qml, and
tests/qml/test_calls_popup_window.py starts the real popup against it. Here: every case of the rule, also the one that no
window can have (no XDG_RUNTIME_DIR)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from iosstudio.calls import protocol

RUN = f"/run/user/{os.getuid()}"


@pytest.mark.parametrize("env, path", [
    ({"XDG_RUNTIME_DIR": "/x"}, "/x/ios-studio/calls.sock"),
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_DEMO": "ready"}, "/x/ios-studio-demo/calls.sock"),      # a demo keeps out of the
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_DEMO_CALLS": "ring"}, "/x/ios-studio-demo/calls.sock"),  # real listener's folder
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_DEMO": "", "IOSSTUDIO_DEMO_CALLS": ""}, "/x/ios-studio/calls.sock"),
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_RUNTIME_DIR": "/y"}, "/y/calls.sock"),                   # a named folder is the
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_RUNTIME_DIR": "/y", "IOSSTUDIO_DEMO": "ready"}, "/y/calls.sock"),   # folder itself
    ({"IOSSTUDIO_RUNTIME_DIR": "/y/"}, "/y/calls.sock"),
    ({"XDG_RUNTIME_DIR": "/x", "IOSSTUDIO_RUNTIME_DIR": ""}, "/x/ios-studio/calls.sock"),          # empty is not set
    ({}, f"{RUN}/ios-studio/calls.sock"),                                                          # where systemd puts it
    ({"XDG_RUNTIME_DIR": ""}, f"{RUN}/ios-studio/calls.sock"),
    ({"IOSSTUDIO_DEMO": "1"}, f"{RUN}/ios-studio-demo/calls.sock"),
])
def test_where_the_socket_is(monkeypatch, env, path):
    for name in ("XDG_RUNTIME_DIR", "IOSSTUDIO_RUNTIME_DIR", "IOSSTUDIO_DEMO", "IOSSTUDIO_DEMO_CALLS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert protocol.socket_path() == Path(path)
    assert protocol.demo() is bool(env.get("IOSSTUDIO_DEMO") or env.get("IOSSTUDIO_DEMO_CALLS"))
