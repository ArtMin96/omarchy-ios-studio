import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Live device log list (logs slice). Columns: time · level · process[pid] · message.
// Feed it SyslogEntry batches with `push(batch)`; appends are batched (80 ms) and the buffer
// keeps the last `maxLines`. Client-side filters: `minLevel`, `processes`, `query` (with
// match highlighting). `paused` freezes the view while entries keep buffering.
//
//   LogSyslogView { id: view; query: search.text; minLevel: svc.levelFilter; processes: svc.processList }
//   Connections { target: svc; function onEntries(b) { view.push(b) } }
Rectangle {
  id: root

  property int maxLines: 5000
  property bool follow: true
  property bool paused: false
  property string query: ""
  property string minLevel: "debug"
  property var processes: []
  property string emptyTitle: "Waiting for log lines…"
  property string emptyText: ""
  // The designed empty state (an EmptyState in the middle of the box): its glyph, tint level and an
  // optional action button (emptyAction()).
  property string emptyGlyph: Model.Glyph.console
  property string emptyLevel: ""
  property string emptyActionText: ""
  property string emptyActionGlyph: ""
  signal emptyAction()

  readonly property int count: _count
  readonly property int shownCount: rowModel.count
  readonly property int pendingCount: _pendingCount
  readonly property int selectedRow: _rowOf(selectedSeq)
  property int selectedSeq: -1

  signal copyRequested()

  // The buffers are changed in place (push / splice), never copied per batch: at the phone's
  // ~2000 lines/s a copy of the 5000-line buffer every 80 ms is real work. Their lengths are
  // mirrored into _count / _pendingCount for bindings.
  property var _all: []
  property var _pending: []
  property int _count: 0
  property int _pendingCount: 0
  property int _seq: 0

  readonly property var _rank: ({ debug: 0, info: 1, "default": 2, error: 3, fault: 4 })

  // ---------------------------------------------------------------- feeding
  function _pad(n, w) { var s = String(n); while (s.length < w) s = "0" + s; return s }
  function _time(ts) {
    var d = new Date(ts * 1000)
    return _pad(d.getHours(), 2) + ":" + _pad(d.getMinutes(), 2) + ":" + _pad(d.getSeconds(), 2) + "." + _pad(d.getMilliseconds(), 3)
  }

  function _norm(e) {
    var full = String(e.message === undefined || e.message === null ? "" : e.message)
    var nl = full.indexOf("\n")
    var first = nl >= 0 ? full.substring(0, nl) : full
    if (first.length > 400) first = first.substring(0, 400) + "…"
    root._seq++
    return {
      seq: root._seq, t: _time(Number(e.ts) || Date.now() / 1000), lv: String(e.level || "default"),
      proc: String(e.process || "?"), pid: Number(e.pid) || 0, msg: first, full: full, multi: nl >= 0,
      sub: String(e.subsystem || ""), cat: String(e.category || ""), img: String(e.image || "")
    }
  }

  function push(batch) {
    if (!batch || !batch.length) return
    var pending = root._pending
    for (var i = 0; i < batch.length; i++) pending.push(_norm(batch[i]))
    if (pending.length > root.maxLines) pending.splice(0, pending.length - root.maxLines)
    root._pendingCount = pending.length
    if (!flushTimer.running && !root.paused) flushTimer.start()
  }

  function clear() {
    root._all = []; root._pending = []; root._count = 0; root._pendingCount = 0
    root.selectedSeq = -1
    rowModel.clear()
  }

  function _passes(n) {
    if ((root._rank[n.lv] === undefined ? 2 : root._rank[n.lv]) < (root._rank[root.minLevel] || 0)) return false
    if (root.processes && root.processes.length && root.processes.indexOf(n.proc) < 0) return false
    if (root.query !== "") {
      var q = root.query.toLowerCase()
      if (n.full.toLowerCase().indexOf(q) < 0 && n.proc.toLowerCase().indexOf(q) < 0 && n.sub.toLowerCase().indexOf(q) < 0) return false
    }
    return true
  }

  function _flush() {
    if (root.paused || root._pending.length === 0) return
    var batch = root._pending
    root._pending = []; root._pendingCount = 0
    var all = root._all
    for (var j = 0; j < batch.length; j++) all.push(batch[j])
    var drop = all.length - root.maxLines
    if (drop > 0) {
      var cut = all[drop - 1].seq
      all.splice(0, drop)
      // drop rows that left the buffer from the front of the display model
      var n = 0
      while (n < rowModel.count && rowModel.get(n).seq <= cut) n++
      if (n > 0) rowModel.remove(0, n)
    }
    root._count = all.length
    var add = []
    for (var i = 0; i < batch.length; i++) if (_passes(batch[i])) add.push(batch[i])
    if (add.length) rowModel.append(add)
    if (root.follow) list.positionViewAtEnd()
  }

  function _rebuild() {
    rowModel.clear()
    var out = []
    for (var i = 0; i < root._all.length; i++) if (_passes(root._all[i])) out.push(root._all[i])
    if (out.length) rowModel.append(out)
    if (root.follow) Qt.callLater(list.positionViewAtEnd)
    else if (root.selectedRow >= 0) Qt.callLater(function() { list.positionViewAtIndex(root.selectedRow, ListView.Contain) })
  }

  onQueryChanged: rebuildTimer.restart()
  onMinLevelChanged: _rebuild()
  onProcessesChanged: _rebuild()
  onPausedChanged: if (!paused) { flushTimer.stop(); _flush() }

  Timer { id: flushTimer; interval: 80; onTriggered: root._flush() }
  Timer { id: rebuildTimer; interval: 120; onTriggered: root._rebuild() }
  ListModel { id: rowModel }

  // ---------------------------------------------------------------- selection / copy
  function _rowOf(seq) {
    if (seq < 0 || rowModel.count === 0) return -1
    // seq is monotonic → binary search
    var lo = 0, hi = rowModel.count - 1
    while (lo <= hi) {
      var mid = (lo + hi) >> 1, s = rowModel.get(mid).seq
      if (s === seq) return mid
      if (s < seq) lo = mid + 1; else hi = mid - 1
    }
    return -1
  }

  function select(row) {
    if (row < 0 || row >= rowModel.count) return
    root.selectedSeq = rowModel.get(row).seq
    root.follow = false
    list.positionViewAtIndex(row, ListView.Contain)
  }
  function selectNext(d) {
    if (rowModel.count === 0) return
    var r = root.selectedRow
    if (r < 0) {
      // start from the bottom-most line on screen (where the eye is while tailing)
      var bottom = list.indexAt(Theme.gapMd, list.contentY + list.height - list.bottomMargin - 2)
      r = bottom < 0 ? rowModel.count - 1 : bottom
    }
    else r = Math.max(0, Math.min(rowModel.count - 1, r + d))
    select(r)
  }
  function deselect() { root.selectedSeq = -1 }

  function formatLine(o) {
    return o.t + " " + o.lv + " " + o.proc + "[" + o.pid + "]: " + o.full
  }
  function selectedText() {
    var r = root.selectedRow
    return r < 0 ? "" : formatLine(rowModel.get(r))
  }
  function visibleText() {
    var out = []
    for (var i = 0; i < rowModel.count; i++) out.push(formatLine(rowModel.get(i)))
    return out.join("\n")
  }

  function jumpToLatest() { root.follow = true; root.selectedSeq = -1; list.positionViewAtEnd() }

  // ---------------------------------------------------------------- highlight
  function _esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
  function highlight(s) {
    var q = root.query
    if (q === "") return _esc(s)
    var low = s.toLowerCase(), ql = q.toLowerCase(), out = "", i = 0
    while (true) {
      var j = low.indexOf(ql, i)
      if (j < 0) { out += _esc(s.substring(i)); break }
      out += _esc(s.substring(i, j)) + "<b><font color=\"" + root._hlColor + "\">" + _esc(s.substring(j, j + q.length)) + "</font></b>"
      i = j + q.length
    }
    return out
  }
  readonly property string _hlColor: String(Commons.Color.accent)

  function levelColor(lv) {
    switch (lv) {
    case "fault": return Theme.error
    case "error": return Theme.warn
    case "debug": return Theme.faint
    case "info": return Theme.dim
    default: return Commons.Color.foreground
    }
  }

  // ---------------------------------------------------------------- look
  color: Util.alpha(Commons.Color.background, Theme.isDark ? 0.5 : 0.3)
  radius: Theme.radius
  border.width: Style.normalBorderWidth
  border.color: Theme.hairline
  clip: true

  TextMetrics { id: tmTime; font.family: Style.font.family; font.pixelSize: Style.font.bodySmall; text: "00:00:00.000" }
  TextMetrics { id: tmLevel; font.family: Style.font.family; font.pixelSize: Style.font.bodySmall; text: "default" }
  TextMetrics { id: tmProc; font.family: Style.font.family; font.pixelSize: Style.font.bodySmall; text: "SpringBoard[12345]" }
  readonly property real _gap: Theme.gapXl
  readonly property real _xLevel: Theme.gapMd + tmTime.advanceWidth + _gap
  readonly property real _xProc: _xLevel + tmLevel.advanceWidth + _gap
  readonly property real _xMsg: _xProc + tmProc.advanceWidth + _gap

  ListView {
    id: list
    anchors.fill: parent
    anchors.margins: Style.spacing.hairline
    clip: true
    model: rowModel
    boundsBehavior: Flickable.StopAtBounds
    reuseItems: true
    topMargin: Theme.gapSm
    bottomMargin: Theme.gapSm
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
    onMovementStarted: root.follow = false
    onAtYEndChanged: if (atYEnd && moving && root.selectedSeq < 0) root.follow = true

    delegate: Item {
      id: row
      required property int seq
      required property string t
      required property string lv
      required property string proc
      required property int pid
      required property string msg
      required property string full
      required property bool multi
      required property string sub
      required property string cat
      required property string img
      required property int index
      readonly property bool selected: root.selectedSeq === seq
      readonly property bool loud: lv === "fault" || lv === "error"
      readonly property color tone: root.levelColor(lv)

      width: ListView.view.width
      height: col.implicitHeight + Theme.gapXs * 2

      Rectangle {
        anchors.fill: parent
        color: row.selected ? Util.alpha(Commons.Color.accent, 0.10)
             : hover.hovered ? Theme.hoverWash
             : row.lv === "fault" ? Util.alpha(Theme.error, 0.08)
             : row.lv === "error" ? Util.alpha(Theme.warn, 0.05) : "transparent"
      }

      Text {
        x: Theme.gapMd; y: Theme.gapXs   // LogView's line inset, so every log box reads the same
        text: row.t
        color: Theme.faint
        font.family: Style.font.family; font.pixelSize: Style.font.bodySmall
        font.features: { "tnum": 1 }
      }
      Text {
        x: root._xLevel; y: Theme.gapXs
        text: row.lv
        color: row.loud ? row.tone : Theme.faint
        font.family: Style.font.family; font.pixelSize: Style.font.bodySmall
        font.bold: row.loud
      }
      Text {
        x: root._xProc; y: Theme.gapXs
        width: tmProc.advanceWidth
        text: row.proc + "[" + row.pid + "]"
        elide: Text.ElideMiddle
        color: row.selected ? Commons.Color.foreground : Theme.dim
        font.family: Style.font.family; font.pixelSize: Style.font.bodySmall
      }
      Column {
        id: col
        x: root._xMsg; y: Theme.gapXs
        width: row.width - x - Theme.gapMd
        spacing: Theme.gapXs
        Text {
          width: parent.width
          text: root.query === "" ? (row.selected ? row.full : row.msg) : root.highlight(row.selected ? row.full : row.msg)
          textFormat: root.query === "" ? Text.PlainText : Text.StyledText
          wrapMode: row.selected ? Text.WrapAnywhere : Text.NoWrap
          maximumLineCount: row.selected ? 60 : 1
          elide: row.selected || root.query !== "" ? Text.ElideNone : Text.ElideRight
          clip: !row.selected
          color: row.lv === "info" ? Commons.Color.foreground : row.tone
          font.family: Style.font.family; font.pixelSize: Style.font.bodySmall
          font.bold: row.lv === "fault"
        }
        Text {
          visible: row.selected && (row.sub !== "" || row.img !== "" || row.multi)
          width: parent.width
          text: [row.sub !== "" ? row.sub + (row.cat !== "" ? " · " + row.cat : "") : "", row.img !== "" ? "from " + row.img : ""].filter(function(s) { return s !== "" }).join("   ")
          elide: Text.ElideRight
          color: Theme.faint
          font.family: Style.font.family; font.pixelSize: Style.font.caption
        }
        Text {
          visible: !row.selected && row.multi
          text: "+ more lines, click to expand"
          color: Theme.faint
          font.family: Style.font.family; font.pixelSize: Style.font.caption
        }
      }

      HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
      TapHandler {
        onTapped: { if (row.selected) root.deselect(); else { root.selectedSeq = row.seq; root.follow = false } }
        onDoubleTapped: { root.selectedSeq = row.seq; root.copyRequested() }
      }
    }
  }

  // jump-to-latest pill
  Rectangle {
    visible: !root.follow && rowModel.count > 0
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: Theme.gapXl
    width: jumpRow.implicitWidth + Theme.controlPadX * 2
    height: Theme.controlHeight
    radius: height / 2
    color: jumpHover.hovered ? Qt.lighter(Commons.Color.accent, 1.1) : Commons.Color.accent
    Row {
      id: jumpRow
      anchors.centerIn: parent
      spacing: Theme.iconGap
      Icon { glyph: Model.Glyph.chevronDown; size: Style.font.iconSmall; color: Commons.Color.background; anchors.verticalCenter: parent.verticalCenter }
      AppText { text: root.paused && root.pendingCount ? "Resume · " + root.pendingCount + " new" : "Jump to latest"; size: "small"; strong: true; tone: "inherit"; color: Commons.Color.background; anchors.verticalCenter: parent.verticalCenter }
    }
    HoverHandler { id: jumpHover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: { root.paused = false; root.jumpToLatest() } }
  }

  EmptyState {
    anchors.centerIn: parent
    width: Math.min(parent.width - Theme.gapXxl * 2, Style.space(440))
    visible: rowModel.count === 0
    compact: true
    glyph: root.count > 0 ? Model.Glyph.filter : root.emptyGlyph
    level: root.count > 0 ? "" : root.emptyLevel
    title: root.count > 0 ? "No lines match" : root.emptyTitle
    text: root.count > 0 ? root.count + " lines are hidden by the search or level filter." : root.emptyText
    actionText: root.count > 0 ? "" : root.emptyActionText
    actionGlyph: root.emptyActionGlyph
    onAction: root.emptyAction()
  }
}
