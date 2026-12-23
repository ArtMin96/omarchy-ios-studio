"""`install.sh --uninstall` and automatic re-signing: its daily timer runs this folder's code, so the script turns it off.
What it prints about that is what happened: "turned off" only when the timer is gone, and when the helper couldn't do
it, that it couldn't and which file is still there. install.sh runs under a private HOME with a stand-in systemctl (see
test_install_sh_uninstall_calls)."""
from __future__ import annotations

from pathlib import Path

import test_install_sh_uninstall_calls as calls
import test_omarchy_plugin as plug

from iosstudio.features.projects import renew
from support import write_exe

home = plug.home   # the private-HOME fixture

# The helper, except that it can't turn automatic re-signing off (a user manager that doesn't answer ends it this way,
# before any file is removed).
CANT = """#!/bin/sh
[ "$1 $2 $3" = "projects autorenew --disable" ] && { echo '{"ok": false, "error": {"code": "systemd-timeout", "message": "x"}}'; exit 1; }
exec "$0.real" "$@"
"""


def installed(h: dict, *, timer: bool) -> tuple[Path, Path]:
    """iOS Studio installed, with automatic re-signing on or never turned on: (the app folder, the timer's unit file)."""
    app, _systemd, _unit = calls.installed(h, calls=False)
    if timer:
        assert plug.run(h, app / "bin/iosstudio-helper", "projects", "autorenew", "--enable").returncode == 0
    return app, h["home"] / ".config/systemd/user" / f"{renew.UNIT}.timer"


def helper_that_cant(app: Path) -> None:
    helper = app / "bin/iosstudio-helper"
    helper.rename(helper.with_name("iosstudio-helper.real"))
    write_exe(helper, CANT)


def test_re_signing_that_is_turned_off_is_said_so(home: dict) -> None:
    app, timer = installed(home, timer=True)
    assert timer.exists()
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0, done.stderr
    assert "turned off automatic re-signing (if it was on)" in done.stdout and "couldn't" not in done.stdout
    assert not timer.exists()


def test_re_signing_that_cant_be_turned_off_isnt_called_turned_off(home: dict) -> None:
    app, timer = installed(home, timer=True)
    helper_that_cant(app)
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0, done.stderr                       # the rest is uninstalled, as before
    lines = [line.strip() for line in done.stdout.splitlines()]
    assert timer.exists()
    assert "turned off automatic re-signing (if it was on)" not in lines
    assert f"couldn't turn off automatic re-signing: its timer is still there ({timer})" in lines


def test_a_helper_that_fails_without_a_timer_has_nothing_left_on(home: dict) -> None:
    """Re-signing counts as off when its timer's file is gone, whatever the helper said (as phone calls do)."""
    app, timer = installed(home, timer=False)
    helper_that_cant(app)
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0, done.stderr
    assert not timer.exists() and "turned off automatic re-signing (if it was on)" in done.stdout
    assert "couldn't" not in done.stdout
