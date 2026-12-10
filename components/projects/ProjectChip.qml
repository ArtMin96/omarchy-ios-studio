import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../core"
import "../../lib/Model.js" as Model

// A small clickable pill on a ProjectCard's chip row (projects slice): the hot reload toggle, the
// settings-warnings pill that opens the check, the run preset. Same height as a StatusPill (22 px), so a
// row mixing the two lines up.
//   ProjectChip { glyph: Model.Glyph.hotReload; text: "Hot reload"; on: hrOn; tooltip: "…"; onClicked: … }
//   tint: the colour of the "on" wash and of the glyph (default accent); level: "warn"/"error" tints it with
//   that level colour and always draws it on. chevron: "down" / "up" adds a chevron (an expandable pill).
//   busy: a spinner instead of the glyph, and clicks are swallowed.
Rectangle {
  id: root

  property string glyph: ""
  property string text: ""
  property bool on: false
  property string level: ""
  property color tint: level !== "" ? Theme.levelColor(level) : Commons.Color.accent
  property bool busy: false
  property string chevron: ""
  property string tooltip: ""
  property bool disabled: false
  readonly property bool _washed: on || level !== ""
  readonly property bool hot: mouse.containsMouse && !disabled

  signal clicked()

  implicitWidth: row.implicitWidth + Theme.controlPadXCompact * 2
  implicitHeight: Style.space(22)
  Layout.minimumWidth: implicitWidth
  radius: height / 2
  opacity: disabled ? 0.45 : 1
  scale: mouse.pressed && !disabled && !busy ? Theme.pressScale : 1
  color: _washed ? Util.alpha(tint, hot ? 0.2 : 0.13) : (hot ? Theme.hoverWash : "transparent")
  border.width: Style.normalBorderWidth
  border.color: _washed ? Util.alpha(tint, hot ? 0.5 : 0.32) : (hot ? Theme.hairlineHot : Theme.hairline)

  Behavior on color { ColorAnimation { duration: Theme.durHover } }
  Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
  Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

  Row {
    id: row
    anchors.centerIn: parent
    spacing: Theme.iconGap
    Icon {
      visible: root.busy || root.glyph !== ""
      anchors.verticalCenter: parent.verticalCenter
      glyph: root.busy ? String.fromCodePoint(0xF04E6) : root.glyph
      spinning: root.busy
      size: Style.font.bodySmall
      color: root._washed ? root.tint : (root.hot ? Commons.Color.foreground : Theme.faint)
      Behavior on color { ColorAnimation { duration: Theme.durHover } }
    }
    AppText {
      anchors.verticalCenter: parent.verticalCenter
      text: root.text
      size: "small"
      strong: root.level === "warn" || root.level === "error"
      tone: "inherit"
      color: root.level === "warn" || root.level === "error" ? root.tint
           : root._washed || root.hot ? Commons.Color.foreground : Theme.dim
    }
    Icon {
      visible: root.chevron !== ""
      anchors.verticalCenter: parent.verticalCenter
      glyph: Model.Glyph.chevronDown
      rotation: root.chevron === "up" ? 180 : 0
      size: Style.font.caption
      color: root.level !== "" ? root.tint : Theme.dim
      Behavior on rotation { NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }
    }
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: root.disabled || root.busy ? Qt.ArrowCursor : Qt.PointingHandCursor
    onClicked: if (!root.disabled && !root.busy) root.clicked()
  }
  PanelToolTip { visible: mouse.containsMouse && root.tooltip !== "" && !Host.covers(root, Host.top); text: root.tooltip }
}
