import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Logs page › Build logs tab (logs slice): build history on the left; the selected build's
// summary, problems (parsed from its saved log) and full log on the right.
Item {
  id: root
  required property var app
  readonly property var svc: app.logs
  readonly property var builds: svc.builds || []
  // Newest first (the cursor indexes this), then split into day groups for the list.
  readonly property var ordered: builds.slice().sort(function(a, b) { return (b.time || 0) - (a.time || 0) })
  // Names whose builds come from more than one folder (a copy of an app elsewhere): those rows name the folder.
  readonly property var sharedNames: Model.sharedNames(builds.map(function(b) { return { name: b.name || b.project, path: b.path } }))

  property int cursor: 0
  property var selected: null
  property string logText: ""
  property bool logLoading: false
  property var logError: null
  property var diagnostics: []
  property bool logTruncated: false

  function keyOf(b) { return b ? (b.logFile || (b.path + ":" + b.time)) : "" }

  function moveCursor(d) {
    if (!ordered.length) return false
    cursor = Math.max(0, Math.min(ordered.length - 1, cursor + d))
    open(ordered[cursor])
    list.positionViewAtIndex(rowOf(cursor), ListView.Contain)
    return true
  }

  function open(b) {
    if (!b) return
    if (keyOf(b) === keyOf(selected) && (logText !== "" || logLoading)) return
    selected = b
    for (var i = 0; i < ordered.length; i++) if (keyOf(ordered[i]) === keyOf(b)) cursor = i
    logText = ""; logError = null; logTruncated = false
    // Newer builds.json entries carry the helper's own parsed problems; older ones get re-parsed from the log.
    var stored = Array.isArray(b.diagnostics) ? b.diagnostics.filter(function(d) { return d && d.severity !== "note" }) : null
    diagnostics = stored || []
    logLoading = true
    var want = keyOf(b)
    svc.loadBuildLog(b, function(ok, d) {
      // root is null when the tab was destroyed while the log loaded (a page load started over)
      if (!root || keyOf(root.selected) !== want) return
      root.logLoading = false
      if (!ok) { root.logError = d; return }
      root.logText = String(d.text || "")
      root.logTruncated = d.truncated === true
      if (!stored) root.diagnostics = svc.parseDiagnostics(root.logText)
    })
  }

  onOrderedChanged: {
    if (!ordered.length) { selected = null; return }
    var k = keyOf(selected)
    for (var i = 0; i < ordered.length; i++) if (keyOf(ordered[i]) === k) { cursor = i; return }
    Qt.callLater(function() { root.open(root.ordered[0]) })
  }
  Component.onCompleted: if (ordered.length) open(ordered[0])

  // ---------------------------------------------------------------- day groups (as the Crashes tab)
  function groupOf(b) {
    var d = new Date(); d.setHours(0, 0, 0, 0)
    var today = d.getTime() / 1000
    if (b.time >= today) return "Today"
    if (b.time >= today - 86400) return "Yesterday"
    if (b.time >= today - 6 * 86400) return "This week"
    return "Earlier"
  }
  function timeOf(b) {
    var d = new Date(b.time * 1000), g = groupOf(b)
    if (g === "Today" || g === "Yesterday") return d.toLocaleString(Qt.locale(), "HH:mm")
    if (g === "This week") return d.toLocaleString(Qt.locale(), "ddd HH:mm")
    return d.toLocaleString(Qt.locale(), "d MMM")
  }
  readonly property var rows: {
    var out = [], last = "", head = null
    for (var i = 0; i < ordered.length; i++) {
      var g = groupOf(ordered[i])
      if (g !== last) { head = { head: true, label: g, count: 0, first: out.length === 0 }; out.push(head); last = g }
      head.count++
      out.push({ head: false, build: ordered[i], at: i })
    }
    return out
  }
  function rowOf(at) {
    for (var i = 0; i < rows.length; i++) if (!rows[i].head && rows[i].at === at) return i
    return -1
  }
  TextMetrics { id: timeCol; font.family: Style.font.family; font.pixelSize: Style.font.bodySmall; text: "Wed 00:00" }

  function resultLevel(b) { return b.result === "ok" ? "ok" : b.result === "cancelled" ? "info" : "error" }
  function resultText(b) { return b.result === "ok" ? "Succeeded" : b.result === "cancelled" ? "Cancelled" : "Failed" }
  function countsText(b) {
    var parts = []
    if (b.errors) parts.push(Model.plural(b.errors, "error"))
    if (b.warnings) parts.push(Model.plural(b.warnings, "warning"))
    return parts.join(", ")
  }
  // The build's folder ("~/Projects/App") when another folder has builds under the same name, else "".
  function folderText(b) {
    return b && root.sharedNames[b.name || b.project] === true ? Model.tildePath(b.path, root.app.home) : ""
  }
  // Each part keeps its words together (no-break spaces), so a wrapped line breaks only at the dots.
  function metaText(b) {
    if (!b) return ""
    return [folderText(b), svc.buildKindLabel(b.kind, b), b.config === "release" ? "Release" : "Debug", "took " + Model.formatDuration(b.duration),
            new Date(b.time * 1000).toLocaleString(Qt.locale(), "d MMM, HH:mm")]
      .filter(function(p) { return p !== "" })
      .map(function(p) { return String(p).replace(/ /g, "\u00a0") }).join(" · ")
  }
  function logLines(text) {
    var ls = String(text || "").replace(/\x1b\[[0-9;?]*[ -\/]*[@-~]/g, "").split("\n")
    if (ls.length && ls[ls.length - 1] === "") ls.pop()
    return ls
  }

  // ---------------------------------------------------------------- empty
  EmptyState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(520))
    visible: root.builds.length === 0
    glyph: Model.Glyph.hammer
    title: "No builds yet"
    text: "Every build you start from Projects is saved here with its full log and any errors, so you can look back at it later."
    actionText: "Go to Projects"; actionGlyph: Model.Glyph.hammer
    onAction: root.app.nav("projects")
  }

  // ---------------------------------------------------------------- list | divider | detail (as the Crashes tab)
  RowLayout {
    anchors.fill: parent
    spacing: Theme.gapXl
    visible: root.builds.length > 0

    // ---- history, by day. Wider than its slot by the rows' side insets, so the badges and the time
    // column sit on the slot's edges (the page's left edge) while the hover wash bleeds past them.
    Item {
      Layout.fillWidth: false
      Layout.preferredWidth: Math.max(Style.space(260), Math.min(Style.space(380), root.width * 0.32))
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
          height: isHead ? head.implicitHeight + (modelData.first ? 0 : Theme.gapLg) + Theme.gapMd : brow.height

          SectionHeader {
            id: head
            visible: entry.isHead
            x: Theme.rowPadX
            y: entry.modelData.first ? 0 : Theme.gapLg
            width: parent.width - Theme.rowPadX * 2
            text: entry.isHead ? entry.modelData.label : ""
            badge: entry.isHead ? entry.modelData.count : ""
            badgeLevel: "quiet"
          }
          ListRow {
            id: brow
            visible: !entry.isHead
            bleed: true        // content inset rowPadX on both sides: on the column edges here
            readonly property var b: entry.isHead ? null : entry.modelData.build
            width: parent.width
            height: Theme.rowHeight + Theme.gapSm * 2
            glyphBadge: true
            glyph: b ? Model.levelGlyph(root.resultLevel(b)) : ""
            glyphColor: b ? Theme.levelColor(root.resultLevel(b)) : Theme.dim
            title: b ? (b.name || b.project || "Build") : ""
            // The badge already says succeeded/failed; the folder (when another folder's builds share the
            // name), kind and duration on one line; the time in the right-hand column.
            subtitle: b ? [root.folderText(b), root.svc.buildKindLabel(b.kind, b), Model.formatDuration(b.duration)].filter(function(s) { return s !== "" }).join(" · ") : ""
            // a build that worked but left warnings: a warn dot by the name (the detail lists them)
            badgeLevel: b && b.result === "ok" && b.warnings ? "warn" : ""
            hasCursor: !entry.isHead && root.cursor === entry.modelData.at
            current: !!b && root.keyOf(root.selected) === root.keyOf(b)
            onHovered: function(h) { if (h && !entry.isHead) root.cursor = entry.modelData.at }
            onClicked: if (b) root.open(b)
            trailing: [
              AppText {
                width: Math.ceil(timeCol.advanceWidth)
                horizontalAlignment: Text.AlignRight
                text: brow.b ? root.timeOf(brow.b) : ""
                size: "small"; tone: "faint"
              }
            ]
          }
        }
      }
    }

    Rectangle { Layout.fillHeight: true; implicitWidth: Style.spacing.hairline; color: Theme.hairline }

    // ---- detail
    ColumnLayout {
      id: detail
      // A narrow pane (small window): Rebuild shows only its icon and the log toolbar takes two rows.
      readonly property bool narrow: width < Style.space(560)
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumWidth: 0          // the pane shrinks with the window; its rows elide and wrap instead
      spacing: Theme.gapLg
      visible: !!root.selected

      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.buttonGap
        ColumnLayout {
          Layout.fillWidth: true
          Layout.minimumWidth: 0
          Layout.rightMargin: Theme.gapMd       // with the button gap: 16 px from the title to the buttons
          spacing: Theme.gapXxs
          RowLayout {
            Layout.fillWidth: true
            spacing: Theme.gapMd
            AppText {
              id: detailTitle
              Layout.fillWidth: true
              // Shrinks (elided) in a narrow pane but never grows past the name, so the pill stays next to it.
              // (TextMetrics: an elided Text's own implicitWidth follows the elided text.)
              Layout.preferredWidth: Math.ceil(titleMetrics.advanceWidth) + 1
              Layout.maximumWidth: Layout.preferredWidth
              text: root.selected ? (root.selected.name || root.selected.project) : ""
              size: "title"; strong: true; elide: Text.ElideRight
              TextMetrics { id: titleMetrics; font: detailTitle.font; text: detailTitle.text }
            }
            StatusPill { visible: !!root.selected && !detail.narrow; dot: true; compact: true; level: root.selected ? root.resultLevel(root.selected) : "info"; text: root.selected ? root.resultText(root.selected) : "" }
            Item { Layout.fillWidth: true }
          }
          AppText {
            Layout.fillWidth: true
            visible: !detail.narrow
            text: root.metaText(root.selected)
            size: "small"; tone: "dim"; elide: Text.ElideRight
          }
        }
        IconButton { glyph: Model.Glyph.copy; tooltip: "Copy the log"; enabled: root.logText !== ""
          onClicked: root.svc.copyText(root.logText, function(ok) { root.app.toast(ok ? "Copied the build log" : "Couldn't copy", ok ? "ok" : "error") }) }
        IconButton { glyph: Model.Glyph.openExternal; tooltip: "Open the log in your editor"; enabled: !!root.selected && !!root.selected.logFile && !!root.app.projects
          onClicked: root.app.projects.openBuildLog(root.selected.logFile) }
        ActionButton {
          text: detail.narrow ? "" : "Rebuild"; glyph: Model.Glyph.hammer; kind: "primary"
          enabled: !!root.selected && !(root.app.projects && root.app.projects.building)
          tooltip: detail.narrow ? "Rebuild: run this build again in Projects" : "Run this build again in Projects"
          onClicked: root.svc.rebuild(root.selected)
        }
      }

      // A narrow pane gives the title the header row to itself (with the buttons); the result pill
      // and the details move to a full-width row below it, the details wrapping instead of eliding.
      RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: Theme.gapXxs - Theme.gapLg   // as close to the title as the wide header's meta line
        visible: detail.narrow && !!root.selected
        spacing: Theme.gapMd
        StatusPill {
          id: narrowPill
          dot: true; compact: true
          Layout.alignment: Qt.AlignTop
          level: root.selected ? root.resultLevel(root.selected) : "info"
          text: root.selected ? root.resultText(root.selected) : ""
        }
        AppText {
          id: narrowMeta
          Layout.fillWidth: true
          Layout.alignment: Qt.AlignTop
          topPadding: Math.max(0, (narrowPill.implicitHeight - narrowMetaLine.height) / 2)   // first line centred on the pill
          text: root.metaText(root.selected)
          size: "small"; tone: "dim"; wrapMode: Text.Wrap
          FontMetrics { id: narrowMetaLine; font: narrowMeta.font }
        }
      }

      ErrorState {
        Layout.fillWidth: true
        visible: !!root.selected && root.selected.result === "failed" && !!root.selected.errorMessage
        app: root.app
        message: root.selected && root.selected.errorMessage ? root.selected.errorMessage : ""
        banner: true; bleed: true
        showRetry: false
      }

      // ---- problems
      ColumnLayout {
        Layout.fillWidth: true
        visible: root.diagnostics.length > 0
        spacing: Theme.gapMd
        SectionHeader { Layout.fillWidth: true; text: "Problems"; badge: root.diagnostics.length; badgeLevel: "quiet" }
        ListView {
          Layout.fillWidth: true
          // The list spans its rows' bleed (Layout margins don't reach ListView delegates), so their glyphs
          // and open-in-editor marks sit on the pane's edges and the clip doesn't cut their hover wash.
          Layout.leftMargin: -Theme.rowPadX
          Layout.rightMargin: -Theme.rowPadX
          Layout.preferredHeight: Math.min(contentHeight, Style.space(200))
          clip: true
          model: root.diagnostics
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
          delegate: BuildDiagnosticRow {
            required property var modelData
            width: ListView.view.width
            bleed: true
            diag: modelData
            projectPath: root.selected ? root.selected.path : ""
            app: root.app
            onClicked: {
              var p = root.svc.projectFor(root.selected) || { path: root.selected.path, name: root.selected.name }
              if (root.app.projects) root.app.projects.openInEditor(p, modelData.file, modelData.line, modelData.col)
            }
          }
        }
      }

      LoadingState { Layout.fillWidth: true; visible: root.logLoading; text: "Opening the build log…" }
      ErrorState {
        Layout.fillWidth: true
        visible: !!root.logError
        app: root.app
        error: root.logError
        banner: true; bleed: true
        showRetry: false
      }

      // ---- log toolbar (two rows in a narrow pane: the filter, then the level chips and the line count)
      GridLayout {
        Layout.fillWidth: true
        visible: !root.logLoading && !root.logError && root.logText !== ""
        columns: detail.narrow ? 2 : 4
        columnSpacing: Theme.buttonGap
        rowSpacing: Theme.buttonGap
        FilterField {
          id: logFilter
          Layout.fillWidth: true
          Layout.columnSpan: detail.narrow ? 2 : 1
          Layout.minimumWidth: Style.space(140)
          Layout.maximumWidth: detail.narrow ? Number.POSITIVE_INFINITY : Style.space(300)
          placeholder: "Filter this log"
        }
        ButtonGroupLite {
          id: logLevel
          options: [{ value: "", label: "All" }, { value: "warn", label: "Warnings" }, { value: "error", label: "Errors" }]
          onPicked: function(v) { value = v }
        }
        Item { Layout.fillWidth: true; visible: !detail.narrow }
        AppText {
          Layout.fillWidth: detail.narrow
          horizontalAlignment: Text.AlignRight
          text: buildLog.shownCount === buildLog.count ? Model.plural(buildLog.count, "line") : buildLog.shownCount + " of " + buildLog.count
          size: "small"; tone: "faint"; elide: Text.ElideRight
        }
      }

      LogView {
        id: buildLog
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: !root.logLoading && !root.logError
        showToolbar: false
        filter: logFilter.text
        levelFilter: logLevel.value
        showMeta: false
        lines: root.logLines(root.logText)
        emptyText: "This build didn't write anything."
        onCopiedAll: function(n) { root.app.toast("Copied " + n + " lines", "ok") }
        onLineCopied: function(t) { root.app.toast("Copied the line", "ok") }
      }
    }
  }
}
