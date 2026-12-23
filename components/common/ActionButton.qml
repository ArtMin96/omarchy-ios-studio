import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../core"

// The app's button: a pill with a clear hierarchy.
//   kind: "primary"   solid accent with a bold label: the call to action (one per view)
//         "secondary" outlined (default)
//         "ghost"     bare until hovered, for toolbars and inline actions
//         "danger"    urgent outline that turns solid on hover, for destructive actions (still confirm!)
//   compact: 24 px tall instead of 28 (rows, banners, card headers)
//   busy: shows a spinning sync glyph and ignores clicks
//   enabled: false dims and ignores clicks (and hover: a disabled item gets no mouse events)
//   disabled: true dims and ignores clicks but keeps hover, so `tooltip` can say why.
//             Use it whenever the tooltip explains the disabled state ("Connect your iPhone first").
//   hasCursor: draws the hover look (keyboard cursor in dialogs)
//   target: what a click acts on, as text, when that can change while the button stays (a list's row, a call). A press
//             counts only for the target it began on; with null the button takes none.
//   strict: the target also changes by itself. Then it has to be the one the pointer came to: a button that became
//             another one's under a resting pointer waits until the pointer has left it once.
//
//   ActionButton { text: "Install everything"; glyph: Model.Glyph.download; kind: "primary"; onClicked: … }
Rectangle {
  id: root

  property string text: ""
  property string glyph: ""
  property string kind: "secondary"
  property bool busy: false
  property bool hasCursor: false
  property string tooltip: ""
  property bool compact: false
  property bool disabled: false
  property var target: undefined
  property bool strict: false
  property var _came: undefined            // the target when the pointer came
  property var _pressed: undefined         // and when the button went down
  readonly property bool _sure: root.target !== null && (!root.strict || !mouse.containsMouse || root._came === root.target)
  readonly property bool interactive: root.enabled && !root.disabled && !root.busy && root._sure
  readonly property bool hot: (mouse.containsMouse && !root.disabled && root._sure) || root.hasCursor

  signal clicked()
  signal hovered(bool isHovered)

  readonly property bool _primary: kind === "primary"
  readonly property bool _danger: kind === "danger"
  readonly property color _fg: Commons.Color.foreground
  readonly property color _tint: _danger ? Commons.Color.urgent : Commons.Color.accent
  // solid: primary always, danger on hover
  readonly property bool _solid: _primary || (_danger && hot)
  readonly property color _label: _solid ? Theme.onColor(_tint) : (_danger ? Commons.Color.urgent : _fg)

  implicitHeight: compact ? Theme.controlHeightCompact : Theme.controlHeight
  implicitWidth: row.implicitWidth + (compact ? Theme.controlPadXCompact : Theme.controlPadX) * 2
  // In a RowLayout next to a filling text, never squeezed below its label (the text wraps instead).
  Layout.minimumWidth: root.implicitWidth
  radius: height / 2
  opacity: root.enabled && !root.disabled ? 1 : 0.45
  scale: mouse.pressed && root.interactive ? Theme.pressScale : 1
  color: _solid ? (hot && !_danger ? Qt.lighter(_tint, 1.1) : _tint)
       : _danger ? Util.alpha(_tint, 0.08)
       : hot ? Util.alpha(_fg, kind === "ghost" ? 0.08 : 0.1)
       : kind === "secondary" ? Util.alpha(_fg, 0.03) : "transparent"
  border.width: kind === "secondary" || _danger ? Style.normalBorderWidth : 0
  border.color: _danger ? Util.alpha(_tint, 0.5) : Util.alpha(_fg, hot ? 0.3 : 0.16)

  Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
  Behavior on border.color { ColorAnimation { duration: Theme.dur(120) } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }
  Behavior on opacity { NumberAnimation { duration: Theme.dur(120) } }

  Row {
    id: row
    anchors.centerIn: parent
    spacing: Theme.iconGap
    Icon {
      visible: root.busy || root.glyph !== ""
      anchors.verticalCenter: parent.verticalCenter
      glyph: root.busy ? String.fromCodePoint(0xF04E6) : root.glyph
      spinning: root.busy
      size: root.compact ? Style.font.bodySmall : Style.font.icon
      color: root._label
    }
    AppText {
      visible: root.text !== ""
      anchors.verticalCenter: parent.verticalCenter
      text: root.text
      size: root.compact ? "small" : "body"
      strong: root._primary
      tone: "inherit"
      color: root._label
    }
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton
    cursorShape: root.interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
    onPressed: root._pressed = root.interactive ? root.target : null
    onClicked: if (root.interactive && (root.target === undefined || root._pressed === root.target)) root.clicked()
    onContainsMouseChanged: { root._came = root.target; root.hovered(containsMouse) }
  }

  PanelToolTip {
    visible: root.tooltip !== "" && mouse.containsMouse && !Host.covers(root, Host.top)   // none under a confirm or sheet
    text: root.tooltip
  }
}
