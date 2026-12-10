import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// Top of every page: title, one-line subtitle, optional status pill and trailing actions. The status pill
// and the actions sit on the title's centre line; `glyph` shows a 40 px accent IconBadge before the text.
//   PageHeader {
//     title: "iPhone"; subtitle: "Alex's iPhone · iOS 18.1"
//     status: StatusPill { level: "ok"; text: "Connected"; dot: true }     // optional
//     actions: [ ActionButton { text: "Refresh"; glyph: Model.Glyph.refresh; kind: "ghost" } ]
//   }
Item {
  id: root
  property string title: ""
  property string subtitle: ""
  property string glyph: ""
  property color glyphColor: Commons.Color.accent
  property alias actions: actionsRow.data
  property alias status: statusSlot.data

  implicitHeight: outer.implicitHeight
  implicitWidth: outer.implicitWidth

  RowLayout {
    id: outer
    anchors.fill: parent
    spacing: Style.spacing.xxl

    IconBadge {
      visible: root.glyph !== ""
      Layout.alignment: Qt.AlignTop
      size: Theme.heroBadgeSize
      glyph: root.glyph
      tint: root.glyphColor
      bordered: true
    }

    ColumnLayout {
      Layout.fillWidth: true
      spacing: Style.spacing.xs
      RowLayout {
        Layout.fillWidth: true
        spacing: Style.spacing.lg
        AppText {
          text: root.title
          size: "display"
          strong: true
        }
        Item { id: statusSlot; implicitWidth: childrenRect.width; implicitHeight: childrenRect.height; Layout.alignment: Qt.AlignVCenter; Layout.leftMargin: Style.spacing.sm; visible: children.length > 0 }
        Item { Layout.fillWidth: true }
        // A RowLayout (not a Row) so mixed actions (text, icon and labelled buttons) share one centre line.
        RowLayout {
          id: actionsRow
          spacing: Style.spacing.md
          Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
        }
      }
      AppText {
        Layout.fillWidth: true
        visible: root.subtitle !== ""
        text: root.subtitle
        tone: "dim"
        size: "subtitle"
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
      }
    }
  }
}
