import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../common"

// A person in a list: circle, name, one quiet second line, and one button that shows on hover or when the row is
// selected. A click on the row only selects it; what the row does is on its button.
//   PersonRow { title: "Anna Petrosyan"; detail: "mobile"; number: "+1 415 555 0101"; action: "Call"; actionGlyph: …
//               current: true; target: who; onClicked: … ; onActed: … }
// `number` is what the button acts on, shown at the end of the second line. It is the last text to give way: the
// words before it are cut first, so the user reads it whole wherever the row has the room for it.
// `target` says who this is: a click that began on somebody else does nothing. While it is null the row takes none.
// Every text is shown as plain text and elided. `title` "" is a row that isn't loaded yet.
Rectangle {
  id: root
  property string title: ""
  property string detail: ""
  property string detailLevel: ""          // "error" for a missed call
  property string number: ""               // after the detail, in the quiet tone
  property string name: title              // for the initials; "" when the title is a number
  property string picture: ""
  property string glyph: ""
  property color tint: Commons.Color.foreground
  property string action: ""               // "" without a button
  property string actionGlyph: ""
  property bool busy: false
  property bool current: false
  property bool hot: hover.hovered
  property var target: undefined
  property bool disabled: false            // the button says why with `tooltip`
  property string tooltip: ""
  property var _pressed: undefined

  signal clicked()
  signal acted()

  implicitHeight: Style.space(52)
  implicitWidth: Style.space(320)
  radius: Theme.radiusSmall
  color: current ? Util.alpha(Commons.Color.accent, 0.10) : hot ? Theme.hoverWash : "transparent"
  border.width: current ? Style.normalBorderWidth : 0
  border.color: Util.alpha(Commons.Color.accent, 0.28)

  HoverHandler { id: hover; enabled: root.title !== "" }
  TapHandler {
    enabled: root.title !== ""
    onPressedChanged: if (pressed) root._pressed = root.target
    onTapped: if (root.target !== null && root._pressed === root.target) root.clicked()
  }

  PersonCircle {
    id: circle
    x: Theme.rowPadX
    anchors.verticalCenter: parent.verticalCenter
    name: root.name
    picture: root.picture
    glyph: root.glyph
    tint: root.tint
  }
  // Both lines hang on fixed baselines, and start at the left in every script: names in taller or right-to-left ones
  // (Hindi, Arabic) don't move the row's lines.
  AppText {
    id: titleText
    anchors.left: circle.right
    anchors.leftMargin: Theme.gapLg
    anchors.right: parent.right
    anchors.rightMargin: Theme.rowPadX + (trailing.item ? trailing.width + Theme.gapLg : 0)
    anchors.baseline: parent.verticalCenter
    anchors.baselineOffset: root.detail !== "" || root.number !== "" ? -Style.space(5) : Style.space(4)
    horizontalAlignment: Text.AlignLeft
    text: root.title
    strong: true
    elide: Text.ElideRight
  }
  AppText {
    id: detailText
    anchors.left: titleText.left
    anchors.baseline: parent.verticalCenter
    anchors.baselineOffset: Style.space(12)
    width: Math.min(implicitWidth, Math.max(0, titleText.width - numberText.width))
    horizontalAlignment: Text.AlignLeft
    visible: root.detail !== ""
    text: root.detail
    size: "small"
    tone: root.detailLevel === "" ? "dim" : root.detailLevel
    elide: Text.ElideRight
  }
  AppText {
    id: numberText
    anchors.left: titleText.left
    anchors.leftMargin: detailText.visible ? Math.ceil(detailText.contentWidth) : 0       // after the words as they are drawn: cut ones end earlier
    anchors.baseline: parent.verticalCenter
    anchors.baselineOffset: Style.space(12)
    width: Math.min(implicitWidth, titleText.width)
    horizontalAlignment: Text.AlignLeft
    visible: root.number !== ""
    text: root.number === "" ? "" : (root.detail !== "" ? " · " : "") + root.number
    size: "small"
    tone: "dim"
    elide: Text.ElideRight
  }
  // Built only for the row that shows it: a long list stays light.
  Loader {
    id: trailing
    anchors.right: parent.right
    anchors.rightMargin: Theme.rowPadX
    anchors.verticalCenter: parent.verticalCenter
    active: root.action !== "" && root.title !== "" && (root.hot || root.current || root.busy)
    sourceComponent: ActionButton {
      text: root.action
      glyph: root.actionGlyph
      busy: root.busy
      target: root.target
      disabled: root.disabled
      tooltip: root.tooltip
      onClicked: root.acted()
    }
  }
}
