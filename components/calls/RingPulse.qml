import QtQuick
import qs.Commons
import "../common"

// The ringing motion: two rings leave the badge one after the other, then it rests. Opacity and scale only, and no
// frames are drawn in the rest. Off when the desktop's animations are off.
Item {
  id: root
  property color tint: Theme.success
  property bool running: false
  readonly property bool _on: running && !Style.reduceMotion

  component Ring: Rectangle {
    id: ring
    property int delay: 0
    anchors.fill: parent
    radius: height / 2
    color: Util.alpha(root.tint, 0.22)
    opacity: 0
    SequentialAnimation {
      running: root._on
      loops: Animation.Infinite
      onStopped: ring.opacity = 0
      PauseAnimation { duration: ring.delay }
      ParallelAnimation {
        OpacityAnimator { target: ring; from: 1; to: 0; duration: 1100; easing.type: Easing.OutQuad }
        ScaleAnimator { target: ring; from: 1; to: 1.55; duration: 1100; easing.type: Easing.OutCubic }
      }
      PauseAnimation { duration: 1700 - ring.delay }
    }
  }
  Ring {}
  Ring { delay: 350 }
}
