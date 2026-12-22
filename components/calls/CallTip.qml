import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../common"

// What a control of the popup does, or why it can't now, next to it after a moment under the mouse: the app's tooltip
// (PanelToolTip) without Qt Quick Controls, and inside the popup's own surface.
Rectangle {
  id: root
  property Item target: null             // a CallPress
  property bool above: false
  readonly property string words: target ? target.tip : ""

  onTargetChanged: { shown = false; wait.stop(); if (target) wait.restart() }
  property bool shown: false
  Timer {
    id: wait
    interval: 500
    onTriggered: {
      if (!root.target) return
      const p = root.target.mapToItem(root.parent, 0, 0)
      root.x = Px.snap(Math.max(0, Math.min(root.parent.width - root.width, p.x + (root.target.width - root.width) / 2)))
      root.y = Px.snap(root.above ? p.y - root.height - Theme.gapSm : p.y + root.target.height + Theme.gapSm)
      root.shown = true
    }
  }

  visible: shown && words !== ""
  width: Px.snap(Math.min(parent.width, text.implicitWidth + Style.spacing.controlPaddingX * 2))
  height: Px.snap(text.implicitHeight + Style.spacing.controlPaddingY * 2)
  radius: Theme.radiusSmall
  color: Commons.Color.tooltip.background
  border.width: Px.line
  border.color: Commons.Color.tooltip.border
  AppText { id: text; anchors.centerIn: parent; text: root.words; size: "small"; tone: "inherit"; color: Commons.Color.tooltip.text }
}
