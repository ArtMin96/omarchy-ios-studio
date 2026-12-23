import QtQuick
import qs.Commons
import "../../lib/Model.js" as Model

// Where Sync Contacts is on the iPhone, drawn: this computer's row in Settings › Bluetooth with its ⓘ, then the page behind
// it with the switch. The two places to tap have a ring.
//   SyncContactsPicture { computer: "omarchy" }
Row {
  id: root
  property string computer: ""
  readonly property real panel: Style.space(196)
  spacing: Theme.gapMd

  component Panel: Rectangle {
    id: frame
    property string title: ""
    default property alias rows: list.data
    width: root.panel
    height: list.y + list.height + Theme.gapMd
    radius: Theme.radiusLarge
    color: Theme.surface
    border.width: Style.normalBorderWidth
    border.color: Theme.hairlineHot
    AppText {
      x: Theme.gapLg; y: Theme.gapMd
      width: parent.width - 2 * x
      horizontalAlignment: Text.AlignHCenter
      elide: Text.ElideRight
      text: frame.title
      size: "caption"
      strong: true
    }
    Column { id: list; x: Theme.gapMd; y: Style.space(32); width: parent.width - 2 * x; spacing: Theme.gapSm }
  }
  // A row of the iPhone's settings. Without a text it is one that doesn't matter here: a bar.
  component Line: Rectangle {
    id: line
    property string text: ""
    property real bar: 0.5
    default property alias end: slot.data
    width: parent.width
    height: Style.space(30)
    radius: Theme.radiusSmall
    color: Theme.surfaceRaised
    Rectangle { visible: line.text === ""; x: Theme.gapMd; anchors.verticalCenter: parent.verticalCenter; width: parent.width * line.bar; height: Theme.gapXs; radius: height / 2; color: Theme.track }
    AppText {
      x: Theme.gapMd
      anchors.verticalCenter: parent.verticalCenter
      width: parent.width - x - slot.width - Theme.gapMd * 2
      elide: Text.ElideRight
      text: line.text
      size: "caption"
    }
    Item { id: slot; anchors.right: parent.right; anchors.rightMargin: Theme.gapMd; anchors.verticalCenter: parent.verticalCenter; width: childrenRect.width; height: childrenRect.height }
  }
  component Ring: Rectangle {
    anchors.centerIn: parent
    radius: height / 2
    color: "transparent"
    border.width: Style.space(2)
    border.color: Theme.accent
  }

  Panel {
    title: "Bluetooth"
    Line { bar: 0.35 }
    Line {
      text: root.computer
      Item {
        width: Style.space(16); height: width
        IconBadge { anchors.centerIn: parent; size: Style.space(24); fillAlpha: 0; glyph: Model.Glyph.info; tint: Theme.accent; glyphSize: Style.font.icon }
        Ring { width: Style.space(24); height: width }
      }
    }
    Line { bar: 0.55 }
  }
  Icon { anchors.verticalCenter: parent.verticalCenter; glyph: Model.Glyph.chevronRight; size: Style.font.heading; color: Theme.dim }
  Panel {
    title: root.computer
    Line { bar: 0.4 }
    Line { bar: 0.6 }
    Line {
      text: "Sync Contacts"
      Item {
        width: Style.space(28); height: Style.space(16)
        Rectangle {
          anchors.fill: parent
          radius: height / 2
          color: Theme.success
          Rectangle { anchors.right: parent.right; anchors.rightMargin: Style.space(2); anchors.verticalCenter: parent.verticalCenter; width: Style.space(12); height: width; radius: width / 2; color: Theme.onColor(Theme.success) }
        }
        Ring { width: parent.width + Style.space(8); height: parent.height + Style.space(8) }
      }
    }
  }
}
