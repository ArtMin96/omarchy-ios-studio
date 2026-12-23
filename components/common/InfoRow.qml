import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// One label → value line. A value longer than its room elides in the middle (a path keeps its start and its file
// name) and shows whole in a tooltip while it is pointed at; `copyable` adds a copy button right after the value
// (wl-copy, shown while the row is hovered or the button has focus) that confirms through `copied(value)`.
//   InfoRow { label: "UDID"; value: dev.udid; copyable: true; onCopied: app.toast("Copied UDID") }
//   InfoRow { label: "Developer Mode"; value: "Off"; level: "warn" }   // tinted value + glyph
Item {
  id: root
  property string label: ""
  property string value: ""
  property string glyph: ""
  property string level: ""          // "", ok, warn, error, info
  property bool copyable: false
  property real labelWidth: Style.space(140)
  property alias trailing: trail.data
  // In a row too narrow for it the label column takes half and elides, so the value keeps the other half.
  readonly property real _labelWidth: Math.min(labelWidth, Math.floor(width / 2))

  signal copied(string value)

  // Room for the copy button on every row, so rows with and without one are the same height.
  implicitHeight: Math.max(valueText.implicitHeight, copyBtn.implicitHeight) + Theme.gapXs * 2
  implicitWidth: labelWidth + valueText.implicitWidth

  HoverHandler { id: rowHover }

  RowLayout {
    anchors.fill: parent
    spacing: 0                 // each item brings its gap as a margin, so the empty filler takes no room from a long value

    RowLayout {
      // fixed width: a long value must not squeeze the label column, or values stop lining up
      Layout.preferredWidth: root._labelWidth
      Layout.minimumWidth: root._labelWidth
      Layout.maximumWidth: root._labelWidth
      spacing: Theme.iconGap
      Icon { visible: root.glyph !== ""; glyph: root.glyph; color: Theme.faint; size: Style.font.bodySmall }
      AppText { Layout.fillWidth: true; text: root.label; tone: "dim"; elide: Text.ElideRight }
    }
    Icon {
      visible: root.level !== "" && root.level !== "info"
      Layout.leftMargin: Theme.gapMd
      glyph: Model.levelGlyph(root.level)
      color: Theme.levelColor(root.level)
      size: Style.font.bodySmall
    }
    // The value takes its own width and no more, so the copy button follows it; short of room it gives way and
    // elides. (An item that doesn't fill keeps its preferred width whatever the row has: it would leave the row.)
    AppText {
      id: valueText
      Layout.fillWidth: true
      Layout.leftMargin: Theme.gapMd
      Layout.minimumWidth: 0
      Layout.maximumWidth: Math.ceil(implicitWidth)       // whole pixels: a hair less and a short value would elide
      text: root.value === "" ? "—" : root.value
      tone: root.level !== "" && root.level !== "info" ? root.level : (root.value === "" ? "faint" : "primary")
      elide: Text.ElideMiddle
      HoverHandler { id: valueHover }
      PanelToolTip { visible: valueHover.hovered && valueText.truncated; text: root.value }
    }
    IconButton {
      id: copyBtn
      visible: root.copyable && root.value !== ""
      Layout.leftMargin: Theme.gapMd - Theme.gapXs
      // Last in the row and short of room, its glyph ends on the row's edge, as a card header's icon button does.
      Layout.rightMargin: trail.visible ? 0 : -Theme.ghostBleed(copyBtn)
      glyph: Model.Glyph.copy
      tooltip: "Copy"
      compact: true
      opacity: rowHover.hovered || activeFocus ? 1 : 0
      Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
      onClicked: { Util.execArgv(Model.clipboardArgv(["wl-copy", "--", root.value])); root.copied(root.value) }
    }
    Item { Layout.fillWidth: true }
    Row { id: trail; Layout.leftMargin: Theme.gapMd; spacing: Theme.gapXs; visible: implicitWidth > 0 }
  }
}
