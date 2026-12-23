#!/bin/bash
# iOS Studio installer. Idempotent, non-interactive, no sudo.
#   ./install.sh              install / repair
#   ./install.sh --uninstall  remove everything this script created (keeps your settings and data)
#   ./install.sh --update     from the plugin folder: bring the app folder up to the plugin's commit (fast-forward
#                             only, from the local plugin folder), then install / repair as above
# Run from an Omarchy plugin folder (~/.config/omarchy/plugins/<id>/, where `omarchy plugin add` puts this repo),
# it first copies the app to ~/.local/share/omarchy-ios-studio and installs from there.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
OMARCHY_PATH="${OMARCHY_PATH:-/usr/share/omarchy}"
APP_ID="ios-studio"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_ROOT="$HOME/.local/share/icons/hicolor"
ICON_PATH="$ICON_ROOT/scalable/apps/$APP_ID.svg"
DESKTOP="$APPS_DIR/$APP_ID.desktop"
HOOK_DIR="$HOME/.config/omarchy/hooks/theme-set.d"
HOOK="$HOOK_DIR/ios-studio-theme"
APP_HOME="$HOME/.local/share/omarchy-ios-studio"
PLUGIN_ID="io.github.artmin96.ios-studio"   # manifest.json's "id": how a folder proves it is an iOS Studio checkout
PLUGINS_DIR="$(readlink -f "$HOME/.config/omarchy/plugins" 2>/dev/null || echo "$HOME/.config/omarchy/plugins")"

say() { printf '  %s\n' "$*"; }

# Temporary files live in a private folder (mktemp -d) that is removed however the script ends.
stage=""
cleanup() {
  [[ -n $stage ]] && rm -rf -- "$stage"
  rm -f -- "$DESKTOP.tmp"
}
trap cleanup EXIT

# True when $1 is an iOS Studio checkout: its manifest.json carries this plugin id and it has an install.sh.
is_ios_studio() {
  local dir=$1
  [[ -f $dir/manifest.json && -f $dir/install.sh && -x $dir/install.sh ]] || return 1
  grep -qF "\"id\":\"$PLUGIN_ID\"" < <(tr -d ' \t\r\n' < "$dir/manifest.json")   # no pipe: grep -q ends early
}

# Earlier builds used a reverse-DNS app id ("dev.<user>.iosstudio"). Remove what they installed.
remove_legacy() {
  local f
  shopt -s nullglob
  for f in "$APPS_DIR"/dev.*.iosstudio.desktop "$ICON_ROOT"/*/apps/dev.*.iosstudio.*; do
    rm -f "$f" && say "removed old $f"
  done
  shopt -u nullglob
}

refresh_icons() {
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$ICON_ROOT" 2>/dev/null || true
  fi
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$APPS_DIR" 2>/dev/null || true
}

# The `message` of the error in a helper answer on stdin ({"ok": false, "error": {"message": …}}); nothing when it has none.
helper_message() {
  /usr/bin/python3 -I -c '
import json, sys
try:
    print(json.loads(sys.stdin.read().strip().splitlines()[-1])["error"]["message"])
except Exception:
    pass' 2>/dev/null || true
}

# iPhone calls have a background service (a systemd user unit) that runs this folder's code and answers calls. It is
# turned off before anything is removed: while it can't be, iOS Studio has to stay, because Settings › Phone calls is
# where it is turned off. So this stops the uninstall, with an error and a last line on stderr that says why and what
# to do (Settings shows that line as it is). Calls count as off when the unit file is gone, whatever the helper said:
# a helper that can't run doesn't keep an iOS Studio that never had calls on from being uninstalled.
turn_off_calls() {
  local unit="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/ios-studio-calls.service" answer why
  if answer=$("$REPO/bin/iosstudio-helper" calls disable 2>/dev/null) || [[ ! -e $unit ]]; then
    say "turned off iPhone calls (if they were on)"
    return 0
  fi
  say "couldn't turn off iPhone calls"
  why=$(printf '%s' "$answer" | helper_message)
  [[ -n $why ]] || why="Phone calls couldn't be turned off."
  echo "iOS Studio wasn't uninstalled, and nothing was removed. $why Turn them off in Settings › Phone calls, then uninstall again." >&2
  exit 1
}

uninstall() {
  echo "Uninstalling iOS Studio launcher integration"
  [[ -x $REPO/bin/iosstudio-helper ]] && turn_off_calls
  [[ -L $BIN_DIR/ios-studio ]] && rm -f "$BIN_DIR/ios-studio" && say "removed $BIN_DIR/ios-studio"
  [[ -f $DESKTOP ]] && rm -f "$DESKTOP" && say "removed $DESKTOP"
  [[ -f $ICON_PATH ]] && rm -f "$ICON_PATH" && say "removed $ICON_PATH"
  [[ -f $HOOK ]] && rm -f "$HOOK" && say "removed $HOOK"
  remove_legacy
  # Hyprland blocks iOS Studio added (keybinding, window, opacity and titlebar rules); each is a marked block.
  if [[ -x $REPO/bin/iosstudio-helper ]]; then
    "$REPO/bin/iosstudio-helper" app keybinding --enabled false >/dev/null 2>&1 || true
    "$REPO/bin/iosstudio-helper" app window-rule --mode tile >/dev/null 2>&1 || true
    "$REPO/bin/iosstudio-helper" app opacity --opaque off >/dev/null 2>&1 || true
    "$REPO/bin/iosstudio-helper" app titlebar --hide off >/dev/null 2>&1 || true
    say "removed iOS Studio's Hyprland keybinding / window rules (if any)"
    # The daily re-sign timer (a systemd user unit) and AI agent registrations point into this folder. Re-signing
    # counts as off when the timer's file is gone, whatever the helper said (as with calls); while the file is there
    # after a helper that failed, this says so and doesn't call it turned off.
    local timer="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/ios-studio-renew.timer" clients
    if "$REPO/bin/iosstudio-helper" projects autorenew --disable >/dev/null 2>&1 || [[ ! -e $timer ]]; then
      say "turned off automatic re-signing (if it was on)"
    else
      say "couldn't turn off automatic re-signing: its timer is still there ($timer)"
    fi
    clients=$("$REPO/bin/iosstudio-helper" agents list 2>/dev/null | /usr/bin/python3 -I -c '
import json, sys
try:
    for c in json.load(sys.stdin)["data"]["clients"]:
        if c.get("registered"):
            print(c["id"])
except Exception:
    pass' || true)
    for c in $clients; do
      "$REPO/bin/iosstudio-helper" agents disconnect --client "$c" >/dev/null 2>&1 && say "disconnected iOS Studio from $c"
    done
  fi
  for l in Commons Ui; do [[ -L $REPO/$l ]] && rm -f "$REPO/$l"; done
  refresh_icons
  say "kept ~/.config/ios-studio, ~/.local/state/ios-studio, ~/.local/share/ios-studio and ~/.cache/ios-studio (delete them by hand to reset)"
}

# The plugin folder only holds the bar button. The Omarchy shell refuses plugin folders that contain symlinks
# (Commons/ and Ui/ below) and reloads plugins whenever a file there changes, so the app runs from its own copy.
# A local clone of the commit the plugin was added at: nothing is downloaded.
copy_from_plugin() {
  [[ -e $APP_HOME ]] && return 0
  local tmp="$APP_HOME.partial" url
  echo "Copying iOS Studio to $APP_HOME"
  rm -rf "$tmp"
  mkdir -p "$(dirname "$APP_HOME")"
  if [[ -d $REPO/.git ]] && command -v git >/dev/null 2>&1; then
    if ! git clone --quiet --no-hardlinks -- "$REPO" "$tmp"; then
      rm -rf "$tmp"
      echo "Couldn't copy iOS Studio to $APP_HOME." >&2
      exit 1
    fi
    url="$(git -C "$REPO" remote get-url origin 2>/dev/null || true)"
    [[ -z $url ]] || git -C "$tmp" remote set-url origin "$url"
  else
    mkdir -p "$tmp"
    cp -a "$REPO/." "$tmp/"
  fi
  mv "$tmp" "$APP_HOME"
}

# --update (the bar button's "Update iOS Studio"): fast-forward the app folder to the plugin folder's commit. Only
# a clean git copy that is behind the plugin is moved; local changes or commits of its own stop it with a message.
# Settings, state and data live outside the app folder and are never touched.
update_from_plugin() {
  local theirs mine
  if ! is_ios_studio "$APP_HOME" || [[ ! -d $APP_HOME/.git || ! -d $REPO/.git ]] || ! command -v git >/dev/null 2>&1; then
    echo "$APP_HOME isn't a git copy of iOS Studio, so it can't be updated in place. Move it aside, then install again." >&2
    exit 1
  fi
  theirs="$(git -C "$REPO" rev-parse --verify -q HEAD)" || { echo "The plugin folder has no commit to update to." >&2; exit 1; }
  mine="$(git -C "$APP_HOME" rev-parse --verify -q HEAD)" || mine=""
  if [[ $mine == "$theirs" ]]; then say "iOS Studio is already up to date"; return 0; fi
  if [[ -n $(git -C "$APP_HOME" status --porcelain --untracked-files=no 2>/dev/null) ]]; then
    echo "iOS Studio in $APP_HOME has changes of its own, so it wasn't updated." >&2
    exit 1
  fi
  echo "Updating iOS Studio in $APP_HOME"
  if ! git -C "$APP_HOME" fetch --quiet --no-tags -- "$REPO" HEAD; then
    echo "Couldn't read the new version from the plugin folder." >&2
    exit 1
  fi
  if ! git -C "$APP_HOME" merge-base --is-ancestor HEAD FETCH_HEAD; then
    echo "iOS Studio in $APP_HOME has commits the plugin doesn't, so it wasn't updated." >&2
    exit 1
  fi
  if ! git -C "$APP_HOME" merge --quiet --ff-only FETCH_HEAD >/dev/null 2>&1; then
    echo "iOS Studio in $APP_HOME couldn't be updated: a file of yours is in the way." >&2
    exit 1
  fi
  say "updated to $(git -C "$APP_HOME" log -1 --format='%h %cs')"
}

if [[ ${1:-} == "--update" && $REPO != "$PLUGINS_DIR"/* ]]; then
  echo "--update only works from the Omarchy plugin folder; this copy updates with git." >&2
  exit 2
fi

if [[ $REPO == "$PLUGINS_DIR"/* ]]; then
  # An app folder that is (or links to) a plugin folder would hand over to itself, and the install below would
  # link Commons/Ui inside the plugin folder.
  if [[ -e $APP_HOME && $(readlink -f "$APP_HOME") == "$PLUGINS_DIR"/* ]]; then
    echo "$APP_HOME points into the Omarchy plugin folder. Move it aside, then install again." >&2
    exit 1
  fi
  if [[ ${1:-} == "--update" ]]; then
    update_from_plugin
    set --   # then install / repair from the updated app folder
  fi
  [[ ${1:-} == "--uninstall" ]] || copy_from_plugin
  # Only hand over to a real iOS Studio checkout: never run some other install.sh that happens to sit there.
  if is_ios_studio "$APP_HOME"; then exec "$APP_HOME/install.sh" "$@"; fi
  if [[ -e $APP_HOME && ${1:-} != "--uninstall" ]]; then
    echo "$APP_HOME is there but isn't an iOS Studio folder. Move it aside, then install again." >&2
    exit 1
  fi
  # --uninstall without an iOS Studio app folder: this plugin folder's own uninstall below removes the links.
fi

if [[ ${1:-} == "--uninstall" ]]; then uninstall; exit 0; fi

echo "Installing iOS Studio"

[[ -d $OMARCHY_PATH/shell/Commons && -d $OMARCHY_PATH/shell/Ui ]] || { echo "Omarchy shell not found at $OMARCHY_PATH/shell" >&2; exit 1; }
command -v qs >/dev/null 2>&1 || { echo "Quickshell (qs) not found" >&2; exit 1; }

# 1. Omarchy UI kit. Never inside the plugin folder: Omarchy refuses a plugin with any symlink in it (4.6's
#    omarchy-plugin-validate), and the next `omarchy plugin update` would fail. The plugin folder installs by copying
#    itself to $APP_HOME above, so getting here from it means that hand-over didn't happen.
if [[ $REPO == "$PLUGINS_DIR"/* ]]; then
  echo "iOS Studio can't be installed inside the Omarchy plugin folder ($REPO)." >&2
  exit 1
fi
ln -sfn "$OMARCHY_PATH/shell/Commons" "$REPO/Commons"
ln -sfn "$OMARCHY_PATH/shell/Ui" "$REPO/Ui"
say "linked Commons/ and Ui/ from $OMARCHY_PATH/shell"

# 2. launcher
chmod +x "$REPO/bin/ios-studio" "$REPO/bin/iosstudio-helper"
[[ -f $REPO/bin/iosstudio-deviced ]] && chmod +x "$REPO/bin/iosstudio-deviced"
mkdir -p "$BIN_DIR"
ln -sfn "$REPO/bin/ios-studio" "$BIN_DIR/ios-studio"
say "linked $BIN_DIR/ios-studio"

# 3. icon (and anything an older build installed under its previous app id)
remove_legacy
mkdir -p "$(dirname "$ICON_PATH")"
install -m 644 "$REPO/assets/icon.svg" "$ICON_PATH"
say "installed icon $ICON_PATH"

# 4. desktop entry
mkdir -p "$APPS_DIR"
cat > "$DESKTOP.tmp" <<DESK
[Desktop Entry]
Type=Application
Name=iOS Studio
GenericName=iOS development
Comment=Build and run iPhone apps on Linux: toolchain, Apple ID, iPhone, projects and logs
Exec=$BIN_DIR/ios-studio
Icon=$APP_ID
Terminal=false
Categories=Development;IDE;
Keywords=ios;iphone;xtool;xcode;swift;apple;ipa;
StartupWMClass=$APP_ID
StartupNotify=true
Actions=projects;device;logs;

[Desktop Action projects]
Name=Projects
Exec=$BIN_DIR/ios-studio projects

[Desktop Action device]
Name=iPhone
Exec=$BIN_DIR/ios-studio device

[Desktop Action logs]
Name=Logs
Exec=$BIN_DIR/ios-studio logs
DESK
mv "$DESKTOP.tmp" "$DESKTOP"
say "wrote $DESKTOP"

# 5. live theme hook (the app also watches the theme itself; this is belt and braces)
stage="$(mktemp -d)"
hook_tmp="$stage/ios-studio-theme"
cat > "$hook_tmp" <<HOOK
#!/bin/bash
# Installed by iOS Studio ($REPO/install.sh). Re-colours a running iOS Studio window.
qs ipc -p $(printf '%q' "$REPO") call iosstudio applyTheme >/dev/null 2>&1 || true
HOOK
mkdir -p "$HOOK_DIR"
if command -v omarchy-hook-install >/dev/null 2>&1; then
  omarchy-hook-install theme-set "$hook_tmp" >/dev/null   # installs it under its file name, ios-studio-theme
else
  install -m 755 "$hook_tmp" "$HOOK"
fi
rm -rf -- "$stage"
stage=""
say "installed theme-set hook $HOOK"

# 6. app dirs
mkdir -p "$HOME/.config/ios-studio" "$HOME/.local/state/ios-studio" "$HOME/.cache/ios-studio"

# 7. Hyprland blocks written for the old app id: keep each choice, point it at the new id
if command -v hyprctl >/dev/null 2>&1; then
  "$REPO/bin/iosstudio-helper" app migrate >/dev/null 2>&1 || say "couldn't update iOS Studio's older Hyprland rules; re-apply them in Settings"
fi

# 8. solid window: Omarchy can make windows see-through (Window Transparency › Glassy, the transparency key, or the
#    default-opacity tag on Omarchy 4.0), which makes text harder to read. This keeps iOS Studio solid then.
#    Skipped when you turned "Keep the window solid" off in Settings.
settings="$HOME/.config/ios-studio/settings.json"
opt_out=0
if [[ -f $settings ]] && command -v jq >/dev/null 2>&1; then
  # (not `.opaqueWindow // true`: jq's // also replaces false, so the opt-out was never seen)
  [[ $(jq -r '.opaqueWindow == false' "$settings" 2>/dev/null) == "true" ]] && opt_out=1
fi
if (( opt_out )); then
  say "left the window to Omarchy's transparency (Keep the window solid is off in Settings)"
elif command -v hyprctl >/dev/null 2>&1; then
  if "$REPO/bin/iosstudio-helper" app opacity --opaque on >/dev/null 2>&1; then
    say "kept the iOS Studio window solid (Settings › Keep the window solid)"
  else
    say "couldn't add the solid window rule; you can turn it on in Settings"
  fi
fi

# 9. no second header: Omarchy 4.6 puts a titlebar on floating windows, over iOS Studio's own header. The rule
#    only applies where Omarchy's titlebars are loaded, so older Omarchy versions skip it.
if command -v hyprctl >/dev/null 2>&1; then
  "$REPO/bin/iosstudio-helper" app titlebar --hide on >/dev/null 2>&1 || say "couldn't add the titlebar rule"
fi

# 10. iPhone calls: when they are on, the background service runs this folder's code from now on. Off: nothing happens.
"$REPO/bin/iosstudio-helper" calls refresh >/dev/null 2>&1 || say "couldn't restart the service for iPhone calls; turn it off and on in Settings"

refresh_icons
echo "Done. Launch \"iOS Studio\" from the app launcher, or run: ios-studio"
