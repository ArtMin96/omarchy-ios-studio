import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// A number in the metric-tile style: a caption with a coloured glyph, a big bold value, a short line under
// it, and optionally a pill meter (with a marker) or any extra content. `clickable` lights the border in
// `tint` on hover and fades in a chevron.
//   StatTile { label: "Signing"; glyph: Model.Glyph.cert; value: "3 days"; valueColor: Theme.warn
//              sub: "until your apps need re-signing"; meter: 3 / 7; tint: Theme.warn }
//   StatTile { label: "CPU"; value: "12 %"; tint: Theme.blue; compact: true; clickable: true; onClicked: … }
Rectangle {
  id: root
  property string label: ""
  property string glyph: ""
  property string value: ""
  property string unit: ""                 // small text after the value ("GB")
  property string sub: ""
  property color tint: Commons.Color.accent
  property color valueColor: Commons.Color.foreground
  property real meter: -1                  // 0…1 shows a pill meter; -1 hides it
  property real marker: -1                 // 0…1 draws a marker line on the meter
  property bool compact: false             // heading-size value and tighter padding
  property bool clickable: false
  default property alias extra: extraCol.data
  readonly property bool hot: clickable && hover.hovered

  signal clicked()

  property real padding: Theme.tilePadding  // inner padding (compact tiles use Theme.controlPadXCompact)
  readonly property int pad: compact ? Theme.controlPadXCompact : padding

  radius: Theme.radius
  color: hot ? Theme.surfaceHover : Theme.surface
  border.width: Style.normalBorderWidth
  border.color: hot ? Theme.hotBorder(tint) : Theme.hairline
  implicitWidth: Style.space(160)
  implicitHeight: col.implicitHeight + pad * 2
  scale: clickable && tap.pressed ? Theme.pressScaleTile : 1
  Behavior on color { ColorAnimation { duration: Theme.durHover } }
  Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

  ColumnLayout {
    id: col
    x: root.pad
    y: root.pad
    width: root.width - root.pad * 2
    spacing: Theme.gapXs

    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.iconGap
      Icon { visible: root.glyph !== ""; glyph: root.glyph; color: root.tint; size: Style.font.bodySmall }
      AppText { Layout.fillWidth: true; text: root.label; size: "caption"; tone: "dim"; elide: Text.ElideRight }
      Icon {
        visible: root.clickable
        glyph: Model.Glyph.chevronRight
        size: Style.font.bodySmall
        color: root.tint
        opacity: root.hot ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.durBase } }
      }
    }
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapXs
      AppText {
        Layout.fillWidth: root.unit === ""
        text: root.value
        size: root.compact ? "heading" : "display"
        strong: true
        tone: "inherit"
        color: root.valueColor
        elide: Text.ElideRight
        Behavior on color { ColorAnimation { duration: Theme.durBase } }
      }
      AppText { visible: root.unit !== ""; Layout.fillWidth: true; Layout.alignment: Qt.AlignBaseline; text: root.unit; size: "small"; tone: "dim"; elide: Text.ElideRight }
    }
    AppText { Layout.fillWidth: true; visible: root.sub !== ""; text: root.sub; size: "caption"; tone: "dim"; elide: Text.ElideRight }
    ProgressTrack {
      Layout.fillWidth: true
      Layout.topMargin: Theme.gapXs
      visible: root.meter >= 0
      value: Math.max(0, root.meter)
      marker: root.marker
      color: root.tint
    }
    ColumnLayout { id: extraCol; Layout.fillWidth: true; visible: children.length > 0; spacing: Theme.gapSm }
  }

  HoverHandler { id: hover; enabled: root.clickable; cursorShape: Qt.PointingHandCursor }
  TapHandler { id: tap; enabled: root.clickable; onTapped: root.clicked() }
}
