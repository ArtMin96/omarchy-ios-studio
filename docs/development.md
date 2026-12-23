# Development reference

The detailed reference for people changing iOS Studio. Start with [ARCHITECTURE.md](../ARCHITECTURE.md) (the
map: processes, layers, patterns) and [CONTRIBUTING.md](../CONTRIBUTING.md) (setup, running in demo mode,
tests, recipes, PR rules).

## File layout

```
shell.qml              window, sidebar, page loader, global keys, IPC handler, overlays
calls.qml              the calls popup, a second entry point: its own process (`qs -n -p calls.qml`), started by the calls listener
AppState.qml           `app`: current page, nav(), toast(), confirm(), settings, every service
core/                  non-visual QML plumbing
  Cli.qml, Stream.qml    one-shot and streaming helper calls
  Resource.qml           one piece of backend data and its state
  Host.qml               overlay stack (singleton)
  CommandCheck.qml       cached `command -v` (singleton)
  Clock.qml              time that only goes forward (singleton)
  ThemeWatcher.qml       follows the Omarchy theme
lib/Model.js           pure helpers: glyphs, PAGES, SHORTCUTS, formatting, run preset rules
lib/Calls.js           pure: a state line of the calls listener checked, which call has the buttons, the words, the popup's place
lib/CallSetup.js       pure: the guided setup of phone calls (which step is next), the check of a typed number
lib/PhoneBook.js       pure: contacts and recent calls from the calls listener, which page of a long list to load next
services/              one service per area: Account, Device, EditorDebug, HotReload, Log, Project, Setup, Test,
                       Toolchain, Watch, CallSetup, PhoneBook (+ PathResults, PagedList); CallService is the client of
                       the calls listener's socket (CallSocket is its Quickshell socket), for the app and the popup
pages/                 one page per sidebar entry
components/            UI building blocks, one folder per area (APIs in components.md)
  common/                shared widgets: Card, ListRow, Sheet, StateView, Theme, LogView, …
  base/                  no files: a qmldir with the parts of common/ that the calls popup shares
  device/                the iPhone page: hero, tabs (Device*View), app data, debug, perf chart, screenshot compare
  people/                lists of people: circle, row, long list, a person's numbers (nothing about calls in them)
  calls/                 the calls popup (calls.qml): CallState (what it shows and does), CallPopup and its parts,
                         CallPress (every press), CallPulse (the answer to the listener's ping), CallPlace, Px
  callspage/             the Calls page: the guided setup, running calls, keypad
  projects/              the Projects page: cards, build panel, sheets (new, packages, format, presets, build settings, unit tests)
  logs/                  the Logs page: device/console/build log tabs, crash browser
  account/               the Apple ID page: sign-in sheet, revoke warning
  settings/              Settings parts: AI agents, editor setup, phone calls
  toolchain/             the Toolchain page: updates
helper/
  run.py                 starts a module of the package (`python3 -I helper/run.py iosstudio …`); bin/ uses it
  root/                  scripts that run as root through pkexec (root-tasks.sh, the Swift hold hook, xcspec.py)
  patches/xtool/         upstream xtool fixes Setup applies before it builds xtool (pins.XTOOL_PATCHES; see setup-steps.md)
  iosstudio/             the helper and the device daemon: one stdlib-only package (the real daemon adds pymobiledevice3)
    __main__.py, cli.py    `<group> <action>` -> features/ module (MODULES), imported lazily
    core/                  shared by everything; used qualified (`output.ok(…)`, `appdirs.STATE_DIR`) so tests can patch it
      output.py              the output protocol: ok()/fail()/event()/step()/progress()/log()/done()/prompt(), HelperError, fix()
      subproc.py             tool_env(kind), run_cmd(), run_group(), Runner (streaming, prompts, cancel, timeout, group kill),
                             stream_cmd(), kill_group(), which(), pymd3_python(), demo_delay()
      fileio.py              atomic_write(), locks, load_json()/save_json(), tail_text(), dir_size(), prune()
      appdirs.py             XDG folders read at call time, sdk_bundle(), tilde(), REPO, settings(), project roots, cache_get()/cache_put()
      flags.py               parse_flags(): --key value / --flag -> dict
      jsonc.py               JSON with comments, span-preserving (editor and agent configs)
      xtool_yml.py           xtool.yml reader and a key update that keeps the rest of the file
      desktop.py             show_in_folder() (FileManager1 over D-Bus, nautilus, xdg-open) and choose() (the portal's
                             file chooser through portal_chooser.py, zenity, kdialog): each way feature-detected
      unitfile.py            exec_path(), condition_path(): a path in the text of a systemd unit (renew and calls)
      portal_chooser.py      a child-process script for the system Python with PyGObject (never imported by the helper)
    calls/                 phone calls: the background listener (systemd user unit), not part of the helper's commands
                             ([calls-protocol.md](calls-protocol.md)). listener.py joins protocol.py, model.py, commands.py, server.py
                             (the socket), mic.py (mute), popup.py, tasks.py, times.py and settings.py; telephony.py (D-Bus) imports gi, bluetooth.py knows the paired iPhones, demo.py is a
                             made-up iPhone. Contacts and recent calls: contacts.py (vCards, search), phonebook.py (when to
                             read, and obexd over D-Bus), sdp.py (where the iPhone's phonebook service is), lists.py (the Calls page's commands).
                             sound.py (the two words of `sound`) and leftovers.py (deleting what a crash left about people) are small on
                             purpose: the helper's `calls` commands load them, and no asyncio, parser or model with them
                             gave_up.py is a program of its own: the one notification when the listener has failed for good
    features/              one module or package per helper group, plus logic the daemon features share
      calls/                 group `calls`: unit.py (ios-studio-calls.service and ios-studio-calls-failed.service),
                             requirements.py, commands.py, contacts.py (the switch for names, installing bluez-obex)
      projects/              groups `projects`, `build`: model.py (discovery, templates), store.py (projects.json, builds.json,
                             build-logs/), build.py (the build flow), runner.py (BuildRunner: xtool output -> events),
                             renew.py (auto-renew timer), commands.py (flags in, JSON out)
      setup/                 groups `setup`, `toolchain`: facts.py, steps.py, installers.py, downloads.py, sources.py, pins.py,
                             xip.py, toolchain.py, runtime.py, channel.py (update channel pins, backups),
                             sdk_version.py (the SDK version apps record), commands.py
                             (GROUPS loads on first use, so modules that need only channel/facts skip it)
      updates/               group `updates` (toolchain updates, tested/latest channel): upstream.py (fetches, ETags,
                             verification), check.py (daily check, cache), model.py (status), apply.py (backup, install,
                             verify, roll back), commands.py
      watch/                 group `watch` (compile on save): fswatch.py (inotify/polling), watcher.py (scheduler),
                             builds.py, lifecycle.py, runtime.py (lock/status files), commands.py
      packages/              group `packages`: manifest.py, manifest_edit.py, add.py, update.py, project.py, swift.py,
                             demo_mode.py, commands.py
      hotreload/             group `hotreload` (hot reload on the iPhone): project_setup.py (the Package.swift block), session.py,
                             state.py (runtime files), buildinfo.py (baseline), patch.py, checks.py, macho.py, signing.py, commands.py
      testing/               group `test` (unit tests on the computer): project.py (package facts, import scan), runner.py
                             (build and run), xctest.py, events.py (output parsers), results.py, store.py (logs, last.json), commands.py
      editor_setup/          group `editor`: editors.py (once per machine), project.py (per project), actions.py, env.py, demo.py
      agents/                group `agents` (connect the MCP server to AI tools): clients.py, writers.py, server.py, rpc.py, demo.py
      account.py             group `account` (xtool)
      signin_server.py       recognises an unavailable Apple sign-in helper server in xtool's output (builds, account)
      appconfig.py           group `app`: launcher shortcut (picker checks), window rules (float, solid, titlebar), about
      debugger.py            group `debug` (LLDB on your own apps); lldb_driver.py runs inside lldb's Python
      lldb_shadow.py         the shadow toolchain lldb runs from, so Swift expressions work for iOS (ensure, for_lldb)
      editor_debug*.py       `debug editor-config` / `editor` / `editor-status`: Debug in editor (VS Code, Zed via lldb-dap)
      screenshots.py         group `screenshots`: baselines and visual diffs
      format.py              `projects format` / `format-lint`: swift-format and SwiftLint
      app_icon.py            `projects icon` / `pick-file`: the app icon from any image (Pillow or ImageMagick)
      build_settings.py, run_presets.py, project_check.py, diagnostics.py   used by projects/
      agent_instructions.py  AGENTS.md / CLAUDE.md for `projects new` and `projects convert` (never overwrites)
      app_data.py            plist <-> JSON, store summaries and rows, reset plans (shared with the daemons)
      ui_inspect.py          UI inspection without a device (shared with device/features/ui/)
      crash_symbols.py       keeps each build's binary + dSYM, resolves crash frames to file:line
      config_files.py        edits other programs' config files without losing anything
      xip_version.py         the Xcode version inside a .xip, without unpacking it
    demo/                  the helper's demo mode: demo.py (router + made-up answers), demo_art.py, debugger_demo.py, hot_reload.py,
                           testing.py, updates_demo.py (toolchain updates; its demo-updates.json also feeds demo `toolchain info`)
    device/                the device daemon, its broker and client
      protocol.py            the wire format (JSON lines, errors)
      backend.py             the Backend base class: what the broker calls on a daemon
      kit.py                 FeatureRegistry + load_features(), Resources, CursorRing
      broker.py              the shared daemon: socket, clients, events, syslog fan-out, idle exit
      client.py              asyncio client (stdlib only, no package imports: the MCP server loads it by path); runtime_base()
      link.py                USB and Wi-Fi transport; network.py, models.py   shared helpers
      real/                  the real daemon: daemon.py (session, tunnel, dispatch, --serve/--once), core.py (what features import),
                             ddi_download.py (the developer image)
      demo/                  the made-up iPhone: daemon.py (DemoBackend), core.py (its shared state)
      features/<name>/       real.py + demo.py (+ core.py and helpers): appdata, appearance, apps (index.py = AppIndex, lookup.py,
                             install.py), cameratest, conditions, console, controls, crashes, ddi, debug, files, hotreload, location,
                             metrics (stats.py), mirror, pairing, pcap, profiles, screen, sysdiagnose, syslog, ui
mcp/
  iosstudio_mcp/         the MCP server (see mcp.md#for-tool-authors)
    server.py, state.py, helper.py, models.py, prompts.py, resources.py, guide.md
    core/                  registry.py (@tool, slim_schemas), jobs.py (JobManager), job_status.py, deadline.py (25 s),
                           budget.py, params.py, errors.py
    backends/              device.py, projects.py, builds.py, console.py, crashes.py
    tools/                 one module per area (123 tools), listed in tools/__init__.py MODULES
  pyproject.toml         its dependencies (installed into a private venv on first run)
  requirements.lock      the exact, hash-pinned dependencies bin/iosstudio-mcp installs
  evaluation.xml, EVALUATION.md   demo-mode evaluation questions and results
bin/                   ios-studio (launcher), iosstudio-helper, iosstudio-deviced, iosstudio-mcp
templates/             Swift app templates used by New app (app-with-tests/ adds Package.swift.template, Sources/AppCore/, Tests/);
                       agent-instructions/ holds AGENTS.md and CLAUDE.md for new projects;
                       hot-reload/ is the runtime package hot reload copies into a project (bump version.txt when it changes)
tests/                 helper/, cli/, mcp/, qml/, e2e/, support/ (shared fakes), fixtures/<area>/
pyproject.toml         dev tools only (pytest and ruff config, the dev dependency group); not a package
install.sh             launcher integration (and --uninstall); from an Omarchy plugin folder it copies the app out first (--update: fast-forwards that copy from the plugin folder)
manifest.json, plugin/ the Omarchy plugin: a bar button that opens, installs or updates iOS Studio (docs/features/omarchy-plugin.md)
.github/               CI and release workflows, release-note categories, scripts/check-version.sh
```

## QML wiring

QML imports between these folders are relative, so qmllint can follow them: a page imports
`"../components/common"` and its own area folder, a component in `components/device/` imports `"../common"`
(and `"../../core"` if it uses Stream, Resource, Host or CommandCheck), and everything imports
`"<up>/lib/Model.js" as Model`. Files in the same folder see each other without an import. Quickshell only
resolves folders it found by following imports from `shell.qml`; pages load by URL, so `shell.qml` imports
`"pages"` to make Quickshell scan them (and through them every `components/` folder). A new folder must be
imported from a file that is already reached, or its types are "not a type" at runtime.

`calls.qml` and `components/calls/` never import `components/common`, `pages` or `qs.Ui`: Quickshell reads every file of an
imported folder before the first frame, and the popup starts at every call. They import `components/base`, a folder with
only a `qmldir` naming the parts of `components/common` the popup shares. A new file in `components/common/` needs its
line in `components/common/qmldir`; `tests/qml/test_calls_popup_start.py` says which.

`shell.qml` creates one `AppState` (`app`), and `AppState` creates every service on it: `app.setup`, `app.toolchain`, `app.account`, `app.device`, `app.projects`, `app.logs`, `app.watch`. Each page gets `required property var app`. Every service exposes `status` (`unknown`, `loading`, `ready`, `needs-setup`, `error`), a `summary` for the Home page and sidebar badges, and `refresh()`.

## Reusing Omarchy's UI kit

The app doesn't ship its own widget library. `install.sh` creates two symlinks in the repo:

```
Commons -> $OMARCHY_PATH/shell/Commons
Ui      -> $OMARCHY_PATH/shell/Ui
```

QML then imports them as `qs.Commons` and `qs.Ui`, the same modules the Omarchy bar uses. Colours come from `Commons.Color.*`, sizes from `Style.font.*`, spacing from `Style.spacing.*`, radii from `Theme.radius` / `radiusSmall` / `radiusLarge` (see [components.md](components.md#design-language)). Don't hard-code pixels or colours. Both links are gitignored, so run `install.sh` after cloning.

Theme changes reach the window two ways: `ThemeWatcher.qml` watches the theme itself, and `install.sh` adds an Omarchy `theme-set` hook that calls `qs ipc -p <repo> call iosstudio applyTheme`.

## Helper protocol

```
bin/iosstudio-helper <group> <action> [--flag value ...]
```

Groups and their modules are in `MODULES` in `helper/iosstudio/cli.py`: `setup`, `toolchain` (features/setup/), `account`, `projects`, `build` (features/projects/), `app` (appconfig.py), `agents` (features/agents/, see [mcp.md](mcp.md)), `debug` (debugger.py; its `editor*` actions in editor_debug.py and editor_debug_bridge.py, see [features/editor-debugging.md](features/editor-debugging.md)), `screenshots`, `editor` (features/editor_setup/), `watch` (features/watch/), `packages` (features/packages/), `hotreload` (features/hotreload/, see [features/hot-reload.md](features/hot-reload.md)), `test` (features/testing/: `test info` and `test run`, see [features/unit-tests.md](features/unit-tests.md)) and `calls` (features/calls/, see [calls-protocol.md](calls-protocol.md#helper-commands-group-calls)). `format` and `format-lint` are short for `projects format` / `projects format-lint`. Each feature's commands and flags are in its page under [features/](features/README.md). `cli.py` imports modules lazily, so one broken module doesn't take the others down. With `IOSSTUDIO_DEMO` set, every command goes to `demo/demo.py` instead.

A one-shot command prints exactly one JSON object and exits 0 (ok), 1 (handled error) or 2 (bad usage):

```json
{"ok": true, "data": {}}
{"ok": false, "error": {"code": "not-signed-in", "message": "You're not signed in to your Apple ID.",
  "fix": {"label": "Sign in", "page": "account", "action": "signin"}}}
```

`message` is written for end users. `fix` deep-links the UI with `page` plus an optional `step`, `action` or `url`. Secrets (password, 2FA code) only travel over stdin, never argv.

Long jobs (installs, builds, sign-in) stream JSON lines: `step`, `progress`, `log`, `notice`, `prompt` and a final `done`. The UI answers a prompt by writing `{"prompt": "<id>", "value": "..."}` to stdin. `Stream.qml` handles this for every service. The Setup-specific events are listed in [setup-steps.md](setup-steps.md).

Root work goes through one `pkexec` per step, so the user sees one password prompt. Never `sudo`: there's no terminal. pkexec never gets a path to our files: `runtime.root_program()` checks `helper/root/root-tasks.sh` and `xcspec.py` against `pins.ROOT_SHA256` and passes their text to `/usr/bin/bash -c`. So **after editing either file, put its new sha256 in `pins.ROOT_SHA256`** (`tests/helper/test_setup_root_security.py` prints it). The script takes only flags, package names and pinned AUR recipe names, never paths, builds AUR packages as a throwaway systemd `DynamicUser` and installs root-only copies of them ([setup-steps.md#safety](setup-steps.md#safety)). `tests/helper/test_setup_root_boundary.py` and `test_setup_aur_build_isolation.py` run it against a fake root (`tests/support/fake_root.py`). The password prompt gets a reason through Omarchy's `omarchy.polkit expect` (`runtime.polkit_reason()`; a no-op on Omarchy before 4.6).

## Device daemon

`services/DeviceService.qml` starts `bin/iosstudio-deviced` when the app opens. That process is only a stdio bridge. The daemon itself is a shared broker on `$XDG_RUNTIME_DIR/ios-studio/deviced.sock` (`helper/iosstudio/device/broker.py`, with `real/daemon.py` or `demo/daemon.py` as its backend). A process started without `XDG_RUNTIME_DIR` (the MCP SDK's `stdio_client` drops it) uses `/run/user/<uid>` when that folder exists and is yours, so it still finds the app's daemon; only without it does everything fall back to `/tmp/ios-studio-<uid>` (`client.runtime_base()`, also used by watch mode). The bridge starts it if it isn't running, and it exits 120 s after its last client leaves, so the app and the MCP server (`helper/iosstudio/device/client.py`) share one tunnel to the phone. Demo mode uses its own socket under `$XDG_RUNTIME_DIR/ios-studio-demo/`. Diagnostics go to `deviced.log` next to the socket.

Requests and replies are JSON lines with an `id`. The daemon also pushes events such as `devices`, `connection` and `syslog`. Pages call it through `app.device.request(cmd, args, callback)` and listen on `app.device.daemonEvent(name, data)`. The Logs page uses the same daemon for the live log and crash reports.

The daemon also has a `--once <cmd> '<json>'` mode for background jobs (the daily auto-renew timer uses it to install), and it writes the last known device state to `~/.local/state/ios-studio/device.json`.

Every command and event is documented in [deviced-protocol.md](deviced-protocol.md).

### Device daemon features

`real/daemon.py` is only the core. Each feature group is a folder `helper/iosstudio/device/features/<name>/` with `real.py` (the phone) and `demo.py` (the made-up iPhone) side by side, plus any shared logic (`core.py`, or named helpers such as `apps/index.py`). At start each daemon imports its side of every folder (`kit.load_features`) and calls its `register(reg)`. When a module fails to import or register, the daemon logs the traceback to `deviced.log`, skips it and keeps serving the rest. `daemon.features` lists what loaded, what failed and which module owns each command. A command name that is already taken makes the second module fail, so two features can't silently shadow each other. Real and demo must register the same names: `tests/helper/test_device_protocol.py::Parity` checks it.

A feature module:

```python
# helper/iosstudio/device/features/perf/real.py
from iosstudio.device.real.core import emit, err   # never import real.daemon (it runs as __main__)
from iosstudio.device.kit import CursorRing

def register(reg):
    ring = CursorRing(max_items=5000, max_bytes=4 << 20)

    @reg.command("perf.start")
    async def start(d, a):                    # d: the Daemon, a: the request args
        s = d.need_session(a)                 # raises no-device / bad-args
        async def open_():
            ...                               # start sampling, return a handle
        async def close(handle, reason):      # reason: released, client, tunnel, session, shutdown, timeout
            ...
        await d.resources.acquire("perf", d.client(), open_, close, scope="tunnel", timeout=600)
        return {"running": True}

    @reg.command("perf.read")
    async def read(d, a):
        return await ring.wait_read(a.get("cursor"), timeout=min(float(a.get("wait", 0)), 20))

    @reg.on_tunnel_drop                       # also: on_client_gone, on_session_end, on_shutdown
    def dropped(d, session): ...

    @reg.info                                 # merged into device.info and the welcome deviceInfo
    def info(d, session): return {}
```

Handlers get `(d, args)` and raise `err(code, message, fix, detail)` for a plain-language error. Any other exception goes through `classify()`, and a connection error drops the tunnel so the session reconnects. `d.client()` is the asking client (`None` in `--once` mode).

The phone must only be reached through the session's existing tunnel. A second tunnel (another `UserspaceRsdTunnel` or `pymobiledevice3 remote ...`) breaks the daemon's link. The session (`s = d.need_session(a)`) offers:

| need | call |
|---|---|
| the RSD | `rsd = await s.get_rsd()` (waits up to 25 s for a reconnect) |
| a lockdown-over-RSD service for one call | `async with s.open_service(AfcService) as afc:` (also `PcapdService`, `DiagnosticsService`, or a coroutine such as `HouseArrestService.create`) |
| the same, kept open until the tunnel drops | `afc = await s.cached_service("afc", AfcService)`; `await s.forget_service("afc")` after it breaks |
| an app's container | `async with s.house_arrest(bundle_id, documents=False) as afc:` (VendContainer, or VendDocuments with `documents=True`) |
| a raw service connection | `conn = await s.service_connection(name, checkin=True)` (caller closes it) |
| the shared DVT connection | `dvt = await s.get_dvt()` (mounts the DDI first) |
| a DVT instrument kept open | `sm = await s.dvt_instrument("sysmon", Sysmontap)`; `s.reset_dvt()` if the channel broke |
| a DVT channel for one call | `async with s.dvt_channel(ProcessControl) as pc:` |
| a DVT connection of its own | `async with s.dedicated_dvt() as dvt:` (long-held things such as the condition inducer) |
| a service of the developer image | `rsd = await s.require_ddi_service("com.apple.coredevice.hid.universalhidservice", "phone controls")` (see below) |
| retry once on a broken DVT link | `await s.dvt_retry(fn)` |
| a loopback port into the phone | `fw = await s.port_forward(service="com.apple.internal.dt.remote.debugproxy")` or `port=8100`; `fw.port`, `await fw.stop()` |
| UDP for device-initiated media | `s.udp_available()`, `s.userspace_udp()`; pymobiledevice3's `screen_stream.open_media_receiver()` uses it by itself |
| USB-only services | `s.require_usb("Packet capture")`, `async with s.usb_lockdown() as lockdown:` |
| feature state | `s.data` (this device), `s.tunnel_data` (cleared when the tunnel drops) |

**Services of the developer image.** The mounted image decides which `com.apple.coredevice.*` services the phone offers, and an image mounted by an older iOS Studio stays until the iPhone restarts. Before opening such a service, call `require_ddi_service(name, what)`:

```python
rsd = await s.require_ddi_service("com.apple.coredevice.hid.universalhidservice", "phone controls")
async with UniversalHIDServiceService(rsd) as hid: ...
```

When the service is in the list the phone sent, and the image hasn't changed since, it returns the RSD at once without asking the phone, so call it before every use. Otherwise it mounts the image if none is (and downloads it first when this computer doesn't have it: past 8 seconds that raises `ddi-downloading` while the download goes on), reads the phone's service list again when the connection's copy is older than the image, and returns the RSD. If the service still is not there, it raises `ddi-outdated` ("The developer image on your iPhone (27A5228h) is too old for phone controls.", with the fix "Update developer image") or `service-missing` when an update wouldn't help. Let all of them reach the client unchanged, and don't retry `ddi-downloading` in a loop. pymobiledevice3's `remote/ddi_services.py` lists the services and the build each came with; for a service that isn't in it, `require_ddi_service` never offers the update. Never call `auto_mount(replace=True)` or `mount_ddi()` from a feature: replacing the image cuts off everyone who uses it, so only the `ddi.update` command does it, on the user's request. Hold what runs on the image in `d.resources`; `ddi.update` then refuses while it's open. Give a new key a plain name in `LABELS` in `features/ddi/core.py`, or add it to `FREE` there if it doesn't need the image.

Import pymobiledevice3 classes the core doesn't load (`HouseArrestService`, `PcapdService`, `DisplayService`, `ConditionInducer`, ...) at the top of your feature module. If pymobiledevice3 changes, only that module fails to load.

`d.resources` (`kit.Resources`) holds things that stay open for clients: a mirror stream, a recording, a condition, a perf tap, a packet capture, a port forward. `acquire(key, client, open_fn, close_fn, scope=..., timeout=...)` counts one hold per client and runs `open_fn` once. `release(key, client)` returns how many holders are left and closes the resource at zero. The resource also closes when its last holder disconnects, after `timeout` seconds (`touch(key)` restarts the timer), on a tunnel drop (`scope="tunnel"`), on a device switch (`"tunnel"` or `"session"`) and at shutdown (all scopes). `forget(key)` drops a resource that ended by itself. Use it for anything that changes the phone, so a crashed client never leaves a network condition switched on. `features/mirror/real.py` (the live view and recordings) is a working example; it also shows the DisplayService video stream over `s.userspace_udp()`.

`kit.CursorRing` buffers streamed entries with bounds on count and bytes. `read(cursor)` returns `entries`, `nextCursor`, `hasMore`, `missed` and `bufferStart`, with the same semantics as the MCP server's `ios_logs_read`.

The demo twin registers the same command names with made-up data. Its handlers get `(ctx, args)`, where `ctx` is the demo backend (`ctx.resources`, `ctx.client()`). A plain `def` handler runs in a worker thread, an `async def` one on the event loop. Shared fake data and `event()` live in `demo/core.py`. Document new commands and events in [deviced-protocol.md](deviced-protocol.md).

To test in parallel checkouts without touching anyone else's daemon, give each one its own runtime directory:

```bash
export IOSSTUDIO_RUNTIME_DIR=$XDG_RUNTIME_DIR/ios-$NAME IOSSTUDIO_DEMO=1   # keep it short: socket paths max out at 107 bytes
python3 helper/run.py iosstudio.device.client daemon.features     # starts this checkout's demo daemon on demand
python3 helper/run.py iosstudio.device.client device.info
python3 helper/run.py iosstudio.device.client daemon.shutdown '{"all": true}'
```

`IOSSTUDIO_RUNTIME_DIR` replaces `$XDG_RUNTIME_DIR` as the base of `ios-studio[-demo]/` (socket, lock, log, demo files) for `bin/iosstudio-deviced`, `device/client.py`, the MCP server and the calls listener with its popup and helper commands. The 107 bytes count the whole path, such as `<base>/ios-studio-demo/deviced.sock`. A real daemon started under it answers every request with `busy` while the default real daemon is running, because a second tunnel would break the first one's connection.

## Running from source

Setup and demo mode are in [CONTRIBUTING.md](../CONTRIBUTING.md#run-it-in-demo-mode). The rest:

```bash
./install.sh                    # once: symlinks, launcher entry, icon, theme hook, opacity rule (README › What the install changes)
qs -p .                         # run from the repo (Ctrl+C to stop)
qs log -p .                     # read the log of a running instance (ios-studio --log does the same)
qs ipc -p . call iosstudio nav projects   # drive it over IPC
bin/iosstudio-helper setup check          # call the helper directly
```

IPC functions: `nav(page)` (also `page:tab`), `navTab(page, tab)`, `refresh()`, `status()`, `applyTheme()`, `toast(text, level)`. `ios-studio <page>` uses `nav` to deep-link. Page names and aliases are in `lib/Model.js`.

Demo mode, `ios-studio --demo[=ready|expiring|fresh] [page]`, runs the whole app on made-up data: a fake account, iPhone and projects. It never touches your Apple account, phone, Hyprland config or real settings. Use it for screenshots and for UI work without a phone. A demo window and a real one can't be open at the same time. The MCP server has its own demo mode (`IOSSTUDIO_DEMO=1`, see [mcp.md](mcp.md#demo-mode)).

Offscreen screenshots use Qt Quick's software backend. At scale 1.25 it draws pills with a flat bottom row, and at scale 1 a button with a fractional width 1 px off; neither happens on screen.

The pictures in `docs/screenshots/` show the real window (`qs -n -p .`, `IOSSTUDIO_DEMO=ready`) at 1280 × 820, scale 1, in the Matte Black theme, on a compositor without a screen: sway as in `tests/support/headless.py`, but with `WLR_RENDERER=gles2` and without `QT_QUICK_BACKEND=software`, taken with `grim`. Give each run its own XDG folders and `IOSSTUDIO_RUNTIME_DIR`, and no session bus. If your own theme is another one, mount Matte Black's `colors.toml`, with the `shell.toml` that `omarchy-theme-set-templates` makes from it, over `~/.local/state/omarchy/current/theme` with `bwrap`; nothing on your desktop changes.
Pages open with the app's IPC (`nav`), buttons are pressed with that file's `Mouse`. The setup steps come from `IOSSTUDIO_DEMO_CALLS=setup`; the lists, Settings and the popup (`calls.qml`) need the demo listener started by hand, as described below. "Connected, but not for calls" isn't in the demo: it is the real listener on the fake Bluetooth of `tests/support/calls.py`. The popup is cut out with 12 px of `#262626` around it. Save lossless 8-bit RGB PNGs, and look at each one zoomed before you commit it.

`setup install` accepts `--dry-run`. `IOSSTUDIO_DEMO_FAIL=linker` or `=package` makes demo builds fail with parsed linker or package errors, without a toolchain. `IOSSTUDIO_DEMO_DELAY` multiplies the demo's pretend-work pauses (build steps, installs, the demo iPhone's UI and debugger); `0` makes them instant, which the tests use. `IOSSTUDIO_DEMO_DDI=old` starts the demo iPhone with an older developer image, to try the update, `=none` without one; `IOSSTUDIO_DEMO_FAIL=ddi` makes its download fail halfway. Two variants for screenshots of fallback states: `IOSSTUDIO_DEMO_DEBUG=plain` debugs as if lldb couldn't be prepared for iOS (no iOS SDK), so `debug check` and sessions report `swiftExpressions` false with the real `expressionsNote` / `lldb-plain` notice and Swift expressions fail as they do in real mode; `IOSSTUDIO_DEMO_APPLE_DEV=outdated` (ready and expiring) puts our omarchy-apple-dev checkout at the previous pin, so Setup's iOS build scripts row offers Update, worded as the real `steps.py` words it, and Toolchain › Updates lists the same update (until a demo update installs the scripts). Toolchain updates have two more: `IOSSTUDIO_DEMO_UPDATES=rollback` makes every demo update fail its post-update check and roll back (the kept failure note), and `IOSSTUDIO_DEMO_UPDATES=interrupted` starts with an ipsw update that was interrupted, so Toolchain › Updates offers Put back until an apply puts it back. The demo's updates state lives in `$XDG_STATE_HOME/ios-studio/demo-updates.json`; delete it to start the story over.

Phone calls have a demo of their own, without D-Bus or Bluetooth: a listener with a made-up iPhone on which every command
works (answer, hang up, swap, mute, tones, dial). In a demo, turning calls on starts this listener by itself (`run.py
iosstudio.demo.calls_demo <owner pid> <its start time>`), as systemd starts the real one, so `ios-studio --demo` alone has
a Calls page that works: calls are off at first, and after Turn on the made-up iPhone is connected, without a call and
with the contacts still off. The demo's listener ends when calls are turned off or when the program that turned them on
ends (the app, a shell, a test); the pid and the start time together name that program for good. A helper whose own
program has already ended starts none and answers as if the service didn't start. Once the switch is on, `calls status`
starts it too, as a login would, and `calls restart` ends it and starts a new one. A listener started by hand is used
and left alone.

`IOSSTUDIO_DEMO_CALLS` picks what is going on when the listener starts: `incoming`,
`active`, `waiting` (a second call), `withheld`, `dialing`, `none`, or `no-bluetooth` / `no-telephony` for the states without an
iPhone. It doesn't open the popup by itself; `IOSSTUDIO_DEMO_POPUP=1` makes it. It has 40 made-up
contacts in many scripts, some with a drawn picture, and 30 recent calls with times relative to its start.
`IOSSTUDIO_DEMO_CONTACTS` is `ready` (the default), `off`, `loading`, `not-allowed` or `unavailable` (the package is missing,
until `calls contacts --install`). For the Calls page without a call, start it with `IOSSTUDIO_DEMO_CALLS=none`.

`IOSSTUDIO_DEMO_CALLS=setup` starts from nothing, for the guided setup: calls and contacts are off, the package is missing and no
iPhone is paired. What the user does outside the app has a stand-in:

| Step | In the demo |
|---|---|
| pairing in the Bluetooth panel | the socket's `connect` while `iphone` is `none`: it answers at once, then `paired`, `connected` and `ready` follow, 3 s apart. The real listener answers `no-phone` there |
| the password for `bluez-obex` | `calls contacts --install`. Until then `contacts` is `unavailable` |
| Sync Contacts on the iPhone | 8 s under `contacts-watch`: `not-allowed` until then, `loading`, and `ready` 3 s later |

Everything else answers as in the other demos. The switches and the package are remembered in `$XDG_STATE_HOME/ios-studio/`
(`demo-calls*.json`), the rest by the listener: delete those files and start it again to begin anew.

To start the listener by hand, in a terminal that stays open (Ctrl+C ends it):

```bash
export IOSSTUDIO_RUNTIME_DIR=$XDG_RUNTIME_DIR/ios-$NAME      # calls.sock is in ios-studio-demo/ inside it
IOSSTUDIO_DEMO=1 IOSSTUDIO_DEMO_CALLS=incoming /usr/bin/python3 -I helper/run.py iosstudio.calls.listener
```

For the helper's `calls` commands the same values mean that calls are on, `no-bluetooth` that the adapter is off, and `off` (the
default), `setup`, `old-pipewire` and `no-adapter` that they are off. The demo's switches and choice of sound are in
`$XDG_STATE_HOME/ios-studio/demo-calls.json`.

## Tests

| Area | Folder | Command |
|---|---|---|
| Helper and daemon modules, in process (stdlib only) | `tests/helper/` | `.venv/bin/pytest tests/helper` |
| The helper as a subprocess, fake xtool/swift/swift-format (`slow`) | `tests/cli/` | `.venv/bin/pytest tests/cli` |
| MCP tools (`mcp`; need mcp, pydantic, pillow) | `tests/mcp/` | `.venv/bin/pytest tests/mcp` |
| QML core: `Resource`, the services' logic and `lib/*.js` (`qmltestrunner` from `qt6-declarative`; skipped without it), and the calls popup's real window on a compositor without a screen (`test_calls_popup_window.py`; needs `sway`, `grim`, `qs`; skipped without them) | `tests/qml/` | `.venv/bin/pytest tests/qml` |
| QML pages and components with real clicks and keys, offscreen (same program) | `tests/qml/ui/` | `.venv/bin/pytest tests/qml/test_qml_ui.py` |
| Real Swift toolchain, network (`slow`, `network`); the calls popup under the real listener on a compositor without a screen (`test_calls_popup.py`; needs `sway`, `grim`, `qs` and Omarchy's UI kit, so it runs on a developer's computer and skips in CI) | `tests/e2e/` | `.venv/bin/pytest tests/e2e -m ""` |
| Everything CI runs | `tests/` | `.venv/bin/pytest --durations=15` |

`pytest` skips `network` tests by default (`addopts` in `pyproject.toml`); `-m ""` runs everything, `-m "not slow"` skips
the subprocess and toolchain tests. `tests/conftest.py` points every `XDG_*` folder, `IOSSTUDIO_RUNTIME_DIR` and `TMPDIR`
into pytest's own numbered temp folder (`/tmp/pytest-of-$USER/pytest-N`, of which pytest keeps the last 3; a killed
run's folder rotates out too) and sets `IOSSTUDIO_DEMO_DELAY=0`. Shared fakes are in `tests/support/` (`import support`), fixtures in
`tests/fixtures/<area>/`, and `pyproject.toml` puts `helper/`, `mcp/` and `tests/` on the path. Patch a shared folder
or output where the code reads it (`mock.patch.object(appdirs, "STATE_DIR", …)`). No test needs xtool, pymobiledevice3,
an iPhone or your home folder; tests that use Swift, `swift-format` or `llvm-symbolizer` skip without them.

`tests/support/real_system.py` keeps tests away from the real system. The kernel's `no_new_privs` flag is set on the test
process and so on everything it starts: a setuid program (`pkexec`, `sudo`, `su`) gains no rights, however it is called.
`IOSSTUDIO_NO_ROOT=1` makes `runtime.run_root()` refuse before it starts anything (it can only refuse, never allow), `HOME` is a
folder of the run (`real_system.real_home()` is for the few tests that read a Swift SDK or CrashLab), and D-Bus addresses
lead nowhere. All three are in the environment of every process a test starts, also when the test wrote that environment
itself. The test process also refuses to start a system `pkexec`, `sudo` or `swift sdk remove`, bare or behind `env`,
`timeout`, `bash -c` and the like, so that the test that tries it fails with a clear message. Setup's programs run with `/usr/bin` first on `PATH`, so a
fake on `PATH` is skipped there: patch the call, or use `tests/support/fake_root.py`, which replaces `pkexec` by its path.

Every test has a hard limit: `tests/support/hang_guard.py` (a pytest plugin that `tests/conftest.py` loads) ends the
whole run with exit status 1 when one test runs longer than `IOSSTUDIO_TEST_TIMEOUT` seconds (default 600; `0` turns it
off), after printing every thread's stack to the terminal. It uses `faulthandler`, which waits and prints without the
GIL, so it fires even while a thread is stuck in a C call (lldb, a socket read). The slowest test takes about 30 s, so
hitting the limit means a hang. Give every subprocess a test starts its own timeout too.

The tests that drive the real lldb instead of a phone (`tests/cli/test_debug_session_hardening_cli.py`,
`tests/cli/test_editor_debug_cli.py`, with `IOSSTUDIO_DEBUG_PLATFORM=remote-linux`) use `tests/support/lldb_target.py`:
`build()` compiles a small C program (`cc -g -O0`) that prints its pid and calls `tick()` every 50 ms until it's
killed (at most 10 minutes), with a `BREAK_LINE` for breakpoints; `start_target()` runs it and reads its pid;
`start_gdbserver()` runs `lldb-server gdbserver 127.0.0.1:0`, which picks a free port itself and reports it through a
pipe, so there's no race over ports between parallel runs, and logs to a file a failing test can show. Each start has a
30 s timeout and every process is killed at the test's cleanup. These tests skip without the toolchain's
`lldb-server`, lldb's Python or `cc`.

Hot reload's tests (listed in [features/hot-reload.md](features/hot-reload.md#tests)) use these hooks: `IOSSTUDIO_HOT_RELOAD_TEMPLATES` replaces `templates/hot-reload/` (stand-in runtime packages), `IOSSTUDIO_XTOOL_DATA` replaces xtool's data folder `~/.config/xtool/data` (a throwaway signing identity made with openssl, never yours), `IOSSTUDIO_RCODESIGN` is the rcodesign to run (a fake), and `IOSSTUDIO_SWIFT` the `swift` that checks `Package.swift` (shared with the packages feature). `IOSSTUDIO_E2E_CRASHLAB` points `tests/helper/test_hot_reload_e2e.py` at an already built copy of CrashLab, which it edits in place, to skip the first build of about 4 minutes.

Phone calls ([calls-protocol.md](calls-protocol.md)) are tested at four levels, and no test uses the real obexd, this
computer's Bluetooth or its sound. Numbers and names in them are placeholders.

- In process, without gi (`tests/helper/test_calls_*.py`): `test_calls_logic.py` has everything but D-Bus (wire format,
  state, which command fits which calls, the socket, the microphone's stream), `test_calls_state_fields.py` what a state
  line is made of, `test_calls_mic.py` whose mute a mute is, `test_calls_popup_watchdog.py` the popup's process and its
  limits on a clock that jumps, `test_calls_fallback_notification.py` that the notification for a popup that can't be shown
  names nobody, `test_calls_bluetooth.py` which paired device is an iPhone, `test_calls_bluetooth_news.py` which of
  BlueZ's property changes are news at all (signal strength isn't), `test_calls_settings.py` what is remembered
  when a settings file is damaged (only a saved `true` turns contacts on), `test_calls_socket_path.py` where the
  socket is in every case, `test_calls_leftovers.py` what is deleted after a crash, by its exact name,
  `test_calls_state_lines.py` that a line goes out only when the state changed, and `test_calls_server_stop.py` that a stop
  leaves no connection open. Contacts and recent calls:
  `test_calls_contacts.py` (vCards; `IOSSTUDIO_FUZZ=60` runs its fuzz test for a minute), `test_calls_pictures.py` (what
  a photo may cost a decoder), `test_calls_png_budget.py` (what the PNG photos of a whole phonebook may cost the
  listener: the bytes that come out of zlib are counted), `test_calls_number_lookup.py` (whose number it is, held
  against a plain reading of every number, and that a lookup doesn't read through them), `test_calls_lists.py` and
  `test_calls_recents_list.py` (the Calls page's commands),
  `test_calls_phonebook.py` and `test_calls_phonebook_memory.py` (when to read, and what is remembered of which
  iPhone), `test_calls_stopped_read.py` (a read that ends early leaves no phonebook in memory; with the garbage
  collector off, in the test run's Python and in `/usr/bin/python3`), `test_calls_watch_limit.py` (`contacts-watch`
  ends), `test_calls_sdp.py` (the phone's answers about its
  services, over a local socket). Three files also run the real D-Bus code under the system Python against
  `tests/support/fake_obex.py`, a stand-in for BlueZ's obexd that crashes when a session doesn't use RFCOMM:
  `test_calls_phonebook.py`, `test_calls_sdp_failures.py` and `test_calls_transfer_cap.py`.
- The listener as a process (`tests/cli/test_calls_*.py`): `test_calls_listener.py` runs the real listener on a private
  `dbus-daemon` with `tests/support/fake_telephony.py`: PipeWire's telephony interfaces, objects, signals and errors, a
  BlueZ and a notification service. The test plays the iPhone through it (`bus.op("call", State="incoming")`) and the
  popup through the socket; `tests/support/calls.py` has both sides and stand-ins for `qs`, `pw-dump` and `pw-cli`
  (`reported()` says what the mixer was told). The same rig carries `test_calls_connecting.py` (one attempt per iPhone,
  BlueZ's "in progress", `connecting`), `test_calls_mute_earlier.py` (a mixer's mute of an earlier call),
  `test_calls_notification_text.py` (a notification's body goes out escaped), `test_calls_bluez_storm.py` (BlueZ's
  news about signal strength is dropped in the thread that receives it: what is handed to the loop is counted) and
  `test_calls_parity.py` (the demo's listener refuses what the real one refuses, in the same words). `test_calls_listener_lifecycle.py` has how the
  listener starts, restarts and stops: what it tells systemd, no PyGObject, a unit or runtime folder it can't write to,
  and its socket; `test_calls_notify.py` has when it says READY, `test_calls_state_lines_listener.py` that repeated news
  from D-Bus sends no line, `test_calls_core_limit.py` and `test_calls_popup_core.py` that neither it nor its popup can
  leave a core dump, also without the unit. `PATIENT` in `tests/support/calls.py` gives the
  listener's own limits the tests' 15 s; a test about a limit passes its own in `tune`.
  `ListenerProcess(..., autostart=False)` and `spawn()` are for a test that watches the start. Folders for sockets come
  from `tests/support/short_dir.py` (`short_dir(prefix)`: inside the run's own runtime folder, never loose in `/tmp`;
  `support.headless.short_folder` is the same helper). They need `dbus-daemon` and PyGObject for
  `/usr/bin/python3` (Omarchy has both) and skip without them, unless `IOSSTUDIO_TESTS_DBUS=required` is set, as in CI;
  `tests/helper/test_calls_test_support.py` tests that rig itself: a computer that lacks a part makes them skip, not fail.
- The helper's `calls` commands: `tests/cli/test_calls_command.py` (the commands and the unit files with a fake
  `systemctl`, the unit checked by the real `systemd-analyze` where there is one), `test_calls_errors.py` (every error
  is a plain sentence with a way back to Settings, and a program that doesn't answer is ended), `test_calls_restart.py`
  (`calls restart`: the switch stays on, and what fails is the start), `test_calls_imports.py` (which modules a command
  has loaded when it ends: nothing of the listener, so no asyncio, and nothing of projects),
  `test_calls_status_limits.py` (how long they take when systemd, the listener or Bluetooth hangs), `test_calls_demo_listener.py` (plain demo mode
  starts and ends its own listener, and leaves none behind) and `test_install_sh_uninstall_calls.py` (uninstalling turns
  calls off first, and stops when it can't). Two run under the real systemd, with units of a name of their own that are
  gone afterwards, and skip without a user manager, unless `IOSSTUDIO_TESTS_SYSTEMD=required` is set, as in CI's Python
  jobs: `test_calls_unit_limits.py`
  (the listener and a read of the contacts under the unit's own restrictions; a kind of socket that the unit doesn't
  allow also fails a test that needs neither) and `test_calls_gave_up.py` (the notice when the listener has failed for
  good, and that both units come and go together). `test_calls_unit_environment.py` has the PATH and the variables that the
  units take out of the session's environment.
- QML: `tests/qml/tst_calls_model.qml` (`lib/Calls.js`), `tst_calls_place.qml` (where the popup is),
  `tst_calls_app.qml`, `tst_calls_setup_steps.qml` and `tst_calls_setup_errors.qml` (`lib/CallSetup.js`),
  `tst_phone_book.qml`, `tst_phone_book_photos.qml` and `tst_calls_row_dials.qml` (`lib/PhoneBook.js` and its service:
  the pictures, and which numbers a row dials); the pages and the popup with clicks in `tests/qml/ui/tst_calls_*.qml`, the
  lists of people in `tst_people_list_*.qml` and `tst_person_circle.qml`.
  `tests/qml/test_calls_fix_actions.py` holds every `fix.action` of the helper's `calls` group against the actions the
  app knows. Two tests start the popup's real window (`qs -n -p calls.qml`)
  on `tests/support/headless.py`, sway without a screen: `tests/qml/test_calls_popup_window.py` with a stand-in for
  the listener (`tests/support/calls_socket.py`) and for Omarchy's UI kit, so it runs in CI's QML job, and
  `tests/e2e/test_calls_popup.py` under the real listener with Omarchy's own kit, where every step waits for what
  happens and none for a fixed time. `tests/qml/test_calls_popup_start.py` counts on the same screen which files the popup
  reads before its first picture. All three need `sway`, `grim` and `qs`. The stand-in says what the real listener says
  (`tests/helper/test_calls_fake_shape.py`); `python3 tests/support/calls_socket.py` serves it at the socket where the
  popup looks, to try the popup by hand.
- The docs: `tests/helper/test_docs_calls_protocol.py` holds [calls-protocol.md](calls-protocol.md) to the code (every
  command, error code and state field, both ways), `tests/mcp/test_mcp_no_calls.py` keeps calls out of an agent's reach.

`tests/qml/ui/tst_*.qml` load the app's real pages and components and click and type at them. `tests/support/qml/` stands in
for what qmltestrunner doesn't have: `Quickshell` and Omarchy's `qs.Commons` and `qs.Ui`, only as much as the tested files
use. `test_qml_ui.py` runs them on a copy of the tree made of links, with `qmldir` files that make the singletons known. Time
is under the test's control: `Date.passed` adds to `Clock.now()`.

Unit tests (the `test` group, [features/unit-tests.md](features/unit-tests.md)) run against a fake `swift`: `IOSSTUDIO_SWIFT` points at `tests/support/fake_swift_tests.py`, which answers `dump-package`, `build` and `test` from real Swift 6.4.2 output in `tests/fixtures/swift-test/` (XCTest consoles, Swift Testing event streams, a crash, a compile error, filters). `FAKE_SWIFT_SCENARIO` picks the outcome (`pass`, `fail`, `crash`, `compile`, `nomodule`, `noproduct`, `notests`, `nonative`, `nofound`, `slow`, `hang`), and `IOSSTUDIO_TEST_BUILD_TIMEOUT` / `IOSSTUDIO_TEST_RUN_TIMEOUT` shorten the 20 and 10 minute limits. `tests/helper/test_template_app_with_tests.py` also builds the App with unit tests template and runs its tests with the real `/usr/bin/swift` when it's installed.

## CI

`.github/workflows/ci.yml` runs on every pull request, on pushes to `main` and by hand (Actions › CI › Run workflow). A newer push to the same branch cancels the older run. It has three kinds of job:

- Python, on 3.11 (the oldest the helper runs on, because of `tomllib`), 3.14 (what Omarchy ships) and 3.15: two jobs for each, side by side, because one after the other they no longer fit into the job's 15 minutes. Both install PyGObject and `dbus-daemon` for the system Python and set `IOSSTUDIO_TESTS_DBUS=required`, so the D-Bus tests run instead of skipping. They also check that the runner's systemd user manager answers and set `IOSSTUDIO_TESTS_SYSTEMD=required`, so the tests of the calls units run instead of skipping; the QML job's container has no systemd and runs none of them.
  - "helper" compiles every file in `helper/`, `mcp/` and `tests/`, then runs `tests/helper` and `tests/cli` with that Python and only pytest installed (the helper must stay stdlib-only), with `--durations=15`.
  - "all" makes the dev venv with `uv sync --group dev` and runs every test but the `network` ones in it (`tests/helper` and `tests/cli` again, the phone call tests included: here Pillow and the MCP packages are installed, and the tests that need those skip in the other job), with `--durations=15`. Then it checks that `bin/iosstudio-mcp --prepare` (the same uv path users get) still builds the MCP venv from `mcp/requirements.lock` with hashes required.

  No test needs xtool, pymobiledevice3, an iPhone or your home folder: they use fake tools, fixtures and temp folders.
- Lint: ruff 0.17.4 with the rules in `pyproject.toml`: pyflakes, pycodestyle's real errors (unused imports and variables, undefined names, syntax) and import order (`I`, fixable with `ruff check --fix`), no style rules. `E731` (a lambda assigned to a name) and `E741` (names like `l`) are off. Then shellcheck at warning level on `install.sh`, `plugin/app.sh`, the shell scripts in `bin/`, `helper/root/`, `.github/scripts/` and the dSYM fixture's `build.sh`.
- QML: qmllint on every `.qml` file in an `archlinux:latest` container with `qt6-declarative`, `quickshell`, `sway` and `grim` from Arch's repos (installed with `--assume-installed ttf-font`: sway would otherwise bring a font of its own, "monospace" would be another font than on a developer's computer, and the tests that measure lines would fail). `qs.Commons` and `qs.Ui` are symlinks into Omarchy's shell that only `install.sh` makes, so their imports don't resolve there. qmllint's default levels only fail on syntax errors; the thousands of unresolved-import, unqualified and missing-property warnings that follow from that are counted in the log but don't fail the job. The same job runs `tests/qml` with `IOSSTUDIO_TESTS_QML=required`, so a missing `qmltestrunner`, `sway` or `grim` fails it instead of skipping; the Python jobs, which have none of them, skip those tests. `sway` and `grim` are for the calls popup's real window (`tests/qml/test_calls_popup_window.py`): a compositor without a screen, and its screenshots. They use the stand-ins in `tests/support/qml/`, not Omarchy's kit.

To run the same checks locally:

```bash
python3 -m compileall -q helper mcp tests        # writes __pycache__ folders (gitignored)
python3 -m pytest tests/helper tests/cli           # stdlib + pytest only
uv sync --group dev && .venv/bin/pytest --durations=15
.venv/bin/ruff check                               # or: uvx ruff@0.17.4 check
shellcheck --severity=warning install.sh plugin/app.sh bin/ios-studio bin/iosstudio-helper bin/iosstudio-deviced bin/iosstudio-mcp helper/root/*.sh tests/fixtures/crash-symbolication/build.sh .github/scripts/*.sh
/usr/lib/qt6/bin/qmllint $(git ls-files '*.qml') >/dev/null; echo $?   # 0 unless there's a syntax error
actionlint                                         # the workflow files themselves
```

## Releases

Pushing a tag `vX.Y.Z` runs `.github/workflows/release.yml`. It checks that the tag matches the version files (`.github/scripts/check-version.sh`), runs the CI jobs above, then creates a GitHub Release with notes generated from the merged pull requests, grouped by label as set in `.github/release.yml` (enhancement, bug, mcp, ui/accessibility, documentation, ci, then everything else). It attaches `ios-studio-X.Y.Z.tar.gz` (a `git archive` of the tag) and `ios-studio-X.Y.Z.tar.gz.sha256`. A tag with a suffix, like `v0.2.0-rc1`, is published as a pre-release and checked against its base version (0.2.0). Only the last job can write to the repo (`contents: write`).

To make a release:

1. Bump the version in all three files to the same `X.Y.Z`: `readonly property string version` in `AppState.qml` (Settings › About shows it), `version` in `mcp/pyproject.toml` and `version` in `manifest.json` (the Omarchy plugin). Changing `pyproject.toml` or `requirements.lock` makes each user's MCP venv rebuild once on its next start.
2. Merge that through a pull request, then tag the merge commit on `main` and push the tag:

   ```bash
   git switch main && git pull
   .github/scripts/check-version.sh v0.2.0    # prints 0.2.0, or says which file is still behind
   git tag -a v0.2.0 -m "iOS Studio 0.2.0"
   git push origin v0.2.0
   ```

3. Watch Actions › Release. If the version check fails, the job names the file that differs: delete the tag (`git push origin :v0.2.0 && git tag -d v0.2.0`), fix it and tag again.

No tag has been pushed yet, so users install `main`. Once one exists, they can pin it by cloning the tag (`git clone --branch <tag>`) or from its tarball; the README's Install section says so without naming a version. When you publish the first release, update that paragraph.

## Where things live

The paths below are the defaults: `$XDG_CONFIG_HOME`, `$XDG_STATE_HOME`, `$XDG_CACHE_HOME` and `$XDG_DATA_HOME` replace `~/.config`, `~/.local/state`, `~/.cache` and `~/.local/share` when set, for the app, helper, daemon and MCP server alike.

| What | Path |
|---|---|
| Settings | `~/.config/ios-studio/settings.json` |
| State (build history, renewals, device, setup progress; projects.json has each project's build settings and run presets; editor-auto.json what editor setup wrote into each project) | `~/.local/state/ios-studio/` |
| The user's own display settings of an iPhone while iOS Studio has changed them (one file per iPhone, deleted on Restore) | `~/.local/state/ios-studio/appearance/` |
| Latest lint result per project (format and lint) | `~/.local/state/ios-studio/lint/` |
| Full diffs of format dry runs that didn't fit (the newest 10 are kept) | `~/.cache/ios-studio/format/` |
| Swift packages: manifest descriptions, product lists and SwiftPM scratch folders (the newest 100 of each), full `Package.swift` diffs that didn't fit (the newest 10) | `~/.cache/ios-studio/packages/` |
| One lock per project so two package changes never run at once | `~/.local/state/ios-studio/packages/` |
| Build logs (the newest 300 builds' logs are kept) | `~/.local/state/ios-studio/build-logs/` |
| Unit test runs: one log per run (the newest 20, 50 MB in all), each project's last run (`last.json`, 100 projects) and a lock per project (`locks/`) | `~/.local/state/ios-studio/test-runs/` |
| Which sign-in strings the installed `xtool` contains, until the file changes (one small entry) | `~/.cache/ios-studio/xtool-strings.json` |
| Unit tests: package facts from `swift package dump-package` (200 projects) and which build system each Swift accepts | `~/.cache/ios-studio/test-packages.json` |
| Unit tests: the test build, apart from xtool's | `<project>/.build/host-tests/` |
| Cache (screenshots, crash files, account lists, each iPhone's app list `apps-<udid>.json`) | `~/.cache/ios-studio/` |
| Large MCP results saved to a file | `~/.cache/ios-studio/mcp/` |
| Kept builds for crash symbolication (binary + dSYM per UUID; last 10 per project, 1 GB in total) | `~/.cache/ios-studio/symbols/` |
| Screenshots, screen recordings, packet captures, metrics CSVs and memgraphs, camera test results, sysdiagnoses (the oldest are deleted past a count and size cap, see `fileio.prune`) | `~/.cache/ios-studio/screens/`, `recordings/`, `captures/`, `metrics/`, `cameratest/`, `sysdiagnose/` |
| App executables unpacked from `.ipa` files for the debugger (the newest 2 per project) | `~/.cache/ios-studio/debug-builds/` |
| The debugger's shadow toolchain (lldb, lldb-dap and liblldb as hard links, reflinks or copies, with the iOS SDK's Swift resource dir; `.stamp` decides reuse; one tree per toolchain, the newest 2 kept; `.build.*`/`.old.*` leftovers removed by the next build) | `~/.cache/ios-studio/lldb-ios/<hash>/` |
| The editors' lldb-dap launcher: a small `sh` script at a fixed path that runs the shadow's lldb-dap, else the toolchain's own; rewritten only when its text changes (Debug in editor, Settings › Code editor); one file, nothing to prune | `~/.cache/ios-studio/lldb-ios/lldb-dap` |
| Debug in editor: each app's attach file (`<bundle id>.lldb`), its running bridge (`<bundle id>.json`) and the lldb commands they load (the newest 20 apps) | `~/.local/state/ios-studio/editor-debug/` |
| Hot reload: each project's baseline (build commands, sources and objects as built, the app's executable) and its signed patches (the newest 10); 300 MB in all, the oldest projects go first, never one with a running session; staging folders (`.<key>-…`) go after 6 hours | `~/.cache/ios-studio/hot-reload/<key>/` (key: the first 12 hex digits of the SHA-1 of the project path) |
| Hot reload in a project: the runtime package (or its no-op stub) and a `.gitignore` of `*`; the managed block at the end of `Package.swift` | `<project>/.iosstudio/hot-reload/` |
| Hot reload sessions: `hotreload-<key>.lock`, `hotreload-<key>.json` (snapshot and the last 20 reloads), `hotreload-<key>-control.json` (pause/resume); a stopped session's files go after 24 hours, lock files without a holder or a state file after a minute | `$XDG_RUNTIME_DIR/ios-studio/` (same base as watch mode) |
| Watch mode (lock, status, events, owners, log; demo mode uses `ios-studio-demo/`) | `$XDG_RUNTIME_DIR/ios-studio/watch*` (`$IOSSTUDIO_RUNTIME_DIR` overrides the base; without `XDG_RUNTIME_DIR`, `/run/user/<uid>` when it's yours, else `/tmp/ios-studio-<uid>`: `device/client.py: runtime_base()`, shared with the device daemon) |
| Phone calls: the listener's unit and the one that says when it has failed for good (both only while calls are on) | `~/.config/systemd/user/ios-studio-calls.service`, `ios-studio-calls-failed.service` |
| Phone calls: where a call's sound goes, whether to read the contacts, and where the popup was dragged to on each monitor (the last 16). Three small files without a number or name; turning calls off keeps them, so the choices are there again | `~/.local/state/ios-studio/calls.json`, `calls-contacts.json`, `calls-popup.json` |
| Phone calls, in the runtime folder, which is memory: the listener's socket and lock; since when the running calls are active (`call-times.json`, only during a call); a contact's photo while its call runs or the Calls page shows it (at most 64 for the page); the phonebook for the moment `obexd` needs to open its file. No other file has a number or a name. The listener deletes them as it goes, and turning calls off deletes what a crashed one left | `$XDG_RUNTIME_DIR/ios-studio/calls.sock`, `calls.lock`, `call-times.json`, `call-photos/` and `phonebook-*/` |
| Compiled Python modules of the helper, daemon and MCP server | `~/.cache/ios-studio/pycache/` |
| Debug symbols, per iOS version | `~/.cache/ios-studio/DeviceSupport/` |
| App data: copies of an app's SwiftData / Core Data stores (pulled again when they change; the 5 most recently used apps) its preferences file before each change (the newest 10 per app), and its recent changes for the `reverted` check (`writes.json`) | `~/.cache/ios-studio/appdata/<bundle id>/` |
| Imported photos and videos (default) | `~/Pictures/iPhone` |
| pymobiledevice3 venv | `~/.local/share/ios-studio/venv` |
| MCP server venv | `~/.local/share/ios-studio/mcp-venv` |
| Config backups made by Settings › AI agents | `~/.local/state/ios-studio/backups/` |
| App checkout | anywhere; the README clones into `~/.local/share/omarchy-ios-studio`. `install.sh` and `bin/ios-studio` find it from their own path |
| Launcher command | `~/.local/bin/ios-studio` (symlink into the checkout) |
| Omarchy plugin (the bar button) | `~/.config/omarchy/plugins/io.github.artmin96.ios-studio/`, a clone `omarchy plugin add` makes; iOS Studio itself runs from `~/.local/share/omarchy-ios-studio` |
| Desktop entry, icon | `~/.local/share/applications/ios-studio.desktop`, `~/.local/share/icons/hicolor/scalable/apps/ios-studio.svg` |
| New apps (default) | `~/Developer`; scanned roots default to whichever of `~/Developer`, `~/Projects`, `~/Code`, `~/src`, … exist (`appdirs.default_project_roots()`) |
| Apple sign-in (owned by xtool) | `~/.config/xtool` |

## Conventions

The UI and error rules are in [ARCHITECTURE.md](../ARCHITECTURE.md#key-patterns). Also:

- Every async surface has a loading, empty and error state. Errors show the plain `message` and a fix button.
- Destructive actions go through `app.confirm({...})` with Cancel as the default.
- Desktop notifications (`omarchy-notification-send`) only fire while the window isn't focused.
- Nothing animates unseen: an `Icon` with `spinning` turns only while it's visible and the window isn't hidden, a
  StatusPill's `level: "busy"` is bound to work that is running (never left on a hidden pill), and an endless
  animation of your own checks `visible` too. A hidden spinner keeps the whole window redrawing.
- Settings edits to Hyprland files only touch marker-delimited blocks, back the file up first (unique names, newest 10 per file), write atomically with fsync, and roll back to the exact previous bytes (atomically, then reload again) when `hyprctl reload` fails, `hyprctl configerrors` fails, times out or can't be read, or reports an error that wasn't in the before-snapshot (`appconfig._replace`). Without a running Hyprland (`HYPRLAND_INSTANCE_SIGNATURE` unset) the change is checked first with `Hyprland --verify-config` on a temp copy of the config folder, or made with a `note` saying it wasn't checked. A missing hyprland.lua/bindings.lua is never created (`hypr-config` error). The auto-renew service unit has `ConditionFileIsExecutable=` on the helper, so a deleted app folder skips the timer's run instead of failing and retrying.

## Reference

- [components.md](components.md): the page contract and every shared component's API
- [deviced-protocol.md](deviced-protocol.md): device daemon commands and events
- [setup-steps.md](setup-steps.md): the Setup steps, what each installs, and the install events
- [features/](features/README.md): one page per feature: how it works, its limits, the agent tools and the code
