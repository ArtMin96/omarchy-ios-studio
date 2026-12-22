"""Shared pieces of the real device daemon, importable by feature modules (helper/iosstudio/device/features/).

deviced.py runs as __main__, so feature modules must never `import deviced` (that would load a
second copy). Everything they need besides the Daemon/Session objects they're handed lives here:
event output (emit, dlog), errors (err, classify, is_connection_error), small file utilities, the
cache paths, and PortForward.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

from iosstudio.core import appdirs
from iosstudio.core.output import HelperError, fix
from iosstudio.device import link, protocol
from iosstudio.device.backend import TaskSet  # noqa: F401  (feature modules and tests use core.TaskSet)
from iosstudio.device.protocol import DeviceError

VERSION = "1"
SCREENS_DIR = appdirs.CACHE_DIR / "screens"      # screenshots (kept, pruned)
ICONS_DIR = appdirs.CACHE_DIR / "icons"
CRASH_DIR = appdirs.CACHE_DIR / "crashes"
DEVICE_CACHE = appdirs.CACHE_DIR / "devices.json"
LAST_DEVICE = appdirs.STATE_DIR / "last-device"
DEVICE_STATE = appdirs.STATE_DIR / "device.json"   # read by Setup while the daemon isn't running

TUNNEL_WAIT_S = 25


def frames_dir() -> Path:
    """Where the live mirror's rotating frame files go: <runtime dir>/ios-studio/screens. The runtime
    dir ($XDG_RUNTIME_DIR, see client.runtime_base) is tmpfs, so up to 30 frames a second never
    touch the disk. Clients get the path from each `frame` event."""
    from iosstudio.device import client as device_client
    return device_client.runtime_dir(False) / "screens"

# ---------------------------------------------------------------- output

_out_lock = threading.Lock()
_OUT = None
ONCE = False   # --once mode: events go to stderr, only the single reply goes to stdout
BROKER = None  # --serve mode: device_broker.Broker; events go to the subscribed clients


def init_output() -> None:
    """The protocol owns a private copy of stdout; fd 1 itself is pointed at stderr so that nothing
    a library prints (pymobiledevice3's rich progress bars redirect sys.stdout while installing) can
    ever corrupt the JSON lines. real.daemon.main() calls this first."""
    global _OUT
    if _OUT is not None:
        return
    _OUT = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr


def close_output() -> None:
    with contextlib.suppress(Exception):
        _OUT.close()


def flush_output() -> None:
    with contextlib.suppress(Exception):
        _OUT.flush()


def send(obj: dict) -> None:
    """One protocol line on the private stdout (--once mode's reply / events without a broker)."""
    with _out_lock:
        try:
            protocol.write_line(_OUT, obj)
        except (BrokenPipeError, ValueError, OSError, AttributeError):
            os._exit(0)


def emit(name: str, data) -> None:
    """Device-wide event to every subscribed client (thread-safe in --serve mode)."""
    if ONCE:
        if name in ("connection", "installProgress", "pair"):
            dlog(f"{name}: {json.dumps(data, default=str)[:300]}")
        return
    if BROKER is not None:
        BROKER.emit(name, data)
        return
    send(protocol.event(name, data))


def dlog(text: str, level: str = "debug") -> None:
    print(f"[{time.strftime('%H:%M:%S')}] deviced: {text}", file=sys.stderr, flush=True)


class LogBridge(logging.Handler):
    def emit(self, record):  # noqa: D401 - logging API
        if record.levelno >= logging.WARNING:
            dlog(f"{record.name}: {record.getMessage()}")


def current_client():
    """The broker client whose request is running, or None (--once mode, background work)."""
    if BROKER is None:
        return None
    from iosstudio.device import broker
    return broker.current_client()


# ---------------------------------------------------------------- errors

def err(code: str, message: str, fix_: dict | None = None, detail: str | None = None) -> DeviceError:
    """The protocol's error (a HelperError too): what feature handlers raise."""
    return DeviceError(code, message, fix_, detail)


PAIR_FIX = fix("Pair iPhone", "device", action="pair")


def classify(exc: BaseException, pmd3=None) -> HelperError:
    """Plain-language HelperError for any exception from the phone."""
    if isinstance(exc, HelperError):
        return exc
    name = type(exc).__name__
    text = f"{name}: {exc}"
    low = text.lower()
    if isinstance(exc, link.UnreachableError):
        return err("unreachable", "Can't reach your iPhone. Make sure it's awake, unlocked and on "
                   "the same Wi-Fi (or plugged in).", fix("Retry", "device", action="reconnect"), text)
    if isinstance(exc, link.ApiError):
        return err("pmd3-api", "The iPhone tools need repair.", fix("Repair", "setup", step="pymobiledevice3"), text)
    if "locked" in low or name == "PasswordRequiredError":
        return err("locked", "Your iPhone is locked. Unlock it and try again.", None, text)
    if "developermode" in low.replace(" ", "") or name == "DeveloperModeIsNotEnabledError":
        return err("developer-mode-off", "Developer Mode is off on your iPhone.",
                   fix("Turn on Developer Mode", "device", action="devmode"), text)
    if name in ("NotPairedError", "PairingError", "InvalidHostIDError", "PairingDialogResponsePendingError",
                "UserDeniedPairingError") or isinstance(exc, link.NotPairedError):
        return err("not-trusted", "This computer isn't trusted by your iPhone yet.", PAIR_FIX, text)
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError, asyncio.IncompleteReadError)) \
            or name in ("ConnectionTerminatedError", "ConnectionFailedError", "StreamClosedError"):
        return err("unreachable", "The connection to your iPhone dropped. Trying again…",
                   fix("Retry", "device", action="reconnect"), text)
    return err("failed", "Something went wrong talking to your iPhone.", None, text)


def is_connection_error(exc: BaseException) -> bool:
    return classify(exc).code == "unreachable"


def reclassify(exc: BaseException, code: str, message: str, fix_: dict | None = None) -> HelperError:
    """classify(exc), except that the generic `failed` becomes this feature's own error (code, message,
    fix) with the original as detail. Connection, lock and trust problems keep their own codes."""
    e = classify(exc)
    if e.code == "failed":
        return err(code, message, fix_, e.detail)
    return e


# ---------------------------------------------------------------- small utils

def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    return 0, 0


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


async def installed_apps(pmd3, rsd, **kw) -> dict:
    """InstallationProxyService.get_apps(**kw) on a connection of its own, closed again afterwards."""
    async with pmd3.InstallationProxyService(lockdown=rsd) as ip:
        return await ip.get_apps(**kw)


def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)[:200]


def icon_path(udid: str, bundle_id: str) -> Path:
    return ICONS_DIR / safe_name(udid) / f"{safe_name(bundle_id)}.png"


def battery_view(b: dict | None) -> dict | None:
    if not b:
        return None
    health = None
    design, full = b.get("DesignCapacity"), b.get("NominalChargeCapacity") or b.get("AppleRawMaxCapacity")
    if design and full:
        with contextlib.suppress(Exception):
            health = max(0, min(100, round(100 * float(full) / float(design))))
    return {
        "level": b.get("CurrentCapacity"),
        "charging": bool(b.get("IsCharging")),
        "external": bool(b.get("ExternalConnected")),
        "cycleCount": b.get("CycleCount"),
        "health": health,
        "temperature": round(b["Temperature"] / 100, 1) if isinstance(b.get("Temperature"), (int, float)) else None,
    }


def ddi_build(images: list[dict]) -> str:
    """Build id of the developer image among CopyDevices' mounted images ("" when the phone doesn't say)."""
    for image in images:
        if image.get("MountPath") == "/System/Developer":
            return str((image.get("PersonalizedImageVersionInfo") or {}).get("ProductBuildVersion") or "")
    return ""


def ddi_older(build: str, latest: str, known: list[str] | None = None) -> bool | None:
    """Is developer image `build` older than `latest`? None when that can't be told. `known`: pymobiledevice3's
    DDI_BUILDS, oldest first; other builds compare by release train (27A… < 27B… < 28A…), because a seed
    (27A5228h) and a release (27A300) of one train don't order by number."""
    if not build or not latest:
        return None
    if build == latest:
        return False
    if known and build in known and latest in known:
        return known.index(build) < known.index(latest)
    a, b = (re.match(r"(\d{1,4})([A-Z])", x) for x in (build, latest))
    if not a or not b or a.groups() == b.groups():
        return None
    return (int(a[1]), a[2]) < (int(b[1]), b[2])


class MtimeFile:
    """A small file read again only when its mtime or size changed (settings, last-device)."""

    def __init__(self, path: Path, load, default=None):
        self.path = Path(path)
        self.load = load
        self.default = default
        self._sig: tuple | None = None
        self._value = default

    def get(self):
        try:
            st = self.path.stat()
            sig = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            sig = None
        if sig != self._sig:
            self._sig = sig
            if sig is None:
                self._value = self.default
            else:
                try:
                    self._value = self.load(self.path)
                except (OSError, ValueError):
                    self._value = self.default
        return self._value


# ---------------------------------------------------------------- port forwarding

class PortForward:
    """A loopback TCP listener; each accepted connection is piped to a service on the phone through
    the daemon's own tunnel (never a second one). Made by Session.port_forward(); stop() closes the
    listener and every piped connection.

    `connect()` is awaited per accepted connection and returns a pymobiledevice3 ServiceConnection
    (anything with .reader, .writer and async close()). It resolves the session's *current* RSD,
    so a session-scoped forward keeps working for new connections after the tunnel reconnects.
    """

    def __init__(self, connect, name: str, host: str = "127.0.0.1", port: int = 0):
        self._connect = connect
        self.name = name
        self.host = host
        self.want_port = port
        self.server: asyncio.AbstractServer | None = None
        self._conns: set[asyncio.Task] = set()
        self.connections = 0

    @property
    def port(self) -> int | None:
        if self.server is None or not self.server.sockets:
            return None
        return self.server.sockets[0].getsockname()[1]

    def describe(self) -> dict:
        return {"name": self.name, "host": self.host, "port": self.port, "active": len(self._conns),
                "connections": self.connections}

    async def start(self) -> "PortForward":
        self.server = await asyncio.start_server(self._handle, self.host, self.want_port, backlog=64)
        dlog(f"forward {self.name}: listening on {self.host}:{self.port}")
        return self

    async def stop(self) -> None:
        srv, self.server = self.server, None
        if srv is not None:
            srv.close()
        tasks = list(self._conns)
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if srv is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(srv.wait_closed(), 3)

    @staticmethod
    async def _pipe(reader, writer) -> None:
        while True:
            data = await reader.read(65536)
            if not data:
                return
            writer.write(data)
            await writer.drain()

    async def _handle(self, lr: asyncio.StreamReader, lw: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._conns.add(task)
        self.connections += 1
        remote = None
        pipes: list[asyncio.Task] = []
        try:
            try:
                remote = await self._connect()
            except Exception as exc:  # noqa: BLE001
                dlog(f"forward {self.name}: can't reach the phone side: {exc!r}")
                return
            pipes = [asyncio.create_task(self._pipe(lr, remote.writer)),
                     asyncio.create_task(self._pipe(remote.reader, lw))]
            await asyncio.wait(pipes, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            pass
        finally:
            # one side ended, or stop() cancelled us: end the other pipe too (asyncio.wait doesn't)
            for p in pipes:
                p.cancel()
            await asyncio.gather(*pipes, return_exceptions=True)
            if remote is not None:
                with contextlib.suppress(BaseException):
                    await asyncio.wait_for(remote.close(), 3)
            with contextlib.suppress(Exception):
                lw.close()
            self._conns.discard(task)
