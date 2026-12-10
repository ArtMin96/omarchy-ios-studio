import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// Compact level indicator: a tinted pill with a glyph (or a dot) and a short caption.
//   StatusPill { level: "warn"; text: "expires in 2 days" }
//   StatusPill { level: "ok"; text: "Connected"; dot: true }      // 6 px dot instead of the glyph, fg caption
//   level: ok | warn | error | info | busy   (anything else → info; "ready"/"failed"… are normalised)
//   glyph: override the level glyph ("" keeps the default, set `showGlyph: false` to hide)
//   quiet: true → no fill, just coloured glyph + text (for dense rows)
// Text is in the tint for warn/error/ok, dim for info; with `dot` it is the foreground for ok/info/busy.
Rectangle {
  id: root

  property string level: "info"
  property string text: ""
  property string glyph: ""
  property bool showGlyph: true
  property bool quiet: false
  property bool dot: false
  property bool compact: false

  readonly property string _lv: Model.level(level)
  readonly property color tint: Theme.levelColor(_lv)
  readonly property bool _loud: _lv === "warn" || _lv === "error"

  implicitWidth: row.implicitWidth + (quiet ? 0 : (compact ? Style.spacing.md : Style.space(10)) * 2)
  implicitHeight: quiet ? row.implicitHeight : Math.max(row.implicitHeight + Style.space(4), compact ? Style.space(18) : Style.space(22))
  radius: height / 2
  color: quiet ? "transparent" : Util.alpha(tint, _lv === "info" ? 0.08 : 0.14)
  border.width: quiet ? 0 : Style.normalBorderWidth
  border.color: quiet ? "transparent" : Util.alpha(tint, _lv === "info" ? 0.22 : 0.32)

  Behavior on color { ColorAnimation { duration: Theme.durBase } }
  Behavior on border.color { ColorAnimation { duration: Theme.durBase } }

  Row {
    id: row
    anchors.centerIn: parent
    spacing: root.dot ? Style.space(6) : Style.space(5)

    Rectangle {
      visible: root.dot && root.showGlyph
      width: Style.space(6); height: width; radius: width / 2
      color: root.tint
      anchors.verticalCenter: parent.verticalCenter
    }
    Icon {
      visible: root.showGlyph && !root.dot
      glyph: root.glyph !== "" ? root.glyph : Model.levelGlyph(root._lv)
      color: root.tint
      size: root.compact ? Style.font.caption : Style.font.bodySmall
      spinning: root._lv === "busy" && root.glyph === ""
      anchors.verticalCenter: parent.verticalCenter
    }
    AppText {
      visible: root.text !== ""
      text: root.text
      size: root.compact ? "caption" : "small"
      strong: root.dot
      tone: "inherit"
      color: root.dot ? (root._loud ? root.tint : Commons.Color.foreground) : (root._lv === "info" ? Theme.dim : root.tint)
      anchors.verticalCenter: parent.verticalCenter
    }
  }
}
