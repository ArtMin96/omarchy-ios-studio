#!/usr/bin/env bash
# iOS Studio: the root half of Setup. helper/iosstudio/features/setup/ runs this through `pkexec` exactly once per
# install step (or once for "Install everything"), so the user sees one password prompt. Every task
# is opt-in by flag and idempotent. It never touches anything outside the paths named below.
#
# pkexec never gets a path to this file. The helper reads it once, checks it against pins.ROOT_SHA256 and passes
# the text itself to `/usr/bin/bash -c`, with xcspec.py's text in XCSPEC_SOURCE, so nothing can be swapped while
# the password prompt is open. Nothing here may read a file next to the script, and any change to this file or
# xcspec.py needs its new sha256 in pins.py (a test prints it).
#
#   --packages "a b c"      pacman -S --needed --noconfirm -- <packages>; repeatable, the lists add up
#   --aur-build NAME        build and install one of the pinned AUR recipes below (a name, never a path): download
#                           its files at the pinned commit, check each one's sha256, install the dependencies its
#                           .SRCINFO lists, build as `nobody` in a new folder under /var/tmp the calling user can't
#                           touch, then pacman -U the result. Repeatable
#   --hold-swift            add swift-bin to IgnorePkg in /etc/pacman.conf (timestamped backup, newest 3 kept)
#   --unhold-swift          remove swift-bin from IgnorePkg (same backups)
#   --xcspec                apply the 3 SwiftBuild xcspec defaults to swift's root with XCSPEC_SOURCE
#   --usbmuxd-dropin        Restart=on-failure drop-in for usbmuxd.service + daemon-reload
#   --remove-usbmuxd-dropin
#   --udev-trigger          re-run udev for plugged-in Apple devices (starts usbmuxd)
#   --avahi                 enable --now avahi-daemon (UxPlay discovery)
#   --disable-avahi         disable --now avahi-daemon (uninstall, only when Setup turned it on)
#   --ufw-uxplay            open UxPlay's fixed ports (-p) for the local network when ufw is active
#   --remove-ufw-uxplay     delete exactly the rules --ufw-uxplay added (matched by their comment)
#   --remove-swift          pacman -Rns swift-bin
#   --dry-run               print what would run, change nothing
#
# Output: plain lines; "@@task <name>" marks the start of each task (the helper turns those into
# progress). Exit 0 ok, 2 bad usage, 3 pacman is locked, 1 a task failed.
set -euo pipefail
export LANG=C.UTF-8 LC_ALL=C.UTF-8
PATH=/usr/bin:/usr/sbin:/bin
export PATH

die() { echo "error: $*" >&2; exit "${2:-1}"; }
mark() { echo "@@task $1"; }

# The AUR recipes this script may build: the commit, and the sha256 of every file the build reads from the AUR.
# The PKGBUILD pins its downloads with sha256sums, so these hashes pin the whole input. The commits are also in
# pins.AUR_COMMITS (a test keeps them equal). Before moving a pin, read every file at the new commit.
aur_recipe() {
  case "$1" in
    swift-bin)
      commit=f78c5ec6f5be1052fa6ffd3bf78ee44b3fb607a0
      sums="e53ed89df8e0744445e187ace4a2765492c96845f2bcfd515d66263f35def4c4  PKGBUILD
86d4a34cc464d1576578b541c69fb4a69c6ac7f1f2c69f2f383cd8fd3dabe223  .SRCINFO" ;;
    uxplay)
      commit=f387a2cdc0e6f98507f4059f55ed440baf0ac771
      sums="3a480672f8f0f915ad0b1869c0e8288a14b604e916b4f7bd5d99be6fecd69272  PKGBUILD
fba1805928f9e5db1c881d8637a1efd30bd8a2786073df27acf0fd17f0ab137b  .SRCINFO
6b43385942508d8c360e8360be52719cbf3899868f3560b245731d866fb245a3  uxplay.desktop" ;;
    python312)
      commit=f7df439e17ebed7f3f853b2e7825a7958ee54c66
      sums="2f2f35c1818a6f17e6885249bbe662e87484400ae9abddf6a91cb1c0c431dcdb  PKGBUILD
d8fb30e44e1986a47f3aced176f07c5058d640c4f1ec929f3024087ef14233e5  .SRCINFO" ;;
    *) die "there is no pinned AUR recipe for '$1'" 2 ;;
  esac
}

dry=0
packages="" xcspec=0 hold=0 unhold=0 dropin=0 rmdropin=0 udev=0 avahi=0 noavahi=0 ufw=0 rmufw=0 rmswift=0
aur_pkgs=()
while (($#)); do
  case "$1" in
    --packages) packages+=" ${2:-}"; shift ;;
    --aur-build) aur_recipe "${2:-}"; aur_pkgs+=("${2:-}"); shift ;;
    --hold-swift) hold=1 ;;
    --unhold-swift) unhold=1 ;;
    --xcspec) xcspec=1 ;;
    --usbmuxd-dropin) dropin=1 ;;
    --remove-usbmuxd-dropin) rmdropin=1 ;;
    --udev-trigger) udev=1 ;;
    --avahi) avahi=1 ;;
    --disable-avahi) noavahi=1 ;;
    --ufw-uxplay) ufw=1 ;;
    --remove-ufw-uxplay) rmufw=1 ;;
    --remove-swift) rmswift=1 ;;
    --dry-run) dry=1 ;;
    *) die "unknown argument '$1'" 2 ;;
  esac
  shift
done

run() {
  echo "+ $*"
  if [[ "$dry" == 1 ]]; then return 0; fi
  "$@"
}

if [[ "$dry" != 1 ]]; then
  [[ "$(id -u)" == 0 ]] || die "run this through pkexec" 2
fi
uid="${PKEXEC_UID:-${SUDO_UID:-}}"
[[ -n "$uid" && "$uid" != 0 ]] || [[ "$dry" == 1 ]] || die "cannot tell which user started this (PKEXEC_UID)" 2
user="$(id -nu "${uid:-$(id -u)}")"
home="$(getent passwd "$user" | cut -d: -f6)"
home_real="$(readlink -f -- "$home" || echo "$home")"

# Package names only: lowercase words, and none may start with "-" (pacman would read it as an option).
valid_pkgs() {
  local w
  [[ "$1" =~ ^[a-z0-9@._+\ -]*$ ]] || return 1
  for w in $1; do [[ "$w" != -* ]] || return 1; done
}
valid_pkgs "$packages" || die "bad package list" 2
# One word each, duplicates dropped (several steps can ask for the same package).
uniq_words() { tr ' ' '\n' <<<"$1" | awk 'NF && !seen[$0]++' | tr '\n' ' '; }
packages="$(uniq_words "$packages")"
packages="${packages% }"

pacman_unlocked() {
  if [[ -e /var/lib/pacman/db.lck ]]; then
    echo "Another program is installing packages right now (/var/lib/pacman/db.lck)." >&2
    exit 3
  fi
}

held() {
  local list
  list="$(pacman-conf --config "$CONF" IgnorePkg 2>/dev/null || true)"
  [[ $'\n'"$list"$'\n' == *$'\n'swift-bin$'\n'* ]]
}

CONF=/etc/pacman.conf
# Tests point a dry run at a copy; a real (root) run always uses /etc/pacman.conf.
if [[ "$dry" == 1 && -n "${IOSSTUDIO_TEST_PACMAN_CONF:-}" ]]; then CONF="$IOSSTUDIO_TEST_PACMAN_CONF"; fi
KEEP_BACKUPS=3

# Back up pacman.conf before an edit, then keep only the newest KEEP_BACKUPS backups (names sort by time).
backup_conf() {
  local stamp backups i
  stamp="$(date +%Y%m%d-%H%M%S)"
  backup="$CONF.bak-ios-studio-$stamp"
  run cp -a "$CONF" "$backup"
  mapfile -t backups < <(compgen -G "$CONF.bak-ios-studio-*" | sort)
  if [[ "$dry" == 1 && ! -e "$backup" ]]; then backups+=("$backup"); fi
  for ((i = 0; i < ${#backups[@]} - KEEP_BACKUPS; i++)); do
    run rm -f -- "${backups[i]}"
  done
}

if [[ -n "$packages" ]]; then
  mark packages
  pacman_unlocked
  # shellcheck disable=SC2086  # one word per package
  run pacman -S --needed --noconfirm -- $packages
fi

# ------------------------------------------------------------------ AUR packages
# Root installs what comes out of this build, so nothing the calling user can write may go into it: root has the
# recipe downloaded and checks it, and the build runs as `nobody` (makepkg refuses root) in a folder root made.
AUR_WORK_PARENT=/var/tmp
COPY_SECONDS=300
aur_work=""
aur_cleanup() { [[ -z "$aur_work" ]] || rm -rf -- "$aur_work"; aur_work=""; }
trap aur_cleanup EXIT

aur_build() {
  local pkg="$1" commit sums name url dir cache deps f
  local -a as_builder built=()
  aur_recipe "$pkg"
  mark "aur $pkg"
  if [[ "$dry" == 1 ]]; then
    echo "+ download the $pkg recipe at AUR commit $commit and check each file's sha256"
    echo "+ pacman -S --needed --noconfirm --asdeps -- <what the $pkg recipe depends on> base-devel"
    echo "+ runuser -u nobody -- makepkg -f --nodeps --noconfirm   (in a new folder under $AUR_WORK_PARENT)"
    echo "+ pacman -U --noconfirm --needed -- <the $pkg package built there>"
    return 0
  fi
  pacman_unlocked
  # Folders a killed run left behind.
  find "$AUR_WORK_PARENT" -maxdepth 1 -type d -user root -name 'ios-studio-aur.*' -mtime +0 -exec rm -rf -- {} +
  aur_work="$(mktemp -d "$AUR_WORK_PARENT/ios-studio-aur.XXXXXXXX")"
  chmod 0711 "$aur_work"          # the build user may pass through; only root may list or change it
  dir="$aur_work/build"
  mkdir -m 0700 "$dir"
  mkdir "$dir/home" "$dir/out"
  chown -R nobody: "$dir"
  cd "$dir"
  # A clean environment and an empty HOME: no makepkg.conf, curlrc or variables of the calling user.
  as_builder=(runuser -u nobody -- env -i HOME="$dir/home" USER=nobody LOGNAME=nobody PATH=/usr/bin:/bin
    LANG=C.UTF-8 PKGEXT=.pkg.tar PKGDEST="$dir/out" SRCDEST="$dir" BUILDDIR="$dir/work")

  while read -r _ name; do
    url="https://aur.archlinux.org/cgit/aur.git/plain/$name?h=$pkg&id=$commit"
    "${as_builder[@]}" curl -fsSL --proto =https --proto-redir =https --retry 2 --connect-timeout 30 \
      --max-time 120 --max-filesize 1048576 -o "$name" "$url" </dev/null ||
      die "couldn't download the $pkg recipe from the AUR. Check your internet connection."
  done <<<"$sums"
  sha256sum --check --strict --quiet - <<<"$sums" || die "the $pkg recipe from the AUR isn't the reviewed one"

  deps="$(awk -v arch="$(uname -m)" '$2 == "=" && ($1 == "depends" || $1 == "makedepends" ||
    $1 == "depends_" arch || $1 == "makedepends_" arch) { sub(/[<>=].*/, "", $3); print $3 }' .SRCINFO | tr '\n' ' ')"
  valid_pkgs "$deps base-devel" || die "bad dependency list in the $pkg recipe"
  deps="$(uniq_words "$deps base-devel")"
  # shellcheck disable=SC2086  # one word per package
  run pacman -S --needed --noconfirm --asdeps -- ${deps% }

  # Sources the helper already downloaded for its progress bar (Swift's 1 GB). They are read as the calling user,
  # never as root, and makepkg checks each against the sha256sums of the checked PKGBUILD.
  # The copy has a time and a size limit: the file is the user's, who can swap it for a pipe or an endless one.
  cache="$home_real/.cache/ios-studio/aur/$pkg"
  while read -r name; do
    [[ -n "$name" && "$name" != */* && "$name" != .* ]] || continue
    if runuser -u "$user" -- test -f "$cache/$name"; then
      timeout "$COPY_SECONDS" runuser -u "$user" -- head -c 2147483648 -- "$cache/$name" >"$dir/$name" ||
        die "couldn't read the downloaded $name. Delete it from $cache and try again."
      chown nobody: "$dir/$name"
    fi
  done < <(awk '$2 == "=" && $1 ~ /^source(_[a-z0-9_]+)?$/ && $3 ~ /:\/\// {
    n = $3; if (index(n, "::")) sub(/::.*/, "", n); else sub(/.*\//, "", n); print n }' .SRCINFO)

  # No --skippgpcheck: none of the pinned recipes lists a .sig/.asc source, so makepkg has no signature to
  # check; a future pin that adds one fails here until the key is handled on purpose, rather than being skipped
  # silently. Uncompressed packages: swift-bin is 3.5 GB unpacked and zstd would add minutes for a file deleted
  # right after.
  run "${as_builder[@]}" makepkg -f --nodeps --noconfirm </dev/null

  # Take the packages back before reading them, so nothing still running as the build user can change one.
  cd /
  chown -h root:root "$dir"
  chown -R -h root:root "$dir/out"
  for f in "$dir"/out/*.pkg.tar; do
    if [[ -f "$f" && ! -L "$f" ]]; then built+=("$f"); fi
  done
  ((${#built[@]})) || die "makepkg built no package for $pkg"
  run pacman -U --noconfirm --needed -- "${built[@]}"
  aur_cleanup
}

for pkg in "${aur_pkgs[@]}"; do
  aur_build "$pkg"
done

if [[ "$hold" == 1 ]]; then
  mark hold
  if held; then
    echo "swift-bin is already held (IgnorePkg)"
  else
    backup_conf
    if grep -qE '^[[:space:]]*IgnorePkg[[:space:]]*=' "$CONF"; then
      run sed -i -E '0,/^[[:space:]]*IgnorePkg[[:space:]]*=/{s/^([[:space:]]*IgnorePkg[[:space:]]*=.*)$/\1 swift-bin/}' "$CONF"
    elif grep -qE '^HoldPkg' "$CONF"; then
      run sed -i '/^HoldPkg/a IgnorePkg   = swift-bin' "$CONF"
    else
      run sed -i '/^\[options\]/a IgnorePkg   = swift-bin' "$CONF"
    fi
    [[ "$dry" == 1 ]] || held || die "could not add swift-bin to IgnorePkg (backup: $backup)"
    echo "swift-bin added to IgnorePkg (backup: $backup)"
  fi
fi

if [[ "$unhold" == 1 ]]; then
  mark unhold
  if held; then
    backup_conf
    # Drop the word from IgnorePkg lines; an emptied "IgnorePkg =" line is harmless.
    run sed -i -E '/^[[:space:]]*IgnorePkg[[:space:]]*=/{s/[[:space:]]+swift-bin([[:space:]]|$)/\1/g}' "$CONF"
  else
    echo "swift-bin is not held"
  fi
fi

if [[ "$xcspec" == 1 ]]; then
  mark xcspec
  [[ -n "${XCSPEC_SOURCE:-}" ]] || die "xcspec.py wasn't passed in" 2
  [[ "$dry" == 1 ]] || pacman -Q swift-bin >/dev/null 2>&1 || die "swift-bin is not installed"
  swift_real="$(readlink -f /usr/bin/swift 2>/dev/null || true)"
  [[ -n "$swift_real" || "$dry" == 1 ]] || die "swift is not installed"
  root="${swift_real%/usr/bin/*}"
  root="${root:-/usr/lib/swift}"
  echo "+ /usr/bin/python3 -I -c <xcspec.py> apply $root"
  if [[ "$dry" != 1 ]]; then
    /usr/bin/python3 -I -c "$XCSPEC_SOURCE" apply "$root"
    /usr/bin/python3 -I -c "$XCSPEC_SOURCE" check "$root"
  fi
fi

DROPIN=/etc/systemd/system/usbmuxd.service.d/ios-studio-restart.conf
if [[ "$dropin" == 1 ]]; then
  mark usbmuxd
  if [[ "$dry" == 1 ]]; then
    echo "+ write $DROPIN"
  else
    mkdir -p "$(dirname "$DROPIN")"
    printf '[Unit]\nStartLimitIntervalSec=0\n\n[Service]\nRestart=on-failure\nRestartSec=1\n' >"$DROPIN"
    echo "wrote $DROPIN"
  fi
  run systemctl daemon-reload
fi

if [[ "$rmdropin" == 1 ]]; then
  mark usbmuxd
  if [[ -e "$DROPIN" ]]; then
    run rm -f "$DROPIN"
    run systemctl daemon-reload
  fi
fi

if [[ "$udev" == 1 ]]; then
  mark udev
  run udevadm trigger --subsystem-match=usb --attr-match=idVendor=05ac --action=add || true
fi

if [[ "$avahi" == 1 ]]; then
  mark avahi
  run systemctl enable --now avahi-daemon.service
fi

if [[ "$noavahi" == 1 ]]; then
  mark avahi-off
  run systemctl disable --now avahi-daemon.service
fi

UXPLAY_NETS=(10.0.0.0/8 172.16.0.0/12 192.168.0.0/16)

if [[ "$ufw" == 1 ]]; then
  mark firewall
  if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; then
    for net in "${UXPLAY_NETS[@]}"; do
      run ufw allow from "$net" to any port 7000,7001,7100 proto tcp comment 'iOS Studio UxPlay'
      run ufw allow from "$net" to any port 6000,6001,7011 proto udp comment 'iOS Studio UxPlay'
      run ufw allow from "$net" to any port 5353 proto udp comment 'iOS Studio mDNS'
    done
  else
    echo "ufw is not active: nothing to open"
  fi
fi

if [[ "$rmufw" == 1 ]]; then
  mark firewall-off
  # The same rules as --ufw-uxplay, comment included: ufw then deletes only a rule with that exact
  # comment, never a rule of the user's own for the same ports. ufw keeps rules while inactive, so
  # this runs whenever ufw is installed; a rule that isn't there is skipped.
  if [[ "$dry" == 1 ]] || command -v ufw >/dev/null; then
    for net in "${UXPLAY_NETS[@]}"; do
      run ufw delete allow from "$net" to any port 7000,7001,7100 proto tcp comment 'iOS Studio UxPlay' || true
      run ufw delete allow from "$net" to any port 6000,6001,7011 proto udp comment 'iOS Studio UxPlay' || true
      run ufw delete allow from "$net" to any port 5353 proto udp comment 'iOS Studio mDNS' || true
    done
  else
    echo "ufw is not installed: nothing to close"
  fi
fi

if [[ "$rmswift" == 1 ]]; then
  mark remove-swift
  pacman_unlocked
  if pacman -Q swift-bin >/dev/null 2>&1; then
    run pacman -Rns --noconfirm swift-bin
  else
    echo "swift-bin is not installed"
  fi
fi

echo "@@task done"
