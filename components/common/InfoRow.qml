import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// One label → value line. Long values elide; `copyable` adds a copy button right after the value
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

  signal copied(string value)

  // Room for the copy button on every row, so rows with and without one are the same height.
  implicitHeight: Math.max(valueText.implicitHeight, copyBtn.implicitHeight) + Theme.gapXs * 2
  implicitWidth: labelWidth + valueText.implicitWidth

  HoverHandler { id: rowHover }

  RowLayout {
    anchors.fill: parent
    spacing: Theme.gapMd

    RowLayout {
      // fixed width: a long value must not squeeze the label column, or values stop lining up
      Layout.preferredWidth: root.labelWidth
      Layout.minimumWidth: root.labelWidth
      Layout.maximumWidth: root.labelWidth
      spacing: Theme.iconGap
      Icon { visible: root.glyph !== ""; glyph: root.glyph; color: Theme.faint; size: Style.font.bodySmall }
      AppText { Layout.fillWidth: true; text: root.label; tone: "dim"; elide: Text.ElideRight }
    }
    Icon {
      visible: root.level !== "" && root.level !== "info"
      glyph: Model.levelGlyph(root.level)
      color: Theme.levelColor(root.level)
      size: Style.font.bodySmall
    }
    // the value takes its own width (eliding when short of room); the copy button follows it
    AppText {
      id: valueText
      Layout.fillWidth: false
      Layout.minimumWidth: 0
      Layout.preferredWidth: implicitWidth
      text: root.value === "" ? "—" : root.value
      tone: root.level !== "" && root.level !== "info" ? root.level : (root.value === "" ? "faint" : "primary")
      elide: Text.ElideMiddle
    }
    IconButton {
      id: copyBtn
      visible: root.copyable && root.value !== ""
      Layout.leftMargin: -Theme.gapXs
      glyph: Model.Glyph.copy
      tooltip: "Copy"
      compact: true
      opacity: rowHover.hovered || activeFocus ? 1 : 0
      Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
      onClicked: { Util.execArgv(Model.clipboardArgv(["wl-copy", "--", root.value])); root.copied(root.value) }
    }
    Item { Layout.fillWidth: true }
    Row { id: trail; spacing: Theme.gapXs; visible: implicitWidth > 0 }
  }
}
