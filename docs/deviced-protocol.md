# Device daemon protocol (`bin/iosstudio-deviced`)

Clients: `services/DeviceService.qml` (iPhone page), `services/LogService.qml` (Logs page, through
`app.device.request()` / `app.device.daemonEvent`) and the MCP server (`mcp/`, through
`helper/iosstudio/device/client.py`).

The daemon is one long-running Python process per user (pymobiledevice3 venv, see
`subproc.pymd3_python()` in helper/iosstudio/core/). It owns the only tunnel to the iPhone and is shared: the GUI, the MCP
server and `--once` jobs all talk to the same process over a Unix socket (see [Broker](#broker)).
`bin/iosstudio-deviced` with no arguments is a stdio bridge to it, so a client can talk JSON
lines over stdin/stdout without knowing about the socket. stderr is free-form debug text (never parse it).

## Broker

```
$XDG_RUNTIME_DIR/ios-studio/deviced.sock         real phone   (mode 0600, directory 0700)
$XDG_RUNTIME_DIR/ios-studio-demo/deviced.sock    demo mode    (IOSSTUDIO_DEMO set; fake iPhone)
  deviced.lock   flock held by the live daemon (single instance)
  deviced.log    the daemon's stderr (truncated at each start)
```

`IOSSTUDIO_RUNTIME_DIR=<dir>` replaces `$XDG_RUNTIME_DIR` in both paths, for the bridge, the
daemons and `client.py`. It gives a checkout or test run a private daemon. A real daemon
under a custom directory answers every request with `busy` while the default one is live, because
a second tunnel would break the first one's link.

| invocation | what it does |
|---|---|
| `iosstudio-deviced` | connects to the socket; if nothing answers it starts `iosstudio-deviced --serve` detached (own session) and waits for the socket (≤30 s). Then it bridges stdin↔socket until either side closes. stdlib python, starts in ~0.1 s. |
| `iosstudio-deviced --serve` | becomes the daemon: takes the lock (exits 0 if another daemon is live), removes a stale socket, listens, then loads pymobiledevice3. Normally only started by the bridge or `client.py`. |
| `iosstudio-deviced --once <cmd> '<json>'` | one request through the live daemon if there is one (no second tunnel), otherwise the standalone one-shot mode below. |

Implementation: `helper/iosstudio/device/broker.py` (stdlib), shared by `helper/iosstudio/device/real/daemon.py` and
`helper/iosstudio/device/demo/daemon.py`. Each daemon is a small core (session, tunnel, devices, dispatch) plus
one folder per command group in `helper/iosstudio/device/features/<name>/`, with `real.py` and `demo.py` side by
side (see [Inside the daemon](#inside-the-daemon-helperiosstudiodevice)). A module that fails to load is skipped and logged, and its
commands answer `bad-args` ("Unknown command"); `daemon.features` reports it. How to add one:
[development.md](development.md#device-daemon-features).

**Per connection.** Each connection is a client with the framing below. Request `id`s are scoped
to the connection (two clients may both use `id: 1`; each reply goes back to the connection that
asked). On connect the daemon sends a snapshot: `ready`, `devices`, and when known `connection`,
`deviceInfo`, `mirror`, `record`, `condition`, `pcap`, `locationRoute` and `sysdiagnose` while one runs, and one `metrics.state` per running metrics
session, so a client attaching to a daemon that is already connected sees the current state at once.

**Lifetime.** The daemon runs while any client is connected. With no clients it exits after an
idle grace period (`IOSSTUDIO_DEVICED_IDLE` seconds, default 120), closing the tunnel, the syslog
stream, the mirror and the DVT channels, and removing the socket. Quitting the GUI therefore never
stops the daemon while the MCP server is connected, and vice versa; reopening the GUI within the
grace period reattaches to the open tunnel instantly. While the developer image downloads, the idle
exit waits for it. SIGTERM/SIGINT/SIGHUP shut it down cleanly.
The bridge exits when the daemon goes away (the GUI's Stream then restarts it, which starts a new
daemon).

`daemon.shutdown` means "this client is done": the daemon replies `{}` and closes that
connection; other clients are unaffected. `{"all": true}` stops the daemon for everyone.

**Shutting down.** Every shutdown (`daemon.shutdown {"all": true}`, the idle exit, a signal) starts
by closing the listening socket and removing the socket file (only its own: never a successor's),
before the reply to `daemon.shutdown` goes out. So a client that connects afterwards never attaches
to the dying daemon: it finds no socket and starts a new daemon, which waits (up to 25 s) for the
old one to release `deviced.lock` when its process exits. Until the old daemon closes its
connections (about 0.1 s later), any request on them, `hello` included, answers `daemon-stopping`
without running. A connection accepted in that window is closed at once.

`client.py` handles both: on `daemon-stopping` it waits for the old connection to close, reconnects
(spawning the new daemon) and sends the request once more; it does the same when the connection
drops before the reply, but only for a request that never left the client or that only reads
(`SAFE_TO_RESEND`: `device.info`, `apps.list`, `daemon.ping`, the `*.list` / `*.status` reads, …).
An install, uninstall, launch, delete or anything else that changes the phone is not sent twice
once it may have reached the daemon: the caller gets `disconnected`. One retry at most. `--once`
through the bridge retries a `daemon-stopping` reply the same way, against the new daemon. The
GUI's stdio bridge connects only to a listening socket, so it reaches the new daemon too.

### Broker commands

| cmd | args | reply data |
|---|---|---|
| `hello` | `{name?, events?, version?}` | `{version, pid, clientId, name, clients, demo, socket, runtimeDir, log, idle, events}`; names the client (logs, `daemon.clients`) and optionally sets the subscription |
| `subscribe` | `{events: [name…] \| null}` | same as `hello`; `null`, `"*"` or omitting `events` = all events |
| `daemon.clients` | – | `[{id, name, since, events, syslog: Filters \| null, mirror: bool}]` |
| `daemon.shutdown` | `{all?: bool}` | `{}`; detaches this client (or stops the daemon with `all`) |

**Events.** Device-wide events (`devices`, `connection`, `deviceInfo`, `frame`, `mirror`, `pair`,
`apps`, `appIcons`, `appSizes`, `installProgress`, …) are broadcast to every client subscribed to them.
The default subscription is all events, which is what the GUI relies on. `syslog` and
`syslogState` are per client: a client only gets entries for its own `syslog.start`, filtered by
its own filters, whatever its subscription.

**Shared (global) state.** These affect every client; the last writer wins:
- the active device (`device.select`, `device.reconnect`);
- the simulated location (`location.set` / `location.clear`; it stays until cleared or until the
  daemon exits, not when the client that set it disconnects);
- pairing (`pair.*`; one flow at a time, progress is broadcast);
- the mirror settings (`mirror.start {fps, mode, scale, quality}` from any client changes them for all).

**Syslog.** There is one log stream to the phone. Each client's `syslog.start` / `syslog.filter`
/ `syslog.stop` only changes its own subscription; filtering happens in the daemon per client, with
the same batching and limits per client (100 ms, ≤200 entries per batch, 1000-entry buffer,
`dropped` counted per client). The phone-side filter is a single `pid` when every subscriber
filters on exactly that one pid; otherwise the phone sends every process's log messages (not the
activities and signposts of the same relay) and entries below every
subscriber's `minLevel` are skipped before they're decoded. The event loop only reads the raw
records off the tunnel and hands them on in batches (256 records or 50 ms); decoding and every
client's filter run on one worker thread, so a chatty log never delays other requests. When that
worker falls behind (64 batches queued), whole batches are dropped and counted in each client's
`dropped`. The phone stream starts with the first subscriber and stops when the last one stops or
disconnects.

**Requests of a client that leaves.** When a client disconnects (or sends `daemon.shutdown` without `all`),
its requests still running are cancelled: nobody is left to read their replies. A cancelled request closes
its phone connections and cleans up (an install removes its staged package); the broker waits up to 15 s for
that, then releases the client's held resources (below). A client that stops waiting for a reply (a timeout)
but stays connected doesn't cancel anything. So whoever starts long work keeps its connection open until the
reply: the GUI's bridge, the MCP server and a hot reload session do; a `--once` process that is killed (a
cancelled build, watch mode's step timeout, a renewal's 600 s) ends its install. Requests still running at
shutdown are cancelled the same way. Background work gets 3 s to finish and is then cancelled; a task that
ignores its cancel is left behind after 15 s (logged), and the process exits at most 5 s after its last step.

**Held resources.** Features that keep something running on the phone for a client hold it as a
reference-counted resource: the mirror (`mirror`), a recording (`record`), the network condition
(`condition`), a temporary change of the display settings (`appearance`), a packet capture (`pcap`), a GPX route (`location.route`), a sysdiagnose (`sysdiagnose`), a debugger port forward (`debug:<bundleId>`), a debug
symbols download (`debug.symbols`) and each metrics session. A resource is released when the last
client holding it stops it or disconnects, after an optional timeout, when the active device
changes, at shutdown, and for tunnel-bound resources (scope `tunnel`) when the tunnel drops.
`daemon.features` lists the ones held right now.

**Mirror.** Reference counted: `mirror.start` adds the client, `mirror.stop` removes it and the
frames stop only when no client holds it (the reply then says `{running: false, sharedWith: n}`
while others still do). A client disconnecting releases its reference. `frame` events go to every
subscribed client. A recording holds the mirror too, so it keeps running until the recording ends.

### Python client (`helper/iosstudio/device/client.py`)

Stdlib asyncio; import it from the repo, or load it by file path as the MCP server does
(`protocol.py` next to it is then loaded by path too, so the pair can be copied together). Its module
docstring is the full API.

```python
import sys; sys.path.insert(0, "<repo>/helper")
from iosstudio.device.client import DeviceClient, DeviceError

async with DeviceClient(name="mcp") as dev:          # spawns the daemon if needed
    info = await dev.request("device.info", {}, timeout=40)
    async with dev.events(["syslog"]) as stream:
        await dev.request("syslog.start", {"filters": {"bundleId": "com.example.app", "minLevel": "info"}})
        async for name, entries in stream:
            ...
```

`request()` raises `DeviceError(code, message, fix, detail)` (`protocol.DeviceError`; inside the
`iosstudio` package it is a `core.output.HelperError`) for error replies, plus `timeout`,
`disconnected` and `daemon-unavailable`. Demo mode follows `IOSSTUDIO_DEMO` (or `demo=True`).
After a daemon restart the client reconnects by itself and emits a local `reconnected` event;
syslog subscriptions and mirror references must be re-requested then. A request that meets a
daemon in the middle of shutting down is sent once more to the next daemon when that is safe (see
[Shutting down](#broker)).

`python3 helper/iosstudio/device/client.py device.info '{}'` sends one request from a shell (debugging).

## Framing

`helper/iosstudio/device/protocol.py` is the one implementation of what follows (stdlib only): `encode`/`decode`,
`read_lines`/`write_line` (blocking) and `read_lines_async`/`write_line_async` (asyncio), the message
builders (`request`, `reply_ok`, `reply_error`, `event`), the one error type `DeviceError` and
`error_json(exc)`. The daemons, the broker, `--once` and `client.py` all use it. Lines are at
most 16 MiB (`MAX_LINE`); a longer request line ends that client's connection, a malformed one is
skipped with a `log` warning event.

Request (UI → daemon), one per line:

```json
{"id": 7, "cmd": "apps.list", "args": {"udid": "00008150-…"}}
```

Reply (daemon → UI), exactly one per request, possibly out of order (requests run concurrently):

```json
{"id": 7, "ok": true, "data": [ ... ]}
{"id": 7, "ok": false, "error": {"code": "locked", "message": "Your iPhone is locked. Unlock it and try again.", "fix": {"label": "Retry", "page": "device"}, "detail": "raw exception text"}}
```

Event (daemon → UI, unsolicited):

```json
{"event": "devices", "data": [ ... ]}
```

Rules:
- `id` is any JSON scalar chosen by the UI; it's echoed back verbatim.
- `args.udid` is optional everywhere. Omitted = the **active device** (see `device.select`).
- Every `error` has the helper's error shape (see [development.md](development.md#helper-protocol)): `code`, plain-language `message`, optional `fix`
  (`{label, page, step?, action?}`) and optional `detail`.
- Times: `ts` fields are Unix epoch seconds (float); `date` fields are ISO-8601 strings.
- Paths returned are absolute local paths under `~/.cache/ios-studio/`.
- Slow commands: a request never blocks events or other requests. A command that needs the
  tunnel waits up to 25 s for it to come up, then fails with `unreachable`.
- Right after the daemon starts, a request (anything but `daemon.ping`, `daemon.features`,
  `daemon.shutdown`) first waits for the first device discovery pass (up to 10 s, usually well under
  a second), so it never answers `no-device` before the daemon has looked for a phone.

### Common error codes

| code | meaning (message is already user-facing) |
|---|---|
| `no-device` | No iPhone is known or selected. fix → `{page:"device", action:"pair"}` |
| `unreachable` | The phone didn't answer (asleep, other network, unplugged). |
| `locked` | The phone is locked; unlock it. |
| `not-trusted` | "Trust This Computer" wasn't accepted / pairing record invalid. fix → pair |
| `not-paired` | No pairing record for Wi-Fi. fix → `{page:"device", action:"pair"}` |
| `developer-mode-off` | Developer Mode is off. fix → `{page:"device", action:"devmode"}` |
| `ddi` | The developer disk image couldn't be mounted (Apple's signing server needs internet). |
| `ddi-downloading` | This command needs the developer image, which is still being downloaded; the message has the percentage. The download goes on: try again when it's done. fix → `{page:"device"}` |
| `ddi-download` | The developer image couldn't be downloaded: offline, GitHub unreachable or limiting, no data for 30 s, or a file that isn't the expected one. Never about the iPhone. fix → `{page:"device", action:"ddi"}` (or `"ddi-update"`) |
| `ddi-outdated` | The mounted developer image lacks a service a newer one has. fix → `{page:"device", action:"ddi-update"}` |
| `service-missing` | The iPhone lacks a service, and no developer image update would add it. |
| `not-found` | App / crash report / process not found. |
| `private-app` | The app is one of the iPhone's own for calls, contacts or messages: no command starts, stops, reads or presses in it (see [Apps that are refused](#apps-that-are-refused)). No fix. |
| `system-app` | `app.launch` / `console.launch` with `args` or `env` for one of the iPhone's own apps. |
| `bad-args` | Missing or invalid argument. |
| `busy` | Another exclusive operation (pairing) is running, or something uses what this would replace (`ddi.update`). |
| `pmd3-api` | The installed pymobiledevice3 lacks an API. fix → `{page:"setup", step:"pymobiledevice3"}` |
| `needs-usb` | The feature only works over a USB cable (packet capture). |
| `iphone-busy` | `device.restart` while an install, file copy, debug session, recording, capture or sysdiagnose runs. |
| `unsafe-over-wifi` | That network condition would cut the Wi-Fi link to this computer; USB only. |
| `wifi-risk` | That network condition also slows the Wi-Fi link; repeat with `acceptWifiRisk: true` after the user agreed. |
| `daemon-stopping` | The daemon is shutting down and didn't run the request; send it again (a new daemon starts). `client.py` and `--once` do this themselves. |
| `failed` | Anything else (see `detail`). |

## Device object

Used by `devices` event, `devices.list`, `device.select`.

```json
{
  "udid": "00008150-000000000000001C",
  "name": "My iPhone",            // "" until first connect (cached afterwards)
  "productType": "iPhone18,1",
  "model": "iPhone 17 Pro",             // marketing name ("" if unknown)
  "ios": "27.2",
  "build": "24B115",
  "transport": "wifi",                  // "usb" | "wifi" | null (not connected right now)
  "usb": false,                         // seen on usbmux right now
  "wifiPaired": true,                   // ~/.local/share/pymobiledevice3/remote_<udid>.plist exists
  "usbPaired": true,                    // /var/lib/lockdown/<udid>.plist exists
  "state": "connected",                 // see connection states
  "active": true                        // the device commands default to
}
```

Device name/model/iOS are cached in `~/.cache/ios-studio/devices.json` so the UI shows them before
the tunnel is up.

## Events

| event | data | when |
|---|---|---|
| `ready` | `{version, pymobiledevice3, python, pid, socket, runtimeDir, log, error?}` | first, to every new client. `log` is the daemon's log file: clients show it from here instead of working out the runtime-dir rules (`client.runtime_base()` is the only place they live). `error` = the iPhone tools can't be used (`needs-setup`, `pmd3-api`, `busy`); every request but `daemon.ping` then answers with it |
| `devices` | `[Device…]` | at start and whenever the list or any field changes |
| `connection` | Connection (below) | on every connection state change of the active device |
| `deviceInfo` | `{udid, …partial DeviceInfo}` | after connect and every 60 s (battery etc.) |
| `frame` | `{path, seq, ts, width, height, bytes, mode}` | mirror running; one per frame shown (see Screen) |
| `mirror` | `{running, fps, mode, requestedMode, measuredFps, dropped, scale, quality, recording, notice?, noticeCode?, error?}` | mirror started/stopped/failed, mode changed, and every 2 s while it runs |
| `record` | Recording (see Screen) | recording started, every 2 s while it runs, finishing, done or failed |
| `syslog` | `[SyslogEntry…]` (array!) | batched, see Syslog |
| `syslogState` | `{running, udid, filters, dropped, reconnecting, error?}` | stream state change |
| `pair` | Pair (below) | pairing flow progress |
| `apps` | `{udid, system, apps: [App…]}` | a background refresh after a `stale` `apps.list` found the list (or, after a reply sent while the tunnel was coming up, the running apps) changed; also after every `app.launch` (with a pid) and `app.kill`, from any client, with the cached user app list (`system: false`) and the new `running`/`pid` (no phone round trip; not sent when no user list is cached or the app isn't in it) |
| `appIcons` | `{udid, icons: {bundleId: path}}` | icons fetched in the background after `apps.list`, batched (at most every 250 ms or 10 icons) |
| `installProgress` | `{path, percent, status, message?}` | during `app.install`; `status` ∈ `uploading` (percent 0), `installing` (percent 0 once the upload is done), `done` (100); `message` once the installer has been silent for 20 s (see [Installing apps](#installing-apps-appinstall)); the app's Run bar, the app data sheets, the hot reload bar and the MCP install jobs show it instead of the percent |
| `appSizes` | `{udid, sizes: {bundleId: bytes}}` | ~9 s after `apps.list {sizes: true}` (sizes are slow to compute) |
| `ddiProgress` | `{phase, bytes?, total?, udid?, error?}` | the developer image is downloaded or installed (see [Developer Mode and DDI](#developer-mode-and-ddi)) |
| `condition` | Condition + `reason` (see [Network conditions](#network-conditions)) | a condition was set or switched off |
| `appearance` | Appearance (see [Appearance](#appearance)) | the iPhone's display settings were changed or put back |
| `pcap` | Capture (see [Packet capture](#packet-capture)) | about once a second while capturing, and when it stops |
| `locationRoute` | Route (see [Location](#location)) | about once a second while a GPX route plays, and when it ends or its speed changes |
| `sysdiagnose` | Sysdiagnose (see [Sysdiagnose](#sysdiagnose)) | at the start, while it copies (at most 4 a second) and when it ends |
| `metrics.sample` | `{sessionId, …Sample}` | about once a second per running metrics session |
| `metrics.event` | `{sessionId, …MetricsEvent}` | hang, jetsam, crash, watchdog, thermal, hitch, exit, launch, note |
| `metrics.state` | MetricsSession | a metrics session started, changed status or stopped (also in the welcome) |
| `transfer` | Transfer (see [Files](#files)) | during `media.pull`, `container.pull/push` and inside `cameratest.run`, at most 4 a second, plus one final `done` / `failed` / `cancelled` |
| `cameratest` | `{testId, step, state, title, detail}` | each step of `cameratest.run` (`running`, `done`, `failed`) |
| `debugSymbols` | `{phase, fraction?, received?, total?, rate?, eta?, done?, count?, message?, ready?, error?, sizeOnDisk?, libs?, ts}` | during a `debug.symbols` download or unpack (at most twice a second) |
| `console` | `{sessionId, bundleId, first, lines, skipped?}` | an app launched with the console printed (see [App console](#app-console-console-used-by-logs--console-and-ios_app_console_read)), every 100 ms |
| `consoleState` | ConsoleSession | a console session started or stopped (also in the welcome) |
| `log` | `{level, text}` | daemon diagnostics (optional to show) |

### Connection

```json
{"udid": "…", "state": "connected", "transport": "wifi",
 "message": "Connected over Wi-Fi", "detail": "", "retryIn": 0, "since": 1730459000.1}
```

`state` ∈

| state | message examples |
|---|---|
| `idle` | "No iPhone selected" |
| `searching` | "Looking for your iPhone…" |
| `connecting` | "Connecting over Wi-Fi…" / "Connecting over USB…" |
| `connected` | "Connected over Wi-Fi" / "Connected over USB" |
| `locked` | "Locked — unlock your iPhone" (connected, but the phone is locked) |
| `untrusted` | "Not trusted — tap Trust on your iPhone" |
| `not-paired` | "Not paired for Wi-Fi — pair it once" |
| `unreachable` | "Can't reach your iPhone — is it awake and on the same Wi-Fi?" (`retryIn` s until next try) |
| `error` | plain message + `detail` |

The daemon keeps one tunnel open to the active device and reconnects with backoff
(3, 5, 10, 20, 30 s, then every 30 s). USB is preferred over Wi-Fi when both are available;
plugging in a cable switches transport on the next reconnect.

## Commands

### Daemon / devices

| cmd | args | reply data |
|---|---|---|
| `daemon.ping` | – | `{pong: true, ts}` |
| `daemon.shutdown` | `{all?}` | `{}`; closes this client's connection (see [Broker](#broker)) |
| `daemon.features` | – | `{loaded: [module…], failed: {module: error}, commands: {module: [cmd…]}, resources: [{key, scope, holders, since, timeout}]}` |
| `devices.list` | – | `[Device…]` |
| `device.select` | `{udid}` | `Device`; makes it active, (re)opens its tunnel |
| `device.reconnect` | `{udid?}` | `{}`; drops the tunnel and reconnects now (resets backoff) |
| `device.info` | `{udid?, fresh?: bool}` | DeviceInfo (below), at once from the cached info (refreshed on connect and every 60 s). `fresh` re-reads battery/storage/DDI, joining a refresh in flight or one started in the last 10 s instead of opening the four services again |

DeviceInfo:

```json
{
  "udid": "…", "name": "My iPhone", "productType": "iPhone18,1", "model": "iPhone 17 Pro",
  "hardwareModel": "V53AP", "ios": "27.2", "build": "24B115", "cpu": "arm64e",
  "deviceClass": "iPhone", "serial": "", "wifiAddress": "aa:bb:…", "timeZone": "Europe/Berlin",
  "transport": "wifi", "address": "fe80::…%wlp2s0",
  "battery": {"level": 84, "charging": false, "external": false, "cycleCount": 322, "health": 91, "temperature": 29.4},
  "storage": {"total": 256000000000, "free": 120000000000, "used": 136000000000},
  "developerMode": true, "ddiMounted": true, "ddiBuild": "27C47", "ddiOutdated": false,
  "locked": false, "passcodeSet": true,
  "wifiPaired": true, "usbPaired": true, "pymobiledevice3": "11.82.0"
}
```

Feature modules add their own fields: `location` (`{lat, lon, label?}` or `null`), `condition` (see
[Network conditions](#network-conditions)), `appearanceChanged` (int, see [Appearance](#appearance)), `debugSymbols` (bool: a usable set is there) and `debugSymbolsState` (the `state` below, see [Debugging](#debugging-debug-used-by-iphone--debug-and-the-debug-helper-group)).
Any field may be `null` when unknown (e.g. `battery` if the diagnostics service failed, or its `temperature`, in °C,
when the iPhone doesn't report one).

### Apps and processes

| cmd | args | reply data |
|---|---|---|
| `apps.list` | `{udid?, system?: false, icons?: true, sizes?: false, force?: false}` | `{apps: [App…] sorted by name, stale: bool, fetchedAt: epoch s}`; instant from the cache (see below) |
| `app.launch` | `{bundleId, args?: [str], env?: {}, udid?, console?: false}` | `{bundleId, pid}` (mounts DDI first); `console: true` also captures stdout/stderr and adds `console` (see [App console](#app-console-console-used-by-logs--console-and-ios_app_console_read)). Errors: `private-app`, `system-app` (`args` or `env` for an app with `system: true`) |
| `app.kill` | `{bundleId, udid?}` | `{bundleId, killed: [pid…]}`. Error: `private-app` |
| `app.uninstall` | `{bundleId, udid?}` | `{bundleId}` (UI must confirm first) |
| `app.install` | `{path, udid?}` (signed `.ipa` or `.app` folder) | `{path, bundleId, packageBundleId, seconds}`; `bundleId` is the id as installed (free teams: `XTL-<TEAM>.<id>`) |
| `processes.list` | `{udid?, appsOnly?: false}` | `[{pid, name, path, isApp, bundleId?}]` |

App:

```json
{"bundleId": "XTL-ABCDE12345.com.example.myapp", "name": "MyApp", "version": "0.1.0",
 "build": "1", "developer": true, "removable": true, "hidden": false, "system": false,
 "executable": "MyApp", "path": "/private/var/containers/Bundle/Application/…/MyApp.app",
 "icon": "<home>/.cache/ios-studio/icons/<udid>/<bundleId>.png", "running": false, "pid": null,
 "fileSharing": false, "debuggable": true}
```

`fileSharing` = the app sets `UIFileSharingEnabled` (its Documents folder can be opened, see
[Files](#files)); `debuggable` = signed with `get-task-allow` (a development build: its whole container
can be opened).

`developer` = signed with a development profile (e.g. built with xtool).

#### Apps that are refused

The iPhone's own apps for calls, contacts and messages are off limits (SECURITY.md, "Phone calls"): an agent must
not place or take a call or read who you know, and the daemon can't tell an agent's request from a click in the
window, so it refuses both. One list, `PRIVATE_APPS` in `helper/iosstudio/device/features/apps/private.py`, used by
the real and the demo side with the same error (`private-app`, a plain `message`, no `fix`):

| | bundle ids |
|---|---|
| Calls | `com.apple.mobilephone`, `com.apple.InCallService` (a call's screen and banner), `com.apple.facetime`, `com.apple.FaceTimeLinkTrampoline`, `com.apple.SOSBuddy` |
| Contacts | `com.apple.MobileAddressBook`, `com.apple.PeopleViewService` (the contact list other apps show), `com.apple.ContactsUI.Carousel`, `com.apple.ContactsUI.LimitedAccessPromptView` |
| Messages | `com.apple.MobileSMS`, `com.apple.mobilesms.compose`, `com.apple.messages.RemoteAlerts` |
| System | `com.apple.springboard`, `com.apple.Spotlight`, `com.apple.siri`, `com.apple.SiriApp`, `com.apple.campo` |

Bundle ids are compared without case, and in the `XTL-<TEAM>.` form too. These commands refuse, before anything is
opened on the iPhone: `app.launch`, `console.launch`, `app.kill`, `ui.tree`, `ui.press`, `ui.audit`,
`metrics.launchProfile` and `metrics.leaks`. `ui.*` without `bundleId` also refuse when the app they find in front
is on the list (the message then starts with its name and "is in front on the iPhone"); they don't go on to the app
behind it. `debug.start`, `cameratest.run`, `appdata.*` and `hotreload.*` only take development builds, and
`container.*` those and apps that share their files, so they never reach these apps. Not refused: `screenshot`,
`record.*` and the mirror show the screen as it is, and `syslog.*`, `crash.*`, `pcap.*` and `metrics.start` only
filter by app.

`app.launch` and `console.launch` also refuse `args` or `env` for any app with `system: true` (`system-app`):
Safari takes a web address as an argument, and an address can ask iOS to start a call.

`tests/helper/test_dev_ui_private_apps.py` runs all of this against a fake iPhone at the service boundary and in
demo mode, and fails when a feature folder starts taking a `bundleId` without a decision.

**The app list cache** (helper/iosstudio/device/features/apps/index.py). The list is kept per device and kind
(user apps / with `system`) in memory and in `~/.cache/ios-studio/apps-<udid>.json`, so the Phone page
opens instantly, also right after a daemon restart. `running`/`pid` are live (one process list
per request) while the phone is connected. While the tunnel is still coming up (daemon start,
reconnect) a cached list never waits for it: the reply is the cached copy with `stale: true` and
`running`/`pid` as last seen (none yet after a daemon start), and once the phone answers the daemon
sends `apps` if the list or the running apps differ from that reply. With no cache the daemon fetches now (one installation_proxy Lookup limited to the
attributes above, `stale: false`). When the copy is older than 60 s, `force: true` was passed, or the
phone reconnected / the active device changed, the reply is the cached copy with `stale: true` and the
daemon refreshes it in the background; it sends `apps` only if the list changed. `app.install` and
`app.uninstall` drop the cache, so the next `apps.list` is fetched fresh. `fetchedAt` is when the
list was read from the phone. In `--once` mode the list is always fetched (no background work).
Features that need one app by bundle id (`pcap.start`, `metrics.*`, `ui.*`) use the same cache
(helper/iosstudio/device/features/apps/lookup.py): a cached match, else a Lookup of just that bundle id, else
the user app list (for a free team's `XTL-<TEAM>.` id); `debug.start` always looks its one bundle up
fresh, because the bundle path changes on every reinstall. None of them reads the full app list.

`size` (bytes, app + data) is `null` until sizes are known. `sizes: true` computes them in the
background (one Lookup of just the size attributes, ~9 s over Wi-Fi) and sends `appSizes`; they are
cached for 10 minutes and merged into every reply meanwhile. Without `sizes: true` nothing is computed.
`icon` is `null` when not cached yet; with `icons: true` the daemon fetches missing icons in the
background (CoreDevice icon service, 3 connections at once) and sends them in batched `appIcons`
events (the first icon at once, then at most every 250 ms or every 10 icons).

### Installing apps (`app.install`)

Works over the active tunnel, Wi-Fi or USB (installation_proxy over RSD, the same path the transport in
helper/iosstudio/device/link.py uses; ~7 s for a 45 MB app over Wi-Fi). The reply comes after the phone reports
"Complete".

The package goes up over AFC to `/PublicStaging/pymobiledevice3/` in 1 MiB chunks, then installation_proxy
installs it. Before the installer runs, the installed copy the package replaces is closed if it's running (what
`app.kill` does, best effort): the app with the package's bundle ID, or its one free-team `XTL-<TEAM>.` copy; when
several teams' copies are installed none is closed, and a fresh install closes nothing. Xcode does the same: iOS won't end an app in the foreground for an update ("termination
resistance"), and its installer then sends nothing until the app leaves the screen. Each step is bounded. An
upload chunk gets 60 s. The installer gets 120 s between two messages: after 20 s of silence an
`installProgress` event with a `message` is sent once: "Waiting for your iPhone. If <App> is open on it, close
it" when the app was running (or closing it failed), else "Waiting for your iPhone to finish installing <App>". At
120 s the request fails with `install-stalled`. The AFC and installation_proxy connections are opened per
request and closed on every way out, including cancellation. The staged package is removed (10 s at most) and
the tunnel is kept.

A request whose client disconnects is cancelled, `app.install` included (see [Broker](#broker)). Its connections
close and the staged file is removed.

Error codes besides the common ones:

| code | message |
|---|---|
| `not-found` / `bad-args` / `bad-package` | the file is missing, not an .ipa/.app, or damaged |
| `app-limit` | "Free Apple IDs can only have 3 of your own apps on an iPhone at a time…" (fix → iPhone page) |
| `device-not-registered` | "This iPhone isn't registered with your Apple ID yet. Run once over USB." |
| `no-space` | not enough free storage on the iPhone |
| `locked` | the iPhone is locked |
| `incompatible` / `bad-signature` | iOS version/architecture mismatch, invalid signature |
| `install-stalled` | "Your iPhone stopped answering while it installed <App>. Close <App> on the iPhone if it's open, keep the iPhone unlocked and awake, then try again…" (fix → iPhone page, `action: "reconnect"`; `detail` names the step, e.g. `no answer for 120 s while installing (last step: TakingInstallLock)`) |
| `install-failed` | anything else (`detail` holds the installer's text) |

### Screen

| cmd | args | reply data |
|---|---|---|
| `screenshot` | `{udid?}` | `{path, width, height, bytes, ts}` |
| `mirror.start` | `{udid?, mode?: "auto", fps?, scale?: 0.5, quality?: 70}` | `{running: true, fps, mode, requestedMode, scale, quality}` (`mode` is `"starting"` until the engine runs); takes a mirror reference |
| `mirror.stop` | – | `{running: false, sharedWith?}`; releases it (frames stop when nobody holds one) |
| `mirror.ack` | `{seq}` | `{}`; the client has shown frame `seq` (backpressure, below) |
| `mirror.status` | – | the `mirror` event fields plus `{available, viewers, record}` |
| `record.start` | `{udid?, maxSeconds?: 60, mode?}` | Recording `{state: "recording", …}`; takes a mirror reference for the recording |
| `record.stop` | – | the finished Recording (waits while the MP4 is written) |
| `record.status` | – | the running Recording, else the last one, else `{state: "idle"}` |

`screenshot` writes `~/.cache/ios-studio/screens/shot-<YYYYmmdd-HHMMSS>.png`.

**Mirror modes.** `mode` is `auto` (default), `stream` or `screenshot`:

- `stream` (iOS 27 or later): the phone's DisplayService sends an HEVC video stream over UDP on the
  daemon's own tunnel. The daemon decodes it with PyAV and writes downscaled JPEG frames, up to
  30 a second, so it should be much smoother than screenshots (it hasn't been tried on a real
  iPhone yet). While it runs, the phone shows its screen-sharing indicator and apps can't use the
  camera or microphone. Every way out of a stream (stop, release, disconnect, tunnel drop, device
  switch, shutdown) sends `stop_all_streams` to the phone, and if the tunnel is down at that
  moment it is sent as soon as the tunnel is back.
- `screenshot`: DVT screenshot instrument calls in a loop, on the shared DVT connection. The next
  screenshot is requested as soon as the previous one arrives, while a worker thread turns the
  newest PNG into a downscaled JPEG, one at a time; a PNG that arrives while the worker is busy
  replaces the one waiting. PNGs are decoded with libavcodec through PyAV (Pillow without it). The
  rate is whichever is slower, the phone's screenshot call or the conversion, up to `fps` (at most
  8). In practice the phone is the limit: on an iPhone 17 Pro over Wi-Fi one screenshot of a busy
  screen takes about 630 ms, so the view gets about 1.5 to 2 frames a second (more on a still
  screen), with JPEG frames of 65 to 200 KB. Every 5 s `deviced.log` gets one timing line:
  `mirror: 5.0 s, 19 frames (3.8/s, gap 252 ms) | rpc 251 ms (20 shots) | wait 0 | decode 165 |
  scale+encode 23 | write 0 ms (pyav) | skipped 0 (converter busy), held 0 (acks)`.
- `auto` tries `stream` and falls back to `screenshot`, with a plain-language `notice` in the
  `mirror` event, when the iPhone runs an older iOS (`noticeCode: "unsupported"`), when an app holds
  the camera or microphone (`media-in-use`, the phone's CoreDevice error 9022), when the video
  decoder is missing (`no-decoder`), when the connection can't carry UDP (`no-udp`) or when the
  stream won't start (`failed`). A forced `stream` fails instead, with error code `media-in-use`
  or `stream-<reason>`.

`fps` caps the frames sent to clients (0.2 to 30; without it, 30 in stream mode and 8 in
screenshot mode). `scale` (0.25 to 1) and `quality` (30 to 95) shape the JPEGs. Without Pillow the
screenshot mode sends the phone's PNGs unchanged. `measuredFps` is what was actually delivered over
the last 2 s and `dropped` counts frames held back by backpressure. `mirror.status.available` is
`{stream: {available, reason, message}, screenshot: {available, reason}, jpeg, ffmpeg}`.

**Frames and backpressure.** Frames rotate through four files,
`$XDG_RUNTIME_DIR/ios-studio/screens/mirror-<udid>-{0..3}.jpg` (`.png` without Pillow; tmpfs, so up
to 30 frames a second never touch the disk; take the path from each `frame` event), so the client must
bust its image cache, e.g. `source = "file://" + path + "?" + seq`. A client that sends
`mirror.ack {seq}` after showing each frame is never more than three frames behind: the daemon
holds new frames back while three are unacknowledged, and sends one anyway after a second without
an ack. Clients that never ack get every frame. Frames are only produced while a client that
called `mirror.start` holds the mirror; a recording alone records without writing frames. A
failure emits `mirror {running: false, error}`.

**Recordings.** One at a time (`busy` otherwise). A recording uses the mirror's current mode, or
`mode` when the mirror isn't running. Stream mode copies the phone's HEVC into an MP4 without
re-encoding. Screenshot mode captures at least 8 frames a second and joins them with ffmpeg
(H.264), keeping each frame's real duration. It stops at `maxSeconds` (1 to 300), on
`record.stop`, when the client that started it disconnects, when the tunnel drops, when the mirror
mode changes and at shutdown, and the MP4 is saved in each case. Files:
`~/.cache/ios-studio/recordings/rec-<YYYYmmdd-HHMMSS>.mp4` plus a 320 px thumbnail `rec-….jpg`.

Recording: `{state, mode, seconds, bytes, frames, maxSeconds, path, started}`, where `state` is
`recording`, `finishing`, `done` or `failed`. A finished one adds `{fps, thumbnail, reason}`
(`reason` is `timeout` for `maxSeconds`, `stopped`, `client`, `tunnel`, `mode`, `shutdown`, …).
A failed one adds `error`. Errors: `no-ffmpeg` (screenshot recordings need ffmpeg, fix: Setup ›
System packages), `record-empty` (no picture arrived; a recording stopped before its first picture waits up to 3 s for one), `record-failed`, `not-recording`.

Demo mode paints the frames. `IOSSTUDIO_DEMO_MEDIA_BUSY=1` makes the demo iPhone behave as if an app
held the camera, so `auto` falls back with the notice. A demo recording is a real MP4 made with
ffmpeg, or a placeholder path with a `notice` when ffmpeg is missing.

### UI inspection (`ui.*`), used by Screen › Elements and Audit and the `ios_ui_*` tools

The app in front as accessibility elements, pressing one, and Apple's accessibility audit. All three
open their own connection to the accessibility inspector service
(`com.apple.accessibility.axAuditDaemon.remoteserver.shim.remote`, pymobiledevice3's
`AccessibilityAudit`) over the session's RSD, not the shared DVT connection, and close it when done.
Commands for one device run one at a time. Code: `helper/iosstudio/features/ui_inspect.py` (shaping, no device),
`helper/iosstudio/device/features/ui/real.py` (iPhone), `helper/iosstudio/device/features/ui/demo.py` (demo). More in
[features/ui-inspect.md](features/ui-inspect.md).

| cmd | args | reply data |
|---|---|---|
| `ui.tree` | `{udid?, bundleId?, max?: 150 (≤400), timeout?: 12 (s, 2–20), raw?: false}` | `{elements: [Element…], count, truncated, complete, method: "focus-walk", elapsedMs, screen, stoppedBy, bundleId, pid, otherProcessElements?, raw?}` |
| `ui.press` | `{udid?, id?` or `label?, match?: "exact" \| "contains", bundleId?, max?, timeout?}` | `{pressed: Element, changes: {added, removed, changedValues}, after: {count, complete}, elapsedMs, bundleId, pid}` |
| `ui.audit` | `{udid?, bundleId?, types?: [type…], raw?: false}` | `{issues: [Issue…], supported: [type…], unsupported: [type…], elapsedMs, bundleId, pid, timedOut?, raw?}` |

**The app.** With `bundleId` (plain or `XTL-<TEAM>.` form), the daemon points the inspector at that
app's pids (`deviceSetAuditTargetPid:`), newest first, and moves the focus to the first element. The
first focus event must come from that pid, else the app isn't in front. Without `bundleId` it tries
the 5 newest running apps the same way. An element's pid is the first 4 bytes (little-endian) of its
`PlatformElementValue_v1`. `bundleId` and `pid` in each reply name the app that was used.

**`ui.tree`** walks the VoiceOver focus first → next and stops at the first element seen again
(`stoppedBy: "loop"`, `complete: true`), at `max` (`"max"`, `truncated: true`), at `timeout`
(`"timeout"`), when the focus stops moving (`"no-focus"`, after 2 retries of 1.5 s) or after more than 20
elements of other processes (`"foreign"`). Those elements (the keyboard, an alert) are left out and
counted in `otherProcessElements`. For each element it reads `Label`, `Value`, `Hint`, `Identifier`
and `Traits`. The walk replaces the device's id map (`e1`, `e2`, … → element reference), which
`ui.press` and `ui.audit` use; a tunnel drop clears it. `screen` (`{w, h}` in points) is `null` on
the real phone; the demo sends `{w: 390, h: 844}`. `raw: true` adds every focus event and its
attributes as plain JSON (`[{focus, attrs}…]`, what `tests/fixtures/ui-inspect/real-tree.json` holds).

Element:

```json
{"id": "e4", "role": "button", "label": "Increment", "value": null, "hint": "Adds one to the count",
 "identifier": "incrementButton", "traits": ["button"], "frame": null, "enabled": true}
```

`role` ∈ `searchField`, `toggle`, `button`, `link`, `adjustable`, `tabBar`, `keyboardKey`, `header`,
`image`, `staticText`, `textField` or `null` (the first one found in `traits`). `traits` are
UIAccessibilityTraits names (`button`, `selected`, `notEnabled`, `header`, `toggle`, …). `frame` is
`{x, y, w, h}` in points, or `null`: iOS 27.3 answers none of the frame attributes. `enabled` is
`false` for `notEnabled`, `null` when nothing says.

**`ui.press`** takes `id` (from the last `ui.tree`) or `label`. By id it targets the app of that walk
and fails with `stale-element` when there was no walk or the app's pid changed. By label it walks
first (8 s at most) and matches the label or identifier, case-insensitively: `exact` (the default)
or `contains`. It sends the Activate action (`AXAction-2010`) with the element in the archive format
of an attribute read (iOS 27.3 ignores the one pymobiledevice3's `perform_press` sends), waits 0.8 s and
walks again, all within about 20 s. `changes` compares the two walks: elements with the same
identifier, then the same label and role, whose label or value changed go in
`changedValues: [{label, from, to}]` (named by the identifier when the label itself changed); the
rest are `added` and `removed` labels, 25 of each at most. Example (`real-press.json`):

```json
{"pressed": {"id": "e3", "role": "button", "label": "Decrement", "…": "…"},
 "changes": {"added": [], "removed": [], "changedValues": [{"label": "countLabel", "from": "Count: 1", "to": "Count: 0"}]},
 "after": {"count": 10, "complete": true}, "elapsedMs": 11684,
 "bundleId": "XTL-2WX6B428SL.dev.iosstudio.uiprobe", "pid": 3117}
```

**`ui.audit`** asks the phone which audit types it supports and runs them, or only `types` (slugs
such as `contrast`, or Apple's raw names). It gives up after 18 s with `timedOut: true` and the issues
found so far. Types and their raw names: `missing-label` (`testTypeSufficientElementDescription`,
code 5000), `contrast` (`testTypeContrast`, 12/13), `hit-region` (`testTypeHitRegion`, 100),
`element-detection` (`testTypeElementDetection`, 1000), `clipped-text` (`testTypeTextClipped`, 3003),
`traits` (`testTypeTrait`), `dynamic-type` (`testTypeDynamicText`, 3001/3002). iOS 27.3 supports those
seven. A requested type the phone doesn't offer goes in `unsupported`. `raw: true` adds the
supported list and the issues as plain JSON.

Issue (`real-audit.json`):

```json
{"type": "hit-region", "rawType": "testTypeHitRegion",
 "message": "The touch target is smaller than recommended (44×44 points). Current size is 10 x 11.",
 "element": {"label": "Counterclockwise Curved Arrow", "frame": {"x": 196.4, "y": 463.1, "w": 9.5, "h": 11.3}},
 "details": {"code": 100, "extra": "Current size is 10 x 11", "elementId": "e9", "identifier": "arrow.counterclockwise"}}
```

`element` is `null` when the issue has neither a label nor a frame. `details` may hold `code`,
`fontSize`, `foreground` and `background` (contrast), `description` (Apple's generated description),
`extra` (Apple's explanation), `elementId` (the matching element of the last walk of the same pid,
matched by its reference, else by frame overlap) and `identifier`.

Errors: `no-element` (`detail`: close labels), `ambiguous-label` (`detail`: `[{id, label, role}…]`),
`stale-element`, `press-failed`, `wrong-app` (the `bundleId` app isn't installed, isn't running or
isn't in front), `no-app-in-front` (no `bundleId`, and none of the 5 newest apps answered),
`private-app` (the `bundleId` app, or the app found in front, is one for calls, contacts or messages:
[Apps that are refused](#apps-that-are-refused)),
`ax-unavailable` (the service couldn't be opened: locked phone or Developer Mode off), `bad-args`.

Demo: WeatherGlance is in front until HabitTracker has been launched. Pressing Units, a habit or Add
habit changes the next walk; each screen has a few audit issues. Elements have frames.

### Location

| cmd | args | reply data |
|---|---|---|
| `location.set` | `{lat, lon, udid?}` | `{lat, lon}` (DVT simulate-location; mounts DDI) |
| `location.clear` | `{udid?}` | `{}`; also ends a route |
| `location.check` | `{path}` | `{file, name, points, metres, duration, timed}` of a GPX file; doesn't touch the phone |
| `location.play` | `{path, speed?: 1, udid?}` | Route; replaces a place or route |
| `location.speed` | `{speed}` | Route; applies at once. `not-found` when nothing plays |
| `location.stop` | `{}` | Route (the last one, `{active: false, state: "idle"}` if there was none); the real location is back |
| `location.route` | `{}` | Route |

The simulated location stays active until `location.clear`, a phone reboot, or the daemon's DVT
connection closing (iOS restores the real location when the instrument connection ends). The
daemon keeps the connection open while a location is set, whichever client set it. When the tunnel drops,
`deviceInfo` reports `location: null`.

**Routes.** `location.play` moves the simulated position along a GPX file once a second, interpolating
between its points. Unlike a place, a route belongs to the client that plays it (resource `location.route`,
scope `tunnel`): it ends, and the real location comes back, on `location.stop`, `location.clear` or when that
client disconnects. A `location.set` or `location.play` that fails or is cancelled halfway leaves no place behind:
the real location comes back, or the route that was playing goes on. At the last point it stays there (`state: "finished"`, still `active`).

Route: `{active, state, file, name, points, metres, duration, timed, speed, elapsed, progress, lat, lon,
startedAt, startedBy, reason?, error?}`. `state` is `playing`, `finished`, `stopped` or `failed`; `reason` is
`stopped`, `client-gone`, `tunnel-lost`, `replaced`, `shutdown` or `error`. `elapsed` and `duration` are seconds
of the route at speed 1. `deviceInfo.location` is the route's start with `label` = its name.

The file's track points are used, else its route points, else its waypoints (Xcode's simulated-location
files). Their times set the pace, with pauses cut to 5 minutes; without times it moves at 5 km/h. `speed` is 0.1
to 100. Files over 20 MB or 100,000 points and any with a DTD or entities are refused (`bad-gpx`).

### Phone controls

| cmd | args | reply data |
|---|---|---|
| `clipboard.set` | `{text, udid?}` | `{chars, bytes}`; at most 1 MB of UTF-8 (`too-big`) |
| `clipboard.get` | `{full?: false, udid?}` | `{kind, text, bytes, truncated}`; `text` is null unless `kind` is `text`, and cut at 1 MB |
| `orientation.get` | `{udid?}` | `{orientation, locked: null}` as SpringBoard shows it |
| `orientation.rotate` | `{direction?: "left"\|"right", udid?}` | `{orientation, locked}` after a quarter turn |
| `device.restart` | `{check?: false, udid?}` | `{restarting, busy: [text…]}`; `check` only reports what is running |
| `notify.post` | `{name, udid?}` | `{name}` |
| `notify.observe` | `{names: [1 to 20], seconds?: 15, udid?}` | `{names, seconds, events: [{name, ts, state?}], truncated}` after `seconds` (1 to 120) or 500 events |

**Clipboard.** Text only. The daemon reads it only for a `clipboard.get`, never by itself, and its text is in
no log, event or error. `kind` is `text`, `empty`, `other` (a picture or a file) or `slow`: the app it was copied in
only promised the text. With `full: true` the daemon then makes the iPhone load it, which can block the phone's
clipboard for about a minute (copies from Notes), so ask with a timeout above 100 s. A clipboard that doesn't
answer is `clipboard-timeout`; the tunnel stays up. `clipboard.*` and `orientation.rotate` need iOS 27 and the
developer image (`service-missing` or `ddi-outdated` otherwise).

**Rotate.** `orientation` is `portrait`, `landscapeLeft`, `portraitUpsideDown`, `landscapeRight` or `unknown`:
how the phone is held, so turning left from portrait gives `landscapeLeft`. It isn't undone when the client leaves,
like turning the phone by hand.

**Restart.** Refused with `iphone-busy` while something in `busy` runs; there is no override. The tunnel is
dropped about 12 s later and the session reconnects as after any drop, once the passcode was typed.

**Notifications** are Darwin notifications (`notify_post`): names without data, not pushes. `state` is the
name's 64-bit state value as a string, when iOS sends one.

### Sysdiagnose

| cmd | args | reply data |
|---|---|---|
| `sysdiagnose.start` | `{udid?}` | Sysdiagnose; `busy` while one runs |
| `sysdiagnose.cancel` | `{}` | Sysdiagnose |
| `sysdiagnose.status` | `{}` | Sysdiagnose; `{running: false, phase: "idle"}` before the first |

Sysdiagnose: `{running, phase, startedAt, startedBy, seconds, bytes, total, endedAt?, path?, name?,
removedFromPhone?, reason?, error?}`. `phase` goes `collecting` (minutes, no progress), `copying`, then `done`,
`failed` or `cancelled` (`reason`: `cancelled`, `client-gone`, `tunnel-lost`, `shutdown`). The archive is copied over
the cable when there is one, else through the tunnel, to `~/.cache/ios-studio/sysdiagnose/` (mode 0700, the newest 3
and at most 5 GB), and then deleted from the iPhone (`removedFromPhone`), but only if the file there and the copy both
have the size the iPhone announced; without an announced size the original stays. It contains personal data. It belongs
to the client that started it (resource `sysdiagnose`, scope `tunnel`). After a cancel the iPhone may go on collecting
for a few minutes and keep that archive itself. Errors: `disk-full`, `sysdiagnose-timeout` (20 minutes),
`sysdiagnose-incomplete` (another size than announced for 30 seconds, or a short copy), `ddi-outdated`,
`service-missing`.

### Network conditions

| cmd | args | reply data |
|---|---|---|
| `condition.list` | `{udid?}` | `{groups: [Group…], transport, active: Condition, phoneActive: [{group, profile}], defaultTimeoutS: 300, maxTimeoutS: 1800}` |
| `condition.set` | `{profile, timeoutS?: 300, acceptWifiRisk?: bool, udid?}` | Condition; replaces the active one |
| `condition.clear` | `{force?: true, udid?}` | `{active: false, cleared: bool}`; `cleared` is false when nothing was on |
| `condition.status` | `{verify?: bool}` | Condition; `verify` re-reads the phone and adds `phoneActive` |

The phone's DVT condition inducer offers three groups on iOS 27: Network Link
(`SlowNetworkCondition`, 16 profiles: 100% loss, very bad network, Edge, 2G, 3G, LTE, Wi-Fi, DSL,
high-latency DNS, several in more than one variant), Thermal State (`ThermalCondition`: Fair,
Serious, Critical) and GPU Performance State (`GPUPerformanceState`: Min, Mid, Max). Internal
groups are left out.

Group:

```json
{"id": "SlowNetworkCondition", "name": "Network Link", "kind": "network", "phoneActive": false, "activeProfile": "",
 "destructive": false,
 "profiles": [{"id": "SlowNetwork3G", "name": "3G Network - best",
               "summary": "0.78 Mbps down · 0.33 Mbps up · 100 ms latency",
               "details": {"Downlink Bandwidth": "0.78 Mbps", "Downlink Latency": "100 ms", "…": "…"},
               "description": "", "wifi": "warn", "allowed": true, "note": "Your iPhone is connected over Wi-Fi, …"}]}
```

`kind` ∈ `network`, `thermal`, `gpu`, `other`. `details` is the phone's description split into
fields; when it has no fields, the raw text is in `description`. `wifi` is the profile's rule over
Wi-Fi: `ok`, `warn` (a network profile: it also slows the tunnel to this computer) or `blocked`
(`SlowNetwork100PctLoss` and `SlowNetworkVeryBadNetwork`, which would cut the tunnel so the reset
could never be sent). `allowed` and `note` apply that rule to the current transport.

Condition (also the `condition` event and `device.info`'s `condition` field, `null` when off):

```json
{"active": true, "group": "SlowNetworkCondition", "groupName": "Network Link", "kind": "network",
 "profile": "SlowNetwork3G", "name": "3G Network - best", "summary": "0.78 Mbps down · …",
 "setAt": 1793536000.0, "expiresAt": 1793536300.0, "timeoutS": 300, "remainingS": 284,
 "setBy": "gui-1", "transport": "usb"}
```

When nothing is on, the reply is `{"active": false}`.

Rules:
- One condition at a time. `condition.set` switches the old one off first (no `cleared` event for
  it) and sends `condition {reason: "set"}` for the new one.
- Over Wi-Fi, a `blocked` profile fails with `unsafe-over-wifi`, and a `warn` profile fails with
  `wifi-risk` unless `acceptWifiRisk` is true. Thermal and GPU profiles work on either transport.
- The condition is a [held resource](#broker) of the client that set it, scope `tunnel`, always
  with a timeout (`timeoutS`, 10 s to 30 min, default 5 min). It switches off on `condition.clear`
  from any client, at the timeout, when the setting client disconnects, when the tunnel drops or the
  active device changes, and at daemon shutdown. It runs on a DVT connection of its own; the phone
  resets the condition when that connection closes.
- Switching off sends `disableActiveCondition` (the phone doesn't answer it), then re-lists to check
  and closes the connection. After a tunnel drop the phone can't be reached, so once the daemon has
  reconnected it lists the conditions again and clears anything still on.
- `condition.clear` with nothing held still clears a condition the phone reports (left over from
  another tool or a crash), unless `force` is false.

Event `condition`: the Condition plus `reason` ∈ `set`, `cleared`, `timeout`, `client-gone`,
`tunnel-lost`, `shutdown`. When it ends, `active` is false and the other fields still name the
condition that was on. A new client's snapshot includes `condition {…, reason: "set"}` while one is
on.

### Appearance

The iPhone's display settings (CoreDevice's `com.apple.coredevice.configuration` service, in the developer disk images
made for iOS 27 and newer). See [features/appearance.md](features/appearance.md) for the rules.

| cmd | args | reply data |
|---|---|---|
| `appearance.get` | `{udid?}` | Appearance |
| `appearance.set` | `{values: {<setting>: value…}, hold?: bool, udid?}` | Appearance + `unconfirmed: [setting…]` (the phone took the change but still reports another value) |
| `appearance.release` | `{udid?}` | `{released: bool, restored: bool}`: ends this client's hold; `restored: false` = not now (the phone couldn't be reached, or needs the developer image again), and the daemon puts the settings back once it can |
| `appearance.reset` | `{udid?}` | Appearance + `restored: [setting…]`, `assumed: [{key, value}]` (settings the phone can't report, set to iOS's default), `failed: [setting…]` |

Settings and values: `style` `light`/`dark`; `textSize` `extraSmall`, `small`, `medium`, `large`, `extraLarge`,
`extraExtraLarge`, `extraExtraExtraLarge`, `accessibilityMedium`, `accessibilityLarge`, `accessibilityExtraLarge`,
`accessibilityExtraExtraLarge`, `accessibilityExtraExtraExtraLarge`; `increaseContrast`, `reduceMotion`,
`reduceTransparency`, `showBorders` bool; `colorFilter` `off`/`Protanopia`; `liquidGlass` 0 to 1.

Appearance (also the `appearance` event, sent after every change):

```json
{"udid": "…", "changed": 2, "heldBy": null,
 "settings": [
  {"key": "style", "value": "dark", "readable": true, "available": true, "changed": true, "original": "light"},
  {"key": "increaseContrast", "value": true, "readable": false, "available": true, "changed": true, "original": null}]}
```

- `readable: false` (`increaseContrast`, `liquidGlass`): the phone has no way to ask. `value` is what iOS Studio set
  last, `null` before that and after a reset; `original` is always `null`.
- `available: false`: this iPhone's iOS refused to answer for the setting.
- The user's own values are written to `~/.local/state/ios-studio/appearance/<udid>.json` before the phone is
  changed, and stay until `appearance.reset` (or until the phone has them again).
- `hold: true` makes the change temporary: the client holds the resource `appearance` (scope `session`, 30 minutes,
  restarted by each set). A later `appearance.set` with `hold` replaces the held values: settings it leaves out go
  back, and `values: {}` is allowed. The hold ends on `appearance.release`, when the client disconnects, at the
  timeout, on a device switch or at shutdown, and puts back the values from before it. If the phone can't be reached
  then, the daemon (or the next one) does it after reconnecting.
- While a client holds it, `appearance.set` from others answers `busy`; `appearance.reset` works.
- Every read or change of a setting opens a connection to the phone. `appearance.get` reads them all; in the other
  replies, the settings a command isn't about may be up to 15 seconds old.
- `device.info` has `appearanceChanged`, the number of settings remembered.
- Errors: `ddi-outdated`, `service-missing`, `appearance-unavailable` (no setting could be read), `not-supported`, `busy`, `bad-args`.

### Packet capture

| cmd | args | reply data |
|---|---|---|
| `pcap.start` | `{bundleId? \| pid?, maxSeconds?: 30, maxMB?: 50, udid?}` | Capture (running) |
| `pcap.stop` | – | Capture (finished, with `summary`) |
| `pcap.status` | – | Capture: the running one, else the last finished one, else `{running: false}` |

USB only: pcapd refuses the Wi-Fi tunnel (`ServiceProhibited`), so over Wi-Fi `pcap.start` fails
with `needs-usb`, "Packet capture needs a USB cable. Connect your iPhone with a cable and try
again." Over USB the daemon opens pcapd over the tunnel's RSD, or over usbmux lockdown if the
phone refuses that. One capture at a time (`busy` otherwise).

`bundleId` (plain or `XTL-<TEAM>.` form) keeps the packets of that app's executable, matched on
the packet's process or effective process (so a request `nsurlsessiond` makes for the app counts).
`pid` keeps one process. Neither = the whole phone. Packets of the daemon's own tunnel (`remoted`,
`remotepairingd`, and the interface they use) are always left out. `maxSeconds` is 3 to 300,
`maxMB` 1 to 500.

The capture writes `~/.cache/ios-studio/captures/cap-<YYYYmmdd-HHMMSS>.pcapng` (standard pcapng,
Ethernet link type; each packet has a comment `PID: …, ProcName: …, EPID: …, EProcName: …`). The
newest 20 files are kept.

Capture:

```json
{"running": false, "file": "<home>/.cache/ios-studio/captures/cap-20261101-142233.pcapng", "fileBytes": 41312,
 "startedAt": 1793536000.0, "endedAt": 1793536030.2, "seconds": 30.2, "maxSeconds": 30, "maxMB": 50,
 "filter": {"process": "MyApp", "bundleId": "XTL-ABCDE12345.com.example.myapp"}, "startedBy": "gui-1",
 "packets": 312, "bytes": 180214, "excluded": 40,
 "byProcess": [{"process": "MyApp", "packets": 300, "bytes": 170000}],
 "stopReason": "time", "error": null, "summary": Summary}
```

`stopReason` ∈ `time`, `size`, `stopped`, `client-gone`, `tunnel-lost`, `shutdown`, `error` (then
`error` holds the error object). `summary` is computed when the capture stops, from pcapd's
per-packet header and the IP, TCP and UDP headers only, never the payload:

```json
{"packets": 312, "bytes": 180214, "seconds": 30.2, "sentBytes": 40000, "receivedBytes": 140214,
 "byProcess": [{"process": "MyApp", "packets": 300, "bytes": 170000}], "processCount": 2,
 "topHosts": [{"host": "203.0.113.24", "port": 443, "protocol": "TCP", "service": "HTTPS", "packets": 200, "bytes": 120000}],
 "hostCount": 6, "protocols": {"TCP": 250, "UDP": 62}, "services": {"HTTPS": 250, "QUIC": 50, "DNS": 12},
 "ipVersions": {"IPv4": 280, "IPv6": 32}, "interfaces": {"en0": 312},
 "excludedTunnelPackets": 40, "otherProcessPackets": 1200}
```

The remote end of a flow is the side with the well-known port. `services` names common ports
(HTTPS, QUIC, DNS, HTTP, mDNS, NTP, Apple Push, …) and shows others as `TCP <port>`. A process
that sent on another's behalf is listed as `App (via nsurlsessiond)`.

The capture is a held resource of the client that started it (scope `tunnel`): it stops at its
time or size limit, on `pcap.stop` from any client, when that client disconnects, when the tunnel
drops and at shutdown. Event `pcap`: the running Capture about once a second (`byProcess` = top
5), then once more with the finished Capture and its `summary`.

#### Demo transport (`demo.transport`)

The demo daemon has the same commands with made-up data. Its iPhone starts on Wi-Fi, so capture
answers `needs-usb`. `demo.transport {transport: "usb" | "wifi"}` (demo only) plugs the made-up
cable in or out, sends `devices`, `connection` and `deviceInfo`, and like a real transport change
releases what the tunnel held. Demo captures are small valid pcapng files of invented headers from
documentation address ranges.

### Developer Mode and DDI

| cmd | args | reply data |
|---|---|---|
| `ddi.status` | `{udid?}` | `{mounted, build, latest, outdated}` (`build`: `""` when the iPhone doesn't say; `latest`: the build a mount installs; `outdated`: `null` when that can't be told) |
| `ddi.mount` | `{udid?}` | the same, `mounted: true` (downloads the image first when this computer doesn't have it; needs internet). A mounted image stays, even an outdated one |
| `ddi.update` | `{udid?}` | the same plus `replaced`. Replaces an outdated or unidentified image, mounts one when there is none |
| `devmode.status` | `{udid?}` | `{enabled}` |
| `devmode.reveal` | `{udid?}` | `{}` (makes the Developer Mode switch appear in Settings; USB lockdown only) |

Replacing the image cuts off whatever runs on it, so only `ddi.update` does it, and it answers `busy`, naming them,
while the mirror, a recording, a debugger, a symbol download, performance monitoring, a network condition, a
simulated location or an app's console is active. It checks before the download and again after it. The old image goes
only after the new one is downloaded. `ddiMounted`, `ddiBuild` and `ddiOutdated` go out as `deviceInfo`.

**The download** (`real/ddi_download.py`, about 20 MB from GitHub into pymobiledevice3's cache in
`~/.local/share/pymobiledevice3`) is separate from the work on the iPhone. It runs in a thread, once per daemon: later
requests join it, and it goes on when the client that started it leaves. It ends after 30 s without data, not after a
total time; mounting has 240 s of its own. `ddi.mount` and `ddi.update` wait for the download. Every other command that
needs the image waits until the download is 8 s old, then answers `ddi-downloading`.

`ddiProgress` tells all clients about it:

| `phase` | with | |
|---|---|---|
| `downloading` | `bytes`, `total` (0: not known yet) | at most 4 a second, only while data arrives |
| `downloaded` | | the image is in the cache |
| `installing` | `udid` | Apple signs the image and the iPhone loads it |
| `installed` | `udid` | |
| `failed` | `error`, and `udid` when it was the installation | |
| `cancelled` | `udid?` | the daemon stops, or another iPhone was selected |

A client that connects during `downloading` or `installing` gets the last event with its welcome. `ddi.mount` and
`ddi.update` have no fixed total time, so a client extends its limit with each event.

GitHub limits the speed of each connection, so the image comes in four ranges at once and the small files over a fifth
connection. With a server that has no ranges, the image comes in one piece.

Downloads use HTTPS only, with certificate checks, also after a redirect, and fetch only the fixed file names of the
build pymobiledevice3 names. The files go into a private folder beside the cache (`.ios-studio-ddi-<pid>-…`, 0700), each
with a size limit. The build id has to match, and each file on the disk has to match its SHA-384 in the image's BuildManifest. Only
then does the folder replace the cached one, in one rename. A failed download changes nothing, and what a killed daemon
left behind is removed when the next download starts. If a new pymobiledevice3 keeps its cache differently, the daemon
logs that and lets `auto_mount` download by itself.

### Profiles

| cmd | args | reply data |
|---|---|---|
| `profiles.list` | `{udid?}` | `[{name, uuid, appId, team, teamName, created, expires, expired, devices, isXcodeManaged, getTaskAllow, certSha1}]` newest expiry first; `created/expires` are epoch seconds; `certSha1` lists the SHA-1 (hex) of each developer certificate in the profile |

### Pairing

| cmd | args | reply data |
|---|---|---|
| `pair.status` | – | `{records: [{udid, wifi: bool, usb: bool, path}], usb: [udid…]}` |
| `pair.start` | `{method: "usb" \| "wifi", udid?, timeout?: 300}` (`timeout` in seconds, Wi-Fi only) | `{started: true, method}` (the method used; without one: `usb` when a cable is in, else `wifi`); progress comes as `pair` events; `bad-args` for another method |
| `pair.code` | `{code}` | `{}`; only when a `pair` event asked for `need-code`, otherwise `bad-args` |
| `pair.cancel` | – | `{}` |

- `usb`: needs the phone on a cable. Lockdown pairing (the phone shows **Trust This Computer**;
  the user taps Trust and enters the passcode), then the Wi-Fi RemotePairing record is created
  over the same cable with no further tap.
- `wifi` (iOS 27+, no cable): the daemon advertises this computer as a pairable host and shows a
  6-digit code (`pair` event `phase: "show-code"`). The user opens Settings > Developer > Paired
  Macs on the phone, taps this computer under "Other Devices" and types the code **on the phone**.

Pair event:

```json
{"phase": "waiting", "method": "wifi", "message": "On your iPhone, open Settings › Developer › Paired Macs", "code": null, "udid": null}
```

Note: in the iOS 27 Wi-Fi flow the code is shown by **this computer** and typed on the phone, so
`pair.code` is normally not used; it exists for PIN-entry flows (`need-code`), which no current
iPhone flow triggers.

`phase` ∈ `starting`, `waiting` (instructions in `message`), `trust` (tap Trust on the phone),
`show-code` (`code` = 6 digits to type on the phone), `need-code` (type the code shown on the phone
into the app → `pair.code`), `done` (`udid`, `name`), `failed` (`message`, `detail`), `cancelled`.

### Syslog (live device log), used by the Logs page

| cmd | args | reply data |
|---|---|---|
| `syslog.start` | `{udid?, filters?: Filters}` | `{running: true, filters}`; replaces this client's subscription |
| `syslog.filter` | `{filters: Filters}` | `{filters}`; changes this client's filters without reconnecting |
| `syslog.stop` | – | `{running: false}`; ends this client's subscription only |

All three are per client (see [Broker](#broker)): two clients can stream with different filters at
the same time over one phone stream.

Filters (all optional, combined with AND; empty/omitted = everything):

```json
{
  "processes": ["MyApp", "SpringBoard"],  // exact process (executable basename) match, any of
  "pids": [812],                               // any of
  "minLevel": "default",                       // "debug" < "info" < "default" < "error" < "fault"
  "text": "camera",                            // case-insensitive substring of message, process or subsystem
  "subsystem": "com.apple.camera",             // prefix match
  "bundleId": "app.myapp.mobile.dev"       // convenience: resolves to that app's executable (+ lines naming it)
}
```

Events: `{"event": "syslog", "data": [SyslogEntry, …]}`, flushed **every 100 ms** when there is
anything to send, **at most 200 entries per batch** (so at most 2000 entries/s reach the UI). The
pending buffer holds at most 1000 entries; on overflow the oldest are dropped and counted in
`syslogState.dropped` (emitted at most once per second while dropping). Messages longer than 8 KB
are truncated with `…`.

Measured on the iPhone 17 Pro over Wi-Fi: an **unfiltered** stream is ~1500–2000 entries/s (the
phone is chatty), so the UI should keep a ring buffer (e.g. 5000 rows) and ideally pass at least a
`minLevel`, `processes` or `bundleId` filter. A single `pids` entry is filtered on the phone itself
(cheapest); everything else is filtered in the daemon.

SyslogEntry:

```json
{"ts": 1730459123.456789, "process": "MyApp", "pid": 812, "level": "error",
 "subsystem": "com.apple.camera", "category": "capture", "message": "text\nmay be multi-line",
 "image": "AVFCapture"}
```

- `level` ∈ `debug`, `info`, `default`, `error`, `fault` (`default` = os_log "notice"/default; the
  rare "user action" level is reported as `default`).
- `subsystem`, `category` are `""` when the entry has no os_log label.
- `image` is the basename of the sending library/binary (`""` if none).

`syslogState` (per client): `{running, udid, filters, dropped, reconnecting, error?}`. When the tunnel drops,
the daemon sets `reconnecting: true` and resumes the stream automatically after reconnecting
(entries during the gap are lost).

### App console (`console.*`), used by Logs › Console and `ios_app_console_read`

What an app prints (Swift `print()`, stdout and stderr). `app.launch` with `console: true` (or
`console.launch`, same arguments) opens CoreDevice's stdio socket (`com.apple.coredevice.openstdiosocket`)
and launches the app attached to it; the daemon keeps everything the app writes until it exits. The
console only exists for apps the daemon launched: an app that was already running has no stdout to
attach to. Code: `helper/iosstudio/device/features/console/core.py` (buffers, commands), `features/console/real.py` (iPhone),
`features/console/demo.py` (demo). More in [features/app-console.md](features/app-console.md).

| cmd | args | reply data |
|---|---|---|
| `console.launch` | `{bundleId, args?, env?, udid?, splitStderr?: false}` | `{bundleId, pid, console: ConsoleSession}`; if the socket can't be opened the app is launched without it: `{bundleId, pid, console: {error: {code: "console-unavailable", message}}}`. Errors as `app.launch`: `private-app`, `system-app` |
| `console.read` | `{sessionId?` or `bundleId?, cursor?, limit?: 500 (≤5000), wait?: s ≤ 20}` | `{entries: [ConsoleLine…], cursor, nextCursor, hasMore, missed, bufferStart, total, session}`; `bundleId` picks that app's newest session (plain or `XTL-` form) |
| `console.list` | `{bundleId?}` | `{sessions: [ConsoleSession…]}` newest first |
| `console.stop` | `{sessionId?` or `bundleId?}` | ConsoleSession; stops capturing (closes the socket, see the note below) |
| `console.clear` | `{sessionId?` or `bundleId?}` (none = all) | `{cleared: [id…]}`; drops the kept lines, numbering continues |

ConsoleLine: `{"ts": 1730459123.456, "stream": "out", "text": "Loaded 3 places", "cut": 120}`.
`stream` is `out` (stdout and stderr together: the iPhone's default, one pseudoterminal), `stdout` /
`stderr` (when they come on separate sockets: `splitStderr`, or demo mode) or `meta` (a note from the
daemon, such as how many lines were dropped). `cut` (only when > 0) counts the bytes of an over-long line
that weren't kept.

ConsoleSession: `{sessionId, bundleId, name, pid, status, running, streams: "merged" | "split", started,
ended, lines, bufferStart, bytes, dropped, cutLines, owner, reason?, error?}`. `status` ∈ `running`,
`ended` (the app exited), `stopped` (`console.stop`, device switch, daemon shutdown, or too many at
once), `lost` (the connection broke; the app may still run).

Events: `console` `{sessionId, bundleId, first, lines: [ConsoleLine…], skipped?}` every 100 ms while
there are new lines (`first` is the number of `lines[0]`; at most 1000 per event, the rest are only in
the buffer and counted in `skipped`), and `consoleState` (ConsoleSession) when a session starts or
stops (also in the welcome).

Limits, per session: lines are split on `\n` (a CR before it is dropped, a partial line is shown after a
quiet second or when the app exits), invalid UTF-8 becomes U+FFFD, terminal escapes are removed, a line
keeps its first 8 KB. The buffer keeps 10,000 lines or 2 MB. More than 2,000 lines a second (bursts of
4,000 allowed) are dropped and counted in `dropped`, with a `meta` line saying how many. At most 6
sessions capture at once (launching a 7th app stops the oldest); 4 ended ones are kept for reading.
Relaunching the same app ends its previous session (the phone stops the old process).

`splitStderr: true` asks the phone for a second socket for stderr. It's experimental (not checked on
every iOS version); when the phone refuses, the launch falls back to one socket.

### Crash reports, used by the Logs page

| cmd | args | reply data |
|---|---|---|
| `crash.list` | `{udid?, process?: str, flush?: true}` | `[CrashItem…]` newest first |
| `crash.pull` | `{name, udid?}` (`name` = `CrashItem.name`, which is the device path) | `{path, summary: CrashSummary}` |

CrashItem:

```json
{"name": "/MyApp-2026-11-01-142233.ips", "file": "MyApp-2026-11-01-142233.ips",
 "process": "MyApp", "date": "2026-11-01T14:22:33+01:00", "ts": 1793539353.0,
 "dateLocal": false, "kind": "crash", "retired": false}
```

`kind` ∈ `crash`, `resource` (cpu/wakeups/disk writes), `jetsam`, `hang`, `other`; derived from the
file name. `date` is the phone's wall-clock time from the file name, with its UTC offset when the
phone's time zone is known; otherwise it has no offset, `dateLocal` is true and `ts` assumes the
computer's zone. `flush` (default true) first moves reports still pending on the phone into the list.

`crash.pull` copies the file to `~/.cache/ios-studio/crashes/<udid>/<file>` (re-used when already
pulled) and parses the `.ips` header + body:

```json
{"process": "MyApp", "bundleId": "app.myapp.mobile.dev", "appVersion": "0.1.0 (1)",
 "osVersion": "iPhone OS 27.2 (24B115)", "date": "2026-11-01 14:22:33.00 +0100",
 "exceptionType": "EXC_CRASH", "signal": "SIGABRT", "terminationReason": "…",
 "crashedThread": 0, "frames": ["0 libsystem_kernel.dylib __pthread_kill + 8", "…"],
 "bugType": "309", "incident": "UUID"}
```

Any field may be `null` (resource reports have no exception). `frames` = the first 15 frames of
the crashed thread, unsymbolicated app frames are `"<image> + 0xOFFSET"`.

The summary also has `symbolication` (helper/iosstudio/features/crash_symbols.py, see
[features/crash-symbolication.md](features/crash-symbolication.md)): the app's frames resolved against
the kept build with the same UUID. Resolved entries of `frames` are rewritten as
`"<n> <image> <function> (<file>:<line>:<col>)"`, and `symbolication.frames` is aligned with them
(`null` for system or unresolved frames):

```json
{"status": "full", "reason": "ok", "message": "Resolved the app's frames to file:line.", "hint": null,
 "project": "/home/me/Developer/MyApp",
 "frames": [null, {"image": "MyApp", "function": "Forecast.first()", "file": "Sources/MyApp/Forecast.swift",
                   "path": "/home/me/Developer/MyApp/Sources/MyApp/Forecast.swift", "line": 6, "column": 17}]}
```

`status` ∈ `full`, `partial`, `none`, `not-needed`; `reason` ∈ `ok`, `partial`, `no-debug-info`,
`no-build`, `pruned`, `no-symbolizer`, `unsupported`, `no-app-frames`, `error` (the symbolizer failed;
`message` names the error); `hint` says what to do. The summary always has `symbolication`. Every
thread's resolved frames are saved next to the copy as `<file>.symbols.json`
(`{"frames": {"<thread>:<frame>": {…}}, …}`), which `ios_crash_get(section='threads')` reads.

### Performance metrics, used by the Performance tab and the MCP metrics tools

A metrics session follows one app and keeps one compact row per interval (about an hour at 1 Hz) plus
its events. The daemon opens one tap per metric set on its own tunnel and shares it between every
session that wants it; a tap closes with its last session. Sysmontap and the hitch trace each have a DVT
connection of their own. Energy, network and graphics share one more, where the two request/response
gauges are polled one after the other once a second. Battery uses the diagnostics service on its own
5 s cadence. A gauge that doesn't answer within 4 s skips that sample (the field is missing from the
row); after 5 ticks in a row with every polled gauge failing, the connection is rebuilt. A set that stays
down for 20 s gets a note in the session's `notes` (for example "Energy data paused: the phone is slow to
answer. It resumes by itself."), which clears when it answers again. On an iPhone 17 Pro over Wi-Fi
every set sampled without gaps for a 60 s run. A session is held by the client that started it: it
stops when that client disconnects, when nobody reads it (`metrics.read` or `metrics.snapshot`) for 2 hours, or when the active iPhone changes.
Stopped sessions stay readable (the newest 6). At most 4 run at once.

| cmd | args | reply data |
|---|---|---|
| `metrics.start` | `{bundleId` or `pid, name?, sets?: [str], intervalMs?: 1000 (≥1000), udid?}` | MetricsSession. The same client starting the same app again gets the running session back |
| `metrics.stop` | `{sessionId}` | MetricsSession + `summary` (Stats) |
| `metrics.list` | `{}` | `{sessions: [MetricsSession…]}` |
| `metrics.read` | `{sessionId, kind?: "samples"` or `"events", cursor?, limit?: 600 (≤4000), wait?: s ≤ 20}` | `{entries, cursor, nextCursor, hasMore, missed, bufferStart, total, kind, session}` |
| `metrics.snapshot` | `{sessionId?, recentEvents?: bool}` | `{session, stats: Stats, recentEvents?}` (the last 20 events); without `sessionId` and no running session: `{sessions}` |
| `metrics.series` | `{sessionId, metric, points?: 60 (≤600)}` | `{sessionId, metric, label, unit, buckets: [{t0, t1, min, avg, max, n}], stats}` |
| `metrics.export` | `{sessionId}` | `{sessionId, path, eventsPath, rows, events, bytes, columns}`: CSV files under `~/.cache/ios-studio/metrics/` |
| `metrics.hitches` | `{sessionId, seconds?: 60 (5 to 60), stop?: bool}` | MetricsSession; frame hitch tracking for at most 60 s |
| `metrics.launchProfile` | `{bundleId, udid?}` | LaunchProfile. Quits and relaunches the app: confirm with the user first. Error: `private-app` |
| `metrics.leaks` | `{bundleId, udid?}` | LeakReport. Pauses the app while its heap is scanned: confirm first. Error: `private-app` |

`sets` (default: all but `hitches`):

| set | source | fields in a sample |
|---|---|---|
| `process` | Sysmontap at 1 Hz. Rows are deltas, so the last values per pid are kept, and counters become rates | `cpu` (% of one core), `mem` (footprint MB), `rss` (MB), `threads`, `wakeups` (/s), `faults` (/s), `diskR`, `diskW` (KB/s), `sysCpu` (% of the whole phone) |
| `energy` | EnergyMonitor for the app's pid (the first, cumulative sample is dropped) | `energy`, `eCpu`, `eGpu`, `eNet`, `eDisplay`, `eLoc`, `eOverhead`, `thermal` (thermal-state cost) |
| `graphics` | the Graphics instrument | `fps` (Core Animation frames per second of the whole display, not the app), `gpu` (%), `gpuMem` (MB) |
| `network` | NetworkStatistics for the app's pid | `netRx`, `netTx` (KB/s) |
| `battery` | IOPMPowerSource every 5 s | `batt` (%), `battMw`, `charging` (0/1) |
| `events` | the daemon's own syslog stream (one more subscriber, level `default` and up) and, after the app quits, the crash report list | events only |
| `hitches` | ActivityTraceTap signposts (`FrameUpdate`, `Commit`, `UpdateSequence`), filtered by pid here. Very heavy (2,000 to 3,500 rows a second for the whole phone), so it's opt-in and capped at 60 s | `hitchMs`, plus `hitch` events |

Every sample also has `ts` and `pid`. A field is missing when its tap has no fresh value.

MetricsSession:

```json
{"sessionId": "m1", "bundleId": "XTL-A1B2C3D4E5.com.example.app", "name": "MyApp", "pid": 812,
 "follow": true, "sets": ["process", "energy", "graphics", "network", "battery", "events"],
 "intervalMs": 1000, "started": 1793549796.99, "stopped": null, "running": true,
 "status": "running", "samples": 295, "events": 9,
 "hitchTracking": {"running": false, "until": null}, "owner": "ios-studio-3", "notes": []}
```

`status` is `starting`, `running`, `waiting-app` (the app isn't running; sampling starts when it opens),
`reconnecting` (every tap is failing; `error` says why), `app-exited` (a bare `pid` session whose process
quit) or `stopped`. A session that didn't stop on request has `error.code` `client`, `timeout`, `session` or
`shutdown`. A `bundleId` session follows relaunches: it picks up the new pid within about 2 s and records
`exit` and `launch` events.

MetricsEvent: `{ts, kind, text, durationMs?, source?, report?}`. `kind` is one of `hang` (HangTracer; needs
Hang Detection on, iPhone Settings › Developer), `jetsam` (a memorystatus kill that names the app, or a
JetsamEvent report written when it quit), `crash` (a new report for the app's executable after it quit),
`watchdog`, `thermal` (at most one per 30 s), `hitch` (`durationMs` of the slow frame), `exit`, `launch`,
`note`.

Stats (also what `metrics.stop` returns as `summary`):

```json
{"window": {"samples": 300, "start": 1793549531, "end": 1793549830, "seconds": 299},
 "series": {"cpu": {"min": 2, "avg": 21.3, "p95": 33.3, "max": 96.4, "last": 18, "n": 300}},
 "memory": {"slopeMbPerMin": 3.26, "r2": 0.87, "seconds": 258, "growthMb": 14, "from": 138.4, "to": 152.2,
            "likelyLeak": true},
 "cpuSpikes": {"count": 3, "longest": 5, "items": [{"ts": 1793549651, "seconds": 5, "peak": 96}]},
 "fpsDrops": {"count": 3, "items": [{"ts": 1793549636, "seconds": 5, "low": 44}]},
 "hitches": {"count": 9, "totalMs": 853, "worstMs": 128},
 "battery": {"charging": false, "from": 78, "to": 76, "drainPctPerHour": 16.5, "mWh": 120.9, "avgMw": 1437},
 "energy": {"avg": 5.75, "max": 11.96, "byComponent": {"Display": {"avg": 2.15, "share": 37}}},
 "io": {"diskR": {"avg": 37.9, "max": 428, "unit": "KB/s"}},
 "eventCounts": {"jetsam": 1, "hang": 1, "hitch": 9},
 "anomalies": [{"kind": "leak", "level": "warn",
                "text": "Memory grew 3.26 MB/min for 4 minutes (138.4 → 152.2 MB): a possible leak. Run Check for leaks."}]}
```

The rules live in `helper/iosstudio/device/features/metrics/stats.py`. The memory trend is a linear fit of the footprint since the
app's last launch, over the whole run and the last 10 and 5 minutes; the most leak-like window is
reported, and it counts as a likely leak at 1 MB/min or more with R² ≥ 0.6 over at least 2 minutes. A CPU
spike is above 80% for 3 s or more. An FPS drop is 10 to 50 fps for 2 s or more (below 10 the screen is
mostly idle rather than dropping frames). Battery drain is a linear fit of the level over at least 2
minutes, and mWh integrates `battMw`.

LaunchProfile:

```json
{"bundleId": "XTL-A1B2C3D4E5.com.example.app", "name": "MyApp", "pid": 812, "seconds": 4.2,
 "phases": [{"name": "Loading libraries (dyld)", "ms": 182.4}, {"name": "Static initializers", "ms": 41.7},
            {"name": "First frame (timed on this computer)", "ms": 690}],
 "preMainMs": 224.1, "firstFrameMs": 690, "timing": {"spawn": 0.0, "init": 0.18, "main": 0.22},
 "counts": {"images": 312, "dlopen": 4},
 "verdict": "OK launch (690 ms). Apple suggests the first frame within 400 ms."}
```

The daemon launches the app suspended (killing the running copy), lets DyldMetrics capture the loader
timing at `main`, resumes it, and stops the first-frame timer at the app's first `FrameUpdate`, `Commit` or
`UpdateSequence` signpost. That timer runs on this computer, so expect about ± 0.2 s. DyldMetrics only
works for development-signed apps; for other apps `dyldError` and `note` say so and only the first frame
is timed.

LeakReport: `{bundleId, name, pid, leakCount, leakedBytes, seconds, memgraphPath?, memgraphBytes?,
verdict}`. `leakedBytes` is null because the phone doesn't report sizes. The app has to be running and
debuggable (errors `not-running`, `not-debuggable`). The leaked-only memory graph is saved next to the CSV
exports, for `leaks` or Xcode on a Mac.

### Files

The camera roll (read-only) and app containers, used by iPhone › Files and the MCP file tools.
Implementation: `helper/iosstudio/device/features/files/real.py` and `features/cameratest/real.py` (demo twins
`demo.py`), shared helpers in `helper/iosstudio/device/features/files/core.py`.

| cmd | args | reply data |
|---|---|---|
| `media.list` | `{offset?: 0, limit?: 200 (≤1000), kind?: "photo"\|"video", refresh?: bool, udid?}` | `{total, offset, items: [MediaItem…], source, photos, videos}` newest first |
| `media.thumb` | `{id \| path, udid?}` | `{id, path, source}`: a local JPEG; `source` ∈ `cache`, `phone`, `generated` |
| `media.pull` | `{ids \| paths, dest?: "~/Pictures/iPhone", convertHeic?: false, transferId?, udid?}` | `{transferId, dest, files, skipped, failed: [{path, message}], bytes, converted, notConverted, seconds}` |
| `container.list` | `{bundleId, path?, documentsOnly?: false, udid?}` | `{bundleId, name, path, root, mode, developer, fileSharing, writable, entries: [Entry…]}` |
| `container.pull` | `{bundleId, paths \| path, dest?: "~/Downloads", transferId?, udid?}` | `{transferId, dest, files, bytes, seconds}`; folders are copied whole |
| `container.push` | `{bundleId, srcs \| src, path?, overwrite?: false, transferId?, udid?}` | `{transferId, path, files, bytes, seconds}`; `path` (a phone folder) is created if missing |
| `container.mkdir` | `{bundleId, path, udid?}` | `{path}` |
| `container.delete` | `{bundleId, paths, udid?}` | `{deleted, failed}`; recursive (UI must confirm first) |
| `transfer.cancel` | `{transferId \| id}` | `{transferId, cancelled: bool}`; the transfer's request then fails with `cancelled` |
| `transfer.list` | – | `[{id, kind}]` running transfers |
| `cameratest.run` | `{bundleId, inputs: [local path…], args?: [str] \| str, env?: {} \| "K=V, …", timeout?: 60 (5 to 900), testId?, minLevel?: "info", udid?}` | CameraTest (below) |

MediaItem:

```json
{"id": "DCIM/100APPLE/IMG_0001.HEIC", "path": "DCIM/100APPLE/IMG_0001.HEIC", "name": "IMG_0001.HEIC",
 "kind": "photo", "date": "2026-10-30T18:12:05", "ts": 1793383925.0, "width": 4032, "height": 3024,
 "duration": null, "size": 2310044, "thumb": "<home>/.cache/ios-studio/thumbs/<udid>/DCIM_100APPLE_IMG_0001.HEIC.jpg"}
```

Camera roll:
- `media.list` lists `DCIM` over AFC (about 0.1 s for 1,400 files) and joins it with a copy of
  `PhotoData/Photos.sqlite` (plus `-wal`/`-shm`) for dates, sizes, dimensions and video length
  (`source: "photos-db"`). The copy lives in `~/.cache/ios-studio/media/<udid>/` and is pulled
  again only when the database's size or mtime changes. Assets in Recently Deleted or Hidden, iCloud-only
  assets (not in DCIM) and Live Photo companion videos are left out. When the database's columns
  aren't the expected ones (they change between iOS releases), the plain DCIM listing is used
  (`source: "dcim"`; `date`, `size` and dimensions are `null`). Listings are reused for 15 s;
  `refresh` forces a new one.
- `media.thumb` writes `~/.cache/ios-studio/thumbs/<udid>/<path>.jpg`: the phone's own thumbnail
  (`PhotoData/Thumbnails/V2/<path>/5005.JPG`, or a video key frame) when there is one, else it pulls the
  original (up to 80 MB) and converts it with vips, ImageMagick or ffmpeg (Qt has no HEIF plugin, so
  HEIC never reaches the UI as is). At most 4 thumbnails are made at a time. `no-converter` (fix →
  Setup › System packages) when no tool could read the file, `no-thumbnail` for a huge original.
- `media.pull` copies originals unchanged; files already imported (same name and size) are skipped,
  other name clashes become `name (2).ext`. With `convertHeic`, HEIC/HEIF photos are saved as JPEG
  (heif-convert, vips, ImageMagick or ffmpeg); one that can't be converted stays HEIC and counts in
  `notConverted`.
- Nothing ever writes to `DCIM` or `PhotoData`.

Containers (house_arrest):
- Your development builds (`get-task-allow`) vend the whole container (`mode: "container"`, `root: "/"`:
  `Documents`, `Library`, `tmp`). Entries the phone refuses (such as `SystemData`) are skipped.
- App Store apps with `UIFileSharingEnabled` vend `Documents` only (`mode: "documents"`, `root:
  "/Documents"`); `documentsOnly` gives the same view of your own app.
- Any other app fails with `no-file-sharing` ("This app doesn't share files…").
- Paths are POSIX paths inside `root`; `..` is refused (`bad-args`). `container.push` first checks
  every target and fails with `exists` (the clashing paths in `detail`, one per line) unless
  `overwrite`; nothing is copied then. Pulls never overwrite local files (`name (2).ext`).
- Error codes besides the common ones: `no-file-sharing`, `denied` (the phone refused this path),
  `exists`, `no-space`, `not-found`.
- `container.list`, `container.mkdir` and `container.delete` reuse one house_arrest connection per app
  (and mode) until the tunnel drops. A kept connection goes stale when the app is relaunched, crashes or
  is reinstalled (AFC then answers "not found" even for the root), so on an AFC or connection error a
  kept connection is closed and the command runs once more on a fresh one; only an error from a fresh
  connection is reported (a path that really is missing is still `not-found`). `app.launch`, `app.kill`,
  `app.install` and `app.uninstall` also drop that app's kept connections and its cached file-sharing info.

Transfer event (`transfer`):

```json
{"id": "m4211-3", "kind": "media.pull", "state": "running", "bytes": 10485760, "total": 48211322,
 "files": 2, "count": 9, "file": "IMG_0003.HEIC", "seconds": 1.9, "dest": "<home>/Pictures/iPhone"}
```

`kind` ∈ `media.pull`, `container.pull`, `container.push`, `cameratest.push`, `cameratest.pull`; `state`
∈ `running`, `done`, `failed` (with `error`), `cancelled`. Pass your own `transferId` to match events
to a request before its reply arrives. A client that disconnects cancels its transfers.

#### Camera test (`cameratest.run`)

One job for your own app (others fail with `not-dev-app`): clear `Documents/CameraTestOutput` and
`Documents/CameraTestInput`, copy `inputs` to `CameraTestInput`, stop and launch the app with `args`
(default `["-cameraTestMode", "1"]`) and `env` while recording its log (bundleId filter, `minLevel`),
wait for `CameraTestOutput/done.json`, the app exiting (checked every 3 s) or `timeout` seconds,
copy `CameraTestOutput` to `~/.cache/ios-studio/cameratest/<testId>/pulled/`, and look for new crash
reports. `cameratest` events report each step; `transfer.cancel {transferId: testId}` stops it. The
reply comes when the run ends, so give the request `timeout + ~60 s`. The app-side hook is in
[camera-testing.md](camera-testing.md).

```json
{"testId": "ct4211-7", "bundleId": "XTL-ABCDE12345.com.example.myapp", "ok": true, "timedOut": false,
 "exited": false, "done": {"results": [{"file": "cat.jpg", "frame": 0, "label": "cat"}]}, "doneRaw": null,
 "outputDir": "<home>/.cache/ios-studio/cameratest/ct4211-7/pulled/CameraTestOutput",
 "outputs": ["<…>/CameraTestOutput/done.json", "<…>/CameraTestOutput/cat-annotated.png"],
 "logLines": ["14:22:31 info    MyApp: CameraTest: 1 input file(s)", "…"], "logCount": 37,
 "logFile": "<…>/ct4211-7/syslog.txt", "newCrashes": [CrashItem…], "pid": 812, "seconds": 6.4,
 "args": ["-cameraTestMode", "1"], "env": {}, "timeout": 60,
 "steps": [{"id": "check", "title": "Check the app", "state": "done", "detail": "MyApp"}, "…"]}
```

`ok` = `done.json` parsed and no new crash. `doneRaw` holds the text (≤20 KB) when `done.json` isn't
valid JSON. `logLines` keeps the last 400 lines; `syslog.txt` has all of them. Step ids: `check`,
`clear`, `push`, `launch`, `wait`, `pull`, `crashes`.

### App data (`appdata.*`), used by iPhone › Apps › an app › Data and the MCP app data tools

An app's UserDefaults and SwiftData / Core Data / SQLite stores, and resets to first launch. Your own
development builds only (house_arrest VendContainer, like `container.*`); any other app is `not-developer`.
Implementation: `helper/iosstudio/device/features/appdata/real.py` (demo twin `features/appdata/demo.py`),
shared logic in `helper/iosstudio/features/app_data.py`. See [features/app-data.md](features/app-data.md).

| cmd | args | reply data |
|---|---|---|
| `appdata.defaults` | `{bundleId, full?: false, udid?}` | `{bundleId, path, exists, running, keys: n, values: {key: JSON}, types: {key: type}, truncated, size, format: "binary"\|"xml", waited?, reverted?: [{key, expected, actual}]}` |
| `appdata.defaults.set` | `{bundleId, key, value, type?, stopApp?: false, refresh?: true, artifact?, dryRun?: false, udid?}` | Change (below); `dryRun` → `{ok: false, dryRun: true, running, existed, previous?, value, type, …}` and nothing is written |
| `appdata.defaults.delete` | `{bundleId, key, stopApp?, refresh?: true, artifact?, dryRun?, udid?}` | Change (below), without `value`/`type`/`launchArgs` |
| `appdata.defaults.refresh` | `{bundleId, stopApp?, artifact?, udid?}` | `{ok, bundleId, stopped, refreshed, artifact?, refreshError?, warning?}`: after changes made with `refresh: false` |
| `appdata.stores` | `{bundleId, udid?}` | `{bundleId, running, stores: [Store…]}`: SwiftData first, then Core Data, then plain SQLite |
| `appdata.rows` | `{bundleId, store (phone path), table (name, or entity name), offset?: 0, limit?: 50 (≤200), udid?}` | `{bundleId, store, table, columns: [{name, type, date?}], rows: [[cell…]], offset, limit, total, more}` |
| `appdata.reset` | `{bundleId, mode: "wipe"\|"reinstall", confirm?: false, stopApp?: false, refresh?: true (wipe), artifact?, project?, udid?}` | dry run: `{dryRun: true, mode, bundleId, running, items: [{path, size, kind: "file"\|"dir", files, category}], count, files, bytes, truncated, project?, projectPath?, artifact?}`; confirm: `{dryRun: false, mode, bundleId, removed, failed, bytes, stopped, reinstalled, refreshed? (wipe), refreshError?, warning?, artifact?, project?, seconds}` |

Change (`defaults.set` / `defaults.delete`):

```json
{"ok": true, "bundleId": "XTL-ABCDE12345.dev.example.app", "key": "note", "path": "/Library/Preferences/<bundle id>.plist",
 "existed": true, "previous": "hello", "previousType": "string", "value": "edited", "type": "string",
 "stopped": true, "waited": 10.0, "backup": "<home>/.cache/ios-studio/appdata/<bundle id>/backups/….plist",
 "needsRelaunch": true, "attempts": 1, "refreshed": true, "artifact": "<project>/xtool/App.ipa",
 "verified": true, "method": "reinstall"}
```

`method` is one of:

- `reinstall`: the file was changed and the app's last signed build installed over it, so the app sees the
  change on its next launch.
- `file`: only the file changed, because of `refresh: false`, no build, or a failed install
  (`refreshError {code, message}`). Then `warning` says iOS may hand the app its cached copy, and
  `launchArgs` (e.g. `["-note", "edited"]`) apply a string, number or bool value for one launch through
  `app.launch` `args`.
- `none`: a delete of a key that isn't there.

The other fields:

- `verified`: the file read back holds the change (`null` if it couldn't be read).
- `attempts`: writes made. A write cfprefsd overwrote is made again, up to 3 times.
- `waited`: seconds spent waiting for cfprefsd after a kill.

Store: `{name, path, size, kind: "swiftdata"|"coredata"|"sqlite", cached, tables: [{name, entity?, rows,
columns: [{name, type, meta?}], meta}], error?: {code, message}}`. A store that can't be read keeps its
place with `error` (`bad-store`, `too-big`), and the others still show.

Values (`appdata.defaults`): plist types that JSON lacks are tagged, so a value read can be written back
unchanged: `{"$type": "data", "base64", "size"}`, `{"$type": "date", "iso": "…Z"}`, `{"$type": "uid", "value"}`,
`{"$type": "float", "value": "inf"|"-inf"|"nan"}`, and a dictionary with its own `$type` key becomes
`{"$type": "dict", "value": {…}}`. Without `full`, strings over 2,000 characters, Data over 48 bytes and
arrays or dictionaries over 200 items come back as `{"$type": "string"|"data"|"array"|"dict", "truncated":
true, "preview", "length"|"size"|"count"}`, and keys stop after about 256 KB of JSON (`truncated: true`). A
shortened value is refused on write (`truncated-value`). `full: true` returns everything, up to the 8 MB
file limit.

`type` on set: `string`, `int`, `float`, `bool` (also "yes"/"no", 1/0), `date` (ISO 8601, a bare date is
midnight UTC), `data` (base64) or `json` (text that holds JSON). Without it the JSON type decides, and text
stays text. The file keeps its format (binary or XML); a new file is binary.

Cells (`appdata.rows`): numbers, null and short text as they are; text over 256 characters is
`{"$type": "text", "preview", "length", "truncated": true}`; blobs are `{"$type": "blob", "size", "hex"}` (the
first 16 bytes, `truncated` when longer); in SwiftData and Core Data stores a `TIMESTAMP` column (seconds
since 2001) is `{"$type": "date", "iso", "raw"}` and its column has `date: true`. Rows come in primary key
order (rowid without one). An unknown table is `no-table`.

Rules:
- Every command opens its own house_arrest connection. A kept one goes stale when the app is killed or
  installed, and then reads as "no file" (seen on an iPhone). An AFC error is retried once on a new connection
  a second later, and an empty result within 30 s of a kill or an install is read again after 1.5 s.
- Writes (`defaults.set`, `defaults.delete`, `defaults.refresh`, `reset` with `confirm`) never happen while
  the app runs: they fail with `app-running` unless `stopApp: true`, which kills it first and waits for it to
  exit. The fix is `{"label": "Stop the app", "page": "device", "tab": "apps", "app": <bundle id>, "section":
  "data", "action": "stop-app"}`. A failed running check is an error too, never taken as "stopped".
- cfprefsd (the iPhone's settings service) saves a killed app's last settings 2 to 7 s after the kill, not at
  the kill (measured on an iPhone). So reads, writes and wipes within 10 s of a kill wait out the rest of that
  time (`waited`). `app.kill` records the time for any client, and so does `stopApp`. Then the file must be
  unchanged for 1 s before it's read for a change.
- cfprefsd also keeps the app's settings in memory after it exits, hands that copy to the next launch and
  writes it back over the file. Waiting (60 s tried), rewriting the file in place, or deleting it and writing a
  new one don't change that. Installing the app's signed build over itself (an upgrade, which keeps the
  container) does. So `refresh` (on by default) installs the newest signed build of the bundle id after the
  write (`artifact`, or the same search as `reinstall`). Every defaults write is remembered in
  `~/.cache/ios-studio/appdata/<bundle id>/writes.json`. When a later `appdata.defaults` finds a key back at
  its old value, it lists it once in `reverted`.
- A defaults write reads the file again, changes one key, saves the old file to
  `~/.cache/ios-studio/appdata/<bundle id>/backups/` (the newest 10) and writes the new one as
  `<name>.iosstudio-new`, then renames it over the old one.
- The preferences file is `Library/Preferences/<bundle id>.plist` (installed id, then the id without the
  `XTL-<TEAM>.` prefix).
- Stores are files ending in `.store`, `.sqlite`, `.sqlite3` or `.db` under `Library/Application Support` and
  `Documents`, pulled with their `-wal`/`-shm` into `~/.cache/ios-studio/appdata/<bundle id>/<key>/`. The copy
  is checkpointed (WAL folded in) and then opened only with `mode=ro&immutable=1`. It's pulled again only when
  a file's size or mtime changed (`cached: true` otherwise). A failed pull leaves no temp folder. Copies of
  stores the app no longer has are deleted, and only the 5 most recently used apps keep a cache. Stores over
  1 GB are `too-big`.
- `appdata.rows` reads the copy that `appdata.stores` made, and pulls just that store when there's none
  (`no-store` when it's gone from the phone).
- `appdata.reset` is a dry run unless `confirm`. `wipe` deletes everything inside `Documents`, `Library` and
  `tmp`, then (with `refresh`, the default) installs the last build over the app so cfprefsd drops the old
  settings too. It keeps the folders iOS expects (`Documents`, `Library`, `Library/Preferences`, `Library/Caches`,
  `Library/Application Support`, `tmp`); entries the phone denies are skipped and listed in `failed`. `items`
  lists the 200 biggest. `reinstall` uninstalls the app (iOS deletes the whole container) and installs
  `artifact`, or else the newest signed `.ipa` built for this bundle id (build history, then renewals, then
  the projects' `xtool/<product>.ipa`). With none it's `no-build` (fix → Projects, `action: "build"`). A
  reinstall can take a minute over Wi-Fi and sends `installProgress` events like `app.install`.
- Other errors: `bad-args`, `bad-value`, `bad-type`, `bad-plist`, `too-big`, plus the AFC errors of
  `container.*` (`not-found`, `denied`, `no-space`).

### Hot reload (`hotreload.*`), used by the `hotreload` helper group's session

Sends a signed patch to the hot reload runtime inside a running DEBUG build (templates/hot-reload/) and reads
its answer. Your own development builds only (house_arrest VendContainer, on the cached connection per app of
`container.*`, retried once on a fresh one when it went stale); everything is in the app's
`Library/Caches/HotReload/`. Implementation: `helper/iosstudio/device/features/hotreload/real.py` (demo twin
`demo.py`, shared parsing in `core.py`).

| cmd | args | reply data |
|---|---|---|
| `hotreload.push` | `{bundleId, src (a patch in the helper's store, below), seq (≥ 1), key? (the project key the patch's folder must have), waitMs?: 5000 (0 to 15000), udid?}` | `{seq, bytes, pushMs, acked, ack?: Ack, ackMs?}`; `acked: false` (no `ack`) = no answer within `waitMs` (the app isn't running, or the build has no runtime) |
| `hotreload.clean` | `{bundleId, udid?}` | `{removed}`: deletes `patch-*` and `ack-*` (also half-written `.part`/`.tmp`), never `runtime.json` |
| `hotreload.runtime` | `{bundleId, udid?}` | `{present, runtime?: {version, pid, started}}` from `runtime.json`, which the runtime writes at each launch (`started` in Unix seconds tells which launch) |

```json
{"seq": 7, "ok": true, "ms": 3.1, "swapped": 4, "kept": 12, "vtable": 0, "reverted": 0, "error": null, "generation": 7}
```

- `push` writes `patch-<seq>.dylib.part`, renames it to `patch-<seq>.dylib` (the runtime only loads whole
  names; patches are cumulative, so it loads only the newest), then reads `ack-<seq>.json` every 50 ms until
  it's there or `waitMs` has passed. Ack (above): `ok: false` with `error` (the `dlerror()` text, or the runtime's
  own reason: a grown async context, too many reloads) when the app couldn't load the patch; an ack that can't be read (not JSON, over 64 KB) is `ok: false` too. Pushes to one
  app run one at a time. The file is streamed in 1 MiB AFC chunks, never read whole. Patches over 64 MB are
  `too-big`.
- `src` must be an absolute path with no symlink in it (the helper sends the `realpath`) shaped exactly
  `…/hot-reload/<key>/patches/patch-<n>.dylib` (`<key>`: 12 hex digits, the request's `key` when given), and be a
  regular file owned by the daemon's user in a `patches` folder owned by it. The daemon doesn't look for the store
  in its own cache folder, so a daemon started with another `XDG_CACHE_HOME` than the helper still takes the
  helper's patches. The file is opened with `O_NOFOLLOW | O_CLOEXEC` and the open file must be the one checked
  (same device and inode), so it can't be swapped in between. Anything else is `bad-args`, in real and demo mode.
- The runtime deletes every patch and ack at launch and keeps the newest 3 after each load, so nothing on the
  phone needs pruning; `clean` runs at the start of a session.
- Errors: `not-installed` (fix → Projects, `action: "build"`), `not-dev-app` (an App Store app), `bad-args`
  (also a `src` outside a patch store, through a symlink, someone else's, or swapped after the check), `not-found`
  (`src` is gone), `too-big`, plus the AFC errors of
  `container.*` (`denied`, `no-space`).
- Demo: every development app has the runtime; a push answers after about 300 ms with `ok: true, swapped: 3`.

### Debugging (`debug.*`), used by iPhone › Debug and the `debug` helper group

LLDB on the user's own (development-signed) apps. The daemon only provides the plumbing: it
forwards the phone's debugserver (`com.apple.internal.dt.remote.debugproxy`) to a loopback port
through its own tunnel (`Session.port_forward`, no second tunnel) and finds or launches the app's
process over the shared DVT connection (`ProcessControl`). `bin/iosstudio-helper debug ...`
(`helper/iosstudio/features/debugger.py`) runs lldb against that port.

| cmd | args | reply data |
|---|---|---|
| `debug.start` | `{bundleId, launch?: "auto" \| "attach" \| "suspended" \| "none", args?: [str], env?: {}, udid?}` | `{bundleId, port, host, pid, launched, remotePath, executable, ios, build, sysroot, symbolsReady, symbolsState, symbolsUpdate}` |
| `debug.stop` | `{bundleId, kill?: bool, pid?}` | `{bundleId, stopped, sharedWith, killed}` |
| `debug.symbols` | `{action?: "status" \| "download" \| "unpack" \| "cancel" \| "remove", force?: bool, keepDownload?: bool, udid?}` | Symbols status (below); `download` and `unpack` add `{started: true}`, `download` also `total` |

`launch`: `attach` needs the app running (else `not-running`). `suspended` launches it paused,
killing a running copy, so startup code can be debugged. `auto` (default) attaches when it runs
and launches it suspended otherwise. `none` opens only the forward (pid `null`), for diagnostics.
The forward opens before the launch, so lldb can attach before iOS's launch watchdog fires.

The forward is a resource `debug:<bundleId>` (scope `tunnel`). Each client holds it once; it
closes on `debug.stop`, when the client disconnects, when the tunnel drops or the device changes,
at shutdown, and an hour after the last `debug.start`. While one client holds it, another client's
`debug.start` for that app answers `busy`. `debug.stop {kill: true, pid}` also kills the process,
for a suspended launch that never got attached.

`remotePath` is the executable's path on the phone (lldb needs it to match the local binary to the
installed one). `sysroot` is `~/.cache/ios-studio/DeviceSupport/<ios> (<build>)`, the directory lldb
gets as `platform select remote-ios --sysroot`; `symbolsReady` says whether its `Symbols/` is usable, and
`symbolsState`/`symbolsUpdate` are the status fields below (the helper warns that attaching is slow
when `symbolsUpdate.needed`).

Errors besides the common ones: `not-found` (not installed), `not-debuggable` (App Store or system
app), `not-running`, `busy`, `no-space`, `needs-ipsw` (fix → Setup step `ipsw`), `no-download`
(`unpack` with no whole download kept).

Symbols status:

```json
{"ios": "27.2", "build": "24B115", "dir": "<home>/.cache/ios-studio/DeviceSupport/27.2 (24B115)",
 "sysroot": "…same…", "state": "outdated", "ready": true,
 "update": {"needed": true, "action": "download",
            "reason": "These symbols were unpacked by an older version of iOS Studio and miss system libraries, …"},
 "libs": 80, "format": 1, "currentFormat": 2, "sizeOnDisk": 168505004,
 "downloadKept": 0, "canUnpack": false, "keepDownload": false, "downloading": false,
 "estimatedBytes": 7300000000, "estimated": false, "freeBytes": 120000000000, "ipsw": true,
 "progress": {"phase": "downloading", "fraction": 0.42, "received": 3066000000, "total": 7300000000}}
```

`state` is one of:

| state | meaning | `ready` |
|---|---|---|
| `missing` | no set for this iOS build | false |
| `downloading`, `extracting` | a download or unpack is running (`progress`) | as before it started |
| `ready` | a set of the current format with every library it lists | true |
| `outdated` | a set from an older format (the plain-text marker of the first version is format 1) | true |
| `incomplete` | a set of the current format with libraries missing (`missing`: their paths) | true while libswiftCore is there |
| `failed` | the last run failed and there's no set (`error`) | false |

An `outdated` or `incomplete` set still works, so `ready` stays true, but `update.needed` is true
and `update.reason` says why in plain words. When the last run failed but an older set is still
there, `state` stays `outdated` or `incomplete` and `error` holds the failure. `update.action` is
`unpack` when a whole download is kept (`canUnpack`), else `download`. `libs` counts the unpacked
libraries, `sizeOnDisk` is the size of `Symbols/`, `downloadKept` the size of `dsc/`.

What gets unpacked (`SYSTEM_LIBS` in `helper/iosstudio/device/features/debug/real.py`, format 2): every dylib under
`/usr/lib/swift/`, plus `/usr/lib/libobjc.A.dylib`, `/usr/lib/system/libdispatch.dylib`,
`libsystem_pthread`, `libsystem_kernel`, `libsystem_platform`, `libsystem_c` and `libdyld` (all
`/usr/lib/system/*.dylib`), `/usr/lib/libc++.1.dylib` and `/usr/lib/libc++abi.dylib`. libdispatch
matters most: while attaching, debugserver asks lldb for `dispatch_queue_offsets` once per loaded
image (about a thousand `qSymbol` round trips), and without libdispatch in the sysroot lldb can't
answer, so attaching takes minutes over Wi-Fi. Changing the list means bumping `FORMAT`, which
turns existing sets `outdated`.

Actions:

- `download` lists the phone's dyld shared cache (`com.apple.dt.remoteFetchSymbols`), checks that
  the download plus 1 GB fits on the disk (`no-space` otherwise), and returns at once. It runs in
  the background with `debugSymbols` events: `downloading` (bytes, rate, ETA), `extracting`
  (`ipsw dyld extract`, four at a time, `done` of `count`), then `done`, `failed` or `cancelled`.
  The download goes to `dsc/` (files already there at full size are kept, so an interrupted
  download resumes) and is marked whole with `dsc/.ios-studio-downloaded`. The libraries are
  unpacked into `Symbols.new/`, marked with `Symbols.new/.ios-studio-complete` (JSON `{format,
  libs, failed, ios, build, created}`), and only then swapped in place of `Symbols/`, so an older
  set keeps working until the new one is ready. On a set that is already `ready`, `download` does
  nothing unless `force` is set.
- `unpack` runs the extraction again from a kept, whole `dsc/` without downloading (`no-download`
  when there isn't one). It needs 1 GB free.
- `cancel` stops either. A cancelled download deletes its partial `dsc/`; a cancelled unpack keeps
  the whole download. A failed run keeps `dsc/` (a partial one resumes, a whole one can be
  unpacked again) and never touches the existing set.
- `remove` deletes `Symbols/` and `dsc/` for this iOS build (`busy` while a run is going).
- `keepDownload` (with any action) is stored in `~/.local/state/ios-studio/debug-symbols.json`.
  When it's off, a finished run deletes `dsc/`; turning it off while the set is `ready` deletes a
  kept `dsc/` at once.

A run is a resource (`debug.symbols`, scope `tunnel` for a download, `session` for an unpack) held
by the client that started it, so it stops when that client disconnects or the tunnel drops.
`estimatedBytes` is a 7 GB guess until the phone has been asked once (`estimated: false`
afterwards). The demo daemon keeps a made-up set whose starting state follows the scenario (`ready`,
`expiring` → `outdated`, `fresh` → `missing`, or `IOSSTUDIO_DEMO_SYMBOLS`), and
`debug.symbols {action: "demo", state}` switches it to `missing`, `outdated`, `incomplete`,
`failed`, `ready` or `kept` (ready, with the download kept).

#### The helper side (`iosstudio-helper debug ...`)

| action | what it does |
|---|---|
| `debug check` | one-shot: `{ready, lldb, lldbVersion, python, swiftExpressions, expressionsNote, shadowLldb}`, or `{ready: false, error}`. lldb is `<toolchain>/usr/bin/lldb` (the Swift toolchain Setup installs); it links `libpython3.12`, so without Setup's "Debugger support" step (`python312`) the error's fix opens that step. It also builds the shadow lldb the first time (`helper/iosstudio/features/lldb_shadow.py`), so a session start only checks its stamp: `shadowLldb` is its `usr/bin/lldb`, `swiftExpressions` false (and `expressionsNote` the plain reason, e.g. no iOS SDK) when it couldn't be built |
| `debug sources --bundle-id B` | one-shot: `{project, files: [{path, rel, name, lines}], localBuild}` for the project whose bundle id `B` is (`XTL-<TEAM>.<id>` matches `<id>`) |
| `debug backtrace --bundle-id B` | stream: `debug.start` (attach), attach, read every thread, detach, `debug.stop`. `done.data` = `{threads, crashedThread, selectedThread, pid, localBuild, symbolsReady, ended}` |
| `debug session --bundle-id B [--launch auto\|attach\|suspended] [--breakpoints '<json>'] [--commands '<json>'] [--stop-at-attach]` | stream: an interactive session |
| `debug editor-config`, `debug editor`, `debug editor-status` | Debug in editor ([docs/features/editor-debugging.md](features/editor-debugging.md)): the editors run the shadow's lldb-dap through a stable launcher, `~/.cache/ios-studio/lldb-ios/lldb-dap`; `debug editor` emits the same `lldb-plain` notice and has `swiftExpressions` on `ready` |

The stream emits `step`, `notice` and `done` like other helper streams, plus `started {port, pid,
launched, ..., swiftExpressions}`, `console {text}` (lldb's own output), `attached`, `breakpoints {items: [{id, spec,
locations, resolved, hits}]}`, `running`, `stopped {stopId, reason, description, thread: {index,
frames}, threads, breakpoint?, localsPending, locals?: {frame, function, variables, more, partial, elapsedMs},
localsError?}`, `variables`, `evaluated`, `backtrace`, `ack {cmd, ok, code?, message?}` and `exited`. A frame
is `{index, function, module, pc, offset?, file?, line?, column?, inApp}`; a variable is `{name, type, value?,
error?, childCount, children?, unread?}` (one level deep, 20 children at most). `reason` is `breakpoint`, `step`,
`exception`, `signal`, `paused` or `watchpoint`.

A stop never waits for its locals. `stopped` goes out with the frames as soon as the process stops; when the
locals are read within half a second they ride along in `locals` (`localsPending: false`), otherwise
`localsPending` is true and they follow as `variables {stopId, frame, function, variables, more, partial,
elapsedMs}` with the stop's `stopId` and no `requestId` (or `variables {stopId, error}` when reading failed).
Over Wi-Fi without the iPhone's debug symbols lldb reads the Swift runtime's metadata from phone memory, which took
minutes for four locals in a CrashLab session; a stop's locals get 20 seconds, then the rest are listed by name and
type with `unread: true` (`partial: true`), and `frame_variables` reads them again (40 seconds). A session without
symbols says so once, at the start, in its `no-symbols` notice (below); the driver adds no notice of its own. Reads (`frame_variables`, `select_frame`, `evaluate`,
`backtrace`) run one at a time on a worker thread in the driver, so the session keeps answering `detach`, `pause`,
`status` (`reading` says whether a read runs) and signals meanwhile; a `frame_variables` for the frame whose locals
are still being read is answered with them. `continue` and the steps cancel what is being read (queued requests get
`ack {ok: false, code: "cancelled"}`); if lldb doesn't let go within 5 seconds the command is refused with
`code: "busy"`. lldb reads phone memory in 16 KB lines (`target.process.memory-cache-line-size 16384`, the iPhone's
page size; lldb's default 512 bytes cost one ~50 ms round trip each over Wi-Fi). A line is never more than the
target's page size: lldb reads a line as a whole, and one reaching into an unmapped page fails even for its mapped
bytes, so other platforms (the tests' local lldb-server) get 4 KB lines.

A session without the shadow lldb emits `notice {id: "lldb-plain"}` (Swift expressions may not work, with the
reason) before `started`, whose `swiftExpressions` is then false. `evaluated {requestId, expr, ok, result, code?,
message?, fix?}`: `result` is a variable; for `po` it also has `description` (the object's description, up to 2000
characters). When the expression failed for a reason other than the Swift, `code` and a plain `message` (and `fix`
when there is one) say why: `swift-modules` (lldb couldn't load the iOS Swift modules: SwiftShims, HostInfoError
alone, a corrupted precompiled module), `stale-build` ("type for self cannot be reconstructed", "Couldn't realize
Swift AST type", a missing `.pcm`: the app's build lost its precompiled module files; fix: Run the app,
`{page: "projects", action: "run", path}`) and `frame-no-swift` ("no JIT compiled function": main or a system
frame). lldb's HostInfoError lines are dropped from `result.error` around a real error.

Notices with a `fix` carry it as `{label, page, ...}`, like errors. The iPhone's debug symbols get one notice
per session, at the start (`debug.start`'s `symbolsReady` and `symbolsUpdate`): `no-symbols` (info: what's
affected, system frames with library names only, some Swift values reading wrong, slow variables over Wi-Fi) or
`symbols-update` (warn: attaching can take minutes until they're updated), with the fix
`{label: "Download symbols" | "Update symbols", page: "device", tab: "debug", action: "symbols"}`; the iPhone page
runs `action` on its Debug tab, which downloads, updates or unpacks them (asking first). `debug editor` sends the
same notice. Then `stale-modules` ("Swift expressions need a fresh build: Run the app again (it rebuilds
what's missing).", fix: Run the app). `stale-modules` comes once per session: at the start when the project's
`.build/out/SDKExplicitPrecompiledModules` has lost its `.pcm` files (a stat check,
`helper/iosstudio/features/projects/modules.py`), or when lldb reports missing ones, which is also noted in
`~/.cache/ios-studio/missing-modules.json` so the next build recompiles. The compiler prunes that folder, and a
build that has nothing to recompile doesn't bring the files back; so before building, the project build removes the
project's own object files when the folder has no `.pcm` left or a session noted missing ones, and the build
recompiles them and regenerates the files (it logs a line saying so).

lldb's repetitive console lines are summarized: the first "Error while searching for Xcode SDK: HostInfoError" (the
Swift plugin looking for Xcode on Linux, hundreds per session) and the first missing-module warning each become
one plain line, later ones are counted, and a `console` line at the end says how many were hidden. Every other
line passes unchanged.

Commands go to the session's stdin as JSON lines: `{"cmd": "continue"}` and `next` (step over),
`step` (step in), `finish` (step out), `pause`, `detach`, `kill`, `frame_variables {frame?, depth?}`,
`select_frame {frame}`, `evaluate {expr}` (Swift, or lldb's `p x`, `po x`, `expression [-O] [--] x`), `backtrace`, `breakpoint_add {spec}`,
`breakpoint_delete {id}`, `status`. An optional `requestId` comes back on the answer.
`{"cancel": true}`, SIGTERM and the end of stdin all detach. A breakpoint `spec` is `File.swift:42`
or a function name. Whatever ends the session, the app is detached (or killed with `kill`) before
the helper releases the forward. The helper never hangs on the driver: it runs in its own process group, and one that
hasn't ended 10 seconds after being asked to detach gets SIGTERM, then 3 seconds later the whole group gets SIGKILL
(a console line says so); the helper then releases the forward with `debug.stop` (`kill: true` for a launch that
wasn't detached cleanly) and ends.

lldb runs through its Python API (`helper/iosstudio/features/lldb_driver.py` under `/usr/bin/python3.12` with the path
from `lldb -P`, mirrored into the shadow lldb when there is one, so Swift expressions work), using the steps
omarchy-ios-kit uses for a userspace tunnel: `target.memory-module-load-level minimal`,
`target.process.memory-cache-line-size` (the target's page size: 16384 on an iPhone, 4096 elsewhere),
`settings set target.sdk-path "<iPhoneOS.sdk>"` (with the shadow lldb only, before the target exists),
`platform select remote-ios --sysroot <DeviceSupport>`, a
target for the local `xtool/<App>.app/<exe>` with its platform path set to `remotePath`, an
asynchronous `process connect connect://127.0.0.1:<port>` (a synchronous one waits forever), then
`process attach --pid <pid>`. With no local build it attaches with only system symbols and says so.

#### Checking the forward without attaching

`debug.start {launch: "none"}` touches no process. A debugserver answers a gdb-remote packet on
the port, for example `$qHostInfo#9b` gets `+$cputype:…;ostype:ios;…#xx`. Then `debug.stop`.

## One-shot mode

```
bin/iosstudio-deviced --once <cmd> '<json args>'
```

When a daemon is live, the request goes through it (no second tunnel; `args.udid`, if given, must
be the active device) and the reply is printed in the same format. Otherwise it runs standalone: it opens the tunnel to `args.udid` (or the default device: settings `defaultDevice`, last used, first
USB, first Wi-Fi pair record), runs one command, prints **one** JSON object
`{"ok": true, "data": …}` / `{"ok": false, "error": {…}}` on stdout and exits (0 ok, 1 error).
Events and diagnostics go to stderr only. Any command works, e.g.
`--once app.install '{"path": "/…/App.ipa"}'` (background renewals: helper/iosstudio/features/projects/renew.py
`renew-due`), `--once device.info '{}'`. The tunnel wait is 25 s, so an unreachable phone answers
`unreachable` in ~25–35 s. Standalone, the real daemon needs an iPhone for every command (no paired
one around: `no-device`); the demo daemon answers any command. Bad JSON arguments answer `bad-args`.

## Inside the daemon (`helper/iosstudio/device/`)

| file | role |
|---|---|
| `protocol.py` | wire format: framing, message builders, `DeviceError`, `error_json` |
| `backend.py` | `Backend`: the contract the broker calls (`welcome`, `dispatch`, `error_json`, `syslog_*`, `client_gone`, `busy`, `shutdown`) with the shared parts: dispatch (`async def` handlers awaited, plain ones run in a worker thread), feature registry, hooks, `TaskSet` of background tasks cancelled at shutdown, `settle(cmd)` (the real daemon waits for its first discovery pass there), `handle()` for `--once` |
| `kit.py` | `FeatureRegistry` + `load_features()`, `Resources` (per-client holds), `CursorRing` |
| `broker.py` | the socket server: clients, subscriptions, the shared syslog stream, per-client resources, idle exit, the stdio bridge |
| `client.py` | the stdlib client (`DeviceClient`), runtime-dir rules; also loaded by file path by the MCP server |
| `link.py`, `models.py`, `network.py` | pymobiledevice3 names and tunnels, marketing names, network conditions/pcap helpers |
| `real/daemon.py` | the real iPhone: `Daemon(Backend)` (discovery, `Session`, core commands, classify errors and drop a dead tunnel), `BrokenBackend(Backend)` (pymobiledevice3 unusable or another daemon owns the phone: `daemon.ping` answers, everything else returns the one error) |
| `real/ddi_download.py` | the developer image's download into pymobiledevice3's cache |
| `real/core.py` | what real feature modules share: `emit`, `err`, `classify`, `reclassify`, cache paths, `PortForward` |
| `demo/daemon.py` | `DemoBackend(Backend)`: the made-up iPhone, same commands (a test checks real and demo register the same set; demo adds `demo.transport`) |
| `demo/core.py` | the made-up iPhone's shared state (apps, pids, `event()`) for demo feature modules |
| `features/<name>/` | one folder per feature: `real.py` (loaded by the real daemon) and `demo.py` (loaded by the demo daemon), each with `register(reg)`, plus shared logic either side imports (`core.py` in console, crashes, files, metrics; `apps/index.py` the app list cache, `apps/lookup.py`, `apps/install.py`) |

Real features reach the phone only through the `Session`: `async with s.open_service(Cls, fail=err(...))`
opens a service on the current tunnel with a bounded open (30 s; a hang reads as a dropped link) and
close (5 s). `fail` replaces an unexplained open failure with the feature's own error; connection,
lock and trust problems keep their codes so the daemon can react (drop the tunnel, show Trust).

## State file for other parts of the app

Whenever the device's info or connection changes, the daemon writes (atomically)
`~/.local/state/ios-studio/device.json`:

```json
{"udid": "…", "name": "My iPhone", "model": "iPhone 17 Pro", "productType": "iPhone18,1",
 "iosVersion": "27.2", "build": "24B115", "developerMode": true, "ddiMounted": true,
 "connection": "connected", "transport": "wifi", "wifiPaired": true, "usbPaired": true,
 "battery": 36, "updatedAt": 1793536047.07}
```

Unknown values are `null`; values from an earlier connection of the same device are kept.
`connection` is the last connection state the daemon saw (stale once the daemon has exited; check
`updatedAt`).
