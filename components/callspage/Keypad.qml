import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../common"
import "../../lib/Model.js" as Model

// The keypad for people who like to click digits: a small popover under its button. Holding 0 gives +.
//   Keypad { number: page.number; onKey: function(k) { … } onErased: … onCalled: function(number) { … } }
Popup {
  id: root
  property string number: ""              // what Call calls: the one it had when it was pressed
  property bool disabled: false
  property string tooltip: ""
  property bool busy: false
  signal key(string k)
  signal erased()
  signal called(string number)

  padding: Theme.gapLg
  margins: Theme.gapMd
  closePolicy: Popup.CloseOnPressOutsideParent      // Esc: the page, the focus stays in its field

  enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(120) } }
  exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.dur(90) } }
  background: Rectangle {
    radius: Theme.radius
    color: Commons.Color.popups.background
    border.width: Style.normalBorderWidth
    border.color: Theme.hairlineHot
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
  }

  contentItem: ColumnLayout {
    spacing: Theme.gapLg
    Grid {
      columns: 3
      spacing: Theme.gapSm
      Repeater {
        model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"]
        delegate: Rectangle {
          id: cell
          required property string modelData
          width: Style.space(56)
          height: Style.space(40)
          radius: Theme.radiusSmall
          Accessible.role: Accessible.Button
          Accessible.name: modelData === "0" ? "0, hold for plus" : modelData === "*" ? "star" : modelData === "#" ? "hash" : modelData
          Accessible.onPressAction: root.key(modelData)
          color: mouse.pressed ? Theme.pressWash : mouse.containsMouse ? Theme.surfaceHover : Theme.surface
          Behavior on color { ColorAnimation { duration: Theme.durPress } }
          AppText { anchors.centerIn: parent; text: cell.modelData; size: "title" }
          AppText {
            visible: cell.modelData === "0"
            anchors.right: parent.right
            anchors.rightMargin: Theme.gapMd
            anchors.verticalCenter: parent.verticalCenter
            text: "+"; size: "small"; tone: "faint"
          }
          MouseArea {
            id: mouse
            property bool held: false
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onPressed: held = false
            onPressAndHold: if (cell.modelData === "0") { held = true; root.key("+") }
            onClicked: if (!held) root.key(cell.modelData)
          }
        }
      }
    }
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapSm
      ActionButton {
        Layout.fillWidth: true
        text: "Call"
        glyph: Model.Glyph.call
        kind: "primary"
        busy: root.busy
        enabled: root.number !== "" || busy
        target: root.number
        disabled: root.disabled
        tooltip: root.tooltip
        onClicked: root.called(target)
      }
      IconButton { Accessible.role: Accessible.Button; Accessible.name: "Delete the last digit"; glyph: Model.Glyph.backspace; onClicked: root.erased() }
    }
  }
}
