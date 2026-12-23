pragma Singleton
import QtQuick

QtObject {
  property int gapsOut: 5
  property int cornerRadius: 8
  property int normalBorderWidth: 1
  property bool reduceMotion: true
  readonly property var easeOut: [0.2, 0, 0, 1, 1, 1]
  readonly property var font: ({ family: "monospace", caption: 10, bodySmall: 11, body: 12, subtitle: 13, title: 14, heading: 16, display: 24, displayLarge: 32, icon: 14, iconLarge: 18 })
  readonly property var spacing: ({ hairline: 1, huge: 32, controlPaddingX: 12, controlPaddingY: 6, inputPaddingY: 6 })
  readonly property var bar: ({ sizeHorizontal: 0 })              // no bar on the screen the tests draw on
  function space(px) { return px }
  function duration(ms) { return 0 }
}
