"""What the calls listener needs is allowed by its own unit. A socket family that the unit forbids fails with the same error
as one that the computer doesn't have, and only under systemd, so nothing but a run under the real limits finds it."""
from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest
from test_calls_listener import ANNA, VCARDS

from iosstudio.features.calls import unit
from support import ROOT
from support.calls import IPHONE, SYSTEM_PYTHON, CallsBus, FakeObex, ListenerProcess, stream, until

# The unit's lines that don't only make sense for a unit file
SKIP = ("Restart=", "RestartSec", "RestartPrevent", "RestartForce", "SuccessExitStatus", "Timeout")
PROPERTIES = [line for line in unit.SERVICE.splitlines() if not line.startswith(("#", *SKIP))]


def test_every_kind_of_socket_is_in_the_unit():
    used = {name for path in (ROOT / "helper/iosstudio/calls").glob("*.py") for name in re.findall(r"\bAF_[A-Z0-9]+\b", path.read_text())}
    [allowed] = [line.partition("=")[2].split() for line in PROPERTIES if line.startswith("RestrictAddressFamilies=")]
    assert {"AF_UNIX", "AF_BLUETOOTH"} <= used <= set(allowed)


def no_user_manager():
    """Skips the test, or fails it where a manager has to be there: CI sets IOSSTUDIO_TESTS_SYSTEMD=required, so that the
    tests under the real systemd can't go missing there without anybody noticing."""
    if os.environ.get("IOSSTUDIO_TESTS_SYSTEMD") == "required":
        raise RuntimeError("no systemd user manager (IOSSTUDIO_TESTS_SYSTEMD=required)")
    pytest.skip("no systemd user manager")


class Systemd:
    """The user's real service manager, only for a unit with a name of its own that is gone afterwards. A process in it gets
    the manager's environment, so everything that names a folder has to be set. conftest.py keeps the real runtime folder
    away from every test; only this class asks for it, by name."""

    def __init__(self):
        runtime = f"/run/user/{os.getuid()}"
        self.env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": runtime, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus"}
        self.name = f"iosstudio-test-{secrets.token_hex(6)}.service"
        if not shutil.which("systemd-run") or self.ctl("show", "-p", "Version").returncode != 0:
            no_user_manager()

    def ctl(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["systemctl", "--user", *args], env=self.env, capture_output=True, text=True, timeout=30)

    def argv(self, argv: list[str], env: dict[str, str]) -> list[str]:
        return ["systemd-run", "--user", "--quiet", "--pipe", "--wait", "--collect", f"--unit={self.name}",
                *(f"--property={line}" for line in PROPERTIES), *(f"--setenv={k}={v}" for k, v in env.items()), "--", *argv]


@pytest.fixture
def systemd():
    systemd = Systemd()
    yield systemd
    systemd.ctl("stop", systemd.name)
    until(lambda: "LoadState=not-found" in systemd.ctl("show", systemd.name, "-p", "LoadState").stdout, "the unit to go")


def test_the_properties_are_really_applied(systemd):
    """Else the test below would prove nothing."""
    code = "import socket\ntry: socket.socket(socket.AF_INET)\nexcept OSError: print('forbidden')"
    r = subprocess.run(systemd.argv(["/usr/bin/python3", "-I", "-c", code], {}), env=systemd.env, capture_output=True, text=True,
                       timeout=60)
    assert r.stdout == "forbidden\n", r


class UnderSystemd(ListenerProcess):
    """sdp.py opens its real socket and stops short of connecting it, so no radio is used."""

    def __init__(self, systemd: Systemd, *args, **kwargs):
        self.systemd = systemd
        super().__init__(*args, **kwargs)

    def start(self) -> None:
        folders = [v for k, v in self.env.items() if k.startswith("XDG_") or k == "HOME"]
        assert len(folders) == 6 and all(v.startswith((str(self.tmp), str(self.runtime))) for v in folders)
        script = self.argv.index("-c") + 1
        plain = "async def channel(_address):                     # never this computer's Bluetooth\n    return 13\n"
        assert plain in self.argv[script]
        self.argv[script] = self.argv[script].replace(plain, """import asyncio
real = sdp.channel
async def ask(_sock):
    return 13
sdp.ask = ask
async def channel(address):
    async def connect(*_):
        pass
    asyncio.get_running_loop().sock_connect = connect
    return await real(address)
""")
        inside = self.env
        self.argv, self.env = self.systemd.argv(self.argv, inside), self.systemd.env
        super().start()

    def stop(self) -> int:
        self.systemd.ctl("stop", self.systemd.name)
        return super().stop()


def test_the_listener_under_its_own_limits(systemd, tmp_path):
    """Contacts, a call, a mute and the popup, all of it with the unit's restrictions."""
    opens = "import socket as s; s.socket(s.AF_BLUETOOTH, s.SOCK_SEQPACKET, s.BTPROTO_L2CAP)"
    if subprocess.run([SYSTEM_PYTHON, "-I", "-c", opens], capture_output=True, timeout=30).returncode:
        pytest.skip("this computer has no Bluetooth sockets, with or without the unit")
    bus = CallsBus()
    obex = listener = None
    try:
        bus.op("bluez", names={IPHONE: "Alex's iPhone"})
        bus.op("service")
        bus.op("connect")
        obex = FakeObex(bus, VCARDS)
        listener = UnderSystemd(systemd, tmp_path, bus, {"phonebook.SETTLE": 0}, [stream(60)])
        c = listener.client()
        c.until(lambda s: s["phones"])
        assert c.command("book-switch", on=True)["ok"]
        c.until(lambda s: s["contacts"] not in ("off", "loading"))
        assert (c.state["contacts"], c.state["book"]) == ("ready", 1), listener.log()
        bus.op("call", State="active", LineIdentification=ANNA)
        c.until(lambda s: s["calls"] and s["calls"][0]["name"] == "Anna Petrosyan")
        bus.op("sound", state="active")
        c.until(lambda s: s["phones"][0]["audio"])
        assert c.command("mute", on=True)["ok"]
        until(listener.pings, "an answer of the popup")
        said = listener.log()
        assert not re.search("limit|failed|Error", said), said
        core = next(line for line in Path(f"/proc/{obex.proc.pid}/limits").read_text().splitlines() if "core file" in line)
        assert core.split()[4] == "0"                       # set from inside the unit
    finally:
        for made in (listener, obex, bus):
            if made:
                made.stop() if made is listener else made.close()
