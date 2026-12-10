import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../core"

// Round glyph-only ghost button with a tooltip (toolbars, row actions, card headers).
//   IconButton { glyph: Model.Glyph.trash; tooltip: "Uninstall"; danger: true; onClicked: … }
//   compact: 24 px instead of 28. checked: drawn on (a toggle: pause, follow), in `foreground`.
//   foreground: the glyph colour at rest (default dim; hover brings it to the foreground colour).
// disabled: true dims it and swallows clicks but keeps hover, so `tooltip` can say why (like ActionButton).
// verticalPadding / horizontalPadding: kept for older callers; they grow the circle around the glyph.
Rectangle {
  id: root
  property string glyph: ""
  property string tooltip: ""
  property bool danger: false
  property bool busy: false
  property bool disabled: false
  property bool compact: false
  property bool checked: false
  property bool hasCursor: false
  property color foreground: Theme.dim
  property real iconSize: compact ? Style.font.bodySmall : Style.font.icon
  property real verticalPadding: -1
  property real horizontalPadding: -1
  readonly property bool interactive: enabled && !disabled && !busy
  readonly property bool hot: (mouse.containsMouse && !disabled) || hasCursor

  signal clicked()
  signal hovered(bool isHovered)

  readonly property real _pad: Math.max(verticalPadding, horizontalPadding)
  implicitWidth: _pad >= 0 ? Math.round(iconSize + _pad * 2 + Style.space(6)) : (compact ? Theme.controlHeightCompact : Theme.controlHeight)
  implicitHeight: implicitWidth
  Layout.minimumWidth: root.implicitWidth      // never squeezed by a filling neighbour in a RowLayout
  radius: height / 2
  opacity: enabled && !disabled ? 1 : 0.4
  scale: mouse.pressed && interactive ? 0.95 : 1
  color: hot ? (danger ? Util.alpha(Commons.Color.urgent, 0.14) : Util.alpha(Commons.Color.foreground, 0.1))
             : (checked ? Util.alpha(Commons.Color.accent, 0.14) : "transparent")
  Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

  Icon {
    anchors.centerIn: parent
    glyph: root.busy ? String.fromCodePoint(0xF04E6) : root.glyph
    spinning: root.busy
    size: root.iconSize
    color: root.danger && root.hot ? Commons.Color.urgent
         : root.checked && Qt.colorEqual(root.foreground, Theme.dim) ? Commons.Color.accent
         : root.hot && Qt.colorEqual(root.foreground, Theme.dim) ? Commons.Color.foreground : root.foreground
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton
    cursorShape: root.interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
    onClicked: if (root.interactive) root.clicked()
    onContainsMouseChanged: root.hovered(containsMouse)
  }

  PanelToolTip {
    visible: root.tooltip !== "" && mouse.containsMouse && !Host.covers(root, Host.top)   // none under a confirm or sheet
    text: root.tooltip
  }
}
