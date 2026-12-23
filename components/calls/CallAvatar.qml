import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../base"
import "../../lib/Model.js" as Model

// The circle that stands for a caller, in every size: the contact's photo in a ring of the state's colour, or the
// state's call icon when there is no photo (or none that can be shown).
//   CallAvatar { call: main; form: "active" }                     // form: Calls.view().form, or "ended"
//   CallAvatar { call: main; form: "ringing"; size: Theme.heroBadgeSize; marked: true }   // the icon in its corner too
// The icon stays until the photo is decoded, and the photo fades in over it, so there is never an empty circle.
Item {
  id: root
  property var call: null
  property string form: "active"
  property int size: Theme.badgeSize
  property bool marked: false
  property real fillAlpha: 0.15
  property color surface: Commons.Color.popups.background       // what it is on, cut out around the corner icon
  property bool hold: false              // don't load a photo yet (the popup's first frame)
  property bool fades: true
  readonly property string photo: call && call.photo && !hold ? call.photo : ""
  readonly property bool shows: picture.item !== null && picture.item.ready
  readonly property bool settled: photo === "" ? !(hold && call && call.photo) : picture.item !== null && !picture.item.loading

  readonly property color tint: form === "held" ? Theme.warn : form === "ended" ? Theme.dim : form === "outgoing" ? Theme.accent : Theme.success
  readonly property string glyph: form === "ringing" ? Model.Glyph.callIncoming : form === "outgoing" ? Model.Glyph.callOutgoing
    : form === "held" ? Model.Glyph.callPaused : form === "ended" ? Model.Glyph.callEnd : Model.Glyph.call

  implicitWidth: size
  implicitHeight: size

  IconBadge {
    size: root.size
    fillAlpha: root.fillAlpha
    tint: root.tint
    glyph: root.glyph
    opacity: 1 - framed.opacity
    visible: opacity > 0
  }
  Item {
    id: framed
    anchors.fill: parent
    opacity: root.shows ? 1 : 0
    visible: opacity > 0 || picture.active
    Behavior on opacity { enabled: root.fades && root.shows; NumberAnimation { duration: Theme.durBase } }

    Loader {
      id: picture
      anchors.fill: parent
      anchors.margins: Px.line           // under the ring, so nothing shows between the two
      active: root.photo !== ""
      // A shader cuts the photo round. The software renderer has none, so there it is painted round.
      source: GraphicsInfo.api === GraphicsInfo.Software ? "CallPaintedPhoto.qml" : "CallPhoto.qml"
      Binding { target: picture.item; property: "path"; value: root.photo; when: picture.item !== null }
    }
    Rectangle {
      anchors.fill: parent
      radius: width / 2
      color: "transparent"
      border.width: Px.snap(Style.space(2))
      border.color: root.tint
      Behavior on border.color { ColorAnimation { duration: Theme.durBase } }
    }
    Rectangle {
      visible: root.marked
      width: Px.snap(Style.space(20))
      height: width
      x: parent.width - width + Px.snap(Style.space(2))
      y: x
      radius: width / 2
      color: Qt.rgba(root.surface.r, root.surface.g, root.surface.b, 1)
      Rectangle {
        anchors.fill: parent
        anchors.margins: Px.snap(Style.space(2))
        radius: width / 2
        color: root.tint
        Behavior on color { ColorAnimation { duration: Theme.durBase } }
        CallGlyph { anchors.fill: parent; glyph: root.glyph; size: Style.space(11); color: Theme.onColor(root.tint) }
      }
    }
  }
}
