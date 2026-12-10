import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import "../core"
import "../lib/Model.js" as Model

// Projects and builds (projects slice). Owns the one build stream, so a build keeps running
// while the user moves between pages; the Projects page only renders this state.
//
// Public surface:
//   status, summary, error, refresh()
//   items: [Project]             (helper `projects list` objects)
//   convertible, templates, history, recent (top 4 projects, for Home)
//   build: {active, kind, path, name, steps[], fraction, detail, eta, result, started}
//   diagnostics: ListModel of {n} rows, errors first (within a severity, pre-build config checks
//     before the build's own output); diagnostic(n) is the object · errorCount, warningCount,
//     configCount (the warnings among them from the pre-build project check)
//   building (bool), canRun (an iPhone is connected)
//   run(p) · buildIpa(p) · compile(p) · renew(p) · reinstall(p) · cancel()
//   create(opts, onDone, onFail) · addFolder(path, …) · remove(p) · openInEditor(p, file, line, col)
//   reveal(p) · setAutoRenew(p, on) · convert(path)
//   checks: { path: {state: "loading"|"ready"|"error", result, error, at} } · checkFor(p)
//   check(p) (now) · checkSoon(p) (queued, skipped when fresh) · checkAll()   (`projects check`)
//   run presets (`projects presets`, helper/iosstudio/features/run_presets.py): selectedPreset(p) · presetsOf(p)
//     loadPresets(p, onDone, onFail) · savePreset(p, preset, renameFrom, onDone, onFail)
//     deletePreset(p, name, onDone, onFail) (asks first) · selectPreset(p, name|"", onDone, onFail)
//     Run passes the selected one (--preset); build.preset is its name, for the run step and toast.
//   editor setup (`editor status|setup`, helper/iosstudio/features/editor_setup/), machine-wide: editorInfo, editorInfoError,
//     editorInfoLoading (editorInfoResource), loadEditors(), editorSetup("vscode"|"zed"|"neovim", confirm, onDone, onFail)
//     (dry run unless confirm). Per project: editors: { path: {state, result: {bsp, ready, hint}, error, at} }
//     editorFor(p) · editorStatus(p, …) (now) · editorStatusSoon(p) (queued, skipped when fresh)
//   watch mode (app.watch, WatchService): showWatchBuild({path, name, ok, errors, warnings, duration, logFile,
//     buildId, diagnostics, errorMessage, errorCode}) shows a finished compile-on-save build in the build panel (build.watch = true) and
//     its Problems; skipped while a manual build runs (that one owns the panel). Emits watchBuildShown(ok).
//   format and lint (`format`, `format-lint`, helper/iosstudio/features/format.py): formatPreview(p, onDone, onFail) (dry run: a bounded
//     unified diff) · formatApply(p, onDone, onFail) (writes the files, toasts, lints again when that project has a
//     lint result) · lints: { path: {state, result, error, at} } · lintFor(p) · lint(p, onDone, onFail) (now) ·
//     lintLastSoon(p) (the saved result, `format-lint --last`, once per path) · lintFocus: a project whose style
//     warnings the build panel shows instead of the last build ("" = the build's own project); showLint(p) sets it.
//     Style warnings never count as build problems (errorCount/warningCount leave them out).
//   Swift packages (`packages`, helper/iosstudio/features/packages/): packagesList(p, onDone, onFail) · packagesRemove(p, id, confirm,
//     onDone, onFail) (dry run unless confirm) · packagesAddProduct(p, id, products, target, onDone, onFail) ·
//     packagesChanged(p) (re-checks the card and the editor status after Package.swift changed). add, update and
//     resolve stream; ProjectPackagesSheet runs them.
//   app icon (`projects icon`, `projects pick-file`): pickImage(onDone(path|"")) · previewIcon(p, {image, background,
//     fit}, onDone, onFail) (dry run: a preview PNG in the cache) · setIcon(p, opts, onDone, onFail) (writes it, toasts,
//     refreshes the list and re-checks the card). ProjectIconSheet runs them.
//   unit tests (app.tests, TestService): showTestRun({path, name, ok, code, message, counts, duration, diagnostics, log,
//     logFile, filter}) shows a finished `test run` in the build panel (build.kind "test"): its failing tests and compile
//     errors in Problems, its log tail in Log; skipped while a build runs. Emits testRunShown(ok). runAgain() on it
//     runs the tests again.
//   signals: buildLog(string text, string level) · buildStarted() · buildFinished(bool ok) · diagnosticAdded(d)
Item {
  id: root
  required property var app

  // `projects list` (its projects, convertible packages, folders). status: "unknown" | "loading" | "ready" |
  // "needs-setup" (no xtool) | "error" (failed with no list). A failed reload keeps the list; `error` says why.
  property Resource listResource: Resource {
    initial: ({})
    // Preset answers newer than this list win over it (see _presetState), so note when it was asked.
    fetch: function(done, fail) {
      var asked = Date.now()
      root.app.cli.call(["projects", "list"], "", function(d) { root._dropPresetStateBefore(asked); done(d) }, fail, { timeout: 30000 })
    }
    onSucceeded: root._listSettled()
    onFailed: root._listSettled()
  }
  readonly property string status: {
    var st = listResource.status
    if (st === "idle") return "unknown"
    if (st === "ready") return listResource.data.xtool === false ? "needs-setup" : "ready"
    return st
  }
  readonly property var error: listResource.error
  readonly property bool loadedOnce: listResource.loaded
  property var summary: ({ title: "Projects", detail: "Looking for your apps…", level: "info", badge: "" })

  readonly property var items: listResource.data.projects || []
  readonly property var convertible: listResource.data.convertible || []
  readonly property var missing: listResource.data.missing || []
  readonly property var roots: listResource.data.roots || []                 // folders scanned for projects (Settings, or the detected defaults)
  readonly property var defaultRoots: listResource.data.defaultRoots || []   // detected defaults: ~/Developer, ~/Projects, ~/Code, … that exist
  // where "New app" creates projects (~/Developer unless Settings says otherwise)
  readonly property string defaultDir: listResource.data.defaultDir || templatesResource.data.defaultDir || ""
  readonly property var recent: items.slice(0, 4)

  // `projects templates`: the New app sheet's templates (asked once, until it answers).
  property Resource templatesResource: Resource {
    initial: ({})
    fetch: root.app.cli.fetcher(["projects", "templates"])
  }
  readonly property var templates: templatesResource.data.templates || []
  readonly property string bundlePrefix: templatesResource.data.bundlePrefix || "com.example"

  property Resource historyResource: Resource {
    initial: ({})
    fetch: root.app.cli.fetcher(["build", "history", "--limit", "40"])
    onSucceeded: root._updateSummary()
  }
  readonly property var history: historyResource.data.builds || []

  property Resource autorenewResource: Resource { fetch: root.app.cli.fetcher(["projects", "autorenew", "--status"]) }
  readonly property var autorenew: autorenewResource.data

  // ------------------------------------------------------------ build state
  property var build: ({ active: false })
  readonly property bool building: build.active === true
  property var logBuffer: []           // last lines of the current/last build, for a page that loads late
  property var pendingPrompt: null
  readonly property string deviceUdid: {
    var d = app.device ? app.device.current : null
    if (d && d.udid) return d.udid
    return app.setting("defaultDevice", "") || ""
  }
  // Run, reinstall and renew install on the phone: without a connection they'd build for
  // minutes and then fail. (Build and .ipa need no phone.)
  readonly property bool canRun: !!(app.device && app.device.connected && app.device.current && app.device.current.udid)

  // Diagnostics of the current/last build. The objects live in _diags (they never change once
  // added); the ListModel holds their index, errors before warnings before notes, so a new one
  // is one insert instead of a re-sorted copy of the whole list.
  ListModel { id: diagModel }
  readonly property alias diagnostics: diagModel
  property var _diags: []
  // Buckets: severity rank × (config check first, then the build's own output).
  property var _rankCounts: [0, 0, 0, 0, 0, 0, 0, 0]
  property int errorCount: 0
  property int warningCount: 0
  property int configCount: 0
  readonly property var _severityRank: ({ error: 0, warning: 1, note: 2 })
  function diagnostic(n) { return root._diags[n] || null }
  function diagnosticList() { return root._diags.slice() }

  signal buildLog(string text, string level)
  signal buildStarted()
  signal buildFinished(bool ok)
  signal diagnosticAdded(var d)
  signal watchBuildShown(bool ok)
  signal testRunShown(bool ok)

  // A refresh while a list load runs gets one more load after it (Resource.load(true) queues it).
  function refresh() {
    listResource.load(true)
    loadHistory()
    loadAutoRenew()
    if (!templatesResource.loaded) templatesResource.load()
  }
  function _listSettled() { root._updateSummary() }

  function loadHistory() { historyResource.load(true) }
  function loadAutoRenew() { autorenewResource.load(true) }

  function _path(p) { return p && p.path ? p.path : (p || "") }

  function projectByPath(path) {
    for (var i = 0; i < root.items.length; i++) if (root.items[i].path === path) return root.items[i]
    return null
  }

  // ------------------------------------------------------------ summary (Home, sidebar)
  function _updateSummary() {
    var b = root.build
    if (b.active) {
      var pct = b.fraction > 0 ? " · " + Math.round(b.fraction * 100) + "%" : ""
      root.summary = { title: "Building " + b.name, detail: (b.detail || stepTitle(b.current) || "Working…") + pct, level: "info", badge: "…" }
      return
    }
    if (root.status === "error") { root.summary = { title: "Projects", detail: Model.errorMessage(root.error), level: "error", badge: "!" }; return }
    if (root.status === "needs-setup") { root.summary = { title: "Projects", detail: "Install xtool to build apps", level: "warn", badge: "" }; return }
    var expiring = 0
    for (var i = 0; i < root.items.length; i++) {
      var s = root.items[i].signing
      if (s && s.daysLeft !== null && s.daysLeft !== undefined && s.daysLeft < 2) expiring++
    }
    var last = root.history.length ? root.history[0] : null
    if (expiring > 0) {
      root.summary = { title: "Projects", detail: Model.plural(expiring, "app") + " need re-signing soon", level: "warn", badge: String(expiring) }
    } else if (last && last.result === "failed") {
      root.summary = { title: "Last build failed", detail: last.name + " · " + Model.relativeTime(last.time), level: "error", badge: "!" }
    } else if (last) {
      root.summary = { title: "Projects", detail: "Last build " + (last.result === "ok" ? "succeeded" : last.result) + " · " + Model.relativeTime(last.time), level: last.result === "ok" ? "ok" : "info", badge: "" }
    } else {
      root.summary = { title: "Projects", detail: root.items.length ? Model.plural(root.items.length, "app") : "No apps yet", level: "info", badge: "" }
    }
  }

  readonly property var _stepTitles: ({ resolve: "Resolving packages", compile: "Compiling", link: "Linking", sign: "Signing",
                                        "package": "Packaging", install: "Installing", launch: "Launching" })
  function stepTitle(id) { return root._stepTitles[id] || "" }

  // ------------------------------------------------------------ build actions
  function run(p) { _start(p, "run") }
  function buildIpa(p) { _start(p, "ipa") }
  function compile(p) { _start(p, "compile") }
  function renew(p) { _start(p, "renew") }
  function reinstall(p) { _start(p, "install") }
  function runAgain() {
    if (!root.build.path) return
    var p = projectByPath(root.build.path) || { path: root.build.path, name: root.build.name }
    if (root.build.kind === "test") { if (app.tests) app.tests.start(p, root.build.filter || ""); return }
    _start(p, root.build.kind)
  }

  function _needsDevice(kind) { return kind === "run" || kind === "renew" || kind === "install" }

  function _start(p, kind) {
    if (!p || !p.path) return
    if (root.building) { app.toast("Another build is running. Wait for it or cancel it first.", "warn"); return }
    // Watch mode is compiling this project right now: its build holds the project's lock.
    var w = app.watch ? app.watch.forProject(p) : null
    if (w && w.state === "compiling") { app.toast("Watch mode is compiling " + (p.name || "this project") + " right now. Try again in a few seconds.", "warn"); return }
    if (_needsDevice(kind) && !root.canRun) {
      app.toast("Connect your iPhone first.", "warn")
      app.nav("device")
      return
    }
    var argv
    if (kind === "renew") argv = ["projects", "renew", "--path", p.path]
    else argv = ["build", kind, "--path", p.path]
    if (_needsDevice(kind)) argv.push("--udid", root.deviceUdid)
    var preset = kind === "run" ? root.selectedPreset(p) : ""
    if (preset) argv.push("--preset", preset)
    var cfg = app.setting("buildConfig", "debug")
    if (kind !== "install" && cfg === "release") argv.push("--config", "release")

    root.logBuffer = []
    root._cancelling = false
    root.lintFocus = ""
    _clearDiagnostics()
    root.build = {
      active: true, kind: kind, path: p.path, name: p.name || "", bundleId: p.bundleId || "",
      steps: [], current: "", fraction: 0, detail: "Starting…", eta: null,
      result: null, started: Date.now(), logFile: "", udid: _needsDevice(kind) ? root.deviceUdid : "",
      preset: preset
    }
    root.buildStarted()
    _updateSummary()
    stream.start(argv)
  }

  property bool _cancelling: false
  function cancel() {
    if (!root.building) return
    root._cancelling = true
    _closeRevoke()
    root.pendingPrompt = null
    stream.write({ cancel: true })
    cancelKill.restart()        // the helper kills the process group; force it if it doesn't exit
  }

  function answerPrompt(value) {
    if (!root.pendingPrompt) return
    stream.write({ prompt: root.pendingPrompt.id, value: value })
    root.pendingPrompt = null
  }

  Timer { id: cancelKill; interval: 3000; onTriggered: if (stream.running) stream.stop() }

  // Wi-Fi install progress from the device daemon (app.install → installProgress events).
  Connections {
    target: root.app.device
    ignoreUnknownSignals: true
    function onDaemonEvent(name, data) {
      if (name !== "installProgress" || !root.building || !data || data.path !== root.build.ipaPath) return
      var text = Model.installProgressText(data)   // the daemon's waiting message instead of "0%" while it lasts
      root._setStep("install", "running", text)
      root._patch({ detail: text })
    }
  }

  function _patch(fields) {
    var b = Object.assign({}, root.build)
    for (var k in fields) b[k] = fields[k]
    root.build = b
  }

  function _setStep(id, state, detail, extra) {
    var steps = root.build.steps ? root.build.steps.slice() : []
    var found = false
    for (var i = 0; i < steps.length; i++) {
      if (steps[i].id === id) {
        var s = Object.assign({}, steps[i]); s.state = state
        if (detail !== undefined && detail !== "") s.detail = detail
        if (state === "running" && !s.startedAt) s.startedAt = Date.now()
        if ((state === "done" || state === "failed") && s.startedAt) s.duration = (Date.now() - s.startedAt) / 1000
        steps[i] = s; found = true; break
      }
    }
    if (!found) steps.push(Object.assign({ id: id, title: stepTitle(id) || id, state: state, detail: detail || "" }, extra || {}))
    var patch = { steps: steps }
    if (state === "running") patch.current = id
    _patch(patch)
  }

  function _clearDiagnostics() {
    diagModel.clear()
    root._diags = []
    root._rankCounts = [0, 0, 0, 0, 0, 0, 0, 0]
    root.errorCount = 0
    root.warningCount = 0
    root.configCount = 0
  }

  function _addDiagnostic(d) {
    var rank = root._severityRank[d.severity]
    if (rank === undefined) rank = 3
    var bucket = rank * 2 + (d.check ? 0 : 1)
    var n = root._diags.length
    root._diags.push(d)
    var at = 0
    for (var r = 0; r <= bucket; r++) at += root._rankCounts[r]
    root._rankCounts[bucket]++
    diagModel.insert(at, { n: n })
    if (d.check && d.severity === "warning") root.configCount++
    if (d.severity === "error") root.errorCount++
    else if (d.severity === "warning") root.warningCount++
  }

  function _log(text, level) {
    var buf = root.logBuffer
    buf.push({ text: text, level: level || "" })
    if (buf.length > 4000) buf.splice(0, buf.length - 4000)
    root.buildLog(text, level || "")
  }

  Stream {
    id: stream
    program: [app.helperPath]
    onEvent: function(ev) {
      if (!root.building) return
      switch (ev.event) {
      case "build":
        root._patch({ logFile: ev.logFile || "", bundleId: ev.bundleId || root.build.bundleId, name: ev.project || root.build.name, estimate: ev.estimate })
        break
      case "step":
        root._setStep(ev.id, ev.state, ev.detail, { owner: ev.owner || "" })
        if (ev.state === "running" && ev.detail) root._patch({ detail: ev.detail })
        root._updateSummary()
        break
      case "progress":
        root._patch({ fraction: Math.max(root.build.fraction || 0, ev.fraction || 0), detail: ev.detail || root.build.detail, eta: ev.eta })
        root._updateSummary()
        break
      case "log":
        root._log(ev.text, ev.stream === "stderr" ? "" : "")
        break
      case "diagnostic":
        root._addDiagnostic(ev)
        root.diagnosticAdded(ev)
        break
      case "prompt":
        root.pendingPrompt = ev
        root._askRevoke(ev)
        break
      }
    }
    onFinished: function(ok, data, error) { root._helperDone(ok, data, error) }
    // Cancelled (stop() never reports `done`), or the helper ended without saying how: don't
    // leave the build "running" forever. Later, so a `done` or exit error from Stream goes first.
    onExited: function(code) {
      Qt.callLater(function() {
        if (!root.building || stream.running || stream.lastDone) return
        if (root._cancelling) root._helperDone(false, {}, { code: "cancelled", message: "Cancelled." })
        else root._helperDone(false, {}, { code: "exited", message: "The build stopped without reporting a result (exit code " + code + ")." })
      })
    }
  }

  // xtool wants to revoke the signing certificate. Destructive: Cancel ("Don't revoke") is the default.
  // The dialog closes by itself when the build ends first (cancelled, or the helper gave up).
  property var _revokeDialog: null
  function _askRevoke(ev) {
    app.notify("iOS Studio needs your decision", "Signing " + root.build.name + " needs a new certificate.", Model.Glyph.cert)
    _closeRevoke()
    root._revokeDialog = app.confirm({
      title: ev.title || "Replace your signing certificate?",
      message: ev.message,
      confirmText: "Revoke and continue",
      cancelText: "Don't revoke",
      destructive: true,
      glyph: Model.Glyph.cert,
      onConfirm: function() { root._revokeDialog = null; root.answerPrompt("yes") },
      onCancel: function() { root._revokeDialog = null; root.answerPrompt("no") }
    })
  }
  function _closeRevoke() {
    if (root._revokeDialog) app.closeConfirm(root._revokeDialog)
    root._revokeDialog = null
  }

  function _helperDone(ok, data, error) {
    cancelKill.stop()
    _closeRevoke()
    root.pendingPrompt = null
    if (!ok) { _finish(false, (error && error.build) || data || {}, error); return }
    // Wi-Fi: the helper built and signed the .ipa; the device daemon installs it.
    if (data.needsInstall) { _installViaDaemon(data); return }
    if (data.launch && data.launch.bundleId) { _launch(data); return }
    _finish(true, data, null)
  }

  function _daemonAvailable() { return app.device && typeof app.device.request === "function" }

  function _installViaDaemon(data) {
    _setStep("install", "running", "Sending the app to your iPhone over Wi-Fi")
    _patch({ detail: "Sending the app to your iPhone over Wi-Fi" })
    if (!_daemonAvailable()) {
      _setStep("install", "failed")
      _finish(false, data, { code: "no-daemon", message: "The iPhone service isn't running, so the app was built but not installed.", fix: { label: "Open iPhone", page: "device" } })
      return
    }
    _patch({ ipaPath: data.ipa })
    app.device.request("app.install", { path: data.ipa, udid: data.udid }, function(ok, res) {
      if (!root.building) return
      if (!ok) {
        _setStep("install", "failed")
        var err = res || {}
        if (err.code === "bad-args" && /Unknown command/.test(err.message || ""))   // an old daemon still running
          err = { code: "wifi-install-unavailable", message: "The iPhone service needs a restart to install over Wi-Fi. Reopen iOS Studio and press Run again.", fix: { label: "Open iPhone", page: "device" } }
        _finish(false, data, err)
        return
      }
      _setStep("install", "done")
      app.cli.call(["projects", "record-install", "--path", data.path, "--udid", data.udid, "--ipa", data.ipa, "--via", "wifi"], "", null, null)
      data.installed = true
      if (data.launch && data.launch.bundleId) _launch(data)
      else _finish(true, data, null)
    })
  }

  // "Opening the app on your iPhone · German" when a run preset is used.
  function _launchText(data) {
    var name = (data.launch && data.launch.preset) || root.build.preset || ""
    return "Opening the app on your iPhone" + (name ? " · " + name : "")
  }

  // Free teams install apps as XTL-<TEAM>.<bundleID>; find the real id on the phone first.
  function _launch(data) {
    var launchText = _launchText(data)
    if (data.launch.preset) _patch({ preset: data.launch.preset })
    _setStep("launch", "running", launchText)
    _patch({ detail: launchText })
    if (!_daemonAvailable()) {
      _setStep("launch", "done")
      _finish(true, Object.assign({}, data, { launchNote: "Installed. Open it on your iPhone." }), null)
      return
    }
    var want = data.launch.bundleId
    app.device.request("apps.list", { udid: data.udid, icons: false, sizes: false }, function(ok, reply) {
      var apps = reply && reply.apps ? reply.apps : reply
      var bid = want
      if (ok && apps && apps.length) {
        for (var i = 0; i < apps.length; i++) {
          var a = apps[i].bundleId || ""
          if (a === want || a.slice(-(want.length + 1)) === "." + want) { bid = a; break }
        }
      }
      // console: its print() output shows on Logs › Console (falls back to a plain launch if unavailable).
      // args/env come from the run preset, already resolved by the helper (language, region, UI test mode).
      var req = { bundleId: bid, udid: data.udid, console: true }
      var l = data.launch
      if (l.args && l.args.length) req.args = l.args
      if (l.env && Object.keys(l.env).length) req.env = l.env
      app.device.request("app.launch", req, function(ok2, res) {
        if (!root.building) return
        if (ok2) {
          _setStep("launch", "done")
          _finish(true, data, null)
        } else {
          _setStep("launch", "failed")
          // Installed fine; only the launch failed. Keep the build green, explain the launch.
          _finish(true, Object.assign({}, data, { launchError: res }), null)
        }
      })
    })
  }

  function _finish(ok, data, error) {
    var b = Object.assign({}, root.build)
    var steps = (b.steps || []).map(function(s) {
      if (s.state === "running") return Object.assign({}, s, { state: ok ? "done" : "failed" })
      if (!ok && s.state === "pending") return Object.assign({}, s, { state: "skipped" })
      return s
    })
    b.steps = steps
    b.active = false
    b.fraction = ok ? 1 : b.fraction
    b.detail = ok ? "Done" : (error ? error.message : "Stopped")
    b.result = { ok: ok, data: data || {}, error: error, duration: data && data.duration ? data.duration : (Date.now() - b.started) / 1000 }
    if (data && data.diagnostics && data.diagnostics.length > root._diags.length) {
      // Keep the pre-build config issues if the final list doesn't repeat them.
      var hasConfig = data.diagnostics.some(function(x) { return x && x.check })
      var keep = hasConfig ? [] : root._diags.filter(function(x) { return x && x.check })
      _clearDiagnostics()
      for (var j = 0; j < keep.length; j++) _addDiagnostic(keep[j])
      for (var i = 0; i < data.diagnostics.length; i++) _addDiagnostic(data.diagnostics[i])
    }
    if (error && error.code === "busy" && app.watch && app.watch.forProject({ path: b.path }))
      b.result.error = Object.assign({}, error, { message: "Watch mode was compiling this project at the same moment. Try again in a few seconds." })
    root._cancelling = false
    root.build = b
    root.buildFinished(ok)
    if (b.path) check({ path: b.path })      // the build may have been the user fixing a setting
    if (b.path) editorStatus({ path: b.path })   // a build writes .bsp/xtool.json: the card's editor hint may be gone

    var cancelled = error && error.code === "cancelled"
    if (!cancelled) {
      var what = b.kind === "run" ? "is running on your iPhone" : b.kind === "renew" ? "was re-signed for another week"
               : b.kind === "ipa" ? ".ipa is ready" : b.kind === "install" ? "was reinstalled" : "built successfully"
      if (ok) {
        if (data && data.launchError) app.toast(b.name + " is installed, but didn't open: " + Model.errorMessage(data.launchError), "warn")
        else app.toast(b.name + " " + what + (b.kind === "run" && b.preset ? " with “" + b.preset + "”" : ""), "ok")
        app.notify(b.name + " " + what, "Finished in " + Model.formatDuration(b.result.duration), Model.Glyph.checkCircle)
      } else {
        app.notify("Build failed: " + b.name, error ? error.message : "", Model.Glyph.error)
      }
    }
    refresh()
  }

  // ------------------------------------------------------------ watch mode (services/WatchService.qml)
  // A compile-on-save build finished in the watcher's own process: show it like a finished Build.
  function showWatchBuild(w) {
    if (!w || !w.path || root.building) return
    _clearDiagnostics()
    var diags = w.diagnostics || []
    for (var i = 0; i < diags.length; i++) if (diags[i]) _addDiagnostic(diags[i])
    var n = w.errors || root.errorCount
    var err = w.ok ? null : (n > 0 ? { code: "compile-errors", message: Model.plural(n, "error") + " in your code. Fix " + (n === 1 ? "it" : "them") + " and save; it compiles again.",
                                       fix: { label: "Open the first error", action: "open-diagnostic" } }
                                    : { code: w.errorCode || "build-failed", message: w.errorMessage || "The compile on save failed. The log says why.", fix: { label: "Show log", action: "log" } })
    var pr = projectByPath(w.path)
    root.lintFocus = ""
    root.logBuffer = []
    root.build = {
      active: false, kind: "compile", watch: true, path: w.path, name: w.name || (pr ? pr.name : ""), bundleId: pr ? pr.bundleId || "" : "",
      steps: [], current: "", fraction: w.ok ? 1 : 0, detail: w.ok ? "Done" : (err ? err.message : ""), eta: null,
      started: Date.now() - (w.duration || 0) * 1000, logFile: w.logFile || "", udid: "", preset: "",
      result: { ok: !!w.ok, data: {}, error: err, duration: w.duration || 0 }
    }
    root.watchBuildShown(!!w.ok)
    loadHistory()
    if (w.ok) editorStatus({ path: w.path })
  }

  // ------------------------------------------------------------ unit tests (services/TestService.qml)
  // A finished test run with failing tests or compile errors (or a passing one replacing a test run shown here):
  // show it like a finished Build, so its problems open in the editor at their line.
  function showTestRun(t) {
    if (!t || !t.path || root.building) return
    _clearDiagnostics()
    var diags = t.diagnostics || []
    for (var i = 0; i < diags.length; i++) if (diags[i]) _addDiagnostic(diags[i])
    var located = diags.some(function(d) { return d && !!d.file })
    var compile = t.code === "build_failed"
    var c = t.counts || {}
    var err = t.ok ? null : { code: compile ? "compile-errors" : "tests-failed", failed: c.failed || 0,
                              message: compile ? "Fix the errors and run the tests again." : "Click one to open it in your editor.",
                              fix: located ? { label: compile ? "Open the first error" : "Open the first failure", action: "open-diagnostic" } : null }
    var pr = projectByPath(t.path)
    root.lintFocus = ""
    root.logBuffer = (t.log || []).map(function(l) { return { text: l, level: "" } })
    root.build = {
      active: false, kind: "test", path: t.path, name: t.name || (pr ? pr.name : ""), bundleId: pr ? pr.bundleId || "" : "",
      steps: [], current: "", fraction: t.ok ? 1 : 0, detail: t.ok ? "Done" : err.message, eta: null,
      started: Date.now() - (t.duration || 0) * 1000, logFile: t.logFile || "", udid: "", preset: "", filter: t.filter || "",
      testCounts: c, result: { ok: !!t.ok, data: {}, error: err, duration: t.duration || 0 }
    }
    root.testRunShown(!!t.ok)
  }

  // ------------------------------------------------------------ project actions
  function create(opts, onDone, onFail) {
    var argv = ["projects", "new", "--name", opts.name, "--template", opts.template || "swiftui-app"]
    if (opts.dir) argv.push("--dir", opts.dir)
    if (opts.bundleId) argv.push("--bundle-id", opts.bundleId)
    app.cli.call(argv, "", function(d) { refresh(); app.toast(d.name + " is ready", "ok"); if (onDone) onDone(d) },
                 onFail, { timeout: 90000 })
  }

  function addFolder(path, onDone, onFail) {
    app.cli.call(["projects", "add", "--path", path], "", function(d) { refresh(); app.toast("Added " + d.name, "ok"); if (onDone) onDone(d) }, onFail)
  }

  function convert(path, onDone, onFail) {
    app.cli.call(["projects", "convert", "--path", path], "", function(d) { refresh(); app.toast(d.name + " can now be built as an app", "ok"); if (onDone) onDone(d) },
                 function(e) { if (onFail) onFail(e); else app.toastError(e) })
  }

  function pickFolder(start, onDone, onError) {
    app.cli.call(["projects", "pick-folder"].concat(start ? ["--start", start] : []), "", onDone,
                 function(e) {
                   if (typeof onError === "function") onError(e)
                   // No chooser on this desktop: the error's fix deep-links where to type the path instead.
                   var fix = e && e.fix && e.fix.label && (e.fix.page || e.fix.url) ? e.fix : null
                   app.toast(Model.errorMessage(e), "warn", fix ? { action: { text: fix.label, onClick: function() {
                     if (fix.url) Qt.openUrlExternally(fix.url)
                     else app.nav(fix.page, fix)
                   } } } : undefined)
                 }, { timeout: 600000 })
  }

  function remove(p) {
    app.confirm({
      title: "Remove " + p.name + " from the list?",
      message: "The project stays on disk in " + p.displayPath + ". You can add it back any time with Add existing folder.",
      confirmText: "Remove from list",
      destructive: true,
      glyph: Model.Glyph.trash,
      onConfirm: function() {
        app.cli.call(["projects", "remove", "--path", p.path], "", function() { refresh(); app.toast("Removed " + p.name + " from the list", "ok") },
                     function(e) { app.toastError(e) })
      }
    })
  }

  function openInEditor(p, file, line, col) {
    var argv = ["projects", "open", "--path", p.path || p]
    if (file) argv.push("--file", file)
    if (line) argv.push("--line", String(line))
    if (col) argv.push("--col", String(col))
    app.cli.call(argv, "", function(d) { app.toast(d && d.editor ? "Opening in " + d.editor : "Opening in your editor", "ok") }, function(e) { app.toastError(e) })
  }

  function reveal(p) {
    app.cli.call(["projects", "reveal", "--path", p.path], "", function() {}, function(e) { app.toastError(e) })
  }

  function setAutoRenew(p, on) {
    var argv = ["projects", "set", "--path", p.path, "--auto-renew", on ? "true" : "false"]
    if (root.deviceUdid) argv.push("--udid", root.deviceUdid)
    app.cli.call(argv, "", function() {
      refresh()
      var timerOn = root.autorenew && root.autorenew.enabled
      if (on && !timerOn) app.toast("Auto-renew marked. Turn on automatic renewal in Settings so it runs daily.", "info")
      else app.toast(on ? "Auto-renew on for " + p.name : "Auto-renew off for " + p.name, "ok")
    }, function(e) { app.toastError(e) })
  }

  // Build settings (prebuild command, env, open-file limit, allow generated): see helper/iosstudio/features/build_settings.py.
  // A project whose xtool.yml is generated builds only once its settings allow it.
  function blocked(p) { return !!(p && p.generated && !(p.buildSettings && p.buildSettings.allowGenerated)) }
  // loadBuildSettings -> { settings, suggested: { settings, reasons } | null, openFilesError }
  function loadBuildSettings(p, onDone, onFail) {
    app.cli.call(["projects", "build-settings", "--path", p.path], "", onDone, onFail)
  }

  // patch: { prebuild, env (whole map, replaces), openFiles, allowGenerated }
  function saveBuildSettings(p, patch, onDone, onFail) {
    var full = Object.assign({}, patch)
    if (full.env !== undefined) full.envReplace = true
    app.cli.call(["projects", "build-settings", "--path", p.path, "--set", JSON.stringify(full)], "", function(d) {
      refresh()
      app.toast(d.changes && d.changes.length ? "Build settings saved for " + p.name : "Nothing changed", d.changes && d.changes.length ? "ok" : "info")
      if (onDone) onDone(d)
    }, onFail)
  }

  // ------------------------------------------------------------ app icon (`projects icon`, `projects pick-file`)
  // opts: { image, background: "#rrggbb", fit: "auto"|"fill"|"fit" }. previewIcon is the dry run: it renders
  // a preview PNG in the cache and changes nothing. setIcon writes the PNG and iconPath, then refreshes the
  // list and the card's settings check. Both answer the same shape (see docs/features/app-icon.md).
  function _iconArgv(p, opts, confirm) {
    var argv = ["projects", "icon", "--path", _path(p), "--image", opts.image]
    if (opts.background) argv.push("--background", opts.background)
    if (opts.fit) argv.push("--fit", opts.fit)
    if (confirm) argv.push("--confirm")
    return argv
  }
  function previewIcon(p, opts, onDone, onFail) {
    app.cli.call(_iconArgv(p, opts, false), "", onDone, onFail, { timeout: 150000 })
  }
  function setIcon(p, opts, onDone, onFail) {
    app.cli.call(_iconArgv(p, opts, true), "", function(d) {
      if (d && d.demo) app.toast("Demo mode: the icon would be saved to " + d.target + ", nothing was written", "info")
      else if (d && d.check && d.check.length) app.toast("Icon saved, but the project check still has a problem with it", "warn")
      else app.toast("New icon set for " + (p.name || "the app") + ". It shows on your iPhone after the next Run.", "ok")
      refresh()
      check(p)
      if (onDone) onDone(d)
    }, onFail, { timeout: 150000 })
  }
  // A file dialog for images; onDone gets the path, or "" when cancelled.
  function pickImage(onDone) {
    app.cli.call(["projects", "pick-file", "--kind", "image", "--title", "Choose an image for the app icon"], "",
                 function(d) { if (onDone) onDone(d && d.path ? d.path : "") },
                 function(e) { app.toast(Model.errorMessage(e), "warn") }, { timeout: 600000 })
  }

  // ------------------------------------------------------------ run presets (helper/iosstudio/features/run_presets.py)
  // Saved launch arguments, environment and language per project. `projects list` items carry
  // runPresets (each with `resolved`) and runPreset (the selected name or null); the selection is
  // stored by the helper, so it survives restarts.
  // Newer answers of `projects presets` win over `items` until a list refresh started after them
  // lands, so the picker updates at once without re-reading every project (and re-creating the cards).
  property var _presetState: ({})       // path -> { presets, selected, at }
  function _presetEntry(p) {
    var path = _path(p)
    return path ? (root._presetState[path] || null) : null
  }
  function presetsOf(p) {
    var o = _presetEntry(p)
    if (o) return o.presets
    var cur = p && p.path ? (projectByPath(p.path) || p) : p
    return (cur && cur.runPresets) || []
  }
  function selectedPreset(p) {
    var o = _presetEntry(p)
    if (o) return o.selected || ""
    var cur = p && p.path ? (projectByPath(p.path) || p) : p
    return (cur && cur.runPreset) || ""
  }
  function _setPresetState(path, presets, selected) {
    var all = Object.assign({}, root._presetState)
    all[path] = { presets: presets || [], selected: selected || null, at: Date.now() }
    root._presetState = all
  }
  function _dropPresetStateBefore(t) {
    var all = {}, changed = false
    for (var k in root._presetState) {
      if (root._presetState[k].at >= t) all[k] = root._presetState[k]
      else changed = true
    }
    if (changed) root._presetState = all
  }
  function _presetsCall(p, extra, onDone, onFail) {
    app.cli.call(["projects", "presets", "--path", p.path].concat(extra || []), "", function(d) {
      root._setPresetState(p.path, d.presets, d.selected)
      if (onDone) onDone(d)
    }, onFail)
  }
  // onDone({ path, presets: [preset + resolved], selected })
  function loadPresets(p, onDone, onFail) { _presetsCall(p, [], onDone, onFail) }
  // preset: { name, args, env, language, region, uiTestMode }; renameFrom: the old name when editing one.
  function savePreset(p, preset, renameFrom, onDone, onFail) {
    var extra = ["--save", JSON.stringify(preset)]
    if (renameFrom) extra.push("--rename-from", renameFrom)
    _presetsCall(p, extra, function(d) {
      app.toast("Saved the run preset “" + (d.saved || preset.name) + "”", "ok")
      if (onDone) onDone(d)
    }, onFail)
  }
  function deletePreset(p, name, onDone, onFail) {
    var using = selectedPreset(p) === name
    app.confirm({
      title: "Delete the run preset “" + name + "”?",
      message: "Its launch arguments, environment variables and language settings are removed from " + (p.name || "this project") + "."
               + (using ? " Run goes back to a plain launch, without a preset." : "") + " The app and its data on your iPhone stay as they are.",
      confirmText: "Delete preset",
      destructive: true,
      glyph: Model.Glyph.trash,
      onConfirm: function() {
        root._presetsCall(p, ["--delete", name], function(d) {
          app.toast("Deleted the run preset “" + (d.deleted || name) + "”", "ok")
          if (onDone) onDone(d)
        }, function(e) { app.toastError(e); if (onFail) onFail(e) })
      }
    })
  }
  // name "" clears the selection (Run launches without a preset).
  function selectPreset(p, name, onDone, onFail) {
    var had = _presetEntry(p)
    root._setPresetState(p.path, presetsOf(p), name || null)
    _presetsCall(p, ["--select", name || ""], onDone, function(e) {
      var all = Object.assign({}, root._presetState)
      if (had) all[p.path] = had; else delete all[p.path]
      root._presetState = all
      app.toastError(e)
      if (onFail) onFail(e)
    })
  }

  // Checks, editor status and lint results are kept per project path in a PathResults (PathResults.qml).
  // ------------------------------------------------------------ project check (helper/iosstudio/features/project_check.py)
  // Config mistakes xtool won't flag until late (misspelled xtool.yml keys, missing usage
  // descriptions, icon, entitlements, bundle id, version). Warnings only, under a second, never
  // changes files.
  PathResults { id: checkResults; cli: root.app.cli; argv: path => ["projects", "check", "--path", path] }
  readonly property alias checks: checkResults.byPath
  function checkFor(p) { return checkResults.get(p) }
  // Runs now (a click on "Check again", or after a build). onDone(result) / onFail(err) optional.
  function check(p, onDone, onFail) { checkResults.run(p, onDone, onFail) }
  // Queued, one at a time, skipped when checked in the last minute (page open, cursor moves).
  function checkSoon(p) { checkResults.soon(p) }
  function checkAll() { for (var i = 0; i < root.items.length; i++) checkSoon(root.items[i]) }

  // ------------------------------------------------------------ editor setup (helper/iosstudio/features/editor_setup/)
  // Machine-wide: which editors (VS Code, Zed, Neovim) are installed and set up for Swift through
  // SourceKit-LSP (Settings › Code editor). Per project: whether completion works there yet (the build
  // server file), shown as a quiet hint on the card.
  property Resource editorInfoResource: Resource { fetch: root.app.cli.fetcher(["editor", "status"], "", { timeout: 20000 }) }
  readonly property var editorInfo: editorInfoResource.data          // `editor status` answer (machine-wide)
  readonly property var editorInfoError: editorInfoResource.error
  readonly property bool editorInfoLoading: editorInfoResource.busy
  function loadEditors() { editorInfoResource.load(true) }
  // Dry run unless confirm; onDone({ editor, dryRun, actions: [{kind, path, scope, detail}], applied, state, next, notes }).
  // A confirmed setup reloads the machine-wide status afterwards.
  function editorSetup(editorId, confirm, onDone, onFail) {
    var argv = ["editor", "setup", "--editor", editorId]
    if (confirm) argv.push("--confirm")
    app.cli.call(argv, "", function(d) {
      if (confirm) root.loadEditors()
      if (onDone) onDone(d)
    }, onFail, { timeout: confirm ? 300000 : 30000 })
  }

  PathResults { id: editorResults; cli: root.app.cli; argv: path => ["editor", "status", "--project", path] }
  readonly property alias editors: editorResults.byPath     // result: {bsp, ready, hint}
  function editorFor(p) { return editorResults.get(p) }
  function editorStatus(p, onDone, onFail) { editorResults.run(p, onDone, onFail) }
  // Queued, one at a time, skipped when asked in the last minute.
  function editorStatusSoon(p) { editorResults.soon(p) }

  // ------------------------------------------------------------ format and lint (helper/iosstudio/features/format.py)
  // swift-format (and SwiftLint when it's installed) on a project's Swift files. Formatting is a dry run
  // first (a bounded unified diff), then --apply. Lint results are style warnings ({category: "style",
  // file (absolute), line, col, rule, source}) kept per project path, like `checks`; the helper also saves
  // the latest one per project, so `--last` brings it back after a restart without running anything.
  PathResults {
    id: lintResults
    cli: root.app.cli
    argv: path => ["format-lint", "--project", path]
    timeout: 120000
    rejects: d => d && d.ok === false ? root._formatError(d, "Couldn't check the code style.") : null
    timeOf: d => root._lintTime(d)
  }
  readonly property alias lints: lintResults.byPath
  property string lintFocus: ""         // project the build panel shows style warnings for, instead of the build
  property var _lintAsked: ({})         // paths whose saved result was asked for (`--last`)
  function lintFor(p) { return lintResults.get(p) }
  // The helper answers {ok: false, error, hint} when swift-format is missing; make that an error object.
  function _formatError(d, fallback) {
    var e = d && d.error && typeof d.error === "object" ? Object.assign({}, d.error) : { code: (d && d.code) || "format-failed", message: (d && d.error) || fallback }
    if (d && d.hint && !e.hint) e.hint = d.hint
    return e
  }
  function _lintTime(d) {
    var t = d && (d.checked_at || d.time || d.at)
    var ms = typeof t === "number" ? (t < 1e12 ? t * 1000 : t) : Date.parse(String(t || ""))
    return isFinite(ms) ? ms : Date.now()
  }
  // Runs now. Keeps the previous result while it runs, so the list doesn't blink.
  function lint(p, onDone, onFail) { lintResults.run(p, onDone, onFail) }
  // The saved result of the last lint (no new run), once per project and app session.
  function lintLastSoon(p) {
    var path = _path(p)
    if (!path || root.lints[path] || root._lintAsked[path]) return
    var asked = Object.assign({}, root._lintAsked); asked[path] = true; root._lintAsked = asked
    app.cli.call(["format-lint", "--project", path, "--last"], "", function(d) {
      if (!d || d.ok === false || !d.diagnostics || d.at === null || d.at === undefined || root.lints[path]) return
      lintResults.put(path, { state: "ready", result: d, error: null, at: root._lintTime(d) })
    }, null, { timeout: 20000 })
  }
  // Lint from a card: the build panel shows this project's style warnings (with its build's problems when
  // the panel already shows that project's build).
  function showLint(p) {
    var path = _path(p)
    if (!path) return
    root.lintFocus = root.build.kind && root.build.path === path ? "" : path
    lint(p)
  }
  function formatPreview(p, onDone, onFail) {
    var path = _path(p)
    app.cli.call(["format", "--project", path], "", function(d) {
      if (d && d.ok === false) { if (onFail) onFail(root._formatError(d, "swift-format couldn't run.")); return }
      if (onDone) onDone(d)
    }, onFail, { timeout: 120000 })
  }
  function formatApply(p, onDone, onFail) {
    var path = _path(p)
    app.cli.call(["format", "--project", path, "--apply"], "", function(d) {
      if (d && d.ok === false) { if (onFail) onFail(root._formatError(d, "swift-format couldn't write the files.")); return }
      var n = d && d.files_changed_total !== undefined ? d.files_changed_total : (d && d.files_changed ? d.files_changed.length : 0)
      if (d && d.demo && n > 0) app.toast("Demo mode: " + Model.plural(n, "file") + " would be formatted, nothing was written", "info")
      else app.toast(n > 0 ? "Formatted " + Model.plural(n, "file") + " in " + (p.name || "the project") : "Nothing to format", n > 0 ? "ok" : "info")
      // Style warnings on screen would be stale now: check again, quietly.
      if (root.lints[path]) root.lint(p)
      if (onDone) onDone(d)
    }, onFail, { timeout: 120000 })
  }

  // ------------------------------------------------------------ Swift packages (`packages`, helper/iosstudio/features/packages/)
  // One-shot calls; the long ones (add, update, resolve) stream and live in ProjectPackagesSheet.
  function packagesList(p, onDone, onFail) {
    var path = _path(p)
    app.cli.call(["packages", "list", "--project", path], "", onDone,
                 onFail, { timeout: 60000 })
  }
  // Dry run (a diff and whether the edited manifest still parses) unless confirm.
  function packagesRemove(p, pkg, confirm, onDone, onFail) {
    var path = _path(p)
    var argv = ["packages", "remove", "--project", path, "--package", pkg]
    if (confirm) argv.push("--confirm")
    app.cli.call(argv, "", onDone, onFail, { timeout: 60000 })
  }
  // products: a name or a list of names, linked in one edit.
  function packagesAddProduct(p, pkg, products, target, onDone, onFail) {
    var path = _path(p)
    var argv = ["packages", "add-product", "--project", path, "--package", pkg, "--products", JSON.stringify([].concat(products))]
    if (target) argv.push("--target", target)
    app.cli.call(argv, "", onDone, onFail, { timeout: 60000 })
  }
  // After Package.swift changed: the card's settings check and the editor status, quietly.
  function packagesChanged(p) {
    if (!p || !p.path) return
    root.check(p)
    root.editorStatus(p)
  }

  function openBuildLog(file) {
    app.cli.call(["projects", "open", "--path", app.stateDir, "--file", file], "", function() {}, function(e) { app.toastError(e) })
  }

  // Settings › auto-renew toggles the systemd --user timer. Only reacts to a change the user
  // makes after settings loaded (never on startup).
  property var _lastAutoRenew: undefined
  function _applyAutoRenew(on) {
    app.cli.call(["projects", "autorenew", on ? "--enable" : "--disable"], "", function(d) {
      root.autorenewResource.set(d)
      app.toast(on ? "Automatic renewal is on. iOS Studio checks every day at 10:00." : "Automatic renewal is off.", "ok")
    }, function(e) { app.toastError(e) })
  }
  Connections {
    target: app
    function onSettingsChanged() {
      if (!app.settingsLoaded) return
      var v = app.settings.autoRenew === true
      if (root._lastAutoRenew === undefined) { root._lastAutoRenew = v; return }
      if (v === root._lastAutoRenew) return
      root._lastAutoRenew = v
      if (!v) { root._applyAutoRenew(false); return }
      // Turning it on installs a background job: say so, and let Cancel undo the toggle.
      app.confirm({
        title: "Re-sign apps automatically?",
        message: "iOS Studio adds a small background job (a systemd user timer) that checks once a day at 10:00. "
               + "When an app you marked for auto-renew has less than " + app.setting("autoRenewDays", 2) + " days left and your iPhone is reachable, "
               + "it rebuilds and reinstalls it. It never replaces certificates on its own; if that's needed it notifies you instead.",
        confirmText: "Turn on",
        glyph: Model.Glyph.timer,
        onConfirm: function() { root._applyAutoRenew(true) },
        onCancel: function() { root._lastAutoRenew = false; app.setSetting("autoRenew", false) }
      })
    }
    function onSettingsLoadedChanged() { if (app.settingsLoaded && root._lastAutoRenew === undefined) root._lastAutoRenew = app.settings.autoRenew === true }
  }

  Component.onCompleted: Qt.callLater(refresh)
}
