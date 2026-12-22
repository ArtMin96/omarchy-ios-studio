import QtQuick
import qs.Commons
import "../common"

// One control of a call: a glyph over a short label on a quiet tile. `checked` is what is on now (the keypad),
// never what was only clicked.
Rectangle {
  id: root
  property alias guard: press.guard
  property alias callId: press.callId
  property alias usable: press.usable
  property alias busy: press.busy
  property alias label: press.label
  property string text: ""
  property string glyph: ""
  property bool checked: false
  signal activated(string callId)

  implicitHeight: Px.snap(Style.space(52))
  radius: Theme.radiusSmall
  opacity: press.usable ? 1 : 0.45
  scale: press.held ? Theme.pressScale : 1
  color: checked ? Util.alpha(Theme.accent, press.hot ? 0.24 : 0.16) : press.held ? Theme.pressWash : press.hot ? Theme.hoverWash : Theme.surface
  border.width: Px.line
  border.color: checked ? Theme.tintBorder(Theme.accent, true) : press.hot ? Theme.hairlineHot : Theme.hairline
  Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

  Column {
    width: parent.width
    y: Px.snap((root.height - height) / 2)
    spacing: Theme.gapXs
    CallGlyph {
      x: Px.snap((root.width - width) / 2)
      glyph: root.glyph
      busy: root.busy
      size: Style.font.heading
      color: root.checked ? Theme.accent : Theme.fg
    }
    AppText {
      x: Theme.gapXs
      width: root.width - Theme.gapXs * 2
      horizontalAlignment: Text.AlignHCenter
      text: root.text
      size: "caption"
      tone: root.checked ? "accent" : "dim"
      elide: Text.ElideRight
    }
  }

  CallPress {
    id: press
    anchors.fill: parent
    label: root.text
    ringRadius: root.radius
    onActivated: id => root.activated(id)
  }
}
