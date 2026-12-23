"""The systemd user units of the calls listener, there only while the feature is on: ios-studio-calls.service, and
ios-studio-calls-failed.service, which systemd starts when the first one has failed for good (calls/gave_up.py)."""
from __future__ import annotations

import contextlib
import math
import os
import shutil
import stat
import time
from pathlib import Path
from subprocess import CompletedProcess
from typing import Callable

from iosstudio.calls import phonebook, protocol, settings, times
from iosstudio.core import appdirs, fileio, subproc
from iosstudio.core.output import HelperError, fix

UNIT, GAVE_UP = settings.unit_file().name, settings.gave_up_file().name
# Where the switch is (pages/SettingsPage.qml scrolls to `section`): every error of this group can be tried again there.
SETTINGS = {**fix("Open Settings", "settings"), "section": "calls"}
# The switches of demos and tests, in case the session left one in the service manager's environment (a file in
# ~/.config/uwsm/env.d, a login from a demo's shell): the units run the real thing, whatever is set there. Every variable
# of ours that the code of the listener, of this folder or of core/ reads, but one. IOSSTUDIO_RUNTIME_DIR stays: it isn't a
# switch but says where the socket is, to the app and the helper too, and the three have to agree; the listener only ever
# closes and clears its own folder in it (calls/protocol.py socket_path).
CLEAN = ("UnsetEnvironment=IOSSTUDIO_DEMO IOSSTUDIO_DEMO_CALLS IOSSTUDIO_DEMO_CONTACTS IOSSTUDIO_DEMO_POPUP "
         "IOSSTUDIO_DEMO_DELAY IOSSTUDIO_CALLS_STATUS_TIMEOUT IOSSTUDIO_CALLS_COMMAND_TIMEOUT IOSSTUDIO_PORTAL_PYTHON")
# How the listener runs. No option that needs a mount or user namespace: the popup is a normal Wayland client of the session
# and the QML engine compiles at run time (so no MemoryDenyWriteExecute either). AF_NETLINK is Qt's udev, AF_BLUETOOTH is
# for sdp.py. The listener and its popup have no network. Tests run the listener under these with the real systemd.
SERVICE = f"""Restart=on-failure
RestartSec=2
# a restart is no failure: OnFailure= is for the end only, the start limit or exit 78. Without this line systemd 254 and
# later start it at every restart too. 253 and older never did, and ignore the line. With it `systemctl start` waits for
# that end as well
RestartMode=direct
# 78: a part of the system is missing, trying again doesn't help
RestartPreventExitStatus=78
# 76: this file changed, and the listener waited for the end of a call to start again with it
RestartForceExitStatus=76
SuccessExitStatus=76
# only the listener is told to stop: it ends the popup itself, and kills what is left
KillMode=mixed
TimeoutStartSec=15
TimeoutStopSec=10
UMask=0077
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX AF_NETLINK AF_BLUETOOTH
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native
# the listener sets it itself too (listener.no_core_dumps), for one that is started without this file
LimitCORE=0
{CLEAN}
# the listener (64 MB of it for contacts) and the popup together
MemoryHigh=576M
MemoryMax=832M
TasksMax=256
# a popup that ran out of memory must not take the listener with it
OOMPolicy=continue
"""
# What the unit that says so is allowed: python, and busctl for the one notification.
GAVE_UP_SERVICE = f"""Type=oneshot
TimeoutStartSec=20
UMask=0077
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native
LimitCORE=0
{CLEAN}
MemoryMax=128M
TasksMax=16
"""
# The programs that the two units start by name: the popup and what ties it to the listener, PipeWire's tools for the
# microphone, the notification, and systemd for a unit that the listener renews itself.
TOOLS = ("qs", "setpriv", "pw-dump", "pw-cli", "busctl", "systemctl")
SYSTEM_PATH = ("/usr/local/bin", "/usr/bin", "/bin")     # only root writes there
SYSTEMCTL_TIMEOUT = 25       # seconds: the unit's TimeoutStartSec and TimeoutStopSec together, for a start after a stop
SHOW_TIMEOUT = 5             # for a question. systemd answers one in 10 ms; `calls status` must not wait as for a start
# Seconds that systemd has for all of one command of the app. The app waits 40 s for one and 20 s for `calls status`
# (services/CallSetupService.qml): past that it ends the helper, and this side's reason, with its way out, is lost.
# After it only come the listener's own state (1 s) and Bluetooth's (4 s). A start still has its 25 s when the listener
# was asked first and didn't answer (5 s).
ACTION_TIME = 30
_until = math.inf            # when the command that is running has to be through with systemd (patience())


def no_systemd() -> HelperError:
    """No button for this one: nothing in the app can add systemd to a computer."""
    return HelperError("no-systemd", "Phone calls need systemd to wait for calls in the background, and this computer "
                       "doesn't have it. They can't be turned on here.")


@contextlib.contextmanager
def patience(seconds: float = ACTION_TIME):
    """All that is asked of systemd in here takes at most this long together: each systemctl has its own limit, and
    five of them one after the other would outlast the app."""
    global _until
    _until = time.monotonic() + seconds
    try:
        yield
    finally:
        _until = math.inf


def systemctl(*args: str, timeout: float | None = None) -> CompletedProcess:
    """`systemctl --user …`, bounded: a wedged user manager must not hang the helper."""
    late = HelperError("systemd-timeout", "The system didn't answer in time. It may be busy: wait a moment, then try "
                       "again in Settings › Phone calls.", SETTINGS)
    left = min(SYSTEMCTL_TIMEOUT if timeout is None else timeout, _until - time.monotonic())
    if left <= 0:
        raise late
    try:
        return subproc.run_cmd(["systemctl", "--user", *args], timeout=left)
    except HelperError as exc:
        if exc.code == "missing-tool":
            raise no_systemd() from None
        raise late from None


def state() -> dict:
    """{enabled, running}. Without the unit file nothing is asked."""
    if not settings.unit_file().exists():
        return {"enabled": False, "running": False}
    try:
        shown = systemctl("show", UNIT, "-p", "UnitFileState", "-p", "ActiveState", timeout=SHOW_TIMEOUT).stdout.splitlines()
    except HelperError:
        shown = []                # best effort: the file says it is on
    return {"enabled": "UnitFileState=disabled" not in shown, "running": "ActiveState=active" in shown}


HEADER = "# GENERATED by iOS Studio (Settings › Phone calls); removed when calls are turned off. Don't edit."


def _run() -> tuple[str, str]:
    """run.py of this folder as systemd wants it: (in ExecStart=, in ConditionPathExists=)."""
    from iosstudio.features.projects import renew  # lazy: the quoting rules are there, with half the project code
    run = appdirs.REPO / "helper/run.py"
    try:
        # an argument, so $ expands too (exec_path is for the program itself, where it doesn't)
        script, condition = renew.exec_path(str(run)).replace("$", "$$"), renew.condition_path(str(run))
    except HelperError:
        raise HelperError("unsafe-path", "iOS Studio's folder name has a quote, backslash or line break that the "
                          "background service can't use. Rename the folder iOS Studio is in, then turn calls on "
                          "again.", SETTINGS) from None
    return f"/usr/bin/python3 -I -X pycache_prefix=%C/ios-studio/pycache {script}", condition


def _own(folder: Path) -> bool:
    """A folder whose programs only root or the user can replace, and whose name a unit file can hold."""
    try:
        st = folder.stat()
    except OSError:
        return False
    name = str(folder)
    return (folder.is_absolute() and stat.S_ISDIR(st.st_mode) and st.st_uid in (0, os.getuid())
            and not st.st_mode & (stat.S_IWGRP | stat.S_IWOTH) and not any(c in name for c in '\n\r\0"\\:'))


def tools_path() -> str:
    """`Environment=PATH=…` of both units: where their programs (TOOLS) are looked for. Not the session's PATH, where
    folders of the home directory come before the system's: a file there named like a tool, a version manager's shim say,
    would run in the listener instead of it. So the system's folders, first; and after them the folder of a tool that is
    in none of them, as this process finds it: that is the one the user installed (Quickshell built by hand, say), and a
    folder behind the system's can't stand in for a tool that the system has. One that others can write to is left out.
    Decided when the unit is written: the listener writes it again with the same answer, since it looks along this PATH."""
    folders = list(SYSTEM_PATH)
    for tool in TOOLS:
        if not any(os.access(Path(folder) / tool, os.X_OK) for folder in folders):
            found = shutil.which(tool)
            if found and _own(Path(found).parent):
                folders.append(str(Path(found).parent))
    return 'Environment="PATH={}"'.format(":".join(folders).replace("%", "%%"))


def text() -> str:
    """The listener's unit file."""
    run, condition = _run()
    return f"""{HEADER}
[Unit]
Description=iOS Studio: iPhone calls on this computer
PartOf=graphical-session.target
After=graphical-session.target
# The app folder was deleted without turning this off: skip quietly instead of failing.
ConditionPathExists={condition}
StartLimitIntervalSec=300
StartLimitBurst=5
# Five failures in five minutes, or a part of the system that is missing: nothing starts it again, so say so, once.
OnFailure={GAVE_UP}

[Service]
Type=notify
ExecStart={run} iosstudio.calls.listener
{tools_path()}
{SERVICE}
[Install]
WantedBy=graphical-session.target
"""


def gave_up_text() -> str:
    """The unit that says that the listener has failed for good. Nothing starts it but the listener's OnFailure=."""
    run, condition = _run()
    return f"""{HEADER}
[Unit]
Description=iOS Studio: says that iPhone calls stopped working
ConditionPathExists={condition}

[Service]
ExecStart={run} iosstudio.calls.gave_up
{tools_path()}
{GAVE_UP_SERVICE}"""


def _put(file: Path, wanted: str) -> bool:
    try:
        if file.read_text() == wanted:
            return False
    except (OSError, UnicodeDecodeError):
        pass
    file.parent.mkdir(parents=True, exist_ok=True)
    fileio.atomic_write(file, wanted)
    return True


def _write() -> bool:
    """Both unit files as this code wants them, and systemd knows. True when the listener's own changed: only then does
    a listener that runs have to start again."""
    wanted = text(), gave_up_text()             # both, or none: a folder name that can't be used
    changed = [_put(settings.unit_file(), wanted[0]), _put(settings.gave_up_file(), wanted[1])]
    if any(changed):
        systemctl("daemon-reload")
    return changed[0]


def update_own() -> None:
    """For the listener, when its code was updated and nobody ran `calls refresh`: the code may need something that the old
    unit doesn't allow. The new one counts from the next start."""
    try:
        old = settings.unit_file().read_text()
    except (OSError, UnicodeDecodeError):
        return
    if SERVICE not in old:
        _write()


def _must(result: CompletedProcess, message: str) -> None:
    if result.returncode != 0:
        raise HelperError("systemd", message, SETTINGS, result.stderr)


NOT_STARTED = "The background service for calls didn't start."


def enable() -> None:
    if not subproc.which("systemctl"):
        raise no_systemd()                   # before anything is written: the files alone would read as "on"
    changed = _write()
    systemctl("reset-failed", UNIT)          # out of a start limit
    _must(systemctl("enable", UNIT), "Couldn't turn on phone calls.")
    _must(systemctl("restart" if changed else "start", UNIT), NOT_STARTED)


def start_again() -> None:
    """`calls restart`, for a listener that is on and doesn't answer: a new process, also instead of one that hangs or that
    systemd has given up on. The switch stays as it is, on; nothing when it is off."""
    if not settings.unit_file().exists():
        return
    _write()
    systemctl("reset-failed", UNIT)          # out of a start limit
    _must(systemctl("restart", UNIT), NOT_STARTED)


def restart() -> None:
    """A new process instead of the one that runs; nothing when none does. The calls themselves aren't touched."""
    if settings.unit_file().exists():
        _must(systemctl("try-restart", UNIT), "The background service for calls didn't restart.")


def disable() -> None:
    if not settings.unit_file().exists():
        return
    _must(systemctl("disable", "--now", UNIT), "Couldn't turn off phone calls.")
    folder = protocol.socket_path().parent               # what a listener that crashed couldn't delete
    phonebook.clear(folder)
    times.clear(folder)
    settings.unit_file().unlink(missing_ok=True)
    settings.gave_up_file().unlink(missing_ok=True)
    systemctl("daemon-reload")
    systemctl("reset-failed", UNIT, GAVE_UP)


def refresh(in_call: Callable[[], bool]) -> None:
    """Point the unit at this folder and run this code. During a call the listener is left alone: it notices the new code
    and the new unit by itself, and starts again after the last call (listener.renew_code)."""
    if not settings.unit_file().exists():
        return
    _write()
    if "ActiveState=failed" in systemctl("show", UNIT, "-p", "ActiveState").stdout.split():
        systemctl("reset-failed", UNIT)                  # an update may have fixed what made it fail
        _must(systemctl("start", UNIT), NOT_STARTED)
    elif not in_call():
        systemctl("reset-failed", UNIT)                  # out of a start limit
        restart()
