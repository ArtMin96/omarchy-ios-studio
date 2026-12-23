"""Keeps every test away from the real root, the user's home folder and their real D-Bus. Loaded by tests/conftest.py, and
by support/devtest.py for the tests that run without pytest.

A fake `pkexec` on PATH is not enough: Setup's environment puts /usr/bin first (subproc.tool_env), so the real one ran.
- The kernel's no_new_privs flag, on this process and so on everything it starts: a setuid program (pkexec, sudo, su) runs
  without its rights, however it is called.
- IOSSTUDIO_NO_ROOT=1 makes runtime.run_root() refuse. It is set in this process and added to the environment of every
  process a test starts, also when the test wrote that environment itself. support/fake_root.py takes it away in process,
  where pkexec is a stand-in with an absolute path.
- HOME is a folder of the run, in the same way: the Swift SDK, caches and settings in the real one are out of reach. The
  few tests that read something there (an SDK, CrashLab) ask for real_home() by name.
- The D-Bus addresses lead nowhere in the same way; a test with a private bus gives its own.
- This process refuses to start a root program or to change Swift's SDKs, also through `env`, `timeout`, `bash -c` and the
  like. The flag and HOME are what protects; this is the message that says which test it was.
"""
from __future__ import annotations

import ctypes
import functools
import inspect
import os
import shlex
import shutil
import subprocess
from pathlib import Path

NOWHERE = "unix:path=/nonexistent/ios-studio-tests"
BUSES = {"DBUS_SESSION_BUS_ADDRESS": NOWHERE, "DBUS_SYSTEM_BUS_ADDRESS": NOWHERE}
GUARD = {"IOSSTUDIO_NO_ROOT": "1", **BUSES}              # and HOME, from install() on
ROOT_PROGRAMS = ("pkexec", "sudo", "su", "doas", "run0")
SHELLS = ("sh", "bash", "dash", "zsh")
WRAPPERS = ("env", "timeout", "nice", "ionice", "nohup", "setsid", "stdbuf", "setpriv", "systemd-run", "xargs", "time", *SHELLS)
SDK_CHANGES = ("remove", "install", "configure")
PR_SET_NO_NEW_PRIVS = 38
_HOME = Path.home()
_which = shutil.which                         # tests patch shutil.which
_start = subprocess.Popen.__init__
_signature = inspect.signature(_start)


def real_home() -> Path:
    """The user's own home folder. Only to read from, and to copy."""
    return _HOME


def _words(script: str) -> list[str]:
    try:
        return list(shlex.shlex(script, posix=True, punctuation_chars=True))
    except ValueError:                        # a quote that isn't closed: the shell refuses it too
        return script.split()


def is_real_root(args, env: dict, shell: bool = False) -> str:
    """What this command would do to the real system, or "". Asks only."""
    argv = [args] if isinstance(args, (str, bytes, os.PathLike)) else list(args)
    words = [os.fsdecode(a) for a in argv]
    if shell and words:
        words = ["sh", *_words(words[0])]

    def real(word: str) -> str:
        """The name of the system's program this word stands for."""
        found = _which(word, path=env.get("PATH", os.defpath)) or word
        return os.path.basename(word) if os.path.realpath(found).startswith(("/usr/", "/bin/", "/sbin/")) else ""

    if words and os.path.basename(words[0]) in WRAPPERS:
        words = [part for word in words for part in _words(word)]
        programs = range(len(words))
    else:
        programs = range(min(1, len(words)))
    for i in programs:
        name = os.path.basename(words[i])
        if name in ROOT_PROGRAMS and real(words[i]):
            return "become root"
        if (name == "swift" and words[i + 1:i + 2] == ["sdk"] and real(words[i])
                and any(w in SDK_CHANGES for w in words[i + 2:]) and "--swift-sdks-path" not in words):
            return "change the Swift SDKs"
    return ""


@functools.wraps(_start)
def _guarded(*args, **kwargs):
    call = _signature.bind(*args, **kwargs)
    given = call.arguments.get("env")
    env = {**GUARD, **(os.environ if given is None else given)}
    if would := is_real_root(call.arguments["args"], env, bool(call.arguments.get("shell"))):
        raise AssertionError(f"a test tried to {would} on the real system")
    call.arguments["env"] = env
    return _start(*call.args, **call.kwargs)


def install(home: Path) -> None:
    """`home`: this run's own HOME."""
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "no_new_privs")
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    GUARD["HOME"] = str(home)
    os.environ.update(GUARD)
    subprocess.Popen.__init__ = _guarded      # asyncio's subprocesses use it too
