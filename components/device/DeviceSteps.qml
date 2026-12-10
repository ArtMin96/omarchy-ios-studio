import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../common"
import "../../lib/Model.js" as Model

// Numbered instruction list for pairing / Developer Mode walkthroughs.
//   DeviceSteps { steps: [{ text: "Plug it in", done: true }, { text: "Tap Trust", active: true }] }
ColumnLayout {
  id: root
  property var steps: []
  property int discSize: Style.space(24)
  property int textGap: Theme.gapLg   // in a Card with a glyph badge: badgeSize + gapLg (the default) puts the text under the title
  spacing: Theme.gapMd

  Repeater {
    model: root.steps
    delegate: RowLayout {
      id: step
      required property var modelData
      required property int index
      Layout.fillWidth: true
      spacing: root.textGap

      // a numbered disc: done = a green check, active = accent ring, else a quiet number
      IconBadge {
        id: disc
        Layout.alignment: Qt.AlignTop
        size: root.discSize
        glyph: step.modelData.done ? Model.Glyph.check : ""
        text: step.modelData.done ? "" : String(step.index + 1)
        tint: step.modelData.done ? Theme.success : (step.modelData.active ? Commons.Color.accent : Commons.Color.foreground)
        fillAlpha: step.modelData.done || step.modelData.active ? 0.16 : 0.06
        bordered: !!step.modelData.active
        glyphColor: step.modelData.done ? Theme.success : (step.modelData.active ? Commons.Color.accent : Theme.dim)
      }
      // the first line of text centred on the disc
      AppText {
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.alignment: Qt.AlignTop
        Layout.topMargin: Math.max(0, (disc.height - contentHeight / Math.max(1, lineCount)) / 2)
        text: step.modelData.text
        wrapMode: Text.Wrap
        tone: step.modelData.done ? "dim" : "primary"
      }
    }
  }
}
