"""`iosstudio-helper app …` as a subprocess under a private HOME with a fake hyprctl: a Hyprland edit that Hyprland
doesn't accept (reload fails, or it reports a new error) comes back as an error with a plain message and a fix, and
hyprland.lua holds the bytes it had before. Without a running Hyprland the edit is made and the reply says it wasn't
checked. See tests/helper/test_hypr_rollback.py for the cases in process."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import support

FAKE_HYPRCTL = r"""#!/bin/sh
echo "$*" >> "$HOME/hyprctl-calls"
case "$1" in
  reload) [ -f "$HOME/reload-fails" ] && exit 3
          if grep -q "ios-studio:" "$HOME/.config/hypr/hyprland.lua" && [ -f "$HOME/reject" ]; then
            echo "hyprland.lua:9: bad rule" > "$HOME/errors"; else : > "$HOME/errors"; fi
          echo ok ;;
  configerrors) cat "$HOME/errors" 2>/dev/null || true ;;
esac
"""
ORIGINAL = "-- mine\n\to.keep()  \n"


@pytest.fixture
def env(tmp_path: Path) -> dict:
    home = tmp_path / "home"
    (home / ".config/hypr").mkdir(parents=True)
    (home / ".config/hypr/hyprland.lua").write_text(ORIGINAL)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    support.write_exe(bindir / "hyprctl", FAKE_HYPRCTL)
    return support.isolated_env(tmp_path, HOME=str(home), PATH=f"{bindir}:/usr/bin:/bin",
                                HYPRLAND_INSTANCE_SIGNATURE="test")


def helper(env: dict, *args: str) -> tuple[int, dict]:
    r = subprocess.run([str(support.HELPER), *args], capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


def hyprland(env: dict) -> str:
    return (Path(env["HOME"]) / ".config/hypr/hyprland.lua").read_text()


@pytest.mark.parametrize("flag", ["reload-fails", "reject"])
def test_a_rejected_edit_is_undone(env, flag):
    (Path(env["HOME"]) / flag).touch()
    rc, out = helper(env, "app", "opacity", "--opaque", "on")
    assert rc != 0 and out["ok"] is False
    err = out["error"]
    assert err["code"] == "hypr-config" and "put your config back" in err["message"]
    assert err["fix"]["page"] == "settings"
    assert hyprland(env) == ORIGINAL
    assert (Path(env["HOME"]) / "hyprctl-calls").read_text().splitlines()[-1] == "reload"   # reloaded after the restore


def test_an_accepted_edit_stays(env):
    rc, out = helper(env, "app", "titlebar", "--hide", "on")
    assert rc == 0 and out["data"] == {"hidden": True}
    assert hyprland(env).startswith(ORIGINAL) and "hyprbars:no_bar" in hyprland(env)


def test_without_a_session_the_edit_is_made_with_a_note(env):
    env.pop("HYPRLAND_INSTANCE_SIGNATURE")
    bindir = Path(env["PATH"].split(":")[0])
    for tool in ("dirname", "readlink"):                   # what bin/iosstudio-helper needs; no Hyprland to verify with
        (bindir / tool).symlink_to(f"/usr/bin/{tool}")
    env["PATH"] = str(bindir)
    rc, out = helper(env, "app", "opacity", "--opaque", "on")
    assert rc == 0 and "checked when it starts" in out["data"]["note"]
    assert not (Path(env["HOME"]) / "hyprctl-calls").exists()
