# Setup steps

What the Setup page shows, in order. `bin/iosstudio-helper setup check` returns these as `steps[]`;
`setup install --step <id>` installs or repairs one; `setup install --all` runs every missing
auto-installable step (one password prompt for all root work). Every install supports `--dry-run`.

States: `done`, `missing`, `broken` (installed but not working, or older than what iOS Studio now pins:
shows **Repair**), `optional`, `unknown` (only the iPhone can tell). `essential: true` steps decide `summary.ready`.
A `broken` row with `update: true` works as it is: `apple-dev` when it has an update to the channel's pin (see
[Pins](#pins-and-the-update-channel)), and an `xtool` that only lacks the sign-in server fix (it builds, and signs
most of the time; its button says **Repair**, as does its Toolchain › Updates row). Every install path repairs it
like any `broken` step, but people see an update. Setup shows an accent download glyph with a neutral hint and an
**Update** button, and when updates are all that's left the top card says "An update is ready" with an **Update**
button. On the Toolchain page the item is `status: "update"`: its version and "update available". Toolchain ›
Updates usually lists the same checkout as an update row (`updates status` compares it with the same pin on Tested);
then the item has no button of its own, the row's **Update** runs the update with its backup, and the sidebar counts
it once (`Model.toolchainUpdateIds`). Without such a row the item's **Update** runs Setup's install.
`summary.updates` lists these rows and `summary.broken` doesn't; with nothing else left the summary is "1 update
ready" at level `info`. MCP: `ios_toolchain_check` reports the step as state `update`, and `ios_status` names it
with `ios_toolchain_update(component=...)` (the tool `ios_toolchain_updates` points at for the same update) without
counting it against `toolchain_ready`.

| id | Group | Title | What the user reads | Root | Size / time | How it's done |
|---|---|---|---|---|---|---|
| `platform` | System | This computer | Needs an Arch-based Linux (like Omarchy) on a 64-bit Intel/AMD or ARM computer. | – | – | check only |
| `packages` | System | System packages | Tools for talking to an iPhone over USB, building software, packaging apps and saving screen recordings (ffmpeg). | yes | 50–150 MB, < 1 min | `pacman -S --needed` |
| `usbmuxd` | System | USB connection service | Carries the cable connection to the iPhone; starts by itself when you plug it in. | yes | seconds | optional restart drop-in + udev trigger |
| `swift` | Toolchain | Swift compiler | The Swift toolchain that compiles your apps. | yes | 1 GB download, 3.5 GB, 5–10 min | AUR `swift-bin` pinned to `f78c5ec` (6.4.2-2): tarball downloaded by us with progress, then root checks the recipe, builds it as a throwaway user and installs a root-only copy with `pacman -U` ([Safety](#safety)); also holds Swift and fixes xcspec in the same prompt |
| `swift-hold` | Toolchain | Keep Swift on this version | Stops system updates from changing Swift behind your back. | yes | seconds | `IgnorePkg = swift-bin` + Omarchy `pre-refresh-pacman` hook |
| `xcspec` | Toolchain | Swift build settings fix | Lets localized text files build on Linux. | yes | seconds | `helper/root/xcspec.py apply`, passed to root as text |
| `apple-dev` | Toolchain | iOS build scripts | omarchy-apple-dev, which turns Xcode's SDK into something Linux can build with. | – | few MB | clone `~/.local/share/omarchy-apple-dev` @ the pin (tested: `acc1ece4`, v0.4.10; see [Pins](#pins-and-the-update-channel)). Our checkout at another commit is `broken` with `update: true` and `action.label` "Update" ("You have 9f8352f; iOS Studio is tested with acc1ece. …", on Latest with an applied pin "…; the Latest channel has 1a2b3c4 (untested). …"): fetch + checkout of the pin, then the follow-ups below. A checkout elsewhere (the `appleDevDir` setting) is accepted as is and never moved |
| `xtool` | Toolchain | xtool | Builds, signs and installs iPhone apps from Linux; compiled on your computer. | – | 1.8 GB build, 410 MB installed, ~14 min | `XTOOL_REPO`/`XTOOL_SHA` from the checkout's `install-toolchain.sh` (v0.4.8 and v0.4.10: fork `7cc56c3`, which already has the Apple sign-in fix #406 and the release-build fix #432), built at that commit plus [our patches](#the-patches-on-xtool) into `~/.local/lib/omarchy-apple-dev/xtool-<sha>` (source `~/.cache/omarchy-apple-dev/xtool-<sha>`, the folders upstream uses); the binary is checked for the old user agent and the old sign-in helper server; an installed xtool with either one is `broken` (Repair rebuilds it), with only the old server also `update: true`, so building and signing carry on. A Setup build from another commit (also the older `xtool-<sha7>-gsa406` layout) is `broken` once the pin moves; after the new build starts, every other `xtool-*` build and source tree is deleted. Heartbeat progress |
| `rcodesign` | Toolchain | rcodesign | Signs App Store / TestFlight uploads, and each hot reload patch. | – | 10 MB | GitHub release, sha256-pinned (tested: 0.29.0); download base `IOSSTUDIO_GITHUB_DL` (tests) |
| `pymobiledevice3` | Toolchain | iPhone connection tools | Talks to your iPhone over USB or Wi-Fi. | – | 335 MB, 1–2 min | venv `~/.local/share/ios-studio/venv`, `pymobiledevice3==<pin>` (tested: 11.82.0); links `~/pymobile3-venv` to it if absent |
| `ipsw` | Toolchain | ipsw (debugger helper, optional) | Extracts system libraries from your iPhone so the debugger shows readable stack traces. iPhone › Debug needs it to unpack the debug symbols download. | – | 40 MB | GitHub release, sha256-pinned (tested: 3.1.743, the same pin as `install-toolchain.sh`); download base `IOSSTUDIO_GITHUB_DL` (tests) |
| `debugger` | Toolchain | Debugger support (optional) | lldb needs python312, compiled from source. Without it lldb doesn't start, and iPhone › Debug sends you here (`debug check` → `needs-python`). | yes | about 100 MB, 10–20 min | AUR `python312` pinned to `f7df439` (3.12.16-2), built like swift-bin. A Swift that needs another Python, one without a pinned recipe, gets `unsupported` ("Update iOS Studio") |
| `xcode` | Apple | Xcode 27.1 download | The iOS SDK only comes inside Apple's Xcode download. Download it once in your browser; iOS Studio finds it in Downloads. | – | ~2 GB download | `setup xip --open` / `--watch` / `--use PATH` |
| `sdk` | Apple | iOS SDK | Apple's iOS frameworks prepared for Linux. | – | 7 GB (15 GB free while building), 20–30 min | `xtool sdk build` → cache `~/.cache/xtool/darwin-iPhoneOS<v>.xtoolsdk`, then `install-toolchain.sh --mode full --repair` (registers it, darwin tools, macro server). With a current spare copy (same stamp) only the `--repair` runs: 2–5 min, no Xcode. Also `broken` when a darwin-tools input in the checkout is newer than the SDK's actool (see below) |
| `apple-id` | Apple | Apple Account | Sign in so apps can be signed for your iPhone. | – | a minute | `{kind:"page", page:"account", action:"signin"}` |
| `iphone` | iPhone | Pair your iPhone | Connect, unlock, tap Trust. | – | a minute | `{kind:"page", page:"device", action:"pair"}` |
| `developer-mode` | iPhone | Developer Mode | Settings › Privacy & Security › Developer Mode, then restart. | – | phone restarts | `{kind:"page", page:"device", action:"developer-mode"}`; state from `~/.local/state/ios-studio/device.json` `developerMode` |
| `uxplay` | iPhone | Screen mirroring (UxPlay, optional) | Your iPhone's screen live on this computer over Wi-Fi (AirPlay). | yes | 20 MB, 2–5 min | AUR `uxplay` pinned to `f387a2c` (1:1.73.7-1), built like swift-bin; `gst-plugins-bad` and `gst-plugin-va` (hardware video decode), enable avahi (the setup state's `avahiEnabledBySetup` records that it was off before), open ufw ports for `uxplay -p` (TCP 7000,7001,7100; UDP 6000,6001,7011, 5353) from the private networks, each rule commented `iOS Studio UxPlay` / `iOS Studio mDNS` |
| `wireshark` | iPhone | Wireshark (packet viewer, optional) | Opens the network recordings from the iPhone page's Network tab. | yes | about 100 MB, about a minute | `pacman -S --needed wireshark-qt` |
| `app-integration` | System | App launcher entry | Adds iOS Studio to the app launcher. | – | seconds | runs `install.sh` |

## Updating to a new omarchy-apple-dev pin

`setup install --step apple-dev` (the row's one **Update**, also part of `--all`) moves our checkout to the pin
and then runs, in the same job, each of `xtool` and `sdk` that the move turned from `done` to `broken` and that
can repair itself (`installed` lists what ran). Those follow-ups (`installers.follow_ups`) also take the steps they
depend on (the rows' `depends`) that aren't done, except root steps, and run in Setup's step order: xtool is
rebuilt before the SDK's darwin-tools repair that needs it, also when xtool was already outdated before (the scripts
downloaded fresh next to an older xtool build). A follow-up whose dependency still isn't done is logged, not run.
`--all` runs the same chain and skips what it already ran. So it redoes only what changed:

- **xtool** when `XTOOL_SHA` moved (the folder name tells which commit a build is from, no hashing), or when the build
  lacks the sign-in helper server fix below.
- **The SDK's darwin tools** (actool, ibtool, momc, xcstringstool) when their inputs changed. `install-toolchain.sh`
  rebuilds them on every `--repair` (`install_darwin_tools` runs `swift build` in `tools/darwin-tools` and copies
  the tools in) but has no staleness check of its own, and the SDK stamp (`darwinTools=1.1.0`) did not change for
  v0.4.8's AssetKit bump or v0.4.10's actool and ibtool changes. Setup compares mtimes instead: git rewrites only
  the files a commit changes and the install gives actool a fresh mtime, so any of
  `tools/darwin-tools/{Package.swift,Package.resolved,Sources/}`,
  `tools/{ibtool,ibmac.py,xcstringstool,xcstrings_symbols.py,momc,nibarchive.py,keyorder.py}` or
  `patches/OpenAppleMacros-backticked-state.patch` (which the same `--repair` applies before it rebuilds the macro
  server, v0.4.10) newer than the SDK's actool marks the SDK `broken` (about 20 stats per `setup check`).
- **The SDK itself** only when `XTOOL_SDK_VERSION` (the stamp) changed: from the spare copy if one has the new
  stamp, otherwise it needs the Xcode download (logged, not run).

## The SDK's linker script

xtool 1.x makes every app record its deployment target as its SDK version, and iOS 26 and later then show it in the old
design. `sdk_version.repair()` corrects the bundle's `toolset/bin/ld64.lld` script (a small edit, no download, no root).
It runs in `setup check` (the only thing that command writes), at the start of `setup install`, after each installed step
and each SDK repair (an update's rollback runs one), since those write xtool's own script again, and before a build. The `sdk` row stays `done`. It is `broken` with time "seconds" only when the
script couldn't be written, and its detail says so when the script is one iOS Studio doesn't know.
See [features/sdk-version.md](features/sdk-version.md).

## The patches on xtool

The pinned fork commit lacks three fixes that upstream xtool released in 1.25.1 and 1.26.0, so Setup applies them to
the source before it compiles xtool (`sources.patch_xtool`). They are upstream's own commits, `Sources/` only, in
`helper/patches/xtool/`:

| Patch | Upstream | What it does |
|---|---|---|
| `522-storage-permissions.patch` | [#522](https://github.com/xtool-org/xtool/pull/522), 1.25.1 | the saved Apple sign-in (`~/.config/xtool/data`) is readable by you only (0600 files, 0700 folder); xtool also fixes the files it finds there |
| `539-anisette-server.patch` | [#539](https://github.com/xtool-org/xtool/pull/539), 1.26.0 | default sign-in helper server `ani.sidestore.io` instead of `mac-ani.jkcoxson.com`, which is often down; `XTL_OMNISETTE_URL` picks another |
| `540-grandslam-retry.patch` | [#540](https://github.com/xtool-org/xtool/pull/540), 1.26.0 | retries Apple's sign-in service when it answers 503 |

We keep the fork and patch it instead of moving to 1.26.0 because 1.26.0 doesn't have the fork's packaging, app
extension and build server commits. `pins.XTOOL_PATCHES` lists each file with its SHA-256 and a text its sources have
once they contain the fix:

- A pinned commit that already has the text skips that patch, so a newer omarchy-apple-dev pin (Latest too) that
  includes the fixes needs no change here.
- A patch that is damaged or doesn't fit stops the step with `xtool-patch` before anything is compiled. The installed
  xtool stays. xtool is never built without a fix.
- After the build, the binary may not contain the old server unless it also has `XTL_OMNISETTE_URL`
  (`facts.binary_has_old_server`). `setup check` runs the same test on the installed xtool, which is how builds from
  before the patches get their Repair. The rebuild has the same commit and folder as before, so the new binary has to
  start before it replaces the old one.

To add or drop a patch: `git diff <commit>^ <commit> -- Sources` in an xtool-org/xtool clone, read it, check that it
applies to the pinned commit and compiles, then update `XTOOL_PATCHES`. When a tested pin contains all three, delete
the files and the list.

### The sign-in helper server

With an Apple ID sign-in, Apple wants headers that only Apple's own software can make (`X-Apple-I-MD`,
`X-Apple-I-MD-M`). xtool gets them from an "omnisette" server run by a third party: `ani.sidestore.io`, from the
SideStore project, unless `XTL_OMNISETTE_URL` is set in iOS Studio's environment or a project's build settings. The
helper passes it on to xtool only if it is an `https://` address, or `http://` on this computer (`localhost`,
`127.x.x.x`, `[::1]`), because the identifier below would otherwise travel unencrypted; with any other address,
signing in, the account lists and signed builds stop with `insecure-server` (`check_signin_server()` in
`core/subproc.py`).

xtool contacts the server whenever it signs in, reads the account lists or signs an app. From xtool's code
(`OmnisetteADIProvider.swift`), the server receives:

- a random identifier xtool made for this computer,
- the provisioning data Apple issued for that identifier (`spim`, `ptm` and `tk` once, then `adi_pb` each time),
- your IP address, as every server does.

It doesn't receive your Apple ID, password, 2FA code, session token, certificates, keys or app. Those go to Apple only.
A sign-in with an App Store Connect API key doesn't use this server.

A new server can make Apple drop the saved session ("Your session has expired", HTTP 401). That is reported as
`not-signed-in` with a Sign in button.

## Pins and the update channel

The versions Setup installs resolve in one place, `setup/channel.py` `effective_pins(channel=None, override=None)`,
and every installer, row and `toolchain info` `pinned` value reads the result from `ctx.pins` (never the
`pins.py` constants directly):

- **tested** (the default, settings.json `"toolchainChannel"`): `pins.py`, the versions this iOS Studio release
  was tested with. This is the behaviour without the updates feature.
- **latest**: the setup state's `"channelPins"` (`{<id>: {version, sha256|commit, at}}`, written by an update
  only after its post-update check passed) laid over the tested pins. An entry that can't be verified (a binary
  without a SHA-256, an apple-dev commit that isn't a full SHA) is ignored. So is a version older than the tested
  pin: an iOS Studio release that moved past it wins, and a newer one you chose stays. An apple-dev commit has no
  order, so an applied one stays until Updates installs another.
- **override** (same shape, an update's target) wins on either channel.

The rows say which pin they compare against: "At the tested version …", "(latest: 11.50.0)", or for an older
apple-dev checkout "iOS Studio is tested with …" / "the Latest channel has … (untested)"; `toolchain info` items carry
the same word as `pinWord` next to `pinned`. xtool has no pin of
its own: it follows the `XTOOL_SHA` of the omarchy-apple-dev checkout. Switching to **latest** with nothing applied
yet changes nothing; switching back to **tested** makes the rows compare against `pins.py` again (an apple-dev
checkout at a newer commit then shows **Update**).

## Backups during an update

An update keeps the previous version until its post-update check passes. `channel.backup(component)` sets it aside
before the install, runs with `Ctx(flags, pins, keep_previous=True)`, then calls `Backup.discard()` (it works) or
`Backup.restore()` (it failed or was cancelled), newest component first:

| Component | backup() | restore() | discard() |
|---|---|---|---|
| `ipsw`, `rcodesign` | copies `~/.local/bin/<tool>` to `~/.cache/ios-studio/updates/prev/` | copies it back (removes the new one if there was none) | deletes the copy |
| `pymobiledevice3` | renames the venv to `venv.prev` (same folder, instant); `i_pymd3` then doesn't delete anything | deletes the new venv, renames `venv.prev` back | deletes `venv.prev` |
| `xtool` | remembers the link target; `i_xtool` doesn't prune old builds | relinks the old build, prunes the new one | prunes every other build (as a normal install does at once) |
| `apple-dev` | remembers HEAD and the SDK's actool mtime | `checkout --detach` the old HEAD; re-runs `install-toolchain.sh --mode full --repair` only if the update reinstalled the darwin tools (actool mtime changed), otherwise sets the rewritten darwin-tools inputs' mtimes back so the SDK stays `done` | nothing |

Each backup serialises itself (`to_json()` → `{kind: binary|venv|xtool|apple-dev, component, …}`, back with
`Backup.from_json()`) for the update's in-progress marker, so the next run can put back what a killed one set aside.

Backups are cleared under `fileio.lock(~/.local/state/ios-studio/updates.lock)` (`channel.updates_lock()`), held by an
update while it runs. Leftovers of an interrupted update show in `toolchain disk` as **Previous versions from
updates** (`update-backups`, safe to clean); `toolchain clean --item update-backups` refuses with `busy` while an
update runs.

## Streaming events (install, xip, clean, remove-all)

`step {id,title,state: running|done|failed|skipped, error?}`, `progress {step, fraction|null, detail, eta}`,
`log {step, text}`, `prompt {kind:"confirm", message, options}`, `done {ok, data|error}`.
`setup xip --watch` adds `watching {dir, needed, expectedSize}`, `download {file, size, expected, fraction, rate, eta}`,
`found {path, file, size}`, `rejected {xip, message}`; it ends with `done {ok:true, data:{xip}}` once a valid,
version-matched .xip is there (it keeps watching after a rejected file).

Every streamed command emits a heartbeat `progress` every 2 s (`runtime.StreamProgress`). It follows real numbers
when the output has them: build tasks (`[n/m]`, and swift-build's `[n / m]` with thin spaces), else `NN %` lines.
SwiftPM's per-package `[n/m] Fetching …` / `[n/m] Downloading …` counters only redraw: they are neither logged nor
taken for the build. Before real numbers arrive the bar runs on elapsed vs. estimate, up to 95 % (25 % for xtool, whose
package download and planning come first). Once they start, they fill the rest of the bar from where the estimate
got to (never backwards), the detail says "n of m", and the ETA follows the task rate since then.

`install-toolchain.sh --repair` ends with a "Survive status" block; its `pairing:` lines look in one folder only,
its `auth:` lines name a terminal command (before v0.4.10 they also looked for the sign-in in `~/.local/share/xtool`;
since then they read `~/.config/xtool/data/XTLAuthToken` and call a left-over `~/.local/share/xtool` an older
xtool's sign-in), and Setup's Apple Account and iPhone rows already say how those stand. So Setup drops exactly those
lines inside that block (`installers.survive_noise`) and keeps the rest, errors included.

## Safety

- Root: one `pkexec /usr/bin/bash -c <program>` per step (or per "Install everything"); never sudo. The password
  dialog names `/usr/bin/bash` (cut short, as pkexec cuts any long command). On Omarchy 4.6 and later it also says
  why, for example "iOS Studio Setup: Installing Swift": right before pkexec, `runtime.polkit_reason()` runs
  `omarchy-shell -q omarchy.polkit expect <the prompt's command line> <reason>`. On an older Omarchy that call does
  nothing and the dialog has no reason. Every task is a fixed flag; the only values the caller passes are package names
  (`--packages`, repeatable, the lists add up and duplicates drop; lowercase words only, none starting with `-`,
  and pacman gets them after `--`) and the name of a pinned AUR recipe (`--aur-build swift-bin|uxplay|python312`,
  never a path).
- pkexec never gets the path of a file you can write. `runtime.root_program()` reads `helper/root/root-tasks.sh`
  and `xcspec.py` once, checks both against `pins.ROOT_SHA256` and passes their text to `/usr/bin/bash` as one
  argument. That text is fixed before the password prompt opens, and root opens neither file, so replacing one
  during the prompt changes nothing. A file that doesn't match its pin is refused before the prompt
  (`untrusted-root-script`, fix → Setup).
- AUR packages are built from inputs no other account can change, by an account nothing else runs as, and root
  installs only its own copies of the result. For each recipe, `root-tasks.sh`:
  1. makes a new folder under `/var/tmp` (mode 0700, root's) and checks it is a real folder only root can open;
  2. downloads each recipe file there, as root, at the pinned AUR commit and checks its sha256 against the value in
     the script (the PKGBUILD then pins its sources with `sha256sums`);
  3. installs the dependencies that checked `.SRCINFO` lists;
  4. copies in what the helper downloaded ahead (Swift's 1 GB), reading it as you, never as root, and writing it
     only into root's own folder; makepkg checks its sha256 like any other source;
  5. builds in a transient systemd unit (`systemd-run -p DynamicUser=yes`): a throwaway user no other process has,
     the recipe mounted read-only, writes only to its own `StateDirectory` under `/var/lib/private` (which only root
     can enter), a clean environment and an empty HOME (your `makepkg.conf` and environment don't reach the build),
     `NoNewPrivileges`, a private `/tmp` and a 3-hour limit. Not the shared `nobody` account, whose other processes
     could change files between root's check and its use;
  6. waits for the unit to end (systemd kills every process of the build user with it) and checks it is gone;
  7. copies (never moves) only the packages the `.SRCINFO` names (`<pkgname>-<ver>-<rel>-<arch>.pkg.tar`; no
     `-debug` package or stray file) into a second new root-only folder. Each must be a plain file: a link, a pipe,
     a folder or a file with a second name stops the install. The copy is a new file, so nothing opened earlier
     can write to it;
  8. runs `pacman -U` on those copies and removes both folders and the unit's state (also after a failure or an
     interrupt; folders left by a killed run are removed by a later build once they are a day old).

  makepkg runs without `--skippgpcheck`: none of the pinned recipes has a signature (`.sig`/`.asc`) source, so a
  future pin that adds one fails until its key is handled on purpose. These pins aren't on the update channel
  (Toolchain › Updates only reports a newer swift-bin). To move one, read every recipe file at the new commit
  (`git ls-remote https://aur.archlinux.org/<pkg>.git`), then change the commit in `pins.AUR_COMMITS` and the
  commit and sha256 values in `root-tasks.sh`.
- What this doesn't cover. iOS Studio is installed in your home folder, so a program that already runs as you can
  change the helper itself before you start it, or open its own password prompt. The checks above stop a file or
  package from being swapped under a prompt you approve; they can't make your own account trusted. Read a
  password prompt you didn't expect with care.
- `~/.cache/ios-studio/aur/swift-bin` (`pins.AUR_DIR`, always under `~/.cache` and not `$XDG_CACHE_HOME`, which
  root can't see) holds Swift's recipe, read only to learn what to download, and the download itself. Nothing in it
  is run or installed as root without the checks above. UxPlay's and python312's sources are downloaded during the
  build.
- Each edit of `/etc/pacman.conf` (hold, unhold) first copies it to `/etc/pacman.conf.bak-ios-studio-<time>`;
  only the newest 3 copies are kept.
- `toolchain remove-all` undoes Setup's system changes in its one password prompt: unholds and removes swift-bin
  (unless `--keep-swift`), removes the usbmuxd drop-in, deletes exactly the ufw rules screen mirroring added
  (`--remove-ufw-uxplay` repeats them with their comment, so ufw never deletes a rule of your own for the same
  ports), and disables avahi only if Setup enabled it (`avahiEnabledBySetup`, then forgotten). The UxPlay,
  Wireshark and python312 packages and the system packages stay: other software may use them.
- `toolchain clean` deletes only the paths of allow-listed items computed by `disk_items()`, each checked
  against fixed roots. "Old xtool builds" lists every `xtool-*` build and source tree but the active one, in both
  layouts. `toolchain remove-all` deletes `~/.local/lib/omarchy-apple-dev` and `~/.cache/omarchy-apple-dev` whole and keeps
  `~/.config/xtool` (Apple sign-in) unless
  `--remove-auth`, always keeps pairing records and projects.
