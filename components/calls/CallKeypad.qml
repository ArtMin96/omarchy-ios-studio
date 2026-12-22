import QtQuick
import qs.Commons
import "../common"

// The keypad: what was typed, then 1 to #.
Column {
  id: root
  required property var popup
  readonly property string typed: popup.typed

  spacing: Px.snap(Theme.gapMd)

  AppText {
    width: parent.width
    height: Px.snap(Style.space(20))
    text: root.typed === "" ? "Type here or on your keyboard" : root.typed
    size: root.typed === "" ? "small" : "heading"
    strong: root.typed !== ""
    tone: root.typed === "" ? "dim" : "primary"
    elide: Text.ElideLeft
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
  }
  Grid {
    id: keys
    columns: 3
    spacing: Px.snap(Theme.gapMd)
    Repeater {
      model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"]
      delegate: Rectangle {
        id: key
        required property string modelData
        width: Px.snap((root.width - keys.spacing * 2) / 3)
        height: Px.snap(Theme.controlHeight + Theme.gapXs)
        radius: Theme.radiusSmall
        opacity: press.usable ? 1 : 0.45
        scale: press.held ? Theme.pressScale : 1
        color: press.held ? Theme.pressWash : press.hot ? Theme.hoverWash : Theme.surface
        border.width: Px.line
        border.color: press.hot ? Theme.hairlineHot : Theme.hairline
        Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
        Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }
        AppText { anchors.centerIn: parent; text: key.modelData; size: "heading" }
        CallPress {
          id: press
          anchors.fill: parent
          guard: root.popup
          usable: root.popup.canKeypad
          label: key.modelData
          ringRadius: key.radius
          onActivated: root.popup.type(key.modelData)
        }
      }
    }
  }
}
