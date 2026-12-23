import QtQuick
import QtQuick.Effects
import qs.Commons
import qs.Commons as Commons
import "../common"
import "../../lib/Model.js" as Model
import "../../lib/PhoneBook.js" as PhoneBook

// The circle that stands for a person: their picture, else the initials, else a person icon.
//   PersonCircle { name: person.name; picture: path; size: Theme.badgeSize }
// A picture is decoded in the background at the size it is drawn and not cached; the initials stay until it is there.
Rectangle {
  id: root
  property string name: ""
  property string picture: ""              // an absolute path, or ""
  property string glyph: ""                // shown instead of the initials
  property color tint: Commons.Color.foreground
  property int size: Style.space(36)
  readonly property string letters: glyph !== "" ? "" : PhoneBook.initials(name)
  readonly property bool shows: photo.item !== null && photo.item.ready

  implicitWidth: size
  implicitHeight: size
  radius: width / 2
  color: shows ? "transparent" : Util.alpha(tint, Qt.colorEqual(tint, Commons.Color.foreground) ? 0.08 : 0.15)

  AppText {
    anchors.centerIn: parent
    visible: !root.shows && root.letters !== ""
    text: root.letters
    size: root.size >= Theme.heroBadgeSize ? "subtitle" : root.size >= Style.space(32) ? "body" : "small"
    tone: "inherit"
    color: Theme.dim
  }
  Loader {                                 // nearly every circle has initials: the icon is made for the ones without
    anchors.fill: parent
    active: !root.shows && root.letters === ""
    sourceComponent: IconBadge {
      size: root.size
      glyph: root.glyph !== "" ? root.glyph : Model.Glyph.account
      glyphSize: Style.font.iconLarge
      fillAlpha: 0
      glyphColor: Qt.colorEqual(root.tint, Commons.Color.foreground) ? Theme.dim : root.tint
    }
  }
  Loader {
    id: photo
    anchors.fill: parent
    active: root.picture !== "" && GraphicsInfo.api !== GraphicsInfo.Software       // that one can't draw the mask
    sourceComponent: Item {
      readonly property bool ready: image.status === Image.Ready
      Image {
        id: image
        anchors.fill: parent
        visible: false
        asynchronous: true
        cache: false
        autoTransform: true
        fillMode: Image.PreserveAspectCrop
        sourceSize: Qt.size(Math.ceil(root.size * Screen.devicePixelRatio), Math.ceil(root.size * Screen.devicePixelRatio))
        source: Util.fileUrl(root.picture)
      }
      Rectangle { id: disc; anchors.fill: parent; radius: width / 2; visible: false; layer.enabled: true; layer.smooth: true }      // smooth: round at scale 1.25 too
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
  }
}
