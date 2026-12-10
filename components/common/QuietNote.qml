import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// A slim, left-aligned "nothing here yet" line for small dashboard sections,
// where a full EmptyState would outweigh the lists beside it.
//   QuietNote { glyph: Model.Glyph.hammer; title: "No builds yet"; text: "Builds you run show up here." }
// `level` (ok/warn/error) tints the glyph; empty = quiet.
Item {
  id: root
  property string glyph: ""
  property string title: ""
  property string text: ""
  property string level: ""

  implicitHeight: row.implicitHeight + Style.spacing.lg * 2
  implicitWidth: Style.space(280)

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.leftMargin: Style.spacing.rowPaddingX
    anchors.rightMargin: Style.spacing.md
    spacing: Style.spacing.xl
    IconBadge {
      visible: root.glyph !== ""
      Layout.alignment: Qt.AlignVCenter
      glyph: root.glyph
      tint: root.level !== "" ? Theme.levelColor(root.level) : Commons.Color.foreground
      fillAlpha: root.level !== "" ? 0.14 : 0.05
      glyphColor: root.level !== "" ? Theme.levelColor(root.level) : Theme.faint
    }
    ColumnLayout {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      spacing: Style.spacing.xxs
      AppText { id: titleText; Layout.fillWidth: true; text: root.title; tone: "dim"; wrapMode: Text.Wrap }
      AppText { Layout.fillWidth: true; visible: root.text !== ""; text: root.text; size: "small"; tone: "faint"; wrapMode: Text.Wrap }
    }
  }
}
