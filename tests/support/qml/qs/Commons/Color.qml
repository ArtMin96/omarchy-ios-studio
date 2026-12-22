pragma Singleton
import QtQuick

// Stand-in for Omarchy's qs.Commons, with the names the app uses.
QtObject {
  readonly property color foreground: "#dddddd"
  readonly property color background: "#121212"
  readonly property color accent: "#e68e0d"
  readonly property color urgent: "#d35f5f"
  readonly property string currentThemePath: "/nonexistent"
  readonly property var popups: ({ background: background })
  readonly property var tooltip: ({ background: background, border: accent, text: foreground })
}
