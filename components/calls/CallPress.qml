import QtQuick
import qs.Commons
import "../common"

// What every control of the calls popup is pressed through (CallButton, CallTile, the keypad's keys):
// mouse, Tab with Enter or Space, and a focus ring. It gives `activated(callId)` only for a press meant for it:
//   - at the release everything is as it was at the press: the popup's layout, the call, and what the control does;
//   - the guard accepts both (nothing appeared or moved in the last 400 ms either);
//   - it's usable and not busy, and a held-down key counts once.
MouseArea {
  id: root
  required property var guard            // CallState: accepts(), touched()
  property string callId: ""             // the call drawn on this control, handed back with activated()
  property bool usable: true
  property bool busy: false
  property string label: ""              // for screen readers
  property string meaning: label         // what a press does, when the label can change without it
  property string tip: ""                // shown under the mouse, also while it can't be used
  property real ringRadius: height / 2
  readonly property bool interactive: usable && !busy && enabled
  readonly property bool hot: containsMouse && interactive
  readonly property bool held: pressed && _armed !== null
  signal activated(string callId)

  readonly property string _what: [guard.layoutKey, callId, meaning].join("\n")
  property var _armed: null              // `_what` when the press began; null = that press doesn't count

  hoverEnabled: true
  onContainsMouseChanged: {
    if (containsMouse && tip !== "") guard.hovered = root
    else if (guard.hovered === root) guard.hovered = null
  }
  acceptedButtons: Qt.LeftButton
  cursorShape: interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
  // In Tab's way only while it can be pressed. One that has the focus then gives it back to the popup first: Qt
  // doesn't take a focused item out of Tab's way, so it would keep its ring and its place.
  readonly property bool _reachable: visible && enabled && usable
  on_ReachableChanged: _reach()
  Component.onCompleted: _reach()
  function _reach() {
    if (!_reachable && activeFocus) focus = false
    activeFocusOnTab = _reachable
  }

  onPressed: {
    guard.touched()
    _armed = interactive && guard.accepts() ? _what : null
  }
  onCanceled: _armed = null
  onClicked: {
    const armed = _armed
    _armed = null
    if (armed === _what && interactive && guard.accepts()) activated(callId)
  }
  Keys.onPressed: function(event) {
    if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].indexOf(event.key) < 0) return
    event.accepted = true
    if (!event.isAutoRepeat && interactive && guard.accepts()) activated(callId)
  }

  Accessible.role: Accessible.Button
  Accessible.name: label
  Accessible.onPressAction: if (interactive && guard.accepts()) activated(callId)

  Rectangle {
    anchors.fill: parent
    anchors.margins: -Px.snap(Style.space(3))
    visible: root.activeFocus
    radius: root.ringRadius + Style.space(3)
    color: "transparent"
    border.width: Px.snap(Style.space(2))
    border.color: Util.alpha(Theme.accent, 0.6)
  }
}
