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
    }
  }
  SignalSpy { id: finished; signalName: "finished" }
  property var service: null

  function call(id, state, extra) { return Object.assign({ id: id, phone: "ag0", state: state, number: "+1555", withheld: false, name: "", photo: "", since: Clock.now() / 1000 - 65 }, extra || {}) }
  function make(calls) {
    service = createTemporaryObject(serviceComp, tc, { calls: calls })
    const comp = Qt.createComponent("../components/calls/CallState.qml")
    verify(comp.status === Component.Ready, comp.errorString())
    const s = createTemporaryObject(comp, tc, { service: service })
    finished.target = s
    finished.clear()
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
    show([])
    compare(s.form, "ended")
    compare(s.main.id, "a")
    compare(s.time, "1:05")
    verify(s.small)
    verify(!s.live)
    show([call("b", "incoming")])                            // another one before it is gone
    compare(s.form, "ringing")
    wait(1600)
    compare(s.leaving, false)
    show([])
    tryCompare(s, "leaving", true, 2000)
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
    service.connected = false
    wait(300)
    service.connected = true
    wait(1500)
    compare(s.leaving, false)
    service.connected = false
    tryCompare(s, "leaving", true, 2000)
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
