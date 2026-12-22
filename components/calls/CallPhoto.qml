import QtQuick
import QtQuick.Effects
import "../common"
import "../../lib/Calls.js" as Calls

// A contact's photo as a circle, in its own file so its imports load only with a photo. Decoded in the background and
// no larger than it is drawn; not cached, so nothing of it stays after the call.
Item {
  id: root
  property string path: ""
  readonly property bool ready: image.status === Image.Ready
  readonly property bool loading: image.status === Image.Loading

  Image {
    id: image
    anchors.fill: parent
    visible: false
    asynchronous: true
    cache: false
    autoTransform: true
    fillMode: Image.PreserveAspectCrop
    sourceSize: Qt.size(Math.ceil(root.width * Px.ratio), Math.ceil(root.height * Px.ratio))
    source: Calls.fileUrl(root.path)
  }
  Rectangle { id: disc; anchors.fill: parent; radius: width / 2; visible: false; layer.enabled: true }
  MultiEffect {
    anchors.fill: parent
    source: image
    autoPaddingEnabled: false
    maskEnabled: true
    maskSource: disc
    maskThresholdMin: 0.5
    maskSpreadAtMin: 1
  }
}
