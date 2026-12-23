# User guide

A short tour of each page, then the tasks you'll do most. For error messages, see [troubleshooting](troubleshooting.md).

Open iOS Studio from the app launcher. You can also jump straight to a page with `ios-studio <page>`: `home`, `setup`, `account`, `device`, `calls`, `projects`, `logs`, `toolchain` or `settings`. Add a tab after a colon (`ios-studio logs:crashes`), or use the shortcut `ios-studio crashes`. If iOS Studio is already open, it comes to the front instead of opening twice. If you added the iOS Studio bar button (an Omarchy plugin), clicking it does the same.

In a narrow window, such as tiled next to your editor, the sidebar shrinks to icons. Hover an icon to see the page name. Badges turn into dots.

## How it looks

iOS Studio draws everything in your Omarchy theme's colours and font. Cards, rows and buttons are soft, rounded layers of the theme's own colours, so a dark or light theme both look native, and a theme switch recolours an open window. Every page lines up on one left edge: the title, section headers, cards and the icons in list rows. Hues are kept for the round icon badges and the charts; green, yellow and red always mean ready, needs attention and failed. Animations follow Hyprland's: with Hyprland's animations off, iOS Studio doesn't animate either.

Single-key shortcuts appear as keycaps next to the action they run, in menus, tooltips and the `?` sheet.

## The pages

### Home

![Home](screenshots/home.png)

From top to bottom:

- Next step: one card with the most useful thing to do now and a button for it. That can be finishing Setup, signing in, connecting or unlocking the iPhone, turning on Developer Mode, renewing signing that's about to run out, creating your first app, or, once everything is ready, running your latest app. When Setup has only an update left (a newer tested version of the iOS build scripts), the card says an update is ready and its Update button opens that step in Setup; everything keeps working meanwhile, and iOS Studio doesn't open Setup by itself for it. While a build runs, the card shows its progress.
- Readiness: a check for Toolchain, iOS SDK, Apple ID and iPhone. Toolchain shows a download arrow instead of a check while an update waits.
- Quick actions: New app, Open Setup, Mirror screen and Connect AI agents.
- The iPhone card shows the name, model, iOS version, connection, battery and Developer Mode, with a fix button when something needs you.
- The Apple ID card shows your account, whether it's free or paid, and how many days are left until your apps need re-signing, with Renew.
- Your apps lists recent projects, each with Run. `j`/`k` move between them and `Enter` runs one.
- Recent builds and Crashes show the last few builds with their result, and the newest crash per app with how many reports it has. Click one to open it in Logs.

On a fresh machine, Home shows what Setup will do instead.

### Setup

![Setup](screenshots/setup.png)

Everything iOS Studio needs, grouped into System, Toolchain, Apple and iPhone. Each step shows whether it's done, missing or broken, how big it is and how long it takes. Broken steps get a Repair button. When iOS Studio moves to a newer tested version of the iOS build scripts, that row shows an Update button instead: your copy keeps working until you press it, and Update downloads the new version and rebuilds only what changed. An xtool built by an older iOS Studio may show Repair because signing often fails with it; you can keep building and signing until you press it.

- Install everything runs every missing step in order. You type your password once, for the system packages and Swift. Everything else goes into your home folder.
- You can stop an install. Finished steps stay installed.
- The Xcode step opens Apple's download page and watches your Downloads folder. When the file arrives, iOS Studio checks that it's the right version and builds the iOS SDK from it. If you already have the file somewhere else, use "I already have it…".
- The iPhone steps walk you through Trust, Developer Mode and trusting your own apps.

### Apple ID

![Apple ID](screenshots/account.png)

Sign in with your Apple ID (email, password, then a 6-digit code). Teams on the paid Apple Developer Program can sign in with an App Store Connect API key instead.

Once you're signed in, the page shows:

- your team, its ID, and whether it's free or paid
- when your apps' signing runs out, with a Renew now button
- the free-account limits and how much of each you've used: new App IDs this week (10), registered devices, and the 7-day signing period
- your provisioning profiles, certificates, App IDs and registered devices

Sign out is at the bottom. Apps already on your phone keep working until their signing runs out.

### iPhone

![iPhone](screenshots/iphone.png)

If no phone is paired, the page offers two ways to pair: with a cable (any iPhone) or over Wi-Fi only (iOS 27 or later). Once paired, it shows the phone's model, iOS version, battery, storage, Developer Mode and connection, with these tabs:

| Tab | What it does |
|---|---|
| Apps | Lists installed apps, yours first. Open, stop or remove an app, or copy its bundle ID. Click an app for its details: its files and, for your own builds, its saved data. See [App details](#app-details) below. |
| Screen | Watch the phone's screen, record short videos for bug reports, and take screenshots. Elements lists the buttons and texts of the app on screen and presses them; Audit runs Apple's accessibility audit; Compare checks a screen against a saved screenshot of it. See [Screen](#screen) below. |
| Appearance | Test your app in dark mode, with large text, more contrast, less motion and so on, and put your own settings back with one press. See [Appearance](#appearance) below. |
| Files | Import photos and videos from the camera roll, and test camera code with files. See [Files](#files) below. |
| Location | Makes the phone think it's somewhere else. Pick a city, type coordinates, or play a GPX route to test navigation and tracking. Restore real location puts it back. |
| Network | Test how your app copes with a bad connection: make the whole phone act as if it's on Edge, 3G, LTE, DSL or a lossy network, or running hot, or with a slow GPU. Record an app's traffic over a USB cable and see which servers it talks to. See [Network](#network) below. |
| Performance | Measures one app over time: CPU, memory, energy, frame rate, network, disk and battery, with a report of anything unusual. See [Measure how my app performs](#measure-how-my-app-performs). |
| Debug | Pauses one of your own apps to show what every thread is doing, or stops it at breakpoints so you can step through your code. See [Debugging](#debug-my-app-on-the-iphone). |
| Profiles | The signing profiles on the phone, active and expired. |
| Info | Name, model, iOS version, UDID, serial number, network addresses, battery (level, temperature, charge cycles), storage and the developer image. Under Maintenance: collect a sysdiagnose and restart the iPhone. |

The developer image is what Apple's developer tools on the iPhone run from. iOS Studio loads it once per restart. The first time, and after an update of the iPhone tools, it downloads the image (about 20 MB); the iPhone page shows the progress, and everything that doesn't need the image keeps working. When yours is older than the newest one, the iPhone page shows Update developer image. Updating refuses while mirroring, a debugger, a measurement or another session uses the image: stop that first.

The link button at the top pairs another iPhone. The phone reconnects by itself whenever it's reachable.

#### Screen

![iPhone › Screen while recording](screenshots/screen.png)

Press Start live view to watch the phone. The badge next to the title says how it's shown and how many frames a second actually arrive. There are three ways to show it:

- Smooth streams the screen as video on iOS 27 or later, which is much smoother than screenshots. While it runs, the phone shows its screen-sharing indicator and apps can't use the camera or microphone. If an app is already using them, or the phone runs an older iOS, the view switches to screenshots by itself and says why.
- Screenshots works on every iPhone and leaves the camera and microphone alone. The phone sets the pace: over Wi-Fi each screenshot takes about 0.6 seconds on a busy screen, so expect 1.5 to 2 frames a second, a little more when the screen is still. Speed caps it lower.
- AirPlay opens UxPlay, a separate receiver window with sound. On the phone, open Control Center › Screen Mirroring and pick iOS Studio. If UxPlay isn't installed, the button takes you to its Setup step.

Record saves a short video of the screen, up to 30 seconds, 1 minute or 5 minutes. The phone shows REC and a timer while it records, and Stop recording ends it early. The video is an MP4 in `~/.cache/ios-studio/recordings/`. Show in folder and Copy path help you attach it to a bug report, and the finished video plays inline when Qt Multimedia is installed. Recordings in Screenshots mode need ffmpeg; if it's missing, the error has a button that installs it from Setup.

Rotate left and Rotate right turn the iPhone a quarter, as if you turned it in your hand, to check landscape layouts. Send clipboard puts the text you copied on this computer on the iPhone's clipboard, and Get clipboard does the reverse. iOS Studio reads either clipboard only when you press a button, and only text. What you get from the iPhone is kept out of Omarchy's clipboard history, because it may be a password. Some apps, such as Notes, need up to a minute to hand over what you copied. These four buttons need iOS 27 or later.

Take screenshot saves a full-resolution still. Save to Pictures and Copy image use the latest frame or screenshot.

The tabs beside the phone switch between this Live view, Elements and Audit, which read the app on the screen (see [Read the screen and check accessibility](#read-the-screen-and-check-accessibility)), and Compare, which checks the screen against a saved baseline (see [Check a screen against a baseline](#check-a-screen-against-a-baseline)).

#### Appearance

Changes the iPhone's display settings, so you can see how your app copes without digging through Settings on the phone: light or dark, text size, Increase Contrast, Reduce Motion, Reduce Transparency, a red/green colour filter, the Liquid Glass opacity, and Show borders, which outlines every view. They affect every app on the phone and need Developer Mode.

Your own settings are remembered before the first change, also if the computer crashes. Each changed setting says what yours was, and Restore puts them all back. The changes stay until you do that, so the tab shows how many there are. The iPhone can't tell what Increase Contrast and Liquid Glass are set to: Restore sets them to off and 100%, so set them again on the phone if yours were different. More in [features/appearance.md](features/appearance.md).

#### Location

Pick a place or type coordinates, and every app on the phone sees that position. To make it move, press Choose GPX file… in the Route card, pick a speed (1× to 10×) and press Play route. The file's recorded times set the pace; without times the phone moves at walking pace. You can change the speed while it plays. At the end the phone stays at the last point. Stop, or closing iOS Studio, brings the real location back.

#### Info

Besides the phone's details, the Info tab has a Maintenance card. Collect… makes the iPhone gather a sysdiagnose, iOS's full diagnostic archive, for problems the logs don't explain. It takes several minutes and is often a few hundred MB. It contains personal data, so share it only with people you trust. Show in folder opens it when it's done, and the newest 3 are kept. Restart… restarts the iPhone after you confirm; you then have to type its passcode. It's refused while an app installs, a debug session runs or the screen is recorded.

#### App details

Click an app in Apps (or move to it and press Enter) to open its details in place of the list. The header shows the app's icon, name, bundle ID and version, with the same buttons as its row: open it on the iPhone, stop it while it runs, copy the bundle ID and remove it. Back, Esc or Backspace returns to the list. One switch below the header picks what you see, and the part you used last opens first:

- Defaults, Stores and Reset, for your own builds: the app's saved settings and databases, and resetting it to its first launch. See [Look at and reset an app's data](#look-at-and-reset-an-apps-data).
- Files, for your own builds (the whole container) and App Store apps that share files (only their Documents folder): save files to this computer, add files with Add files or by dragging them onto the list, make folders and delete. An App Store app that shares files shows its files straight away, without the switch.

App Store apps that don't share files have none of these, which the details say. If the app is removed or the iPhone disconnects, you're taken back to the list.

#### Files

![iPhone › Files › Photos & videos](screenshots/files.png)

Files has two parts, and nothing here ever changes the camera roll. An app's own files are in its details (see [App details](#app-details)).

- Photos & videos shows the camera roll as thumbnails. Select some (Shift+click selects a range) and import them to a folder (`~/Pictures/iPhone` unless you pick another). HEIC photos can be saved as JPEG.
- Camera test runs your app's camera code on test images and videos. See [Test camera code with files](#test-camera-code-with-files).

#### Network

![iPhone › Network with a condition on](screenshots/network.png)

Simulated conditions come from the developer tools on the phone, so they need Developer Mode. Pick one from the list, choose how long it should last (1 to 30 minutes, 5 by default) and press Apply. It affects the whole phone and every app on it, so iOS Studio asks first. Only one condition is on at a time; applying another replaces it.

While one is on, a yellow banner at the top of the tab shows it with a countdown and a Reset now button. The iPhone page title and the sidebar also show it, so you don't forget it on another page. It switches off by itself when the time runs out, when you press Reset now, when you close iOS Studio, or when the connection to the phone drops.

Over Wi-Fi, a network condition also slows down this computer's own link to the phone, and iOS Studio may lose the phone for a moment (the condition then switches off). The two profiles that cut the network off almost completely, 100% packet loss and Very poor network, are only offered over a USB cable. Heat and GPU states work the same over Wi-Fi and USB.

Packet capture needs a USB cable, because the phone only shares its traffic over a cable. Pick an app (or the whole iPhone) and a duration, press Start capture, and use the app. You see the packet count while it records. When it stops, the tab shows the data sent and received, the protocols, and the servers the app talked to. The summary reads only the packet headers, never their contents, and leaves out iOS Studio's own connection to the phone. The recording is a standard pcapng file in `~/.cache/ios-studio/captures/` (the newest 20 are kept). Open in Wireshark opens it, and Setup can install Wireshark if you don't have it.

### Calls

![Calls › Contacts, with the numbers of one person](screenshots/calls-contacts.png)

Your iPhone's calls on this computer, over Bluetooth. Phone calls are off until you turn them on here or in Settings. They don't need the iPhone to be set up on the iPhone page.

- The first time, the page shows three steps, one at a time: Turn on, Connect iPhone and Contacts. Each one goes on by itself when it is done. The third can wait: press Not now.
- After that there is a field for a name or a number, and under it Recents and Contacts. Point at a row, or select it, to see its Call button. It calls the number that the row shows. The button beside the field opens a keypad.
- A call that is going on has a row beside the page's title, with End, or with Answer and Decline while it rings.
- While phone calls are on, a ringing iPhone also shows a small popup on this computer, with the window open or closed.

Known problem: the other side may not hear this computer's microphone. It was seen with one iPhone 17 Pro and one laptop, and the cause is being worked on. Until it is fixed, move the call's sound to the iPhone with the Audio button on the iPhone's call screen.

The steps are in [Answer iPhone calls on this computer](#answer-iphone-calls-on-this-computer). [Phone calls](features/calls.md) has the details and the limits.

### Projects

![Projects](screenshots/projects.png)

Your apps. iOS Studio looks for xtool projects (a folder with `Package.swift` and `xtool.yml`) in your project folders, which you set in Settings. A copy of an app in another folder under them is listed too, as its own card: each card shows its folder under the bundle ID, and when two apps share a name, that line, their rows under Recent builds, on Home and in Logs › Build logs name the folder so you can tell them apart. ⋮ › Project › Remove from list hides a card you don't want; the folder stays on disk.

- New app (`n`) creates an app from a template: a simple SwiftUI app, a tabs app, a list with a detail screen, or an app with unit tests (its logic in a separate target whose tests run on this computer). It also gets `AGENTS.md` and `CLAUDE.md`, which tell coding agents to build through iOS Studio instead of Xcode (see [Connect an AI agent](#connect-an-ai-agent)).
- The folder button (`a`) adds a project you already have. A plain Swift package can be turned into an app; iOS Studio adds an `xtool.yml` (and `AGENTS.md` and `CLAUDE.md` when they're missing) and leaves your code alone.
- Run builds the app, signs it, installs it on your iPhone and opens it, with its output shown in Logs › Console. It needs a connected iPhone; without one, Run takes you to the iPhone page.
- The arrow next to Run picks a run preset: launch arguments, environment variables and a language that Run opens the app with. A card with one selected says "Runs with German" after the bundle ID (see [Run with a preset](#run-with-a-preset-language-arguments-environment)).
- The same menu turns on Watch for changes (`w`): the project compiles each time you save, and the card shows how it went ("Watching · compiled 12 s ago", "Compiling…", "Watching · 2 errors"). Click that text to open the problems. See [Compile on save](#compile-on-save-watch-mode).
- Under the bundle ID, a row of small chips shows the project's state at a glance: how long its signing lasts, Hot reload, settings warnings and the run preset. The Hot reload chip (`H`) turns hot reload on or off: it puts the Swift code you save into the app already running on your iPhone, without a new build. While it's on, the chip is lit and a bar under the card shows each reload. See [Hot reload a SwiftUI view](#hot-reload-a-swiftui-view).
- ⋮ on the card (`m` on the highlighted card) opens every other action, in four groups: Build (Check build, Build .ipa, Run tests, Debug in editor), Code (Format project…, Lint project, Packages…, Open in editor, Open folder), Signing (Re-sign & reinstall, the Auto-renew switch) and Project (Set icon…, Run presets…, Build settings…, Check settings, Remove from list). Each action shows its shortcut as a keycap; in the menu, the arrow keys (or `h` `j` `k` `l`) move, `Enter` picks and the shortcut letter picks that action. Check build, Run tests and Build .ipa work without an iPhone; Re-sign & reinstall needs one.
- A project whose `xtool.yml` is generated by its own scripts has its build buttons off until its Build settings allow it (see [Build a project that has its own build script](#build-a-project-that-has-its-own-build-script)).
- A card whose folder line ends with "Build once to enable completion" has no build server file yet, so your editor can't offer completion in it. Any build (Check build is enough) fixes that. Editors themselves are set up once in Settings (see [Set up my editor](#set-up-my-editor-vs-code-zed-neovim)).
- A warnings chip such as "2 warnings" means the project check found mistakes in its settings. Click it to open the list under the card (see [Settings warnings on a project card](#settings-warnings-on-a-project-card)).
- The build panel (`b`) shows progress, a Problems list and the full log. Hiding the panel doesn't stop the build.
- Run tests (`T`) runs the project's unit tests on this computer, without the iPhone, and lists each failure with its file and line. See [Test my app's logic](#test-my-apps-logic).
- Format project… (`F`) shows what swift-format would change before it writes anything; Lint project (`L`) lists style warnings in the build panel's Problems. See [Format and lint my code](#format-and-lint-my-code).
- Packages… (`P`) lists the Swift packages the app depends on and adds, updates or removes them. See [Add a Swift package](#add-a-swift-package).
- Set icon… makes the app icon from any picture and shows it as it will look on the Home Screen. See [Set the app icon](#set-the-app-icon).
- Debug in editor lets VS Code or Zed debug the app on your iPhone with breakpoints. See [Debug from VS Code or Zed](#debug-from-vs-code-or-zed).

The Problems list covers more than compiler errors. An error in your code shows its file and line, and clicking it opens that line in your editor. Problems outside your code have no file: linker errors, Swift packages that can't be fetched or resolved, signing, the iPhone, the toolchain and project settings (`xtool.yml`, `Info.plist`). These show their category, a few lines of detail (the missing symbols of a linker error, for example) and a hint saying what to do.

Before xtool starts, every build checks the project's settings. What it finds shows first in the Problems list, marked "Pre-build check". These are warnings: the build goes on and they never make it fail. The result banner counts them apart, for example "3 warnings (2 in project settings)".

![Build panel](screenshots/build.png)

### Logs

![Logs](screenshots/logs.png)

Four tabs:

- Device log is your iPhone's live log. Filter by app or process and by level, search, pause with `Space`, and export the visible lines to Downloads. It keeps streaming while you're on other pages.
- Console shows what your app prints: Swift `print()`, stdout and stderr. See [See what my app prints](#see-what-my-app-prints).
- Crashes lists crash reports from the phone, with new ones marked. Each report opens with a summary (the reason, the app and version, the crashed thread and the first frames of where it crashed) and the full report below. Your app's frames show the file and line, and a click opens them in your editor. You can copy or save the report.
- Build logs has every build you ran, with its problems and full log. Rebuild runs it again.

### Toolchain

![Toolchain](screenshots/toolchain.png)

Updates come first. Which versions they offer is set once for the computer, in Settings › General › Toolchain versions (the Change link next to the channel in Updates opens it):

- Tested (the default) keeps the versions this iOS Studio release was tested with.
- Latest offers the newest releases of omarchy-apple-dev, xtool, pymobiledevice3, ipsw and rcodesign, marked untested.

iOS Studio checks for new versions at most once a day, and only while its window is in front. Check now checks right away. When everything is current, the section is a single line ("Up to date · checked 3 h ago"). When a tool has an update, it gets a row with the installed and new version, a link to its release notes and an Update button. With more than one update, Update all appears in the section header. Nothing installs until you click.

Each download is checked against its published checksum or commit before it's used. The previous version is kept until the new one passes a check, and it comes back if that check fails or you cancel. Updating pymobiledevice3 restarts the connection to your iPhone for a moment, so iOS Studio asks first, and it won't update while a debug, mirror or hot reload session is running. The iOS SDK, Xcode and Swift are never updated here. When there's news about one of them, you see a short note, with a button to the right Setup step where there is one. Switching back to Tested reinstalls the tested versions of anything you updated, after listing what changes. While updates are waiting, the Toolchain entry in the sidebar shows their number in grey (a grey dot when the sidebar shows only icons).

When an update fails its check, the previous version comes back and a note in the section says so ("Updating ipsw failed and was put back") with the reason. The note stays until the next successful check or update, or until you close it. If iOS Studio or the computer stopped in the middle of an update, the section says "An update of ipsw was interrupted" and offers Put back, which restores the previous version and removes what the update left behind. Any other update does that first anyway. Errors say what happened: another update is already running, the iPhone connection is in use, GitHub asked to wait before the next check, or a source didn't answer.

Below that are the installed versions of xtool, Swift, the iOS SDK, pymobiledevice3, rcodesign, ipsw and omarchy-apple-dev, each with Install or Repair. When your copy of the iOS build scripts (omarchy-apple-dev) is older than the version your channel uses, it says "update available" there and Updates lists it with the other updates, so one Update button covers it; everything keeps working until you press it. Then you see disk usage per piece, how much can be freed safely, and a Clean button for each item. Remove everything is at the bottom.

### Settings

![Settings](screenshots/settings.png)

- Project folders: where iOS Studio looks for apps. Type a folder or press Browse…, which opens your desktop's file chooser (Folio's on Omarchy 4.6). Until you change the list, it uses whichever of `~/Developer`, `~/Projects`, `~/projects`, `~/Code`, `~/code`, `~/src`, `~/dev` and `~/Work` exist. New apps go to `~/Developer` (created when you make your first app), or to the first folder in your list.
- Code editor: your editor (Omarchy's default, an installed one or any other command), which Open in editor and error links use, and Swift completion for Zed, Neovim and VS Code. Omarchy's default is the one you picked with `omarchy default editor`, or Plain on a new Omarchy 4.6 install. Plain, Zed, VS Code and terminal editors open at the error's line; any other editor gets the file through Omarchy's own launcher. See [Set up my editor](#set-up-my-editor-vs-code-zed-neovim).
- Default iPhone, for when more than one is connected.
- Notifications for a finished build, a connected iPhone or signing that's about to expire. They only appear while you're in another window.
- Toolchain versions: Tested (the default) installs the versions this iOS Studio release was tested with; Latest offers the newest releases, marked untested. Toolchain › Updates uses it (see [Toolchain](#toolchain)).
- Re-sign apps automatically: adds a background job that checks once a day at 10:00 and renews the apps you marked with Auto-renew. See [Renew before the 7 days run out](#renew-before-the-7-days-run-out).
- Phone calls (off by default): answer your iPhone's calls in a popup on this computer, show your contacts and recent calls, and choose whether a call's sound is here or on the iPhone. See [Answer iPhone calls on this computer](#answer-iphone-calls-on-this-computer).
- AI agents: connects coding agents such as Claude Code to iOS Studio, and Add agent instructions to new apps (on by default). See [AI agents](#connect-an-ai-agent) below.
- Launcher shortcut: the keys that open iOS Studio from anywhere. Add takes the suggestion (Super + Alt + I, free on stock Omarchy), or click the keys and press the ones you want; they must start with Super. iOS Studio checks them against your Hyprland key bindings and Omarchy's, and if they're taken it says what uses them. Save writes the shortcut to `~/.config/hypr/bindings.lua`; click the keys again to change it, or Remove it. iOS Studio backs up the file first and never creates it if it's missing. If Hyprland doesn't reload, can't be checked, or reports a new error (errors you already had don't count), iOS Studio puts the file back exactly as it was and says so. When Hyprland isn't running, the change is checked against a copy of your config first.
- Window: tile like other apps, or open as a floating window.
- Keep the window solid (on by default): windows are solid unless Omarchy makes them see-through, with Window Transparency › Glassy or Super + Backspace. This keeps iOS Studio solid then, so text stays easy to read. Turn it off to let it fade like your other windows.
- When the window floats, Omarchy 4.6 adds a titlebar to floating windows. iOS Studio has its own header, so it asks for none (Super + T still tiles it).
- About shows versions and where iOS Studio keeps its files, plus Run setup again.
- Uninstall iOS Studio removes the launcher entry, the icon, the `ios-studio` command, the theme hook and iOS Studio's Hyprland rules and shortcut, turns off automatic re-signing and phone calls (which removes their background service) and disconnects your AI agents, then quits. Phone calls are turned off first: if that fails, nothing is removed and the card says why, with a button that leads to Settings › Phone calls. It's the same as `ios-studio --uninstall`. The toolchain stays; Toolchain › Remove everything removes it, including the UxPlay firewall rules, and avahi if Setup enabled it.

## Keyboard shortcuts

Press `?` in the app to see these. They work anywhere outside a text field.

| Keys | Action |
|---|---|
| `1` – `9` | Jump to a page |
| `Ctrl+Tab` (`Ctrl+Shift+Tab`), `Ctrl+PgDn` / `Ctrl+PgUp` | Next / previous page |
| `r` | Refresh this page |
| `/` | Search (iPhone, Calls, Projects, Logs) |
| `Esc` | Close the top sheet, leave a text field, or go back |
| `?` | Show or hide the shortcut sheet |
| `j` `k` / `↑` `↓` | Move the highlight in a list |
| `g` `G` / `Home` `End` | First / last item |
| `Enter` | Open or run the highlighted item |
| `c` | Copy the highlighted value |
| `h` `l` / `←` `→` | Switch tabs (iPhone, Calls, Logs) |

Projects also has `Enter` (run the highlighted project), `n` (new app), `a` (add a project), `B` (Check build), `b` (build panel), `e` (open in your editor), `o` (show in the file manager), `m` (more actions), `w` (compile on save, on or off), `F` (format), `L` (lint), `P` (Swift packages), `D` (Debug in editor, start or stop), `H` (hot reload on or off) and `T` (run the unit tests). On iPhone › Apps, `Enter` opens the highlighted app's details, `o` opens the app on the iPhone, `x` or `Delete` removes it (it asks first) and `c` copies its bundle ID; in the details `Backspace` or `Esc` goes back to the list. On iPhone › Screen, `s` takes a screenshot; on Elements `Enter` presses the highlighted element on your iPhone, and on Audit it shows the issue's element. On Calls, the field is ready to type in: `↑` and `↓` select a row, `Enter` calls it, `Esc` clears the field, and `←` `→` switch between Recents and Contacts when the field isn't focused. On Logs, `s` starts or stops the iPhone log, `Space` pauses the iPhone log or the Console and `G` jumps to the newest line. On Setup, `i` installs everything that installs by itself. In a confirm dialog, `←` `→` (or `h` `l`, `Tab`) choose a button, `Enter` or `Space` presses it, `n` cancels and `y` confirms (except when it removes something).

## Common tasks

### Run my app on my iPhone

1. Connect the iPhone (cable or Wi-Fi) and unlock it.
2. On Projects, press Run on your app.
3. The first time only, on the iPhone: Settings › General › VPN & Device Management › your Apple ID › Trust.

If the build fails, the Problems tab in the build panel lists each problem. Click an error in your code to open it in your editor. For the others, such as a package that can't be downloaded or a signing problem, follow the hint under the message.

### See what my app prints

On a real iPhone, `print()` output never reaches the phone's log, so iOS Studio collects it when it starts the app.

1. Press Run on Projects, or open Logs › Console, pick one of your apps and press Launch. Launch restarts the app if it's already running.
2. The output appears live. Filter it, pause with `Space`, copy, export it to Downloads or clear the view. stderr lines are marked `err`.
3. Each launch keeps its own output. With several launches, a picker switches between them; the view follows the newest one.

Only apps that iOS Studio started show output here. Messages from `os_log`, `Logger` and `NSLog` go to the Device log tab instead. If nothing shows up, see [troubleshooting](troubleshooting.md#nothing-in-logs--console). [features/app-console.md](features/app-console.md) explains how it works and its limits.

### Renew before the 7 days run out

With a free Apple ID, apps stop opening 7 days after you signed them. The project card and the Apple ID page show how much time is left.

- To renew by hand, press Re-sign & reinstall on the project card. Your app's data on the phone stays.
- To renew automatically, turn on Auto-renew on the project card and Re-sign apps automatically in Settings. iOS Studio then checks once a day and renews marked apps that expire within 2 days, as long as the iPhone is reachable. If it needs a new certificate, it sends you a notification instead of replacing it.

### Pair a new iPhone over Wi-Fi

Wi-Fi-only pairing needs iOS 27 or later and both devices on the same Wi-Fi.

1. On the iPhone, turn on Developer Mode: Settings › Privacy & Security › Developer Mode.
2. In iOS Studio, open iPhone and press Pair over Wi-Fi (or the link button at the top, if a phone is already paired).
3. On the iPhone, open Settings › Developer › Paired Macs and tap iOS Studio under Other Devices.
4. A 6-digit code appears on one side. Type it on the other: the code iOS Studio shows goes into the iPhone, and the code the iPhone shows goes into iOS Studio.

With a cable it's simpler: plug in, unlock, tap Trust. iOS Studio sets up Wi-Fi access at the same time.

### Measure how my app performs

![iPhone › Performance with a report](screenshots/performance.png)

1. On the iPhone page, open the Performance tab.
2. Pick the app. Running apps come first, and your own apps are marked "yours".
3. Press Start measuring, then use the app on the phone as you normally would. If the app isn't open yet, the tab waits for it.

The charts update about once a second. Hover over one to read the values at that moment on every chart. Marks on the charts show events: red when the app was killed or crashed, yellow for a hang or a hitch. The time buttons show the last 2, 5 or 15 minutes, or everything (about the last hour is kept).

The report above the charts says what stood out, for example "Memory grew 3.2 MB/min for 4 minutes: a possible leak", CPU staying above 80%, the frame rate dipping, a hang, or the app being killed for using too much memory. It also lists the average, 95th percentile and highest value of the main numbers. The export button saves every sample to Downloads as a CSV file.

The frame rate is for the whole screen, not only your app, because that's what the phone reports. Measuring keeps going while you're on other pages, and stops when you press Stop or close iOS Studio.

Hangs only show up when Hang Detection is on. On the iPhone, open Settings › Developer › Hang Detection and switch it on. The Developer menu is there once Developer Mode is on.

Below the charts are three deeper checks, and each one asks before it starts:

- Track hitches records every frame for 60 seconds and marks the ones that took too long. The phone and your computer work harder while it runs.
- Profile launch quits the app, starts it again and shows how long loading, static initializers and the first frame took. Anything unsaved in the app is lost. Loader timing works only for your own apps.
- Check for leaks pauses the app for a few seconds and counts objects that nothing points to any more. It works only for your own apps while they're running. It saves a memory graph file you can open in Xcode on a Mac.

### Read a crash report

1. Open Logs › Crashes with the iPhone connected.
2. "My apps" shows only your apps' crashes. Pick one.
3. Read the summary at the top. The reason and "Where it crashed" usually point at the problem. Save or copy the full report if you need to share it.
4. Your app's frames show the function and the file and line it crashed on. Click one to open that line in your editor. This works for crashes from builds you ran from iOS Studio on this computer; if a crash came from an older build, the note under the frames says so, and rebuilding that version and reproducing the crash gives you the lines.

### Test camera code with files

![Files › Camera test with results](screenshots/camera-test.png)

Camera code is hard to test by pointing the phone at things. Files › Camera test feeds your app chosen images and videos instead and shows what it made of them.

1. Add the test hook to your app once. [camera-testing.md](camera-testing.md) has the Swift code to paste.
2. Build and run the app on the iPhone from Projects.
3. On the iPhone page, open Files › Camera test. Pick the app, add images or videos (or drop them on the list) and press Run test.

iOS Studio copies the files into the app's Documents/CameraTestInput, restarts the app with `-cameraTestMode 1`, waits for the app to write Documents/CameraTestOutput/done.json, and copies the results back. You get done.json, any images the app wrote, the app's log during the run and a warning if it crashed. If no done.json shows up before the timeout, the app is missing the hook or the launch argument.

### Look at and reset an app's data

![Apps › HabitTracker › Data › Stores](screenshots/app-data.png)

When an app behaves oddly, look at what it has saved. On the iPhone page, open Apps and click the app: Defaults, Stores and Reset are in the switch under its header. Only your own builds have them: App Store apps keep their data private.

- Defaults lists the app's UserDefaults keys with their type and value. Dictionaries and arrays open into JSON when you click them. Filter the keys, copy them all as JSON, add a key, or change or delete one. The app reads a change the next time it starts. Changing a key needs the app stopped, because a running app writes its own copy back over yours; Stop app does that. Saving or deleting a key takes about 10 to 20 seconds, and the sheet shows each step: iOS Studio waits for iOS to save the app's settings (a few seconds after it stops), writes the change, then installs the same build over the app, because iOS otherwise keeps handing the app its cached copy. The app's data stays. Without a build of the app on this computer only the file changes: the Defaults list then says the app may still see the old value and offers Copy launch arguments, which apply the value for one launch. If iOS puts an old value back later, the list says which key.
- Stores lists the app's SwiftData, Core Data and SQLite files and their tables with row counts. Click a table to see its rows, 50 at a time. Hover a cut-off cell to read all of it. Core Data's own bookkeeping tables (`Z_METADATA`, `Z_PRIMARYKEY`, …) are hidden until you turn on Show internal tables under the list. Stores are only read, never changed.
- Reset puts the app back to its first launch. Wipe data deletes everything in its container and keeps the app installed (it then installs the same build over the app, so iOS forgets the old settings). Clean reinstall removes the app with its data and installs your last build of it again. Both first show exactly what would be removed, and nothing goes until you press the red button.

AI agents can do the same with `ios_app_defaults`, `ios_app_defaults_set`, `ios_app_store` and `ios_app_reset` (see [mcp.md](mcp.md)). Details: [features/app-data.md](features/app-data.md).

### Debug my app on the iPhone

![iPhone › Debug with a backtrace](screenshots/debug.png)

Open iPhone › Debug and pick your app. Only your own apps are listed: iOS lets a debugger attach only to apps built and signed for development, so App Store and system apps can't be debugged. For readable results, build and run the app from Projects first, so iOS Studio has its build.

- Capture backtrace, for an app that hangs or spins: the app pauses for a few seconds while the debugger reads every thread, then runs on. The thread that stopped on an exception (else the main thread) opens first, and your own code is highlighted with its file and line. Click a frame to copy it.
- Breakpoints: pick a file from the app's Sources and type a line, or type a function name such as `ForecastModel.refresh`. Then press Start debugging. Attach to the running app keeps it as it is; Restart it paused closes it and starts it again, paused until the debugger is ready, so breakpoints in startup code also hit. When the app stops, you see where, the call stack and the variables of the selected frame. Type Swift in the Evaluate box to run it in that frame: `days.count * 2`, `name.uppercased()`, or `po forecast` for an object's description, as on a Mac (`p` and `expression` work too). The first expression of a session can take up to 40 seconds while lldb loads the app's Swift modules; later ones answer at once. Continue, Step over, Step in and Step out move on; Pause stops a running app. Detach ends debugging and the app keeps running, and the stop button quits the app instead. Over Wi-Fi without the iPhone's debug symbols, reading variables is slow: the call stack shows as soon as the app stops, Variables says "Reading variables…" and fills in after; stepping doesn't wait for them. What isn't read within 20 seconds is listed by name and type and says "not read yet": press Read again (up to 40 seconds) or click the frame. The session's notes carry their fix as a button: without the iPhone's debug symbols one note says what that affects (system frames, some Swift values, slow variables over Wi-Fi), and its Download symbols button starts the download from the Debug symbols card on the same tab (it asks first); in a narrow window the step buttons show only their arrows (hover for their names). When the session says "Swift expressions need a fresh build", press Run the app: the build brings back the module files lldb needs, then debug again.
- Debug symbols: the iPhone's Swift runtime and the system libraries lldb needs, downloaded once per iOS version. Without them everything still works, but Swift values such as strings and arrays can read wrong, system frames show only library names and attaching is slow. It needs ipsw from Setup. See [Debug symbols](#debug-symbols) below.

The debugger is lldb from the Swift toolchain. It needs Python 3.12, which Setup's optional "Debugger support" step installs; the Debug tab links there when it's missing. Over Wi-Fi, attaching takes about 30 seconds.

Linux lldb can't evaluate Swift for an iPhone app on its own: it looks for Xcode's Swift files, finds the toolchain's Linux ones instead, and every expression fails. So iOS Studio runs lldb from a small copy of the toolchain whose Swift files are the iOS SDK's (`~/.cache/ios-studio/lldb-ios/`, made once when the Debug tab first opens and remade after a Swift or SDK update; links or copy-on-write clones, so it takes no extra space on btrfs). Without the iOS SDK the debugger still works, the session says Swift expressions may fail, and the variables list shows values as before.

#### Debug symbols

The Debug symbols card at the bottom of iPhone › Debug shows where the symbols for the phone's iOS version stand and offers one button to fix them:

| The card says | What it means | Button |
|---|---|---|
| Not downloaded | No symbols for this iOS version yet. | Download debug symbols |
| Ready | lldb uses them by itself. | none (Remove only) |
| Needs an update | They came from an older version of iOS Studio and miss system libraries, so attaching can take minutes over Wi-Fi while the app stays paused. They still work until you update. | Update symbols |
| Incomplete | Some libraries are missing; the card names them. | Update symbols |
| Failed | The last download or unpack failed; the card shows why. | Try again |

When the download is still on disk, the button is Unpack again instead: it unpacks the libraries from that download in about a minute, without downloading anything. That happens after a failed or cancelled unpack, and whenever Keep the download is on. Updating keeps your current symbols working until the new ones are ready, and Cancel leaves them as they were. While the symbols need an update, the Debug tab also shows a warning under the app picker with the same button.

Disk use: the download is about 7 GB and needs that much free space while it runs. The unpacked symbols take a few hundred MB. Keep the download (the switch under the buttons) keeps the 7 GB so the symbols can be unpacked again later; it's off by default, and turning it off deletes a kept download once the symbols are ready. Remove deletes the symbols and any kept download for this iOS version, after asking. Everything lives in `~/.cache/ios-studio/DeviceSupport/`.

### Debug from VS Code or Zed

You can also debug with your editor's own debugger: breakpoints in the editor, F5, stepping and variables, all against the app on your iPhone.

1. Set up your editor once in Settings › Code editor (VS Code needs the Swift extension; Zed needs its Swift extension, and setup points it at the toolchain's debugger).
2. Open the project's card on Projects and press Debug in editor. The first time, iOS Studio adds one configuration, "Attach to <App> on iPhone (iOS Studio)", to `.vscode/launch.json` or `.zed/debug.json`. Your other configurations stay as they are.
3. The card says it's waiting for the editor. If the app wasn't running, iOS Studio starts it paused, so it waits for the debugger.
4. In the editor, pick that configuration and press F5 (in Zed, start it from the debug panel). The card shows when the editor is attached. The app pauses while the debugger attaches and runs on after.
5. Press Stop on the card when you're done. You can press F5 again as often as you like before that.

Attaching pauses the app for a moment. Only apps you built and signed for development can be debugged, and only one debugger can attach to an app at a time, so detach iPhone › Debug first. Neovim users can add the nvim-dap snippet from [features/editor-debugging.md](features/editor-debugging.md).

### Free space

The iOS SDK and its build copies are large. Open Toolchain and look at Disk usage. Items marked safe, such as old SDK copies, build leftovers, old xtool builds and the Swift download, can be cleaned without breaking anything. Once the SDK is built, you can usually delete the Xcode download too. Each Clean asks first and shows how much it frees.

iOS Studio also deletes its own oldest files as new ones arrive. It keeps the logs of the last 300 builds, and the newest 30 screenshots, 20 screen recordings, 20 packet captures, 3 sysdiagnoses, 10 memory graphs from leak checks and 20 camera test results, fewer if they grow past a size limit. Save anything you want to keep somewhere else.

### Settings warnings on a project card

Some mistakes in a project's settings don't stop a build. xtool ignores an `xtool.yml` key it doesn't know, so a misspelled `bundleId:` does nothing. An app that uses the camera without a camera permission text (`NSCameraUsageDescription`) in its `Info.plist` builds and opens, then crashes the first time it asks for the camera. iOS Studio checks each project for mistakes like these when you open Projects, when you move to a card and after each build. It only reads your files and takes under a second.

When it finds something, the card's chip row shows a pill like "2 warnings" (yellow), "1 settings note" (only notes) or "Settings check failed". Click it to see each one under the card with its file and line and a hint saying what to fix; click an issue to open that line in your editor. After you fix it, press Check again. ⋮ › Project › Check settings runs the check on demand and shows "No problems found" for a clean project.

It checks:

- `xtool.yml`: unknown or misspelled keys (with the key you probably meant), a missing `version`, `bundleID` or `orgID`, and files it points to that don't exist,
- `Info.plist`: a missing or empty permission text for something your code uses, such as the camera, microphone, location, photos, contacts, Bluetooth or Face ID,
- the icon: a 1024×1024 PNG without transparency (no icon at all is only a note),
- entitlements a free Apple ID can't get, such as push notifications, app groups or iCloud (ignore these if you have a paid account),
- the bundle id and the version numbers.

The same warnings show in the build panel's Problems list as "Pre-build check". None of them stops a build. See [features/project-check.md](features/project-check.md) for every check.

### If your app suddenly looks different

iOS picks an app's design by the SDK it was built with. Apps built with older versions of iOS Studio recorded the wrong one, so iOS 26 and later showed them with the old tab bars and controls. iOS Studio now corrects that by itself, and an app gets the current iOS design (Liquid Glass) the next time you build and install it. Check your screens after that build, custom bars and backgrounds first. [The SDK version apps record](features/sdk-version.md) explains why, and what is known about keeping the old look.

### Set the app icon

An iPhone app needs one icon: a square 1024×1024 PNG without transparency. Without one the app shows a blank icon, and transparent parts show as black.

Open the project card's More (⋮) › Set icon… and press Choose image…. Any picture works: a PNG logo, a JPEG photo, WebP, HEIC or SVG. The sheet shows the result inside a rounded tile like the Home Screen. iOS rounds the corners itself, so the saved file stays square.

- Fit: Fill covers the square and crops what sticks out (photos). Fit shows the whole picture with a margin (logos). Auto picks Fit for pictures with transparency and Fill for the rest.
- Background: a swatch or a hex color like `#1e90ff`. It fills transparent parts and Fit's margin.
- Keep the important part in the middle, because the corners are cut off on the iPhone.

Press Set icon. The icon is saved in the project (as `Resources/AppIcon.png`, or over the PNG `iconPath` already names) and `iconPath` is set in `xtool.yml`; nothing else in that file changes. It shows on the iPhone after the next Run. A settings warning about the icon on the card has a Set icon… button that opens the same sheet. See [features/app-icon.md](features/app-icon.md).

### Build a project that has its own build script

Some projects build with their own `run.sh`: it regenerates `xtool.yml` first, sets environment variables or raises the open-file limit. iOS Studio refuses a project whose `xtool.yml` is generated (its Run button is off) until you allow it:

1. On Projects, open the project's More (`m`) and choose Build settings.
2. If the project's scripts suggest settings, a note lists them; Use these fills the form. Check the prebuild command's arguments (a script may want a server address, for example).
3. Prebuild command: the script that regenerates `xtool.yml`, such as `./generate.sh`. It runs in the project folder before every build, without a shell, so `|`, `&&` and `$VARIABLES` don't work.
4. Environment variables: Add variable for each `NAME = value` the build needs.
5. Open-file limit: the number the script passes to `ulimit -n`, or empty for 65536.
6. Turn on Build generated project and press Save.

The next Run starts with Running the prebuild command; its output is in the build log. See [features/project-build-settings.md](features/project-build-settings.md).

### Set up my editor (VS Code, Zed, Neovim)

Code completion and inline errors for Swift come from SourceKit-LSP, which comes with the Swift toolchain. Your editor needs to be set up once to use it with xtool projects, and iOS Studio does that for you.

1. Open Settings › Code editor. Under Swift completion there's one row per editor you have installed: Ready, Not set up, or One step left (with the step, such as installing Zed's Swift extension). Editors that aren't installed share one quiet line.
2. Press Set up… on your editor's row. Nothing changes yet: the row lists what it would do, as Create (a new file), Update (keys added to a file you have; your own keys stay), Keep (already right, left alone) and Back up.
3. If it changes your editor's own config, the row says so in plain words above the button, and the button names it: Change Neovim config. For Neovim with LazyVim (Omarchy's default) that's LazyVim's Swift extra in `~/.config/nvim/lazyvim.json`, with a copy of the file saved first, or a small plugin file in `~/.config/nvim/lua/plugins/` when your LazyVim has no Swift extra. It applies to every project you open in Neovim.
4. Press the button (or Cancel). The row shows what it did and the next step, such as restarting Neovim.

Setting an editor up also makes it Your editor, which Open in editor uses; you can pick another one there any time. A Neovim config that isn't LazyVim isn't changed: its row says "Set up by hand" and Snippet opens the lines to add.

Each project also needs a build server file (`.bsp/xtool.json`), which tells SourceKit-LSP how xtool builds it. xtool writes it on the first build, so a project you haven't built yet says "Build once to enable completion" on its card. Nothing shows once it's ready. iOS Studio never overwrites a settings file: it adds the keys it needs, or leaves the file and says why.

See [features/editor-setup.md](features/editor-setup.md) for the files each editor gets and how to set one up by hand.

### Run with a preset (language, arguments, environment)

A run preset saves how Run opens your app, so you don't type it again: the app in German, a debug menu switched on, test data instead of the real server. Each project has its own presets.

1. On Projects, click the arrow next to Run and choose New preset… (or Edit presets… once there are some). ⋮ › Project › Run presets opens the same sheet.
2. Give it a name, such as German.
3. Language: the language the app's text shows in, for this launch only. Region formats dates, numbers and currency; Use de_DE fills in the usual one for the language.
4. Launch arguments: Add argument for each one, for example `-ShowDebugMenu` and `YES`. Environment variables: Add variable for each `NAME = value`.
5. UI test mode adds `-UITestMode YES`. iOS ignores it; your app can read it to skip onboarding or load test data.
6. "What Run passes to the app" shows the exact arguments and environment. Press Save preset.

Pick the preset in Run's menu (or Use for Run in the sheet). The card shows "Runs with German", and every Run, including Run on Home, opens the app with it until you choose Default (no preset). The build panel names the preset while it runs. The choice is kept after a restart. Check build, Build .ipa and Re-sign & reinstall don't use presets.

Your app reads its arguments through `UserDefaults`:

```swift
let showDebugMenu = UserDefaults.standard.bool(forKey: "ShowDebugMenu")   // -ShowDebugMenu YES
let uiTesting = UserDefaults.standard.bool(forKey: "UITestMode")
```

Good to know:

- The language only changes the text if the app has that language (a German localization for German). Otherwise iOS shows the app's own language.
- The preset applies when iOS Studio starts the app, which closes a running copy first. Opening the app from the home screen afterwards starts it without the preset.
- Your iPhone's own language and region don't change.
- Presets are kept in iOS Studio, not in the project folder. They aren't the environment variables in Build settings, which go to the build and not to the app.

See [features/run-presets.md](features/run-presets.md) for every field, the limits and how AI agents use presets.

### Compile on save (watch mode)

Watch mode compiles your app each time you save a file, so errors show up a few seconds after you stop typing, without pressing Build.

1. On Projects, click the arrow next to Run and choose Watch for changes (or highlight the project and press `w`).
2. Edit and save in your editor. The card shows "Change seen…", then "Compiling…", then the result: "Watching · compiled just now" (green), "Watching · 1 warning" or "Watching · 2 errors" (red).
3. Click the result to open the build panel's Problems tab. It fills in after every compile on save, like a Build does, and Log shows that compile's output. Clicking an error opens its line in your editor.
4. To stop, choose Watch for changes again in Run's menu (it has a check while it's on), or press `w`.

While a project is watched, the sidebar shows a small eye next to Projects, so you can see it from any page: faint while it waits, accented while it compiles, red when the last compile failed. Hover it for the project's name and state.

Run after a clean compile, in the same menu, also installs and opens the app on your iPhone each time the code compiles without errors. It needs a connected iPhone and an Apple ID; until then the menu row is greyed out and says what's missing. The card then says "Watching · ran just now".

Good to know:

- One project is watched at a time. Watching another one stops the first (the menu row says "instead of HabitTracker").
- AI agents can start and stop the watch too (see [mcp.md](mcp.md)). A watch an agent started shows on the card and in the sidebar the same way, and you can stop it from the menu.
- Saving several files quickly gives one compile, not one per save. A save during a compile cancels it and compiles again with the new code.
- A compile on save is the same compile as Check build: it needs no iPhone and no Apple ID. Recent builds and Logs › Build logs list it as "Compile on save", and a run after it as "Run on save".
- Pressing Build or Run while the watch is compiling the same project doesn't start a second build: iOS Studio asks you to try again in a few seconds. While your own build runs, the watch waits and compiles after it.
- The watch stops when you close iOS Studio, unless an agent still uses it.

See [features/watch-mode.md](features/watch-mode.md) for what is watched, the timings and the agent tools.

### Hot reload a SwiftUI view

There are no SwiftUI previews on Linux. Hot reload is the next best thing: save a file and the app on your iPhone shows the change a couple of seconds later, still on the same screen, without building and installing it again.

1. On Projects, turn on the Hot reload switch on the project's card (just before ⋮ More), or highlight the card and press `H`. iOS Studio adds a few lines to the end of `Package.swift` and a small package in `.iosstudio/hot-reload/` (git ignores it), then builds, installs and opens the app. It needs a connected iPhone and an Apple ID; until then Start in the bar under the card is dimmed and its tooltip says what's missing.
2. In the views you're working on, add `import HotReload`, `@ObserveHotReload var reload` and `.hotReloadable()` at the end of `body`:

   ```swift
   import HotReload

   struct ContentView: View {
       @ObserveHotReload var reload

       var body: some View {
           Text("Hello")
               .padding()
               .hotReloadable()
       }
   }
   ```

   The first save after adding them is refused (they change the view's layout in memory): press Run again in the bar under the card, so the app on the phone has them too.
3. Edit and save. The bar under the card shows the reload's progress, then the result, for example "Watching · Reloaded ContentView.swift · 2.2 s · 01:57:19 · just now". Logs › Console shows a line like `[HotReload] patch 3: swapped 4 functions (12 kept) in 3.1 ms`.
4. Pause, in the bar, stops sending changes while you're in the middle of an edit; Resume sends everything you saved meanwhile at once. Stop ends the session but leaves hot reload on, and also works while it's still starting. When it's on but not running (after you reopen iOS Studio, for example), the bar says "Hot reload is on, but not running" and Start begins one again.
5. To turn it off, turn the switch off. If your code still imports `HotReload`, the lines stay with a version that does nothing, so the project keeps building, and a note on the card lists those files. Remove the imports and press Clean up in the note.

Good to know:

- A reload can change what functions and views do: text, colors, layout, modifiers, the code in a button's action. It can't add a type, a stored property (`@State` included), an enum case or a file. Those are refused with the reason, the file and line, and a Run again button, which builds and installs the app with your change. The session keeps watching, so a later save that can be reloaded still is.
- Without `@ObserveHotReload`, the change only shows when the view redraws for another reason. Without `.hotReloadable()`, a change to what kind of view `body` returns (adding a `VStack`, say) is refused.
- Saving `Package.swift`, `xtool.yml`, a resource or a Swift file in another target (a library under `Sources/`) doesn't reload; press Run again for those.
- Files you save while the first build runs are reloaded as soon as it's done.
- When a reload fails while you're in your editor, a desktop notification says so.
- Quitting iOS Studio stops its hot reload sessions; the switch stays on, and Start begins one again next time.
- Turning hot reload on stops watch mode for that project.
- Turn hot reload off before a build for TestFlight or the App Store: it adds linker flags that release builds get too.

See [features/hot-reload.md](features/hot-reload.md) for what happens on each save, the timings, every error and the limits.

### Read the screen and check accessibility

iPhone › Screen can read the app that's open on your iPhone as a list: its buttons, texts, switches and other elements, in the order VoiceOver reads them. It can press them on the phone and run Apple's accessibility audit. It needs Developer Mode, and nothing is installed on the phone.

1. Open the app on your iPhone and leave it in front, with the phone unlocked.
2. On iPhone › Screen, pick Elements and press Read the screen. On a small screen this takes about 5 seconds; a busy one takes longer.
3. Each row shows the element's label, its value, its role and its identifier (the `accessibilityIdentifier` from your code). "No label" means VoiceOver has nothing to read for it. Type in the filter (`/`) to find one.
4. Move to a row with `j`/`k` or the mouse and press Press (or `Enter`). This taps the element on your real iPhone, in the app that's open. iOS Studio then reads the screen again and says what changed, for example "Changed: countLabel Count: 1 → Count: 0". A press takes about 8 seconds.
5. Pick Audit and press Run audit. It looks for low contrast, text that doesn't grow with the text size setting (Dynamic Type), clipped text, touch targets smaller than 44×44 points, missing labels and a few more. Issues are grouped by type. Click one to see its element in Elements.

The highlighted row is outlined on the phone picture when its position is known. On iOS 27.3 the phone doesn't report where elements are, so only audit issues get an outline; the Elements list says so.

Good to know:

- Run the audit at a large text size too, where text gets cut off: pick one of the Accessibility sizes in the Appearance tab, audit, then press Restore (see [Appearance](#appearance)).
- Only the screen showing now is read. Open another screen in your app (or press a button that opens it) and read it again.
- A press is a tap. Typing text and swiping aren't supported.
- Pressing works on what VoiceOver can reach. If a press does nothing, read the screen again: the screen may have changed since.
- If an alert or the keyboard is up, the list stops early and says so.

AI agents use the same thing to check their own changes: they launch the app, read the screen, press a button and read it again. See [features/ui-inspect.md](features/ui-inspect.md) for how it works and its limits, and [troubleshooting](troubleshooting.md#elements-shows-nothing) if the list stays empty.

### Check a screen against a baseline

![iPhone › Screen › Compare with a changed screen](screenshots/screen-compare.png)

A baseline is a screenshot of one screen of your app that you keep, such as its home screen or its settings. After a change, compare the screen with it: iOS Studio shows how much changed and draws boxes around it, so a moved label or a missing badge is easy to spot.

1. Open the screen on your iPhone.
2. On iPhone › Screen, pick Compare. The project is the one you picked here last, else the last one you built; change it with the Project menu.
3. Type a name for the screen in Screen name, for example `home`, and press Save as baseline. The baselines of the project are listed below; click one to use its name.
4. After a change in your app, open the same screen and press Compare (or `Enter` in the name field).

The result shows the baseline, the new screenshot and the diff image side by side, all the same size. The badge says what came out:

- Same: the screens match, or differ by less than the threshold (0.1 % of the pixels).
- Changed: more than that differs. The changed areas are outlined on the new screenshot; in the diff image changed pixels are pink and boxed in yellow.
- Size mismatch: the screenshots have different sizes, for example from another iPhone model or a turned phone. There's no diff then.
- No baseline: nothing is saved under that name yet. Save as baseline keeps this screenshot.

The status bar (clock, battery, signal) is ignored, so the time never counts as a change; it's shaded on the images. Click an image to open it in your image viewer.

When the change is what you wanted, press Accept as new baseline: the screenshot you just compared becomes the baseline, after you confirm. Replace baseline in the top row takes a new screenshot instead. Delete baseline (or the bin icon in the list) removes a baseline after asking. Comparing needs a connected iPhone; the buttons say why when they can't be used.

Baselines are kept in iOS Studio's data folder, not in your project, and old comparisons are cleaned up by themselves. AI agents use the same baselines. See [features/screenshot-compare.md](features/screenshot-compare.md) for what counts as a change and where the files go.

### Test my app's logic

Unit tests run on this computer with `swift test`, without the iPhone, for code that only uses Foundation: calculations, parsing, formatting, the rules of your app. Screens (UIKit, SwiftUI) can't run here; check those on the iPhone.

1. Start from New app › App with unit tests, or give your project a library target that only imports Foundation, with tests in `Tests/<Target>Tests/`. The template has an `AppCore` target with the logic, the app's screens in their own target, and tests written with both XCTest and Swift Testing.
2. On Projects, open a card's More (⋮) and choose Run tests (or highlight the project and press `T`). The Unit tests sheet opens and the run starts: Checking the test targets, Building the tests, Running the tests.
3. The first run builds everything the tests need and takes up to a minute. After that a run takes a few seconds.
4. Failures come first, each with its message and `file:line`; click one to open it in your editor. Show in Problems puts them in the build panel too. Run failed only runs just the tests that failed.
5. To run some of the tests, type a regular expression in Filter tests, such as `TipCalculatorTests` or `testTipAndTotal`, and press Enter.

You can close the sheet while the tests run; a toast says how they went. "This code can't run on the computer" means the tested code imports UIKit or SwiftUI: the sheet lists those imports, so you can move the logic out of them. Only the tests and the code they use are built, in their own folder, so a test run never gets in the way of a build, watch mode or hot reload. Details: [features/unit-tests.md](features/unit-tests.md).

### Format and lint my code

1. On Projects, open a card's More (⋮) and choose Format project… (or highlight the project and press `F`).
2. The sheet shows how many files would change, the style it uses (your `.swift-format`, or swift-format's default style when there is none) and the diff. Nothing is written yet.
3. Apply to N files writes them. Cancel leaves everything as it was. "Already formatted" means there is nothing to do.
4. Lint project (`L`, same menu) checks the style without changing anything. The warnings show in the build panel under Problems › Style, after the build's own problems. Click one to open its line in your editor. "Formatting fixes 3 of these" has a Format project… button for the ones swift-format can fix itself.
5. Style warnings never fail a build. Hide in the Style header hides them (and keeps them hidden next time); Show brings them back.

SwiftLint is used too when it's installed and on your PATH, with your `.swiftlint.yml`. Details, including which files are formatted: [features/format-lint.md](features/format-lint.md).

### Add a Swift package

1. On Projects, open a card's More (⋮) and choose Packages… (or highlight the project and press `P`). The sheet lists the packages in `Package.swift`: the version rule ("from 1.1.0"), the version that's actually used (from `Package.resolved`), the address, and which targets use it.
2. Add package… asks for the package's Git URL (paste it from GitHub), a version rule and a version. Up to next major is the usual choice; Exact, Branch and Revision are there when you need them. A local folder path works too and needs no version.
3. Add package edits `Package.swift`, fetches the package and links its library to your app. You can cancel while it fetches. If anything fails, `Package.swift` goes back to how it was.
4. When the package has several libraries, tick the ones your code imports and press Link.
5. Check build compiles the app in the build panel, so you see straight away whether the package builds for iPhone.

In the list, the arrows button updates one package to the newest version its rule allows, and Update all updates them all; the sheet then says what changed ("swift-collections 1.1.3 → 1.1.4") or "Everything is up to date". "Unresolved" means some packages aren't fetched yet: Resolve fetches them. The bin button removes a package: you see the change to `Package.swift` first, and nothing is written until you press Remove. If iOS Studio can't make that edit safely, it says so and shows the change so you can make it by hand.

Packages that ship prebuilt binaries for Apple platforms only, or that need macOS-only plugins, can't build with xtool; Check build shows that. Details: [features/packages.md](features/packages.md).

### Answer iPhone calls on this computer

![The popup for a ringing iPhone: photo, name and number, Decline and Answer](screenshots/calls-popup-ringing.png)

1. Open Calls in the sidebar and press Turn on phone calls. The page shows one step at a time and goes on by itself.

   ![Calls, step 1: Turn on phone calls](screenshots/calls-turn-on.png)

2. On the iPhone, open Settings › Bluetooth and stay there. Press Open Bluetooth, pick your iPhone in Omarchy's Bluetooth panel and confirm the code on both. You do this once.

   ![Calls, step 2: Connect your iPhone, with the Open Bluetooth button](screenshots/calls-connect.png)

3. For names, photos and your recent calls, press Show contacts, then turn on Sync Contacts on the iPhone: Settings › Bluetooth, ⓘ next to this computer. If a part is missing, the button installs it with one password. Not now skips this step.

   ![Calls, step 3: where Sync Contacts is on the iPhone](screenshots/calls-setup.png)

4. The iPhone's calls show in a small popup, also while iOS Studio is closed. Answer or decline there. During a call it's a slim bar: the arrow opens the keypad and the rest, and you can drag it where you like.
5. To call someone, open Calls and type a name or a number.

![Calls › Recents](screenshots/calls.png)

This works over Bluetooth, so the iPhone has to be near, and while it's connected it may play its other sound here too. Nothing about your calls or contacts is stored on disk. Known problem: the other side may not hear this computer's microphone. It was seen with one iPhone 17 Pro and one laptop, and the cause is being worked on. Until it is fixed, [move the call's sound to the iPhone](features/calls.md#if-the-other-side-doesnt-hear-you) with the Audio button on the iPhone's call screen. [Phone calls](features/calls.md) has the limits, and [troubleshooting](troubleshooting.md#phone-calls) helps when something doesn't work.

### Connect an AI agent

![Settings › AI agents](screenshots/agents.png)

1. Open Settings › AI agents, or press Connect AI agents on Home.
2. If the iOS Studio server isn't ready yet, press Prepare. It downloads about 30 MB once.
3. Press Connect next to your tool, then start a new session in that tool.

Ask the agent something like "Check that iOS development is ready" or "Build HabitTracker and fix the errors". Signing in, pairing and turning on Developer Mode stay with you: the agent opens iOS Studio on the right page and asks you to do it there. Turn on Connect in demo mode to let an agent try things on made-up data first. [mcp.md](mcp.md) has the details and manual setup.

New and converted projects get an `AGENTS.md` and a `CLAUDE.md`. They tell agents there's no Mac or Simulator here and how to check a change with iOS Studio's tools, so the agent doesn't try `xcodebuild` first. Existing files are never changed. Turn off Add agent instructions to new apps in Settings › AI agents if you don't want them. See [features/agent-instructions.md](features/agent-instructions.md).
