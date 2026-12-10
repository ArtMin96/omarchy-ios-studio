import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// The header every overlay shares (Sheet, ConfirmHost, ShortcutSheet), so they line up the same way:
// a 40 px tinted IconBadge, the title (heading, bold) with an optional dim subtitle, and a close button
// whose glyph ink meets the panel's right content edge. A one-line title centres on the badge; a longer
// one starts at its top.
//   SheetHeader { glyph: Model.Glyph.apple; title: "Sign in"; subtitle: "…"; onCloseRequested: sheet.dismiss() }
RowLayout {
  id: root
  property string glyph: ""
  property color tint: Commons.Color.accent
  property color glyphColor: tint
  property string title: ""
  property string subtitle: ""
  property bool closable: true
  property bool closeEnabled: true
  property string closeTip: "Close (Esc)"
  signal closeRequested()

  spacing: Theme.gapLg

  IconBadge {
    id: badge
    visible: root.glyph !== ""
    Layout.alignment: Qt.AlignTop
    glyph: root.glyph
    size: Theme.heroBadgeSize
    tint: root.tint
    glyphColor: root.glyphColor
    bordered: true
  }
  ColumnLayout {
    Layout.fillWidth: true
    Layout.alignment: Qt.AlignVCenter
    spacing: Theme.gapXxs
    AppText { Layout.fillWidth: true; text: root.title; size: "heading"; strong: true; wrapMode: Text.Wrap }
    AppText { Layout.fillWidth: true; visible: root.subtitle !== ""; text: root.subtitle; tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.15 }
  }
  IconButton {
    id: close
    visible: root.closable
    enabled: root.closeEnabled
    Layout.alignment: Qt.AlignTop
    // centred on the badge (or on the title line when there is no badge)
    Layout.topMargin: Math.round(((badge.visible ? badge.height : titleLine.height) - height) / 2)
    // the X's ink (not its glyph box) meets the content edge
    Layout.rightMargin: -Math.ceil((close.width - closeInk.tightBoundingRect.width) / 2)
    glyph: Model.Glyph.close
    tooltip: root.closeTip
    onClicked: root.closeRequested()
  }
  TextMetrics { id: closeInk; font.family: Style.font.family; font.pixelSize: close.iconSize; text: Model.Glyph.close }
  FontMetrics { id: titleLine; font.family: Style.font.family; font.pixelSize: Style.font.heading }
}
