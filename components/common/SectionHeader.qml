import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// A quiet label that introduces a group, then a hairline rule, with optional trailing items.
//   SectionHeader { text: "Installed apps"; detail: "12"; trailing: [ ActionButton { kind: "ghost"; compact: true; … } ] }
//   glyph: an optional glyph before the label (dim)
// Sentence case as written (no uppercase): hierarchy comes from size, weight and alpha.
Item {
  id: root
  property string text: ""
  property string detail: ""
  property string glyph: ""
  property alias trailing: trail.data

  implicitHeight: Math.max(label.implicitHeight, trail.implicitHeight)
  implicitWidth: label.implicitWidth + trail.implicitWidth

  RowLayout {
    anchors.fill: parent
    spacing: 0
    Icon {
      visible: root.glyph !== ""
      Layout.rightMargin: Style.spacing.md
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
      Layout.leftMargin: Style.spacing.md
      Layout.alignment: Qt.AlignBaseline
      text: root.detail
      size: "caption"
      tone: "faint"
    }
    Rectangle {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      Layout.leftMargin: Style.spacing.xl
      height: Style.spacing.hairline
      color: Theme.hairline
    }
    // No gap while nothing trails, so the rule runs to the right edge like the content below it.
    Row { id: trail; spacing: Style.spacing.xs; Layout.alignment: Qt.AlignVCenter; Layout.leftMargin: implicitWidth > 0 ? Style.spacing.md : 0 }
  }
}
