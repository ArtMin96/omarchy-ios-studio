import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import "../../lib/Calls.js" as Calls

// Where the popup is, per monitor (Calls.HOME, the top right corner, until it is dragged), kept in
// calls-popup.json in iOS Studio's state folder: read once at the start, written once per drop.
Item {
  id: root
  visible: false
  property string monitor: ""            // the one the popup is on
  readonly property var current: _places[monitor] || Calls.HOME
  property var _places: ({})
  Component.onCompleted: _places = Calls.readPlaces(file.text())

  function keep(place) {
    if (JSON.stringify(place) === JSON.stringify(current) || monitor === "") return
    const text = Calls.writePlaces(_places, monitor, place)
    _places = Calls.readPlaces(text)
    file.setText(text)
  }

  // The monitor to open on: the focused one. null = not known (yet), then the compositor picks.
  readonly property var screen: {
    const all = Quickshell.screens
    if (all.length === 1) return all[0]
    const name = Hyprland.focusedMonitor ? Hyprland.focusedMonitor.name : ""
    return all.find(s => s.name === name) || null
  }

  FileView {
    id: file
    path: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/ios-studio/calls-popup.json"
    blockLoading: true
    atomicWrites: true
    printErrors: false
  }
}
