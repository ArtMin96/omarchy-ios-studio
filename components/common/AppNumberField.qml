import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// A whole-number input, a drop-in for qs.Ui NumberField (value, from, to, stepSize, label, modified(int)):
// an AppTextField between − and + buttons, at the button height. ↑/↓ step it; typing commits on Enter or
// when focus leaves. `fieldWidth` sets the field's width; `enabled: false` dims it all.
//   AppNumberField { from: 5; to: 600; stepSize: 5; value: root.timeoutS; onModified: function(v) { root.timeoutS = v } }
Item {
  id: root
  property string label: ""
  property int value: 0
  property int from: 0
  property int to: 100
  property int stepSize: 1
  property real fieldWidth: Style.space(64)
  property bool compact: false
  property alias field: input
  signal modified(int value)

  function _set(v) {
    const n = Math.max(root.from, Math.min(root.to, Math.round(Number(v))))
    if (isNaN(n)) { input.text = String(root.value); return }
    input.text = String(n)
    if (n !== root.value) { root.value = n; root.modified(n) }
  }

  implicitWidth: col.implicitWidth
  implicitHeight: col.implicitHeight
  opacity: enabled ? 1 : 0.45

  ColumnLayout {
    id: col
    anchors.fill: parent
    spacing: Theme.gapXs
    AppText { visible: root.label !== ""; text: root.label; size: "caption"; strong: true; tone: "dim" }
    RowLayout {
      spacing: Theme.gapXs
      IconButton { compact: root.compact; glyph: Model.Glyph.minus; tooltip: "−" + root.stepSize; disabled: root.value <= root.from; onClicked: root._set(root.value - root.stepSize) }
      AppTextField {
        id: input
        Layout.preferredWidth: root.fieldWidth
        compact: root.compact
        horizontalAlignment: TextInput.AlignHCenter
        text: String(root.value)
        validator: IntValidator { bottom: Math.min(0, root.from); top: root.to }
        onAccepted: root._set(text)
        onActiveFocusChanged: if (!activeFocus) root._set(text)
        Keys.onUpPressed: root._set(root.value + root.stepSize)
        Keys.onDownPressed: root._set(root.value - root.stepSize)
      }
      IconButton { compact: root.compact; glyph: Model.Glyph.plus; tooltip: "+" + root.stepSize; disabled: root.value >= root.to; onClicked: root._set(root.value + root.stepSize) }
    }
  }
  onValueChanged: if (!input.activeFocus) input.text = String(value)
}
