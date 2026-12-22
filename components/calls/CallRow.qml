import QtQuick
import qs.Commons
import "../common"
import "../../lib/Calls.js" as Calls
import "../../lib/Model.js" as Model

// The other call, under the one with the buttons: who, and its time or "On hold". It can be ended only while
// nothing rings, so nothing but Decline and Answer waits for a click then.
Rectangle {
  id: root
  required property var popup
  readonly property var call: popup.other
  readonly property bool onHold: !!call && call.state === "held"
  readonly property real pad: Px.snap(Theme.gapXs)
  readonly property alias tint: avatar.tint
  property alias avatar: avatar

  implicitHeight: Px.snap(Theme.badgeSize + pad * 2)
  radius: Theme.radiusSmall
  color: Theme.surface
  border.width: Px.line
  border.color: Theme.hairline

  CallAvatar {
    id: avatar
    x: root.pad
    y: root.pad
    call: root.call
    form: root.onHold ? "held" : "active"
    hold: !root.popup.framed
  }
  AppText {
    anchors.left: avatar.right
    anchors.leftMargin: Theme.gapMd
    anchors.right: status.left
    anchors.rightMargin: Theme.gapMd
    anchors.verticalCenter: parent.verticalCenter
    text: Calls.caller(root.call)
    elide: Text.ElideRight
    horizontalAlignment: Text.AlignLeft
  }
  CallTime {
    id: status
    anchors.right: end.visible ? end.left : parent.right
    anchors.rightMargin: end.visible ? Theme.gapMd : Theme.gapLg
    anchors.verticalCenter: parent.verticalCenter
    size: "small"
    color: root.tint
    text: (root.popup.otherTime || Calls.stateLabel(root.call)) + (root.popup.more > 0 ? " · " + root.popup.more + " more" : "")
  }
  CallButton {
    id: end
    visible: root.popup.form !== "ringing"
    anchors.right: parent.right
    anchors.rightMargin: root.pad
    y: root.pad
    guard: root.popup
    callId: root.call ? root.call.id : ""
    tint: Theme.urgent
    glyph: Model.Glyph.callEnd
    label: "End the call with " + Calls.caller(root.call)
    meaning: "end"                       // also when the name arrives
    usable: root.popup.canHangup(root.call)
    busy: root.popup.isBusy("hangup", callId)
    onActivated: id => root.popup.hangup(id)
  }
}
