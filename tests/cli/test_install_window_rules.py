"""install.sh and Omarchy 4.6: the window rules it writes (solid window, no Omarchy titlebar over the app's header)
and removes, and the plugin folder staying free of symlinks (4.6's omarchy-plugin-validate rejects any symlink in a
plugin folder, so `omarchy plugin update` would fail). Runs install.sh under a private HOME with fake tools (see
test_omarchy_plugin); hyprctl is a fake that reports no config errors.
"""
from __future__ import annotations

import json
from pathlib import Path

import test_install_sh_safety as safety
import test_omarchy_plugin as plug

import support

ROOT = plug.ROOT
home = plug.home   # the private-HOME fixture
plugin_folder, run, links_in = plug.plugin_folder, plug.run, plug.links_in


def with_hyprland(h: dict) -> Path:
    support.write_exe(Path(h["env"]["PATH"]) / "hyprctl", "#!/bin/sh\nexit 0\n")
    hypr = h["home"] / ".config/hypr/hyprland.lua"
    hypr.parent.mkdir(parents=True)
    hypr.write_text("-- mine\n")
    return hypr


def test_install_adds_the_solid_and_titlebar_rules_and_uninstall_removes_them(home: dict) -> None:
    hypr = with_hyprland(home)
    clone = safety.git_clone_of_this_repo(home)
    r = run(home, clone / "install.sh")
    assert r.returncode == 0, r.stdout + r.stderr
    text = hypr.read_text()
    assert text.startswith("-- mine\n")
    assert 'o.window("^ios-studio$", { opacity = "1 1" })' in text and "default-opacity" not in text
    # The titlebar rule names a hyprbars field, which Hyprland rejects unless Omarchy 4.6's titlebars are loaded.
    block = text.split("-- ios-studio: titlebar rule start\n", 1)[1].split("-- ios-studio: titlebar rule end", 1)[0]
    assert block.startswith("if hl.plugin and hl.plugin.hyprbars then\n") and block.rstrip().endswith("end")
    r = run(home, clone / "install.sh")                                  # a repair keeps one of each
    assert r.returncode == 0 and hypr.read_text() == text
    r = run(home, clone / "install.sh", "--uninstall")
    assert r.returncode == 0, r.stdout + r.stderr
    assert hypr.read_text() == "-- mine\n"


def test_stay_solid_off_still_hides_the_titlebar(home: dict) -> None:
    hypr = with_hyprland(home)
    settings = home["home"] / ".config/ios-studio/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"opaqueWindow": False}))
    r = run(home, safety.git_clone_of_this_repo(home) / "install.sh")
    assert r.returncode == 0, r.stdout + r.stderr
    text = hypr.read_text()
    assert "opacity rule start" not in text and "titlebar rule start" in text


def test_an_app_folder_pointing_into_the_plugin_folder_is_refused(home: dict) -> None:
    folder = plugin_folder(home)
    home["app"].parent.mkdir(parents=True)
    home["app"].symlink_to(folder)        # would hand over to itself and link the kit inside the plugin folder
    r = run(home, folder / "plugin/app.sh", "install")
    assert r.returncode == 1 and "points into the Omarchy plugin folder" in r.stdout + r.stderr
    assert links_in(folder) == [] and not home["launcher"].exists()


def test_the_kit_is_never_linked_inside_the_plugin_folder() -> None:
    installer = (ROOT / "install.sh").read_text()
    guard = installer.index('if [[ $REPO == "$PLUGINS_DIR"/* ]]; then\n  echo "iOS Studio can\'t be installed inside')
    assert guard < installer.index('ln -sfn "$OMARCHY_PATH/shell/Commons" "$REPO/Commons"')


def test_a_plugin_folder_passes_the_symlink_rule_after_install_update_and_uninstall(home: dict) -> None:
    """omarchy-plugin-validate's rule (no symlink anywhere in the folder, .git aside), without needing Omarchy."""
    folder = plugin_folder(home)
    for args in (("install",), ("install",), ("update",)):
        r = run(home, folder / "plugin/app.sh", *args)
        assert r.returncode == 0, r.stdout + r.stderr
        assert links_in(folder) == [], args
    r = run(home, folder / "install.sh", "--uninstall")
    assert r.returncode == 0 and links_in(folder) == []
    for entry in plug.MANIFEST["entryPoints"].values():                 # relative, no "..": the registry's rule
        assert not entry.startswith("/") and ".." not in Path(entry).parts and (folder / entry).is_file()
