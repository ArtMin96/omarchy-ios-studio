import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// A selectable list row on the shared cursor model: glyph, title, subtitle, meta text and trailing controls.
// Visuals come only from `hasCursor`/`current` (bind both from the page's cursor state; `hovered` lets the
// mouse move the cursor): a rounded wash for the cursor, an accent tint for the current row.
//   ListRow {
//     glyph: Model.Glyph.apps; title: app.name; subtitle: app.bundleId; meta: "1.2.0"
//     glyphBadge: true; glyphColor: Theme.hueDevice      // the glyph in a 28 px tinted circle
//     trailingOnHover: true                               // trailing controls show on hover / cursor only
//     hasCursor: page.cursor === index
//     onHovered: function(h) { if (h) page.cursor = index }
//     onClicked: page.open(index)
//     trailing: [ IconButton { glyph: Model.Glyph.play; tooltip: "Launch" } ]
//   }
// The meta caption sits on the title's line (under the subtitle in narrow rows).
Rectangle {
  id: root
  property string glyph: ""
  property color glyphColor: Theme.dim
  property bool glyphBadge: false
  property string title: ""
  property string subtitle: ""
  property string meta: ""
  property string badgeLevel: ""        // shows a StatusPill-coloured dot before the meta
  property bool hasCursor: false
  property bool current: false
  property bool trailingOnHover: false
  property alias trailing: trail.data
  property alias leading: lead.data
  readonly property bool hot: hasCursor || rowHover.hovered

  signal clicked()
  signal doubleClicked()
  signal hovered(bool isHovered)

  // Narrow rows put the meta text under the subtitle so the title keeps its room.
  readonly property bool narrow: width > 0 && width < Style.space(560)

  implicitHeight: Math.max(Style.space(44), row.implicitHeight + Style.spacing.lg * 2)
  implicitWidth: Style.space(320)
  radius: Theme.radiusSmall
  color: hasCursor ? Theme.hoverWash : (current ? Util.alpha(Commons.Color.accent, 0.10) : "transparent")
  border.width: current && !hasCursor ? Style.normalBorderWidth : 0
  border.color: Util.alpha(Commons.Color.accent, 0.28)
  Behavior on color { ColorAnimation { duration: Theme.dur(120) } }

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.leftMargin: Style.spacing.rowPaddingX
    anchors.rightMargin: Style.spacing.md
    spacing: Style.spacing.xxl

    Item { id: lead; implicitWidth: childrenRect.width; implicitHeight: childrenRect.height; visible: children.length > 0 }
    IconBadge {
      visible: root.glyph !== "" && root.glyphBadge
      glyph: root.glyph
      tint: Qt.colorEqual(root.glyphColor, Theme.dim) ? Commons.Color.foreground : root.glyphColor
      fillAlpha: Qt.colorEqual(root.glyphColor, Theme.dim) ? 0.07 : 0.15
      glyphColor: Qt.colorEqual(root.glyphColor, Theme.dim) ? (root.hasCursor ? Commons.Color.foreground : Theme.dim) : root.glyphColor
    }
    Icon {
      visible: root.glyph !== "" && !root.glyphBadge
      glyph: root.glyph
      color: root.hasCursor ? Commons.Color.foreground : root.glyphColor
      size: Style.font.iconLarge
      Layout.preferredWidth: Style.font.iconLarge * 1.4
    }
    ColumnLayout {
      Layout.fillWidth: true
      spacing: Style.spacing.xxs
      RowLayout {
        Layout.fillWidth: true
        spacing: Style.spacing.md
        AppText { Layout.fillWidth: true; text: root.title; elide: Text.ElideRight; strong: true }
        Badge { visible: root.badgeLevel !== ""; level: root.badgeLevel; Layout.alignment: Qt.AlignVCenter }
        AppText {
          visible: !root.narrow && root.meta !== ""
          Layout.alignment: Qt.AlignBaseline
          Layout.maximumWidth: root.width * 0.35
          text: root.meta; size: "small"; tone: "faint"; elide: Text.ElideRight
        }
      }
      AppText { Layout.fillWidth: true; visible: root.subtitle !== ""; text: root.subtitle; size: "small"; tone: "dim"; elide: Text.ElideRight }
      AppText { Layout.fillWidth: true; visible: root.narrow && root.meta !== ""; text: root.meta; size: "small"; tone: "faint"; elide: Text.ElideRight }
    }
    Row {
      id: trail
      spacing: Style.spacing.xxs
      Layout.alignment: Qt.AlignVCenter
      opacity: !root.trailingOnHover || root.hot ? 1 : 0
      enabled: opacity > 0.01
      Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
    }
  }

  HoverHandler { id: rowHover }
  MouseArea {
    anchors.fill: parent
    z: -1
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    onContainsMouseChanged: root.hovered(containsMouse)
    onClicked: root.clicked()
    onDoubleClicked: root.doubleClicked()
  }
}
