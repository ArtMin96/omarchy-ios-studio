import QtQuick
import QtTest
import "../components/calls"

// The calls popup (components/calls/) with real clicks: whatever happens to the calls between a press and its release,
// a click acts on the call and does the thing it was pressed for, or does nothing. The clock is set forward past the
// popup's 400 ms before every release, so that isn't what holds.
TestCase {
  id: test
  name: "CallsPopup"
  when: windowShown
  visible: true
  width: 400
  height: 500

  Component {
    id: serviceComponent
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
  Component { id: stateComponent; CallState {} }
  Component { id: popupComponent; CallPopup { width: 352; height: 440 } }
  SignalSpy { id: finished; signalName: "finished" }

  property var service
  property var popup
  property var view
  function call(id, state, extra) { return Object.assign({ id: id, phone: "ag0", state: state, number: "+14155550199", withheld: false, name: id, photo: "", since: null }, extra || {}) }
  readonly property var layouts: ({
    "ringing": { calls: [call("a", "incoming")] },
    "dialling": { calls: [call("a", "dialing")] },
    "pill": { calls: [call("a", "active")] },
    "pill, muted": { calls: [call("a", "active")], muted: true },
    "pill, on hold": { calls: [call("a", "held")] },
    "card": { calls: [call("a", "active")], open: true },
    "card, sound on the iPhone": { calls: [call("a", "active")], open: true, away: true },
    "keypad": { calls: [call("a", "active")], open: true, keypad: true },
    "second call": { calls: [call("a", "active"), call("b", "waiting")] },
    "two calls": { calls: [call("a", "active"), call("b", "held")] },
    "two calls, swapped": { calls: [call("a", "held"), call("b", "active")] },
    "another one rings": { calls: [call("c", "incoming")] },
    "another one": { calls: [call("c", "active")] },
    "none": { calls: [] }
  })
  function set(l) {
    service.phones = [{ id: "ag0", name: "P", audio: !l.away }]
    service.muted = l.muted === true
    service.calls = l.calls
    popup.update()
    if (!popup.main || popup.ended) return
    popup.open = l.open === true
    popup.keypad = l.keypad === true
  }
  function open(name) {
    if (view) view.destroy()
    service = createTemporaryObject(serviceComponent, test, { calls: layouts[name].calls })
    popup = createTemporaryObject(stateComponent, test, { service: service })
    finished.target = popup
    finished.clear()
    set(layouts[name])
    view = popupComponent.createObject(test, { popup: popup, focus: true })
    popup.framed = true
    waitForRendering(view)
    Date.passed = (Date.passed || 0) + 1000
    verify(popup.accepts())
  }
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  // Every control that can be pressed now.
  function controls(from) {
    let out = []
    for (const c of (from || view).children) {
      if (!c.visible || c.opacity === 0 || !c.enabled) continue
      if (c.activated !== undefined && c.guard !== undefined && c.containsMouse !== undefined && c.interactive) out.push(c)
      out = out.concat(controls(c))
    }
    return out
  }
  function did() { return service.asked.join() + (popup.open ? " open" : "") + (popup.keypad ? " keypad" : "") }

  function test_every_change_during_every_press_data() {
    const all = []
    for (const from in layouts) for (const to in layouts) if (from !== to && from !== "none") all.push({ tag: from + " -> " + to, from: from, to: to })
    return all
  }
  function test_every_change_during_every_press(d) {
    open(d.from)
    const count = controls().length
    verify(count > 0)
    for (let i = 0; i < count; i++) {
      if (i > 0) open(d.from)
      const c = controls()[i], p = c.mapToItem(view, c.width / 2, c.height / 2)
      const key = popup.layoutKey, meaning = c.meaning
      mousePress(view, p.x, p.y)
      set(layouts[d.to])
      const before = did()
      const same = popup.layoutKey === key && c.meaning === meaning             // a change that isn't about this control
      Date.passed = (Date.passed || 0) + 1000
      mouseRelease(view, p.x, p.y)
      if (!same) compare(did(), before, meaning)
      compare(finished.count, 0)
      Date.passed = (Date.passed || 0) + 1000
    }
  }
  function test_every_button_works_data() { return Object.keys(layouts).filter(n => n !== "none").map(n => ({ tag: n })) }
  function test_every_button_works(d) {
    open(d.tag)
    const n = controls().length
    for (let i = 0; i < n; i++) {
      if (i > 0) open(d.tag)
      const before = did(), c = controls()[i], label = c.label, p = c.mapToItem(view, c.width / 2, c.height / 2)
      mouseClick(view, p.x, p.y)
      verify(did() !== before, label)
    }
  }
  function test_a_name_that_arrives_doesnt_lose_the_click() {
    open("two calls")
    const c = controls().filter(c => c.label.indexOf("End the call with") === 0)[0], p = c.mapToItem(view, c.width / 2, c.height / 2)
    mousePress(view, p.x, p.y)
    set({ calls: [call("a", "active"), call("b", "held", { name: "Boris" })] })
    mouseRelease(view, p.x, p.y)
    compare(did(), "hangup b")
  }

  // ------------------------------------------------------------ the ✕
  function close() {
    const c = controls().filter(c => c.label.indexOf("Hide this") === 0)[0], p = c.mapToItem(view, c.width / 2, c.height / 2)
    mouseClick(view, p.x, p.y)
  }
  function test_closing_names_the_calls_that_were_shown() {
    open("ringing")
    service.calls = [call("a", "incoming"), call("b", "waiting")]              // here, but not drawn yet
    close()
    compare(did(), "hide a")
    tryCompare(popup, "_faded", true)
    compare(finished.count, 0)                                                 // not before the answer
    popup.update()
    compare(popup.main.id, "b")
  }
  function test_closing_ends_after_any_answer_data() {
    return [{ tag: "ok", ok: true }, { tag: "an older listener", ok: false, code: "bad-args" }, { tag: "no answer", ok: false, code: "timeout" },
            { tag: "disconnected", ok: false, code: "disconnected" }]
  }
  function test_closing_ends_after_any_answer(d) {
    open("ringing")
    close()
    compare(popup.leaving, true)
    compare(controls().length, 0)
    if (d.code === "disconnected") service.connected = false
    service.cbs[0](d.ok, d.ok ? null : { code: d.code, message: "" })
    tryCompare(finished, "count", 1)
  }
  function test_a_new_call_before_the_answer() {
    open("ringing")
    close()
    set({ calls: [call("a", "incoming"), call("b", "waiting")] })
    compare(popup.leaving, false)
    compare(popup.main.id, "b")
    compare(popup.other, null)                                                 // the closed one stays closed
    service.cbs[0](true, null)
    wait(0)
    compare(finished.count, 0)
    Date.passed = (Date.passed || 0) + 1000
    waitForRendering(view)
    verify(controls().length >= 3)
    // answered; the hidden one is still there for what Bluetooth can do
    set({ calls: [call("a", "held"), call("b", "active")] })
    compare(popup.form, "active")
    verify(popup.holds)
    // the new one ends: the popup goes, though the hidden one is still on
    set({ calls: [call("a", "held")] })
    compare(popup.ended, true)
    tryCompare(finished, "count", 1, 3000)
  }
  function test_the_hidden_call_ends_first() {
    open("ringing")
    close()
    set({ calls: [] })
    compare(popup.ended, false)                                                // no "Call ended" for a call that was closed
    set({ calls: [call("b", "incoming")] })
    compare(popup.main.id, "b")
    compare(popup.leaving, false)
    service.cbs[0](true, null)
    wait(0)
    compare(finished.count, 0)
  }
}
