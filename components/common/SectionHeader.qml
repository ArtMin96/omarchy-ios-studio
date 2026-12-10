import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// A quiet label that introduces a group, then a hairline rule, with optional trailing items.
//   SectionHeader { text: "Installed apps"; detail: "12"; trailing: [ ActionButton { kind: "ghost"; compact: true; … } ] }
//   glyph: an optional glyph before the label (dim)
//   badge: 12             a count pill after the label, the same pill as Card's `badge` ("" / 0 hides it);
//                         badgeLevel: "" = accent, "quiet" = dim (counts that only inform), ok/warn/error tint it
// Sentence case as written (no uppercase): hierarchy comes from size, weight and alpha.
Item {
  id: root
  property string text: ""
  property string detail: ""
  property string glyph: ""
  property var badge: ""
  property string badgeLevel: ""
  readonly property bool _hasBadge: badge !== undefined && badge !== null && badge !== "" && badge !== 0
  property alias trailing: trail.data

  implicitHeight: Math.max(label.implicitHeight, trail.implicitHeight)
  implicitWidth: label.implicitWidth + trail.implicitWidth

  RowLayout {
    anchors.fill: parent
    spacing: 0
    Icon {
      visible: root.glyph !== ""
      Layout.rightMargin: Theme.iconGap
      glyph: root.glyph
      size: Style.font.bodySmall
      color: Theme.dim
    }
    AppText {
      id: label
      text: root.text
      size: "body"
      strong: true
    }
    AppText {
      visible: root.detail !== ""
      Layout.leftMargin: Theme.gapSm
      Layout.alignment: Qt.AlignBaseline
      text: root.detail
      size: "caption"
      tone: "faint"
    }
    Badge {
      visible: root._hasBadge
      Layout.leftMargin: Theme.gapSm
      Layout.alignment: Qt.AlignVCenter
      text: root._hasBadge ? String(root.badge) : ""
      quiet: root.badgeLevel === "quiet"
      level: root.badgeLevel === "" || root.badgeLevel === "quiet" ? "info" : root.badgeLevel
    }
    Rectangle {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      Layout.leftMargin: Theme.gapMd
      height: Style.spacing.hairline
      color: Theme.hairline
    }
    // No gap while nothing trails, so the rule runs to the right edge like the content below it.
    Row { id: trail; spacing: Theme.gapXs; Layout.alignment: Qt.AlignVCenter; Layout.leftMargin: implicitWidth > 0 ? Theme.gapMd : 0 }
  }
}
