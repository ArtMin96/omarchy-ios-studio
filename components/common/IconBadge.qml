import QtQuick
import qs.Commons
import qs.Commons as Commons

// A glyph in a tinted circle: list rows, card headers, empty states, heroes.
//   IconBadge { glyph: Model.Glyph.phone; tint: Theme.hueDevice }                  // 28 px
//   IconBadge { glyph: Model.Glyph.check; tint: Theme.success; size: Theme.heroBadgeSize; bordered: true }
//   IconBadge { glyph: Model.Glyph.sync; tint: Theme.accent; spinning: true }
// `text` shows a short label (a step number) instead of the glyph.
Rectangle {
  id: root
  property string glyph: ""
  property string text: ""
  property color tint: Commons.Color.accent
  // `tint` is the hue; `color` (the circle fill) follows it at `fillAlpha`.
  property int size: Theme.badgeSize
  property bool spinning: false
  property bool bordered: false
  property real fillAlpha: 0.15
  property color glyphColor: tint
  property real glyphSize: size >= Style.space(56) ? Style.font.display
                         : size >= Theme.heroBadgeSize ? Style.font.heading
                         : size >= Theme.badgeSize ? Style.font.icon : Style.font.bodySmall

  implicitWidth: size
  implicitHeight: size
  radius: width / 2
  color: Util.alpha(tint, fillAlpha)
  border.width: bordered ? Style.normalBorderWidth : 0
  border.color: Util.alpha(tint, 0.35)
  Behavior on color { ColorAnimation { duration: Theme.durBase } }

  Icon {
    anchors.centerIn: parent
    visible: root.text === ""
    glyph: root.glyph
    size: root.glyphSize
    color: root.glyphColor
    spinning: root.spinning
  }
  AppText {
    anchors.centerIn: parent
    visible: root.text !== ""
    text: root.text
    size: root.size >= Theme.heroBadgeSize ? "title" : "small"
    strong: true
    tone: "inherit"
    color: root.glyphColor
  }
}
