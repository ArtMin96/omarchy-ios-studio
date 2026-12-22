import QtQuick
import qs.Commons
import "../common"

// A glyph centred on its ink in a square box (IconBadge's rule: a Nerd Font icon's ink is wider than its advance and
// sits off the line's centre), so it lines up with a label or a circle. `busy` shows the turning sync glyph.
Item {
  id: root
  property string glyph: ""
  property bool busy: false
  property real size: Style.font.icon
  property color color: Theme.fg

  implicitWidth: Math.round(size * 1.15)
  implicitHeight: implicitWidth

  TextMetrics { id: ink; font: icon.font; text: icon.glyph }
  Icon {
    id: icon
    readonly property rect box: ink.tightBoundingRect
    x: Px.snap(root.width / 2 - (box.x + box.width / 2 - ink.advanceWidth / 2) - width / 2)
    y: Px.snap(root.height / 2 - (baselineOffset + box.y + box.height / 2))
    visible: !root.busy
    glyph: root.glyph
    size: root.size
    color: root.color
  }
  Loader {
    anchors.centerIn: parent
    active: root.busy
    sourceComponent: Icon { glyph: String.fromCodePoint(0xF04E6); spinning: true; size: root.size; color: root.color }
  }
}
