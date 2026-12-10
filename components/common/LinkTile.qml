import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// A slim tile that goes somewhere: glyph, label, a hint on the right and a chevron. Hover lights the
// border and chevron in `tint`.
//   LinkTile { glyph: Model.Glyph.rocket; label: "Open Setup"; hint: "14 of 14"; tint: Theme.accent; onClicked: … }
Rectangle {
  id: root
  property string label: ""
  property string glyph: ""
  property string hint: ""
  property string tooltip: ""
  property color tint: Commons.Color.accent
  property bool hasCursor: false
  readonly property bool hot: hasCursor || hover.hovered

  signal clicked()

  radius: Theme.radius
  color: hot ? Theme.surfaceHover : Theme.surface
  border.width: Style.normalBorderWidth
  border.color: hot ? Theme.hotBorder(tint) : Theme.hairline
  implicitHeight: Theme.controlHeight + Theme.gapMd
  implicitWidth: row.implicitWidth + Theme.tilePadding + Theme.gapMd
  scale: tap.pressed ? 0.99 : 1
  opacity: enabled ? 1 : 0.45
  Behavior on color { ColorAnimation { duration: Theme.durHover } }
  Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.leftMargin: Theme.tilePadding
    anchors.rightMargin: Theme.gapMd
    spacing: Theme.gapMd
    Icon { visible: root.glyph !== ""; glyph: root.glyph; color: root.tint; size: Style.font.icon }
    AppText { Layout.fillWidth: true; text: root.label; size: "small"; tone: root.hot ? "primary" : "dim"; elide: Text.ElideRight }
    AppText { visible: root.hint !== ""; text: root.hint; size: "caption"; tone: root.hot ? "dim" : "faint"; elide: Text.ElideRight; Layout.maximumWidth: root.width * 0.45 }
    Icon { glyph: Model.Glyph.chevronRight; size: Style.font.bodySmall; color: root.hot ? root.tint : Theme.faint }
  }

  HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
  TapHandler { id: tap; onTapped: root.clicked() }
  PanelToolTip { visible: root.tooltip !== "" && hover.hovered; text: root.tooltip }
}
