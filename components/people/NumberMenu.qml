import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Calls.js" as Calls
import "../../lib/Model.js" as Model

// The numbers of a person who has several, under their row, or above it near the bottom of the window.
//   NumberMenu { id: menu; onPicked: function(number) { … } }        menu.openAt(row, person, 0)
// Keys: ↑/↓ (j/k) move, Enter picks, Esc closes; the focus goes back to where it was. The Enter that opened it picks
// nothing: it has to be let go first (openAt's `key`), however long it is held.
// `note(number)` is said after a number's label when a pick does something else with it than with the others.
// `pickedAt` is where the pointer was at the last pick (in the window), null when a key picked.
Popup {
  id: root
  property var person: null
  property int cursor: 0
  property Item _focused: null
  property bool _open: false                 // takes picks: not while it fades out
  property bool _held: false                 // the key that opened it is still down
  property var _rest: null                   // where the pointer was when the menu came up under it
  readonly property var numbers: person ? person.numbers : []
  property var note: function(number) { return "" }
  property var pickedAt: null
  signal picked(string number)

  function openAt(row, who, first, key) {
    if (_open) return
    person = who
    _open = true
    _held = key === true
    _rest = null
    cursor = Math.max(0, first || 0)
    _focused = row.Window.activeFocusItem
    // Placed once, not a child of the row: the row can go (a search is cleared) before the menu has faded out.
    // Its height is counted: the rows aren't laid out before it first opens.
    var top = row.mapToItem(parent, 0, 0)
    var tall = numbers.length * (Theme.rowHeight + Theme.gapXxs) - Theme.gapXxs + 2 * padding
    var fits = row.mapToItem(null, 0, row.height).y + Theme.gapXs + tall + margins <= row.Window.height
    x = top.x + row.width - Theme.rowPadX - width
    y = fits ? top.y + row.height + Theme.gapXs : top.y - tall - Theme.gapXs
    open()
  }
  function _pick(i, at) {
    var n = numbers[i]
    if (!_open || !n) return
    close()
    pickedAt = at || null
    picked(n.number)
  }
  // The highlight follows the pointer when it moves, not when the menu opens under it.
  function _over(i, at) {
    if (_rest === null) _rest = at
    else if (at.x !== _rest.x || at.y !== _rest.y) cursor = i
  }
  onAboutToHide: _open = false

  width: Style.space(260)
  padding: Theme.gapXs
  margins: Theme.gapMd
  focus: true
  modal: true                          // the list doesn't move under it
  dim: false
  closePolicy: Popup.CloseOnPressOutside | Popup.CloseOnEscape
  onOpened: rows.forceActiveFocus()
  onClosed: { if (_focused && _focused.visible) _focused.forceActiveFocus(); _focused = null }

  enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(120) } }
  exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.dur(90) } }
  background: Rectangle {
    radius: Theme.radius
    color: Commons.Color.popups.background
    border.width: Style.normalBorderWidth
    border.color: Theme.hairlineHot
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
  }

  contentItem: Column {
    id: rows
    focus: true
    spacing: Theme.gapXxs
    Keys.onPressed: function(event) {
      var a = Model.keyAction(event)
      if (a === "down") root.cursor = Math.min(root.numbers.length - 1, root.cursor + 1)
      else if (a === "up") root.cursor = Math.max(0, root.cursor - 1)
      else if (a === "activate") { if (!event.isAutoRepeat && !root._held) root._pick(root.cursor) }
      else if (event.key === Qt.Key_Escape) root.close()
      event.accepted = true                    // nothing reaches the page under it
    }
    Keys.onReleased: function(event) { if (!event.isAutoRepeat) root._held = false }
    Repeater {
      model: root.numbers
      delegate: Rectangle {
        id: row
        required property var modelData
        required property int index
        readonly property string words: [modelData.label, root.note(modelData.number)].filter(function(w) { return !!w }).join(" · ")
        width: rows.width
        height: Theme.rowHeight
        radius: Theme.radiusSmall
        color: root.cursor === index ? Theme.hoverWash : "transparent"
        Column {
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.margins: Theme.controlPadX
          anchors.verticalCenter: parent.verticalCenter
          spacing: Theme.gapXxs
          AppText { width: parent.width; text: Calls.formatNumber(row.modelData.number); elide: Text.ElideRight }
          AppText { width: parent.width; visible: text !== ""; text: row.words; size: "small"; tone: "dim"; elide: Text.ElideRight }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor; onPointChanged: if (hovered) root._over(row.index, point.scenePosition) }
        TapHandler { onTapped: function(point) { root._pick(row.index, point.scenePosition) } }
      }
    }
  }
}
