import QtQuick
import qs.Commons
import "../common"

// The popup's button: ActionButton's pill in a call's own colours, with CallPress's rules. Without `text` it is a
// circle around its glyph (mute and end beside the caller, in the pill and in the second call's row).
//   CallButton { guard: popup; callId: call.id; text: "Answer"; glyph: Model.Glyph.call; tint: Theme.success; solid: true; onActivated: id => … }
//   solid: filled with `tint` (the main action); else the danger outline, which turns solid on hover.
//   ghost: bare until hovered; `checked` tints it.
Rectangle {
  id: root
  property alias guard: press.guard
  property alias callId: press.callId
  property alias usable: press.usable
  property alias busy: press.busy
  property alias label: press.label
  property alias meaning: press.meaning
  property alias tip: press.tip
  property string text: ""
  property string glyph: ""
  property color tint: Theme.accent
  property bool solid: false
  property bool ghost: false
  property bool checked: false
  signal activated(string callId)

  readonly property bool _filled: solid || (press.hot && !ghost)
  readonly property color _ink: _filled ? Theme.onColor(tint) : !ghost || checked ? tint : press.hot ? Theme.fg : Theme.dim

  implicitHeight: Px.snap(text === "" ? Theme.controlHeight : Style.space(32))
  implicitWidth: text === "" ? implicitHeight : Px.snap(row.implicitWidth + Theme.controlPadX * 2)
  radius: height / 2
  opacity: press.usable ? 1 : 0.45
  scale: press.held ? (text === "" ? 0.95 : Theme.pressScale) : 1
  color: solid ? (press.hot ? Qt.lighter(tint, 1.1) : tint)
       : ghost ? (press.hot ? Theme.pressWash : checked ? Util.alpha(tint, 0.14) : "transparent")
       : press.hot ? tint : Util.alpha(tint, 0.08)
  border.width: solid || ghost ? 0 : Px.line
  border.color: Util.alpha(tint, 0.5)
  Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }
  Behavior on opacity { NumberAnimation { duration: Theme.dur(120) } }

  Row {
    id: row
    x: Px.snap((root.width - width) / 2)
    y: Px.snap((root.height - height) / 2)
    spacing: Theme.iconGap
    CallGlyph {
      anchors.verticalCenter: parent.verticalCenter
      glyph: root.glyph
      busy: root.busy
      color: root._ink
    }
    AppText {
      visible: root.text !== ""
      anchors.verticalCenter: parent.verticalCenter
      text: root.text
      strong: root._filled
      tone: "inherit"
      color: root._ink
    }
  }

  CallPress {
    id: press
    anchors.fill: parent
    label: root.text
    tip: root.text === "" ? label : ""
    ringRadius: root.radius
    onActivated: id => root.activated(id)
  }
}
