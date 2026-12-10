import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Every thread of a captured backtrace (helper `debug backtrace` data: {threads, crashedThread,
// selectedThread}). Threads collapse; the crashed one (else the main one) starts open. Clicking a
// frame copies it.
ColumnLayout {
  id: root
  required property var app
  property var backtrace: null
  property var open: ({})                     // thread index -> expanded

  readonly property var threads: backtrace && backtrace.threads ? backtrace.threads : []
  readonly property int focusIndex: backtrace ? (backtrace.crashedThread !== null && backtrace.crashedThread !== undefined
                                                  ? backtrace.crashedThread : (backtrace.selectedThread || 1)) : -1

  function isOpen(t) { return root.open[t.index] !== undefined ? root.open[t.index] : t.index === root.focusIndex }
  function toggle(t) { var o = Object.assign({}, root.open); o[t.index] = !root.isOpen(t); root.open = o }
  function setAll(v) { var o = {}; for (var i = 0; i < threads.length; i++) o[threads[i].index] = v; root.open = o }

  function asText() {
    var out = []
    for (var i = 0; i < threads.length; i++) {
      var t = threads[i]
      out.push("Thread " + t.index + (t.crashed ? " CRASHED" : "") + (t.name ? " " + t.name : "") + (t.queue ? " (" + t.queue + ")" : "")
               + (t.description ? ": " + t.description : ""))
      for (var j = 0; j < (t.frames || []).length; j++) {
        var f = t.frames[j]
        out.push("  #" + f.index + " " + (f.module || "?") + "`" + (f.function || f.pc) + (f.file ? " at " + f.file + ":" + f.line : ""))
      }
    }
    return out.join("\n")
  }

  onBacktraceChanged: root.open = ({})
  spacing: Theme.gapXs

  RowLayout {
    Layout.fillWidth: true
    Layout.bottomMargin: Theme.gapXs
    spacing: Theme.buttonGap
    AppText {
      Layout.fillWidth: true
      text: root.threads.length + " threads" + (root.backtrace && root.backtrace.crashedThread ? " · thread " + root.backtrace.crashedThread + " stopped on an exception" : "")
      size: "small"; tone: "dim"; elide: Text.ElideRight
    }
    ActionButton { text: "Expand all"; compact: true; kind: "ghost"; onClicked: root.setAll(true) }
    ActionButton { text: "Collapse all"; compact: true; kind: "ghost"; onClicked: root.setAll(false) }
    ActionButton { text: "Copy all"; glyph: Model.Glyph.copy; compact: true; onClicked: root.app.copyText(root.asText(), "the backtrace") }
  }

  Repeater {
    model: root.threads
    delegate: ColumnLayout {
      id: th
      required property var modelData
      readonly property bool expanded: root.isOpen(modelData)
      readonly property bool crashed: !!modelData.crashed
      Layout.fillWidth: true
      spacing: 0

      Item {
        Layout.fillWidth: true
        implicitHeight: Math.max(Theme.controlHeight, head.implicitHeight + Theme.gapXs * 2)
        Rectangle {
          anchors.fill: parent; radius: Theme.radiusSmall
          color: th.crashed ? Theme.levelFill("error") : (headHover.hovered ? Theme.surfaceHover : Theme.surface)
          border.width: Style.normalBorderWidth
          border.color: th.crashed ? Theme.tintBorder(Theme.error) : Theme.hairline
          Behavior on color { ColorAnimation { duration: Theme.durHover } }
        }
        HoverHandler { id: headHover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: root.toggle(th.modelData) }
        RowLayout {
          id: head
          anchors.fill: parent
          anchors.leftMargin: Theme.gapMd; anchors.rightMargin: Theme.gapMd
          spacing: Theme.gapSm
          Icon {
            Layout.preferredWidth: Style.font.body
            glyph: Model.Glyph.chevronRight; size: Style.font.body; color: Theme.dim
            rotation: th.expanded ? 90 : 0
            Behavior on rotation { NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }
          }
          AppText { text: "Thread " + th.modelData.index; strong: true }
          AppText {
            Layout.fillWidth: true
            text: [th.modelData.name, th.modelData.queue].filter(function(x) { return !!x }).join(" · ")
            size: "small"; tone: "dim"; elide: Text.ElideRight
          }
          StatusPill {
            visible: th.crashed
            level: "error"; quiet: true
            text: th.modelData.description || "Exception"
          }
          AppText { text: th.modelData.numFrames + " frames"; size: "small"; tone: "faint" }
        }
      }

      ColumnLayout {
        Layout.fillWidth: true
        // frames start under the thread's title (past the chevron)
        Layout.leftMargin: Theme.gapMd + Style.font.body + Theme.gapSm
        Layout.topMargin: Theme.gapXs
        Layout.bottomMargin: Theme.gapXs
        visible: th.expanded
        spacing: 0
        Repeater {
          model: th.expanded ? th.modelData.frames : []
          delegate: DebugFrameRow {
            required property var modelData
            Layout.fillWidth: true
            frame: modelData
            onActivated: root.app.copyText(copyText, "frame #" + modelData.index)
          }
        }
        AppText {
          visible: th.modelData.numFrames > (th.modelData.frames || []).length
          text: (th.modelData.numFrames - (th.modelData.frames || []).length) + " more frames not shown"
          size: "small"; tone: "faint"
        }
      }
    }
  }
}
