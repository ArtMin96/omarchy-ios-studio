import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Logs page › Crashes tab (logs slice): crash reports on the iPhone, newest first and grouped by day, and a
// viewer with a parsed summary card followed by the full report. List and report sit either side of a
// hairline divider with the same gap on both sides; the list's glyphs, group headers and the scope picker
// share the page's left edge (the rows' hover wash bleeds into the margin by Theme.rowPadX).
Item {
  id: root
  required property var app
  readonly property var svc: app.logs

  property string scope: ""               // "mine" | "all"; "" = pick automatically
  property int cursor: 0
  property string selectedName: ""
  readonly property bool ownAny: svc.crashes.some(function(c) { return svc.isOwn(c) })
  readonly property string effScope: scope !== "" ? scope : (ownAny ? "mine" : "all")

  readonly property var shown: {
    var out = []
    for (var i = 0; i < svc.crashes.length; i++) {
      var c = svc.crashes[i]
      if (effScope === "mine" && !svc.isOwn(c)) continue
      out.push(c)
    }
    return out
  }
  readonly property var selected: {
    for (var i = 0; i < shown.length; i++) if (shown[i].name === selectedName) return shown[i]
    return null
  }

  function moveCursor(d) {
    if (!shown.length) return false
    cursor = Math.max(0, Math.min(shown.length - 1, cursor + d))
    open(shown[cursor])
    list.positionViewAtIndex(rowOf(cursor), ListView.Contain)
    return true
  }
  function copyReport() { report.copy() }
  function open(c) {
    if (!c) return
    selectedName = c.name
    for (var i = 0; i < shown.length; i++) if (shown[i].name === c.name) cursor = i
    report.load(c)
  }
  onShownChanged: if (!selected && shown.length && selectedName === "") Qt.callLater(function() { root.open(root.shown[0]) })

  function titleOf(c) {
    if (c.kind === "jetsam") return "Out of memory"
    return c.process || c.file
  }
  function glyphOf(c) {
    if (c.kind === "jetsam" || c.kind === "resource") return Model.Glyph.memory
    if (c.kind === "hang") return Model.Glyph.timer
    return Model.Glyph.crash
  }

  // ---------------------------------------------------------------- day groups
  // The list is newest first, so grouping by day keeps `shown`'s order (the cursor indexes `shown`).
  function groupOf(c) {
    var d = new Date(); d.setHours(0, 0, 0, 0)
    var today = d.getTime() / 1000
    if (c.ts >= today) return "Today"
    if (c.ts >= today - 86400) return "Yesterday"
    if (c.ts >= today - 6 * 86400) return "This week"
    return "Earlier"
  }
  // The right-hand time column: the clock time for today and yesterday, the weekday this week, else the date.
  function timeOf(c) {
    var d = new Date(c.ts * 1000), g = groupOf(c)
    if (g === "Today" || g === "Yesterday") return d.toLocaleString(Qt.locale(), "HH:mm")
    if (g === "This week") return d.toLocaleString(Qt.locale(), "ddd HH:mm")
    return d.toLocaleString(Qt.locale(), "d MMM")
  }
  // Display rows: a header per group, then its crashes (`at` = the crash's index in `shown`).
  readonly property var rows: {
    var out = [], last = "", head = null
    for (var i = 0; i < shown.length; i++) {
      var g = groupOf(shown[i])
      if (g !== last) { head = { head: true, label: g, count: 0, first: out.length === 0 }; out.push(head); last = g }
      head.count++
      out.push({ head: false, crash: shown[i], at: i })
    }
    return out
  }
  function rowOf(at) {
    for (var i = 0; i < rows.length; i++) if (!rows[i].head && rows[i].at === at) return i
    return -1
  }
  TextMetrics { id: timeCol; font.family: Style.font.family; font.pixelSize: Style.font.bodySmall; text: "Wed 00:00" }

  // ---------------------------------------------------------------- states
  LoadingState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(420))
    visible: svc.crashStatus === "loading" && svc.crashes.length === 0
    text: "Reading crash reports from " + svc.deviceName + "…"
    detail: "This can take a few seconds the first time."
  }
  ErrorState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(520))
    visible: svc.crashStatus === "error" && svc.crashes.length === 0
    app: root.app
    error: svc.crashError
    title: "Couldn't read crash reports"
    onRetry: svc.refreshCrashes()
  }
  EmptyState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(520))
    visible: !svc.deviceConnected && svc.crashes.length === 0
    glyph: Model.Glyph.phone
    title: "Connect your iPhone to see crash reports"
    text: "When one of your apps crashes, iPhone keeps a report. iOS Studio reads it and shows what went wrong."
    actionText: "Go to iPhone"; actionGlyph: Model.Glyph.phone
    onAction: root.app.nav("device")
  }
  EmptyState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(520))
    visible: svc.crashStatus === "ready" && root.shown.length === 0
    glyph: Model.Glyph.checkCircle
    level: "ok"
    title: root.effScope === "mine" && svc.crashes.length ? "None of your apps crashed" : "No crash reports"
    text: root.effScope === "mine" && svc.crashes.length
      ? "Your iPhone has " + Model.plural(svc.crashes.length, "report") + " from other apps and the system."
      : "Nothing has crashed on " + svc.deviceName + " lately. Reports show up here on their own."
    actionText: root.effScope === "mine" && svc.crashes.length ? "Show all reports" : "Check again"
    actionGlyph: root.effScope === "mine" && svc.crashes.length ? Model.Glyph.eye : Model.Glyph.refresh
    actionKind: "secondary"
    onAction: root.effScope === "mine" && svc.crashes.length ? root.scope = "all" : svc.refreshCrashes()
  }

  // ---------------------------------------------------------------- list | divider | report
  RowLayout {
    anchors.fill: parent
    spacing: Theme.gapXl
    visible: root.shown.length > 0

    ColumnLayout {
      Layout.fillWidth: false
      // ~a third of the tab, so the report keeps most of the room
      Layout.preferredWidth: Math.max(Style.space(260), Math.min(Style.space(380), root.width * 0.32))
      Layout.fillHeight: true
      spacing: Theme.gapLg

      RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.controlHeight
        spacing: Theme.buttonGap
        ButtonGroupLite {
          options: [{ value: "mine", label: "My apps" }, { value: "all", label: "All reports" }]
          value: root.effScope
          onPicked: function(v) { root.scope = v }
        }
        Item { Layout.fillWidth: true }
        IconButton {
          glyph: Model.Glyph.refresh; tooltip: "Check for new reports"
          busy: svc.crashResource.busy
          enabled: svc.deviceConnected
          onClicked: svc.refreshCrashes()
        }
      }

      // The ListView is wider than the column by the rows' side insets, so row content (glyph badge, time
      // column) lands exactly on the column's edges while the hover wash bleeds past them.
      Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
          id: list
          x: -Theme.rowPadX
          width: parent.width + Theme.rowPadX * 2
          height: parent.height
          clip: true
          model: root.rows
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
          delegate: Item {
            id: entry
            required property var modelData
            readonly property bool isHead: modelData.head === true
            width: ListView.view.width
            height: isHead ? head.implicitHeight + (modelData.first ? 0 : Theme.gapLg) + Theme.gapMd : crow.height

            SectionHeader {
              id: head
              visible: entry.isHead
              x: Theme.rowPadX
              y: entry.modelData.first ? 0 : Theme.gapLg
              width: parent.width - Theme.rowPadX * 2
              text: entry.isHead ? entry.modelData.label : ""
              trailing: [ Badge { quiet: true; text: entry.isHead ? String(entry.modelData.count) : "" } ]
            }
            ListRow {
              id: crow
              visible: !entry.isHead
              bleed: true        // content inset rowPadX on both sides: on the column edges here
              readonly property var c: entry.isHead ? null : entry.modelData.crash
              width: parent.width
              height: Theme.rowHeight + Theme.gapSm * 2
              glyphBadge: true
              glyph: c ? root.glyphOf(c) : ""
              glyphColor: c && svc.isOwn(c) ? Theme.error : Theme.dim
              readonly property bool isNew: !!crow.c && root.svc.isNew(crow.c)
              title: crow.c ? root.titleOf(crow.c) : ""
              badgeLevel: crow.isNew ? "warn" : ""      // a new report: a dot 6 px after the name
              subtitle: c ? svc.exceptionText(c) : ""
              hasCursor: !entry.isHead && root.cursor === entry.modelData.at
              current: !!c && root.selectedName === c.name
              onHovered: function(h) { if (h && !entry.isHead) root.cursor = entry.modelData.at }
              onClicked: if (c) root.open(c)
              trailing: [
                AppText {
                  width: Math.ceil(timeCol.advanceWidth)
                  horizontalAlignment: Text.AlignRight
                  text: crow.c ? root.timeOf(crow.c) : ""
                  size: "small"; tone: "faint"
                }
              ]
            }
          }
        }
      }
    }

    Rectangle { Layout.fillHeight: true; implicitWidth: Style.spacing.hairline; color: Theme.hairline }

    CrashReportView {
      id: report
      Layout.fillWidth: true
      Layout.fillHeight: true
      app: root.app
      item: root.selected
    }
  }
}
