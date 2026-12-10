"""The launcher shortcut picker and the window rules (helper/iosstudio/features/appconfig.py) on old and new Omarchy.

Key parsing and validation, the conflict check against both binding sources (Omarchy's keybindings listing, and
`hyprctl binds -j` where that listing isn't available), the free-default suggestion, moving and removing the
binding, `app key-check`, and the opacity and titlebar rules. When Hyprland is installed, the generated Lua is also
checked with `Hyprland --verify-config` (a standalone parse: no session is touched), against a config without the
titlebars plugin, as on Omarchy before 4.6.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from iosstudio.core.output import HelperError
from iosstudio.features import appconfig as ac

# What `omarchy menu keybindings --print` prints on a stock 4.6 (columns, " / " alternatives, a dispatcher after a tab).
STOCK_46 = """\
SUPER + K                           → Keybindings
SUPER + RETURN                      → Terminal
SUPER + W / SUPER + Q               → Close window
SUPER ALT + F                       → Full width
SUPER CTRL + I                      → Toggle locking on idle
SUPER + I                           → Switch input language
SUPER SHIFT + I                     → Switch input language back\texec\tomarchy-x
SUPER ALT + ,                       → Dismiss last notification
SUPER SHIFT CTRL + SPACE            → Theme menu
"""
# `hyprctl binds -j` (Omarchy 4.0 to 4.6 run on Hyprland's Lua config; modmask: SHIFT 1, CTRL 4, ALT 8, SUPER 64).
HYPR_BINDS = [
    {"modmask": 65, "key": "I", "keycode": 0, "description": "Switch input language back", "submap": ""},
    {"modmask": 64, "key": "RETURN", "keycode": 0, "description": "Terminal", "submap": ""},
    {"modmask": 72, "key": "comma", "keycode": 0, "description": "", "dispatcher": "exec", "submap": ""},
    {"modmask": 72, "key": "", "keycode": 31, "description": "a code: bind", "submap": ""},
    {"modmask": 72, "key": "O", "keycode": 0, "description": "in a submap", "submap": "resize"},
]


def data(capsys) -> dict:
    return json.loads(capsys.readouterr().out.splitlines()[-1])["data"]


@pytest.fixture
def hypr(tmp_path, monkeypatch):
    h = tmp_path / "hypr"
    h.mkdir()
    monkeypatch.setattr(ac, "BINDINGS", h / "bindings.lua")
    monkeypatch.setattr(ac, "HYPRLAND", h / "hyprland.lua")
    monkeypatch.setattr(ac, "BACKUPS", tmp_path / "backups")
    (h / "bindings.lua").write_text("-- mine\n")
    (h / "hyprland.lua").write_text("-- mine\n")
    monkeypatch.setattr(ac.subproc, "which", lambda name: None)
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)   # no Hyprland: edits aren't checked
    return h


def plain(d: dict) -> dict:
    """The reply without the "not checked" note (no Hyprland runs in these tests)."""
    return {k: v for k, v in d.items() if k != "note"}


def tools(monkeypatch, *, omarchy: str | None = None, binds: list | None = None, omarchy_rc: int = 0) -> list:
    """Fake `omarchy` / `hyprctl` (None: not installed). hyprctl reload/configerrors report nothing."""
    calls: list[list[str]] = []
    have = {"omarchy": omarchy is not None, "hyprctl": binds is not None}
    monkeypatch.setattr(ac.subproc, "which", lambda name: f"/usr/bin/{name}" if have.get(name) else None)

    def run(argv, timeout=60, **kw):
        calls.append(list(argv))
        if argv[0] == "omarchy":
            return subprocess.CompletedProcess(argv, omarchy_rc, omarchy if omarchy_rc == 0 else "", "")
        if argv[:2] == ["hyprctl", "binds"]:
            return subprocess.CompletedProcess(argv, 0, json.dumps(binds), "")
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(ac.subproc, "run_cmd", run)
    return calls


# --- parsing ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("spec, want", [
    ("Super+Alt+I", (("SUPER", "ALT"), "I")),
    ("SUPER + ALT + i", (("SUPER", "ALT"), "I")),
    ("shift + super + ctrl + alt + f13", (("SUPER", "CTRL", "ALT", "SHIFT"), "F13")),  # Omarchy's modifier order
    ("Super + Return", (("SUPER",), "RETURN")),
    ("Super+Enter", (("SUPER",), "RETURN")),
    ("Super + Alt + ,", (("SUPER", "ALT"), "comma")),
    ("SUPER + ALT + comma", (("SUPER", "ALT"), "comma")),
    ("Super+PgUp", (("SUPER",), "PRIOR")),
    ("Win + 5", (("SUPER",), "5")),
])
def test_parse_key(spec, want):
    assert ac.parse_key(spec) == want


@pytest.mark.parametrize("spec, says", [
    ("", "Press the keys"),
    ("Alt + I", "Super key"),
    ("Super + Alt", "Add a letter"),
    ("Super + Hyper + I", "isn't a modifier"),
    ("Super + Alt + Page Up", "can't use"),
    ("Super + mouse:272", "can't use"),
    ("Super + " + "x" * 70, "Press the keys"),
])
def test_bad_keys_are_explained(spec, says):
    with pytest.raises(ac.KeyProblem) as ei:
        ac.parse_key(spec)
    assert says in str(ei.value)


def test_labels():
    mods, key = ac.parse_key("super+ctrl+shift+slash")
    assert ac.key_spec(mods, key) == "SUPER + CTRL + SHIFT + slash"
    assert ac.key_label(mods, key) == "Super + Ctrl + Shift + /"
    assert ac.key_label(mods, key, "+") == "Super+Ctrl+Shift+/"       # KeyCombo's form


# --- conflicts: Omarchy's listing, then hyprctl -------------------------------------------------------------------

def test_conflicts_from_the_omarchy_listing(hypr, monkeypatch):
    tools(monkeypatch, omarchy=STOCK_46)
    assert ac._key_conflict("SUPER + SHIFT + I") == "Switch input language back"   # the old default: taken
    assert ac._key_conflict("Super+Shift+I") == "Switch input language back"
    assert ac._key_conflict("SUPER + Q") == "Close window"                          # second of two alternatives
    assert ac._key_conflict("SUPER + ALT + comma") == "Dismiss last notification"   # "," in the listing
    assert ac._key_conflict("SUPER + CTRL + SHIFT + SPACE") == "Theme menu"         # modifiers in any order
    for free in ac.SUGGESTED_KEYS:
        assert ac._key_conflict(free) == "", free


def test_conflicts_from_hyprctl_when_omarchy_is_missing_or_fails(hypr, monkeypatch):
    for kw in ({"omarchy": None}, {"omarchy": "", "omarchy_rc": 1}):
        calls = tools(monkeypatch, binds=HYPR_BINDS, **kw)
        assert ac._key_conflict("SUPER + SHIFT + I") == "Switch input language back"
        assert ac._key_conflict("SUPER + ALT + ,") == "exec"            # no description: the dispatcher
        assert ac._key_conflict("SUPER + ALT + O") == ""                # submap binds don't fire from the desktop
        assert ac._key_conflict("SUPER + ALT + I") == ""
        assert ["hyprctl", "binds", "-j"] in calls


def test_no_binding_source_means_no_conflict(hypr, monkeypatch):
    tools(monkeypatch)
    assert ac._bindings() is None and ac._key_conflict("SUPER + SHIFT + I") == ""


def test_our_own_binding_is_not_a_conflict(hypr, monkeypatch):
    tools(monkeypatch, omarchy="SUPER ALT + O → iOS Studio\n")
    assert ac._key_conflict("SUPER + ALT + O") == ""


# --- status and the suggestion ------------------------------------------------------------------------------------

def test_status_suggests_the_first_free_key(hypr, monkeypatch, capsys):
    tools(monkeypatch, omarchy=STOCK_46 + "SUPER ALT + I → Mine\n")
    ac.status({})
    kb = data(capsys)["keybinding"]
    assert kb["enabled"] is False and kb["conflict"] == ""
    assert kb["suggested"] == kb["key"] == "SUPER + CTRL + SHIFT + I"
    assert kb["suggestedLabel"] == "Super + Ctrl + Shift + I" and kb["suggestedCombo"] == "Super+Ctrl+Shift+I"


def test_status_with_every_suggestion_taken_names_the_taker(hypr, monkeypatch, capsys):
    tools(monkeypatch, omarchy="SUPER ALT + I → Taken 0\nSUPER SHIFT CTRL + I → Taken 1\nSUPER ALT SHIFT + I → Taken 2\n")
    ac.status({})
    kb = data(capsys)["keybinding"]
    assert kb["key"] == ac.DEFAULT_KEY and kb["conflict"] == "Taken 0"


def test_status_reports_the_saved_key_and_a_later_clash(hypr, monkeypatch, capsys):
    ac.BINDINGS.write_text(f'-- mine\n{ac.BIND_START}\no.bind("SUPER + ALT + O", "iOS Studio", "x")\n{ac.BIND_END}\n')
    tools(monkeypatch, omarchy="SUPER ALT + O → iOS Studio\nSUPER ALT + O → Something new\n")
    ac.status({})
    kb = data(capsys)["keybinding"]
    assert kb["enabled"] is True and kb["key"] == "SUPER + ALT + O" and kb["label"] == "Super + Alt + O"
    assert kb["conflict"] == "Something new"                            # both run: the UI says so


def test_status_shows_a_hand_edited_key_as_is(hypr, capsys):
    ac.BINDINGS.write_text(f'{ac.BIND_START}\no.bind("SUPER + code:31", "iOS Studio", "x")\n{ac.BIND_END}\n')
    ac.status({})
    kb = data(capsys)["keybinding"]
    assert kb["enabled"] is True and kb["key"] == "SUPER + code:31" and kb["conflict"] == ""


# --- key-check ----------------------------------------------------------------------------------------------------

def test_key_check(hypr, monkeypatch, capsys):
    tools(monkeypatch, omarchy=STOCK_46)
    ac.key_check({"key": "Super+Shift+I"})
    assert data(capsys) == {"key": "SUPER + SHIFT + I", "label": "Super + Shift + I", "combo": "Super+Shift+I",
                            "conflict": "Switch input language back", "problem": ""}
    ac.key_check({"key": "Super+Alt+I"})
    assert data(capsys)["conflict"] == ""
    ac.key_check({"key": "Ctrl+I"})
    d = data(capsys)
    assert d["key"] == "" and "Super" in d["problem"]


# --- save, change, remove -----------------------------------------------------------------------------------------

def test_save_change_and_remove(hypr, monkeypatch, capsys):
    tools(monkeypatch, omarchy=STOCK_46)
    ac.keybinding({"enabled": "true"})                                  # no key: the suggestion
    assert plain(data(capsys)) == {"enabled": True, "key": "SUPER + ALT + I", "label": "Super + Alt + I"}
    assert f'o.bind("SUPER + ALT + I", "iOS Studio", "{ac.LAUNCHER}")' in ac.BINDINGS.read_text()
    ac.keybinding({"enabled": "true", "key": "super+ctrl+F5"})          # change: the block moves to the new key
    text = ac.BINDINGS.read_text()
    assert text.count(ac.BIND_START) == 1 and 'o.bind("SUPER + CTRL + F5"' in text and "ALT + I" not in text
    data(capsys)
    ac.keybinding({"enabled": "true"})                                  # again without a key: keeps the saved one
    assert 'o.bind("SUPER + CTRL + F5"' in ac.BINDINGS.read_text()
    data(capsys)
    ac.keybinding({"enabled": "false"})
    assert plain(data(capsys)) == {"enabled": False, "key": "SUPER + CTRL + F5"}
    assert ac.BINDINGS.read_text() == "-- mine\n"


def test_save_refuses_taken_and_bad_keys(hypr, monkeypatch):
    tools(monkeypatch, omarchy=STOCK_46)
    with pytest.raises(HelperError) as ei:
        ac.keybinding({"enabled": "true", "key": "SUPER + SHIFT + I"})
    assert ei.value.code == "key-taken" and "Switch input language back" in ei.value.message
    with pytest.raises(HelperError) as ei:
        ac.keybinding({"enabled": "true", "key": "Alt+I"})
    assert ei.value.code == "bad-key"
    assert ac.BINDINGS.read_text() == "-- mine\n"


# --- window rules -------------------------------------------------------------------------------------------------

def test_opacity_rule_has_no_default_opacity_tag(hypr, capsys):
    ac.opacity({"opaque": "on"})
    text = ac.HYPRLAND.read_text()
    assert 'o.window("^ios-studio$", { opacity = "1 1" })' in text and "default-opacity" not in text


def test_an_old_opacity_block_is_rewritten(hypr):
    old = 'o.window("^ios-studio$", { tag = "-default-opacity", opacity = "1 1" })'
    ac.HYPRLAND.write_text(f"-- mine\n\n{ac.OPAQUE_START}\n{old}\n{ac.OPAQUE_END}\n")
    ac.opacity({"opaque": "on"})                                        # what install.sh runs on every update
    text = ac.HYPRLAND.read_text()
    assert text.count(ac.OPAQUE_START) == 1 and old not in text and ac.OPAQUE_RULE in text


def test_titlebar_rule_is_guarded_and_removable(hypr, capsys):
    ac.titlebar({"hide": "on"})
    assert plain(data(capsys)) == {"hidden": True}
    text = ac.HYPRLAND.read_text()
    assert f"{ac.TITLEBAR_START}\nif hl.plugin and hl.plugin.hyprbars then\n" in text
    assert '["hyprbars:no_bar"] = true' in text
    ac.status({})
    assert data(capsys)["titlebarHidden"] is True
    ac.titlebar({"hide": "on"})
    assert ac.HYPRLAND.read_text().count(ac.TITLEBAR_START) == 1
    ac.titlebar({"hide": "off"})
    assert ac.HYPRLAND.read_text() == "-- mine\n"
    with pytest.raises(HelperError) as ei:
        ac.titlebar({})
    assert ei.value.code == "usage"


# --- Hyprland's own parser ----------------------------------------------------------------------------------------

HYPRLAND_BIN = shutil.which("Hyprland")


def verify(tmp_path: Path, body: str) -> str:
    """`Hyprland --verify-config` on a standalone Lua config (Omarchy's o.bind / o.window, as in 4.0 to 4.6)."""
    cfg = tmp_path / "verify.lua"
    cfg.write_text('o = {}\n'
                   'function o.bind(keys, description, command) '
                   'hl.bind(keys, hl.dsp.exec_cmd(command), { description = description }) end\n'
                   'function o.window(match, rules) rules.match = { class = match }; hl.window_rule(rules) end\n'
                   + body + "\n")
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(run)}
    res = subprocess.run([HYPRLAND_BIN, "--verify-config", "-c", str(cfg)], env=env, capture_output=True,
                         text=True, timeout=60)
    return (res.stdout + res.stderr).split("Config parsing result:", 1)[-1].strip()


@pytest.mark.skipif(not HYPRLAND_BIN, reason="Hyprland isn't installed")
def test_generated_lua_passes_hyprlands_config_check(tmp_path):
    keys = [*ac.SUGGESTED_KEYS, *(f"SUPER + {k}" for k in ac.NAMED_KEYS), "SUPER + ALT + 0", "SUPER + F24"]
    body = "\n".join([*(f'o.bind("{ac.key_spec(*ac.parse_key(k))}", "iOS Studio", "true")' for k in keys),
                      ac.OPAQUE_RULE, ac.TITLEBAR_RULE,
                      'o.window("^ios-studio$", { float = true, center = true, size = { 1180, 780 } })'])
    assert verify(tmp_path, body) == "config ok"
    # The control: the titlebar field unguarded fails without the plugin, which is why the rule checks first.
    bare = 'hl.window_rule({ match = { class = "^ios-studio$" }, ["hyprbars:no_bar"] = true })'
    assert "hyprbars:no_bar" in verify(tmp_path, bare)
