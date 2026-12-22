import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../common"

// The popup's rounded card, which grows and shrinks by moving its bottom edge (its top edge with `fromBottom`): a cap
// that stays, a cap that slides (a transform) and a strip between them that stretches (a transform), so nothing is
// laid out while it moves.
// Opaque, so the caps can overlap: the popups' background, and the hairline blended onto it.
Item {
  id: root
  property bool fromBottom: false
  property real shown: height            // the height drawn; it follows `height`
  transform: Translate { y: root.fromBottom ? root.height - root.shown : 0 }
  readonly property color base: Commons.Color.popups.background
  readonly property color fill: Qt.rgba(base.r, base.g, base.b, 1)
  readonly property color edge: Qt.tint(fill, Theme.hairlineHot)
  readonly property real corner: Px.snap(Theme.radiusLarge)
  Behavior on shown { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }

  component Sheet: Item {                // one colour's rounded shape, `inset` from the card's edge all round
    id: sheet
    property real inset: 0
    property color color
    readonly property real corner: root.corner - inset
    readonly property real tall: root.shown - inset * 2
    x: inset
    y: inset
    width: root.width - inset * 2
    Rectangle { width: parent.width; height: sheet.corner * 2; radius: sheet.corner; color: sheet.color }
    Rectangle { width: parent.width; height: sheet.corner * 2; radius: sheet.corner; color: sheet.color
                transform: Translate { y: sheet.tall - sheet.corner * 2 } }
    Rectangle { y: sheet.corner; width: parent.width; height: 1; color: sheet.color
                transform: Scale { yScale: Math.max(1, sheet.tall - sheet.corner * 2) } }
  }
  Sheet { color: root.edge }
  Sheet { color: root.fill; inset: Px.line }
}
