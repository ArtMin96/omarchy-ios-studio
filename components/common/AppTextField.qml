import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The app's text input: qs.Ui TextField (same API: text, placeholderText, password, revealed, onAccepted, …)
// drawn as a rounded well at the button height (28; `compact` 24). Hover lifts the border, focus gives an
// accent border and a soft accent ring; `enabled: false` dims it; `error: true` draws an urgent border.
//   AppTextField { Layout.fillWidth: true; placeholderText: "Apple ID email"; onAccepted: sheet.submit() }
// `leadingInset` / `trailingInset` reserve room for an icon drawn over the field (FilterField's magnifier).
TextField {
  id: root
  property bool compact: false
  property bool error: false
  property real leadingInset: 0
  property real trailingInset: 0

  readonly property bool _hot: hovered || hasCursor
  implicitHeight: compact ? Theme.controlHeightCompact : Theme.controlHeight
  horizontalPadding: compact ? Theme.controlPadXCompact : Theme.controlPadX
  leftPadding: horizontalPadding + leadingInset
  rightPadding: Math.max(horizontalPadding, trailingPadding) + trailingInset
  topPadding: 0
  bottomPadding: 0
  verticalAlignment: TextInput.AlignVCenter
  font.pixelSize: compact ? Style.font.bodySmall : Style.font.body
  placeholderTextColor: Theme.faint
  opacity: enabled ? 1 : 0.45

  background: Item {
    // focus ring
    Rectangle {
      anchors.fill: parent
      anchors.margins: -Style.space(3)
      radius: Theme.radiusSmall + Style.space(3)
      color: "transparent"
      border.width: Style.space(2)
      border.color: Util.alpha(root.error ? Commons.Color.urgent : Commons.Color.accent, 0.22)
      visible: root.activeFocus
    }
    Rectangle {
      anchors.fill: parent
      radius: Theme.radiusSmall
      color: root.activeFocus ? Util.alpha(Commons.Color.foreground, 0.05) : (root._hot ? Theme.surfaceHover : Theme.trackSubtle)
      border.width: Style.normalBorderWidth
      border.color: root.error ? Util.alpha(Commons.Color.urgent, 0.7)
                  : root.activeFocus ? Util.alpha(Commons.Color.accent, 0.6)
                  : root._hot ? Theme.hairlineHot : Util.alpha(Commons.Color.foreground, 0.12)
      Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
      Behavior on color { ColorAnimation { duration: Theme.durHover } }
    }
  }
}
