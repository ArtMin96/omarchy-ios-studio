import QtQuick
import "../../core"
import "../../lib/Calls.js" as Calls

// What the calls popup shows and does, without its looks: which call has the buttons, the two sizes, the clock, the
// commands and the guard on every press. CallPopup draws it (twice while it is dragged), calls.qml owns it.
//
// It follows the last state's view (Calls.view): `main` has the buttons, `other` is a second call. When the last call
// ends it stays 1.5 s with the duration, then says `finished`. Every button goes through CallPress, which asks
// accepts() here and hands back the id of the call it was drawn for, so a late click never reaches another call.
Item {
  id: root
  visible: false
  required property var service          // CallService, or a stand-in with the same names
  property bool framed: false            // the first frame is on screen; set by the window
  property bool moving: false            // it is being dragged, or settles after it; set by the window
  signal finished()
  signal keysWanted(bool wanted)         // a click: take the keyboard; Escape: give it back

  // The control under the mouse, for its tip.
  property Item hovered: null

  // ---------------------------------------------------------- the call
  property var shown: ({ form: "", main: null, other: null, more: 0 })
  readonly property string form: shown.form
  readonly property var main: shown.main
  readonly property var other: shown.other
  readonly property int more: shown.more
  readonly property bool ended: form === "ended"
  readonly property bool talking: form === "active" || form === "held"
  readonly property bool connected: service.connected
  readonly property bool live: connected && !ended && !leaving              // buttons can work
  property string phone: ""              // the iPhone's name
  property var all: []                   // every call of this state
  property string time: ""
  property string otherTime: ""
  property bool leaving: false           // it fades out; it can come back for a new call until it has `finished`

  // The limits, in ms. Properties, so that a test needn't wait for them.
  property int endedFor: 1500            // "Call ended" stays this long after the last call
  property int lostFor: 1500             // without the listener: time for one reconnect
  property int busyFor: 3000             // a command's button, when the state it should bring never comes
  property int errorFor: 6000            // a failed command's message

  // The user closes it: `hidden` calls aren't shown any more, and the listener is told which ones they are before the
  // process ends. The exit alone can't say that a call which came meanwhile wasn't one of them.
  property var hidden: []
  property bool _telling: false
  property bool _faded: false
  property bool _over: false
  function hide() {
    const ids = [main, other].filter(c => c).map(c => c.id)
    if (!live || ids.length === 0) return
    hidden = hidden.concat(ids)
    _telling = true
    leaving = true
    keysWanted(false)
    service.hide(ids, function() {       // whatever the answer is, also none in time: it was closed
      if (!root) return
      root._telling = false
      root._end()
    })
  }
  function faded() { _faded = true; _end() }            // the views: nothing is on screen any more
  function _end() {
    if (!leaving || !_faded || _telling || _over) return
    _over = true
    finished()
  }

  // The call's sound is on this computer. Without it the call is heard, and muted, on the iPhone itself.
  // While it changes over (`switching`, a moment at the answer) what was said before stays, "here" when nothing was yet.
  readonly property var _phone: main ? Calls.phoneOf(service.phones, main.phone) : null
  readonly property bool here: !!_phone && (_phone.audio === true || _phone.switching === true && _wasHere)
  property bool _wasHere: true
  on_PhoneChanged: _keepHere()
  onTalkingChanged: _keepHere()
  function _keepHere() { if (!talking) _wasHere = true; else if (_phone && _phone.switching !== true) _wasHere = _phone.audio === true }
  readonly property bool muted: here && service.muted
  readonly property bool canMute: live && here
  readonly property bool canKeypad: live && form === "active"
  readonly property bool holds: talking && Calls.canSwap(all, main.phone)                  // there is one to resume
  readonly property bool swaps: holds && form === "active"                                // and one to put on hold
  function canHangup(call) { return live && Calls.canHangup(all, call) }

  // ---------------------------------------------------------- two sizes
  // A call that is on is the pill until the user opens the card; that choice lasts for the call. A second call or a
  // failed command shows the card by itself.
  property bool open: false
  property bool _endedSmall: false
  readonly property bool small: ended ? _endedSmall : talking && !open && !other && error === ""
  property bool keypad: false
  readonly property bool keypadOpen: keypad && form === "active" && !small
  property string typed: ""              // on the keypad, the last 24 keys
  function unfold(on) { open = on; if (!on) keypad = false }

  property string error: ""
  Timer { running: root.error !== ""; interval: root.errorFor; onTriggered: root.error = "" }

  // `due`: a state is here that isn't drawn yet.
  property bool due: false
  // Run from the event loop, not from the socket's signal: several states that arrive together are drawn once, and
  // the views aren't built or taken down inside the service's own change.
  function update() {
    due = false
    const calls = service.calls.filter(c => !hidden.includes(c.id)), v = Calls.view(calls)
    const closed = !!main && hidden.includes(main.id)
    hidden = hidden.filter(id => service.calls.some(c => c.id === id))
    if (v.main) {
      bye.stop()
      leaving = false
      _faded = false
      if (ended || !calls.some(c => (main && c.id === main.id) || (other && c.id === other.id))) {
        open = false                     // a new call, not one that goes on
        keypad = false
        typed = ""
      }
      phone = Calls.phoneName(service.phones, v.main.phone)
      all = service.calls
      shown = v
    } else if (closed) {
      return                             // on its way out
    } else if (main && !ended) {
      const last = main
      _endedSmall = small
      time = Calls.duration(last.since, Clock.now())
      otherTime = ""
      shown = { form: "ended", main: last, other: null, more: 0 }
      bye.restart()
    } else if (!main) finished()
    tick()
  }
  Component.onCompleted: update()
  Connections {
    target: root.service
    function onCallsChanged() { root.due = true; Qt.callLater(root.update) }
    function onConnectedChanged() { if (!root.service.connected && !root.ended) lost.restart(); else lost.stop() }
  }
  Timer { id: bye; interval: root.endedFor; onTriggered: root.leaving = true }
  Timer { id: lost; interval: root.lostFor; onTriggered: root.leaving = true }

  // ---------------------------------------------------------- the clock: once a second, on the second
  function tick() {
    clock.stop()
    if (ended) return
    const now = Clock.now(), second = other && other.state === "active" ? other : null
    time = form === "active" ? Calls.duration(main.since, now) : ""
    otherTime = second ? Calls.duration(second.since, now) : ""
    const timed = form === "active" ? main : second
    if (!timed || timed.since === null) return
    clock.interval = Calls.untilNextSecond(timed.since, now) + 5
    clock.start()
  }
  Timer { id: clock; onTriggered: root.tick() }

  // ---------------------------------------------------------- presses
  // Everything a button's place and meaning depend on. CallPress remembers it at the press, and the release counts only
  // while it is the same: that is what ties a click to its call. The 400 ms without a press after a change are extra, for
  // a click that was already on its way: only the time tells it from one that is meant for what is there now.
  readonly property string callKey: [form, main ? main.id : "", other ? other.id : ""].join("|")
  readonly property string layoutKey: [callKey, small, keypadOpen, framed, moving].join("|")
  property real _since: Clock.now()
  onLayoutKeyChanged: _since = Clock.now()
  onCallKeyChanged: {
    _since = Clock.now()
    error = ""
    const keep = {}
    for (const k in busy) if (k === "mute" || k === "sound") keep[k] = true
    busy = keep
  }
  function accepts() { return framed && live && !moving && Clock.now() - _since >= 400 }
  function touched() {                   // any click on the popup
    error = ""
    hovered = null
    keysWanted(true)
  }

  // A command's button is busy until its reply; one that changes the call stays busy until the state shows it
  // (at most 3 s), so it can't be pressed twice in between.
  property var busy: ({})
  function isBusy(what, id) { return busy[id ? what + ":" + id : what] === true }
  function _mark(key, on) {
    const b = Object.assign({}, busy)
    if (on) b[key] = true
    else delete b[key]
    busy = b
  }
  function _run(key, start) {
    if (busy[key] === true) return
    error = ""
    _mark(key, true)
    start(function(ok, err) {
      if (!root || busy[key] !== true) return            // that call is over
      if (ok && key !== "mute" && key !== "sound") { settle.restart(); return }
      _mark(key, false)
      if (!ok && live) error = err.message
    })
  }
  // The limit for a state that never comes: the iPhone took the command and did nothing.
  Timer { id: settle; interval: root.busyFor; onTriggered: root.busy = ({}) }

  function answer(id) { _run("answer:" + id, cb => service.answer(id, cb)) }
  function hangup(id) { _run("hangup:" + id, cb => service.hangup(id, cb)) }
  function swap(id) { _run("swap:" + id, cb => service.swap(main.phone, cb)) }
  function toggleMute() { _run("mute", cb => service.setMuted(!muted, cb)) }
  function fetchSound() { _run("sound", cb => service.setSound("computer", cb)) }
  function type(key) {
    typed = (typed + key).slice(-24)
    service.tones(main.phone, key, function(ok, err) { if (!ok && root && root.keypadOpen) root.error = err.message })
  }

  // ---------------------------------------------------------- keys, only after a click on the popup
  function key(event) {
    if (event.key === Qt.Key_Escape) {
      event.accepted = true
      if (keypadOpen) keypad = false
      else if (talking && open) unfold(false)
      else keysWanted(false)
    } else if (keypadOpen && !event.isAutoRepeat && /^[0-9*#]$/.test(event.text) && accepts()) {
      event.accepted = true
      type(event.text)
    }
  }
}
