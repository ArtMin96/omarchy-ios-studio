import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// One crash report (logs slice): a fixed header (title, meta line, Copy / Save), then, scrolling, a
// plain-language summary card, the crashed thread (index · module · symbol columns) and the full report.
// Every section shares the header's left and right edges; the scroll bar sits in the gutter past them.
// Save copies the .ips to ~/Downloads; Copy puts it on the clipboard.
Item {
  id: root
  required property var app
  property var item: null
  readonly property var svc: app.logs
  readonly property var summary: item ? svc.summaryFor(item) : null
  readonly property string path: item && svc.localPaths[item.name] ? svc.localPaths[item.name] : ""
  readonly property bool loading: !!item && !!svc.pulling[item.name]
  property var loadError: null

  function load(c) {
    root.loadError = null
    if (!c) return
    svc.pullCrash(c, function(ok, d) { if (!ok) root.loadError = d })
  }

  function save() {
    if (path === "") return
    var dest = svc.downloadsDir + "/" + path.split("/").pop()
    svc.saveCopy(path, dest, function(ok) { root.app.toast(ok ? "Saved to " + svc.prettyPath(dest) : "Couldn't save the report", ok ? "ok" : "error", { timeout: 6000 }) })
  }
  function copy() {
    if (path === "") return
    svc.copyFile(path, function(ok) { root.app.toast(ok ? "Copied the full report" : "Couldn't copy", ok ? "ok" : "error") })
  }

  // Plain-language reading of the exception, for people who don't read crash logs.
  function explain(s, c) {
    if (c && c.kind === "jetsam") return "iOS closed apps to free memory. If your app was among them, it was using more memory than the phone could spare."
    if (c && c.kind === "resource") return "The app used more CPU, memory or disk than iOS allows in the background, so iOS recorded it (the app may have kept running)."
    if (c && c.kind === "hang") return "The app stopped responding for a while."
    if (!s) return ""
    var t = String(s.exceptionType || ""), sig = String(s.signal || ""), why = String(s.terminationReason || "")
    if (/8badf00d/i.test(why)) return "iOS's watchdog closed the app because it took too long to launch or stopped responding (usually slow work on the main thread)."
    if (t === "EXC_BREAKPOINT" || sig === "SIGTRAP") return "A Swift runtime check failed: usually force-unwrapping a nil value (!), an array index out of range, or a fatalError()."
    if (t === "EXC_BAD_ACCESS") return "The app touched memory it shouldn't have, such as an object that was already freed or an unsafe pointer."
    if (t === "EXC_CRASH" && sig === "SIGABRT") return "The app stopped itself on purpose: an uncaught exception, a failed assertion, or a framework that found a programming error."
    if (t === "EXC_CRASH" && sig === "SIGKILL") return "iOS force-closed the app (for example a code-signing problem or the system needed the resources)."
    if (t === "EXC_RESOURCE") return "The app went over an iOS resource limit (CPU, memory or wake-ups)."
    if (t === "EXC_GUARD") return "The app misused a protected system resource, such as closing a file it doesn't own."
    if (t === "EXC_BAD_INSTRUCTION" || sig === "SIGILL") return "The app ran into an illegal instruction, usually a failed Swift runtime check."
    return ""
  }

  readonly property bool narrow: width > 0 && width < Style.space(480)

  readonly property string ownImage: item ? (item.process || "") : ""

  // Crash symbolication (helper/iosstudio/features/crash_symbols.py): file:line for the app's frames, from the build that crashed.
  readonly property var sym: summary && summary.symbolication ? summary.symbolication : null
  readonly property string symLevel: !sym ? "" : (sym.status === "full" ? "ok" : (sym.status === "not-needed" ? "" : "warn"))
  readonly property string symNote: {
    if (!sym || sym.status === "not-needed") return ""
    if (sym.status === "full") return "File and line numbers come from the build that crashed. Click a frame to open it."
    return [sym.message || "", sym.hint || ""].filter(function(s) { return s !== "" }).join(" ")
  }
  function openFrame(info) {
    if (!info || !info.file || !root.app.projects) return
    var project = root.sym && root.sym.project ? root.sym.project : ""
    var file = info.path || info.file
    if (project === "") { root.app.toast("Couldn't tell which project this build came from", "warn"); return }
    root.app.projects.openInEditor({ path: project }, file, info.line, info.column)
  }

  // Frame columns: the index right-aligned to the widest index, the module as wide as the longest name
  // (monospace, so characters × advance), capped so the symbol keeps most of the row.
  readonly property var frameList: summary && summary.frames ? summary.frames : []
  readonly property int _modChars: {
    var n = 0
    for (var i = 0; i < frameList.length; i++) {
      var m = /^\s*\d+\s+(\S+)/.exec(String(frameList[i]))
      if (m) n = Math.max(n, m[1].length)
    }
    return n
  }
  TextMetrics { id: monoChar; font.family: Style.font.family; font.pixelSize: Style.font.bodySmall; text: "0" }

  // The crash report's sunken wells (frames, full report): the log boxes' fill, Theme.radius.
  readonly property color wellColor: Util.alpha(Commons.Color.background, Theme.isDark ? 0.5 : 0.3)

  property string reportText: ""
  onPathChanged: reportText = ""
  FileView {
    id: file
    path: root.path
    printErrors: false
    onLoaded: root.reportText = text()
    onLoadFailed: root.reportText = "The report file couldn't be read."
  }

  EmptyState {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(420))
    visible: !root.item
    glyph: Model.Glyph.crash
    title: "Pick a report"
    text: "Choose a crash on the left to see what happened."
    compact: true
  }

  ColumnLayout {
    anchors.fill: parent
    visible: !!root.item
    spacing: Theme.gapLg

    // ---- header: title, meta line, actions (the same height as the list's scope picker row and up)
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.buttonGap
      ColumnLayout {
        Layout.fillWidth: true
        Layout.rightMargin: Theme.gapMd       // with the button gap: 16 px from the title to the buttons
        spacing: Theme.gapXxs
        AppText {
          Layout.fillWidth: true
          text: root.item ? (root.item.kind === "jetsam" ? "Out of memory" : (root.item.process || root.item.file)) : ""
          size: "title"; strong: true; elide: Text.ElideRight
        }
        AppText {
          Layout.fillWidth: true
          // shorter forms in a smaller pane, so the line fits instead of eliding the date
          text: !root.item ? "" : [svc.kindLabel(root.item.kind),
                  new Date(root.item.ts * 1000).toLocaleString(Qt.locale(), root.width < Style.space(640) ? "d MMM, HH:mm" : "dddd d MMMM, HH:mm:ss"),
                  root.narrow ? "" : Model.relativeTime(root.item.ts)].filter(function(p) { return p !== "" }).join(" · ")
          size: "small"; tone: "dim"; elide: Text.ElideRight
        }
      }
      // A narrow pane keeps the room for the title: the buttons show only their icons.
      ActionButton { text: root.narrow ? "" : "Copy"; glyph: Model.Glyph.copy; tooltip: "Copy the full report"; enabled: root.path !== ""; onClicked: root.copy() }
      ActionButton { text: root.narrow ? "" : "Save"; glyph: Model.Glyph.save; tooltip: "Save the report to Downloads"; enabled: root.path !== ""; onClicked: root.save() }
    }

    Flickable {
      id: flick
      Layout.fillWidth: true
      Layout.fillHeight: true
      // reaches into the page gutter by the scroll bar's width, so the content keeps the header's right edge
      Layout.rightMargin: -Theme.gapMd
      clip: true
      contentWidth: width
      contentHeight: col.implicitHeight + Theme.gapXl
      boundsBehavior: Flickable.StopAtBounds
      ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

      ColumnLayout {
        id: col
        width: flick.width - Theme.gapMd
        spacing: Theme.pageGap

        LoadingState {
          Layout.fillWidth: true
          visible: root.loading && !root.summary
          text: "Copying the report from your iPhone…"
        }
        ErrorState {
          Layout.fillWidth: true
          visible: !!root.loadError && !root.summary
          app: root.app
          error: root.loadError
          banner: true
          onRetry: root.load(root.item)
        }

        // ---- summary card
        Card {
          Layout.fillWidth: true
          visible: !!root.summary
          title: root.summary && root.summary.exceptionType ? root.summary.exceptionType + (root.summary.signal ? " (" + root.summary.signal + ")" : "") : svc.kindLabel(root.item ? root.item.kind : "")
          glyph: Model.Glyph.crash
          glyphColor: Theme.error
          glyphBadge: true

          AppText {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.explain(root.summary, root.item)
            tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.2
          }
          ColumnLayout {   // Reason + the other rows as one list
            Layout.fillWidth: true
            Layout.topMargin: Theme.gapXs
            spacing: 0
            // Reason: free text that runs long (a Swift fatalError message), so it wraps instead of
            // eliding; laid out like the InfoRows below it (same label column, padding and height).
            ColumnLayout {
              Layout.fillWidth: true
              visible: !!root.summary && !!root.summary.terminationReason
              spacing: 0
              Item {
                Layout.fillWidth: true
                implicitHeight: Math.max(reasonRow.implicitHeight + Theme.gapSm * 2, rowProbe.implicitHeight)
                InfoRow { id: rowProbe; visible: false; value: "x" }   // a one-line row's height
                RowLayout {
                  id: reasonRow
                  anchors.left: parent.left
                  anchors.right: parent.right
                  anchors.verticalCenter: parent.verticalCenter
                  spacing: Theme.gapMd                 // InfoRow's label → value gap
                  AppText {
                    Layout.preferredWidth: kv.labelWidth
                    Layout.alignment: Qt.AlignTop
                    text: "Reason"; tone: "dim"; elide: Text.ElideRight
                  }
                  AppText {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    text: root.summary && root.summary.terminationReason ? root.summary.terminationReason : ""
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                  }
                }
              }
              Rectangle { Layout.fillWidth: true; implicitHeight: Style.spacing.hairline; color: Theme.hairline }
            }
            KeyValueList {
              id: kv
              Layout.fillWidth: true
              labelWidth: root.narrow ? Style.space(110) : Style.space(140)
              rows: {
                var s = root.summary || {}, r = []
                if (s.bundleId) r.push({ label: "App", value: s.bundleId, copy: true })
                if (s.appVersion) r.push({ label: "Version", value: s.appVersion })
                if (s.osVersion) r.push({ label: "iOS", value: s.osVersion })
                if (s.date) r.push({ label: "When", value: s.date })
                if (s.crashedThread !== null && s.crashedThread !== undefined) r.push({ label: "Crashed thread", value: String(s.crashedThread) })
                if (s.incident) r.push({ label: "Incident", value: s.incident, copy: true })
                return r
              }
              onCopied: function(v) { root.app.toast("Copied") }
            }
          }
        }

        // ---- crashed thread
        ColumnLayout {
          Layout.fillWidth: true
          visible: root.frameList.length > 0
          spacing: Theme.gapMd
          SectionHeader {
            Layout.fillWidth: true
            text: "Where it crashed"
            trailing: [ Badge { quiet: true; text: String(root.frameList.length) } ]
          }
          Rectangle {
            id: framesWell
            Layout.fillWidth: true
            implicitHeight: frames.implicitHeight + Theme.gapSm * 2
            radius: Theme.radius
            color: root.wellColor
            border.width: Style.normalBorderWidth
            border.color: Theme.hairline
            // rows inset by 2 px, their text by gapSm more: 8 px from the well's edge, like every log box
            Column {
              id: frames
              x: Theme.gapXxs; y: Theme.gapSm
              width: parent.width - Theme.gapXxs * 2
              Repeater {
                model: root.frameList
                delegate: CrashFrameRow {
                  required property var modelData
                  required property int index
                  width: frames.width
                  text: String(modelData)
                  indexWidth: Math.ceil(monoChar.advanceWidth * String(root.frameList.length - 1).length)
                  moduleWidth: Math.min(Math.ceil(monoChar.advanceWidth * root._modChars), framesWell.width * 0.32)
                  info: root.sym && root.sym.frames ? (root.sym.frames[index] || null) : null
                  mine: root.ownImage !== "" && String(modelData).indexOf(root.ownImage) >= 0
                  onClicked: root.openFrame(info)
                }
              }
            }
          }
          // symbolication status: says why app frames have no file:line, and what fixes it
          RowLayout {
            Layout.fillWidth: true
            visible: root.symNote !== ""
            spacing: Theme.iconGap
            Icon {
              Layout.alignment: Qt.AlignTop
              Layout.topMargin: Theme.gapXxs
              glyph: root.symLevel === "ok" ? Model.Glyph.info : Model.Glyph.warn
              color: root.symLevel === "ok" ? Theme.faint : Theme.warn
              size: Style.font.bodySmall
            }
            AppText {
              Layout.fillWidth: true
              text: root.symNote
              size: "small"; tone: "dim"; wrapMode: Text.Wrap
            }
          }
        }

        // ---- full report
        ColumnLayout {
          Layout.fillWidth: true
          visible: root.path !== ""
          spacing: Theme.gapMd
          SectionHeader { Layout.fillWidth: true; text: "Full report"; detail: root.path !== "" ? root.path.split("/").pop() : "" }
          Rectangle {
            Layout.fillWidth: true
            implicitHeight: body.implicitHeight + Theme.gapMd * 2
            radius: Theme.radius
            color: root.wellColor
            border.width: Style.normalBorderWidth
            border.color: Theme.hairline
            TextEdit {
              id: body
              x: Theme.gapMd; y: Theme.gapMd
              width: parent.width - Theme.gapMd * 2
              readOnly: true
              selectByMouse: true
              textFormat: TextEdit.PlainText
              wrapMode: TextEdit.WrapAnywhere
              text: root.reportText !== "" ? root.reportText : "Loading…"
              color: Theme.dim
              selectionColor: Style.selectionFill
              selectedTextColor: Commons.Color.foreground
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
            }
          }
        }
      }
    }
  }
}
