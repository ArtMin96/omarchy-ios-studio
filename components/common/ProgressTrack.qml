import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// Thin pill progress track (a meter).
//   ProgressTrack { value: 0.42 }                         // determinate (0…1)
//   ProgressTrack { indeterminate: true }                 // sliding segment
//   ProgressTrack { value: f; label: "1.2 / 2.8 GB"; trailing: "2 min left" }   // with caption row
//   ProgressTrack { value: 3 / 7; marker: 1; color: Theme.warn }                 // a marker line at 0…1
//   level: "" (accent) | ok | warn | error; `color` overrides the fill colour (a category hue)
ColumnLayout {
  id: root
  property real value: 0
  property bool indeterminate: false
  property string level: ""
  property string label: ""
  property string trailing: ""
  property real thickness: Style.space(5)
  property real marker: -1
  property color color: level === "" ? Commons.Color.accent : Theme.levelColor(level)
  readonly property color tint: color

  spacing: Style.spacing.sm

  Rectangle {
    id: track
    Layout.fillWidth: true
    Layout.preferredHeight: root.thickness
    radius: height / 2
    color: Theme.track
    clip: true

    Rectangle {
      visible: !root.indeterminate
      height: parent.height
      radius: parent.radius
      width: Math.max(root.value > 0 ? height : 0, parent.width * Math.max(0, Math.min(1, root.value)))
      color: Util.alpha(root.tint, 0.85)
      Behavior on width { NumberAnimation { duration: Theme.dur(260); easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
      Behavior on color { ColorAnimation { duration: Theme.durBase } }
    }

    Rectangle {
      id: seg
      visible: root.indeterminate
      height: parent.height
      radius: parent.radius
      width: parent.width * 0.3
      color: root.tint
      x: -width
      NumberAnimation on x {
        running: root.indeterminate && root.visible
        from: -seg.width; to: track.width
        duration: Theme.dur(1300) || 1300
        loops: Animation.Infinite
        easing.type: Easing.InOutQuad
      }
    }
  }
  // The marker sits outside the clipped track so it can stand a little taller than it.
  Item {
    Layout.fillWidth: true
    Layout.preferredHeight: 0
    Layout.topMargin: -root.spacing
    visible: root.marker >= 0 && root.marker <= 1
    Rectangle {
      x: Math.round(parent.width * Math.max(0, Math.min(1, root.marker)) - width / 2)
      y: -root.thickness - Style.space(2)
      width: Style.space(2)
      height: root.thickness + Style.space(4)
      radius: width / 2
      color: Theme.dim
    }
  }

  RowLayout {
    Layout.fillWidth: true
    visible: root.label !== "" || root.trailing !== ""
    AppText { Layout.fillWidth: true; text: root.label; size: "small"; tone: "dim"; elide: Text.ElideRight }
    AppText { text: root.trailing; size: "small"; tone: "faint" }
  }
}
