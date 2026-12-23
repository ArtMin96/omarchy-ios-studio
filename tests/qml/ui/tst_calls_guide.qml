import QtQuick
import QtTest
import "../components/callspage"
import "../lib/CallSetup.js" as CallSetup

// components/callspage/CallGuide.qml by itself, with the steps of lib/CallSetup.js: the marks, which buttons a step
// has and what each click says, and that nothing is cut off in a narrow window. With the page around it:
// tst_calls_setup.qml.
TestCase {
  id: test
  name: "CallGuide"
  when: windowShown
  width: 700
  height: 760
  visible: true

  Component { id: guideComponent; CallGuide { width: 580 } }
  SignalSpy { id: acted; signalName: "action" }
  SignalSpy { id: othered; signalName: "other" }
  SignalSpy { id: latered; signalName: "later" }

  property var view
  function init() {
    view = createTemporaryObject(guideComponent, test)
    for (const spy of [acted, othered, latered]) { spy.target = view; spy.clear() }
  }
  function show(step, props) {
    view.guide = step
    for (const k in props || {}) view[k] = props[k]
    waitForRendering(view)
  }
  function find(ok, from) {
    const kids = (from || view).children
    for (let i = 0; i < kids.length; i++) {
      if (!kids[i].visible) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function all(ok, from, out) {
    out = out || []
    const kids = (from || view).children
    for (let i = 0; i < kids.length; i++) {
      if (!kids[i].visible) continue
      if (ok(kids[i])) out.push(kids[i])
      all(ok, kids[i], out)
    }
    return out
  }
  function sees(text) { return find(i => typeof i.text === "string" && i.text.includes(text)) !== null }
  function button(text) { return find(i => i.text === text && i.kind !== undefined) }
  function buttons() { return all(i => i.kind !== undefined && i.text !== "").map(b => b.text + (b.kind === "primary" ? "*" : "")).join() }
  function click(text) {
    const b = button(text)
    verify(b, "a button " + text)
    mouseClick(b)
  }

  // ---- the steps, as CallSetup makes them
  function status(over) { return Object.assign({ enabled: true, running: true, sound: "computer", requirements: [] }, over || {}) }
  function live(over) { return Object.assign({ connected: true, silent: false, service: "ready", computer: "omarchy", phones: [], iphone: "none", iphoneName: "" }, over || {}) }
  function step(st, l, how) { return CallSetup.shown(CallSetup.guide(st, l), how || {}) }
  readonly property var phone: ({ phones: [{ id: "ag0", name: "Alex's iPhone" }], iphone: "ready" })
  readonly property var steps: ({
    off: step(status({ enabled: false }), live({ connected: false, silent: true })),
    noAdapter: step(status({ enabled: false, requirements: [{ id: "bluetooth", ok: false, message: "This computer has no Bluetooth, or its adapter isn't working.", fix: null }] }), live({ connected: false, silent: true })),
    sound: step(status(), live({ service: "no-telephony" }), { tried: "audio" }),
    pair: step(status(), live()),
    pairLate: step(status(), live(), { late: true }),
    paired: step(status(), live({ iphone: "paired", iphoneName: "Alex's iPhone" })),
    connecting: step(status(), live({ iphone: "connected", iphoneName: "Alex's iPhone" })),
    notForCalls: step(status(), live({ iphone: "connected", connecting: false, iphoneName: "Alex's iPhone" })),
    contactsOff: step(status(), live(Object.assign({ contacts: "off" }, phone))),
    share: step(status({ contacts: true }), live(Object.assign({ contacts: "not-allowed" }, phone))),
    shareOver: step(status({ contacts: true }), live(Object.assign({ contacts: "not-allowed" }, phone)), { watchOver: true }),
    arrived: { step: 4, id: "arrived", title: "", text: "", label: "", action: "", wait: "", hint: "" }
  })

  function test_nothing_without_a_step() {
    show(null)
    compare(buttons(), "")
    compare(all(i => typeof i.text === "string" && i.text !== "").length, 0)
    compare(find(i => i.running === true && i.lineWidth !== undefined), null)
  }

  // Which of the three is done, which is next.
  function test_the_marks_data() {
    return [
      { tag: "1", step: "off", done: 0, next: "Turn on" },
      { tag: "2", step: "pair", done: 1, next: "Connect iPhone" },
      { tag: "3", step: "contactsOff", done: 2, next: "Contacts" },
      { tag: "all", step: "arrived", done: 3, next: "" }
    ]
  }
  function test_the_marks(d) {
    show(steps[d.step])
    const names = all(i => CallSetup.STEPS.indexOf(i.text) >= 0 && i.strong !== undefined)
    compare(names.map(n => n.text).join(), "Turn on,Connect iPhone,Contacts")
    compare(names.filter(n => n.strong).map(n => n.text).join(), d.next)
    const badges = all(i => i.glyphColor !== undefined)
    compare(badges.length, 3)
    compare(badges.filter(b => b.glyph !== "").length, d.done)               // a check in place of the number
    compare(badges.filter(b => b.text !== "").map(b => b.text).join(), ["1", "2", "3"].slice(d.done).join())
  }

  // The buttons of a step, the first one marked; and whether something turns while it waits.
  function test_the_buttons_data() {
    return [
      { tag: "turn on", step: "off", buttons: "Turn on phone calls*", waits: false },
      { tag: "no adapter", step: "noAdapter", buttons: "Check again*", waits: false },
      { tag: "sound, restarted", step: "sound", buttons: "Restart sound*,Troubleshooting", waits: false },
      { tag: "no iPhone", step: "pair", buttons: "Open Bluetooth*", waits: true },
      { tag: "paired", step: "paired", buttons: "Connect*,Open Bluetooth", waits: true },
      { tag: "connecting", step: "connecting", buttons: "", waits: true },
      { tag: "not for calls", step: "notForCalls", buttons: "Try again*", waits: true },
      { tag: "contacts off", step: "contactsOff", buttons: "Show contacts*,Not now", waits: false },
      { tag: "share", step: "share", buttons: "Not now", waits: true },
      { tag: "share, the listener stopped", step: "shareOver", buttons: "Check again*,Not now", waits: false },
      { tag: "arrived", step: "arrived", buttons: "", waits: false }
    ]
  }
  function test_the_buttons(d) {
    show(steps[d.step])
    compare(buttons(), d.buttons)
    compare(sees("Waiting for your iPhone…"), d.waits)
    compare(find(i => i.running === true && i.lineWidth !== undefined) !== null, d.waits)       // the spinner
  }

  // Each button says one thing, once.
  function test_the_clicks() {
    show(steps.paired)
    click("Open Bluetooth")
    compare([acted.count, othered.count, latered.count].join(), "0,1,0")
    click("Connect")
    compare([acted.count, othered.count, latered.count].join(), "1,1,0")
    show(steps.shareOver)
    click("Not now")
    compare([acted.count, othered.count, latered.count].join(), "1,1,1")
    click("Check again")
    compare([acted.count, othered.count, latered.count].join(), "2,1,1")
  }

  // While the step's own button works, the second one is still for the same step.
  function test_busy() {
    show(steps.paired, { busy: true })
    click("Connect")
    compare(acted.count, 0)
    click("Open Bluetooth")
    compare(othered.count, 1)
  }

  // The hint comes when a step waited for long.
  function test_the_hint() {
    show(steps.pair)
    verify(!sees("Not in the list?"))
    show(steps.pairLate)
    verify(sees("Not in the list?"))
    show(steps.sound)                                             // nothing waits here: it is said at once
    verify(sees("Still not ready after a restart?"))
  }

  // Where Sync Contacts is on the iPhone, with this computer's name on it.
  function test_the_picture() {
    show(steps.share, { computer: "omarchy" })
    verify(sees("Sync Contacts"))
    verify(find(i => i.text === "omarchy"))
    show(steps.share, { computer: "" })
    verify(find(i => i.text === "This computer"))
    show(steps.shareOver, { computer: "omarchy" })                // it still says where
    verify(find(i => i.text === "omarchy"))
    show(steps.contactsOff)
    verify(!find(i => i.text === "omarchy"))
  }

  function test_the_last_word() {
    show(steps.arrived)
    verify(sees("Reading your contacts and recent calls"))
    show(steps.arrived, { arrived: "77 contacts and your recent calls are here" })
    verify(sees("All set"))
    verify(sees("77 contacts and your recent calls are here"))
    verify(!sees("Reading your contacts"))
  }

  // In a narrow window every text wraps inside the column and the buttons stay side by side in it. 420 is less than the
  // page leaves it in a window 560 wide; the picture of Sync Contacts needs 400.
  function test_narrow_data() {
    return Object.keys(steps).filter(k => k !== "arrived").map(k => ({ tag: k, step: k }))
  }
  function test_narrow(d) {
    view.width = 420
    show(steps[d.step], { computer: "omarchy" })
    for (const t of all(i => typeof i.text === "string" && i.text !== "" && i.wrapMode === Text.Wrap)) {
      verify(t.width <= 420, t.text)
      verify(!t.truncated, t.text)
      verify(t.mapToItem(view, 0, 0).x >= 0 && t.mapToItem(view, t.width, 0).x <= 420.5, t.text)
    }
    const row = all(i => i.kind !== undefined && i.text !== "" && i.text !== "Not now")
    for (const b of row) {
      const left = b.mapToItem(view, 0, 0).x, right = b.mapToItem(view, b.width, 0).x
      verify(left >= 0 && right <= 420.5, b.text + " " + left + ".." + right)
    }
    if (row.length === 2) compare(row[0].mapToItem(view, 0, 0).y, row[1].mapToItem(view, 0, 0).y)
  }
}
