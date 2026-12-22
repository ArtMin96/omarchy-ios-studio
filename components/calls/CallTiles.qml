import QtQuick
import qs.Commons
import "../common"
import "../../lib/Model.js" as Model

// The card's controls during a call: the keypad, swap or resume while a call is on hold (Bluetooth can't put a single
// call on hold), and getting the sound when it is on the iPhone. What can't be done isn't offered; the keypad alone
// leaves room to say where the sound is.
Row {
  id: root
  required property var popup
  readonly property int count: 1 + (popup.holds ? 1 : 0) + (popup.here ? 0 : 1)
  readonly property real tile: Px.snap((width - spacing * (count - 1)) / count)
  spacing: Px.snap(Theme.gapMd)

  CallTile {
    id: keypad
    width: root.count === 1 ? Px.snap((root.width - root.spacing * 2) / 3) : root.tile
    guard: root.popup
    glyph: Model.Glyph.dialpad
    text: "Keypad"
    checked: root.popup.keypadOpen
    usable: root.popup.canKeypad
    onActivated: root.popup.keypad = !root.popup.keypadOpen
  }
  CallTile {
    visible: root.popup.holds
    width: root.tile
    guard: root.popup
    callId: root.popup.main ? root.popup.main.id : ""
    glyph: root.popup.swaps ? Model.Glyph.swapCalls : Model.Glyph.play
    text: root.popup.swaps ? "Swap" : "Resume"
    usable: root.popup.live
    busy: root.popup.isBusy("swap", callId)
    onActivated: id => root.popup.swap(id)
  }
  CallTile {
    visible: !root.popup.here
    width: root.tile
    guard: root.popup
    glyph: Model.Glyph.laptop
    text: root.count === 3 ? "Sound here" : "Move sound here"
    label: "The sound is on your iPhone. Move it to this computer"
    usable: root.popup.live
    busy: root.popup.isBusy("sound")
    onActivated: root.popup.fetchSound()
  }
  Item {
    visible: root.count === 1
    width: Px.snap(root.width - root.spacing - keypad.width)
    height: keypad.height
    CallGlyph {
      id: where
      x: Px.snap(Theme.gapMd)
      y: Px.snap((parent.height - height) / 2)
      glyph: Model.Glyph.laptop
      size: Style.font.heading
      color: Theme.dim
    }
    Column {
      anchors.left: where.right
      anchors.leftMargin: Theme.gapMd
      anchors.right: parent.right
      y: Px.snap((parent.height - height) / 2)
      spacing: Theme.gapXxs
      AppText { width: parent.width; text: "Sound on this computer"; size: "small"; elide: Text.ElideRight }
      AppText { width: parent.width; text: "Change it on your iPhone"; size: "caption"; tone: "dim"; elide: Text.ElideRight }
    }
  }
}
