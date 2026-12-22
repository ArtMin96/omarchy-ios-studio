import QtQuick
import "../common"
import "../../lib/Model.js" as Model

// The chevron between the two sizes, mute, and end: the same row at the end of the pill and of the card. In the pill
// a call on hold has Resume in place of mute.
Row {
  id: root
  required property var popup
  property bool upwards: false           // the card opens upwards (the popup is at the bottom of the screen)
  readonly property string callId: popup.main ? popup.main.id : ""
  readonly property bool resumes: popup.small && popup.form === "held"
  spacing: Px.snap(Theme.gapXs)

  CallButton {
    visible: !root.popup.other           // with two calls there is only the card
    guard: root.popup
    ghost: true
    glyph: root.popup.small !== root.upwards ? Model.Glyph.chevronDown : Model.Glyph.chevronUp
    label: root.popup.small ? "Show the controls" : "Shrink"
    usable: root.popup.live
    onActivated: root.popup.unfold(root.popup.small)
  }
  CallButton {
    guard: root.popup
    callId: root.callId
    ghost: true
    tint: Theme.warn
    checked: root.resumes || root.popup.muted
    glyph: root.resumes ? Model.Glyph.play : root.popup.muted ? Model.Glyph.micOff : Model.Glyph.mic
    label: root.resumes ? "Resume the call" : root.popup.muted ? "Unmute" : "Mute"
    tip: root.resumes || root.popup.here ? label : "The call is on your iPhone. Mute it there"
    usable: root.resumes ? root.popup.live && root.popup.holds : root.popup.canMute
    busy: root.resumes ? root.popup.isBusy("swap", callId) : root.popup.isBusy("mute")
    onActivated: id => root.resumes ? root.popup.swap(id) : root.popup.toggleMute()
  }
  Item { width: Px.snap(Theme.gapXs); height: 1 }          // End stands a little apart
  CallButton {
    guard: root.popup
    callId: root.callId
    solid: true
    tint: Theme.urgent
    glyph: Model.Glyph.callEnd
    label: "End call"
    usable: root.popup.canHangup(root.popup.main)
    busy: root.popup.isBusy("hangup", callId)
    onActivated: id => root.popup.hangup(id)
  }
}
