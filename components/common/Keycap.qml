import QtQuick
import qs.Commons
import qs.Commons as Commons

// One key, drawn as a keycap: a small rounded chip with a hairline border, a subtle fill and a slightly
// heavier bottom edge, monospace caption. Every key in the app looks like this (ShortcutSheet, the
// sidebar's `?` hint, menus). Single characters get a square cap, words grow to fit.
//   Keycap { text: "?" }
//   Keycap { text: "Ctrl"; compact: true }
//   KeyCombo { keys: "Ctrl+Tab" }          // several keys with "+" / "/" between them
Item {
  id: root
  property string text: ""
  property bool compact: false
  property bool hot: false                 // hovered / highlighted: the label and border brighten

  readonly property int capHeight: compact ? Style.space(18) : Style.space(20)
  implicitHeight: capHeight
  implicitWidth: Math.max(capHeight, Math.ceil(label.implicitWidth) + Theme.gapSm * 2)

  // The cap's lip: a 1 px heavier edge under the face, like a physical key.
  Rectangle {
    anchors.fill: parent
    radius: Math.round(root.capHeight * 0.3)
    color: Util.alpha(Commons.Color.foreground, root.hot ? 0.28 : (Theme.isDark ? 0.16 : 0.22))
    Behavior on color { ColorAnimation { duration: Theme.durHover } }
  }
  Rectangle {
    anchors.fill: parent
    anchors.bottomMargin: 1
    radius: Math.round(root.capHeight * 0.3)
    color: Qt.tint(Commons.Color.background, Util.alpha(Commons.Color.foreground, root.hot ? 0.12 : (Theme.isDark ? 0.07 : 0.05)))
    border.width: 1
    border.color: Util.alpha(Commons.Color.foreground, root.hot ? 0.3 : (Theme.isDark ? 0.14 : 0.2))
    Behavior on color { ColorAnimation { duration: Theme.durHover } }
  }
  AppText {
    id: label
    anchors.centerIn: parent
    anchors.verticalCenterOffset: -0.5
    text: root.text
    size: "caption"
    mono: true
    strong: root.text.length === 1
    tone: "inherit"
    color: root.hot ? Commons.Color.foreground : Util.alpha(Commons.Color.foreground, 0.82)
  }
}
