import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// A checkbox with an optional label (the whole row is the hit target). The caller owns the value.
//   AppCheckbox { text: "Include tests"; checked: page.tests; onToggled: page.tests = !page.tests }
// `compact` is the 14 px box; Tab focuses it (accent ring), Space/Enter toggles; `enabled: false` dims it.
Item {
  id: root
  property bool checked: false
  property string text: ""
  property bool compact: false
  property bool hasCursor: false
  readonly property bool hot: hasCursor || mouse.containsMouse
  signal toggled()

  readonly property int boxSize: compact ? Style.space(14) : Style.space(16)
  implicitWidth: row.implicitWidth
  implicitHeight: Math.max(boxSize, label.visible ? label.implicitHeight : 0)
  opacity: enabled ? 1 : 0.45
  activeFocusOnTab: true
  Keys.onPressed: function(event) {
    if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) { root.toggled(); event.accepted = true }
  }

  RowLayout {
    id: row
    anchors.fill: parent
    spacing: Theme.gapMd
    Rectangle {
      id: box
      implicitWidth: root.boxSize
      implicitHeight: root.boxSize
      radius: Style.space(4)
      color: root.checked ? Commons.Color.accent : Util.alpha(Commons.Color.foreground, root.hot ? 0.1 : 0.05)
      border.width: Style.normalBorderWidth
      border.color: root.checked ? Commons.Color.accent : Util.alpha(Commons.Color.foreground, root.hot ? 0.35 : 0.22)
      Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
      Icon {
        anchors.centerIn: parent
        glyph: Model.Glyph.check
        size: root.boxSize - Style.space(4)
        color: Theme.onColor(Commons.Color.accent)
        opacity: root.checked ? 1 : 0
        scale: root.checked ? 1 : 0.6
        Behavior on opacity { NumberAnimation { duration: Theme.dur(120) } }
        Behavior on scale { NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutBack } }
      }
      Rectangle {
        anchors.centerIn: parent
        width: parent.width + Style.space(6); height: width
        radius: Style.space(6)
        color: "transparent"
        border.width: Style.space(2)
        border.color: Util.alpha(Commons.Color.accent, 0.55)
        visible: root.activeFocus
      }
    }
    AppText { id: label; visible: root.text !== ""; Layout.fillWidth: true; text: root.text; elide: Text.ElideRight }
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    onClicked: root.toggled()
  }
}
