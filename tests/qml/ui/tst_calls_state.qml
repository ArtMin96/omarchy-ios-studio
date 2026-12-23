import QtQuick
import QtTest
import "../core"

// components/calls/CallState.qml: what the calls popup shows and when its buttons take a press, without a window.
TestCase {
  id: tc
  name: "CallsState"

  Component {
    id: serviceComp
    QtObject {
      property bool connected: true
      property var phones: [{ id: "ag0", name: "P", audio: true }]
      property var calls: []
      property bool muted: false
      property string sound: "computer"
      property var asked: []
      property var cbs: []
      function _ask(what, cb) { asked.push(what); cbs.push(cb) }
      function answer(id, cb) { _ask("answer " + id, cb) }
      function hangup(id, cb) { _ask("hangup " + id, cb) }
      function swap(phone, cb) { _ask("swap " + phone, cb) }
      function tones(phone, t, cb) { _ask("tones " + t, cb) }
      function setMuted(on, cb) { _ask("mute " + on, cb) }
      function setSound(where, cb) { _ask("sound " + where, cb) }
      function hide(ids, cb) { _ask("hide " + ids.join("+"), cb) }
    }
  }
  SignalSpy { id: finished; signalName: "finished" }
  SignalSpy { id: keys; signalName: "keysWanted" }
  property var service: null

  function call(id, state, extra) { return Object.assign({ id: id, phone: "ag0", state: state, number: "+1555", withheld: false, name: "", photo: "", since: Clock.now() / 1000 - 65 }, extra || {}) }
  function make(calls) {
    service = createTemporaryObject(serviceComp, tc, { calls: calls })
    const comp = Qt.createComponent("../components/calls/CallState.qml")
    verify(comp.status === Component.Ready, comp.errorString())
    const s = createTemporaryObject(comp, tc, { service: service })
    finished.target = s
    finished.clear()
    keys.target = s
    keys.clear()
    s.framed = true
    return s
  }
  readonly property var realNow: Date.now
  function later(ms) { Date.passed = (Date.passed || 0) + ms }
  function show(calls) { service.calls = calls; wait(0) }

  function test_answering_makes_it_small_until_opened() {
    const s = make([call("a", "incoming", { since: null })])
    compare(s.form, "ringing")
    compare(s.small, false)
    show([call("a", "active")])
    compare(s.small, true)
    compare(s.time, "1:05")
    s.unfold(true)
    compare(s.small, false)
    show([call("a", "held")])
    compare(s.small, false)                                  // the choice lasts for the call
    show([call("a", "active"), call("b", "waiting")])
    compare(s.form, "ringing")
    compare(s.main.id, "b")
    s.unfold(false)
    show([call("a", "held"), call("b", "active")])
    compare(s.small, false)                                  // two calls: always the card
    show([call("b", "active")])
    compare(s.small, true)                                   // back to what it was
    s.unfold(true)
    show([call("c", "active")])
    compare(s.small, true)                                   // the next call starts small
  }

  function test_states_that_come_together_are_drawn_once() {
    const s = make([call("a", "incoming")])
    let changes = 0
    s.shownChanged.connect(() => changes++)
    service.calls = [call("a", "active")]
    service.calls = [call("a", "held")]
    service.calls = [call("a", "active")]
    compare(changes, 0)
    wait(0)
    compare(changes, 1)
  }

  function test_no_press_in_the_first_400_ms() {
    const s = make([call("a", "incoming")])
    verify(!s.accepts())
    later(420)
    verify(s.accepts())
    show([call("a", "active")])
    verify(!s.accepts())
    later(420)
    verify(s.accepts())
    s.unfold(true)
    verify(!s.accepts())
    later(420)
    s.moving = true
    verify(!s.accepts())
    s.moving = false
    verify(!s.accepts())
    later(420)
    service.connected = false
    verify(!s.accepts())
  }

  function test_a_command_runs_once_until_the_state_shows_it() {
    const s = make([call("a", "incoming")])
    s.answer("a")
    s.answer("a")
    compare(service.asked.join(), "answer a")
    verify(s.isBusy("answer", "a"))
    service.cbs[0](true, null)
    verify(s.isBusy("answer", "a"))                          // the call isn't active yet
    show([call("a", "active")])
    verify(!s.isBusy("answer", "a"))
  }

  function test_a_refused_command_says_why_and_gives_the_button_back() {
    const s = make([call("a", "active")])
    compare(s.small, true)
    s.toggleMute()
    compare(service.asked.join(), "mute true")
    compare(s.muted, false)                                  // only the state says so
    service.cbs[0](false, { code: "mute-failed", message: "No." })
    compare(s.error, "No.")
    compare(s.small, false)
    verify(!s.isBusy("mute"))
    s.touched()
    compare(s.error, "")
    compare(s.small, true)
    s.hangup("a")
    show([call("b", "incoming")])
    service.cbs[1](false, { code: "call-gone", message: "Over." })
    compare(s.error, "")                                     // about a call that is gone
  }

  function test_mute_only_while_the_sound_is_here() {
    const s = make([call("a", "active")])
    verify(s.canMute)
    service.muted = true
    verify(s.muted)
    service.phones = [{ id: "ag0", name: "P", audio: false }]
    verify(!s.canMute)
    verify(!s.muted)
    verify(!s.here)
  }

  // The sound comes a moment after the answer, and goes and comes when it changes over: nothing flickers meanwhile.
  function test_the_sound_on_its_way() {
    const phone = (audio, switching) => { service.phones = [{ id: "ag0", name: "P", audio: audio, switching: switching }] }
    const s = make([call("a", "incoming")])
    const shown = []
    s.hereChanged.connect(() => shown.push(s.here))
    phone(false, true)
    show([call("a", "active")])
    verify(s.here)
    phone(true, false); phone(false, true); phone(true, false)
    verify(s.here)
    phone(false, false)                                      // now it is the iPhone's
    verify(!s.here)
    phone(false, true)
    verify(!s.here)
    phone(true, false)
    verify(s.here)
    compare(shown.filter(x => !x).length, 1)
  }

  function test_swap_and_end_only_where_bluetooth_can() {
    const s = make([call("a", "active")])
    verify(!s.holds)
    show([call("a", "held")])
    verify(s.holds)
    verify(!s.swaps)
    show([call("a", "held"), call("b", "active")])
    verify(s.swaps)
    verify(s.canHangup(s.other))
    show([call("a", "held"), call("b", "incoming")])
    verify(!s.canHangup(s.main))
  }

  function test_after_the_last_call() {
    const s = make([call("a", "active")])
    s.endedFor = 600000                                      // not while the test looks at what is shown
    show([])
    compare(s.form, "ended")
    compare(s.main.id, "a")
    compare(s.time, "1:05")
    verify(s.small)
    verify(!s.live)
    show([call("b", "incoming")])                            // another one before it is gone
    compare(s.form, "ringing")
    s.endedFor = 20                                          // a limit that still ran would be over now
    wait(200)
    compare(s.leaving, false)
    show([])
    tryCompare(s, "leaving", true)
  }

  function test_no_call_at_all() {
    make([])
    const s = createTemporaryObject(Qt.createComponent("../components/calls/CallState.qml"), tc, { service: service })
    compare(s.form, "")
    finished.target = s
    s.update()
    compare(finished.count, 1)
  }

  function test_the_listener_goes() {
    const s = make([call("a", "active")])
    s.lostFor = 600000
    service.connected = false
    verify(!s.live)                                          // no button works meanwhile
    compare(s.leaving, false)
    service.connected = true                                 // back in time
    s.lostFor = 20                                           // a limit that still ran would be over now
    wait(200)
    compare(s.leaving, false)
    verify(s.live)
    service.connected = false
    tryCompare(s, "leaving", true)
  }
  function test_the_listener_goes_after_the_last_call() {
    const s = make([call("a", "active")])
    s.lostFor = 20
    s.endedFor = 600000
    show([])
    service.connected = false                                // "Call ended" stays its own time
    wait(200)
    compare(s.leaving, false)
    s.endedFor = 20
    tryCompare(s, "leaving", true)
  }

  // ------------------------------------------------------------ limits that run out
  function test_a_command_the_iphone_ignores_gives_the_button_back() {
    const s = make([call("a", "incoming")])
    s.busyFor = 600000
    s.answer("a")
    service.cbs[0](true, null)                               // taken, and then nothing happens
    verify(s.isBusy("answer", "a"))
    s.busyFor = 20
    tryVerify(() => !s.isBusy("answer", "a"))
    compare(s.error, "")
    later(420)
    s.answer("a")                                            // and it can be pressed again
    compare(service.asked.join(), "answer a,answer a")
  }
  function test_what_failed_is_said_for_a_while() {
    const s = make([call("a", "active")])
    s.errorFor = 600000
    s.hangup("a")
    service.cbs[0](false, { code: "failed", message: "Your iPhone didn't take that." })
    compare(s.error, "Your iPhone didn't take that.")
    compare(s.small, false)                                  // the card, which has room for it
    s.errorFor = 20
    tryCompare(s, "error", "")
    compare(s.small, true)
  }

  // ------------------------------------------------------------ the time
  function test_the_time_runs_by_itself() {
    const s = make([call("a", "active")])
    compare(s.time, "1:05")
    tryCompare(s, "time", "1:06")                            // the popup's own timer: within a second
    show([call("a", "held")])
    compare(s.time, "")                                      // on hold: no time
    show([call("a", "held"), call("b", "active", { since: Clock.now() / 1000 - 9 })])
    compare(s.main.id, "b")
    compare(s.time, "0:09")
    compare(s.otherTime, "")
    tryCompare(s, "time", "0:10")
    show([call("b", "active", { since: Clock.now() / 1000 - 9 }), call("c", "waiting")])
    compare(s.main.id, "c")                                  // the one that rings has the buttons, the other its time
    compare(s.time, "")
    verify(s.otherTime === "0:09" || s.otherTime === "0:10", s.otherTime)
    const before = s.otherTime
    tryVerify(() => s.otherTime !== before)
    show([])
    const last = s.time
    verify(last !== "")                                      // how long the last call was
    later(5000)
    wait(50)
    compare(s.time, last)                                    // and it stands still
  }

  // ------------------------------------------------------------ commands
  function test_mute_stays_busy_when_the_calls_change() {
    const s = make([call("a", "active")])
    s.toggleMute()
    s.hangup("a")
    verify(s.isBusy("mute"))
    verify(s.isBusy("hangup", "a"))
    show([call("a", "active"), call("b", "waiting")])        // another call: the buttons are other ones now
    verify(s.isBusy("mute"))                                 // but the microphone is the same
    verify(!s.isBusy("hangup", "a"))
    service.cbs[0](true, null)
    verify(!s.isBusy("mute"))
  }
  function test_a_key_the_iphone_refuses() {
    const s = make([call("a", "active")])
    s.unfold(true)
    s.keypad = true
    s.type("5")
    service.cbs[0](false, { code: "failed", message: "No tones." })
    compare(s.error, "No tones.")
    s.touched()
    s.type("6")
    s.keypad = false                                         // closed before the answer: nothing to say it about
    service.cbs[1](false, { code: "failed", message: "No tones." })
    compare(s.error, "")
  }
  function test_hiding_it_needs_a_call_that_is_on() {
    const s = make([call("a", "active")])
    service.connected = false
    s.hide()
    compare(service.asked.length, 0)                         // the listener isn't there to be told
    compare(s.leaving, false)
    service.connected = true
    s.hide()
    compare(service.asked.join(), "hide a")
    compare(s.leaving, true)
    s.hide()
    compare(service.asked.length, 1)                         // once
  }

  // ------------------------------------------------------------ the keyboard: wanted after a click, given back with Escape
  function test_who_has_the_keyboard() {
    const s = make([call("a", "active")])
    const escape = () => s.key({ key: Qt.Key_Escape, text: "", isAutoRepeat: false, accepted: false })
    const wanted = () => keys.signalArguments.map(a => a[0]).join()
    s.touched()
    compare(wanted(), "true")
    s.unfold(true)
    s.keypad = true
    escape()                                                 // closes the keypad
    escape()                                                 // then the card
    compare(wanted(), "true")
    escape()                                                 // then the keyboard goes back
    compare(wanted(), "true,false")
    s.touched()
    s.hide()
    compare(wanted(), "true,false,true,false")
  }
  function test_a_key_held_down_counts_once() {
    const s = make([call("a", "active")])
    s.unfold(true)
    s.keypad = true
    later(420)
    const press = repeat => { const e = { key: Qt.Key_7, text: "7", isAutoRepeat: repeat, accepted: false }; s.key(e); return e.accepted }
    verify(press(false))
    verify(!press(true))
    verify(!press(true))
    compare(s.typed, "7")
    s.unfold(false)                                          // the pill has no keypad: the key isn't the popup's
    verify(!press(false))
    compare(service.asked.join(), "tones 7")
  }

  function test_keys() {
    const s = make([call("a", "active")])
    const press = (key, text) => { const e = { key: key, text: text || "", isAutoRepeat: false, accepted: false }; s.key(e); return e.accepted }
    s.unfold(true)
    s.keypad = true
    later(420)
    verify(press(Qt.Key_5, "5"))
    verify(press(Qt.Key_NumberSign, "#"))
    verify(!press(Qt.Key_A, "a"))
    compare(service.asked.join(), "tones 5,tones #")
    compare(s.typed, "5#")
    press(Qt.Key_Escape)
    compare(s.keypadOpen, false)
    verify(!press(Qt.Key_5, "5"))
    press(Qt.Key_Escape)
    compare(s.small, true)
    for (let i = 0; i < 40; i++) s.type("1")
    compare(s.typed.length, 24)
  }

  function test_the_clock_is_set_data() { return [{ tag: "back", by: -3600000 }, { tag: "forward", by: 3600000 }] }
  function test_the_clock_is_set(d) {
    const a = call("a", "active"), s = make([a])
    later(1000)
    try {
      Date.now = () => realNow() + d.by
      verify(s.accepts())
      s.tick()
      compare(s.time, "1:06")
      show([a, call("b", "waiting")])
      verify(!s.accepts())
      later(420)
      verify(s.accepts())
      show([])
      compare(s.form, "ended")
    } finally { Date.now = realNow }
  }
}
