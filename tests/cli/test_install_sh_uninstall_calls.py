"""`install.sh --uninstall` and phone calls: their background service runs this folder's code and would go on answering
calls, so it is turned off first, before anything is removed. When that fails nothing is uninstalled, the script ends
with an error and its last line on stderr says why and what to do, in words that Settings can show as they are
(pages/SettingsPage.qml). install.sh runs under a private HOME with a stand-in systemctl (see test_omarchy_plugin)."""
from __future__ import annotations

from pathlib import Path

import test_omarchy_plugin as plug

from iosstudio.features.calls import unit
from support import write_exe

home = plug.home   # the private-HOME fixture

# `systemctl --user …`: $FAKE_SYSTEMD/stuck makes it refuse to stop the service.
SYSTEMCTL = """#!/bin/sh
shift
d="$FAKE_SYSTEMD"
echo "$*" >> "$d/calls"
case "$1" in
  enable) : > "$d/enabled" ;;
  disable) [ -f "$d/stuck" ] && { echo "Failed to disable the unit" >&2; exit 1; }; rm -f "$d/enabled" "$d/active" ;;
  start|restart) : > "$d/active" ;;
  show) [ -f "$d/enabled" ] && echo UnitFileState=enabled || echo UnitFileState=disabled
        [ -f "$d/active" ] && echo ActiveState=active || echo ActiveState=inactive ;;
esac
"""


def installed(h: dict, *, calls: bool) -> tuple[Path, Path, Path]:
    """iOS Studio installed from the plugin folder, with phone calls on or never turned on: (the app folder, the
    stand-in's folder, the listener's unit file)."""
    systemd = h["home"] / "systemd"
    systemd.mkdir()
    h["env"]["FAKE_SYSTEMD"] = str(systemd)
    write_exe(h["home"].parent / "bin/systemctl", SYSTEMCTL)
    assert plug.run(h, plug.plugin_folder(h) / "install.sh").returncode == 0
    app = h["app"]
    if calls:
        assert plug.run(h, app / "bin/iosstudio-helper", "calls", "enable").returncode == 0
    return app, systemd, h["home"] / ".config/systemd/user" / unit.UNIT


def what_is_installed(h: dict) -> list[Path]:
    return [h["launcher"], h["home"] / ".local/share/applications/ios-studio.desktop",
            h["home"] / ".local/share/icons/hicolor/scalable/apps/ios-studio.svg",
            h["home"] / ".config/omarchy/hooks/theme-set.d/ios-studio-theme"]


def plain(message: str) -> bool:
    """For people: sentences, and nothing to type into a terminal."""
    return message.endswith(".") and not any(word in message for word in ("`", "systemctl", "--uninstall", "sudo", "terminal",
                                                                          "command", "run "))


def test_calls_that_cant_be_turned_off_stop_the_uninstall(home: dict) -> None:
    app, systemd, file = installed(home, calls=True)
    assert all(path.exists() for path in what_is_installed(home))
    (systemd / "stuck").touch()
    failed = plug.run(home, app / "install.sh", "--uninstall")
    assert failed.returncode != 0, failed.stdout
    reason = failed.stderr.strip().splitlines()[-1]
    assert reason == ("iOS Studio wasn't uninstalled, and nothing was removed. Couldn't turn off phone calls. "
                      "Turn them off in Settings › Phone calls, then uninstall again.")
    assert plain(reason)
    assert "turned off iPhone calls" not in failed.stdout and "removed" not in failed.stdout
    assert file.exists() and all(path.exists() for path in what_is_installed(home))      # the app is there to turn them off in
    assert (app / "Commons").is_symlink()
    # the same try again is all it takes
    (systemd / "stuck").unlink()
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0 and done.stderr == "", done.stderr
    assert "turned off iPhone calls" in done.stdout
    assert not file.exists() and f"disable --now {unit.UNIT}" in (systemd / "calls").read_text()
    assert not any(path.exists() or path.is_symlink() for path in what_is_installed(home))


def test_calls_are_turned_off_before_anything_is_removed(home: dict) -> None:
    app, _systemd, file = installed(home, calls=True)
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0, done.stderr
    lines = [line.strip() for line in done.stdout.splitlines()]
    assert lines.index("turned off iPhone calls (if they were on)") < min(i for i, line in enumerate(lines) if line.startswith("removed "))
    assert not file.exists()


def test_a_helper_that_cant_run_doesnt_keep_calls_that_are_off_from_being_uninstalled(home: dict) -> None:
    """Whoever uninstalls a broken iOS Studio never turned calls on, or can't any more: nothing runs that has to stop."""
    app, _systemd, file = installed(home, calls=False)
    write_exe(app / "bin/iosstudio-helper", "#!/bin/sh\nexit 1\n")
    done = plug.run(home, app / "install.sh", "--uninstall")
    assert done.returncode == 0, done.stderr
    assert not file.exists() and not any(path.exists() or path.is_symlink() for path in what_is_installed(home))


def test_a_helper_that_says_nothing_still_gets_a_reason(home: dict) -> None:
    """The service is there and the helper can't turn it off, and can't say why: the script's own words."""
    app, _systemd, file = installed(home, calls=True)
    write_exe(app / "bin/iosstudio-helper", "#!/bin/sh\nexit 1\n")
    failed = plug.run(home, app / "install.sh", "--uninstall")
    assert failed.returncode != 0
    reason = failed.stderr.strip().splitlines()[-1]
    assert reason == ("iOS Studio wasn't uninstalled, and nothing was removed. Phone calls couldn't be turned off. "
                      "Turn them off in Settings › Phone calls, then uninstall again.")
    assert plain(reason) and file.exists() and all(path.exists() for path in what_is_installed(home))
