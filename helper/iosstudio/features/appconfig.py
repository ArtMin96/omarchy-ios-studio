"""App integration (group "app"): launcher keybinding, window rules, about info.

Edits only marker-delimited blocks in the user's existing Hyprland Lua files (it never creates them),
backs the file up first (~/.local/state/ios-studio/backups/), validates with `hyprctl reload` +
`hyprctl configerrors`, and restores the backup if the change brought new errors (errors Hyprland
already reported before the edit are left alone and don't undo it).
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from iosstudio.core import appdirs, fileio, subproc
from iosstudio.core.output import HelperError, fix, ok

HYPR = appdirs.HOME / ".config/hypr"
BINDINGS = HYPR / "bindings.lua"
HYPRLAND = HYPR / "hyprland.lua"
APP_ID = "ios-studio"            # Hyprland class / Wayland app id (shell.qml //@ pragma AppId)
CLASS_MATCH = f"^{APP_ID}$"      # window rules match the class as a regex
# Earlier builds used a per-user reverse-DNS id ("dev.<user>.iosstudio"); `app migrate` rewrites old blocks.
LEGACY_CLASS_RE = re.compile(r'"\^?dev\.[A-Za-z0-9_-]+\.iosstudio\$?"')
# The launcher shortcut is the user's pick (Settings › Desktop integration); bindings.lua holds it. The default is the first suggestion nothing
# else uses: Super + Alt + I is free in stock Omarchy 4.0 to 4.6 (Super + Shift + I switches the input language back).
SUGGESTED_KEYS = ("SUPER + ALT + I", "SUPER + CTRL + SHIFT + I", "SUPER + ALT + SHIFT + I")
DEFAULT_KEY = SUGGESTED_KEYS[0]
LAUNCHER = str(appdirs.LOCAL_BIN / "ios-studio")
BACKUPS = appdirs.STATE_DIR / "backups"

BIND_START, BIND_END = "-- ios-studio: keybinding start", "-- ios-studio: keybinding end"
WIN_START, WIN_END = "-- ios-studio: window rule start", "-- ios-studio: window rule end"
OPAQUE_START, OPAQUE_END = "-- ios-studio: opacity rule start", "-- ios-studio: opacity rule end"
TITLEBAR_START, TITLEBAR_END = "-- ios-studio: titlebar rule start", "-- ios-studio: titlebar rule end"
# Windows are opaque unless something fades them: Omarchy's Glassy window transparency (every window), the
# transparency key (Super + Backspace), or on Omarchy 4.0 the "default-opacity" tag. Our block loads last in
# hyprland.lua, after Omarchy's defaults and toggles, so its opacity wins on every version.
OPAQUE_RULE = f'o.window("{CLASS_MATCH}", {{ opacity = "1 1" }})'
# Omarchy 4.6 draws a titlebar (the hyprbars plugin) on floating windows; iOS Studio has its own header, so it
# opts out the way Omarchy's self-framed apps do. Hyprland rejects the rule's field while the plugin isn't
# loaded (older Omarchy, or no titlebars package), so the rule is only added when the plugin is there.
TITLEBAR_RULE = ("if hl.plugin and hl.plugin.hyprbars then\n"
                 f'  hl.window_rule({{ match = {{ class = "{CLASS_MATCH}" }}, ["hyprbars:no_bar"] = true }})\n'
                 "end")

# Keys a launcher shortcut may use: letters, digits, F-keys, and these Hyprland key names (label, keysym aliases).
MODIFIERS = ("SUPER", "CTRL", "ALT", "SHIFT")                     # Omarchy's own order: "SUPER + CTRL + ALT + X"
_MOD_ALIASES = {"SUPER": "SUPER", "WIN": "SUPER", "LOGO": "SUPER", "MOD4": "SUPER", "META": "SUPER",
                "CTRL": "CTRL", "CONTROL": "CTRL", "ALT": "ALT", "MOD1": "ALT", "SHIFT": "SHIFT"}
NAMED_KEYS = {
    "RETURN": ("Return", ("ENTER",)), "SPACE": ("Space", ()), "TAB": ("Tab", ()),
    "BACKSPACE": ("Backspace", ()), "DELETE": ("Delete", ()), "INSERT": ("Insert", ()),
    "HOME": ("Home", ()), "END": ("End", ()), "PRIOR": ("PgUp", ("PAGE_UP", "PAGEUP")), "NEXT": ("PgDn", ("PAGE_DOWN", "PAGEDOWN")),
    "UP": ("Up", ()), "DOWN": ("Down", ()), "LEFT": ("Left", ()), "RIGHT": ("Right", ()),
    "comma": (",", (",",)), "period": (".", (".",)), "slash": ("/", ("/",)), "backslash": ("\\", ("\\",)),
    "semicolon": (";", (";",)), "apostrophe": ("'", ("'",)), "grave": ("`", ("`", "~")),
    "minus": ("-", ("-",)), "equal": ("=", ("=",)), "bracketleft": ("[", ("[",)), "bracketright": ("]", ("]",)),
}
_KEY_BY_ALIAS = {alias.upper(): name for name, (label, aliases) in NAMED_KEYS.items()
                 for alias in (name, label, *aliases)}
_PLAIN_KEY = re.compile(r"^(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4]))$")


def _block_re(start: str, end: str) -> re.Pattern:
    return re.compile(r"\n?" + re.escape(start) + r".*?" + re.escape(end) + r"\n?", re.S)


def _read(path: Path) -> str:
    try:
        return path.read_text()
    except FileNotFoundError:
        return ""


def _has_block(path: Path, start: str) -> bool:
    return start in _read(path)


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    BACKUPS.mkdir(parents=True, exist_ok=True)
    dest = BACKUPS / f"{path.name}.{int(time.time())}"
    shutil.copy2(path, dest)
    # keep the 10 newest per file
    olds = sorted(BACKUPS.glob(f"{path.name}.*"))[:-10]
    for o in olds:
        o.unlink(missing_ok=True)
    return dest


_LINE_NO = re.compile(r"\b(line|:)\s*\d+")


def _config_errors() -> list[str] | None:
    """What `hyprctl configerrors` reports now (one entry per non-blank line); None without hyprctl."""
    if not subproc.which("hyprctl"):
        return None
    res = subproc.run_cmd(["hyprctl", "configerrors"], timeout=15)
    return [l.strip() for l in (res.stdout or "").splitlines() if l.strip()]


def _new_errors(before: list[str], after: list[str]) -> list[str]:
    """Errors in `after` that weren't there `before`. Line numbers are ignored when comparing, so an
    old error that only moved (our block was added or removed above it) doesn't count as new."""
    old = {_LINE_NO.sub(r"\1N", e) for e in before}
    return [e for e in after if _LINE_NO.sub(r"\1N", e) not in old]


def _validate_or_restore(path: Path, backup: Path | None, before: list[str] | None) -> None:
    """Reload Hyprland and undo the edit if it brought errors that weren't reported before it.

    `before` is _config_errors() taken before the write (None: no hyprctl, nothing to check)."""
    if before is None or not subproc.which("hyprctl"):
        return
    subproc.run_cmd(["hyprctl", "reload"], timeout=15)
    errors = _new_errors(before, _config_errors() or [])
    if errors:
        if backup:
            shutil.copy2(backup, path)
        else:
            path.unlink(missing_ok=True)
        subproc.run_cmd(["hyprctl", "reload"], timeout=15)
        raise HelperError("hypr-config", "Hyprland didn't accept the change, so it was undone.",
                          detail="\n".join(errors))


def _write_block(path: Path, start: str, end: str, body: str | None) -> None:
    """body=None removes the block; otherwise replaces it where it is, or adds it at the end of the file."""
    if path.is_symlink():
        raise HelperError("unsafe-file", f"{path.name} is a symlink; iOS Studio won't edit it.")
    if not path.exists():
        if body is None:
            return    # nothing to remove: don't create the file or reload Hyprland
        # Never create it: a new file would hold only our block and replace the user's whole config.
        raise HelperError("hypr-config", f"Couldn't find your Hyprland config file {path.name} in "
                          f"{path.parent}, so iOS Studio didn't change anything. Restore the file "
                          "(Omarchy's Refresh Hyprland config in the Omarchy menu does this), then try again.",
                          fix("Try again", "settings"))
    text = _read(path)
    block = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if body is not None and len(block.findall(text)) == 1:
        new = block.sub(lambda _: f"{start}\n{body}\n{end}", text)   # in place: a repair changes nothing else
    else:
        new = _block_re(start, end).sub("\n", text).rstrip("\n") + "\n"
        if body is not None:
            new += f"\n{start}\n{body}\n{end}\n"
    if new == text:
        return
    before = _config_errors()
    backup = _backup(path)
    fileio.atomic_write(path, new)
    _validate_or_restore(path, backup, before)


class KeyProblem(ValueError):
    """A shortcut iOS Studio won't bind; the message says why, in plain words."""


def parse_key(spec: str) -> tuple[tuple[str, ...], str]:
    """'Super+Alt+I', 'SUPER + ALT + i' → (("SUPER", "ALT"), "I"): modifiers in Omarchy's order, key canonical."""
    parts = [p.strip() for p in re.split(r"\s*\+\s*(?=.)", str(spec or "").strip()) if p.strip()]
    if not parts or len(str(spec)) > 64:
        raise KeyProblem("Press the keys for the shortcut, such as Super + Alt + I.")
    mods: set[str] = set()
    for p in parts[:-1]:
        m = _MOD_ALIASES.get(p.upper())
        if not m:
            raise KeyProblem(f"“{p}” isn't a modifier key. Use Super, Ctrl, Alt or Shift with one other key.")
        mods.add(m)
    raw = parts[-1]
    if raw.upper() in _MOD_ALIASES:
        raise KeyProblem("Add a letter or another key after the modifiers.")
    key = raw.upper() if _PLAIN_KEY.match(raw.upper()) else _KEY_BY_ALIAS.get(raw.upper(), "")
    if not key:
        raise KeyProblem(f"iOS Studio can't use the “{raw}” key for the shortcut. Pick a letter, a digit or an F key.")
    if "SUPER" not in mods:
        raise KeyProblem("Start the shortcut with the Super key, like Omarchy's own app shortcuts.")
    return tuple(m for m in MODIFIERS if m in mods), key


def key_spec(mods: tuple[str, ...], key: str) -> str:
    """The form written to bindings.lua: "SUPER + ALT + I"."""
    return " + ".join((*mods, key))


def key_label(mods: tuple[str, ...], key: str, sep: str = " + ") -> str:
    """For people: "Super + Alt + I" (sep="+" gives KeyCombo's "Super+Alt+I")."""
    names = [m.capitalize() for m in mods] + [NAMED_KEYS[key][0] if key in NAMED_KEYS else key]
    return sep.join(names)


def _norm_key(name: str) -> str:
    n = name.strip().upper()
    return _KEY_BY_ALIAS.get(n, n).upper()


def _bindings() -> list[tuple[frozenset, str, str]] | None:
    """Every key binding Hyprland has now as (modifiers, key, description); None when they can't be read.

    Omarchy's keybindings listing (all 4.x) names code: keys by their symbol; `hyprctl binds -j` is the fallback."""
    out: list[tuple[frozenset, str, str]] = []
    if subproc.which("omarchy"):
        try:
            res = subproc.run_cmd(["omarchy", "menu", "keybindings", "--print"], timeout=15)
            text = (res.stdout or "") if res.returncode == 0 else ""
        except HelperError:
            text = ""
        for line in text.splitlines():
            m = re.match(r"\s*(.+?)\s+→\s+([^\t]*)", line)
            if not m:
                continue
            for chord in m.group(1).split(" / "):          # "SUPER + W / SUPER + Q" → Close window
                mods, _, key = chord.strip().rpartition(" + ")
                if key:
                    out.append((frozenset(_MOD_ALIASES.get(w, w) for w in mods.upper().split()), _norm_key(key),
                                m.group(2).strip()))
        if out:
            return out
    if subproc.which("hyprctl"):
        try:
            res = subproc.run_cmd(["hyprctl", "binds", "-j"], timeout=15)
            binds = json.loads(res.stdout or "[]") if res.returncode == 0 else []
        except (HelperError, ValueError):
            binds = []
        bits = {"SHIFT": 1, "CTRL": 4, "ALT": 8, "SUPER": 64}
        for b in binds if isinstance(binds, list) else []:
            if not isinstance(b, dict) or not b.get("key") or b.get("submap"):
                continue
            mask = int(b.get("modmask") or 0)
            out.append((frozenset(m for m, bit in bits.items() if mask & bit), _norm_key(str(b["key"])),
                        str(b.get("description") or b.get("dispatcher") or "another shortcut")))
        return out
    return None


def _conflict(spec: str, binds: list | None) -> str:
    """What else is bound to `spec` (iOS Studio's own binding doesn't count), or ""."""
    if not binds:
        return ""
    mods, key = parse_key(spec)
    want = (frozenset(mods), key.upper())
    for bmods, bkey, desc in binds:
        if (bmods, bkey) == want and "iOS Studio" not in desc:
            return desc or "another shortcut"
    return ""


def _key_conflict(spec: str = DEFAULT_KEY) -> str:
    return _conflict(spec, _bindings())


def _bound_key() -> str:
    """The shortcut in our bindings.lua block, or "" when there is none."""
    m = re.search(re.escape(BIND_START) + r'.*?o\.bind\("([^"]+)"', _read(BINDINGS), re.S)
    return m.group(1) if m else ""


def _suggest(binds: list | None) -> str:
    return next((k for k in SUGGESTED_KEYS if not _conflict(k, binds)), DEFAULT_KEY)


def _key_info(spec: str, binds: list | None) -> dict:
    mods, key = parse_key(spec)
    return {"key": key_spec(mods, key), "label": key_label(mods, key), "combo": key_label(mods, key, "+"),
            "conflict": _conflict(spec, binds)}


def status(flags: dict) -> int:
    bound = _bound_key()
    binds = _bindings()
    suggested = _suggest(binds)
    try:
        info = _key_info(bound or suggested, binds)
    except KeyProblem:                                   # a hand-edited block with a key we don't know: show it as is
        info = {"key": bound, "label": bound, "combo": bound.replace(" + ", "+"), "conflict": ""}
    sug = _key_info(suggested, binds)
    return ok({
        "keybinding": {"enabled": bool(bound) or _has_block(BINDINGS, BIND_START), **info,
                       "suggested": sug["key"], "suggestedLabel": sug["label"], "suggestedCombo": sug["combo"]},
        "windowRule": {"mode": "float" if _has_block(HYPRLAND, WIN_START) else "tile"},
        "opaque": _has_block(HYPRLAND, OPAQUE_START),
        "titlebarHidden": _has_block(HYPRLAND, TITLEBAR_START),
        "paths": {"bindings": str(BINDINGS), "hyprland": str(HYPRLAND)},
    })


def key_check(flags: dict) -> int:
    """`app key-check --key "Super+Alt+I"`: is this shortcut usable and free? `problem` says why not."""
    try:
        return ok({**_key_info(str(flags.get("key") or ""), _bindings()), "problem": ""})
    except KeyProblem as e:
        return ok({"key": "", "label": str(flags.get("key") or ""), "combo": "", "conflict": "", "problem": str(e)})


def keybinding(flags: dict) -> int:
    """`app keybinding --enabled true [--key K]` adds or moves the shortcut (K: the bound one, else the suggestion);
    `--enabled false` removes it."""
    enable = flags.get("enable") is True or str(flags.get("enabled", "")).lower() in ("1", "true", "on", "yes")
    if not enable:
        was = _bound_key()
        _write_block(BINDINGS, BIND_START, BIND_END, None)
        return ok({"enabled": False, "key": was or DEFAULT_KEY})
    if BINDINGS.is_symlink() or not BINDINGS.exists():
        _write_block(BINDINGS, BIND_START, BIND_END, "")             # refuses, before any binding is looked up
    binds = _bindings()
    spec = str(flags.get("key") or "") or _bound_key() or _suggest(binds)
    try:
        info = _key_info(spec, binds)
    except KeyProblem as e:
        raise HelperError("bad-key", str(e)) from None
    if info["conflict"]:
        raise HelperError("key-taken", f"{info['label']} is already used for “{info['conflict']}”. "
                          "Pick another shortcut.")
    _write_block(BINDINGS, BIND_START, BIND_END, f'o.bind("{info["key"]}", "iOS Studio", "{LAUNCHER}")')
    return ok({"enabled": True, "key": info["key"], "label": info["label"]})


def window_rule(flags: dict) -> int:
    mode = str(flags.get("mode", "")).lower()
    if mode not in ("float", "tile"):
        raise HelperError("usage", "Window mode must be float or tile.")
    if mode == "float":
        w = int(flags.get("width") or 1180)
        h = int(flags.get("height") or 780)
        body = f'o.window("{CLASS_MATCH}", {{ float = true, center = true, size = {{ {w}, {h} }} }})'
        _write_block(HYPRLAND, WIN_START, WIN_END, body)
    else:
        _write_block(HYPRLAND, WIN_START, WIN_END, None)
    return ok({"mode": mode})


def _on_off(flags: dict, name: str) -> bool:
    val = str(flags.get(name, "")).lower()
    if val not in ("1", "true", "on", "yes", "0", "false", "off", "no"):
        raise HelperError("usage", f"Pass --{name} on or --{name} off.")
    return val in ("1", "true", "on", "yes")


def opacity(flags: dict) -> int:
    """`app opacity --opaque on|off`: keep the window solid when Omarchy fades windows (Glassy, Super + Backspace)."""
    on = _on_off(flags, "opaque")
    _write_block(HYPRLAND, OPAQUE_START, OPAQUE_END, OPAQUE_RULE if on else None)
    return ok({"opaque": on})


def titlebar(flags: dict) -> int:
    """`app titlebar --hide on|off`: no Omarchy titlebar over iOS Studio's own header when it floats."""
    hide = _on_off(flags, "hide")
    _write_block(HYPRLAND, TITLEBAR_START, TITLEBAR_END, TITLEBAR_RULE if hide else None)
    return ok({"hidden": hide})


def migrate(flags: dict) -> int:
    """`app migrate`: point blocks written for the old app id at the current one, keeping each choice."""
    changed = []
    for path in (BINDINGS, HYPRLAND):
        text = _read(path)
        if not text or path.is_symlink():
            continue
        new = text
        for start, end in ((BIND_START, BIND_END), (WIN_START, WIN_END), (OPAQUE_START, OPAQUE_END),
                           (TITLEBAR_START, TITLEBAR_END)):
            new = _block_re(start, end).sub(lambda m: LEGACY_CLASS_RE.sub(f'"{CLASS_MATCH}"', m.group(0)), new)
        if new != text:
            before = _config_errors()
            backup = _backup(path)
            fileio.atomic_write(path, new)
            _validate_or_restore(path, backup, before)
            changed.append(str(path))
    return ok({"migrated": changed})


def about(flags: dict) -> int:
    def ver(argv):
        try:
            r = subproc.run_cmd(argv, timeout=5)
            return (r.stdout or r.stderr or "").strip().splitlines()[0] if r.returncode == 0 else ""
        except (HelperError, IndexError):
            return ""
    git = ""
    try:
        r = subproc.run_cmd(["git", "-C", str(appdirs.REPO), "log", "-1", "--format=%h %cs"], timeout=5)
        git = r.stdout.strip() if r.returncode == 0 else ""
    except HelperError:
        pass
    return ok({
        "repo": str(appdirs.REPO),
        "commit": git,
        "quickshell": ver(["qs", "--version"]),
        "omarchy": ver(["omarchy", "version"]),
        "configDir": str(appdirs.CONFIG_DIR),
        "stateDir": str(appdirs.STATE_DIR),
        "cacheDir": str(appdirs.CACHE_DIR),
    })


GROUPS = {
    "app": {
        "status": status,
        "keybinding": keybinding,
        "key-check": key_check,
        "window-rule": window_rule,
        "opacity": opacity,
        "titlebar": titlebar,
        "migrate": migrate,
        "about": about,
    }
}
