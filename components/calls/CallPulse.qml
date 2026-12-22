import QtQuick

// Answers the listener's "do you still work?" (CallService.pinged). The answer means that the event loop runs and that the
// popup has taken over the state before the question. So it is given from the loop, never from the socket's signal,
// waits behind an update that is on its way, and several questions at once get one answer for the newest state.
//   CallPulse { service: calls; popup: … }        // popup: the CallState, null until there is one
QtObject {
  id: root
  required property var service
  required property var popup
  property int _seq: -1                    // the state asked about, -1 = no question

  onPopupChanged: Qt.callLater(_answer)
  readonly property Connections _asks: Connections {
    target: root.service
    function onPinged(seq) { root._seq = seq; Qt.callLater(root._answer) }
  }
  function _answer() {
    if (_seq < 0 || !popup) return
    if (popup.due) { Qt.callLater(_answer); return }
    const seq = _seq
    _seq = -1
    service.alive(seq)
  }
}
