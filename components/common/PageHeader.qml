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
    spacing: Theme.gapLg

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
      spacing: Theme.gapXs
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.gapMd
        AppText {
          text: root.title
          size: "display"
          strong: true
        }
        Item { id: statusSlot; implicitWidth: childrenRect.width; implicitHeight: childrenRect.height; Layout.alignment: Qt.AlignVCenter; Layout.leftMargin: Theme.gapXs; visible: children.length > 0 }
        Item { Layout.fillWidth: true }
        // A RowLayout (not a Row) so mixed actions (text, icon and labelled buttons) share one centre line.
        RowLayout {
          id: actionsRow
          spacing: Theme.buttonGap
          Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
          // a trailing ghost button's text / icon meets the content edge (its wash bleeds into the margin)
          Layout.rightMargin: -Theme.ghostBleed(Theme.lastShown(actionsRow.children))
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
