import QtQuick
import qs.Commons
import qs.Commons as Commons

// Compact segmented control (filters and sort in toolbars): one track, a highlight that slides to the
// chosen option. For forms prefer qs.Ui ButtonGroup.
//   ButtonGroupLite { options: [{value: "", label: "All"}, {value: "error", label: "Errors"}]; value: v; onPicked: function(v) { … } }
// An option may also carry `glyph` and `color` (its own hue for the highlight and glyph).
Rectangle {
  id: root
  property var options: []
  property string value: ""
  signal picked(string value)

  readonly property int pad: Style.space(3)
  readonly property int selectedIndex: {
    for (let i = 0; i < options.length; i++) if (options[i].value === value) return i
    return -1
  }
  readonly property Item _sel: selectedIndex >= 0 && cells.count > selectedIndex ? cells.itemAt(selectedIndex) : null
  readonly property color _selColor: selectedIndex >= 0 && options[selectedIndex] && options[selectedIndex].color ? options[selectedIndex].color : Commons.Color.accent

  implicitWidth: row.implicitWidth + pad * 2
  implicitHeight: Math.max(Theme.controlHeight, row.implicitHeight + pad * 2)
  radius: height / 2
  color: Theme.trackSubtle
  border.width: Style.normalBorderWidth
  border.color: Theme.hairline
  opacity: enabled ? 1 : 0.45

  Rectangle {
    id: highlight
    property bool ready: false
    visible: root._sel !== null
    x: root._sel ? root._sel.x + root.pad : 0
    y: root.pad
    width: root._sel ? root._sel.width : 0
    height: root.height - root.pad * 2
    radius: height / 2
    color: Util.alpha(root._selColor, 0.18)
    border.width: Style.normalBorderWidth
    border.color: Util.alpha(root._selColor, 0.5)
    Behavior on x { enabled: highlight.ready; NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
    Behavior on width { enabled: highlight.ready; NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
    Behavior on color { ColorAnimation { duration: Theme.durSlide } }
    Component.onCompleted: Qt.callLater(function() { highlight.ready = true })
  }

  Row {
    id: row
    x: root.pad
    y: root.pad
    height: root.height - root.pad * 2
    Repeater {
      id: cells
      model: root.options
      delegate: Item {
        id: cell
        required property var modelData
        required property int index
        readonly property bool sel: root.selectedIndex === index
        implicitWidth: content.implicitWidth + Style.spacing.xl * 2
        implicitHeight: content.implicitHeight + Style.spacing.xs * 2
        height: row.height
        width: implicitWidth
        Row {
          id: content
          anchors.centerIn: parent
          spacing: Style.space(5)
          Icon {
            visible: !!cell.modelData.glyph
            anchors.verticalCenter: parent.verticalCenter
            glyph: cell.modelData.glyph || ""
            size: Style.font.bodySmall
            color: cell.sel ? (cell.modelData.color || Commons.Color.accent) : (h.hovered ? Commons.Color.foreground : Theme.dim)
          }
          AppText {
            anchors.verticalCenter: parent.verticalCenter
            text: cell.modelData.label
            size: "small"
            strong: cell.sel
            tone: cell.sel || h.hovered ? "primary" : "dim"
          }
        }
        HoverHandler { id: h; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: root.picked(cell.modelData.value) }
      }
    }
  }
}
