import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Logs page › Device log tab (logs slice). Toolbar (start/stop, app, level, search, pause,
// copy, export, clear), a status line, and the live list. Empty states when there's no phone.
Item {
  id: root
  required property var app
  readonly property var svc: app.logs
  readonly property alias view: logView
  readonly property alias search: searchField

  readonly property bool ready: svc.deviceApi && !svc.deviceNeedsSetup && svc.deviceConnected

  // ---- actions (also used by the page's keys)
  function copySelected() {
    var t = logView.selectedText()
    if (t === "") { copyVisible(); return }
    svc.copyText(t, function(ok) { root.app.toast(ok ? "Copied the line" : "Couldn't copy", ok ? "ok" : "error") })
  }
  function copyVisible() {
    var n = logView.shownCount
    if (n === 0) { root.app.toast("Nothing to copy yet"); return }
    svc.copyText(logView.visibleText(), function(ok) { root.app.toast(ok ? "Copied " + n + " lines" : "Couldn't copy", ok ? "ok" : "error") })
  }
  function exportVisible() {
    var n = logView.shownCount
    if (n === 0) { root.app.toast("Nothing to export yet"); return }
    var path = svc.downloadsDir + "/iphone-log-" + svc.stamp() + ".txt"
    svc.writeFile(path, logView.visibleText() + "\n", function(ok) {
      root.app.toast(ok ? "Saved " + n + " lines to " + svc.prettyPath(path) : "Couldn't save the log", ok ? "ok" : "error", { timeout: 6000 })
    })
  }
  function togglePause() { logView.paused = !logView.paused; if (!logView.paused) logView.jumpToLatest() }

  Connections {
    target: root.svc
    function onEntries(batch) { logView.push(batch) }
    function onCleared() { logView.clear() }
  }

  readonly property var processOptions: {
    var opts = [{ value: "", label: "All processes" }]
    var own = svc.ownApps
    if (own.length > 1) opts.push({ value: "__mine", label: "All my apps" })
    for (var i = 0; i < own.length; i++) opts.push({ value: own[i].process, label: own[i].name })
    var cur = svc.effectiveProcess
    if (cur !== "" && cur !== "__mine" && !opts.some(function(o) { return o.value === cur })) opts.push({ value: cur, label: cur })
    return opts
  }

  readonly property var levelOptions: [
    { value: "debug", label: "Everything (debug)" },
    { value: "info", label: "Info and up" },
    { value: "default", label: "Default and up" },
    { value: "error", label: "Errors and faults" },
    { value: "fault", label: "Faults only" }
  ]

  readonly property bool live: svc.streaming || svc.starting
  // The empty box has its own Start while the log is stopped: one primary button on screen at a time.
  readonly property bool idleEmpty: !live && logView.count === 0

  ColumnLayout {
    anchors.fill: parent
    spacing: Theme.gapLg
    visible: root.ready

    // ---- toolbar: every control at Theme.controlHeight, 8 px apart. A narrow window keeps the controls and the
    // tools on the first row and gives the search the whole second row.
    GridLayout {
      id: bar
      readonly property bool narrow: root.width < Style.space(820)
      Layout.fillWidth: true
      columns: 5
      columnSpacing: Theme.buttonGap
      rowSpacing: Theme.buttonGap

      ActionButton {
        Layout.row: 0; Layout.column: 0
        text: root.live ? "Stop" : "Start"
        glyph: root.live ? Model.Glyph.stop : Model.Glyph.play
        kind: root.live ? "danger" : (root.idleEmpty ? "secondary" : "primary")
        busy: root.svc.starting || root.svc.stopping
        tooltip: root.svc.streaming ? "Stop reading the iPhone's log (s)" : "Read the iPhone's log live (s)"
        onClicked: root.live ? root.svc.stop() : root.svc.start()
      }
      AppSelect {
        Layout.row: 0; Layout.column: 1
        showLabel: false
        Layout.preferredWidth: Style.space(190)
        Layout.fillWidth: bar.narrow
        value: root.svc.effectiveProcess
        options: root.processOptions
        onChanged: function(v) { root.svc.setProcess(v) }
      }
      AppSelect {
        showLabel: false
        Layout.row: 0; Layout.column: 2
        Layout.preferredWidth: Style.space(170)
        value: root.svc.levelFilter
        options: root.levelOptions
        onChanged: function(v) { root.svc.setLevel(v) }
      }
      FilterField {
        id: searchField
        Layout.row: bar.narrow ? 1 : 0; Layout.column: bar.narrow ? 0 : 3
        Layout.columnSpan: bar.narrow ? 4 : 1
        // narrow: exactly the bar's width and no stretch, so the empty columns it spans stay closed on row 1
        Layout.fillWidth: !bar.narrow
        Layout.preferredWidth: bar.narrow ? bar.width : -1
        Layout.minimumWidth: Style.space(140)
        placeholder: "Search the log"
      }
      // The view's tools as one cluster: compact round buttons in a quiet pill track, as tall as the fields.
      Rectangle {
        Layout.row: 0; Layout.column: bar.narrow ? 3 : 4     // narrow: right after the level (no empty column between)
        implicitWidth: tools.implicitWidth + Theme.gapXxs * 2
        implicitHeight: Theme.controlHeight
        radius: height / 2
        color: Theme.trackSubtle
        border.width: Style.normalBorderWidth
        border.color: Theme.hairline
        Row {
          id: tools
          anchors.centerIn: parent
          spacing: Theme.gapXxs
          IconButton {
            compact: true
            glyph: logView.paused ? Model.Glyph.play : Model.Glyph.pause
            checked: logView.paused
            tooltip: logView.paused ? "Resume (Space)" : "Pause the view (Space)"
            onClicked: root.togglePause()
          }
          IconButton { compact: true; glyph: Model.Glyph.copy; tooltip: logView.selectedSeq >= 0 ? "Copy the selected line (c)" : "Copy visible lines (c)"; onClicked: root.copySelected() }
          IconButton { compact: true; glyph: Model.Glyph.export; tooltip: "Export visible lines to Downloads"; onClicked: root.exportVisible() }
          IconButton { compact: true; glyph: Model.Glyph.broom; tooltip: "Clear"; onClicked: root.svc.clear() }
        }
      }
    }

    // ---- live list
    LogSyslogView {
      id: logView
      Layout.fillWidth: true
      Layout.fillHeight: true
      query: searchField.text.trim()
      minLevel: root.svc.levelFilter
      processes: root.svc.processList
      emptyGlyph: root.svc.syslogError ? Model.Glyph.error : root.live ? Model.Glyph.console : Model.Glyph.play
      emptyLevel: root.svc.syslogError && !root.live ? "error" : ""
      emptyTitle: root.svc.starting ? "Starting…"
                : root.svc.streaming ? "Waiting for log lines…"
                : root.svc.syslogError ? "The log stopped" : "Not streaming"
      emptyText: root.svc.streaming
        ? (root.svc.processList.length ? "Nothing from " + root.svc.processList.join(", ") + " yet. Open the app on your iPhone, or pick All processes." : "Lines appear here as your iPhone writes them.")
        : root.svc.starting ? "Connecting to " + root.svc.deviceName + "'s log."
        : (root.svc.syslogError ? Model.errorMessage(root.svc.syslogError) : "Start reads " + root.svc.deviceName + "'s log live, filtered to the app and level you pick above.")
      emptyActionText: root.live ? "" : (root.svc.syslogError ? "Start again" : "Start")
      emptyActionGlyph: Model.Glyph.play
      onEmptyAction: root.svc.start()
      onCopyRequested: root.copySelected()
    }

    // ---- status line: state pill and line count on the left, the keep-streaming switch on the right
    RowLayout {
      Layout.fillWidth: true
      Layout.preferredHeight: Theme.controlHeight
      spacing: Theme.gapMd
      StatusPill {
        dot: true
        compact: true
        live: !root.svc.reconnecting && root.svc.streaming && !logView.paused
        level: root.svc.reconnecting ? "warn" : root.svc.streaming ? (logView.paused ? "info" : "busy") : (root.svc.syslogError ? "error" : "info")
        text: root.svc.reconnecting ? "Reconnecting to " + root.svc.deviceName + "…"
            : root.svc.streaming ? (logView.paused ? "Paused · " + logView.pendingCount + " new lines waiting" : "Live from " + root.svc.deviceName)
            : root.svc.starting ? "Starting…" : "Stopped"
      }
      AppText {
        visible: !bar.narrow && logView.count > 0
        text: logView.shownCount === logView.count ? Model.plural(logView.count, "line") : logView.shownCount + " of " + logView.count + " lines"
        size: "small"; tone: "faint"
      }
      AppText {
        visible: root.svc.dropped > 0
        text: root.svc.dropped + " skipped, the phone is too chatty. Pick an app or a higher level to see every line."
        size: "small"; tone: "faint"; elide: Text.ElideRight
        Layout.fillWidth: true
      }
      Item { Layout.fillWidth: true; visible: root.svc.dropped === 0 }
      AppText {
        text: bar.narrow ? "Keep streaming" : "Keep streaming when I leave"
        size: "small"; tone: "dim"
        TapHandler { onTapped: root.svc.setKeepStreaming(!root.svc.keepStreaming) }
      }
      AppSwitch {
        compact: true
        checked: root.svc.keepStreaming
        onToggled: root.svc.setKeepStreaming(!root.svc.keepStreaming)
      }
    }
  }

  // ---- no phone / no tools
  EmptyState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(520))
    visible: !root.ready
    glyph: root.svc.deviceNeedsSetup ? Model.Glyph.toolbox : Model.Glyph.phone
    title: root.svc.deviceNeedsSetup ? "iPhone tools aren't installed yet"
         : !root.svc.deviceApi ? "Starting the iPhone service…"
         : "Connect your iPhone to see its log"
    text: root.svc.deviceNeedsSetup ? "iOS Studio needs a small helper to talk to your iPhone. Setup installs it for you."
        : !root.svc.deviceApi ? "This takes a second."
        : (root.app.device.connection && root.app.device.connection.message ? String(root.app.device.connection.message).replace(/[.…]+$/, "") + ". " : "")
          + "Once your iPhone is connected, its live log shows up here, filtered to your apps."
    actionText: root.svc.deviceNeedsSetup ? "Open Setup" : (root.svc.deviceApi ? "Go to iPhone" : "")
    actionGlyph: root.svc.deviceNeedsSetup ? Model.Glyph.rocket : Model.Glyph.phone
    onAction: root.svc.deviceNeedsSetup ? root.app.openSetupStep("pymobiledevice3") : root.app.nav("device")
  }
}
