import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// Friendly "nothing here yet" with a way forward.
//   EmptyState {
//     glyph: Model.Glyph.folder
//     title: "No projects yet"
//     text: "Create a new app from a template, or add a folder you already have."
//     actionText: "New app"; actionGlyph: Model.Glyph.plus; onAction: …
//     secondaryText: "Add folder"; onSecondary: …
//   }
Item {
  id: root
  property string glyph: ""
  property string title: ""
  property string text: ""
  property string actionText: ""
  property string actionGlyph: ""
  property string actionKind: "primary"
  property string secondaryText: ""
  property string secondaryGlyph: ""
  property bool compact: false
  property string level: ""            // tint the glyph (ok/warn/error) — empty = quiet

  signal action()
  signal secondary()

  implicitHeight: col.implicitHeight + (compact ? Style.spacing.xxl : Style.spacing.huge * 2) * 2
  implicitWidth: col.implicitWidth

  ColumnLayout {
    id: col
    anchors.centerIn: parent
    width: Math.min(parent.width - Style.spacing.huge * 2, Style.space(440))
    spacing: Style.spacing.lg

    IconBadge {
      visible: root.glyph !== ""
      Layout.alignment: Qt.AlignHCenter
      Layout.bottomMargin: Style.spacing.sm
      size: root.compact ? Style.space(48) : Style.space(64)
      glyph: root.glyph
      tint: root.level !== "" ? Theme.levelColor(root.level) : Commons.Color.foreground
      fillAlpha: root.level !== "" ? 0.14 : 0.05
      glyphColor: root.level !== "" ? Theme.levelColor(root.level) : Theme.dim
      bordered: true
    }
    AppText {
      Layout.fillWidth: true
      horizontalAlignment: Text.AlignHCenter
      text: root.title
      size: root.compact ? "subtitle" : "title"
      strong: true
      wrapMode: Text.Wrap
    }
    AppText {
      Layout.fillWidth: true
      visible: root.text !== ""
      horizontalAlignment: Text.AlignHCenter
      text: root.text
      size: "small"
      tone: "dim"
      wrapMode: Text.Wrap
      lineHeight: 1.2
    }
    Row {
      Layout.alignment: Qt.AlignHCenter
      Layout.topMargin: Style.spacing.md
      visible: root.actionText !== "" || root.secondaryText !== ""
      spacing: Style.spacing.md
      ActionButton { visible: root.actionText !== ""; text: root.actionText; glyph: root.actionGlyph; kind: root.actionKind; onClicked: root.action() }
      ActionButton { visible: root.secondaryText !== ""; text: root.secondaryText; glyph: root.secondaryGlyph; kind: "ghost"; onClicked: root.secondary() }
    }
  }
}
