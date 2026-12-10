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
// Inside a Card (in a ColumnLayout), `bleed: true` lines the glyph and the trailing controls up with the card's
// content edges while the cursor wash reaches out by Theme.rowPadX on both sides, the same distance from the
// card border left and right (instead of negative Layout margins on the row).
Rectangle {
  id: root
  property string glyph: ""
  property color glyphColor: Theme.dim
  property bool glyphBadge: false
  property string title: ""
  property string subtitle: ""
  property string meta: ""
  property string badgeLevel: ""        // a level-coloured dot 6 px after the title text
  property bool hasCursor: false
  property bool current: false
  property bool trailingOnHover: false
  property bool bleed: false
  readonly property int _padL: Theme.rowPadX
  readonly property int _padR: bleed ? Theme.rowPadX : Theme.gapSm
  property alias trailing: trail.data
  property alias leading: lead.data
  readonly property bool hot: hasCursor || rowHover.hovered

  signal clicked()
  signal doubleClicked()
  signal hovered(bool isHovered)

  // Narrow rows put the meta text under the subtitle so the title keeps its room.
  readonly property bool narrow: width > 0 && width < Style.space(560)

  Layout.leftMargin: bleed ? -Theme.rowPadX : 0
  Layout.rightMargin: bleed ? -Theme.rowPadX : 0
  implicitHeight: Math.max(Theme.rowHeight, row.implicitHeight + Theme.gapMd * 2)
  implicitWidth: Style.space(320)
  radius: Theme.radiusSmall
  color: hasCursor ? Theme.hoverWash : (current ? Util.alpha(Commons.Color.accent, 0.10) : "transparent")
  border.width: current && !hasCursor ? Style.normalBorderWidth : 0
  border.color: Util.alpha(Commons.Color.accent, 0.28)
  Behavior on color { ColorAnimation { duration: Theme.dur(120) } }

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.leftMargin: root._padL
    anchors.rightMargin: root._padR
    spacing: Theme.gapLg

    Item { id: lead; implicitWidth: childrenRect.width; implicitHeight: childrenRect.height; visible: implicitWidth > 0 }
    IconBadge {
      visible: root.glyph !== "" && root.glyphBadge
      glyph: root.glyph
      tint: Qt.colorEqual(root.glyphColor, Theme.dim) ? Commons.Color.foreground : root.glyphColor
      fillAlpha: Qt.colorEqual(root.glyphColor, Theme.dim) ? 0.07 : 0.15
      glyphColor: Qt.colorEqual(root.glyphColor, Theme.dim) ? (root.hasCursor ? Commons.Color.foreground : Theme.dim) : root.glyphColor
    }
    // A plain glyph takes the badge's column (Theme.badgeSize) with its ink on the column's left edge, so its
    // title starts where glyphBadge rows' titles do and the glyph where their badges do.
    Item {
      visible: root.glyph !== "" && !root.glyphBadge
      Layout.preferredWidth: Theme.badgeSize
      Layout.preferredHeight: plainIcon.implicitHeight
      TextMetrics { id: plainInk; font: plainIcon.font; text: plainIcon.glyph }
      Icon {
        id: plainIcon
        x: -Math.round(plainInk.tightBoundingRect.x)
        anchors.verticalCenter: parent.verticalCenter
        glyph: root.glyph
        color: root.hasCursor ? Commons.Color.foreground : root.glyphColor
        size: Style.font.iconLarge
        horizontalAlignment: Text.AlignLeft
      }
    }
    ColumnLayout {
      Layout.fillWidth: true
      spacing: Theme.gapXxs
      // title, the badgeLevel dot 6 px after the title's text (centred on its line), then the meta at the right.
      // Placed by hand in a fill box: a layout reading its own width to size the title rearranges recursively.
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.gapMd
        Item {
          id: titleBox
          Layout.fillWidth: true
          implicitWidth: titleText.implicitWidth + (dot.visible ? Theme.gapSm + dot.implicitWidth : 0)
          implicitHeight: titleText.implicitHeight
          baselineOffset: titleText.baselineOffset      // the meta lines up on the title's baseline
          AppText {
            id: titleText
            width: Math.max(0, Math.min(implicitWidth, titleBox.width - (dot.visible ? Theme.gapSm + dot.width : 0)))
            text: root.title; elide: Text.ElideRight; strong: true
          }
          Badge {
            id: dot
            visible: root.badgeLevel !== ""
            level: root.badgeLevel
            // 6 px of background between the ink of the (elided) title and of the dot, not its advance box
            // (the tight rect runs 1 px past the painted ink)
            x: Math.round(shownInk.tightBoundingRect.x + shownInk.tightBoundingRect.width) + Theme.gapSm - Style.space(1)
            anchors.verticalCenter: titleText.verticalCenter
            TextMetrics {
              id: elided
              font: titleText.font
              text: dot.visible ? titleText.text : ""
              elide: Qt.ElideRight
              elideWidth: titleText.width
            }
            TextMetrics { id: shownInk; font: titleText.font; text: elided.elidedText }
          }
        }
        AppText {
          id: metaText
          visible: !root.narrow && root.meta !== ""
          Layout.alignment: Qt.AlignBaseline
          Layout.maximumWidth: root.width * 0.35
          text: root.meta; size: "small"; tone: "faint"; elide: Text.ElideRight
        }
      }
      AppText { Layout.fillWidth: true; visible: root.subtitle !== ""; text: root.subtitle; size: "small"; tone: "dim"; elide: Text.ElideRight }
      AppText { Layout.fillWidth: true; visible: root.narrow && root.meta !== ""; text: root.meta; size: "small"; tone: "faint"; elide: Text.ElideRight }
    }
    // Takes no room (nor a spacing gap) while empty; children of mixed heights share one centre line.
    Row {
      id: trail
      spacing: Theme.gapXs
      visible: implicitWidth > 0
      Layout.alignment: Qt.AlignVCenter
      // bled rows: a trailing ghost / icon button's ink (not its box) meets the content edge, like headers
      Layout.rightMargin: root.bleed ? -Theme.ghostBleed(Theme.lastShown(trail.children)) : 0
      onChildrenChanged: _center()
      Component.onCompleted: _center()
      function _center() {
        for (let i = 0; i < children.length; i++) {
          const c = children[i]
          c.y = Qt.binding(function() { return ((trail.height - c.height) / 2) | 0 })
        }
      }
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
