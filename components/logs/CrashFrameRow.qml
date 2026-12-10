import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// One frame of the crashed thread in CrashReportView (logs slice), in three aligned monospace columns:
// index (right-aligned), module, symbol. An app frame that crash symbolication resolved shows its file:line
// under the symbol, and a click opens that line in the editor (like BuildDiagnosticRow). The report's own
// '<n> <image> <symbol>' line is split into the columns; a line that doesn't parse goes in the symbol column.
//   CrashFrameRow { text: "4 WeatherGlance ForecastStore.load(from:)"; info: sym.frames[4]; mine: true
//                   indexWidth: w1; moduleWidth: w2; onClicked: … }
Rectangle {
  id: root
  property string text: ""
  property var info: null          // { image, function, file, path, line, column } or null
  property bool mine: false        // a frame in the app's own image
  property bool hasCursor: false
  property real indexWidth: Style.space(16)
  property real moduleWidth: Style.space(160)
  readonly property bool hasFile: !!info && !!info.file
  readonly property string where: hasFile ? info.file + (info.line ? ":" + info.line + (info.column ? ":" + info.column : "") : "") : ""
  readonly property var parts: {
    var m = /^\s*(\d+)\s+(\S+)\s+(.*)$/.exec(root.text)
    var sym = m ? m[3] : root.text
    // the summary line ends with " (file:line)"; that goes on its own line below
    if (root.hasFile && sym.endsWith(" (" + root.where + ")")) sym = sym.slice(0, -(root.where.length + 3))
    return { index: m ? m[1] : "", module: m ? m[2] : "", symbol: sym }
  }
  readonly property bool hot: hasFile && (hoverH.hovered || hasCursor)

  signal clicked()

  implicitHeight: cols.implicitHeight + Theme.gapXs * 2
  implicitWidth: Style.space(320)
  radius: Theme.radiusSmall
  color: hot ? Theme.hoverWash : "transparent"
  Behavior on color { ColorAnimation { duration: Theme.durHover } }

  RowLayout {
    id: cols
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.leftMargin: Theme.gapSm
    anchors.rightMargin: Theme.gapSm
    anchors.verticalCenter: parent.verticalCenter
    spacing: Theme.gapLg

    AppText {
      Layout.preferredWidth: root.indexWidth
      Layout.alignment: Qt.AlignTop
      horizontalAlignment: Text.AlignRight
      text: root.parts.index
      size: "small"; mono: true; tone: "faint"
    }
    AppText {
      Layout.preferredWidth: root.moduleWidth
      Layout.alignment: Qt.AlignTop
      text: root.parts.module
      elide: Text.ElideRight
      size: "small"; mono: true; strong: root.mine
      tone: root.mine ? "primary" : "dim"
    }
    ColumnLayout {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignTop
      spacing: 0
      AppText {
        Layout.fillWidth: true
        text: root.parts.symbol
        elide: Text.ElideRight
        size: "small"; mono: true; strong: root.mine
        tone: root.mine ? "primary" : "dim"
      }
      AppText {
        Layout.fillWidth: true
        visible: root.hasFile
        text: root.where
        elide: Text.ElideMiddle
        size: "caption"; mono: true
        tone: root.hot ? "accent" : "faint"
        font.underline: root.hot
      }
    }
    Icon {
      visible: root.hasFile
      Layout.alignment: Qt.AlignVCenter
      glyph: Model.Glyph.openExternal
      size: Style.font.bodySmall
      color: root.hot ? Theme.dim : "transparent"
    }
  }

  HoverHandler { id: hoverH; cursorShape: root.hasFile ? Qt.PointingHandCursor : Qt.ArrowCursor }
  TapHandler { onTapped: if (root.hasFile) root.clicked() }
}
