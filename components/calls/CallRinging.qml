import QtQuick
import qs.Commons
import "../common"
import "../../lib/Model.js" as Model

// Decline and Answer, far enough apart that one is never hit for the other.
Row {
  id: root
  required property var popup
  readonly property string callId: popup.main ? popup.main.id : ""
  readonly property bool holds: !!popup.main && popup.main.state === "waiting"
  spacing: Px.snap(Theme.gapXxl)

  CallButton {
    id: decline
    width: Px.snap(root.holds ? Style.space(116) : (root.width - root.spacing) / 2)
    guard: root.popup
    callId: root.callId
    glyph: Model.Glyph.callEnd
    text: "Decline"
    tint: Theme.urgent
    tip: root.popup.live && !usable ? "Decline on your iPhone: another call is on hold" : ""
    usable: root.popup.canHangup(root.popup.main)
    busy: root.popup.isBusy("hangup", callId)
    onActivated: id => root.popup.hangup(id)
  }
  CallButton {
    width: Px.snap(root.width - root.spacing - decline.width)
    guard: root.popup
    callId: root.callId
    glyph: Model.Glyph.call
    text: root.holds ? "Hold and answer" : "Answer"
    tint: Theme.success
    solid: true
    usable: root.popup.live
    busy: root.popup.isBusy("answer", callId)
    onActivated: id => root.popup.answer(id)
  }
}
