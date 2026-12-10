import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// A slim, left-aligned "nothing here yet" line for small dashboard sections,
// where a full EmptyState would outweigh the lists beside it.
//   QuietNote { glyph: Model.Glyph.hammer; title: "No builds yet"; text: "Builds you run show up here." }
// `level` (ok/warn/error) tints the glyph; empty = quiet. `bleed: true` lines it up with ListRow { bleed: true }
// rows in a Card (the glyph on the content edge).
Item {
  id: root
  property string glyph: ""
  property string title: ""
  property string text: ""
  property string level: ""
  property bool bleed: false

  Layout.leftMargin: bleed ? -Theme.rowPadX : 0
  Layout.rightMargin: bleed ? -Theme.rowPadX : 0
  implicitHeight: row.implicitHeight + Theme.gapMd * 2
  implicitWidth: Style.space(280)

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.leftMargin: Theme.rowPadX
    anchors.rightMargin: root.bleed ? Theme.rowPadX : Theme.gapSm
    spacing: Theme.gapLg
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
      spacing: Theme.gapXxs
      AppText { id: titleText; Layout.fillWidth: true; visible: root.title !== ""; text: root.title; tone: "dim"; wrapMode: Text.Wrap }
      AppText { Layout.fillWidth: true; visible: root.text !== ""; text: root.text; size: "small"; tone: "faint"; wrapMode: Text.Wrap }
    }
  }
}
