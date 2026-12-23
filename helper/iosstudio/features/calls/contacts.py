"""Contact names and photos in calls: telling the listener, and installing BlueZ's obexd (package bluez-obex)."""
from __future__ import annotations

import math
import os
import socket
import time
from pathlib import Path

from iosstudio.calls import protocol, settings
from iosstudio.core import output, subproc
from iosstudio.core.output import HelperError, fix
from iosstudio.features.calls import unit

PACKAGE = "bluez-obex"
SERVICE = Path("/usr/share/dbus-1/services/org.bluez.obex.service")
# Seconds for the listener's state line, and for its answer to a command. IOSSTUDIO_CALLS_STATUS_TIMEOUT and
# IOSSTUDIO_CALLS_COMMAND_TIMEOUT set others: a test of a listener that never answers doesn't have to wait these out.
STATUS_TIMEOUT, COMMAND_TIMEOUT = 1.0, 5.0
SHORTEST, LONGEST = 0.05, 60.0
SOCKET_PATH = 107           # bytes a Unix socket's path can have (calls/server.py MAX_PATH)
STEP = (PACKAGE, "Contact names and photos")


def limit(variable: str, default: float) -> float:
    """`default`, or what the environment says instead, when that is a time: between SHORTEST and LONGEST."""
    try:
        seconds = float(os.environ.get(variable, default))
    except ValueError:
        return default
    return min(LONGEST, max(SHORTEST, seconds)) if math.isfinite(seconds) else default


def installed() -> bool:
    return SERVICE.exists()


def ask(command: dict | None = None) -> dict | None:
    """The listener's state line, or its answer to `command`. None only when no listener is there; OSError when there is
    one that hangs up or doesn't answer."""
    timeout = (limit("IOSSTUDIO_CALLS_COMMAND_TIMEOUT", COMMAND_TIMEOUT) if command else
               limit("IOSSTUDIO_CALLS_STATUS_TIMEOUT", STATUS_TIMEOUT))
    end = time.monotonic() + timeout
    path = str(protocol.socket_path())
    if len(os.fsencode(path)) > SOCKET_PATH:
        return None                             # no listener can be at a name that no socket can have
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        try:
            sock.connect(path)
        except (FileNotFoundError, ConnectionRefusedError):
            return None
        if command:
            sock.sendall(protocol.encode({"id": 1, **command}))
        with sock.makefile("rb") as lines:
            while time.monotonic() < end:       # state lines may come first
                msg = protocol.decode(lines.readline(protocol.MAX_LINE + 1))
                if msg is None:
                    raise ConnectionError("the listener hung up")
                if (msg.get("id") == 1) if command else (msg.get("event") == "state"):
                    return msg
    raise TimeoutError


def live() -> str:
    """`contacts` of the running listener, or "" when nobody can say."""
    try:
        return str((ask() or {}).get("contacts", ""))
    except OSError:
        return ""


def in_call() -> bool:
    """False also for a listener that hangs: that one has to be started again, and a call's mute survives it."""
    try:
        return bool((ask() or {}).get("calls"))
    except OSError:
        return False


def turn(on: bool, demo: bool = False) -> None:
    """Returns when it is so. The saved choice is what counts: it is written first, so a listener that starts from now on
    follows it, and one that is there is told. One that can't be told is started again."""
    settings.save(demo, contacts=on)
    try:
        reply = ask({"cmd": "book-switch", "on": on})
        if reply is None or reply.get("ok"):
            return
    except OSError:
        pass
    if not demo:
        unit.restart()
    try:
        state = ask()
    except OSError:
        state = {}
    if state is not None and ("contacts" not in state or (state["contacts"] != "off") is not on):
        raise HelperError("not-told", "The background service for calls didn't take the change. Turn phone calls off and on "
                          "again.", unit.SETTINGS)


def install() -> None:
    """One password prompt, through Setup's root script. Events: step, progress, log."""
    from iosstudio.features.setup import runtime
    if installed():
        output.step(*STEP, "done")
        return
    output.step(*STEP, "running")
    try:
        runtime.run_root(["--packages", PACKAGE], PACKAGE, "Installing contact names for calls")
        if not runtime.DRY:
            # The user's own bus has to notice the new service; pacman's hook only reloads the system's.
            subproc.run_cmd(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                             "org.freedesktop.DBus", "ReloadConfig"], timeout=5, check=False)
            if not installed():
                raise HelperError("not-installed", f"The package {PACKAGE} was installed, but its service isn't there.")
            if settings.contacts():
                turn(True)                      # read them now
    except HelperError as exc:
        output.step(*STEP, "failed")
        raise HelperError(exc.code, exc.message, fix("Try again", "settings", action="contacts-install"), exc.detail) from None
    output.step(*STEP, "done")

