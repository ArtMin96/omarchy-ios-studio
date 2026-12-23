import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// The card primitive: a quiet rounded surface (alpha layers, no shadow) with an optional header.
//   Card {
//     title: "Apple ID"; glyph: Model.Glyph.apple; subtitle: "Free team"
//     badge: 3; meta: "updated 2 min ago"                 // count pill after the title, caption on the right
//     actions: [ IconButton { glyph: Model.Glyph.refresh; onClicked: … } ]     // also `trailing`
//     AppText { text: "…" }                 // body content (a ColumnLayout)
//   }
// Header extras:
//   glyphBadge: true      the glyph in a 28 px tinted circle (IconBadge) in `glyphColor`
//   collapsible: true     the header toggles `expanded` (chevron turns, body fades); signal toggled(expanded)
//   prominent: true       washes the card in `accent` (0.07 fill, 0.32 border) and tints the glyph: the
//                         page's hero / next step, at most one per page
// A card with only a header (no body content) centres its actions on the title and subtitle together, and the
// subtitle wraps before them. With a body, or `collapsible`, they sit on the title's line: a button with a fill or an
// outline that is taller than it (28 px) reaches onto the subtitle's first line, so the subtitle wraps before the
// actions there too, or starts below them where that would leave it less than half of the header. It never runs
// under a button's box (ghost and icon buttons are bare until hovered and stay on the title's line).
// `hasCursor`/`clickable` turn it into a large hit target (Home cards): hover lifts the fill and lights the
// border in `edgeColor`, press scales it a little; `hoverChevron: true` fades a chevron in at the right.
// `accentEdge` (older name) is the prominent look in `edgeColor`.
Rectangle {
  id: root

  property string title: ""
  property string subtitle: ""
  property string glyph: ""
  property color glyphColor: Theme.dim
  property bool glyphBadge: false
  property var badge: ""                 // count or short text shown as a pill after the title ("" / 0 hides it)
  property string badgeLevel: ""         // "" = accent pill; ok/warn/error tint it
  property string meta: ""
  property bool subtitleWrap: false      // true: the subtitle wraps to as many lines as it needs (else 2, then …)
  property bool hasCursor: false
  property bool clickable: false
  property bool hoverChevron: false
  property bool collapsible: false
  property bool expanded: true
  property bool prominent: false
  property color accent: Commons.Color.accent
  property bool accentEdge: false
  property color edgeColor: Commons.Color.accent
  property real contentSpacing: Theme.gapMd
  property real padding: Theme.cardPadding
  property alias actions: actionsRow.data
  property alias trailing: actionsRow.data
  default property alias content: body.data
  readonly property bool hot: hasCursor || (clickable && hover.hovered)
  readonly property bool _washed: prominent || accentEdge
  readonly property color _wash: prominent ? accent : edgeColor
  readonly property bool _headerOnly: !collapsible && body.children.length === 0
  readonly property bool _centreActions: _headerOnly && subtitle !== ""
  // a trailing ghost button's text meets the content edge; not when the fold chevron follows
  readonly property real _actionsMargin: collapsible ? 0 : -Theme.ghostBleed(Theme.lastShown(actionsRow.children))
  readonly property bool _hasBadge: badge !== undefined && badge !== null && badge !== "" && badge !== 0
  // How far what the actions show reaches below the title's line (they are centred on it), and whether that is onto
  // the subtitle. Then the subtitle keeps `_dodge` free at its right (up to the actions' left edge and a gap), or, when
  // less than half of the header would be left for it, starts below the actions instead.
  readonly property real _actionsDrop: _centreActions ? 0
      : Math.max(0, actionsSlot.y + actionsRow.y + _shownBottom(actionsRow, -actionsRow.y) - titleLine.height)
  // The lowest edge of what `item` shows at rest, `top` being its parent's place. A ghost button and an icon button
  // show nothing that low: they are bare until hovered, and their text or glyph is no taller than the title. An item
  // that only lays others out (a Row of a pill and an icon button) shows what they show.
  function _shownBottom(item, top) {
    if (!item || !item.visible || item.width <= 0 || item.height <= 0) return 0
    if (Theme.ghostBleed(item) > 0 && item.checked !== true) return 0
    const kids = item.children
    if (item.color !== undefined || kids.length === 0) return top + item.y + item.height     // draws itself
    let low = 0
    for (let i = 0; i < kids.length; i++) low = Math.max(low, _shownBottom(kids[i], top + item.y))
    return low
  }
  readonly property bool _actionsOnSubtitle: subtitle !== "" && _actionsDrop > titles.spacing
  readonly property real _dodge: _actionsOnSubtitle ? Math.max(0, titleLine.width - actionsSlot.x + Theme.gapLg) : 0
  readonly property bool _subtitleBelow: _actionsOnSubtitle && titleLine.width - _dodge < titleLine.width / 2

  signal clicked()
  signal toggled(bool expanded)

  radius: Theme.radius
  color: _washed ? Theme.tintFill(_wash) : (hot ? Theme.surfaceHover : Theme.surface)
  border.width: Style.normalBorderWidth
  border.color: _washed ? (hot ? Theme.hotBorder(_wash) : Theme.tintBorder(_wash)) : (hot ? Theme.hotBorder(edgeColor) : Theme.hairline)
  implicitWidth: Style.space(280)
  implicitHeight: col.implicitHeight + padding * 2
  scale: clickable && tap.pressed ? Theme.pressScaleTile : 1

  Behavior on color { ColorAnimation { duration: Theme.durHover } }
  Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

  ColumnLayout {
    id: col
    anchors.fill: parent
    anchors.margins: root.padding
    spacing: root.contentSpacing

    RowLayout {
      id: header
      Layout.fillWidth: true
      visible: root.title !== "" || actionsRow.children.length > 0
      spacing: 0                 // each item brings its gap as a margin, so an empty actions slot takes no room

      IconBadge {
        id: headBadge
        visible: root.glyphBadge && root.glyph !== ""
        Layout.alignment: Qt.AlignVCenter
        glyph: root.glyph
        tint: root._washed && Qt.colorEqual(root.glyphColor, Theme.dim) ? root._wash : root.glyphColor
      }
      // Without a badge the glyph shares the title's line (centred on it, not on title + subtitle);
      // the subtitle starts on the card's content edge, like the body below it.
      ColumnLayout {
        id: titles
        Layout.fillWidth: true
        Layout.leftMargin: headBadge.visible ? Theme.gapLg : 0   // the same 12 px as ListRow / QuietNote, so titles share an edge
        spacing: Theme.gapXxs
        RowLayout {
          id: titleLine
          Layout.fillWidth: true
          spacing: 0
          Icon {
            id: headGlyph
            visible: root.glyph !== "" && !root.glyphBadge
            glyph: root.glyph
            color: root._washed && Qt.colorEqual(root.glyphColor, Theme.dim) ? root._wash : root.glyphColor
            size: Style.font.icon
          }
          AppText {
            id: titleText
            // with a badge the spacer after it takes the free room, so the title keeps its full width
            Layout.fillWidth: !root._hasBadge
            Layout.leftMargin: headGlyph.visible ? Theme.gapSm : 0
            Layout.maximumWidth: root._hasBadge ? implicitWidth : Number.POSITIVE_INFINITY
            text: root.title
            rightPadding: hoverChev.wanted && !root._hasBadge ? hoverChev.implicitWidth + Theme.gapSm : 0
            size: "title"
            strong: true
            elide: Text.ElideRight
          }
          Badge {
            visible: root._hasBadge
            Layout.leftMargin: Theme.gapSm
            text: root._hasBadge ? String(root.badge) : ""
            level: root.badgeLevel === "" ? "info" : root.badgeLevel
          }
          Item { visible: root._hasBadge; Layout.fillWidth: true }
          // Meta, actions and the chevron sit on the title's line; the actions may be taller than it
          // (28 px buttons) and overflow it evenly instead of pushing the subtitle down (it keeps clear of them).
          AppText {
            visible: root.meta !== ""
            Layout.leftMargin: Theme.gapSm + Theme.gapXs
            Layout.maximumWidth: root.width * 0.35
            text: root.meta
            size: "small"
            tone: "faint"
            elide: Text.ElideRight
          }
          // Never `visible: false` while it's empty: that would hide the actions in it too, and one that is shown
          // later could never bring the slot back.
          Item {
            id: actionsSlot
            Layout.leftMargin: implicitWidth > 0 ? Theme.gapSm + Theme.gapXs : 0
            Layout.rightMargin: root._centreActions ? 0 : root._actionsMargin
            Layout.minimumWidth: implicitWidth       // short of room the title elides: the actions never slide over it
            implicitWidth: root._centreActions ? 0 : actionsRow.implicitWidth
            implicitHeight: titleText.implicitHeight
            Row {
              id: actionsRow
              parent: root._centreActions ? centredSlot : actionsSlot
              anchors.verticalCenter: parent.verticalCenter
              anchors.right: parent.right
              spacing: Theme.gapXs
            }
          }
          // The hover chevron of a clickable card takes no room: a zero-width item whose glyph ends at the
          // content edge, shown only on cards with nothing else there (meta or actions already end the line).
          Icon {
            id: hoverChev
            readonly property bool wanted: root.hoverChevron && root.clickable && !root.collapsible
                                           && root.meta === "" && actionsRow.implicitWidth === 0
            visible: wanted
            Layout.preferredWidth: 0
            horizontalAlignment: Text.AlignRight
            glyph: Model.Glyph.chevronRight
            size: Style.font.bodySmall
            color: root.edgeColor
            opacity: root.hot ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.durBase } }
          }
          Icon {   // the fold chevron of a collapsible card
            visible: root.collapsible
            Layout.leftMargin: Theme.gapSm
            glyph: Model.Glyph.chevronDown
            size: Style.font.bodySmall
            color: headHover.hovered ? Commons.Color.foreground : Theme.dim
            rotation: root.expanded ? 0 : -90
            Behavior on rotation { NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }
          }
        }
        AppText {
          Layout.fillWidth: true
          Layout.rightMargin: root._subtitleBelow ? 0 : root._dodge
          Layout.topMargin: root._subtitleBelow ? root._actionsDrop : 0     // the title's gap again, under the actions
          visible: root.subtitle !== ""
          text: root.subtitle
          size: "small"
          tone: "dim"
          wrapMode: Text.Wrap
          maximumLineCount: root.subtitleWrap ? undefined : 2   // undefined resets it: no limit
          elide: root.subtitleWrap ? Text.ElideNone : Text.ElideRight
        }
      }
      Item {
        id: centredSlot
        Layout.alignment: Qt.AlignVCenter
        Layout.leftMargin: implicitWidth > 0 ? Theme.gapLg : 0
        Layout.rightMargin: root._centreActions ? root._actionsMargin : 0
        implicitWidth: root._centreActions ? actionsRow.implicitWidth : 0
        implicitHeight: root._centreActions ? actionsRow.implicitHeight : 0
      }
      HoverHandler { id: headHover; enabled: root.collapsible; cursorShape: Qt.PointingHandCursor }
      TapHandler { enabled: root.collapsible; onTapped: { root.expanded = !root.expanded; root.toggled(root.expanded) } }
    }

    ColumnLayout {
      id: body
      Layout.fillWidth: true
      Layout.fillHeight: true
      visible: !root._headerOnly && (!root.collapsible || root.expanded)    // an empty body would leave its gap
      opacity: visible ? 1 : 0
      spacing: root.contentSpacing
      Behavior on opacity { NumberAnimation { duration: Theme.durBase } }
    }
  }

  HoverHandler { id: hover; enabled: root.clickable; cursorShape: Qt.PointingHandCursor }
  TapHandler { id: tap; enabled: root.clickable; onTapped: root.clicked() }
}
