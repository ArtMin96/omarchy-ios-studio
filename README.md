# iOS Studio

[![CI](https://github.com/ArtMin96/omarchy-ios-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/ArtMin96/omarchy-ios-studio/actions/workflows/ci.yml)

Build iPhone apps on Omarchy Linux and run them on your own iPhone, without a Mac.

![iOS Studio home page](docs/screenshots/home.png)

iOS Studio is a desktop app for [Omarchy](https://omarchy.org/). It installs the iOS toolchain, signs you in to your Apple ID, pairs your iPhone and builds your apps. After the install below, you can do everything from the app window. It uses your Omarchy theme and font and changes with them: cards, rows and controls are soft layers of the theme's own colours, so every theme, dark or light, looks native.

## What it does

| Page | What you do there |
|---|---|
| Home | See your next step, what's ready, your iPhone, how many days until apps need re-signing, your apps with Run, and recent builds and crashes. |
| Setup | Install Swift, xtool, the iOS SDK and the iPhone tools with one button. It also makes your apps record the real iOS SDK version, so iOS shows them in its current design. |
| Apple ID | Sign in and see your team, certificates, profiles and the free-account limits. |
| iPhone | Pair your phone and work with it: see the list below. |
| Calls | Call people through your iPhone over Bluetooth: your recent calls, your contacts with a search, or a number you type. Off until you turn it on; contacts and recent calls have their own switch. |
| Projects | Create an app from a template, build it, run it on your iPhone and re-sign it. New apps come with `AGENTS.md` and `CLAUDE.md`, so coding agents build through iOS Studio instead of looking for Xcode. A failed build lists each problem with its file and line, or with a hint when the problem is outside your code. Watch mode (in the Run button's menu) compiles on every save, so errors show up in Problems a few seconds after you stop typing (optionally running the app after each clean build); the card and the sidebar show how the last compile went. Hot reload (a switch on the project card) puts the Swift code you save into the app already running on your iPhone a couple of seconds later, without a new build and install, which is the closest thing to SwiftUI previews on Linux; a change it can't swap in, such as a new type or stored property, is refused with the reason and a Run again button. Each project card warns about settings mistakes before you build: misspelled `xtool.yml` keys, a missing camera or location permission text in `Info.plist`, a bad icon, entitlements a free Apple ID can't use, an asset catalog that `Package.swift` doesn't list as resources (xtool would leave it out of the app). Format project (in the card's ⋮ menu) shows swift-format's changes as a diff before writing them, using the project's `.swift-format`, and Lint project puts style warnings from swift-format (and SwiftLint, if installed) in Problems with their file and line, apart from the build's own problems and hideable. Debug in editor attaches VS Code's or Zed's debugger to the app on your iPhone: press F5 in the editor, and breakpoints stop the app with its stack and variables, and `p` and `po` print Swift values in the editor's debug console. Set icon… makes the app icon from any picture: it shows how it looks on the Home Screen, then saves a 1024×1024 PNG without transparency and sets `iconPath` in `xtool.yml`. Run tests (in the card's ⋮ menu, next to Check build) runs the project's unit tests on the computer with `swift test`, no iPhone needed: XCTest and Swift Testing tests of logic in a library target that only uses Foundation, each failure with its file and line, also in Problems; the App with unit tests template comes with one. Packages… lists a project's Swift packages and adds one by its Git URL (fetched and linked to the app, then a compile-only Check build), updates them or removes one after showing the change to `Package.swift`. Run presets save launch arguments, environment variables and an app language per project, so Run can open the app in German or with a debug flag; the Run button's menu picks one. Projects that build through their own scripts get build settings: a prebuild command, environment variables, an open-file limit and permission to build a generated `xtool.yml`. |
| Logs | Read your iPhone's live log, see what your app prints (`print()`), open crash reports with the file and line your app crashed on, and look back at build logs. |
| Toolchain | Check versions and disk usage, free space, repair or remove everything. The app checks for toolchain updates once a day: stay on Tested (the versions this release was tested with) or switch to Latest, and an update that fails its check is undone. |
| Settings | Project folders (Browse… uses your desktop's file chooser), your editor (Omarchy's default, which is Plain on a new Omarchy 4.6 install) and Swift completion for it (Zed, Neovim with LazyVim, VS Code: set up in one click), phone calls (answer your iPhone's calls in a popup on this computer, with your contacts' names if you like; off by default), notifications, automatic re-signing, which toolchain versions to use (tested or latest), AI agents (and whether new apps get agent instructions), a launcher shortcut you pick by pressing it, tiled or floating (without Omarchy 4.6's extra titlebar), a solid window when Omarchy makes windows see-through. |

On the iPhone page you can:

- manage installed apps and fake the phone's location, or move it along a GPX route
- rotate or restart the phone, send copied text to it and back, and collect a sysdiagnose
- replace an outdated developer image, which Apple's developer tools on the phone run from
- watch the screen live, take screenshots and record short videos for bug reports
- save a screenshot as a screen's baseline and compare later ones with it, with the changes highlighted (iPhone › Screen › Compare: baseline, current and diff side by side)
- read the app on the screen as a list of buttons and texts, press them on the phone, and run Apple's accessibility audit
- import photos and videos from the camera roll, and feed camera code test images
- open an app for its details: browse and change its files, look inside what your own apps saved (UserDefaults, SwiftData and Core Data stores), edit a default, and reset an app to its first launch (iPhone › Apps › the app: Defaults, Stores, Reset and Files)
- switch the phone to dark mode, large text, more contrast or less motion to test your app, and put your own settings back with one press
- make the phone act as if it's on a slow network, running hot or with a slow GPU, and record an app's traffic over USB
- measure an app's CPU, memory, energy and frame rate, with a report of anything unusual
- capture a backtrace or stop at breakpoints in your own apps with LLDB, and print Swift values with `p` and `po` while the app is paused

![iPhone › Performance](docs/screenshots/performance.png)

On the Calls page you call people through your iPhone, and its calls ring in a popup here, also while the window is closed.

**Known problem: the other side may not hear this computer's microphone.** We saw it with one iPhone 17 Pro and one laptop that has a common Intel Bluetooth adapter, and we are working on the cause. Until it is fixed, move the call's sound to the iPhone with the Audio button on the iPhone's call screen. You still answer, end and start calls here. See [Phone calls](docs/features/calls.md#if-the-other-side-doesnt-hear-you).

![Calls › Recents](docs/screenshots/calls.png)

![The popup for a ringing iPhone: photo, name and number, Decline and Answer](docs/screenshots/calls-popup-ringing.png)

Press `?` in the app to see the keyboard shortcuts. Most actions have a single-key shortcut, shown as a keycap next to the action in menus and tooltips.

## What Linux can't do

- There is no iOS Simulator on Linux, so your apps run on a real iPhone.
- UIKit and SwiftUI only exist on Apple platforms, so UI code can't run on the computer, and there's no UI testing or XCTest on the iPhone. Unit tests of logic that only uses Foundation do run on the computer (Run tests on a project card); screens are checked on the iPhone.
- The iOS SDK only comes inside Apple's Xcode download. You download it once in your browser with your Apple Account (a free one works), and iOS Studio does the rest.
- A free Apple ID signs apps for 7 days and allows 3 of your apps on a phone at a time. TestFlight and the App Store need a paid Apple Developer Program membership.

## Install

You need Omarchy 4.0 or newer (it's tested on 4.6). iOS Studio installs as an Omarchy plugin: there's no script to download or run. Add it from the [Omarchy plugin marketplace](https://plugins.omarchy.org/), or in a terminal (Super + Return) with Omarchy's plugin command (`omarchy plugin install` is the same command):

```bash
omarchy plugin add https://github.com/ArtMin96/omarchy-ios-studio --enable
```

`--enable` puts the button on the bar right away (it asks which section; without it, Omarchy asks whether to enable it). The plugin is a bar button with a phone icon.

### The first click

1. Click the phone icon in the bar. iOS Studio isn't installed yet, so a panel asks "Install it now?" and lists every change it will make (see below). Esc or Cancel stops here.
2. Install copies iOS Studio from the plugin folder to `~/.local/share/omarchy-ios-studio` (nothing is downloaded) and adds it to the app launcher. It takes a few seconds and doesn't ask for your password.
3. iOS Studio opens on its Setup page, which installs the iOS tools (see First run).

After that the button opens iOS Studio, or brings its window to the front, and offers an update when the plugin has a newer version (see Updating). You can also open it from the app launcher or with `ios-studio`.

`ios-studio <page>` opens the app on a page, or brings it to the front if it's already open. The pages are `home`, `setup`, `account`, `device`, `calls`, `projects`, `logs`, `toolchain` and `settings`. Run `ios-studio --help` for the other options.

### What the install changes

The install (the plugin's `install.sh`, run by the panel) only changes files in your home folder and doesn't need your password:

- `~/.local/share/omarchy-ios-studio`: the app folder (copied here from the plugin folder)
- `~/.local/share/applications/ios-studio.desktop` and `~/.local/share/icons/hicolor/scalable/apps/ios-studio.svg`: the app launcher entry and its icon
- `~/.local/bin/ios-studio`: the `ios-studio` command (a link into the app folder)
- `~/.config/omarchy/hooks/theme-set.d/ios-studio-theme`: an Omarchy theme hook that recolours an open window
- `~/.config/hypr/hyprland.lua`: two marked blocks, then `hyprctl reload`. `-- ios-studio: opacity rule start` / `end` keeps the window solid when Omarchy makes windows see-through (Window Transparency › Glassy, or Super + Backspace); windows are solid otherwise. Settings › Keep the window solid turns it off, and later installs and updates then leave it out. `-- ios-studio: titlebar rule start` / `end` stops Omarchy 4.6 from drawing its titlebar over iOS Studio's own header when the window floats; on older Omarchy versions, which have no titlebars, it does nothing. The file is backed up first to `~/.local/state/ios-studio/backups/` (the newest 10), and the change is undone, byte for byte, if Hyprland fails to reload, can't be checked or reports a new error. A missing `hyprland.lua` is never created.
- `~/.config/ios-studio`, `~/.local/state/ios-studio` and `~/.cache/ios-studio`: folders for settings, history and caches
- the `Commons` and `Ui` links inside the app folder, to Omarchy's UI kit

It adds no timers or services and installs no packages. The iOS tools come from the Setup page, which asks for your password once for the system packages. Three things are off by default and only added when you turn them on: automatic re-signing in Settings (a systemd user timer), phone calls in Settings or on the Calls page, and the launcher shortcut in Settings. Phone calls add two systemd user units: `ios-studio-calls.service` waits for your iPhone's calls over Bluetooth, and `ios-studio-calls-failed.service` only runs to tell you when the first one keeps failing. Showing contacts needs the package `bluez-obex`, which a button installs; you're asked for your password once. Turning phone calls off removes both units.

### Updating

1. Update the plugin with `omarchy plugin update io.github.artmin96.ios-studio` (or `omarchy plugin update` for all plugins). That brings the plugin folder up to date, not iOS Studio itself.
2. Click the phone icon. When the installed copy is older than the plugin, the panel says "Update available", lists what the update does and asks first. Update moves `~/.local/share/omarchy-ios-studio` forward to the plugin's version, copied from the plugin folder (nothing is downloaded), repairs the launcher entry, the command, the theme hook and the Hyprland rules, and opens iOS Studio. Reopen it if it was already open.

Your settings, history and projects are left alone. If you changed files in the app folder or made commits there, the update stops with a message and changes nothing. A git checkout made for development (see From source) isn't updated by the button.

### From source

To work on iOS Studio itself, see [CONTRIBUTING.md](CONTRIBUTING.md): a git checkout of `main` with its own launcher entry, which the bar button doesn't update. There are no tagged releases yet, so the plugin and `main` are the same; once releases are tagged, each one on the [releases page](https://github.com/ArtMin96/omarchy-ios-studio/releases) will carry a source tarball with a `.sha256` file.

## First run

1. On the Setup page, press Install everything. It takes 30 to 45 minutes and needs 15 to 20 GB of disk while it builds.
2. Setup opens Apple's download page. Sign in, download the Xcode version Setup names (not a beta) and leave the file in Downloads. iOS Studio finds it and builds the iOS SDK from it.
3. Sign in to your Apple ID with your email and password, then the 6-digit code Apple sends to your other devices.
4. Plug in your iPhone, unlock it and tap Trust. iOS Studio sets up Wi-Fi at the same time, so you won't need the cable after this. Then turn on Developer Mode on the phone (Settings › Privacy & Security › Developer Mode) and let it restart.
5. On Projects, press New app, pick a template, then Run. The first time, trust your Apple ID on the phone in Settings › General › VPN & Device Management.

The [user guide](docs/guide.md) walks through each page. If something goes wrong, see [troubleshooting](docs/troubleshooting.md).

### What Setup changes on your system

Setup asks for your password once per step (or once for Install everything) and makes only these changes outside your home folder. [docs/setup-steps.md](docs/setup-steps.md) has each step's details and the [safety rules](docs/setup-steps.md#safety) the root step follows.

- Packages: the system packages each step needs, from the Arch repositories, and Swift (`swift-bin`) built from a pinned AUR recipe. Screen mirroring adds `uxplay` and debugger support adds `python312`, both built the same way.
- `/etc/pacman.conf`: `swift-bin` added to `IgnorePkg`, so a system update doesn't move Swift off the version that matches the iOS SDK. The file is backed up first.
- `~/.config/omarchy/hooks/pre-refresh-pacman.d/ios-studio-hold-swift-bin`: an Omarchy hook that puts that `IgnorePkg` entry back when `omarchy refresh pacman` resets `pacman.conf`.
- Three build settings in Swift's own SwiftBuild `.xcspec` files, so localized files build on Linux.
- `/etc/systemd/system/usbmuxd.service.d/ios-studio-restart.conf`: restarts the iPhone USB service if it fails.
- Screen mirroring only: turns on `avahi-daemon` and, when ufw is on, opens UxPlay's ports to your local network (rules commented `iOS Studio UxPlay` / `iOS Studio mDNS`).

Toolchain › Remove everything undoes these, except the system packages, `uxplay` and `python312`, which other software may use.

## AI agents

iOS Studio comes with an MCP server, so coding agents can build, run and debug your iPhone apps. Open Settings › AI agents and click Connect next to Claude Code, Codex, opencode, Cursor, Gemini CLI, Crush or Zed. When a build fails, the agent gets each error sorted by kind (compiler, linker, Swift packages, signing, iPhone, toolchain or project settings) with a hint naming the tool that fixes it, so it rarely has to read the raw log. It can turn on compile on save and wait for the errors after each edit, or turn on hot reload, start it and wait for each reload's result on the phone. It can check a project's settings for mistakes before building, and set up Zed, Neovim or VS Code for Swift completion. It can save run presets (launch arguments, environment, language) and launch your app with one, for example to check it in German. It can add a Swift package by URL and link it to the app, update packages and remove one (after showing the change to `Package.swift`). It can run a project's unit tests on the computer and get the failing tests with their file and line. It can also read what your app prints while it runs, and set up a project so you can debug it from VS Code or Zed with F5. New projects include an `AGENTS.md` (and a `CLAUDE.md` that imports it) telling the agent there's no Mac or Simulator and which tools check a change, and the `verify_change` prompt walks it through that check. It can read the app's screen as data (the buttons and texts VoiceOver reads), press a button on your iPhone to check that a change works, and run Apple's accessibility audit. It can read an app's saved settings and SwiftData or Core Data stores, change a setting, and reset the app to its first launch. It can list toolchain updates and, once you agree, install them, with the same rollback as the app. Agents can't sign in to your Apple ID or pair your phone for you, and they ask before they delete anything or change a project's build settings. See [docs/mcp.md](docs/mcp.md).

## Uninstall

1. If you want the iOS tools gone too (Swift, xtool, the iOS SDK and caches), open Toolchain › Remove everything first. Your projects and iPhone pairing stay. Toolchain › Remove everything also deletes the firewall rules screen mirroring opened, and turns avahi off again if Setup turned it on.
2. Open Settings › Uninstall iOS Studio (or run `ios-studio --uninstall`). It removes the launcher entry, the icon, the `ios-studio` command, the theme hook and iOS Studio's Hyprland rules and shortcut. It also turns off automatic re-signing and phone calls, which removes their background service, and disconnects any AI agents you connected, then quits. Phone calls come first: if they can't be turned off, nothing is removed, iOS Studio stays, and the Uninstall card (or the last line of `ios-studio --uninstall`) says why. Uninstall again once that is fixed.
3. Remove the bar button: `omarchy plugin remove io.github.artmin96.ios-studio`. Removing only the button leaves iOS Studio installed; steps 1 and 2 remove the app.
4. Delete the app folder. Settings › About shows where it is; it's `~/.local/share/omarchy-ios-studio` unless you run iOS Studio from a git checkout. Your settings, history and caches stay in `~/.config/ios-studio`, `~/.local/state/ios-studio`, `~/.local/share/ios-studio` and `~/.cache/ios-studio` until you delete them.

## Architecture

iOS Studio is a Quickshell (QML) window on top of a small Python helper, a background service that holds the one
connection to your iPhone, and an MCP server for AI agents. [ARCHITECTURE.md](ARCHITECTURE.md) explains how they fit
together. To work on iOS Studio itself, see [CONTRIBUTING.md](CONTRIBUTING.md).

## More

- [docs/guide.md](docs/guide.md) walks through every page, and [docs/troubleshooting.md](docs/troubleshooting.md) explains the common errors.
- [docs/mcp.md](docs/mcp.md) covers the AI agent tools, and [docs/features/app-console.md](docs/features/app-console.md) how the app console captures `print()`.
- [docs/camera-testing.md](docs/camera-testing.md) has the hook for testing camera code with files.
- [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run iOS Studio from source, run the tests and add a feature; [docs/development.md](docs/development.md) is the detailed reference.
- [docs/features/](docs/features/README.md) has one page per feature: how it works, its limits and the agent tools.
- [docs/features/project-build-settings.md](docs/features/project-build-settings.md) explains build settings for projects that build through their own scripts.
- [docs/features/project-check.md](docs/features/project-check.md) explains the project check: what each check looks for and when it runs.
- [docs/features/run-presets.md](docs/features/run-presets.md) explains run presets: what each field passes to the app, where they're stored and how agents use them.
- [docs/features/editor-setup.md](docs/features/editor-setup.md) explains Swift completion in Zed, Neovim and VS Code: what's set up once, what each project gets by itself, and what each file contains.
- [docs/features/editor-debugging.md](docs/features/editor-debugging.md) explains debugging from VS Code and Zed: the configuration each project gets, what iOS Studio holds open while you debug, Neovim, and the limits.
- [docs/features/appearance.md](docs/features/appearance.md) explains testing with other display settings: what can be changed, how your own settings are remembered and restored.
- [docs/features/calls.md](docs/features/calls.md) explains phone calls: the three setup steps, the popup, the Calls page, what is sent where, and the limits. Known problem: the other side may not hear this computer's microphone; until that is fixed, the call's sound can go to the iPhone.
- [docs/features/screenshot-compare.md](docs/features/screenshot-compare.md) explains screenshot baselines and diffs: what counts as a change, what's ignored, where the files go and the agent tools.
- [docs/features/ui-inspect.md](docs/features/ui-inspect.md) explains reading the screen's elements, pressing them and the accessibility audit: how it works, its limits and the agent tools.
- [docs/features/packages.md](docs/features/packages.md) explains Swift package dependencies: listing, adding by URL, updating and removing, what is checked, and the agent tools.
- [docs/features/unit-tests.md](docs/features/unit-tests.md) explains unit tests on the computer: what can be tested, the App with unit tests template, how a run builds only the tests, the Unit tests sheet and the agent tool.
- [docs/features/hot-reload.md](docs/features/hot-reload.md) explains hot reload: what it adds to `Package.swift`, what happens on each save, what can't be reloaded and why, and why to turn it off before a release build.
- [docs/features/app-data.md](docs/features/app-data.md) explains looking at and resetting an app's saved data: UserDefaults as JSON and editing a key, SwiftData and Core Data stores, wipe and clean reinstall, what needs the app stopped, and the agent tools.
- To report a security problem, see [SECURITY.md](SECURITY.md).

## Credits

iOS Studio is a front end. The hard parts come from these projects:

- [xtool](https://github.com/xtool-org/xtool) builds, signs and installs iOS apps from Linux.
- [omarchy-apple-dev](https://github.com/joshuaswarren/omarchy-apple-dev) turns Xcode's SDK into something Linux can build with, and pins a working toolchain.
- [omarchy-ios-kit](https://github.com/JonathanInTheClouds/omarchy-ios-kit) gave ideas for the daily workflow and the Swift hold.
- [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) talks to the iPhone over USB and Wi-Fi.
- [Omarchy](https://omarchy.org/) and its Quickshell UI kit, which iOS Studio reuses for its look.

## License

MIT. See [LICENSE](LICENSE).
