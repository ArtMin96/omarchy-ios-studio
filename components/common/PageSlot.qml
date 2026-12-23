import QtQuick

// The place of one page in the window. The page has the keyboard only while `keys` is true: a page that isn't on screen,
// or is under a dialog, can't hold or get it, so nothing is typed into a field nobody sees. When only a dialog was over
// it, the field that had the focus has it again after.
//   PageSlot { keys: current && shown && Host.depth === 0; sourceComponent: … }
Loader {                                   // a focus scope: it remembers its page's field
  id: root
  property bool keys: false
  property bool current: true              // the page the user is on, also under a dialog
  property bool _had: false

  onKeysChanged: {
    if (!keys) { _had = activeFocus && current; focus = false }
    else if (_had) { _had = false; forceActiveFocus() }
  }
  onCurrentChanged: if (!current) _had = false
  // A page that takes the focus by itself, late: it goes back to the window at once.
  onActiveFocusChanged: if (activeFocus && !keys) focus = false

  // Nor does a field on a tab or a card of the page that isn't shown (any more): Qt leaves it the focus, and gives it
  // to one that asks while hidden. `_holder` is set here and not bound to the focus: taking the focus away changes it.
  property Item _holder: null
  function _drop() {
    _holder = activeFocus ? Window.activeFocusItem : null
    if (_holder && !_holder.visible) _holder.focus = false
  }
  Connections { target: root.Window.window; function onActiveFocusItemChanged() { root._drop() } }
  Connections { target: root._holder; function onVisibleChanged() { root._drop() } }
}
