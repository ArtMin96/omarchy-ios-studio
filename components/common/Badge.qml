import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// Tiny status marker for sidebars, tabs and card headers: a dot, or a short label/count in a pill.
//   Badge { level: "error" }            // dot
//   Badge { level: "warn"; text: "3" }  // count pill
//   Badge { quiet: true; text: "2" }    // dim: informs without calling for action (e.g. toolchain updates)
//   Badge { text: "4"; color: Theme.accent }   // count in a given colour (Card's `badge` uses the accent)
Rectangle {
  id: root
  property string level: "info"
  property string text: ""
  property bool quiet: false
  property color tint: level === "info" && text !== "" ? Commons.Color.accent : Theme.levelColor(Model.level(level))

  readonly property int dot: Style.space(6)
  implicitWidth: text === "" ? dot : Math.max(label.implicitWidth + Style.spacing.md * 2, implicitHeight)
  implicitHeight: text === "" ? dot : Math.round(label.implicitHeight + Style.space(4))
  radius: height / 2
  color: quiet ? (text === "" ? Theme.faint : Util.alpha(Commons.Color.foreground, 0.07))
               : (text === "" ? tint : Util.alpha(tint, 0.2))
  Behavior on color { ColorAnimation { duration: Theme.durHover } }

  AppText {
    id: label
    anchors.centerIn: parent
    visible: root.text !== ""
    text: root.text
    size: "caption"
    strong: true
    tone: "inherit"
    color: root.quiet ? Theme.dim : root.tint
  }
}
