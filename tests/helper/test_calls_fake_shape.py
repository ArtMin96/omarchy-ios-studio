"""The stand-in for the calls listener (tests/support/calls_socket.py) says what the real one says: the same fields, of the
same kind, on the same kind of line. The popup's own window is tested against the stand-in, and whoever tries the popup by
hand uses it: a field the real listener sends and the stand-in doesn't would never be seen by either."""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys

from iosstudio.calls import protocol
from iosstudio.calls.model import State
from iosstudio.calls.server import Server
from support import ROOT, headless
from support.calls import WAIT, until
from support.calls_socket import PHONE, CallsSocket, call, scenes

AG = "/org/pipewire/Telephony/ag1"


def real_line() -> dict:
    """A state line of the real listener with one iPhone and one call, as it goes over the socket."""
    state = State()
    state.add_phone(AG)
    state.add_call(f"{AG}/call1", {"State": "incoming"})

    async def handle(_msg, _client):
        return {}
    return json.loads(Server(protocol.socket_path(), state.public, handle).state_line())


def kinds(fields: dict) -> dict:
    return {name: type(value) for name, value in fields.items()}


def test_the_stand_in_has_the_fields_of_the_real_state(tmp_path):
    real = real_line()
    stand_in = CallsSocket(tmp_path / "calls.sock")
    stand_in.set(calls=scenes()["ring"])
    said = json.loads(stand_in._line())
    assert set(said) == set(real)
    assert kinds({k: v for k, v in said.items() if k not in ("phones", "calls")}) == kinds(
        {k: v for k, v in real.items() if k not in ("phones", "calls")})
    assert kinds(said["phones"][0]) == kinds(real["phones"][0]) and kinds(PHONE) == kinds(real["phones"][0])
    assert set(said["calls"][0]) == set(real["calls"][0])


def test_every_made_up_call_has_the_fields_of_a_real_one():
    real = set(real_line()["calls"][0])
    for name, calls in scenes(photo="/a.png", photo2="/b.png").items():
        for made in calls:
            assert set(made) == real, name
    assert set(call("c1", "dialing", number="+15550100")) == real


def test_run_by_hand_it_is_where_the_popup_looks():
    """`python3 tests/support/calls_socket.py`: a demo has a folder of its own, and the stand-in follows the helper's rule."""
    runtime = headless.short_folder("s")
    path = runtime / "ios-studio-demo/calls.sock"
    env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": str(runtime), "IOSSTUDIO_DEMO": "ready"}
    proc = subprocess.Popen([sys.executable, "-I", str(ROOT / "tests/support/calls_socket.py")], env=env, text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def served() -> socket.socket | None:
            assert proc.poll() is None, "the stand-in ended"
            client = socket.socket(socket.AF_UNIX)
            try:
                client.connect(str(path))
            except OSError:
                client.close()
                return None
            return client
        with until(served, "the stand-in at the demo's socket") as client, client.makefile("rb") as lines:
            client.settimeout(WAIT)
            assert set(json.loads(lines.readline())) == set(real_line())
    finally:
        proc.stdin.write("quit\n")
        proc.stdin.close()
        try:
            assert proc.wait(WAIT) == 0
        finally:
            proc.kill()
            proc.wait()
            shutil.rmtree(runtime, ignore_errors=True)
