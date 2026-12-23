# iOS Studio components

Shared building blocks in `components/common/` on top of Omarchy's `qs.Ui` kit. Build every page
from these, so all pages look the same and follow the live theme.

```qml
import QtQuick
import QtQuick.Layouts
import qs.Commons                  // Style, Util, Border
import qs.Commons as Commons       // Commons.Color.*
import qs.Ui                       // CursorSurface, BorderSurface, … (form controls: the App* wrappers below)
import "../components/common"      // everything below (from pages/; "../common" from components/<area>/)
import "../lib/Model.js" as Model  // Glyph, formatters (from pages/ or services/; "../../lib/…" from components/<area>/)
```

Rules: sizes come only from `Style.font.*`, spacing from `Style.spacing.*` / `Style.space(px)`, radii from
`Theme.radius` / `radiusSmall` / `radiusLarge` (pills: `height / 2`), durations from `Theme.dur*`, and colours
from `Commons.Color.*` or `Theme.*`. No hard-coded px, ms or hex values, and no `Style.cornerRadius` (it is 0
when Hyprland rounding is off). See [Design language](#design-language) below.
Quickshell picks up new files in a `components/` folder automatically, except in `components/common/`: that folder has a
`qmldir`, and a new file there needs its line in it (`Name 1.0 Name.qml`; `tests/qml/test_calls_popup_start.py` says
which one is missing). Add new shared pieces as **new files** in `components/common/`; parts of one page go in that
area's folder:

| Folder | What's in it |
|---|---|
| `components/common/` | widgets used by more than one area: everything documented below, plus `LogView`, `BuildDiagnosticRow`, `DiffView`, `StateView`, `PageViewport` |
| `components/base/` | no files, only a `qmldir` that names the four parts of `components/common/` that the calls popup shares (`Theme`, `AppText`, `Icon`, `IconBadge`), so that Quickshell doesn't read all the others before a ringing call shows |
| `components/device/` | the iPhone page: `DeviceHero`, the tab views (`Device*View`), app data, `Debug*`, `PerfChart`, `Screenshot*` |
| `components/projects/` | the Projects page: `ProjectCard`, `ProjectChip`, `ProjectActionsMenu`, `BuildPanel`, `RunSplitButton`, `WatchStateLabel`, `EditorDebugBar`, `HotReloadBar`, `HotReloadStubNote`, `StyleWarningsSection`, its sheets |
| `components/logs/` | the Logs page: `Log*Tab`, `LogSyslogView`, `Crash*` |
| `components/account/` | the Apple ID page: `AccountSignInSheet`, `AccountRevokeWarning` |
| `components/people/` | people from a phone book, for any page: `PersonCircle`, `PersonRow`, `PeopleList`, `NumberMenu` |
| `components/callspage/` | the Calls page: `CallGuide`, `RunningCalls`, `Keypad` |
| `components/calls/` | the calls popup (`calls.qml`, its own process): `CallState`, `CallPopup` and its parts, `CallPress`, `CallButton`, `CallPulse`, `CallPlace`, `Px`. See “The calls popup” under [More components](#more-components-and-app-wide-features) |
| `components/settings/` | Settings parts: `AgentsSection`, `CallsSection`, `EditorSection`, `EditorSetupRow`, `LauncherShortcutRow` |
| `components/toolchain/` | the Toolchain page: `UpdatesSection` (the current channel with a Change link to Settings, Check now, one row per tool with an update, notices, progress) |
| `core/` (repo root) | non-visual: `Cli`, `Stream`, `Resource`, `ThemeWatcher`, `Host`, `CommandCheck`, `Clock` |

An area folder imports `"../common"` (and `"../../core"` when it uses `Stream`, `Resource`, `Host` or
`CommandCheck`). A widget that a second area starts using moves to `common/`.

> Note on names: several names are taken by QtQuick / QtQuick.Controls, and a page that imports
> QtQuick.Controls would silently get the Qt type instead. So the palette singleton is **`Theme`** (not
> Palette), the filter box is **`FilterField`** (not SearchField), the progress bar is **`ProgressTrack`**
> (not ProgressBar), and the in-page tabs are **`PageTabs`** (not TabBar). Check the name against
> `/usr/lib/qt6/qml/QtQuick/Controls/Basic/` before you add a new component.

---

## Page contract (how shell.qml talks to your page)

```qml
PageFrame {
  id: page
  required property var app              // AppState: services, nav, toast, confirm, settings
  title: "iPhone"; subtitle: "…"

  // all optional hooks, called by shell.qml when they exist:
  function activated(params) {}          // on every nav() to this page, incl. deep links (params once: see below)
  function handleKey(event) { return false }   // page cursor model; return true if consumed
  function focusSearch() {}              // global "/"
  function refresh() {}                  // global "r" (default: the page's service.refresh())
  function goBack() {}                   // Esc when no overlay or text field has focus (`escape` is an illegal QML method name)
}
```

- Pages are loaded lazily on first visit and **kept alive**, so page-local state survives switching.
  Shared state belongs in the service (`app.device`, …). The load starts in the background (the page you came
  from stays on screen, so the click shows at once); after 50 ms the shell finishes it in one go, and past 150 ms
  a spinner replaces the old page. `activated(params)` runs once the page exists. A nav()'s params reach it once
  (`app.takePageParams(key)`, `Model.takePageParams`): when the page loads again (a retry), `activated` gets
  `app.pageParams` without `action`, so it goes back to the same tab or item but doesn't repeat an action such as
  `{action: "renew"}`. Each nav() is a new request, so the same action from a second click runs again. Keep what a page builds up
  front small: load tabs and sheets on first use (DevicePage's `TabLoader`), and start a view's work when it's
  shown, not in `Component.onCompleted`.
- Global keys that the shell handles first: `1`–`9` pages, `?` shortcut sheet, `r` refresh, `/` search,
  `Ctrl+Tab` next page, and `Esc` (closes the top overlay, else leaves a text field, else calls `page.goBack()`).
  The shell calls `handleKey(event)` **before** the global keys, so return `true` only for keys you use
  (typically `j`/`k`/arrows, `Enter`, `x`, `c`). Use `Model.keyAction(event)` to map an event to
  `"up"|"down"|"left"|"right"|"activate"|"delete"|"copy"|"home"|"end"|"pageUp"|"pageDown"|""`.
- One cursor per page: keep `property int cursor` on the page, bind `hasCursor: page.cursor === index`
  on rows, and set `page.cursor = index` from the rows' `hovered(true)`.

## AppState (`app`)

| Member | |
|---|---|
| `app.nav(page, params?)` | Switch page. Accepts aliases (`"iphone"`, `"sdk"`). Params land in `app.pageParams` and, once, in `activated(params)`. |
| `app.openSetupStep(id)` | `nav("setup", {step: id})` |
| `app.toast(text, level?, opts?)` | level: `info` (default), `ok`, `warn`, `error`. `opts`: `body` (a dim line under `text`, which then reads as a bold title), `action: {text, onClick}` (a compact button; clicking it runs `onClick` and dismisses), `timeout` (ms; default 3.2 s, warn 5 s, error 7 s, +3 s with an action). Hovering holds a toast, clicking it dismisses it. |
| `app.confirm({title, message, confirmText, cancelText, destructive, glyph, onConfirm, onCancel})` | Cancel is the default button. Use it for every destructive action. Returns a handle. A dialog asked for while another is open is queued and shown after it, so no question is lost. |
| `app.closeConfirm(handle)` | Close that dialog (or drop it from the queue) unanswered: neither callback runs. Use it when whatever asked has gone away (e.g. the job that wanted an answer ended). |
| `app.notify(title, body, glyph)` | Desktop notification, only when the window isn't focused and notifications are on. |
| `app.cli` | Shared `Cli` instance (see below). |
| `app.settings`, `app.setting(key, fallback)`, `app.setSetting(key, value)` | `~/.config/ios-studio/settings.json`. Keys: `projectRoots` (array; empty = the detected defaults, see `common.default_project_roots()`), `editorCommand` ("" = Omarchy editor), `editorSetup` (vscode|zed|neovim: your editor for Swift, set by Settings › Code editor and by `editor setup`), `defaultDevice` (UDID), `notifications`, `autoRenew`, `autoRenewDays`, `firstRunDone`, `toolchainChannel` (`tested` | `latest`, Settings › General › Toolchain versions; the helper's `updates channel` writes it too), plus `opaqueWindow`, `agentsDemo`, the Logs page's `logsLevel`, `logsProcess`, `logsKeepStreaming` and Screen › Compare's `compareProject`. Pages may add keys. |
| `app.setup`, `app.toolchain`, `app.account`, `app.device`, `app.projects`, `app.logs`, `app.watch`, `app.editorDebug`, `app.hotReload`, `app.tests`, `app.callSetup`, `app.calls`, `app.phoneBook` | Services (`app.watch`: watch mode, see WatchService below; `app.editorDebug`: debug in editor, see EditorDebugService; `app.hotReload`: hot reload, see HotReloadService; `app.tests`: unit tests, see TestService; `app.callSetup`, `app.calls` and `app.phoneBook`: phone calls, see CallSetupService and PhoneBook) |
| `app.navLink(link, tab?)`, `app.cyclePage(delta)` | Deep link (see below); next/previous page (`Ctrl+Tab`). |
| `app.page`, `app.pageParams`, `app.windowFocused`, `app.shortcutsOpen`, `app.demo` (the demo variant, "" when off) | State |
| `app.home`, `app.helperPath`, `app.devicedPath`, `app.repoPath`, `app.configDir`, `app.stateDir`, `app.cacheDir`, `app.demoDir` | Paths. `configDir`/`stateDir`/`cacheDir` follow `$XDG_CONFIG_HOME`/`$XDG_STATE_HOME`/`$XDG_CACHE_HOME` like the helper (`core/appdirs.py`; unset or empty = the default), so the app reads the daemon's `device.json` and the helper's `builds.json` where they were written; `app.xdgConfigHome`/`xdgStateHome`/`xdgCacheHome` are the base folders |
| `app.xdgRuntimeDir`, `app.runtimeDir` | The helper's runtime-folder rule (`helper/iosstudio/device/client.py` `runtime_base`: `$IOSSTUDIO_RUNTIME_DIR`, else `$XDG_RUNTIME_DIR`, else `/run/user/<uid>`), in one place. Daemon paths use `app.device.runtimeDir` / `app.device.logPath`: what the daemon's `ready` event reports (`runtimeDir`, `log`), falling back to `app.runtimeDir` until then. WatchService reads `watch.json` there. |
| `app.refreshAll()`, `app.refreshCurrent()` | |

## Cli (one-shot helper calls), `core/Cli.qml`

```qml
app.cli.call(["toolchain", "status"], "",
  function(data) { root.info = data; root.status = "ready" },
  function(err)  { root.error = err;  root.status = "error" })   // err = {code, message, fix?, detail?}

app.cli.call(["account", "login-check"], JSON.stringify({ password: pw }), ok, fail)   // secrets via stdin only
app.cli.call(["account", "ds-list", "--cached"], "", ok, fail, { timeout: 30000 })
```
Every call spawns its own process, so calls run concurrently. `onFail` always gets an error object, even
on a crash, garbage output or timeout (default 120 s). Services can also create their own `Cli {}` (import
`".."` from `services/`). `cli.busy` is the number of calls in flight.

## Stream (JSON-lines processes), `core/Stream.qml`

```qml
Stream {
  id: install
  onEvent: function(ev) {
    if (ev.event === "step") …; else if (ev.event === "progress") …; else if (ev.event === "log") log.append(ev.text)
    else if (ev.event === "prompt") promptSheet.ask(ev)        // answer: install.write({prompt: ev.id, value: v})
    else if (ev.event === "notice") app.toast(ev.message, ev.level)
  }
  onFinished: function(ok, data, error) { … }                   // from {"event":"done"}, or an unexpected exit
}
install.start(["setup", "install", "--step", "swift"])
install.stop()
```
Props: `program` (argv prefix, default the helper; set `[app.devicedPath]` for the daemon), `args`,
`running`, `autoRestart` (1 s→30 s backoff), `restarts`, `quitMessage` (written before terminating on
`stop()`), `environment`, `lastDone`, `exitCode`, `maxLineLength`; `write(obj)` sends one JSON line to
stdin, `restart()`; signals `event(obj)`, `finished(ok, data, error)`, `exited(code)`. Non-JSON stdout lines and all stderr lines arrive as
`{event: "log", text, stream}`. Lines are capped at 512 KiB. Every other event (`notice` included)
passes through unchanged.

## Loading data: Resource + StateView

Use these instead of hand-rolling `xStatus: "unknown"` + Skeleton/ErrorState/EmptyState for each list.
`core/Resource.qml` (next to `Cli.qml`; import `"../core"` from `services/`, `"../../core"` from
`components/<area>/`) holds one piece of backend data and its state; `StateView` (components/common/) shows
the right state for it.

```qml
Resource {
  id: conditions
  active: root.active && app.device.connected     // never loads while false
  autoLoad: true                                  // load() whenever it becomes active
  ttl: 0                                          // ms a load stays fresh; 0 = every load() fetches
  initial: ({ groups: [] })                       // data before the first load and after reset()
  fetch: app.device.fetcher("condition.list")     // or app.cli.fetcher(["account", "status"])
}
StateView {
  Layout.fillWidth: true
  app: root.app; resource: conditions
  isEmpty: d => !d.groups.length                  // default: null or []
  errorTitle: "Couldn't read the conditions"
  emptyGlyph: Model.Glyph.speed; emptyTitle: "No conditions offered"; emptyText: "…"
  skeletonLines: 6; skeletonRowHeight: Style.space(44); contentSpacing: Style.spacing.huge
  Repeater { model: conditions.data.groups; delegate: … }    // the content, in a ColumnLayout
}
```

| Resource | |
|---|---|
| `status` | `"idle"` (nothing yet) · `"loading"` (first load) · `"ready"` · `"error"` (failed with no data) |
| `data`, `error`, `loadedAt`, `busy`, `loaded` | A reload keeps `status: "ready"` and the old data and sets `busy`; a failed reload keeps the data and sets `error`. |
| `load(force)` | Fetches unless inactive, already loading (de-dup) or loaded within `ttl` (skipped with `force`). Returns whether it started. `load(true)` while a fetch runs queues exactly one more fetch after it settles (the running one may predate the change that asked; `reset()` drops it), so "refresh after an action" never needs its own re-run flag. |
| `invalidate()`, `set(data)`, `reset()` | Next `load()` fetches (loads now with `autoLoad`) · replace the data locally · forget everything; a reply still in flight is dropped (device switched). |
| `fetch` | Any `function(done(data), fail(error))`. Adapters: `app.device.fetcher(cmd, args?, timeoutMs?)`, `app.cli.fetcher(argv, stdin?, opts?)`; `args`/`argv` may be functions, read at each load. `app.device.fetch(cmd, args, done, fail)` is `request()` with that callback shape. |
| signals | `succeeded(data)`, `failed(error)` |

StateView: `phase` is `"loading" | "error" | "empty" | "ready"`; data already loaded stays on screen while it
reloads. Retry calls `retry()` when set, else `resource.load(true)`. Other properties: `compact` (empty state,
default true), `errorCompact`, `emptyActionText`/`emptyActionGlyph` + `onEmptyAction`, `skeletonGap`.
Users: DeviceNetworkView (condition list), DeviceService `profilesResource` (provisioning profiles;
`profiles`/`profilesStatus`/`profilesError` stay as read-only views of it; DeviceProfilesView binds a StateView to
it) and `appsResource` (the app list;
`apps`/`appsStatus`/`appsError` likewise), DeviceAppsView (StateView), and the view-local reads of
DeviceAppDataDefaults, DeviceAppDataStores (stores + a table page), DeviceContainerView (the open folder) and
DeviceMediaView (the first page of the camera roll). Those panes keep a `status` string derived from the Resource
(`busy` → loading, `error` → error, `loaded` → ready) because their layouts dim the old data while reading and hide
it after a failed read; panes that read once per app use `autoLoad` with an effectively infinite `ttl`, and
`invalidate()` (DeviceAppDataView's Reset `done()`) to read again on the next show. Services keep their public names as
read-only views of their Resources the same way: AccountService (`account status` → `auth`/`status`/`error`;
`account details` → `details`/`detailsLoading`/`detailsError`, seeded from `--cached`), ToolchainService
(`infoResource` → `items`/`sdks`/`status`/`summary`; `diskResource` → `disk`, fetched only once the Toolchain
page has set `diskWanted`; `updatesResource` (`updates status`) → `updates`/`updateCount`/`channel`, which the
`updates check` and `updates apply` streams replace with their result; `checkUpdates(force)`, `update(id)`, `updateAll()`,
`setChannel(ch)`, `cancelUpdate()`; an hourly Timer runs while `app.windowFocused` and starts a check when the cached
one is due, at most once an hour), SetupService (`setup check` → `raw`/`checking`/`checkedAt`/`loaded`/`error`) and
LogService (`crashResource`, crash.list while the phone is connected → `crashes`/`crashStatus`/`crashError`).
SettingsPage (`app status`, `app about`) and AgentsSection (`agents list`) hold view-local Resources.
Projects: ProjectService (`listResource`, `templatesResource`, `historyResource`, `autorenewResource`,
`editorInfoResource`; `status`, `items`, `history`, `editorInfo`… are read-only views) and the projects sheets
(packages list, run presets, build settings, the format dry run).
Device tool views: ScreenshotCompareView (baselines), DeviceDebugView (`debug check`; a `ready: false` reply fails with its
error) and DeviceInspectView (`ui.tree`, `ui.audit`, read on demand). For "the last attempt's outcome" (an error
banner that goes away when the next read starts) derive it: `busy ? "loading" : status === "idle" ? "idle" :
error ? "error" : "ready"` (DeviceInspectView `treeStatus`/`auditStatus`). Tests: `tests/qml/tst_resource.qml`,
`tests/qml/tst_resource_last_outcome.qml`, `tests/qml/tst_resource_reload_queue.qml` (`qmltestrunner`, run by pytest).

## Shared helpers

| | |
|---|---|
| `app.toastError(err, prefix?)` | Error toast with `Model.errorMessage(err)`: `app.cli.call(argv, "", ok, app.toastError)`. |
| `app.copyText(text, label?)` | `wl-copy` + "Copied <label or text>". |
| `app.openPath(path)`, `app.showInFolder(file)` | `xdg-open` the path · the folder a file is in. |
| `Model.clock(sec)`, `Model.elapsedSeconds(t, nowMs?)` | `"4:59"`, `"1:02:03"` for timers and countdowns · seconds since a time (Date, s/ms epoch, ISO). |
| `Util.fileUrl(path)` (qs.Commons) | `file://` URL with each segment encoded, for `Image.source`; use it instead of `"file://" + path`. |
| `Util.clamp` (qs.Commons), `CommandCheck` (core/) | Clamp in QML · is a program on PATH (`CommandCheck.check(name)`, `CommandCheck.found[name]`). |
| `Clock.now()` (core/) | Milliseconds that only go forward, for ages, limits and durations. `Date.now()` jumps when the clock is set: only for dates. |

## Model.js (`lib/Model.js`)

`Model.Glyph.*` (Nerd Font glyphs): home rocket apple account phone hammer build play pause stop logs
console crash gear sdk box toolbox wrench folder folderOpen folderPlus file check checkCircle circle dot warn
error info help refresh sync download upload trash link linkOff wifi wifiOff usb battery batteryCharging
lock unlock key cert shield shieldCheck clock timer location camera image video search keyboard close plus minus
chevronRight/Left/Down/Up arrowRight arrowUp openExternal copy save export edit code swift disk memory
cloudDownload broom bell bellOff eye eyeOff filter star dots window apps package signature developer heart
sparkles terminal layers briefcase idCard xml network speed thermometer chip record setup phoneLink bug settings
robot testTube asterisk hexagon consoleLine cursorArrow starFour lightning speedometer chart translate tune, and for the UI inspector inspect accessibility tap text textbox toggle slider
header tab list element linkVariant (element roles) and contrast textSize clipped hitArea label (audit issue types), and compare imagePlus
(screenshot compare), editorSetup fileCode (Settings › Code editor), and database table eraser reinstall json arrowLeft (iPhone › Apps › an app's details).

Functions: `formatBytes(n)` → "1.2 GB"; `relativeTime(isoOrEpoch)` → "5 minutes ago" / "in 3 days";
`formatDuration(sec)` → "12 min"; `expiryStatus(iso)` → `{level, text: "expires in 3 days", days}`;
`level(x)` normalises to `ok|warn|error|info|busy`; `levelGlyph(level)`; `errorMessage(err)`;
`plural(n, word)`; `isWatchBuild(entry)` (a build history entry from watch mode: `trigger: "watch"`, or a `w-` buildId); `clamp(v, lo, hi)`; `matches(text, query)`; `sharedNames(items)` → `{name: true}` for the names that more than one folder has, from projects or build history entries (`{name, path}`; many builds of one app don't count). The Projects card, Projects › Recent builds, Home's projects and Logs › Build logs then show the folder; `tildePath(path, home)` → "~/Projects/App"; `installProgressText(event)` (the Run bar's line for a Wi-Fi install's `installProgress`: the daemon's waiting `message` instead of the percent while it lasts) and `installWaitMessage(event)` (that message, or ""); `greeting()`; `keyAction(event)`; `PAGES`,
`pageIndex(key)`, `pageByKey(key)`, `resolvePage(name)`, `parseDeepLink(link)`, `SHORTCUTS`, `shortcutGroups()`.

Run presets (mirroring `helper/iosstudio/features/run_presets.py`, so the editor can preview and validate as you type; the helper
still checks on save): `PRESET_LANGUAGES` (`{value, label, region}` for the language list: en, de, fr, es, it,
pt-BR, nl, ru, ja, ko, zh-Hans, ar, he), `PRESET_MAX_NAME` (40), `PRESET_LANGUAGE_RE`, `PRESET_REGION_RE`,
`ENV_NAME_RE`; `languageLabel(code)` → "German" (the code itself when it isn't in the list);
`presetTag(value, sep)` → the helper's spelling (`"de-de"` → `"de-DE"` with `"-"`, `"de_DE"` with `"_"`);
`presetResolve(p)` → `{args, env}` as the launch gets them (own args, then `-AppleLanguages (…)`, `-AppleLocale …`,
`-UITestMode YES`); `presetSummary(p)` → "German · de_DE · 2 arguments · UI test mode"; `presetNames(project)`.

Unit tests (tested in `tests/qml/tst_unit_tests.qml`): `testDuration(sec)` ("5 ms", "4.2 s", "3 min"),
`testSummary(counts, duration)` → "12 passed · 2 failed · 1 skipped · 4.2 s", `testProgressText(counts)` → "8 finished ·
1 failed", `regexEscape(s)`, `testFailedFilter(failures)` (a `--filter` matching exactly those ids),
`testLibraryLabel(lib)` ("XCTest", "Swift Testing"), `testRows(results, expanded)` (failures, skipped, then a passed
group) and `testSheetState(run, infoStatus, info)` (what the Unit tests sheet shows).

Toolchain updates (tested in `tests/qml/tst_toolchain_updates.qml`; `st` is the `updates status` object):
`toolchainGlyph(id)` (the Toolchain rows' glyph), `updateVersion(v)` (a 40-hex commit → 7 characters),
`updateVersions(c)` → "3.1.743 → 3.1.752" ("3.1.752 → tested 3.1.743" for `newer-than-tested`), `shortAgo(t)` →
"5 min ago", "3 h ago", "yesterday"; `updatesDue(st)` (`due`, or `nextCheckAt` has passed), `updateRows(st)`
(`update`, plus `newer-than-tested` on the tested channel), `updateBlocked(st)`, `updatesReinstall(st)` →
`[{id, name, from, to}]` for going back to Tested, `updateNotices(st)` (warnings and notices with a fix always,
plain information only while something else shows), `updatesLine(st, checking)` → `{text, level}` with no-break
spaces inside its phrases ("Up to date · checked 3 h ago"), `updatesDoneText(data)` (the toast after an apply).

---

## Design language

The look follows omarchy-conductor: rounded alpha-layer surfaces, pills for everything small and interactive,
calm motion, and colour used sparingly.

- **Geometry.** Surfaces (cards, tiles, log boxes) use `Theme.radius`, which stays rounded (8 px) when Hyprland's
  rounding is 0. Nested things (rows, fields, tab hovers) use `Theme.radiusSmall`; sheets, dialogs and toasts
  `Theme.radiusLarge`. Buttons, pills, chips, badges, meters and segmented controls are pills (`radius:
  height / 2`). Switches are `AppSwitch` (the kit `ToggleSwitch` is square when Hyprland rounding is off).
- **Depth.** No shadows. A surface is `Theme.surface` (fg at 0.035) with a `Theme.hairline` border (0.08); hover
  lifts it to `Theme.surfaceHover` (0.06) and lights the border in the item's own hue (`Theme.hotBorder(c)`, 0.45).
  Text alphas: primary 1, `Theme.dim` 0.62, `Theme.faint` 0.42. Disabled is opacity 0.45.
- **Tints.** A quiet wash in a colour is `Theme.tintFill(c)` / `Theme.tintBorder(c)` (0.07 / 0.32; `true` as the
  second argument gives the strong 0.16 / 0.35). The *prominent* card (`Card { prominent: true }`) is the page's
  hero or next step: at most one per page. One solid primary button per view.
- **Hues.** `Theme.levelColor` is for status only (ok, warn, error, busy). Category hues (`Theme.hueDevice`,
  `hueAccount`, `hueProjects`, `hueLogs`, `hueToolchain`; `Theme.blue/cyan/magenta/yellow/orange`;
  `Theme.hue(["blue", "cyan"], fallback)`) come from the theme's colors.toml and are for icon badges and chart
  lines only.
- **Type.** Hierarchy from size, weight and alpha; no uppercase or letter-spacing. Page title `display` bold;
  card title `title` bold; list titles `body` bold; captions `caption`/`small` dim.
- **Motion.** Every animation goes through `Theme.dur*` (which wraps `Style.duration`, so it's 0 when Hyprland
  animations are off): `durPress` 100 (press scale `Theme.pressScale` 0.97 buttons, `pressScaleTile` 0.985
  tiles), `durHover` 140 (colours), `durBase` 180 (borders, reveals, chevrons), `durSlide` 220 (sliding
  highlights, with `easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease`), `durEnter` 200 (a page
  fades in and rises 6 px). `Theme.dur(ms)` for anything else.
- **Spacing.** One scale: `Theme.gapXxs` 2, `gapXs` 4 (icon buttons side by side, label → control), `gapSm` 6
  (icon → text in buttons, pills, tabs; = `iconGap`), `gapMd` 8 (buttons in a row; = `buttonGap`), `gapLg` 12
  (row glyph → text, stacked rows), `gapXl` 16 (card padding, sections in a card), `gapXxl` 24. Text insets
  in controls `controlPadX` 12 / `controlPadXCompact` 10; list rows `rowHeight` 44 and `rowPadX` 12; sheets and
  dialogs `sheetPadding` 20. A row of buttons is `spacing: Theme.buttonGap`; don't add a Layout margin inside a
  Card on top of its padding.
- **Form controls.** Use the themed wrappers, not the kit controls: `AppSwitch` (for `ToggleSwitch`),
  `AppTextField` (for `TextField`), `AppSelect` (for `Dropdown`), `AppNumberField` (for `NumberField`),
  `AppCheckbox`, `ButtonGroupLite` (segmented) and `FilterField`. They share the button height (28, `compact`
  24), rounded wells or pills, hover and disabled (0.45) states and an accent focus ring.
- **Sizes.** `Theme.controlHeight` 28 / `controlHeightCompact` 24 (buttons, segmented, icon buttons),
  `badgeSize` 28 / `heroBadgeSize` 40 (IconBadge), `cardPadding` 16, `tilePadding` 12, `pageGap` 16 (between page
  sections), `gridGap` 10 (between tiles).

## Theme (singleton), semantic colours and tokens

| | |
|---|---|
| `Theme.success`, `Theme.warn` | Picked by hue from the theme's colors.toml, synthesised when the theme has no fitting colour. |
| `Theme.error` (= urgent), `Theme.info` (= accent) | |
| `Theme.errorTint` | The error hue at saturation ≥ 0.7 and lightness 0.5: for fills and borders behind error content, which stay red over any background (a pale urgent colour tinted over a green theme mixes to brown). ErrorState uses it; DiffView's removed lines use the same recipe. Text and glyphs keep `Theme.error`. |
| `Theme.dim`, `Theme.faint` | Secondary and tertiary text (foreground at 0.62 / 0.42, so they keep the hue over tints) |
| `Theme.hairline`, `Theme.hairlineHot` | Separators and quiet borders; a stronger border for hover/cursor |
| `Theme.surface`, `Theme.surfaceHover` (= `surfaceRaised`) | Card and tile fills (resting / hover) |
| `Theme.hoverWash`, `Theme.pressWash` | Row, tab and ghost-button hover / press fills |
| `Theme.track`, `Theme.trackSubtle` | Meter tracks; segmented-control and field wells |
| `Theme.tintFill(c, strong)`, `Theme.tintBorder(c, strong)`, `Theme.hotBorder(c)` | Washes in a colour; the hover border of a clickable surface |
| `Theme.onColor(c)` | Text colour on a solid fill of `c` (primary buttons) |
| `Theme.hue(names, fallback)`, `Theme.named` | First readable named colour from colors.toml (`Model.pickNamedHue`), else `fallback` (accent) |
| `Theme.blue`, `cyan`, `magenta`, `yellow`, `orange`; `hueDevice`, `hueAccount`, `hueProjects`, `hueLogs`, `hueToolchain` | Category hues for icon badges and charts |
| `Theme.radius`, `radiusSmall`, `radiusLarge` | Surfaces; nested rows/fields/tabs; sheets, dialogs, toasts |
| `Theme.gapXxs` … `gapXxl`, `iconGap`, `buttonGap`, `controlPadX`, `controlPadXCompact`, `rowHeight`, `rowPadX`, `sheetPadding` | Spacing (see Design language) |
| `Theme.controlHeight`, `controlHeightCompact`, `badgeSize`, `heroBadgeSize`, `cardPadding`, `tilePadding`, `pageGap`, `gridGap` | Sizes |
| `Theme.dur(ms)`, `durPress`, `durHover`, `durBase`, `durSlide`, `durEnter`, `ease`, `pressScale`, `pressScaleTile` | Motion (reduce-motion aware) |
| `Theme.scrim`, `Theme.isDark` | |
| `Theme.levelColor(level)`, `Theme.levelFill(level)` | `ok/warn/error/info/busy` → colour / tinted fill |

```qml
Rectangle { color: Theme.levelFill("warn"); border.color: Theme.levelColor("warn") }
```

## AppText

Themed text. `size`: `caption | small | body | subtitle | title | heading | display | displayLarge`.
`tone`: `primary | dim | faint | accent | ok | warn | error | info | inherit` (inherit keeps your `color`).
`strong` sets bold, `mono` the monospace font.
```qml
AppText { text: "Signed in as you@…"; tone: "dim"; size: "small"; elide: Text.ElideRight; Layout.fillWidth: true }
```
Wrapping text uses `wrapMode: Text.Wrap`, never `Text.WordWrap`: the two break normal text the same way, but
`Wrap` also breaks a word wider than the line (a long path, bundle id or error token) instead of running it past
its neighbours and off the panel. In a RowLayout next to buttons give the filling text `Layout.preferredWidth: 0`
so a long line never widens the row; ActionButton and IconButton set `Layout.minimumWidth: implicitWidth`, so they
are never squeezed under the text.

## Icon

```qml
Icon { glyph: Model.Glyph.phone; size: Style.font.iconLarge; color: Theme.dim; spinning: false }
```

`spinning` only turns the glyph while it's visible (no hidden parent) and the window isn't hidden, so a spinner on a
page that stays loaded never keeps the window redrawing.

## ActionButton

A pill, 28 px tall (`compact`: 24). `text`, `glyph`, `kind: "primary" | "secondary" (default) | "ghost" |
"danger"`, `busy` (spinner, ignores clicks), `enabled`, `disabled`, `compact`, `tooltip`, `hasCursor`; read-only
`interactive`, `hot`; signals `clicked()`, `hovered(bool)`. Primary is solid accent with a bold label in
`Theme.onColor(accent)`; secondary an outline (fg 0.03 / border 0.16, 0.3 on hover); ghost bare until hovered;
danger an urgent outline that turns solid on hover. Press scales it to 0.97. Use one `primary` per view, for the
main call to action.

`enabled: false` dims the button and blocks clicks **and** hover, so its tooltip never shows. `disabled: true`
dims it and blocks clicks but keeps hover and the tooltip: use it whenever the tooltip explains why the button
can't be used yet.

`target`: what a click acts on, as text, for a button that stays while that changes (a list's row, a call). A press
counts only for the target it began on, whatever changed until the release; with `null` the button takes none.
`strict: true` is for a target that changes by itself: a button that became another one's under a resting pointer takes no
click until the pointer has left it once. Never use a delay for this.

Every button of a size has the same height, glyph or not, so a text-only Cancel beside an icon button in a Row
(a Sheet footer) lines up on the same text baseline.
```qml
ActionButton { text: "Run on iPhone"; glyph: Model.Glyph.play; kind: "primary"; busy: svc.building; onClicked: svc.run(p) }
ActionButton { text: "Install"; disabled: !app.device.connected; tooltip: disabled ? "Connect your iPhone first" : "" }
```

## IconButton

Round ghost glyph button (28 px, `compact`: 24): `glyph`, `tooltip`, `danger` (turns urgent on hover), `busy`,
`enabled`, `checked` (drawn on, with an accent tint: pause, follow), `foreground` (the resting glyph colour,
default `Theme.dim`), `iconSize`, `hasCursor`; read-only `hot`; signals `clicked()`, `hovered(bool)`. Hover fills
it at 0.1, press scales to 0.95. `disabled: true` dims it and swallows clicks but keeps hover, so `tooltip` can
say why (as ActionButton's). `verticalPadding` / `horizontalPadding` still work (they size the circle around the
glyph) but prefer `compact`.
```qml
IconButton { glyph: Model.Glyph.trash; tooltip: "Uninstall"; danger: true; onClicked: page.uninstall(app) }
```

## Card

Quiet rounded surface (`Theme.radius`, `surface` / `hairline`, padding `Theme.cardPadding`) with an optional
header. Props: `title`, `subtitle`, `glyph`, `glyphColor`, `actions` (list, top right; `trailing` is the same
slot), `clickable` + `clicked()`, `hasCursor`, `contentSpacing`, `padding`, and:

| | |
|---|---|
| `badge`, `badgeLevel` | A count pill right after the title (`""`/`0` hides it); accent, or tinted by `badgeLevel` |
| `meta` | A faint caption at the right of the header |
| `subtitleWrap` | The subtitle wraps to as many lines as it needs (default: 2 lines, then an ellipsis) |
| `glyphBadge` | The glyph in a 28 px `IconBadge` tinted with `glyphColor` |
| `collapsible`, `expanded`, `toggled(bool)` | The header toggles the body; the chevron turns and the body fades (180 ms) |
| `prominent`, `accent` | The hero wash: `tintFill(accent)` / `tintBorder(accent)`, glyph in the accent. One per page |
| `hoverChevron` | A clickable card fades in a chevron at the right of the title line on hover. It takes no room, and doesn't show while `meta` or a header action is there |
| `accentEdge`, `edgeColor` | Older name for the prominent look (in `edgeColor`); `edgeColor` is also the hover border of a clickable card |

A trailing ghost button (or `IconButton`) in the header actions moves out by its padding (`Theme.ghostBleed`), so
its text or glyph ends on the content edge and its hover wash reaches into the card padding; any other button's box
ends on the content edge. A badge after the title keeps the full title (the free room goes after the badge), and
short of room the title elides: the actions keep their width.

Where the actions stand: in a card with only a header they are centred on the title and subtitle together, and the
subtitle wraps before them. With a body (or `collapsible`) they sit on the title's line, centred on it. A button
with a fill or an outline that is taller than that line (28 px on a 19 px title) reaches onto the subtitle's first
line, so the subtitle keeps clear of the actions: it wraps `Theme.gapLg` before their left edge, or, where that
would leave it less than half of the header, starts below them at full width. A subtitle never runs under a
button's box. Ghost and icon buttons are bare until hovered and their text or glyph stays on the title's line, so
the subtitle keeps its full width under them (an icon button that is `checked` is drawn on and counts as a box). A
subtitle that ends before the actions, and the card's height with it, stay as without them
(`tests/qml/ui/tst_card_header_actions.qml`).

Hover on a clickable card lifts the fill and lights the border in `edgeColor`; press scales it to 0.985.
Children go into a ColumnLayout, so use `Layout.fillWidth: true` on them. Without `glyphBadge` the glyph is
centred on the title's line; the subtitle starts on the content's left edge (under the glyph), like the body.
With `glyphBadge` the title sits `Theme.gapLg` (12 px) after the badge, the same gap as `ListRow` / `QuietNote`,
so a card's title and the titles of `ListRow { glyphBadge: true; bleed: true }` rows under it share one x.
```qml
Card {
  Layout.fillWidth: true
  title: "Certificates"; glyph: Model.Glyph.cert; glyphBadge: true; glyphColor: Theme.hueAccount; badge: certs.length
  actions: [ IconButton { glyph: Model.Glyph.refresh; tooltip: "Refresh"; onClicked: svc.refresh() } ]
  KeyValueList { Layout.fillWidth: true; rows: [...] }
}
Card { Layout.fillWidth: true; title: "System"; meta: "All done"; collapsible: true; expanded: false; … }
```

## IconBadge

A glyph in a tinted circle: `glyph`, `tint` (the hue; fill at `fillAlpha`, default 0.15), `glyphColor` (default
`tint`), `size` (`Theme.badgeSize` 28; `heroBadgeSize` 40; 48/64 for empty states), `bordered` (a 0.35 ring),
`spinning`, `text` (a short label such as a step number instead of the glyph). Glyph size follows `size`.
```qml
IconBadge { glyph: Model.Glyph.phone; tint: Theme.hueDevice }
IconBadge { glyph: Model.Glyph.check; tint: Theme.success; size: Theme.heroBadgeSize; bordered: true }
```

## StatTile

A number in the metric-tile style: `label` (caption) with a `glyph` in `tint`, a big bold `value` (+ `unit`) in
`valueColor`, a `sub` line, an optional pill `meter` (0…1, -1 hides) with a `marker` line, `compact` (heading-size
value, 10 px padding), `padding` (default `Theme.tilePadding` 12), `clickable` + `clicked()` (hover border in `tint`, chevron fades in, press 0.985). Children
go under the sub line.
```qml
GridLayout { columns: 3; columnSpacing: Theme.gridGap; rowSpacing: Theme.gridGap
  StatTile { Layout.fillWidth: true; label: "Signing"; glyph: Model.Glyph.cert; value: "3"; unit: "days left"
             valueColor: Theme.warn; tint: Theme.warn; meter: 3 / 7; marker: 1 } }
```

## LinkTile

A slim 36 px tile that goes somewhere: `glyph`, `label`, `hint` (right), `tint` (glyph, hover border and chevron),
`tooltip`, `hasCursor`; `clicked()`.
```qml
LinkTile { Layout.fillWidth: true; glyph: Model.Glyph.rocket; label: "Open Setup"; hint: "14 of 14"; onClicked: app.nav("setup") }
```

## Sparkline

A small smooth line chart of 0…1 series, newest sample on the right: `series` (array of arrays), `colors`,
`capacity` (samples across the width), `lineWidth` (1.8), `fill` (gradient under the first series), `dot` (on its
last value), `fillAlpha`. Repaints only when its data or size changes, and only while visible.
```qml
Sparkline { Layout.fillWidth: true; Layout.preferredHeight: Style.space(36); series: [cpu]; colors: [Theme.blue]; fill: true; dot: true }
```

## PageFrame

Standard page: margins, `PageHeader`, and a scrolling, width-capped ColumnLayout. Props: `title`,
`subtitle`, `glyph`, `actions`, `status`, `scrollable` (false = content fills the remaining height, for
LogView or big ListViews), `maxContentWidth`, `spacing`; `scrollToItem(item)`; `pinToTop(item)` (a section stays at the
top while what is above it loads and grows, until the user scrolls or leaves; for deep links); `flickable`.
```qml
PageFrame {
  required property var app
  title: "Logs"; scrollable: false
  LogView { Layout.fillWidth: true; Layout.fillHeight: true }
}
```

## PageHeader

`title`, `subtitle`, `glyph` (a 40 px accent `IconBadge` before the text; `glyphColor`), `status` (an item next to
the title, e.g. a `StatusPill { dot: true }`), `actions` (right). The status and the actions sit on the title's
centre line; a trailing ghost or icon button moves out by its padding so its text / glyph meets the content edge.
PageFrame already includes one.

## SectionHeader

A quiet group label (body, bold, sentence case) with a hairline rule, an optional `glyph`, `badge` (a count pill
after the label, the same pill as Card's `badge`; `""`/`0` hides it), `badgeLevel` (`""` = accent, `"quiet"` = dim,
for counts that only inform, or `ok`/`warn`/`error`), `detail` (a faint caption on the label's baseline) and
`trailing` items. Group counts use `badge`. For a collapse chevron or a framed group, prefer a `Card`.
```qml
SectionHeader { Layout.fillWidth: true; text: "Installed apps"; badge: apps.length; trailing: [ IconButton { glyph: Model.Glyph.refresh } ] }
SectionHeader { Layout.fillWidth: true; text: "Today"; badge: 4; badgeLevel: "quiet" }
```

## StatusPill

A pill (fill 0.14, border 0.32 in the level colour). `level` (`ok|warn|error|info|busy`, aliases normalised),
`text`, `glyph` (override), `showGlyph`, `quiet` (no fill, for dense rows), `dot` (a 6 px dot instead of the glyph
and a bold caption, in the foreground for ok/info/busy and in the tint for warn/error: the conductor status
pill), `compact` (caption size, for rows), `live` (the dot, or a glyph that doesn't spin, pulses softly in opacity
for state that is streaming right now: Measuring, Live from…, a live screen view, hot reload watching; no pulse
with reduced motion, as it runs on `Theme.dur`). `busy` spins; don't leave `level: "busy"` on a pill that is hidden or shows
nothing in progress (bind it to the work, e.g. `svc.building ? "busy" : "info"`).
```qml
StatusPill { level: exp.level; text: exp.text }   // exp = Model.expiryStatus(profile.expires)
StatusPill { dot: true; live: sess.running; level: "ok"; text: "Measuring · 2 min" }
```

## Badge

A dot (no `text`) or a count pill (fill 0.2, bold caption in the tint). `level` (a count with level `info` is
accent), `text`, `quiet` (dim), `tint` (any colour).
```qml
Badge { level: "warn"; text: "3" }
```

## InfoRow / KeyValueList

`InfoRow`: `label`, `value`, `glyph`, `level` (tints the value and adds a glyph), `copyable` (a copy button right
after the value, shown while the row is hovered; copies with wl-copy, emits `copied(value)`), `labelWidth`,
`trailing` (at the far right). The value takes its own width; one longer than the row's room elides in the middle
(a path keeps its start and its file name), stays inside the row, and shows whole in a tooltip while it is pointed
at. Its copy button stays with it: short of room, and last in the row, the button's glyph ends on the row's edge
(its hover wash reaches `Theme.ghostBleed` past it, like a card header's icon button), so the button costs a value
only its glyph's room. The label column is `labelWidth` wide, and half of a row narrower than twice that (it elides
there, so the value keeps the other half) (`tests/qml/ui/tst_info_row_elide.qml`).
`KeyValueList`: `rows: [{label, value, level?, glyph?, copy?}]`, `labelWidth`, `separators`; `copied(value)`.
```qml
KeyValueList {
  Layout.fillWidth: true
  rows: [ { label: "Model", value: d.model }, { label: "UDID", value: d.udid, copy: true },
          { label: "Developer Mode", value: d.devMode ? "On" : "Off", level: d.devMode ? "ok" : "warn" } ]
  onCopied: function(v) { app.toast("Copied") }
}
```

## ListRow

Selectable row on the shared cursor model: a rounded wash (`radiusSmall`) for the cursor, an accent tint for
`current`. Props: `glyph`, `glyphColor`, `glyphBadge` (the glyph in a 28 px `IconBadge` tinted with `glyphColor`),
`title` (bold), `subtitle`, `meta` (on the title's line; under the subtitle in rows narrower than 560 px),
`badgeLevel` (a level-coloured 6 px `Badge` dot 6 px after the title's text, centred on its line; the title
takes its own width and elides only when the dot and the meta need the room; e.g. a new crash, a build with
warnings), `hasCursor`, `current`, `trailingOnHover` (the trailing controls show only on hover or cursor; they
keep their space, so nothing jumps), `trailing` (children of mixed heights share one centre line; an empty slot
takes no room), `leading`, `bleed`; read-only `hot`; signals `clicked()`, `doubleClicked()`, `hovered(bool)`.

A plain glyph (no `glyphBadge`) takes the badge's column (`Theme.badgeSize`, 28 px) with its ink on the column's
left edge, so plain and badged rows share one glyph x and one title x (glyph x + 40) in the same list.

`bleed: true` is for rows in a Card's ColumnLayout: the row reaches `Theme.rowPadX` into the card padding on both
sides (the cursor wash sits the same distance from the card border left and right) and insets its content by the
same amount, so the glyph starts and the trailing ends on the card's content edges (a trailing ghost / icon button
by its ink). Use it instead of negative `Layout` margins. `QuietNote { bleed: true }` and
`ErrorState { banner: true; bleed: true }` line up with such rows.

Negative `Layout.leftMargin/rightMargin: -Theme.rowPadX` is only for what `bleed` can't reach: a ListView whose
delegates bleed (Layout margins don't reach ListView delegates: BuildPanel's and LogBuildsTab's Problems,
DeviceContainerView's file list) and hand-built rows that bleed the same way (Toolchain's disk rows, AgentsSection's
tool rows, ProjectCheckView's summary row, DebugSessionPanel's reading note, DeviceAppDataDefaults' key list).
Each says so in a comment, and always both sides.
```qml
Repeater {
  model: svc.apps
  delegate: ListRow {
    required property var modelData; required property int index
    Layout.fillWidth: true
    glyph: Model.Glyph.apps; title: modelData.name; subtitle: modelData.bundleId; meta: modelData.version
    hasCursor: page.cursor === index
    onHovered: function(h) { if (h) page.cursor = index }
    trailing: [ IconButton { glyph: Model.Glyph.play; tooltip: "Launch"; onClicked: svc.launch(modelData) } ]
  }
}
```

## PageTabs

In-page tabs with one accent underline that slides to the current tab (rounded hover wash, count as a pill):
`tabs: [{key, label, glyph?, count?, level?}]`, `current`,
`cursorIndex`; `selected(key)`. Labels never truncate: when the tabs don't fit, their padding tightens
first; if they still don't fit, the strip scrolls sideways (wheel or drag) with faded edges, and the
`current` tab is scrolled into view whenever it changes (and when the strip starts to overflow), so a page's ←/→
keys always land on a visible tab. Edges: like a bled `ListRow`, the first tab's glyph starts on the page's
content edge and the tab padding and hover wash reach out into the gutter (scrolled to the end, the last tab's
content ends on the right edge); the underline spans the current tab's content. Give it room to bleed: no
clipping parent right at its edges.
```qml
PageTabs { Layout.fillWidth: true; tabs: [{key: "live", label: "Live"}, {key: "crashes", label: "Crashes", count: 2, level: "warn"}]; current: page.tab; onSelected: function(k) { page.tab = k } }
```

## ButtonGroupLite

Compact segmented filter, 28 px (`compact` 24) pill track, focusable (←/→ pick), with a highlight that slides to the chosen option:
`options: [{value, label, glyph?, color?}]` (`color` tints that option's highlight and glyph), `value`;
`picked(value)`. (For forms, `qs.Ui` `ButtonGroup` also works.)

## Form controls: AppSwitch, AppTextField, AppSelect, AppNumberField, AppCheckbox

Themed drop-ins for the kit controls (`qs.Ui` `ToggleSwitch`, `TextField`, `Dropdown`, `NumberField`), which are
square when Hyprland rounding is 0. Each is 28 px tall (`compact: true`: 24), has hover, focus (an accent
ring) and disabled states, and keeps the kit control's API, so switching is a rename.

- **AppSwitch**: `checked`, `busy` (swallows clicks), `interactive`, `hasCursor`, `compact`; `toggled()`,
  `hovered(bool)`. A pill track (accent when on) with a round knob that slides. Space/Enter toggles when focused.
  With `interactive: false` (the row owns the click, or works) it is out of Tab's way and takes no click and no
  key. One that has the focus when that begins keeps it and its ring, so Space works again when the row is done.
  `rounded`, `cursorRing` (false) and `cursorPad` (0) remain for old call sites: drop the
  `Layout.leftMargin: cursorRing ? -cursorPad : 0` workaround when you switch.
- **AppTextField**: everything `qs.Ui TextField` has (`text`, `placeholderText`, `password`, `revealed`,
  `trailingPadding`, `accepted()`, validators…) plus `compact`, `error` (urgent border) and `leadingInset` /
  `trailingInset` (room for an icon drawn over it). `verticalPadding` no longer changes the height.
- **AppSelect**: `options` (strings or `{value, label, glyph?}`), `value`, `label` + `showLabel`, `placeholder`,
  `compact`, `hasCursor`, `rowHeight`, `popupRowHeight`; `changed(value)`, `hovered(bool)`; `open()`, `close()`,
  `toggle()`, `popupOpen`. The popup is a rounded panel; the chosen row is accent-tinted with a check.
- **AppNumberField**: `value`, `from`, `to`, `stepSize`, `label`, `fieldWidth`, `compact`, `field`; `modified(int)`.
  − and + buttons around the field; ↑/↓ step.
- **AppCheckbox**: `checked`, `text`, `compact`, `hasCursor`; `toggled()`. The whole row is the hit target.
```qml
SettingRow { title: "Notifications"; AppSwitch { checked: s.notify; onToggled: app.setSetting("notifications", !checked) } }
AppTextField { Layout.fillWidth: true; placeholderText: "Apple ID email"; onAccepted: sheet.submit() }
AppSelect { Layout.preferredWidth: Style.space(220); showLabel: false; options: page.devices; value: v; onChanged: function(v) { … } }
```

## FilterField

An `AppTextField` with a magnifier and a clear button (28 px; `compact` 24). `text`, `placeholder`, `field` (the AppTextField), `editing`, `compact`; `focusField()`, `clear()`; signals
`accepted(text)`, `cleared()`. Esc clears, and a second Esc hands focus back to the page.
```qml
FilterField { id: search; placeholder: "Filter apps" }
function focusSearch() { search.focusField() }
```

## EmptyState

`glyph`, `title`, `text`, `actionText` + `actionGlyph` (+ `actionKind`, default `primary`) → `action()`, `secondaryText` +
`secondaryGlyph` → `secondary()` (a ghost pill), `compact`, `level` (tints the glyph disc, an `IconBadge` of 64 px,
48 when compact).
```qml
EmptyState { Layout.fillWidth: true; glyph: Model.Glyph.phone; title: "No iPhone connected"
  text: "Plug it in with a USB cable and tap Trust on the phone."; actionText: "Pairing help"; onAction: app.openSetupStep("pair") }
```

## ErrorState

Plain-language error with a one-click fix. `app` (needed for the fix button), `error` (the helper error
object `{code, message, fix?: {label, page, step?, action?, url?}, detail?}`), or `message`; `title`,
`compact`, `banner` (slim inline strip), `bleed` (banner only: reaches `Theme.rowPadX` past the content edges like
`ListRow { bleed: true }`), `showRetry`, `retryText`, `fixKind` (the fix button's kind, "primary"; "secondary" where
the view has its primary button already, such as a step's own button above the strip); signals `retry()`,
`fixed(fix)`. The fix button says `fixed(fix)` first, then opens `fix.url` externally when present, else calls
`app.nav(fix.page, fix)`; a fix with neither goes nowhere and is for whoever hears `fixed`. A handler may take the
error away: the button still goes where it said.
"Show details" reveals `detail`, selectable. Fills and borders use `Theme.errorTint`. In a banner the error glyph
sits on the message's first line when the message wraps (everything is centred when it's one line); the message
takes the width the buttons leave and wraps anywhere, so a long unbroken error never runs under the button. In a
banner the glyph's ink starts at `Theme.rowPadX` and the message follows after `Theme.gapLg`. With `bleed: true`,
among a card's bleeding rows, the glyph stands in ListRow's `Theme.badgeSize` column, so it sits on the content edge
and the message on the rows' title x; on its own the glyph takes only its own width. A strip above plain rows that
don't bleed (RunPresetsSheet) stays without `bleed`: it would reach past the sheet's content edge.
```qml
ErrorState { Layout.fillWidth: true; app: page.app; error: svc.error; visible: svc.status === "error"; onRetry: svc.refresh() }
ErrorState { Layout.fillWidth: true; app: page.app; error: svc.error; banner: true }
```

## LoadingState / Skeleton / Spinner

```qml
LoadingState { Layout.fillWidth: true; text: "Asking Apple for your certificates…"; detail: "This can take about 10 seconds." }
Skeleton { Layout.fillWidth: true; lines: 4; rowHeight: Style.space(36); gap: Style.spacing.md }   // list placeholder
Spinner { size: Style.font.heading; running: true; color: Commons.Color.accent }
```
`Skeleton` also has `running` (the shimmer) and `Spinner` a `lineWidth`. Prefer `Skeleton` for lists and cards, so the layout doesn't jump when the data arrives.

## ProgressTrack

A pill meter (track `Theme.track`, fill at 0.85). `value` (0…1), `indeterminate`, `level` ("" = accent, ok, warn,
error), `color` (any fill colour, e.g. a category hue), `marker` (0…1: a thin line across the track, e.g. a
limit), `label` (left caption), `trailing` (right caption), `thickness` (5 px).
```qml
ProgressTrack { Layout.fillWidth: true; value: ev.fraction; label: ev.detail; trailing: Model.formatDuration(ev.eta) + " left" }
```

## StepRow

A wizard step. Props: `number`, `title`, `description`, `stepState`
(`done|missing|running|failed|update|pending|optional|skipped`; `update`: works as it is and a newer tested version
is ready, drawn with an accent disc and a download glyph), `meta` ("≈ 900 MB · 3 min"), `actionText`,
`actionGlyph`, `actionKind` (auto: primary when missing or failed), `actionEnabled`, `actionBusy`
(default `stepState === "running"`), `progress` (-1 hides it), `progressIndeterminate`, `progressText`,
`progressTrailing`, `errorText`, `expanded`, `hasCursor`, `extra` (more controls under the description);
read-only `logCount`; signals `action()`, `hovered(bool)`, `toggled(expanded)`.

The log is fed imperatively (it keeps the last 400 lines): `setLog(lines)` replaces it, `appendLog(text)` adds
a line, `clearLog()` empties it. With `app.setup`, load `svc.logLines(id)` once, then follow its
`stepLog(id, text)` and `stepLogCleared(id)` signals (`""` = every step), as `SetupPage.qml` does.
```qml
StepRow {
  Layout.fillWidth: true
  number: index + 1; title: s.title; description: s.description; stepState: s.state; meta: s.meta
  actionText: s.state === "done" ? "Repair" : "Install"; actionGlyph: Model.Glyph.download
  progress: s.progress === undefined ? -1 : s.progress; progressText: s.detail
  errorText: s.error ? s.error.message : ""
  Component.onCompleted: setLog(svc.logLines(s.id))
  onAction: svc.install(s.id)
}
```

## LogView

Fast, bounded, monospace log list. Feed it with `lines: [...]` (declarative) or `append(text, level?, meta?)`
/ `appendMany(arr)` / `clear()` (streams; batched every 80 ms, keeps the last `maxLines`, default 5000).
Props: `follow`, `paused`, `wrap`, `showToolbar` (filter field, All/Warnings/Errors, pause, follow, copy,
clear), `toolbarExtra` (your own toolbar items), `showMeta` (left column from `meta`, e.g. the process
name), `filter`, `levelFilter` (`""|"info"|"warn"|"error"` = minimum level), `emptyText`, `showEmpty` (default
true; false hides the built-in "Nothing logged yet." / "No lines match the filter." note, for a caller that shows
its own `EmptyState` for both cases, as LogConsoleTab does); read-only
`count`, `shownCount`; `text()`, `copyAll()`, `scrollToEnd()`; signals `lineCopied(text)` (on a
double-click), `copiedAll(n)`. The level is guessed from the text when omitted. Its buffers are appended and
trimmed in place (never copied per flush), like LogSyslogView's.
```qml
LogView { id: log; Layout.fillWidth: true; Layout.fillHeight: true; onCopiedAll: function(n) { app.toast("Copied " + n + " lines") } }
Connections { target: app.device; function onDaemonEvent(name, data) { if (name === "syslog") log.append(data.message, data.level, data.process) } }
```

## Sheet

In-window modal for forms (sign-in, 2FA, pickers). Declare it anywhere in your page; it lifts itself
into the window overlay, so the scrim covers the whole app. Props: `title`, `subtitle`, `glyph`, `opened`,
`dismissible`, `busy` (progress strip, blocks dismissal), `preferredWidth`, `footer` (buttons, right
aligned). Body children go into a ColumnLayout. `open()`, `close()`; signals `shown()`, `closed()`.
The header is the shared `SheetHeader` (40 px badge, title, subtitle, close button); the footer is a row at the
right content edge, buttons `Theme.buttonGap` apart: put the primary button last. Padding is `Theme.sheetPadding`
everywhere, the panel `Theme.radiusLarge` with a hairline border, and it opens with a 12 px rise and a 0.98 → 1
scale on `Theme.durSlide`/`Theme.ease`. `margin` (40 px) is the least room kept around it on a small window.
Esc, the close button or a scrim click dismiss it. Wheel and hover over the scrim or the panel stop there, so
the page behind never scrolls or highlights while a sheet is open.
```qml
Sheet {
  id: signIn
  title: "Sign in to Apple ID"; subtitle: "Your password is sent only to Apple."; glyph: Model.Glyph.apple
  busy: svc.signingIn
  AppTextField { id: email; Layout.fillWidth: true; placeholderText: "Apple ID (email)" }
  AppTextField { id: pw; Layout.fillWidth: true; placeholderText: "Password"; password: true; onAccepted: go() }
  footer: [ ActionButton { text: "Cancel"; kind: "ghost"; onClicked: signIn.close() },
            ActionButton { text: "Sign in"; kind: "primary"; onClicked: go() } ]
  onShown: email.forceActiveFocus()
}
```

## ConfirmHost / ToastHost / ShortcutSheet / Sidebar / Host

Hosted by `shell.qml`. Pages use them only through `app.confirm(...)`, `app.toast(...)` and
`app.shortcutsOpen`. `Host` (singleton, `core/Host.qml`) is the overlay registry: `Host.depth > 0` means an overlay owns
the keyboard. `Host.covers(item, Host.top)` is true while an overlay is open and `item` isn't inside it;
`ActionButton`, `IconButton` and `RunSplitButton` use it to hide their tooltips under a confirm dialog or sheet
(the pointer hasn't moved, so their hover would otherwise keep the tooltip up over the dim layer). Do the same for a
hand-made `PanelToolTip`.

- **PageSlot** (`components/common/PageSlot.qml`): the Loader around each page in `shell.qml`. Only with `keys` (the page
  is on screen and no overlay is open) can anything in the page have the keyboard focus, and never something that isn't
  visible. The field that had it gets it back after a dialog or sheet, not after another page. A page needs nothing for this, and must not rely on `visible` alone.
- **ConfirmHost** is the Sheet's panel and `SheetHeader` without the close button, with the buttons at the right
  edge (Cancel, then the answer). `destructive` makes the badge, the border and the confirm button urgent.
- **ToastHost**: a stack at the bottom right. Each toast is a card (`Theme.radius`, hairline; urgent border for
  errors): a level `IconBadge` centred on the text, the text (bold over a dim `body` when there is one) and an
  optional action. Toasts slide in from the right and fade and slide out. See `app.toast` above.
- **ShortcutSheet** lists `Model.SHORTCUTS` by `group`, with a "Pages" grid (1–9) after the first group, every key
  as a `KeyCombo`. The keys sit in one shared column, as wide as the widest single alternative, so every
  description starts at the same x; the first keycap row and the first text line share a centre line. Two
  balanced columns when there is room, one otherwise; it scrolls (scrollbar, fade at the bottom) on a small window.
  `currentPage` (shell.qml passes `app.page`) marks that page's group "This page". A new shortcut goes into
  `Model.SHORTCUTS` in the same change as its key handler.
- **Sidebar**: the current page is a rounded accent-tinted tile (no edge bar), Settings sits under a hairline, and
  the footer's `?` is a `Keycap` on the nav icons' column.
- **SheetHeader**: the header of Sheet, ConfirmHost and ShortcutSheet. Props: `glyph`, `tint`, `glyphColor`,
  `title`, `subtitle`, `closable`, `closeEnabled`, `closeTip`; signal `closeRequested()`. A one-line title centres
  on the 40 px badge; the close button is centred on the badge and its X's ink meets the content's right edge.
- **Keycap**: one key as a keycap (rounded, hairline border, subtle fill, a 1 px heavier bottom lip, monospace
  caption). Props: `text`, `compact` (18 px instead of 20), `hot` (brighter, for hover or the cursor). Every key the
  UI shows uses it.
- **KeyCombo**: a shortcut string as keycaps. `"Ctrl+Tab"` (or `"Ctrl Tab"`) joins caps with a faint `+`; `"j k"`
  sets them side by side; two spaces (or `" / "`) separate alternatives with a faint `/`; `"1 – 9"` is a range.
  Props: `keys`, `compact`, `hot`; read-only `stacked`, `widestAlternative`. Given a `width` too narrow for one
  line, the alternatives stack one per line on the left edge, without the `/`.
  ```qml
  KeyCombo { keys: "Ctrl+PgDn  Ctrl+PgUp"; compact: true }
  ```

## Also available from qs.Ui

`SearchableDropdown`, `MultiSelect`, `PanelSeparator`, `PanelToolTip`, `CursorSurface`, `BorderSurface`. The kit's
`Button`, `ButtonGroup`, `TextField`, `NumberField`, `Toggle`, `ToggleSwitch` and `Dropdown` exist too, but pages
use ActionButton, ButtonGroupLite, `SettingRow` + the App* form controls instead (they stay rounded when Hyprland's
rounding is 0 and share the app's heights and focus ring). See `/usr/share/omarchy/shell/Ui/*.qml`. Don't use `KeyboardPanel`,
`PopupCard`, `Panel` or the bar widgets (they are layer-shell only).

---

## More components and app-wide features

- **QuietNote**: slim, left-aligned "nothing here yet" line for small dashboard sections where a full
  `EmptyState` would outweigh the lists beside it. Props: `glyph`, `title`, `text`, `level` (tints the glyph).
  The glyph is centred on the title's first line. `title` and `text` are both optional (a text-only note has no
  empty title line).
  ```qml
  QuietNote { Layout.fillWidth: true; glyph: Model.Glyph.hammer; title: "No builds yet"; text: "Builds you run show up here." }
  ```
- **ListRow**: read-only `narrow` (width < 560 px). Narrow rows move `meta` under the subtitle so the title
  keeps its room; wide rows elide `meta` at 35 % of the row. Hide optional trailing items with `!row.narrow`.
- **StepRow**: read-only `narrow` (width < 560 px). The action button and `meta` drop under the description
  instead of squeezing it.
- **LogView**: the toolbar wraps onto two rows below ~640 px (the line count hides). `copyAll()` and the
  double-click copy pipe text to `wl-copy` over stdin (no 128 KB argv limit).
- **Sidebar**: `compact` (icons only, tooltips, status dots). shell.qml turns it on below 920 px of window width.
  A service's `summary.quiet` draws its `badge` as a grey count (Badge's shape in `Theme.faint`, `summary.tip` as its
  tooltip) for news that isn't a problem: Toolchain shows waiting updates this way, only while nothing needs fixing.
  Compact mode leaves quiet badges out.
  While `app.watch` watches a project, the Projects entry also shows a small eye (`Style.font.bodySmall`, after the
  label; in compact mode a caption-sized one in the icon's bottom corner): `Theme.faint` while it waits, accent while
  it starts or compiles, `urgent` after a failed compile. Its tooltip names the project and the state. While it
  shows, the entry's "Last build failed" dot or badge is left out (the red eye already says so).
- **Deep links**: `app.navLink(link, tab?)` accepts `"logs"`, `"logs:crashes"`, `"logs/crashes"` or an alias
  that implies a tab (`"crashes"`). IPC: `nav <page[:tab]>` and `navTab <page> <tab>`; the launcher passes its
  argument through, so `ios-studio crashes` opens Logs → Crashes. Pages read the tab from `params.tab`.
  A third segment is the action: `device:screen:mirror` opens the Screen tab and starts the live view.
- **Demo mode** (`ios-studio --demo[=ready|expiring|fresh]`, env `IOSSTUDIO_DEMO`): the helper answers from
  `helper/iosstudio/demo/demo.py` and the daemon is `helper/iosstudio/device/demo/daemon.py` (a made-up iPhone, account and projects; no side
  effects). AppState then uses `app.demoDir` (`$XDG_RUNTIME_DIR/ios-studio-demo/`, else `/run/user/<uid>/…`) for settings, state and cache. Use it for
  screenshots so no personal data shows.
- **PerfChart**: one metric over time (Performance tab). `title`, `unit`, `note`, `series: [{key, label, color?,
  dashed?}]`, `stacked` (areas in categorical colours from `categorical(i)`: fixed OKLCH hues at a lightness for the
  theme's mode), `samples` + `revision` (bump it to repaint), `t0`/`t1` (unix s), `events` (markers), `hoverTs` and
  `hoverAt(ts)` for a crosshair shared across charts, `yFloor`, `yFixed`, `zeroBase` (false: the axis starts near the
  lowest value), `decimals`, `gapS` (longer gaps break the line), `plotHeight`. One y-axis, and a legend for two or more series.
  ```qml
  PerfChart { title: "Network"; unit: "KB/s"; series: [{ key: "netRx", label: "In" }, { key: "netTx", label: "Out", dashed: true }]
    samples: view.samples; revision: view.revision; t0: view.t0; t1: view.t1; hoverTs: view.hoverTs; onHoverAt: function(ts) { view.hoverTs = ts } }
  ```
- **DevicePerformanceView**: the iPhone page's Performance tab (`app`, `active`). It keeps its own state (the `metrics.*`
  session, samples, events and stats) and reattaches to a running session, including one an AI agent started.
  Its work (the app list, `metrics.list`, the clocks) starts when `active` turns true; hidden, the app picker
  keeps its last list instead of re-sorting on every app change. Its Deeper checks (hitches, launch profile, leaks)
  are three equal columns with their buttons on one line at the bottom; a button that can't run yet says why
  beside it ("Start measuring first").
- **DevicePhoneFrame**: a drawn iPhone that shows a screenshot or mirror frame. Props: `source` (file URL),
  `live` with `liveLabel` (the corner marker, e.g. `"REC 0:12"`), `dimmed`, `rotationSteps`, `glyph`,
  `placeholder`, `screenAspect` (default the iPhone 17 Pro's), `clickable` + `clicked()`, `mirrorService`
(set it to `app.device`: the frame then counts as a mirror viewer while visible, and DeviceService pauses the
live mirror when no frame can be seen). Frames are double-buffered: the next one decodes in a hidden `Image` and they swap
  once it's ready, and a frame that arrives while one is still loading replaces the queued one. The rounded
  mask is one layer effect on the container. `frameShown(url)` fires for every frame shown; pass it to
  `app.device.ackFrame(url)` so the daemon doesn't send faster than the window can draw. `highlight`
  (`{x, y, w, h}`) outlines part of the screen in an accent box, and `highlightSpace` (`{w, h}`) is the whole
  screen; both are in the iPhone's points. The box is mapped onto the image as shown (cropped to fill the glass)
  and turns with it. Nothing is drawn without an image, a highlight or a space, so a missing size never gives a
  misplaced outline.
  ```qml
  DevicePhoneFrame { source: app.device.screenSource; live: app.device.mirroring; mirrorService: app.device
                     highlight: inspector.highlight; highlightSpace: inspector.space
                     onFrameShown: function(url) { app.device.ackFrame(url) } }
  ```
- **DeviceScreenView**: the iPhone › Screen tab: the live view (Smooth, Screenshots or AirPlay through UxPlay),
  the frame rate it reaches, recordings and stills. State and actions are on `app.device`: `mirrorMode`,
  `mirrorActive`, `measuredFps`, `mirrorNotice`, `recording`, `setMirrorMode()`, `startRecording(maxSeconds)`,
  `stopRecording()`, `dismissRecording()`. The settings keys `mirrorMode` and `mirrorView` remember the choice.
  Beside the phone, `PageTabs` switch `pane` between `"view"` (Live view: all of the above), `"elements"` and
  `"audit"` (a `DeviceInspectView`, with counts on the tabs) and `"compare"` (a `ScreenshotCompareView`; the deep
  link `device:screen:compare` opens it). While inspecting, the phone outlines the inspector's
  cursor row. `handleKey(action)` and `focusFilter()` are DevicePage's hooks into the inspector (it calls them on the
  Screen tab: `j`/`k`, Enter, `/`), and `devModeHelp()` asks the page to open the Developer Mode sheet.
  `active` (the tab is showing) gates the UxPlay check (`CommandCheck`).
- **DeviceInspectView**: Screen › Elements and Audit (`app`, `section`: `"elements"` or `"audit"`,
  `availableHeight`: the lists scroll inside it so the phone stays beside them). Elements calls `ui.tree`, filters
  by label, value, role, identifier or hint, and presses the cursor row with `ui.press` (Press button or Enter),
  then shows what changed and reads the screen again. Audit calls `ui.audit` and groups the issues by type, most
  frequent first; an issue whose `details.elementId` is in the last read links to that row (`revealElement(id)`
  and the `showElements()` signal switch the pane). `highlight` is the cursor row's frame (an audit issue's own
  frame, else its element's) and `space` the screen size in points: ui.tree's `screen`, else the size of the
  screenshot each read takes, divided by the iPhone's scale. `no-app-in-front` shows as an empty state, Developer
  Mode off as a blocked state with `devModeHelp()`. Both reads are view-local `Resource`s (`treeStatus` /
  `auditStatus` are their last outcome; a read already on its way isn't started twice). When no element has a frame (iOS 27.3), the footer says rows
  can't be outlined. `handleKey(action)` (`up`, `down`, `home`, `end`, `activate`) and `focusFilter()`.
  ```qml
  DeviceInspectView { app: root.app; section: "elements"; availableHeight: phone.height - y
                      onDevModeHelp: root.devModeHelp(); onShowElements: root.pane = "elements" }
  ```
- **DeviceInspectRow**: one row of those lists, on `CursorSurface`: `glyph`, `glyphColor`, `title` (`titleMuted`
  for a placeholder such as "No label", `titleLines` for audit messages), a dim `value` after it, and `secondary`
  under it. `pressable` adds a Press button on the cursor row (its room is always kept, so the text doesn't shift;
  `pressBusy`, `pressEnabled`, `pressTooltip`, signal `pressRequested()`). `clickable` makes the row a link with a
  chevron on the cursor row (`clickTooltip`, `clicked()`). `hovered(bool)` moves the view's cursor; `hasCursor`
  draws it.
  ```qml
  DeviceInspectRow { glyph: Model.Glyph.tap; title: "Sign in"; secondary: "Button · loginButton"
                     pressable: true; onPressRequested: view.press(el) }
  ```
- **ScreenshotCompareView**: Screen › Compare (`app`). A project (AppSelect over `app.projects.items`: the
  `compareProject` setting, else the last build's project, else the first) and a screen name (AppTextField; the
  project's baselines are listed below it as `ListRow`s, a click picks the name, the bin deletes). Compare takes a
  screenshot with `app.device.screenshot()` and calls `screenshots compare`; Save as baseline / Replace baseline
  takes one and calls `screenshots save` (replacing asks first). The result: a verdict `StatusPill` (Same ok,
  Changed and Size mismatch warn, No baseline info) with the diff % and the threshold, a line with the number of
  changed areas and the ignored status bar, then baseline | current | diff in three equal `ScreenshotDiffPane`s,
  and Accept as new baseline (`screenshots save` with the compared `current_path`, confirms when it replaces one)
  and Delete baseline (`screenshots delete --confirm` after `app.confirm`). The list is read when the pane is
  shown and after every save or delete (a view-local `Resource`, reset when another project is picked; a failed
  reload shows an error banner over the old list); nothing polls. Every image reloads after a save (`revision`).
  `setName(name)` fills the name field. Disabled buttons say why (no iPhone, no project, no name, busy).
  ```qml
  ScreenshotCompareView { app: root.app }
  ```
- **ScreenshotDiffPane**: one image of that comparison: `title`, `detail` (caption, e.g. the size), `path` (local
  file), `revision` (bump to reload a file rewritten in place; the Image has `cache: false` and a `?v=` query),
  `imageSize` (`{w, h}` pixels; with it the image is decoded at about the cell's size instead of full size), `regions` (`[{x, y, w, h}]` pixels, outlined in the warn colour, at least 6 px on
  screen, grown outward by the stroke plus a small gap so it never touches the change), `maskedTop` (pixels at the top that are shaded as ignored), `placeholder` + `placeholderGlyph` (no
  `path`), `cellHeight` (set by the caller so the panes match). The image keeps its aspect ratio and is centred;
  a click opens it with `xdg-open`.
  ```qml
  ScreenshotDiffPane { title: "Current"; path: r.current_path; imageSize: { w: r.width, h: r.height }
                       regions: r.regions; maskedTop: r.masked_top; cellHeight: panes.cellH }
  ```
- **CommandCheck** (singleton): whether a program is on PATH. `check(name)` runs `command -v` once at a time per
  name; `found[name]` is `true`/`false` (absent until checked). Found stays found for the session; missing is
  checked again on the next `check()`. Call it when the view that needs it is shown.
  ```qml
  readonly property bool hasUxplay: CommandCheck.found.uxplay === true
  onActiveChanged: if (active) CommandCheck.check("uxplay")
  ```
- **DeviceRecordingPreview**: a muted, looping player for a finished recording (`source`: file URL). It imports
  QtMultimedia, so load it through a `Loader`; without qt6-multimedia the Loader fails quietly and the view
  leaves the preview out. It pauses while hidden and resumes when shown again.
- **SettingRow**: preference row with `title`, `description`, `glyph`, `note` + `noteLevel` (a coloured line
  under the description) and `separator`. Its children are the control on the right.
  ```qml
  SettingRow { title: "Notifications"; description: "Tell me when a build finishes."
    AppSwitch { checked: app.settings.notifications; onToggled: app.setSetting("notifications", !checked) } }
  ```
- **AccountSignInSheet**: the Apple ID sign-in sheet (email and password, 2FA code, team picker), driven by
  `app.account`'s sign-in flow. Props: `app`; `begin(email?)`; signal `signedIn(status)`. The password stays in
  the sheet's memory and goes to the helper over stdin.
- **AccountRevokeWarning**: explains why one Apple ID on two computers revokes the other's certificate.
  Props: `compact`, `expanded`.
- **ProjectCard**: one project on the Projects page. Props: `project`, `svc` (`app.projects`), `hasCursor`,
  `expanded`, `sameName` (another listed project has this name, from `Model.sharedNames`: the folder line, always
  on the card as `displayPath` elided in the middle, then reads dim instead of faint); read-only `narrow`. The folder
  keeps up to 220 px before it elides; the editor hint after it gives way first. Run is the main action; every other action is in the ⋮ menu (ProjectActionsMenu). `openMenu()` opens it (the page's `m` key on the highlighted card), `toggleMenu()` opens or closes it; `checkOpen` (the warnings chip toggles it) shows the ProjectCheckView issues under the card. Signals `run()`, `buildIpa()`,
  `checkBuild()`, `renew()`, `openEditor()`, `openFolder()`, `removeFromList()`, `toggleAutoRenew()`,
  `openBuildSettings()`, `editPresets()` (Edit presets… in Run's menu, or ⋮ › Project › Run presets), `showBuild()`,
  `hovered(bool)`; read-only `blocked` (a generated project its build settings don't allow yet) and `runPreset` (the
  selected preset's name, from `svc.selectedPreset(project)`). Run is a RunSplitButton; a selected preset shows as
  a faint "Runs with <name>" after the bundle ID, which elides before the bundle ID does. It asks
  `svc.checkSoon(project)` for a project check when it appears, gets the cursor or expands, and shows a
  ProjectCheckView below the details. It also asks `svc.editorStatusSoon(project)` once when it appears; read-only
  `editorHint` is the helper's `hint` while the project isn't ready for completion ("Build once to enable
  completion"), shown faint with a file glyph at the end of the folder line (on its own line under it on a narrow
  card). Nothing shows when it's ready. Editor setup itself is machine-wide (Settings › Code editor), so the card has
  no editor button and its right cluster stays as it is. Watch mode: prop `watchSvc` (`app.watch`), read-only
  `watchState` (`watchSvc.forProject(project)`) and `watchInfo` (`watchSvc.label(…)`); signal `showProblems()`. While
  the project is watched, a WatchStateLabel takes the place of the title row's last-build pill (the "Building…" pill
  still wins during a manual build) and the project name keeps up to 140 px before it elides. The toggle itself
  lives in Run's menu, so nothing is added to the right cluster. Format and lint: the ⋮ menu's Code group has Format project… and Lint
  project; signals `formatProject()` (the page opens ProjectFormatSheet) and
  `lintProject()` (the page calls `svc.showLint` and opens the drawer on Problems). Read-only `lintEntry`
  (`svc.lintFor(project)`): Lint project spins while it runs, and `lintTip` adds the last count and when.
  `F` / `L` on the page do the same for the highlighted card. Packages: the Code group has Packages… (after Lint project);
  signal `managePackages()` (the page opens ProjectPackagesSheet). `P` on the page does the same.
  Unit tests: the Build group has Run tests (after Check build); signal `runTests()` (the page opens ProjectTestsSheet and starts
  a run). Read-only `testsSvc` (`svc.app.tests`), `testsRunning` and `testsTip`; disabled, with the reason, while this
  project builds. `T` on the page does the same.
  App icon: the Project group has Set icon…; signal `setIcon()` (the page opens ProjectIconSheet). The card's icon loads with
  `cache: false`, so a new icon at the same path shows after the refresh.
  Debug in editor: prop `debugSvc` (defaults to `svc.app.editorDebug`), read-only `debugEntry`, `debugLive`,
  `debugBlocker` (no bundle ID, no iPhone) and `debugTip`. The Build group has Debug in editor ( disabled
  with the reason in its tooltip while a bridge runs or it can't start, spinning while it starts). An
  EditorDebugBar under the details shows the bridge's state, also on a collapsed card.
- **EditorDebugBar**: debug in editor's state on a project card, a slim strip (raised surface; green-tinted while
  the editor is attached, red with the error's fix button and Try again on an error). Props: `app` (for the fix's
  `app.nav`), `entry` (`app.editorDebug.forProject(project)`); signals `stop()`, `dismiss()`, `retry()`. The glyph
  (spinner while starting or stopping, else the bug) sits on the text's first line; the text wraps. Stop while it
  runs, a close button after it ended. The helper's notices follow, one small line each at the text's indent. Below
  600 px an error's buttons drop under its message.
- **EditorDebugService** (`app.editorDebug`, `services/EditorDebugService.qml`): the `debug editor --project P`
  bridges, at most one per project, each its own Stream. `entries` (path → entry), `forProject(p)`, `label(e)` →
  `{level, text, detail, tip, live}`, `isLive(p)`, `start(p)`, `stop(p)` (`{"cancel": true}` on stdin; a 20 s
  safety kill), `toggle(p)`, `dismiss(p)`, `checkRunning()`. An entry is `{path, name, state: starting | ready |
  attached | detached | stopping | ended | error, step, owned, bundleId, port, pid, launched, configName, editors,
  notices, error, ended, attached, killed, helperPid, at}`; the state machine is `Model.editorDebugEvent` (tested in
  `tests/qml/tst_editor_debug.qml`). It asks `debug editor-status` once at start-up, so a bridge another process
  runs shows too (`owned: false`; asked again every 15 s only while one shows and the window is focused; Stop sends
  its helper SIGTERM). An ended bridge leaves the card after 20 s; an error stays until dismissed or retried. Its
  own streams get `{"cancel": true}` when the app quits. See [features/editor-debugging.md](features/editor-debugging.md).
- **Hot reload on the project card**: ProjectCard's prop `hrSvc` (defaults to `svc.app.hotReload`), read-only
  `hrSetting`, `hrEntry`, `hrOn`, `hrSwitching`, `hrBlocker` and `hrTip`. The chip row has a "Hot reload" ProjectChip
  (flash glyph, lit while on, the tooltip says what a click does; `H` on the page toggles the highlighted card). It
  flips at once and spins while `enable`/`disable` runs. HotReloadBar follows
  EditorDebugBar under the details, also on a collapsed card; HotReloadStubNote shows while it's off in mode stub.
- **HotReloadBar**: a project's hot reload session, a slim strip like EditorDebugBar (raised surface; green-tinted
  for a moment after a reload, red on a failed reload or a failed start). Props: `app`, `project`, `svc`
  (`app.hotReload`), `startBlocker` (why Start can't run, shown as the disabled Start's tooltip). Reads
  `svc.label(project)` (`Model.hotReloadLabel`). One row: the flash glyph, a StatusPill with the state ("Building
  35%", "Installing", "Opening", "Watching", "Reloading", "Reloaded", "Paused", "Reload failed", "Stopped", "Not
  running"; its slot is at least as wide as "Reloading", so the text stays put on each save), the line ("Reloaded
  ContentView.swift · 1.6 s · 12:04:31 · 5 s ago", ticking every second only while the window is focused) and a
  detail line, then the buttons: the error's fix (primary; hot reload's own fix actions run in the service),
  Pause/Resume (disabled with the reason until the session watches), Stop, or Start when nothing runs, and a close
  button on a stopped or failed-to-start bar. Under it: the build's ProgressTrack, a failed reload's blockers (≤ 3,
  `file:line` opens the editor at the line, "and N more" counted from `blockersTotal`), the first compiler
  error, and the session's notice (one small line with its fix). Below 640 px, in every state, the buttons go
  under the text and the blockers. The top row keeps a two-line minimum, so Watching, Reloading and Reloaded
  have one height; a failed reload puts "Still watching" next to its first place. Stop shows while a session of
  ours is still starting (before its first snapshot), with the pill "Stopping" after a click. Blockers don't
  rebuild on the clock's tick.
- **HotReloadStubNote**: one faint line when hot reload is off but views still `import HotReload` (mode stub): the
  files (`Model.hotReloadFileNames` of `importedBy`) and Clean up (signal `cleanUp()`; the card calls
  `app.hotReload.cleanUp(project)` and passes `busy` while its entry's action is `cleaning`). Its glyph uses the
  bar's inset and glyph column, so the two line up.
- **HotReloadService** (`app.hotReload`, `services/HotReloadService.qml`): one `hotreload run --project P [--udid U]
  [--preset NAME]` Stream per project and its latest snapshot. `entries` (path → entry), `settings` (path →
  `{enabled, mode}` from `hotreload status`), `setting(p)`, `isOn(p)`, `forProject(p)`, `label(p, nowMs)`,
  `isLive(p)`, `liveCount`, `startBlocker(p)` (no bundle ID, generated xtool.yml not allowed, no iPhone, this
  project building), `importedBy(p)`. Actions: `setEnabled(p, on)` / `toggle(p)` (on: `enable`, then `start` when
  nothing blocks it; off: our stream gets `{"cancel": true}`, then `disable`, which also stops a session someone
  else runs), `cleanUp(p)` (mode stub: `disable` again, action `cleaning`; a toast names the files that still
  import HotReload), `start`, `stop` (also while our session starts, before its first snapshot), `restart` (stop, then start once it ended), `pause` / `resume` (`{"cmd": "pause" |
  "resume"}` on our stream's stdin, else `hotreload pause|resume`), `runFix(p, fix)` (actions `hot-reload-start`,
  `-stop`, `-restart`, `-enable`; other fixes navigate), `dismiss(p)`, `refresh()`. An entry is `{path, name, owned,
  action: "" | enabling | disabling | cleaning | starting | stopping | pausing | resuming, error, errorAction, session,
  at}`;
  the state machine is `Model.hotReloadEvent` (tested in `tests/qml/tst_hot_reload.qml`). `hotreload status` is a
  Resource (ttl 10 s): asked at start-up, when the window gets focus, when the Projects page opens and after a stop;
  sessions another process runs show with `owned: false` and are asked again every 4 s only while one runs and the
  window is focused. A switch flipped here wins over the status only until a status fetch that started after the
  change answers, whatever it says (fetches are numbered; `Model.hotReloadReconcile`, tested in
  `tests/qml/tst_hot_reload_reconcile.qml`), so a change an agent or the helper made shows on the card; a local
  change asks for a fresh status at once. A pause or resume the session doesn't confirm within 6 s frees that
  project's buttons again. A failed reload or a
  session that ends with an error sends a desktop notification while the window isn't focused. Its own streams get
  `{"cancel": true}` when the app quits (the session also stops when its parent goes). The Projects page handles the
  same fix actions as deep links (`{action: "hot-reload-restart", path}`). See
  [features/hot-reload.md](features/hot-reload.md).
- **RunSplitButton**: a project's `[▶ Run | ▾]` split button. Props: `project`, `svc`, `disabled` (blocks only the
  Run part; the menu stays usable), `tooltip`; read-only `presets`, `selected`, `rows`, `popupOpen`; `openMenu()`,
  `closeMenu()`, `pick(i)`; signals `run()`, `editRequested()`. The chevron opens a menu right-aligned under the
  button: Default (no preset), each preset (a check on the selected one, its language or `Model.presetSummary`
  beside it) and Edit presets… (New preset… when there are none). Picking a preset calls `svc.selectPreset`.
  `j`/`k` or the arrow keys move, Enter picks, Esc closes. With `watchSvc` (`app.watch`) the menu ends, under a
  hairline, with Watch for changes (a check while on; detail "compile on save", or "instead of <project>" when
  another one is watched) and Run after a clean compile (detail `watchSvc.autoRunBlockerShort` when it can't).
  `watchBlocker` (a short reason, "" = allowed) greys out Watch for changes; greyed rows stay in the menu, faint,
  with their reason in the detail column, and don't react to a click. Rows take clicks with a MouseArea, and the
  menu's background swallows the rest, so a click never also reaches what lies under the (non-modal) menu: a
  TapHandler only grabs passively. ToastHost dismisses toasts the same way. These two rows close the menu and call
  `watchSvc.toggle(project)` / `watchSvc.setAutoRun(project, on)`; the cursor opens on the preset rows, never on them.
- **TestService** (`app.tests`, `services/TestService.qml`): unit tests on this computer (helper `test`,
  `helper/iosstudio/features/testing/`). One `test run --project P [--filter F]` Stream per project, so several projects
  can test at once; a run keeps going when the sheet closes. `forProject(p)` → the run entry or null (`{path, name,
  state: "running" | "done", filter, steps, step, counts: {finished, passed, failed, skipped}, ok, error, result,
  startedAt, endedAt, cancelling, rev}`), `isRunning(p)`, `results(p)` → `{failed, skipped, passed, passedTotal,
  libraries, diagnostics, log}`, `logTail(p)`, `start(p, filter)`, `cancel(p)` (`{"cancel": true}`, then the process
  is stopped after 3 s), `forget(p)`. `info` is a Resource with `test info` for `infoPath`; `loadInfo(p)` asks it (the
  sheet does when it opens, and a run asks again when it ends), nothing loads by itself. `viewing` is the project the
  sheet shows: its runs don't toast, other runs toast their outcome. Signal `finished(path, ok)`. A run that ends with
  failing tests or compile errors goes to `app.projects.showTestRun`. Bounded: 2,000 result rows (failures first),
  200 log lines and 200 problems per run, the newest 8 finished runs; live counts reach the UI at most every 120 ms.
  See [features/unit-tests.md](features/unit-tests.md).
- **ProjectTestsSheet** (components/projects/): the Unit tests sheet ("Unit tests · <name>"). Props: `app`, `svc`
  (`app.projects`); `openFor(project, startRun)` (`true` starts a run unless one runs); signal
  `showProblems(project)` (the page opens the build panel on Problems). `view` is `Model.testSheetState(run,
  infoStatus, info)`: `loading`, `idle`, `running` (the three steps, pending ones faint, with the finished count),
  `passed`, `failed`, `no_match`, `build_failed` (the compile problems as BuildDiagnosticRows), `no_tests`
  (EmptyState with Open in editor and Check again), `host_unsupported` (an amber box and the imports as rows),
  `cancelled`, `toolchain`, `error`, `info_error` (ErrorState). The filter field (Enter runs) hides in the states
  where it can't help. Results are a ListView of TestResultRows that takes what the window leaves (space(160)–space(420)).
  Footer: Close, Run failed only (`Model.testFailedFilter`), Run tests / Run again, Cancel while running. Blocks start
  at the header glyph's ink (`inkInset`), as in ProjectFormatSheet. Also opened by the page param `{action: "test", path}`.
- **TestResultRow** (components/projects/): one row of the sheet's results, with BuildDiagnosticRow's insets, glyph
  column and gap. `kind`: `failed` (error glyph, name, suite, the library when `showLibrary`, the message, `file:line`
  relative to `projectPath`; a click opens the editor at the line), `skipped`, `passedGroup` ("12 passed" with a
  chevron; `count`, `open`) and `passed` (indented, with its time). Props: `kind`, `test`, `count`, `open`,
  `projectPath`, `showLibrary`, `hasCursor`; signals `clicked()`, `hovered(h)`.
- **WatchStateLabel**: watch mode's state on a project card: a glyph and small text in the quiet StatusPill style
  (level colour, `Theme.dim` for info, spinner glyph for busy) that elides and is clickable (underlined on hover,
  `PanelToolTip` with the detail). Props: `info` (`{level, glyph, text, tip}` from `app.watch.label(w)`); signal
  `clicked()`.
- **WatchService** (`app.watch`, `services/WatchService.qml`): watch mode (compile on save, `helper/iosstudio/features/watch/`). One
  watcher per user. The service follows `<runtime dir>/watch.json` with a FileView (re-read every 2 s while the
  window is focused; `watch status` every 15 s only to catch a crashed watcher), so a watch an agent started shows
  too, and runs `watch run --project P [--auto-run]` as a Stream for a watch it starts (the stream keeps the watcher
  alive; `{"cmd": "stop"}` on its stdin stops it). `current` is `null` or `{path, name, state, autoRun, owned, pid,
  seq, message, reason, changed, progress, last: {id, ok, errors, warnings, duration, time, logFile, diagnostics,
  errorMessage}, run, mode, modeReason}`; `active`, `state` ("off" when nothing is watched), `busy` (`starting` /
  `stopping`), `now` (ticks every 5 s while active and focused). `forProject(p)` (also while starting),
  `isWatching(p)`, `start(p, autoRun)`, `stop()` (an agent's watch through `watch stop`), `toggle(p)`,
  `setAutoRun(p, on)` (changes the running watcher through `watch run --detach`, no restart), `showLast()`,
  `autoRunBlocker` / `autoRunBlockerShort` (no iPhone, no Apple ID), `label(w)` → `{level, glyph, text, tip}`. Each
  new `lastBuild` goes to `app.projects.showWatchBuild(…)` with the full diagnostics from the build history (matched
  by `buildId`, else the log file; the snapshot's first five when not found). See
  [features/watch-mode.md](features/watch-mode.md).
- **RunPresetsSheet**: a project's Run presets sheet ("Run presets · <name>"). Props: `app`, `svc`; `openFor(project)` opens the list,
  `openFor(project, name)` goes straight to that preset's editor. The list has Default (no preset) and one row per
  preset with Use for Run (or a "Used by Run" pill), edit and delete (asks first); the editor has name, language
  (Same as the iPhone, `Model.PRESET_LANGUAGES` or Other language code…), region (with a "Use <region>"
  suggestion), launch argument rows, environment variable rows, the UI test mode switch and a "What Run passes to
  the app" preview with the generated arguments tagged by their source. It validates like the helper (name, codes,
  env names) and shows the helper's error when a save is refused. Loads and saves through `svc.loadPresets` /
  `svc.savePreset`. See [features/run-presets.md](features/run-presets.md).
- **ProjectCheckView**: the project check on a ProjectCard. Props: `project`, `svc`, `open` (issues shown; the card
  binds its `checkOpen`); signal `closeRequested()`; read-only `pillText` / `pillLevel` / `pillTip` (the card's
  warnings chip: "2 warnings", "1 settings note", "Settings check failed"; "" when there's nothing to say). Open, a
  summary row (the headline, a spinner while the first check runs, "Couldn't check…" on an error) with Check again
  (off while this project is building), expanding to one BuildDiagnosticRow per issue (`showChip: false`; a click
  opens the file at the line) and a "Showing N of M" line when the result was cut. Reads `svc.checkFor(project)`.
  See [features/project-check.md](features/project-check.md).
- **ProjectNewSheet**: the New app sheet (name, template, location, bundle id). Props: `app`, `svc`,
  `template` (default `swiftui-app`); `open()`, `reset()`; signal `created(project)`.
- **SheetGlyphRow** (components/projects/): a status line on a sheet's glyph column. Props: `glyphWidth` (the Sheet
  header glyph's width), `glyph`, `glyphColor`, `glyphSize`, `spinner` (a running Spinner instead), `title`,
  `titleStrong`, `titleTone`, `titleWraps` (else elides), `trailingAlignment`; children go under the title and
  `trailing` items end the row. The glyph is centred on the title's first line, so the title starts on the sheet
  title's edge. Used by ProjectPackagesSheet.
- **ProjectBuildSettingsSheet**: a project's Build settings sheet (prebuild command, environment variable rows,
  open-file limit, Build generated project, and the project scripts' suggestions). Props: `app`, `svc`;
  `openFor(project)`. Loads and saves through `svc.loadBuildSettings` / `svc.saveBuildSettings`. See
  [features/project-build-settings.md](features/project-build-settings.md).
- **BuildPanel**: the Projects page's build drawer (steps, progress, Problems and raw log, result banner). It
  slides in from the right and isn't modal. Props: `app`, `svc`, `opened`, `tab` (`log` or `problems`); read-only
  `log` (the LogView); signal `closeRequested()`. It takes hover and unused wheel over its whole area, so a card's
  tooltip behind it can't show through and scrolling past the end of Problems or Log doesn't move the page. A run with a run preset names it in the subtitle ("Run
  (German)"), the launch step and the result banner. A compile on save (`build.watch`) shows like a finished
  Build: subtitle "Compiled on save" (plus "· compiling again…" while the next one runs), the result banner, the
  Problems tab (it switches there when the compile failed with errors) and its saved log (`build log --file`) in Log.
  Style warnings: a StyleWarningsSection is the Problems list's footer, for `stylePath` (`svc.lintFocus`, else the
  build's project; it asks `svc.lintLastSoon(path)` when that changes). With no build problems the list's header is a
  QuietNote "No build problems". The tab's count adds the shown style warnings (`styleCount`); its colour, the
  headline and the banner only follow the build's own `errorCount` / `warningCount`. While `lintView`
  (`svc.lintFocus` is set) the drawer shows only that project's style warnings: headline "5 style warnings"
  ("No style warnings", "Checking the style") with the lint glyph (spinner while running), subtitle
  "<name> · <path>", without the path when the whole line doesn't fit (the name lives there so it
  never elides the count), no steps, banners, tabs or
  Log, and a ghost Show build (when there is a build; it clears `lintFocus`), centred on the close button. Signal
  `formatRequested(path)` (the section's Format project…).
- **ProjectChip**: a small clickable pill on a ProjectCard's chip row under the bundle ID (the Hot reload toggle, the
  settings-warnings pill that opens the check, the run preset), the same 22 px as a StatusPill so a row mixing the
  two lines up. Props: `glyph`, `text`, `on` (accent wash), `level` (warn/error: tinted and always washed), `tint`,
  `busy` (a spinner; clicks are swallowed), `chevron` ("down"/"up"), `tooltip`, `disabled`; read-only `hot`; signal
  `clicked()`.
- **ProjectActionsMenu**: a project card's ⋮ menu. Props: `sections` (`[{title, column, items: [{id, label, glyph,
  key, disabled, busy, tip, danger, toggle, hidden}]}]`), `cursor`; signal `picked(id)`. Labelled groups in two
  columns (Build and Code on the left, Signing and Project on the right); each action shows its page shortcut as a
  `Keycap`, a `toggle` draws an AppSwitch instead and keeps the menu open. Keys: ↑/↓ (j/k) move, ←/→ (h/l) switch
  column, Enter picks, Esc closes, and an action's own letter picks it.
- **StyleWarningsSection**: the style warnings of one project (`app`, `svc`, `path`), from `svc.lintFor(path)`.
  A SectionHeader "Style" with the count ("5", "5 hidden", "checking…"; none when there are no warnings) and ghost compact Hide/Show (the
  `showStyleWarnings` setting) and Check again (`svc.lint`; busy while it runs); a faint line with the tools, the
  style (`config_path` or "default style") and when it ran, as " · "-separated items that wrap whole (a Flow, never
  "checked 2 / minutes ago"); "Formatting fixes N of these." with Format project…
  (signal `formatRequested()`) when some findings carry the helper's "Format project …" hint (that hint is left out
  of their rows); then one BuildDiagnosticRow per warning (`showCategory: false`: the header already says Style, so the location
  line starts with the rule; the hovered row gets the cursor highlight, and signal `rowHovered()` lets the panel drop
  its own row cursor; a click opens the file at the line). Loading, error, "No
  style warnings" (with the tools line) and hidden states are status lines on the rows' glyph column and text edge.
  The section sits on the drawer's content edges: the header text, the tools line and the status lines start at
  the content edge, and the rows set `bleed: true`, so their glyphs share that x and their hover wash reaches
  `Theme.rowPadX` past it. Read-only `total`, `shown`, `visibleCount`. A truncated or timed-out result says so under the rows.
- **ProjectFormatSheet**: "Format project…" (`app`, `svc`; `openFor(project)` opens and runs the dry run through
  `svc.formatPreview`). `phase`: `loading` (LoadingState; Esc still closes), `ready`, `error` (ErrorState with the
  helper's hint; its fix button closes the sheet) or `applying` (the Sheet's busy strip). Ready: "N files would
  change" with files checked, style and swift-format version (glyph column as wide as the Sheet header's glyph and
  the same gap, so the text starts at the title's edge). The boxed blocks (apply error, unreadable files, diff, the
  long-diff note) start at the header glyph's ink (`inkInset`: Icon centres the glyph's advance and the ink overflows
  it, measured from the glyph's tight bounds), so they line up with the glyph you see, and end on the footer
  buttons' right edge; the summary glyph is ink-centred on the header glyph. The diff takes the height the window
  leaves (`diffMaxHeight`, space(160)–space(380)), so the sheet itself doesn't scroll and the long-diff note stays in
  view. An amber box for files swift-format couldn't read (first five), the DiffView,
  and for a cut diff "Showing the start of a long diff." with the full diff's path and Open. Nothing to change:
  EmptyState "Already formatted". Footer: Cancel (Close when already formatted) and primary Apply to N files,
  `disabled` with `applyBlocker` as its tooltip while loading, after an error or with nothing to change. Apply
  calls `svc.formatApply` and closes on success; a failed apply shows a banner above the diff. The dry run is a
  Resource (`preview`; `result`/`error` read it, reset on each open, so an earlier open's answer is dropped);
  `phase` is `applying` while Apply runs, else the Resource's status.
- **ProjectIconSheet**: "App icon" (`app`, `svc`; `openFor(project)`). Choose image… (`svc.pickImage`), Fit
  (Auto/Fill/Fit), background swatches and a hex field, and the dry run's preview (`svc.previewIcon`) in a
  rounded tile like the Home Screen; Set icon calls `svc.setIcon` (`--confirm`). Re-renders 350 ms after a change
  and drops answers from older requests. Also opened by the page param `{action: "icon", path}`.
- **ProjectPackagesSheet**: "Packages · <name>" (`app`, `svc`; `openFor(project)` opens and lists through
  `svc.packagesList`; signal `checkBuild(project)`, the page starts a compile-only build). One sheet, `view`:
  - One column system for every view: block content (fields, diffs, banners) spans the body; glyphs sit in the
    Sheet header glyph's column (`glyphW`, the header glyph measured) and text starts on the title's edge
    (`textX` = `glyphW` + `xxl`); buttons end on the body's right edge, and compact ghost buttons get an `xs` right
    margin so their label ends where an IconButton's glyph does (the header ×, the rows' bin). Rows and status
    lines have no fill or border of their own, so nothing is inset from an edge the header doesn't have.
  - `list`: the `packages list` answer is a Resource (`listRes`, reset when another project opens; a `load()` while
    one runs loads again after it). LoadingState, ErrorState (retry) or EmptyState "No packages yet" (Add package…).
    Its status lines (update/resolve running, the finished notice, unresolved packages) and the Added/Remove headlines
    are SheetGlyphRows. Otherwise "N packages" (on the body's left edge, heading the glyph column too, like
    "N presets" in RunPresetsSheet) with ghost Update all and Add package…, then one row per package, hairlines between rows from the text edge:
    the name (bold, keeps its whole width and elides first) with a `local` Badge; the URL or path dim and
    middle-elided; "Used by <targets> · <products>" faint (amber "Not linked to a target yet"). Like ListRow, the
    right cluster is centred on the whole row: the requirement ("from 1.1.0"), a Badge with the resolved version
    (green; amber "not fetched") and the IconButtons Update (sync; spins while it updates; `disabled` for local
    packages) and Remove (trash), `disabled` with the reason while a job or removal runs. Rows aren't clickable,
    so they have no hover fill. The text column is placed by hand and always ends before the right cluster.
    Status lines above the rows (glyph in the glyph column on the first line, text on the text edge, button on
    the right): "Unresolved: N packages not fetched yet" (amber, with Resolve) when `unresolved` isn't empty or
    there's no Package.resolved; while update or resolve runs, a spinner, the latest progress line and Cancel;
    afterwards "N packages updated" with "swift-collections 1.1.3 → 1.1.4" lines, "Everything is up to date",
    cancelled or the error, with a dismiss ×.
  - `add`: Package URL (validated as you type: https/ssh/git@ or a local path; a URL already in the project is
    named), Version rule AppSelect (Up to next major/minor, Exact version, Branch, Revision; one-line explanation
    each; as tall as the field beside it) beside Version/Branch/Commit (empty = the newest release; hidden for a
    local path), Add to target (the list's `targets`, `app_target` first choice; hidden when there are none). Two
    columns while the body is at least 560 px wide. Footer Back and primary Add package, `disabled` with the first
    problem as its tooltip. Enter submits.
  - `job`: the steps the helper streams (`step` events: check, add, fetch, products, link, validate) in the
    BuildPanel step style (glyph in the glyph column, title on the text edge), each with its detail when it differs from the title; footer Cancel (`{cancel: true}` on
    stdin, then stop after 3 s). A failure shows an ErrorState banner ("… Package.swift is unchanged."); Try again
    is left out for errors a retry can't fix (`bad-url`, `bad-version`, `already-added`, …); Back returns to the form.
  - `products` (`needs_product`): the subtitle says "<pkg> has N libraries. Pick the ones <target> imports.", then a
    checklist on the same columns: the checkbox glyph (accent when checked, nothing else changes), the library
    name, hairlines between; hover brightens the checkbox and name. Clicks go through a MouseArea, not a
    TapHandler, so they never reach the page behind the sheet. Primary Link library / Link N libraries (one
    `svc.packagesAddProduct` call with all of them), Not now keeps the package unlinked.
  - `added`: "Added <name>" (its glyph column is the Sheet header glyph's measured width, so the text starts on the
    title's edge), one line each for what was linked, requirement · resolved, and demo mode; the Package.swift
    DiffView; footer Done and primary Check build (`disabled` while another build runs or the project's generated
    xtool.yml isn't allowed).
  - `remove`: the dry run (`svc.packagesRemove(…, false)`): "Remove <name> from Package.swift" with the target
    dependencies it unlinks, the DiffView and a danger "Remove <name>". An edit that wouldn't parse (`valid: false`
    or `edit-invalid`, whose error carries `diff` and `would_remove`) shows the helper's reason in a banner, the
    diff for doing it by hand, and no Remove button.
  The subtitle follows the view. The Sheet is `busy` (no dismissal, progress strip) while a job, a link or a
  removal runs. Successful changes call `svc.packagesChanged(project)` and reload the list. Answers for an earlier
  open are dropped (`_ticket`).
- **DiffView**: a read-only unified diff (`text`, `maxHeight`, `maxLines`; read-only `rows`, `fileCount`). While it
  scrolls, a wheel past its top or bottom stops there instead of scrolling the page behind the sheet.
  `parse(text)` turns `---`/`+++` pairs into one file row (file glyph + path, bold, `surfaceRaised`), `@@` lines into
  hunk bands (accent text, the function context faint, accent tint) and the rest into add/del/context rows with old
  and new line numbers. Added lines use `Theme.success` on a 14 % tint; removed ones `Theme.error` text on a tint of
  the error hue at a saturation that stays red (`delFill`: a pale error colour over a green theme otherwise mixes to
  brown); each has a 2 px bar in its text colour; context is dim. The file row's glyph sits `spacing.lg` from the path.
  Scroll bars show whenever there's more to scroll (faint thumb, stronger on hover/drag), and the list keeps a lane
  free for each so neither covers text. Code text has ligatures off (`->` stays two characters). Scrolled sideways,
  a hairline separates the fixed gutter from the cut-off text. Trailing spaces on changed lines show as dots. Tabs become 4 spaces. Lines
  don't wrap: the list scrolls both ways once taller than `maxHeight` or wider than the box, and the line numbers,
  +/- marks and file paths stay in place while it scrolls sideways (the font is monospace, so widths come from one
  character's advance).
- **BuildDiagnosticRow**: one build diagnostic. Props: `diag` (`{severity, message, category?, file?, line?, col?,
  hint?, details?}`, see `helper/iosstudio/features/diagnostics.py`), `projectPath`, `hasCursor`, `bleed`; signals `clicked()` (opens the file at
  the line; only for diagnostics with a file), `hovered(bool)`. `category` is one of `compiler`, `linker`,
  `package`, `signing`, `device`, `toolchain`, `config`, `other` (a row with a file and no category counts as
  `compiler`). Non-compiler rows show their category label, up to three `details` lines and the `hint` (what to do).
  A `config` diagnostic with a `check` id comes from the pre-build project check: instead of the category label it
  gets a "Pre-build check" chip beside the message, or at the start of the location line on narrow rows.
  `showChip` (default true) turns the chip off, as in ProjectCheckView where every row is such an issue. A
  relative `file` is shown as it is (project check results are relative to the project). A `style` diagnostic
  (`format-lint`) reads "Style · <rule> · file:line" ("<rule> · file:line" with `showCategory: false`, as under the
  Style section header) and its glyph is `Theme.dim` (`Theme.warn` for a rule set to
  error), never the error colour. Short of room, the location line first middle-elides the folder, hiding it once
  fewer than about 6 of its characters would show, then elides the lead ("Style · line_leng… · "); the file
  name:line:col stays whole unless it alone is wider than the row. Row anatomy as ListRow: the severity glyph's
  ink on the left of a `Theme.badgeSize` column (centred on the message's first line), `Theme.gapLg`, the text, so
  the message starts where `ListRow { glyphBadge: true }` titles do. `bleed: true` (in a Card's ColumnLayout) puts the
  glyph and the open-in-editor mark on the content edges and lets the hover wash reach `Theme.rowPadX` past them,
  like ListRow's `bleed`; in a ListView (where Layout margins don't apply) the list spans the bleed itself
  (`Layout.leftMargin`/`rightMargin: -Theme.rowPadX`) and its rows set `bleed: true`, as in LogBuildsTab's Problems.
- **ProjectService test runs** (`app.projects`): `showTestRun({path, name, ok, code, message, counts, duration,
  diagnostics, log, logFile, filter})` shows a finished unit test run in the build panel like a finished build
  (`build.kind: "test"`): failing tests and compile errors in `diagnostics`, the log tail in Log, then emits
  `testRunShown(ok)`. It does nothing while a build runs. `runAgain()` on a test entry starts the tests again
  (`app.tests.start`). BuildPanel labels it "Unit tests" ("2 tests failed in HabitTracker", "HabitTracker passes its
  tests").
- **ProjectService watch builds** (`app.projects`): `showWatchBuild({path, name, ok, errors, warnings, duration,
  logFile, buildId, diagnostics, errorMessage, errorCode})` puts a finished compile on save into `build` (`kind:
  "compile"`, `watch: true`, not active) and `diagnostics`, then emits `watchBuildShown(ok)`. It does nothing while a
  manual build runs (that one owns the panel). `_start` refuses a manual build of a project the watch is compiling
  right now (a toast), and a `busy` error from the helper is reworded when the watch was the other build.
- **ProjectService build diagnostics** (`app.projects`): `diagnostics` is a `ListModel` of `{n}` rows, errors
  before warnings before notes (within a severity, pre-build check rows (those with a `check` field) before the build's own output), kept outside
  `build`; `diagnostic(n)` returns the object (it never changes once
  added) and `diagnosticList()` a copy of all of them. `errorCount` and `warningCount` count up while the build
  runs, and `configCount` counts the pre-build check warnings among them (BuildPanel's banner says "N in project
  settings"); `diagnosticAdded(d)` fires per new one. Bind a Repeater/ListView to `diagnostics` and read
  `svc.diagnostic(model.n)` in the delegate.
- **ProjectService format and lint** (`app.projects`, `format` / `format-lint`, helper/iosstudio/features/format.py):
  `formatPreview(p, onDone, onFail)` (dry run) and `formatApply(p, onDone, onFail)` (writes, toasts "Formatted N
  files in <name>", lints again when that project has a lint result). `lints` maps a project path to `{state,
  result, error, at}` (`at` in ms, from the result's `at`); `lintFor(p)`, `lint(p, onDone?, onFail?)` (keeps the
  old result while it runs), `lintLastSoon(p)` (`--last`, once per path and session; an empty stored result is
  ignored). `lintFocus` is the project the drawer shows style warnings for instead of the build; `showLint(p)` sets
  it (or clears it when the drawer already shows that project's build) and lints; a build starting or a compile on
  save shown clears it. Errors arrive as the helper's error object, with `hint`.
- **ProjectService packages** (`app.projects`, `packages`, helper/iosstudio/features/packages/): `packagesList(p, onDone, onFail)`,
  `packagesRemove(p, id, confirm, onDone, onFail)` (a dry run unless `confirm`), `packagesAddProduct(p, id, products,
  target, onDone, onFail)` and `packagesChanged(p)` (runs the card's settings check and the editor status again after
  Package.swift changed). add, update and resolve stream (JSON lines, cancel with `{cancel: true}` on stdin);
  ProjectPackagesSheet runs them with its own Stream.
- **PathResults** (services/PathResults.qml): one helper answer per project path, `byPath` = `{path: {state:
  "loading" | "ready" | "error", result, error, at}}` (reassigned, so bindings through `get(p)` update). Props: `cli`,
  `argv` (path → helper argv), `timeout`, `rejects(answer)` (an error object for an `{ok: false}` answer), `timeOf(answer)`,
  `freshMs`. `run(p, onDone?, onFail?)` asks now and keeps the old result while it runs; `soon(p)` queues it (one at a
  time, skipped while loading or answered within `freshMs`); `put(path, fields)` merges. ProjectService keeps
  `checks`, `editors` and `lints` in three of them. Tests: `tests/qml/tst_path_results.qml`.
- **ProjectService project list** (`app.projects`): `listResource` holds `projects list`; `status` (`unknown`,
  `loading`, `ready`, `needs-setup` when xtool is missing, `error` only with no list yet), `error`, `loadedOnce`,
  `items`, `convertible`, `missing`, `roots`, `defaultRoots` and `defaultDir` read it. A failed reload keeps the
  list and sets `error`. `refresh()` reloads it (a refresh asked while one runs reloads again after it, as that one
  may predate the change: Resource's queued `load(true)`) with the build history and auto-renew status; templates load once.
- **ProjectService project checks** (`app.projects`): `checks` maps a project path to `{state: "loading" | "ready"
  | "error", result, error, at}` (a PathResults); `checkFor(p)` reads one. `check(p, onDone?, onFail?)` runs `projects check` now,
  `checkSoon(p)` queues it (one at a time, skipped while loading or checked in the last minute) and `checkAll()`
  queues every project. The Projects page calls `checkAll()` when it opens, and a finished build calls `check()`
  for its project.
- **ProjectService run presets** (`app.projects`, `projects presets`): `presetsOf(p)` (each with `resolved`) and
  `selectedPreset(p)` (the name, or `""`) read the newest answer of `projects presets` for that project, else
  `runPresets` / `runPreset` from `projects list`; a list refresh started after that answer takes over again.
  `loadPresets(p, onDone, onFail)`, `savePreset(p, preset, renameFrom, onDone, onFail)` (toasts on success),
  `deletePreset(p, name, onDone, onFail)` (asks first; says when Run goes back to a plain launch) and
  `selectPreset(p, name, onDone, onFail)` (`""` clears; shown at once and rolled back with a toast if the helper
  refuses). `onDone` gets the helper's `{path, presets, selected}`. `run(p)` passes `--preset` with the selected
  one; `build.preset` holds its name, and the launch passes the build's `launch.args` / `launch.env` to the
  daemon's `app.launch`.
- **LogDeviceTab / LogSyslogView**: the Logs page's Device log tab (`app`) and its live list.
  LogSyslogView takes SyslogEntry batches with `push(batch)` (batched every 80 ms, the last `maxLines`, default
  5000; the buffer is appended and trimmed in place, never copied per batch) and filters on `minLevel`, `processes` and `query` (highlighted). Props: `follow`, `paused`,
  `emptyTitle`, `emptyText`, `selectedSeq`; read-only `count`, `shownCount`, `pendingCount`, `selectedRow`;
  `clear()`, `select(row)`, `selectNext(d)`, `deselect()`, `selectedText()`, `visibleText()`, `jumpToLatest()`;
  signal `copyRequested()`.
- **LogConsoleTab**: the Logs page's Console tab (`app`): what an app launched with the console prints, in a
  LogView without its toolbar (stderr lines are `warn`/`error`, meta = time). Launch, the session picker, filter,
  stderr-only (when the streams are split), pause, copy, export and clear. One EmptyState covers nothing printed
  yet (with Launch) and a filter that hides every line ("No lines match", with Clear filter). Read-only `view`, `search`;
  `togglePause()`, `copySelected()`. See [features/app-console.md](features/app-console.md).
- **LogBuildsTab**: the Logs page's Build logs tab (`app`): build history (rows: kind · duration, then when ·
  problem counts; the glyph shows the result; when builds from two folders share a name, `folderText(b)` puts
  the folder first in the row and in the detail line), then the selected build's summary, problems and full log. The
  detail pane shrinks with the window: the build name has its result pill beside it, and below 560 px
  (`detail.narrow`) the name gets the header row (with the buttons; Rebuild shows only its hammer, the tooltip
  names it), the pill and the details move to a row below it (the details wrap at the dots), and the log
  toolbar takes two rows (the filter, then the level chips and the line count).
- **CrashBrowser / CrashReportView**: the Logs page's Crashes tab (`app`; `scope` `mine`/`all`) and one report
  (`app`, `item` = a CrashItem): a plain-language summary card, the crashed thread and the full report, with
  `save()` (to `~/Downloads`) and `copy()`. List rows show the exception, then when it happened; the card's
  Reason wraps (the other values elide); below 480 px (`narrow`) Copy and Save show only their icons and the
  header drops the relative time. The page's Crashes tab badge counts new crashes of your apps like the
  sidebar, and keeps that count while you're on the tab (the sidebar badge clears when it opens). The crashed thread's frames are **CrashFrameRow**s (`text`, `info` =
  an entry of `summary.symbolication.frames` or null, `mine`; signal `clicked()`): a resolved app frame shows
  its function with file:line below, and a click opens it in the editor; under them, the symbolication status.
- **DeviceConnect**: "Connect your iPhone", shown when no paired iPhone is known: cable or Wi-Fi. Props: `app`;
  signal `pairRequested(method)`. Not on a cold open while the daemon starts and looks for the phone: until
  its first discovery pass has answered (`app.device.discovered`, from a `devices.list` sent at `ready`, which
  the daemon only answers after that pass), `app.device.current` is the iPhone seen last (`known: true`; from
  the daemon's `device.json` state file, or the previous `current` after a daemon restart) with a local
  "Connecting…" connection, so the page shows its hero and cached app list. Only a pass that found no iPhone
  shows these steps.
- **DevicePairSheet**: the pairing sheet, driven by the daemon's `pair` events (`app.device.pair`). Props: `app`;
  `begin(method)` with `"usb"` or `"wifi"`.
- **DeviceSteps**: numbered instructions for pairing and Developer Mode. `steps: [{text, done?, active?}]`.
- **DeviceHero**: the iPhone page's header: the drawn phone with the latest screen, name, battery, storage and
  readiness pills, plus fixes when something needs the user. Props: `app`; signals `openScreen()`,
  `devModeHelp()`.
- **DevicePage tabs**: the Apps list is built with the page; every other tab (an app's details, Screen, Files,
  Location, Network, Performance, Debug, Profiles, Info) is a `TabLoader`, an inline Loader that loads its
  `file` from `components/device/` the first time the tab is `shown` and then keeps it. `onScreen` (the tab and the page
  are showing) is bound to the view's `active`, so a hidden tab does no work; `withItem(fn)` runs `fn(view)` now
  or once it has loaded (deep links such as `device:screen:compare`). Opening Network or Profiles calls
  `app.device.wantProfiles()`. The Pair and Developer Mode sheets are built the first time they open
  (`beginPair(method)`, `openDevMode()`).
- **DeviceAppsView**: installed apps (search, launch, stop, remove). Stop keeps its slot (invisible) while an app
  isn't running, so the row actions form fixed columns. Props: `app`, `cursor`, `sortBy` (`dev`: your own builds
  first, `az`, `size`: largest first, which asks for sizes with `app.device.wantAppSizes()`); read-only `search`
  (the FilterField, whose placeholder says "Filter apps" until the list has loaded, then counts them), `shown`
  (the filtered, sorted apps); `current()`; signals `cursorMoved(index)` and
  `openApp(bundleId)` (a click on a row; launching is the ▶ button). The page owns the cursor; cursor moves scroll
  the page to the row. The rows are a ListView inside the page's scroll: only the rows near the viewport exist, and
  `shown` changes only with the list, the filter or the sort. The loading / error / empty states are a StateView on
  `app.device.appsResource` (outside the list, which places itself against the page). Each row reads its icon and size from
  `app.device.appIcons` / `app.device.appSizes` (bundle id → path / bytes), so a batch of icons rebinds images, not
  rows.
  DeviceService keeps the app list cheap: `apps` (a read-only view of `appsResource.data`) changes only when the
  list itself does (the `apps.list` reply, the daemon's `apps` event, launch/stop/remove; `_setApps` hands back the
  same array otherwise, which doesn't notify); one `apps.list` runs at a time, and calls meanwhile are merged into
  the next one; icons (`appIcons` events, or per-app `appIcon` from older
  daemons, merged every 50 ms) and sizes (`appSizes`) go into those maps and are also written into the app objects
  in place, so `a.icon` / `a.size` reads elsewhere see them on their next evaluation. `refreshApps(force)` (the
  Reload buttons pass `true`), `wantAppSizes()` (one `sizes: true` call per device per 10 minutes), `appsStale` /
  `appsFetchedAt` from the reply. `apps.list` goes out as soon as the daemon is `ready` and an iPhone is known (the
  daemon answers from its cache, `stale: true`, before the tunnel is up), so the list shows while it connects; on
  connect it asks for `device.info`, then `apps.list` unless the list is loaded or loading, and the provisioning
  profiles 3 s later; `wantProfiles()` fetches them right away. An `appsRunning` event (`{udid, running:
  {bundleId: pid|null}}`, apps launched or stopped by the MCP server or the CLI) sets `running`/`pid` with
  `Model.patchRunning`: one new list in which only the changed apps are copies, nothing when none changed;
  without the event, the `apps` event still carries running-state changes.
- **DeviceAppDetailView**: iPhone › Apps › an app, shown by DevicePage in place of the list (`appDetail`, the
  bundle id; `appSection`, the last section, kept for the session). Props: `app`, `bundleId`, `active` (asks
  `app.device.wantAppSizes()` when it turns on or the app changes; the icon and size come from
  `app.device.appIcons` / `appSizes`, else the app's own `icon` / `size`),
  `section` (`defaults`|`stores`|`reset`|`files`, falls back to one the app has); signals `back()` and
  `sectionPicked(section)`. The header has an outlined back button on the content edge, the icon, name, bundle ID
  (cut in the middle when it must be), version and size, the Yours and Running pills (hidden when narrow) and the
  row's actions (open, stop, copy bundle ID, remove; Stop keeps its slot, invisible, while the app isn't running, so
  the others never move). Under it, one ButtonGroupLite: Defaults | Stores | Reset
  (developer apps) | Files (developer apps, or App Store apps with `fileSharing`), with reload at the row's right
  end (kept, invisible, on Reset). A Files-only app shows its files without the switch (and the container's own
  reload); an app with neither gets a QuietNote. When the app leaves `app.device.apps` or the iPhone disconnects
  it toasts and emits `back()`. Deep links: `nav("device", {tab: "apps", app: bundleId, section})`, where section is
  one of the four or `"data"` (the last of Defaults/Stores/Reset, `appDataSection`); the old `device:files:apps`
  and `device:files:data` (with an optional `bundleId`) land here too, and a `{page: "device", action: "stop-app"}`
  fix stops the app whose details are open. Keys (DevicePage): `Enter` opens the cursor row's details, `o`
  launches it, `Backspace`/`Esc` go back. It holds:
  - **DeviceContainerView**: the app's container (`container.*`) for `fixedApp` (a developer build or an App
    Store app that shares files): Up, breadcrumbs (the root is "Container", or "Documents" for App Store apps;
    the header already names the app), the Whole container / Documents only pill and reload (`showReload`) on one
    line, Add files (file dialog), New folder,
    Save to… (folder dialog), Delete (through `app.confirm`), and a `DropArea` that copies files dropped from
    the desktop into the open folder. A push that would overwrite asks first. The entries are a ListView placed
    against the page (PageViewport), so a folder with thousands of files only creates the rows on screen; `open(p)`
    while a read runs reads `p` right after it.
  - **DeviceAppDataView**: the saved data of `fixedApp`, one of your own builds (`appdata.*`, see
    [features/app-data.md](features/app-data.md)): shows `pane` (`defaults`|`stores`|`reset`, picked in the
    details' switch). Public `stopApp()`, `reload()`, `waitLeft()` (ms until 10 s after the app was last seen
    to stop, from `app.device.apps`), `norm(reply)`
    (daemon lists as plain JS arrays, so `Array.isArray` and `JSON.stringify` work), and read-only `current`,
    `running`, `stopping`, `appName` for its parts. Don't store a reply in a property called `data`: that is
    every Item's default property, and the pane would lose its children.
    - **DeviceAppDataDefaults**: the UserDefaults keys sorted, each with a type chip (the reply's `types`:
      `string int float bool date data dict array uid`) and a one-line preview; dictionaries and arrays expand
      to pretty JSON (the chevron slot is only kept when a shown row can expand). Filter field, New key, Copy as JSON (wl-copy, fetched whole with `full: true` when values
      were shortened), edit and delete (through `app.confirm`). Edits and deletes are disabled with the reason
      while the app runs; **DeviceAppDataRunning** (a quiet strip with a warn glyph and Stop app, props `view`,
      `text`) says so. Binary `data` values can't be edited. The footer drops the plist path when it's short of room.
    - **DeviceAppDataEditSheet**: a Sheet for one key: key (new keys only, warns before replacing one), type,
      value (a switch for Boolean, a text area for String and JSON with a scrollbar when it's taller than the box,
      a field with Now for Date, in local time), checked as you type. `begin(key, value, type)` (`""` = new key),
      `remove(key)` (after the delete's confirm: the sheet shows only the progress), `existing` (the saved keys),
      `refresh` (default true; false sends `refresh: false`), signal `saved(key, reply)`. While a change runs
      (10 to 20 s) the form stays visible but disabled, Esc, the scrim and × don't close it (`dismissible: false`),
      Cancel is disabled, and a ProgressTrack on the content edges shows the step: "Waiting for iOS to save
      X's settings…" (until 10 s after the app stopped, from DeviceAppDataView's `waitLeft()`), "Writing…", then
      "Reinstalling X…" (or the event's waiting `message`, `Model.installWaitMessage`, while the iPhone's installer
      is silent). The bar moves (indeterminate) and the right caption counts seconds until an
      `installProgress` event brings a percent above 0 (over Wi-Fi none comes), then it shows the percent. A faint two-line note says the change
      reinstalls the same build and the data stays. Dictionaries and arrays are sent as `type: "json"`; a value
      shortened for display is fetched whole before the sheet opens.
      DeviceAppDataDefaults turns the reply into: a two-line toast ("Saved “key”." / "X sees it on next launch",
      or "Open X again to see it" when it was stopped) for `method: "reinstall"` and `verified`; a Notice strip
      (warn glyph on the title's first line, Copy launch arguments when `launchArgs`, dismiss) for `method:
      "file"` with `refreshError.message` or `warning`, or when `verified` is false; "was already gone" for
      `none`. A read shows "Waiting for iOS to save the app's settings…" (LoadingState, or a spinner line over
      the list) while it's waited out, and a Notice names the keys in `reverted`.
    - **DeviceAppDataStores**: store picker (an AppSelect when there are several), kind, size and folder (the
      folder goes when the line is short), the table list with row counts and a Show internal tables switch under
      it (Core Data's `Z_*` bookkeeping, hidden by default), and the open table 50 rows at a time with
      Previous/Next. Rows are asked for by the store's phone `path`.
    - **DeviceAppDataGrid**: one page of rows. Props: `columns` (`[{name, type, meta?, date?}]`; `meta` columns get
      a quieter header; numeric columns, by SQLite type and not dates, are right-aligned in the header, type line
      and cells), `rows` (arrays in column order, or objects keyed by column name), `offset` (for the row
      numbers), `maxHeight`. The header and row numbers stay put while the cells scroll both ways; both
      scrollbars show whenever there is more and sit in their own lanes, so they never cover a cell. Column
      widths follow the header and the longest cells (within limits); long cells end in … and show in full in a
      tooltip; numbers are right-aligned, `NULL` and blobs faint, Core Data dates in local time.
    - **DeviceAppDataReset**: Wipe data… and Clean reinstall… cards (buttons the same width; on narrow cards the
      button goes under the text). Each opens a Sheet that runs the dry run (`confirm: false`), lists what goes
      (count, files, size, the capped item list), then a danger button runs it with `confirm: true, stopApp: true`
      and toasts the result; while it runs a ProgressTrack shows "Deleting N items…" and then the install from
      `installProgress` (its waiting `message` while the installer is silent; a wipe reinstalls the same build; a warn toast when `refreshed` is false or there's a
      `warning`). Signal `done()`: the other panes reload on their next show.
- **DeviceInfoView / DeviceProfilesView / DeviceLocationView**: the iPhone page's Info tab (every detail,
  copyable; no copy button on an empty "—" value), Profiles tab (read-only, expired ones behind `showExpired`; a `StateView` on
  `app.device.profilesResource`, nothing shown before the first load) and Location tab (a simulated GPS
  location from presets or latitude/longitude). Props: `app`.
- **DeviceAppearanceView**: the iPhone › Appearance tab. Props: `app`, `active` (loads `appearance.get` when it turns
  true). A banner with Restore (`appearance.reset`), then the settings as `SettingRow`s: a changed one says what the
  user's own value was, one the phone can't report shows no value until it's set, one this iOS lacks is hidden. The
  number of changed settings lives in `app.device.appearanceChanged` for the tab badge.
- **EditorSection**: Settings › Code editor (a Card). Props: `app` (uses `app.projects`: `editorInfo`,
  `loadEditors()`, `editorSetup(id, confirm, …)`). "Your editor" is an AppSelect (Omarchy default, each installed
  editor, Other command… with a field) that writes `editorSetup` (the helper's `preferred`) and `editorCommand`
  together through `choose(id, keepCustom)`. "Swift completion" lists one EditorSetupRow per installed editor and one
  quiet "Not installed: …" line (or "No supported editor found"), with a Skeleton while loading and an ErrorState on
  failure. Set up… dry-runs into the row; Apply runs `--confirm` and makes that editor Your editor (a custom command
  is kept). Helpers: `tidy(text)` (home → `~`), `kindLabel(kind, done)` (write/merge/skip/backup → Create/Update/Keep/Back up, or Created/…),
  `editorConfig(action)` (`scope: "user"` but not iOS Studio's settings.json, which is also user scope), `stateText`,
  `stateLevel`, `commandOf(editor)`, `openDocs()`. Deep link `nav("settings", {section: "editor"})`. See
  [features/editor-setup.md](features/editor-setup.md).
- **EditorSetupRow**: one installed editor in EditorSection, laid out like the AI tools rows (an `IconBadge`, name and a
  quiet pill: Ready, Not set up, One step left, Set up by hand; the note below; a fixed-width button slot). Props:
  `section`, `editor` (an `editor status` entry), `plan` (`{state: loading|ready|error|running|done, result,
  error}`), `first`, `slotWidth`; signals `setupRequested()`, `applyRequested()`, `cancelRequested()`. A
  `partial` editor lists its `notes` (steps only you can do) in warn. The dry run shows under the text as a kind
  column, the file path once (mono), its `detail` and any `kept` values below it, then one warn line ("Changes your
  Neovim config for every project.", plus the backup when there is one), then Apply (Change <editor> config when it touches that config) and Cancel. Once done,
  it lists what it did and the next step. Neovim without LazyVim (`editor.lazyvim === false`) gets no Set up, only
  Snippet (opens the docs).
- **LauncherShortcutRow**: Settings › Desktop integration › Launcher shortcut. Props: `app`, `status` (`app status`'s
  `keybinding`: `{enabled, key, label, combo, conflict, suggested, suggestedLabel, suggestedCombo}`); signal
  `changed()`. The shortcut shows as a `KeyCombo` in a clickable key box: click it (or Enter) and press a combo that
  starts with Super. `app key-check` names whatever already uses it (Omarchy's bindings or yours); Save writes it
  with `app keybinding --enabled true --key …`, Remove with `--enabled false`, Esc cancels. Add takes the helper's
  suggestion (Super + Alt + I). While capturing, a Wayland shortcuts inhibitor (Quickshell 0.2+, when the
  compositor offers it) lets combos Hyprland already binds reach the box, so a taken one is named instead of run.
- **CallsSection**: the Settings › Phone calls card. Props: `app`. The switch (`app.callSetup.setEnabled(on)`), the
  switch Contacts and recent calls (`app.callSetup.setContacts(on)`), under each a row for the step that is next
  (`app.callSetup.current`, with its second button before the first, or under it in a narrow window), and where a
  call's sound goes. A switch moves only when what it says is true, which can take about 10 s (a listener that fails at
  its start, a package with a password): meanwhile a spinner turns beside it, in room that is always there, so nothing
  in the row moves. What a switch, or the button of the step under it, failed with stands under them as an ErrorState
  strip (`app.callSetup.failureAt("calls")` and `failureAt("contacts")`), until something is tried again or it has come
  true another way. Its button never leads to this section: the switch above the message is the way to try again.
  Deep link: `app.nav("settings", { section: "calls" })`, `ios-studio settings:calls`, or the `fix`
  of an error of the `calls` group (`{page: "settings", section: "calls"}`; an `action` that begins with `calls` counts
  too). It shows the section and switches nothing.
- **CallSetupService** (`app.callSetup`, `services/CallSetupService.qml`): whether phone calls are on and the guided setup.
  `info` (helper `calls status`, loaded when a page that shows calls opens), `enabled_`, `ready`,
  `connectedText`, `connecting`, `busy` (which switch or fix works), `acting` (the step's button is busy). `guide` is the step to
  show, `{step, id, title, text, label, action, otherLabel, other, wait, hint}` from `CallSetup.guide` and
  `CallSetup.shown` in `lib/CallSetup.js` (null: nothing to show; step 4: the lists just came, until `finish()`);
  `current` is the same also after Not now, for Settings. It follows the state by itself, and `hint` appears after 30 s.
  `notNow()` and `resume()` leave out the contacts and bring them back (setting `callsContactsLater`), `aside` says so.
  `failure` is what a switch or a step's button asked for and the helper refused, `{what, error}`;
  `failureAt(where)` is that error as it is shown under the calls switch (`"calls"`), the contacts switch
  (`"contacts"`) or the step of the Calls page (`"page"`), null when that isn't its place (`CallSetup.failureAt`,
  `errorAt` and `over`). Only somebody who is on neither page when it fails gets a toast. `fixed(fix)` runs the
  button of such an error when it is one of `run()`'s actions (`CallSetup.ACTIONS`).
  `setEnabled(on)`, `run(step)` does what the step's button says, `runOther(step)` what its second button says:
  connect, turn calls or contacts on, install the package, start the calls service again (one command, `calls restart`:
  the switch stays on and what fails is the start), ask the iPhone again
  (`contacts-watch`), read `calls status` again, open the troubleshooting page, or one of Omarchy's own (its Bluetooth
  panel, its Bluetooth switch, its update menu, its sound restart). In demo mode Omarchy's own change nothing (a toast
  says so), except that the Bluetooth panel's button pairs the demo's iPhone; everything else runs against the demo's
  helper and listener. `load(force)`. For contacts: `contactsOn` and `setContacts(on)`, which also installs the
  package. While the step about Sync Contacts is on screen it has the listener ask the iPhone (`watchContacts`), for as
  long as the listener says; then `watchOver` is true and the step's button asks again. The Calls page sets `pageShown`, Settings `sectionShown`. `wanted` is the switch
  on *and* Settings or the Calls page on screen: `app.calls` (**CallService**, the client of the listener's socket, see
  [calls-protocol.md](calls-protocol.md)) is `active` only then, so otherwise there is no socket and no timer. One exception:
  the Calls page tries the socket as soon as it is shown, before `calls status` has answered (`early`), and shows its lists
  when the listener says that an iPhone and its lists are there (`proven`).
- **PhoneBook** (`app.phoneBook`, `services/PhoneBook.qml`): contacts, recent calls and pictures from that socket, only while
  the Calls page is on screen; leaving it forgets them. `contacts`, `recents` and `results` (of `query`, asked for 120 ms
  after the last key) are **PagedList**s; `searched` says that `results` match what is typed. `photo(id)` with
  `wantPhoto(id)` and `forgetPhoto(id)`: a row says the first when it shows a person and the second when it doesn't any
  more, once each. Pictures are asked for one at a time, the newest first, and `maxPhotos` (64, as many files as the
  listener keeps) are here; one that a row still shows is asked for again when it had to go.
- **PagedList** (`services/PagedList.qml`): a list of any length of which only 12 pages of 50 rows are here.
  `fetch(offset, limit, done)` gets one, `read(item)` checks a row, `show(first, last)` says what is on screen, `row(i)` is
  null until it is there (read `revision` first in a binding), `total` is -1 until the first answer. One request at a
  time: a changed question is asked after the running one, and the answer to the old one is dropped. While `hold` is true a
  changed list waits (`late`), so rows don't change under the pointer.
- **PeopleList** (`components/people/`): a `ListView` over a PagedList with one selected row (`picked`, `selected`,
  `step(by)`, `select(i)`, `act()`). Props: `source`, `photos` (PhoneBook), `describe(person)` → `{title, detail, number, level}`
  (`number` is the one the button acts on; `action`, `actionGlyph` and `tip` when this person's button does something else
  than the list's),
  `action` and `actionGlyph` of the row's one button, `disabled` with its `tooltip`, `selectFirst`, `busyWith` (its menu is
  open), `still` (the list came up under a pointer that hasn't moved since: no row takes a click). Signal `acted(person, row, key)`. A click only selects. The selection follows its person, and a click counts only
  for the person the pointer came to; a new list waits while the pointer is on it, at most 5 s. The list grows and shrinks
  at its end, so a new length keeps the rows and the place. **PersonRow** is a row; its `number` stands at the end of the
  second line, and the words before it (`detail`) are cut first.
  **PersonCircle** the picture, else the initials, else an icon. **NumberMenu** picks one of several numbers:
  `openAt(row, person, first, key)`, signal `picked(number)`; `note(number)` is said after a number's label when picking it
  does something else, `pickedAt` is where the pointer was (null for a key). The Enter that opened it (`key`) has to be released before
  Enter picks; it opens upwards near the bottom of the window. None of them knows about calls.
- **CallGuide** (`components/callspage/`): the step that is next, large, under the marks of the three. Props: `guide`,
  `busy`, `computer`, `arrived`, and `app` with `error` (`setup.failureAt("page")`): what the step's button failed with
  stands under it as an ErrorState strip, whose button is secondary while the step has its own; signals `action()`,
  `other()` (the step's second, quieter button), `later()` and `fixed(fix)`. **SyncContactsPicture** (`components/common/`): where Sync
  Contacts is on the iPhone, drawn from shapes. Prop: `computer`, the name the iPhone shows.
- **RunningCalls** (`components/callspage/`): a slim row per call beside the page's title: who, how long, End, or Answer and
  Decline. Each call keeps its row, and nothing on the page moves for it: three rows are always there, and more calls
  are counted ("1 more"). Props: `app`, `shown` (its clock runs and its buttons work only then), `room` (the page's
  width). In a narrow window (the strip under 360 px) the buttons are round with their glyph only; the word is the
  tooltip and the accessible name. That follows the width alone, never the caller, so no button moves under the pointer.
  **Keypad**: a popover under its button. Props: `number` (what Call calls), `disabled` with its `tooltip`, `busy`;
  signals `key(k)`, `erased()`, `called(number)`; hold 0 for +.
- **The calls popup** (`components/calls/`, drawn by `calls.qml` in its own
  process; what it shows is in [features/calls.md](features/calls.md)). Nothing in the app's window uses these, and
  they use `components/base/`, `core/`, `lib/` and `CallService`, no page and no other service. They never import
  `components/common/`: see [QML wiring](development.md#qml-wiring).
  - **CallState** is the popup without its looks: which call has the buttons (`main`, `other`, `more`, `form` from
    `Calls.view`), the two sizes (`small`, `open`, `keypad`), the clock, the commands (`answer(id)`, `hangup(id)`,
    `swap(id)`, `toggleMute()`, `fetchSound()`, `type(key)`, `hide()`) and which of them is busy. Props: `service` (a
    CallService), `framed` and `moving` (set by the window); signals `finished()` (quit) and `keysWanted(bool)`.
  - **CallPress** is what every control is pressed through (mouse, Tab with Enter or Space, a focus ring); **CallButton**
    and **CallTile** are its two looks. Props: `guard` (the CallState), `callId`, `usable`, `busy`, `label`, `tip`; signal
    `activated(callId)`. The rule that makes a click safe: a release counts only for the state at the press. The
    popup's layout, the call and what the control does must be the same at both, and the guard must accept both
    (`CallState.accepts()`: on screen, connected, not dragged, and nothing appeared or moved in the last 400 ms). So a
    click that was on its way when a call changed does nothing, and never reaches another call.
  - **CallPopup** draws a CallState: the card while it rings or dials, the slim pill during the call, the card again
    when the pill is opened. Props: `popup`, `atLeft`, `atBottom` (the corner it grows away from); `shape` is the part
    that takes the mouse. Its parts: `CallHeader`, `CallAvatar` (`CallPhoto`; without a graphics card `CallPaintedPhoto`), `CallRinging`, `CallPill`, `CallActions`,
    `CallTiles`, `CallKeypad`, `CallRow` (the other call), `CallSurface`, `CallTip`, `CallTime`, `CallGlyph`, `RingPulse`.
  - **CallPulse** answers the listener's ping (`CallService.pinged`) from the event loop, once the state before the
    question is drawn. Props: `service`, `popup`.
  - **CallPlace** keeps where the popup was dragged to, per monitor, in `calls-popup.json` (`current`, `keep(place)`).
    **Px** (singleton) snaps lengths to whole screen pixels, so edges stay sharp at 125 % and 150 %: `Px.snap(v)`,
    `Px.line`; `calls.qml` sets its `ratio`.
- **AgentsSection**: the Settings › AI agents card (helper `agents` group). Props: `app`. Public
  `refresh()` and `prepare(repair)`; SettingsPage deep-links to it with `nav("settings", {section: "agents"})`.
- **DeviceNetworkView / DeviceCaptureView**: the iPhone page's Network tab. Props: `app`, `active` (loads the
  conditions and the capture status, and checks for Wireshark, each time it turns true). DeviceNetworkView
  lists the conditions (`condition.list`), applies one through `app.confirm` and shows the active-condition
  banner with its countdown and Reset now. It embeds DeviceCaptureView (packet capture, USB only). The
  active condition and the capture state live in `app.device` (`condition`, `conditionActive`, `capture`,
  `capturing`), so the page header pill, the tab badge and the sidebar badge follow them on every page.
- **DeviceFilesView**: the iPhone › Files tab. Props: `app`, `active` (the tab is showing; the parts load on
  first show), `section` (`media`, `camera`; remembered in the `filesSection` setting); `show(section)`. Deep
  link: `nav("device:files:camera")`. It holds the two parts below, each with the same `app` and `active` props:
  - **DeviceMediaView**: the camera roll as a thumbnail grid (`media.list` in pages of 120, `media.thumb`
    four at a time, only for the tiles that exist: the grid is a GridView placed against the page with
    PageViewport, so only tiles near the viewport are created; Show more appends pages), click and Shift+click selection, and import (`media.pull`) to the `mediaImportDir`
    setting (default `~/Pictures/iPhone`) with the `mediaConvertHeic` switch.
  - **DeviceCameraTestView**: the camera test form and run (`cameratest.run`): app, test files (file dialog
    or drop), launch arguments, environment and timeout (settings `cameraTestApp`, `cameraTestInputs`,
    `cameraTestArgs`, `cameraTestEnv`, `cameraTestTimeout`), live steps, then `done.json`, output images,
    the app's log and a crash banner.
- **PageViewport** (components/common/): virtualizes a ListView / GridView that is as tall as its content inside
  the page's Flickable (negative display margins: only rows within a screen of the viewport exist). Props: `view`;
  read-only `marginBeginning`, `marginEnd`; `reveal(y0, y1)` scrolls the page to a band of the view. Users:
  DeviceAppsView, DeviceContainerView, DeviceMediaView.
  ```qml
  ListView { id: list; height: contentHeight; interactive: false
             PageViewport { id: viewport; view: list }
             displayMarginBeginning: viewport.marginBeginning; displayMarginEnd: viewport.marginEnd }
  ```
- **DeviceTransferBar**: progress of one daemon `transfer` (file, n of m, bytes) with a Cancel button.
  Props: `transfer` (the event data or null; hidden when null), `verb`; signal `cancel()`.
  ```qml
  DeviceTransferBar { Layout.fillWidth: true; transfer: root.transfer; verb: "Importing"; onCancel: svc.request("transfer.cancel", { transferId: id }, null) }
  ```
- **DeviceDebugView**: the iPhone › Debug tab. Props: `app`, `active`. It loads itself each time `active` turns true
  (`debug check`, `debug sources`, `debug.symbols`); hidden, it keeps its app list and starts nothing. It owns the
  backtrace stream; the breakpoint session is a `DebugSessionPanel`.
  Its Debug symbols card follows the status `state`: a StatusPill, the reason or error, one primary fix
  (`symFix`: download, update, unpack or retry), Remove (a trash button beside the pill in the header,
  confirmed) and the Keep the download switch. The body hangs under the title text, so every line of the
  card starts at one left edge. `runAction("symbols")` runs that fix (it asks first, then follows the card's
  status): a session notice's Download symbols / Update symbols button calls it, and DevicePage forwards a deep link
  `{page: "device", tab: "debug", action: "symbols"}` from other pages to it.
- **DebugSessionPanel**: a breakpoint session on one app (helper `debug session` as a `Stream`; commands are
  written to its stdin). Props: `app`, `bundleId`, `appName`, `appRunning`, `sources` (`debug sources` files),
  `hasLocalBuild`, `blocked`; read-only `phase` (`idle|starting|running|stopped|ended|failed`) and `live`.
  `start()`, `send(cmd, extra)`, `end(kill)`. Its Stream's `quitMessage` detaches, so closing the window lets the app run.
  A stop shows its frames at once; Variables says "Reading variables…" (a spinner) while the stop's locals are
  pending, late locals of an earlier stop are dropped (`Model.debugVariablesForStop`), values past the read budget read
  "not read yet" (`Model.debugValueText`) and a partial list offers Read again. Notices are a glyph and text row; one
  with a fix gets a small ghost button (`Model.debugNoticeFix`: once per fix label). Below 640 px the step and Detach
  buttons show only their glyphs, with the name in the tooltip.
- **DebugBacktraceView**: collapsible threads of a captured backtrace. Props: `app`, `backtrace` (`{threads,
  crashedThread, selectedThread}`). The crashed thread, else the selected one, starts open; clicking a frame copies it.
- **DebugFrameRow**: one stack frame (`{index, function, module, file?, line?, inApp}`): your own code in the accent
  colour, file:line, module. Props: `frame`, `selected`, `tooltip`; signal `activated()`.
