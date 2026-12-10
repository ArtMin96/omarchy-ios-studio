import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// iPhone page › Performance: measure one app over time (daemon metrics.*, docs/deviced-protocol.md).
// Toolbar (app, Start/Stop, time window, CSV), a report card with plain-language findings and key
// stats, live charts with event markers and a shared crosshair, and opt-in deeper checks (hitch
// tracking, launch profile, leak check) that go through app.confirm.
// The session lives in the daemon, so leaving the page doesn't stop it; reopening reattaches (and a
// session an AI agent started shows up here too).
ColumnLayout {
  id: root
  required property var app
  readonly property var svc: app.device
  property bool active: false          // the tab is on screen (DevicePage)
  readonly property bool narrow: width > 0 && width < Style.space(860)

  spacing: Theme.pageGap

  // ---------------------------------------------------------------- state
  property var sess: null              // metrics session (describe())
  property var samples: []
  property var events: []
  property int revision: 0
  property var stats: null
  property string picked: ""           // bundle id in the picker
  property bool starting: false
  property bool stopping: false
  property var startError: null
  property string windowSel: "300"     // seconds shown, or "all"
  property real hoverTs: -1
  property double nowMs: Date.now()

  property var profile: null
  property bool profiling: false
  property var profileError: null
  property var leakReport: null
  property bool leaking: false
  property var leakError: null

  readonly property bool running: !!sess && sess.running
  readonly property var pickedApp: {
    for (var i = 0; i < svc.apps.length; i++) if (svc.apps[i].bundleId === root.picked) return svc.apps[i]
    return null
  }
  readonly property real t1: {
    root.revision
    return samples.length ? samples[samples.length - 1].ts : nowMs / 1000
  }
  readonly property real t0: {
    if (windowSel === "all" || !samples.length) return samples.length ? Math.min(samples[0].ts, t1 - 60) : t1 - 300
    return t1 - Number(windowSel)
  }
  readonly property bool hitching: !!sess && !!sess.hitchTracking && sess.hitchTracking.running && (sess.hitchTracking.until * 1000 > nowMs)

  // ---------------------------------------------------------------- app picker
  // Running apps first, then your own (development-signed) apps, then by name. Rebuilt only while the
  // tab is on screen; hidden, it keeps the last list.
  property var appOptions: []
  function buildAppOptions() {
    var list = svc.apps.slice()
    list.sort(function(a, b) {
      if (!!a.running !== !!b.running) return a.running ? -1 : 1
      if (!!a.developer !== !!b.developer) return a.developer ? -1 : 1
      return String(a.name).toLowerCase() < String(b.name).toLowerCase() ? -1 : 1
    })
    return list.map(function(a) { return { value: a.bundleId, label: a.name } })
  }
  function updateAppOptions() { root.appOptions = root.buildAppOptions() }

  function defaultPick() {
    if (root.picked !== "" && root.pickedApp) return
    var opts = root.appOptions
    if (opts.length) root.picked = opts[0].value
  }
  onAppOptionsChanged: defaultPick()

  // ---------------------------------------------------------------- daemon
  // The energy chart's "Other" band: network + location + overhead.
  function prep(r) {
    if (r.eOther === undefined && (r.eNet !== undefined || r.eLoc !== undefined || r.eOverhead !== undefined))
      r.eOther = Math.round(((r.eNet || 0) + (r.eLoc || 0) + (r.eOverhead || 0)) * 100) / 100
    return r
  }

  function attach(d) {
    root.sess = d
    root.samples = []
    root.events = []
    root.stats = null
    root.revision++
    if (d.bundleId) root.picked = d.bundleId
    var sid = d.sessionId
    svc.request("metrics.read", { sessionId: sid, limit: 4000 }, function(ok, page) {
      if (!ok || !root.sess || root.sess.sessionId !== sid) return
      var have = root.samples
      var rows = (page.entries || []).map(root.prep)
      var last = rows.length ? rows[rows.length - 1].ts : 0
      for (var i = 0; i < have.length; i++) if (have[i].ts > last) rows.push(have[i])
      root.samples = rows
      root.revision++
    })
    svc.request("metrics.read", { sessionId: sid, kind: "events", limit: 2000 }, function(ok, page) {
      if (!ok || !root.sess || root.sess.sessionId !== sid) return
      root.events = (page.entries || []).concat(root.events.filter(function(e) {
        var es = page.entries || []
        return !es.length || e.ts > es[es.length - 1].ts
      }))
    })
    refreshStats()
  }

  function refreshStats() {
    if (!root.sess) return
    var sid = root.sess.sessionId
    svc.request("metrics.snapshot", { sessionId: sid }, function(ok, d) {
      if (ok && root.sess && root.sess.sessionId === sid && d.stats) { root.stats = d.stats; root.sess = d.session }
    })
  }

  function reattach() {
    svc.request("metrics.list", {}, function(ok, d) {
      if (!ok || root.sess) return
      var list = (d && d.sessions) || []
      var pick = null
      for (var i = list.length - 1; i >= 0; i--) if (list[i].running) { pick = list[i]; break }
      if (!pick && list.length) pick = list[list.length - 1]
      if (pick) root.attach(pick)
    })
  }

  function start() {
    var a = root.pickedApp
    if (!a) return
    root.starting = true
    root.startError = null
    svc.request("metrics.start", { bundleId: a.bundleId, name: a.name }, function(ok, d) {
      root.starting = false
      if (ok) root.attach(d)
      else root.startError = d
    }, 90000)
  }

  function stop() {
    if (!root.sess) return
    root.stopping = true
    svc.request("metrics.stop", { sessionId: root.sess.sessionId }, function(ok, d) {
      root.stopping = false
      if (ok) { root.sess = d; if (d.summary) root.stats = d.summary }
      else root.app.toastError(d)
    })
  }

  function exportCsv() {
    if (!root.sess) return
    svc.request("metrics.export", { sessionId: root.sess.sessionId }, function(ok, d) {
      if (!ok) { root.app.toastError(d); return }
      var name = d.path.split("/").pop()
      var dir = root.app.home + "/Downloads"
      Util.execArgv(["sh", "-c", "mkdir -p \"$1\" && cp -f \"$2\" \"$1/$3\"", "sh", dir, d.path, name])
      root.app.toast("Saved " + d.rows + " rows to Downloads as “" + name + "”", "ok")
    })
  }

  function trackHitches() {
    root.app.confirm({
      title: "Track hitches for 60 seconds?",
      message: "This reads every frame signpost on the iPhone, which is heavy: the phone and this computer work harder while it runs. It stops by itself after 60 seconds. Use your app's animations meanwhile.",
      confirmText: "Track hitches", cancelText: "Cancel", glyph: Model.Glyph.chart,
      onConfirm: function() {
        svc.request("metrics.hitches", { sessionId: root.sess.sessionId, seconds: 60 }, function(ok, d) {
          if (ok) root.sess = d
          else root.app.toastError(d)
        })
      }
    })
  }

  function profileLaunch() {
    var a = root.pickedApp
    if (!a) return
    root.app.confirm({
      title: "Relaunch " + a.name + " to time it?",
      message: "iOS Studio quits " + a.name + ", starts it again and measures how long it takes to show its first frame. Anything unsaved in the app is lost.",
      confirmText: "Quit and relaunch", cancelText: "Cancel", destructive: true, glyph: Model.Glyph.rocket,
      onConfirm: function() {
        root.profiling = true
        root.profileError = null
        svc.request("metrics.launchProfile", { bundleId: a.bundleId }, function(ok, d) {
          root.profiling = false
          if (ok) root.profile = d
          else root.profileError = d
        }, 150000)
      }
    })
  }

  function checkLeaks() {
    var a = root.pickedApp
    if (!a) return
    root.app.confirm({
      title: "Check " + a.name + " for leaks?",
      message: a.name + " pauses for a few seconds while its memory is scanned. It has to be running, and it has to be your own app built by iOS Studio.",
      confirmText: "Check for leaks", cancelText: "Cancel", glyph: Model.Glyph.memory,
      onConfirm: function() {
        root.leaking = true
        root.leakError = null
        svc.request("metrics.leaks", { bundleId: a.bundleId }, function(ok, d) {
          root.leaking = false
          if (ok) root.leakReport = d
          else root.leakError = d
        }, 240000)
      }
    })
  }

  Connections {
    target: root.svc
    function onDaemonEvent(name, data) {
      if (!data) return
      if (name === "metrics.sample") {
        if (!root.sess || data.sessionId !== root.sess.sessionId) return
        var s = root.samples
        if (s.length && data.ts <= s[s.length - 1].ts) return
        s.push(root.prep(data))
        if (s.length > 3700) s.splice(0, s.length - 3700)
        root.revision++
      } else if (name === "metrics.event") {
        if (!root.sess || data.sessionId !== root.sess.sessionId) return
        // in place (hitch tracking sends many): the charts repaint on revision, not on a new array
        var ev = root.events
        ev.push(data)
        if (ev.length > 2000) ev.splice(0, ev.length - 2000)
        root.revision++
        if (data.kind === "jetsam" || data.kind === "crash" || data.kind === "watchdog")
          root.app.notify(data.kind === "crash" ? "App crashed" : "App was killed", data.text, Model.Glyph.warn)
      } else if (name === "metrics.state") {
        if (root.sess && data.sessionId === root.sess.sessionId) root.sess = data
        else if ((!root.sess || !root.sess.running) && data.running) root.attach(data)
      }
    }
    function onConnStateChanged() { if (root.active && root.svc.connected && !root.sess) root.reattach() }
  }
  Connections {
    target: root.svc
    enabled: root.active
    function onAppsChanged() { root.updateAppOptions() }
  }

  Timer { interval: 5000; repeat: true; running: root.running && root.active; onTriggered: root.refreshStats() }
  Timer { interval: 1000; repeat: true; running: root.active && !!root.sess; onTriggered: root.nowMs = Date.now() }

  // First shown (and every time after): the app list, and the daemon's session if there is one.
  function activate() {
    root.nowMs = Date.now()
    if (svc.connected && svc.appsStatus === "unknown") svc.refreshApps()
    updateAppOptions()
    defaultPick()
    if (!root.sess && svc.connected) reattach()
  }
  onActiveChanged: if (active) activate()
  Component.onCompleted: if (active) activate()

  // ---------------------------------------------------------------- toolbar
  // One row: the app (its icon, then the picker), Start/Stop, and the session's state as a live pill.
  // The time window sits on the Charts header, CSV export on the Report card.
  readonly property var pill: {
    var s = root.sess
    if (!s) return null
    var dur = Model.formatDuration(Math.max(0, (s.stopped || root.nowMs / 1000) - s.started))
    if (s.status === "waiting-app") return { level: "warn", text: "Waiting for the app to open" }
    if (s.status === "reconnecting") return { level: "warn", text: "Reconnecting to the iPhone" }
    if (s.status === "app-exited") return { level: "info", text: "App quit · start again for a new run" }
    if (!s.running) return { level: "info", text: "Stopped · " + dur + " · " + Model.plural(s.samples, "sample") }
    return { level: "ok", text: "Measuring · " + dur + (s.pid ? " · pid " + s.pid : "")
                                + (s.owner && s.owner.indexOf("mcp") === 0 ? " · started by an AI agent" : "") }
  }
  readonly property string barApp: root.sess && root.running ? (root.sess.bundleId || root.picked) : root.picked
  readonly property string barIcon: {
    var b = root.barApp
    if (!b) return ""
    if (root.svc.appIcons[b]) return root.svc.appIcons[b]
    for (var i = 0; i < svc.apps.length; i++) if (svc.apps[i].bundleId === b) return svc.apps[i].icon || ""
    return ""
  }

  RowLayout {
    id: bar
    Layout.fillWidth: true
    spacing: Theme.buttonGap

    Item {
      implicitWidth: Theme.controlHeight; implicitHeight: Theme.controlHeight
      Rectangle {
        anchors.fill: parent
        radius: width * 0.225
        color: Theme.surfaceRaised
        visible: appIcon.status !== Image.Ready
        Icon { anchors.centerIn: parent; glyph: Model.Glyph.apps; size: Style.font.bodySmall; color: Theme.faint }
      }
      Image {
        id: appIcon
        anchors.fill: parent
        source: root.barIcon ? Util.fileUrl(root.barIcon) : ""
        sourceSize.width: width * 2; sourceSize.height: height * 2
        asynchronous: true; smooth: true; mipmap: true
        fillMode: Image.PreserveAspectFit
      }
    }
    // While a session runs the picker shows the measured app and doesn't change (Stop first), but stays
    // drawn at full strength: it names the app, it isn't an unavailable field.
    AppSelect {
      showLabel: false
      Layout.fillWidth: true
      Layout.maximumWidth: Style.space(280)
      Layout.minimumWidth: Style.space(150)
      enabled: !root.running && !root.starting
      opacity: 1
      value: root.picked
      placeholder: "Pick an app"
      options: root.appOptions
      onChanged: function(v) { root.picked = v }
    }
    ActionButton {
      text: root.running ? "Stop" : "Start measuring"
      glyph: root.running ? Model.Glyph.stop : Model.Glyph.play
      kind: root.running ? "secondary" : "primary"
      busy: root.starting || root.stopping
      enabled: root.svc.connected && (root.running || !!root.pickedApp)
      tooltip: root.running ? "Stop measuring (the report stays)" : "Sample this app about once a second"
      onClicked: root.running ? root.stop() : root.start()
    }
    StatusPill {
      visible: !!root.pill
      Layout.leftMargin: Theme.gapXs     // 12 from the button: the pill is state, not another action
      dot: true
      live: !!root.sess && root.sess.running === true && root.pill.level === "ok"     // Measuring
      level: root.pill ? root.pill.level : "info"
      text: root.pill ? root.pill.text : ""
    }
    AppText {
      Layout.fillWidth: true
      elide: Text.ElideRight
      size: "small"
      tone: root.sess ? "faint" : "dim"
      text: {
        var s = root.sess
        if (!s) return root.svc.connected ? "Pick an app and press Start." : "Connect your iPhone to measure an app."
        if (s.status === "reconnecting" && s.error) return s.error.message
        return ""
      }
    }
  }

  ErrorState {
    Layout.fillWidth: true
    visible: !!root.startError
    banner: true
    app: root.app
    error: root.startError
    showRetry: true
    onRetry: root.start()
  }

  // a set that stopped answering for a while (the daemon resumes it by itself)
  Repeater {
    model: root.sess && root.sess.running && root.sess.notes ? root.sess.notes : []
    RowLayout {
      required property string modelData
      Layout.fillWidth: true
      spacing: Theme.gapMd
      Icon { glyph: Model.Glyph.warn; color: Theme.warn; size: Style.font.icon }
      AppText { Layout.fillWidth: true; wrapMode: Text.Wrap; size: "small"; tone: "dim"; text: modelData }
    }
  }

  // ---------------------------------------------------------------- headline numbers
  // The latest sample of the four metrics people look at first, with the report's average and peak.
  function latestOf(key) {
    if (root.revision < 0) return undefined     // a dependency on revision: re-read on every sample
    for (var i = root.samples.length - 1; i >= Math.max(0, root.samples.length - 5); i--)
      if (typeof root.samples[i][key] === "number") return root.samples[i][key]
    return undefined
  }
  function seriesSub(key, unit) {
    var st = root.stats && root.stats.series ? root.stats.series[key] : null
    return st ? "avg " + st.avg + unit + " · peak " + st.max + unit : "Collecting…"
  }
  function num(v, d) { return v === undefined ? "–" : Number(v).toFixed(Math.abs(v) >= 100 ? 0 : d) }

  GridLayout {
    Layout.fillWidth: true
    visible: !!root.sess
    columns: root.narrow ? 2 : 4
    columnSpacing: Theme.gridGap
    rowSpacing: Theme.gridGap
    StatTile {
      Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
      label: "CPU"; glyph: Model.Glyph.speedometer; tint: Theme.blue
      value: root.num(root.latestOf("cpu"), 0); unit: "%"
      sub: root.seriesSub("cpu", " %")
    }
    StatTile {
      Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
      label: "Memory"; glyph: Model.Glyph.memory; tint: Theme.magenta
      value: root.num(root.latestOf("mem"), 1); unit: "MB"
      sub: root.seriesSub("mem", " MB")
    }
    StatTile {
      Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
      label: "Frame rate"; glyph: Model.Glyph.chart; tint: Theme.success
      value: root.num(root.latestOf("fps"), 0); unit: "fps"
      sub: root.seriesSub("fps", "")
    }
    StatTile {
      Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
      label: "Energy impact"; glyph: Model.Glyph.battery; tint: Theme.yellow
      value: root.num(root.latestOf("energy") !== undefined ? root.latestOf("energy")
                      : (root.latestOf("eCpu") !== undefined ? (root.latestOf("eCpu") || 0) + (root.latestOf("eGpu") || 0) + (root.latestOf("eDisplay") || 0) + (root.latestOf("eOther") || 0) : undefined), 1)
      sub: root.seriesSub("energy", "")
    }
  }

  // ---------------------------------------------------------------- empty
  EmptyState {
    Layout.fillWidth: true
    visible: !root.sess && !root.starting
    glyph: Model.Glyph.speedometer
    title: "See how your app performs"
    text: "CPU, memory, energy, frame rate, network, disk and battery, about once a second while you use the app, with a report of anything unusual: a possible leak, CPU spikes, dropped frames, hangs or the app being killed for memory."
  }

  // ---------------------------------------------------------------- report
  Card {
    Layout.fillWidth: true
    visible: !!root.sess
    title: "Report"
    subtitle: {
      var w = root.stats && root.stats.window
      if (!w || !w.samples) return "Collecting the first samples…"
      return Model.formatDuration(w.seconds || 0) + " measured, " + Model.plural(w.samples, "sample") + (root.running ? ", updates every 5 s" : "")
    }
    glyph: Model.Glyph.speedometer
    actions: [
      IconButton {
        glyph: Model.Glyph.export
        tooltip: "Export every sample as CSV to Downloads"
        disabled: root.samples.length === 0
        onClicked: root.exportCsv()
      }
    ]

    // findings
    Repeater {
      model: root.stats ? root.stats.anomalies : []
      RowLayout {
        required property var modelData
        Layout.fillWidth: true
        spacing: Theme.gapMd
        Icon {
          Layout.alignment: Qt.AlignTop
          glyph: Model.levelGlyph(modelData.level)
          color: Theme.levelColor(modelData.level === "info" ? "" : modelData.level)
          size: Style.font.icon
        }
        AppText { Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.text }
      }
    }
    QuietNote {
      Layout.fillWidth: true
      visible: !!root.stats && root.stats.window && root.stats.window.samples > 20 && root.stats.anomalies.length === 0
      glyph: Model.Glyph.checkCircle; level: "ok"
      title: "Nothing unusual so far"
      text: "No leak trend, CPU spikes, dropped frames, hangs or kills."
    }
    Skeleton { Layout.fillWidth: true; visible: !root.stats; lines: 3; rowHeight: Style.space(18); gap: Theme.gapSm }
    AppText {
      Layout.fillWidth: true; wrapMode: Text.Wrap; size: "small"; tone: "faint"
      text: "Hangs are reported only when Hang Detection is on: on the iPhone, open Settings › Developer › Hang Detection. Frame rate is for the whole screen, not only your app."
    }

    // key numbers: the label column takes the room, the three number columns are right-aligned and of
    // one width, so the digits (tabular) line up down each column.
    ColumnLayout {
      id: table
      Layout.fillWidth: true
      Layout.topMargin: Theme.gapSm
      visible: !!root.stats
      spacing: 0
      readonly property int numW: Style.space(root.narrow ? 64 : 96)
      readonly property var allRows: [
        { key: "cpu", label: "CPU", unit: "%" }, { key: "mem", label: "Memory", unit: "MB" },
        { key: "threads", label: "Threads", unit: "" }, { key: "energy", label: "Energy impact", unit: "" },
        { key: "fps", label: "Display FPS", unit: "" }, { key: "gpu", label: "GPU", unit: "%" },
        { key: "netRx", label: "Network in", unit: "KB/s" }, { key: "diskW", label: "Disk write", unit: "KB/s" },
        { key: "battMw", label: "Battery power", unit: "mW" }
      ]
      readonly property var shown: {
        var s = root.stats && root.stats.series ? root.stats.series : {}
        return allRows.filter(function(r) { return !!s[r.key] })
      }

      RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: Style.space(22)
        spacing: Theme.gapLg
        AppText { Layout.fillWidth: true; text: "Metric"; size: "caption"; strong: true; tone: "faint" }
        Repeater {
          model: ["Avg", "P95", "Max"]
          AppText {
            required property string modelData
            Layout.preferredWidth: table.numW
            horizontalAlignment: Text.AlignRight
            text: modelData; size: "caption"; strong: true; tone: "faint"
          }
        }
      }
      Repeater {
        model: table.shown
        Item {
          id: statRow
          required property var modelData
          readonly property var st: root.stats.series[modelData.key]
          Layout.fillWidth: true
          implicitHeight: Style.space(26)
          Rectangle {   // row separator
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: Style.spacing.hairline
            color: Theme.hairline
          }
          RowLayout {
            anchors.fill: parent
            spacing: Theme.gapLg
            AppText {
              Layout.fillWidth: true
              elide: Text.ElideRight
              size: "small"; tone: "dim"
              text: statRow.modelData.label + (statRow.modelData.unit ? " (" + statRow.modelData.unit + ")" : "")
            }
            Repeater {
              model: statRow.st ? [statRow.st.avg, statRow.st.p95, statRow.st.max] : []
              AppText {
                required property var modelData
                Layout.preferredWidth: table.numW
                horizontalAlignment: Text.AlignRight
                size: "small"
                font.features: { "tnum": 1 }
                text: String(modelData)
              }
            }
          }
        }
      }
    }
    AppText {
      Layout.fillWidth: true
      visible: text !== ""
      size: "small"; tone: "dim"
      wrapMode: Text.Wrap
      text: {
        var b = root.stats && root.stats.battery
        var parts = []
        if (b && b.drainPctPerHour !== undefined) parts.push("Battery " + (b.charging ? "charging" : "drain " + b.drainPctPerHour + " %/h"))
        if (b && b.mWh !== undefined) parts.push(b.mWh + " mWh used")
        var e = root.stats && root.stats.energy && root.stats.energy.byComponent
        var out = []
        if (e) for (var k in e) if (e[k].share) out.push(k + " " + e[k].share + "%")
        var lines = []
        if (parts.length) lines.push(parts.join(", "))
        if (out.length) lines.push("Energy: " + out.join(", "))
        return lines.join("\n")
      }
    }
  }

  // ---------------------------------------------------------------- charts
  SectionHeader {
    Layout.fillWidth: true
    visible: !!root.sess
    text: "Charts"
    detail: root.windowSel === "all" ? "whole session" : "last " + Model.formatDuration(Number(root.windowSel))
    trailing: [
      ButtonGroupLite {
        compact: true
        options: [{ value: "120", label: "2 min" }, { value: "300", label: "5 min" }, { value: "900", label: "15 min" }, { value: "all", label: "All" }]
        value: root.windowSel
        onPicked: function(v) { root.windowSel = v }
      }
    ]
  }

  GridLayout {
    Layout.fillWidth: true
    Layout.topMargin: -Theme.gapXs
    visible: !!root.sess
    columns: root.narrow ? 1 : 2
    columnSpacing: Theme.gridGap
    rowSpacing: Theme.gridGap

    PerfChart {
      Layout.fillWidth: true
      tint: Theme.blue
      title: "CPU"; unit: "%"; note: "of one core"; yFloor: 10
      series: [{ key: "cpu", label: "CPU" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      tint: Theme.magenta
      title: "Memory"; unit: "MB"; yFloor: 10; zeroBase: false; note: "axis doesn't start at 0"
      series: [{ key: "mem", label: "Footprint" }, { key: "rss", label: "Resident", dashed: true }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      title: "Energy impact"; decimals: 1; stacked: true; yFloor: 1
      series: [{ key: "eCpu", label: "CPU" }, { key: "eGpu", label: "GPU" }, { key: "eDisplay", label: "Display" }, { key: "eOther", label: "Other" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      tint: Theme.success
      title: "Display frame rate"; unit: "fps"; note: "whole screen"; yFloor: 60
      series: [{ key: "fps", label: "FPS" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      tint: Theme.cyan
      title: "GPU"; unit: "%"; yFixed: 100
      series: [{ key: "gpu", label: "GPU" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      title: "Threads"; yFloor: 4
      series: [{ key: "threads", label: "Threads" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      title: "Network"; unit: "KB/s"; decimals: 1; yFloor: 1
      series: [{ key: "netRx", label: "In" }, { key: "netTx", label: "Out", dashed: true }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      title: "Disk"; unit: "KB/s"; decimals: 1; yFloor: 1
      series: [{ key: "diskR", label: "Read" }, { key: "diskW", label: "Write", dashed: true }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      title: "Wakeups"; unit: "/s"; yFloor: 10
      series: [{ key: "wakeups", label: "Wakeups" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
    PerfChart {
      Layout.fillWidth: true
      tint: Theme.yellow
      title: "Battery power"; unit: "mW"; note: "whole phone"; yFloor: 100
      series: [{ key: "battMw", label: "Power" }]
      samples: root.samples; revision: root.revision; events: root.events; t0: root.t0; t1: root.t1
      hoverTs: root.hoverTs; onHoverAt: function(ts) { root.hoverTs = ts }
    }
  }

  RowLayout {
    Layout.fillWidth: true
    visible: !!root.sess
    spacing: Theme.gapLg
    Layout.topMargin: -Theme.gapMd
    AppText { text: Qt.formatTime(new Date(root.t0 * 1000), "HH:mm:ss"); size: "caption"; tone: "faint" }
    Item { Layout.fillWidth: true }
    Repeater {
      model: [{ level: "error", label: "Killed or crashed" }, { level: "warn", label: "Hang or hitch" }, { level: "", label: "Launch, exit, thermal" }]
      RowLayout {
        required property var modelData
        spacing: Theme.iconGap
        Rectangle { implicitWidth: Style.space(6); implicitHeight: Style.space(6); radius: width / 2; color: modelData.level ? Theme.levelColor(modelData.level) : Theme.faint }
        AppText { text: modelData.label; size: "caption"; tone: "dim" }
      }
    }
    Item { Layout.fillWidth: true }
    AppText { text: root.running ? "now" : Qt.formatTime(new Date(root.t1 * 1000), "HH:mm:ss"); size: "caption"; tone: "faint" }
  }

  // ---------------------------------------------------------------- deeper checks
  SectionHeader { Layout.fillWidth: true; text: "Deeper checks"; detail: root.pickedApp ? root.pickedApp.name : "" }

  GridLayout {
    Layout.fillWidth: true
    Layout.topMargin: -Theme.gapXs
    columns: root.narrow ? 1 : 3
    columnSpacing: Theme.gridGap
    rowSpacing: Theme.gridGap

    Repeater {
      model: [
        { key: "hitch", title: "Hitch tracking", glyph: Model.Glyph.chart,
          text: "60 seconds of frame-by-frame timing: every frame that took longer than two refreshes shows up as a hitch on the charts. Heavy, so it stops by itself." },
        { key: "launch", title: "Profile launch", glyph: Model.Glyph.rocket,
          text: "Quits and relaunches the app, then times loading, static initializers and the first frame. Loader timing needs your own app." },
        { key: "leaks", title: "Check for leaks", glyph: Model.Glyph.memory,
          text: "Scans the running app's memory for objects nothing points to any more. The app pauses for a few seconds. Your own apps only." }
      ]
      // The three columns share the row's height; the filler pins each button to the bottom, so
      // the buttons line up however long the text above them is.
      Card {
        id: check
        required property var modelData
        readonly property bool isHitch: modelData.key === "hitch"
        // why a button can't be pressed, shown next to it (not only in a tooltip)
        readonly property string why: !root.svc.connected ? "" : !root.pickedApp ? "Pick an app first"
                                      : isHitch && !root.running ? "Start measuring first" : ""
        Layout.fillWidth: true
        Layout.preferredWidth: 1      // equal columns, whatever their text
        Layout.fillHeight: true
        Layout.alignment: Qt.AlignTop
        padding: Theme.tilePadding
        contentSpacing: Theme.gapMd
        title: check.modelData.title
        glyph: check.modelData.glyph
        glyphBadge: true
        glyphColor: check.modelData.key === "hitch" ? Theme.success : check.modelData.key === "launch" ? Theme.blue : Theme.magenta
        AppText { Layout.fillWidth: true; wrapMode: Text.Wrap; size: "small"; tone: "dim"; text: check.modelData.text }
        Item { Layout.fillHeight: true; visible: !root.narrow }
        RowLayout {
          Layout.fillWidth: true
          spacing: Theme.buttonGap
          ActionButton {
            compact: true
            text: check.isHitch ? (root.hitching ? "Tracking… " + Math.max(0, Math.round(root.sess.hitchTracking.until - root.nowMs / 1000)) + " s" : "Track hitches")
                : check.modelData.key === "launch" ? "Profile launch" : "Check for leaks"
            busy: check.modelData.key === "launch" ? root.profiling : check.modelData.key === "leaks" ? root.leaking : false
            disabled: !(root.svc.connected && !!root.pickedApp && (!check.isHitch || (root.running && !root.hitching && !!root.sess.pid)))
            tooltip: check.why
            onClicked: check.isHitch ? root.trackHitches() : check.modelData.key === "launch" ? root.profileLaunch() : root.checkLeaks()
          }
          AppText { Layout.fillWidth: true; visible: check.why !== ""; text: check.why; size: "small"; tone: "faint"; elide: Text.ElideRight }
        }
      }
    }
  }

  ErrorState { Layout.fillWidth: true; visible: !!root.profileError; banner: true; app: root.app; error: root.profileError; title: "Launch profile failed" }
  ErrorState { Layout.fillWidth: true; visible: !!root.leakError; banner: true; app: root.app; error: root.leakError; title: "Leak check failed" }

  // launch profile result: the phases as proportional bars (one series, one hue)
  Card {
    id: launchCard
    Layout.fillWidth: true
    visible: !!root.profile
    title: "Launch of " + (root.profile ? root.profile.name : "")
    subtitle: root.profile ? root.profile.verdict : ""
    glyph: Model.Glyph.rocket
    actions: [ IconButton { glyph: Model.Glyph.close; tooltip: "Hide"; onClicked: root.profile = null } ]
    readonly property real maxMs: {
      var m = 1, ph = root.profile ? root.profile.phases : []
      for (var i = 0; i < ph.length; i++) m = Math.max(m, ph[i].ms)
      return m
    }
    Repeater {
      model: root.profile ? root.profile.phases : []
      RowLayout {
        id: phaseRow
        required property var modelData
        Layout.fillWidth: true
        spacing: Theme.gapMd
        AppText { Layout.preferredWidth: Style.space(300); text: modelData.name; size: "small"; tone: "dim"; elide: Text.ElideRight }
        Item {
          Layout.fillWidth: true
          implicitHeight: Style.space(8)
          Rectangle {
            width: Math.max(Style.space(2), parent.width * phaseRow.modelData.ms / launchCard.maxMs)
            height: parent.height
            radius: Style.space(2)
            color: Commons.Color.accent
          }
        }
        AppText { Layout.preferredWidth: Style.space(70); horizontalAlignment: Text.AlignRight; text: Math.round(modelData.ms) + " ms"; size: "small"; font.features: { "tnum": 1 } }
      }
    }
    AppText {
      Layout.fillWidth: true; wrapMode: Text.Wrap; size: "small"; tone: "faint"
      visible: !!root.profile && !!root.profile.note
      text: root.profile && root.profile.note ? root.profile.note : ""
    }
  }

  Card {
    Layout.fillWidth: true
    visible: !!root.leakReport
    title: root.leakReport ? (root.leakReport.leakCount ? Model.plural(root.leakReport.leakCount, "leak") + " in " + root.leakReport.name : "No leaks in " + root.leakReport.name) : ""
    subtitle: root.leakReport ? "Scanned in " + root.leakReport.seconds + " s" : ""
    glyph: Model.Glyph.memory
    glyphColor: root.leakReport && root.leakReport.leakCount ? Theme.warn : Theme.success
    actions: [ IconButton { glyph: Model.Glyph.close; tooltip: "Hide"; onClicked: root.leakReport = null } ]
    AppText { Layout.fillWidth: true; wrapMode: Text.Wrap; text: root.leakReport ? root.leakReport.verdict : "" }
    Repeater {
      model: root.leakReport && root.leakReport.leaks ? root.leakReport.leaks : []
      RowLayout {
        required property var modelData
        Layout.fillWidth: true
        AppText { Layout.fillWidth: true; text: modelData.type; size: "small" }
        AppText { text: Model.plural(modelData.count, "object") + ", " + Model.formatBytes(modelData.bytes); size: "small"; tone: "dim"; font.features: { "tnum": 1 } }
      }
    }
    RowLayout {
      visible: !!root.leakReport && !!root.leakReport.memgraphPath
      spacing: Theme.gapMd
      ActionButton {
        compact: true; glyph: Model.Glyph.folderOpen; text: "Show the memory graph"
        onClicked: root.app.showInFolder(root.leakReport.memgraphPath)
      }
      AppText { size: "small"; tone: "faint"; text: "Open the .memgraph in Xcode or with leaks on a Mac for sizes and stacks." }
    }
  }
}
