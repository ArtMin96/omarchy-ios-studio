import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../common"
import "../../lib/Calls.js" as Calls
import "../../lib/Model.js" as Model

// A call that is on, in one slim line: caller, time, and the actions. A click on the caller opens the card (calls.qml
// handles it: the same area drags the popup).
Rectangle {
  id: root
  required property var popup
  property alias upwards: actions.upwards
  readonly property bool onHold: popup.form === "held"
  readonly property alias tint: face.tint
  property alias avatar: face
  readonly property real pad: Px.snap(Theme.gapXs)
  readonly property color base: Commons.Color.popups.background

  implicitHeight: Px.snap(Theme.badgeSize + pad * 2)
  implicitWidth: Px.snap(caller.x + caller.width + Theme.gapLg + time.width + Theme.gapXs + actions.width + pad)
  radius: height / 2
  color: Qt.rgba(base.r, base.g, base.b, 1)
  border.width: Px.line
  border.color: Theme.hairlineHot

  CallAvatar {
    id: face
    x: root.pad
    y: root.pad
    call: root.popup.main
    form: root.popup.form
    hold: !root.popup.framed
  }
  AppText {
    id: caller
    anchors.left: face.right
    anchors.leftMargin: Theme.gapMd
    anchors.verticalCenter: parent.verticalCenter
    width: Math.min(implicitWidth, Style.space(136))
    text: Calls.caller(root.popup.main)
    strong: true
    elide: Text.ElideRight
    horizontalAlignment: Text.AlignLeft
  }
  CallTime {
    id: time
    anchors.right: actions.left
    anchors.rightMargin: Theme.gapXs
    anchors.verticalCenter: parent.verticalCenter
    text: root.onHold ? "On hold" : root.popup.time
    color: root.tint
  }
  CallActions {
    id: actions
    anchors.right: parent.right
    anchors.rightMargin: root.pad
    y: root.pad
    popup: root.popup
    opacity: root.popup.ended ? 0 : 1
    enabled: !root.popup.ended
  }
  AppText {   // in the actions' place, so the pill keeps its width
    anchors.right: parent.right
    anchors.rightMargin: Theme.gapLg
    anchors.verticalCenter: parent.verticalCenter
    visible: root.popup.ended
    text: "Call ended"
    size: "small"
    tone: "dim"
  }
}
