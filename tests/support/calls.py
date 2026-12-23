"""Test helpers for phone calls: a private bus with fake_telephony.py, the real listener as a process on it, a client of
its socket, and stand-ins for qs, pw-dump and pw-cli. Nothing reaches the session's own bus, sound or desktop."""
from __future__ import annotations

import contextlib
import json
import os
import select
import shutil
import socket
import subprocess
import time
import unittest
from pathlib import Path

from support import ROOT, write_exe
from support.fake_desktop_bus import CONFIG, SYSTEM_PYTHON, has_pygobject
from support.short_dir import short_dir

IPHONE = "AA:BB:CC:DD:EE:FF"
WAIT = 15        # seconds: an upper bound for a slow machine
# Limits of the listener that a step which works has to stay under (2 s for PipeWire to confirm a mute, 3 s for pw-cli):
# as long as WAIT here, so that a busy computer is no failure. A test of what happens at such a limit sets its own.
PATIENT = {"mic.CONFIRM": float(WAIT), "mic.TOOL_TIMEOUT": float(WAIT)}

# The listener as the unit starts it, with shorter waits where a test needs them (module.name=value arguments).
RUN = """
import importlib, runpy, sys
sys.path.insert(0, sys.argv.pop(1))
from iosstudio.calls import sdp
async def channel(_address):                     # never this computer's Bluetooth
    return 13
sdp.channel = channel
while len(sys.argv) > 1:
    name, _, value = sys.argv.pop(1).partition("=")
    module, _, attr = name.rpartition(".")
    setattr(importlib.import_module("iosstudio.calls." + module), attr, float(value))
runpy.run_module("iosstudio.calls.listener", run_name="__main__", alter_sys=True)
"""

# The popup: it follows the state and answers pings (docs/calls-protocol.md). Files in $FAKE_QS say how it misbehaves.
QS = f"""#!{SYSTEM_PYTHON} -I
import json, os, resource, select, signal, socket, subprocess, sys
folder = os.environ["FAKE_QS"]
def told(name):
    return os.path.exists(os.path.join(folder, name))
with open(folder + "/env", "w") as f:
    f.write("".join(sorted(k + "=" + v + "\\n" for k, v in os.environ.items() if k.startswith(("QS_", "IOSSTUDIO_RUNTIME")))))
with open(folder + "/started", "a") as f:
    f.write(" ".join([str(os.getpid()), *sys.argv[1:]]) + "\\n")
print("a line the popup prints, with +37499000000 in it", flush=True)
if told("family"):
    subprocess.Popen(["sleep", "600"])
if told("segfault"):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    signal.signal(signal.SIGSEGV, signal.SIG_DFL)
    os.kill(os.getpid(), signal.SIGSEGV)
if told("stubborn"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
sock, seq, data = None, -1, b""
if not told("alone"):
    sock = socket.socket(socket.AF_UNIX)
    demo = os.environ.get("IOSSTUDIO_DEMO") or os.environ.get("IOSSTUDIO_DEMO_CALLS")       # services/CallSocket.qml's rule
    sock.connect(os.environ["IOSSTUDIO_RUNTIME_DIR"] + ("/ios-studio-demo" if demo else "/ios-studio") + "/calls.sock")
while True:
    if told("exit"):
        os._exit(int(open(folder + "/exit").read()))
    if not select.select([sock] if sock else [], [], [], 0.02)[0]:
        continue
    chunk = sock.recv(65536)
    if not chunk:
        sock = None
    *lines, data = (data + chunk).split(b"\\n")
    for msg in map(json.loads, lines):
        if msg.get("event") == "state":
            with open(folder + "/calls.new", "w") as f:         # how many calls the popup knows of
                f.write(str(len(msg["calls"])))
            os.replace(folder + "/calls.new", folder + "/calls")
        if msg.get("event") == "state" and not told("stale"):
            seq = msg["seq"]
        elif msg.get("event") == "ping":
            with open(folder + "/pings", "a") as f:
                f.write(".")
            sock.sendall(json.dumps(dict(id=1, cmd="alive", seq=seq)).encode() + b"\\n")
"""

# The real one, for a test with a compositor (support/headless.py).
REAL_QS = """#!/bin/sh
echo "$$ $*" >> "$FAKE_QS/started"
exec /usr/bin/qs "$@"
"""

# pw-dump and pw-cli over one JSON file: {"streams": [pw-dump objects], "deaf": bool}. After every print pw-dump writes
# {node: mute} of what it has printed to $FAKE_PW.dumped, for reported().
PW = f"""#!{SYSTEM_PYTHON} -I
import json, os, sys
path = os.environ["FAKE_PW"]
state = json.load(open(path))
if os.path.basename(sys.argv[0]) == "pw-dump":
    assert sys.argv[1:] == ["-N", "-m"]
    import time
    parent, known = os.getppid(), None
    while os.getppid() == parent:                # as the unit's cgroup ends it with a listener that crashed
        now = {{o["id"]: o for o in json.load(open(path))["streams"]}}
        if now != known:
            gone = [{{"id": i, "info": None}} for i in known or () if i not in now]
            changed = [o for i, o in now.items() if o != (known or {{}}).get(i)]
            for some in ([*changed],) if known is None else [[o] for o in gone + changed]:
                print(json.dumps(some, indent=2).replace("[]", "[\\n]"), flush=True)
            known = now
            with open(path + ".dumped.new", "w") as f:
                json.dump({{i: o["info"]["params"]["Props"][0]["mute"] for i, o in now.items()}}, f)
            os.replace(path + ".dumped.new", path + ".dumped")
        time.sleep(0.01)
    sys.exit()
_set, node, _props, value = sys.argv[1:]
state.setdefault("sets", []).append([int(node), value])
if not state.get("deaf"):
    for obj in state["streams"]:
        if obj["id"] == int(node):
            props = obj["info"]["params"]["Props"][0]
            lock = props["params"].index("channelmix.lock-volumes") + 1
            if "lock-volumes" in value:
                props["params"][lock] = "true ]" in value
                props["softMute"] = "softMute: true" in value
            else:
                props["mute"] = "true" in value
tmp = path + ".tmp"
json.dump(state, open(tmp, "w"))
os.replace(tmp, path)
"""


def stream(node: int, address: str = IPHONE, media_class: str = "Stream/Input/Audio", muted: bool = False,
           profile: str = "headset-audio-gateway", user_mute: bool = False) -> dict:
    """A node as pw-dump prints it (PipeWire 1.6.12, the parts that matter)."""
    return {"id": node, "type": "PipeWire:Interface:Node", "info": {
        "props": {"api.bluez5.address": address, "api.bluez5.profile": profile, "media.class": media_class},
        "params": {"Props": [{"volume": 1.0, "mute": user_mute, "channelVolumes": [1.0], "softMute": muted,
                              "params": ["channelmix.disable", False, "channelmix.lock-volumes", muted]}]}}}


def until(check, what: str, timeout: float = WAIT):
    """Poll `check` until it gives something true, and return that."""
    end = time.monotonic() + timeout
    while not (value := check()):
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.01)
    return value


def reported(listener: ListenerProcess, streams: dict[int, bool]) -> None:
    """Wait until pw-dump has printed exactly these streams: {node: mute}. The listener takes a `mute` that the first
    stream of a new call comes with for one of an earlier call, and takes it off. So a test that mutes "in a mixer" has to
    do it after pw-dump printed the stream unmuted, as a person would: wait for this first."""
    path = listener.pw.with_name(listener.pw.name + ".dumped")
    want = {str(node): muted for node, muted in streams.items()}
    until(lambda: path.exists() and json.loads(path.read_text()) == want, f"pw-dump to report {want}")


class Client:
    """A client of calls.sock."""

    def __init__(self, path: Path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(WAIT)
        self.sock.connect(str(path))
        self.buffer = b""
        self.state: dict = {}
        self.count = 0

    def line(self) -> dict:
        """The next line; {} when the listener hung up."""
        while b"\n" not in self.buffer:
            try:
                chunk = self.sock.recv(1 << 16)
            except ConnectionResetError:
                chunk = b""
            if not chunk:
                return {}
            self.buffer += chunk
        line, _, self.buffer = self.buffer.partition(b"\n")
        msg = json.loads(line)
        if msg.get("event") == "state":
            self.state = msg
        return msg

    def until(self, check, what: str = "the state") -> dict:
        """Read until the newest state fits `check`."""
        end = time.monotonic() + WAIT
        while not (self.state and check(self.state)):
            if time.monotonic() > end:
                raise AssertionError(f"timed out waiting for {what}: {self.state}")
            if not self.line():
                raise AssertionError(f"disconnected while waiting for {what}")
        return self.state

    def calls(self, *states: str) -> list[dict]:
        """Wait until the calls are in exactly these states, in this order."""
        return self.until(lambda s: [c["state"] for c in s["calls"]] == list(states), f"calls {states}")["calls"]

    def send(self, cmd: str, **args) -> int:
        self.count += 1
        self.sock.sendall(json.dumps({"id": self.count, "cmd": cmd, **args}).encode() + b"\n")
        return self.count

    def reply(self, number: int) -> dict:
        while True:
            msg = self.line()
            if not msg:
                raise AssertionError("disconnected while waiting for a reply")
            if msg.get("id") == number:
                return msg

    def command(self, cmd: str, **args) -> dict:
        return self.reply(self.send(cmd, **args))

    def close(self) -> None:
        self.sock.close()


class CallsBus:
    """A private dbus-daemon with the fake services; `op("call", State="incoming")` is the iPhone. Skips the test when
    dbus-daemon or the system's PyGObject is missing."""

    def __init__(self):
        if not shutil.which("dbus-daemon") or not has_pygobject():
            if os.environ.get("IOSSTUDIO_TESTS_DBUS") == "required":     # CI: these must not skip unnoticed
                raise RuntimeError("dbus-daemon or the system Python's PyGObject is missing")
            raise unittest.SkipTest("needs dbus-daemon and PyGObject")
        self.tmp = short_dir("calls-")      # short: sockets go here
        sock, conf = self.tmp / "bus", self.tmp / "bus.conf"
        conf.write_text(CONFIG.format(sock=sock))
        self.address = f"unix:path={sock}"
        self.dbus = subprocess.Popen([shutil.which("dbus-daemon"), f"--config-file={conf}", "--nofork", "--nopidfile"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until(sock.exists, "the private bus")
        self.fake = subprocess.Popen(
            [SYSTEM_PYTHON, "-I", str(ROOT / "tests/support/fake_telephony.py")], text=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, env={"PATH": "/usr/bin:/bin", "DBUS_SESSION_BUS_ADDRESS": self.address})
        if self.fake.stdout.readline().strip() != "ready":
            self.close()
            raise RuntimeError("the fake telephony service didn't start")

    def op(self, op: str, **args):
        self.fake.stdin.write(json.dumps({"op": op, **args}) + "\n")
        self.fake.stdin.flush()
        ready, _, _ = select.select([self.fake.stdout], [], [], WAIT)
        answer = json.loads(self.fake.stdout.readline()) if ready else {"error": "no answer"}
        if "error" in answer:
            raise AssertionError(f"fake telephony: {answer['error']}")
        return answer["result"]

    def close(self) -> None:
        for proc in (self.fake, self.dbus):
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        self.fake.stdin.close()
        self.fake.stdout.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class FakeObex:
    """BlueZ's obexd (support/fake_obex.py) on a CallsBus: the iPhone's phonebook as vCards in a file."""

    def __init__(self, bus: CallsBus, vcards: bytes, **plan: str):
        self.vcf = bus.tmp / "phonebook.vcf"
        self.vcf.write_bytes(vcards)
        self.proc = subprocess.Popen(
            [SYSTEM_PYTHON, "-I", str(ROOT / "tests/support/fake_obex.py")], text=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, env={"PATH": "/usr/bin:/bin", "DBUS_SESSION_BUS_ADDRESS": bus.address})
        assert self.proc.stdout.readline().strip() == "ready"
        self.op("set", file=str(self.vcf), **plan)

    def op(self, op: str, **args):
        self.proc.stdin.write(json.dumps({"op": op, **args}) + "\n")
        self.proc.stdin.flush()
        ready, _, _ = select.select([self.proc.stdout], [], [], WAIT)
        answer = json.loads(self.proc.stdout.readline()) if ready else {"error": "no answer"}
        if "error" in answer:
            raise AssertionError(f"fake obexd: {answer['error']}")
        return answer["result"]

    def lists(self, **vcards: bytes) -> None:
        """The recent calls: ich, och and mch."""
        paths = {name: self.vcf.with_name(f"{name}.vcf") for name in vcards}
        for name, path in paths.items():
            path.write_bytes(vcards[name])
        self.op("set", lists={name: str(path) for name, path in paths.items()})

    def log(self, kind: str) -> list:
        return [entry[1:] for entry in self.op("log") if entry[0] == kind]

    def pulls(self, listing: str = "pb") -> int:
        return sum(entry[0] == listing for entry in self.log("pull"))

    def close(self) -> None:
        self.proc.terminate()
        self.proc.wait(5)
        self.proc.stdin.close()
        self.proc.stdout.close()


class ListenerProcess:
    """The listener under the system Python on a CallsBus (or in demo mode without one), with fake qs and pw-* tools.
    `tune` is on top of PATIENT. `autostart=False` leaves it to the test: `start()`, `spawn()`, or its own run of
    `argv` with `env` for a listener that is expected to end by itself."""

    def __init__(self, tmp: Path, bus: CallsBus | None, tune: dict[str, float] | None = None, streams=(),
                 qs: str = QS, autostart: bool = True, **env: str):
        self.tmp = Path(tmp)
        self.qs, self.pw = self.tmp / "qs", self.tmp / "pw.json"
        self.qs.mkdir()
        tools = self.tmp / "bin"
        tools.mkdir()
        write_exe(tools / "qs", qs)
        for name in ("pw-dump", "pw-cli"):
            write_exe(tools / name, PW)
        write_exe(tools / "systemctl", '#!/bin/sh\necho "$*" >> "$FAKE_QS/systemctl"\n')
        self.set_streams(*streams)
        self.log_path = self.tmp / "listener.log"
        # `runtime` is the listener's own folder, where its socket and files are; `base` is what the variables name
        self.base = short_dir("calls-")
        demo = env.get("IOSSTUDIO_DEMO") or env.get("IOSSTUDIO_DEMO_CALLS")
        self.runtime = self.base / ("ios-studio-demo" if demo else "ios-studio")
        self.runtime.mkdir(mode=0o700)
        self.socket = self.runtime / "calls.sock"
        address = bus.address if bus else "unix:path=/nonexistent"
        # Every folder by name: the listener may rewrite its unit file, and must never find the user's own.
        self.env = {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(self.tmp), "LANG": "C.UTF-8",
                    "XDG_CONFIG_HOME": str(self.tmp / "config"), "XDG_DATA_HOME": str(self.tmp / "data"),
                    "XDG_RUNTIME_DIR": str(self.base),
                    "XDG_STATE_HOME": str(self.tmp / "state"), "XDG_CACHE_HOME": str(self.tmp / "cache"),
                    "IOSSTUDIO_RUNTIME_DIR": str(self.base), "DBUS_SESSION_BUS_ADDRESS": address,
                    "DBUS_SYSTEM_BUS_ADDRESS": address, "FAKE_QS": str(self.qs), "FAKE_PW": str(self.pw), **env}
        self.argv = [SYSTEM_PYTHON, "-I", "-X", f"pycache_prefix={self.tmp.parent / 'pycache'}", "-c", RUN, str(ROOT / "helper"),
                     *(f"{name}={value}" for name, value in {**PATIENT, **(tune or {})}.items())]
        self.clients: list[Client] = []
        self.proc: subprocess.Popen | None = None
        if autostart:
            self.start()

    def spawn(self) -> None:
        """Start the process and don't wait for anything: for a test that watches how it starts."""
        with open(self.log_path, "ab") as out:
            self.proc = subprocess.Popen(self.argv, env=self.env, stdin=subprocess.DEVNULL, stdout=out, stderr=out)

    def start(self) -> None:
        self.spawn()
        until(lambda: self.listens() or self.proc.poll() is not None, "the listener's socket")
        if self.proc.poll() is not None:
            raise AssertionError(f"the listener ended: {self.log()}")

    def listens(self) -> bool:
        try:
            Client(self.socket).close()       # a killed listener leaves its socket file behind
        except OSError:
            return False
        return True

    def crash(self) -> None:
        """End it without a chance to clean up."""
        self.proc.kill()
        self.proc.wait()

    def processes(self) -> list[int]:
        """Everything this listener started and that still runs, itself aside: what would be left in the unit's cgroup."""
        mark, found = f"FAKE_QS={self.qs}\0".encode(), []
        own = self.proc.pid if self.proc else 0
        for folder in Path("/proc").iterdir():
            if folder.name.isdigit() and int(folder.name) != own:
                with contextlib.suppress(OSError):
                    if mark in (folder / "environ").read_bytes() and alive(int(folder.name)):
                        found.append(int(folder.name))
        return found

    def client(self) -> Client:
        client = Client(self.socket)
        self.clients.append(client)
        return client

    def log(self) -> str:
        return self.log_path.read_text() if self.log_path.exists() else ""

    def set_streams(self, *streams: dict, deaf: bool = False) -> None:
        tmp = self.pw.with_suffix(".new")
        tmp.write_text(json.dumps({"streams": list(streams), "deaf": deaf}))
        os.replace(tmp, self.pw)

    def pipewire(self) -> dict:
        return json.loads(self.pw.read_text())

    def popups(self) -> list[int]:
        """The pids of every popup started so far."""
        path = self.qs / "started"
        return [int(line.split()[0]) for line in path.read_text().splitlines()] if path.exists() else []

    def pings(self) -> int:
        """How often a popup was asked."""
        path = self.qs / "pings"
        return len(path.read_text()) if path.exists() else 0

    def popup_exit(self, code: int | None) -> None:
        """What the popup does from now on: end with `code`, or stay."""
        if code is None:
            (self.qs / "exit").unlink(missing_ok=True)
        else:
            (self.qs / "exit.new").write_text(str(code))
            os.replace(self.qs / "exit.new", self.qs / "exit")

    def stop(self) -> int:
        for client in self.clients:
            client.close()
        if self.proc is None:                # never started
            shutil.rmtree(self.base, ignore_errors=True)
            return 0
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(WAIT)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        shutil.rmtree(self.base, ignore_errors=True)
        return self.proc.returncode


def alive(pid: int) -> bool:
    """Running, and not a zombie."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] != "Z"
    except OSError:
        return False
