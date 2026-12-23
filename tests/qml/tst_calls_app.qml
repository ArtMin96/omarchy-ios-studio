import QtQuick
import QtTest
import "../../lib/CallSetup.js" as CallSetup

// CallSetup: the check of a typed number, and the steps of the guided setup. Run by
// tests/qml/test_qml_core.py.
TestCase {
  name: "CallSetup"

  function status(over) { return Object.assign({ enabled: true, running: true, sound: "computer", requirements: [] }, over || {}) }
  function live(over) { return Object.assign({ connected: true, silent: false, service: "ready", phones: [{ id: "ag0", name: "Alex's iPhone" }] }, over || {}) }

  function test_number_data() {
    return [
      { tag: "plain", text: "099000000", number: "099000000", problem: false },
      { tag: "separators", text: " +374 (99) 00-00.00 ", number: "+37499000000", problem: false },
      { tag: "pasted dash and space", text: "+1\u00a0415\u00a0555\u20110100", number: "+14155550100", problem: false },
      { tag: "codes", text: "*#06#", number: "*#06#", problem: false },
      { tag: "empty", text: "", number: "", problem: false },
      { tag: "nothing to dial yet", text: "+", number: "", problem: false },
      { tag: "letters", text: "call 12", number: "", problem: true },
      { tag: "link", text: "tel:112", number: "", problem: true },
      { tag: "second line", text: "112\nAT", number: "", problem: true },
      { tag: "pause", text: "112,3", number: "", problem: true },
      { tag: "other digits", text: "\u0661\u0662", number: "", problem: true },
      { tag: "40", text: "1".repeat(40), number: "1".repeat(40), problem: false },
      { tag: "41", text: "1".repeat(41), number: "", problem: true }
    ]
  }
  function test_number(d) {
    const r = CallSetup.dialCheck(d.text)
    compare(r.number, d.number)
    compare(r.problem !== "", d.problem)
  }

  // ------------------------------------------------------------ the guided setup

  readonly property var obex: ({ id: "obex", ok: false, message: "x", fix: { label: "Install", action: "contacts-install" } })
  readonly property var noPhone: ({ phones: [], iphone: "none" })
  function step(st, l, opts) {
    const g = CallSetup.waited(CallSetup.guide(st, l, opts), !!opts && opts.late === true)
    return g ? g.step + " " + g.id + ":" + (g.action || "") + (g.passing ? " passing" : "") + (g.aside ? " aside" : "") : "none"
  }

  function test_guide_data() {
    const off = { connected: false, silent: true, service: "", phones: [], iphone: "none", contacts: "" }
    return [
      { tag: "not loaded", st: null, live: live(), want: "none" },
      { tag: "off", st: status({ enabled: false, running: false }), live: off, want: "1 off:enable" },
      { tag: "just turned on", st: status(), live: Object.assign({}, off, { silent: false }), want: "0 starting: passing" },
      { tag: "stopped", st: status({ running: false }), live: off, want: "1 listener:restart" },
      { tag: "answers, older status", st: status({ running: false }), live: live({ contacts: "ready" }), want: "0 ready:" },
      { tag: "bluetooth off", st: status(), live: live(Object.assign({ service: "no-bluetooth" }, noPhone)), want: "2 bluetooth:bluetooth-on" },
      { tag: "no telephony", st: status(), live: live(Object.assign({ service: "no-telephony" }, noPhone)), want: "1 telephony:audio" },
      { tag: "no iPhone", st: status(), live: live(noPhone), want: "2 pair:bluetooth-panel" },
      { tag: "a listener without the field", st: status(), live: live({ phones: [], iphone: undefined }), want: "2 pair:bluetooth-panel" },
      { tag: "paired", st: status(), live: live({ phones: [], iphone: "paired" }), want: "2 paired:connect" },
      { tag: "connected", st: status(), live: live({ phones: [], iphone: "connected" }), want: "2 connected:" },
      { tag: "connected, stays", st: status(), live: live({ phones: [], iphone: "connected" }), opts: { late: true }, want: "2 connected:connect" },
      { tag: "contacts off", st: status(), live: live({ contacts: "off" }), want: "3 contacts-off:contacts-on" },
      { tag: "contacts off, not read yet", st: status(), live: live({ contacts: "" }), want: "3 contacts-off:contacts-on" },
      { tag: "contacts on, not said yet", st: status({ contacts: true }), live: live({ contacts: "" }), want: "0 starting: passing" },
      { tag: "loading", st: status({ contacts: true }), live: live({ contacts: "loading" }), want: "3 loading:" },
      { tag: "not allowed", st: status({ contacts: true }), live: live({ contacts: "not-allowed" }), want: "3 sync-contacts:" },
      { tag: "not allowed, not now", st: status({ contacts: true }), live: live({ contacts: "not-allowed" }), opts: { later: true }, want: "3 sync-contacts: aside" },
      { tag: "off, not now", st: status(), live: live({ contacts: "off" }), opts: { later: true }, want: "3 contacts-off:contacts-on aside" },
      { tag: "not now doesn't hide step 2", st: status(), live: live(noPhone), opts: { later: true }, want: "2 pair:bluetooth-panel" },
      { tag: "package missing", st: status({ contacts: true, requirements: [obex] }), live: live({ contacts: "unavailable" }), want: "3 obex:contacts-install" },
      { tag: "failed", st: status({ contacts: true }), live: live({ contacts: "unavailable" }), want: "3 contacts-failed:contacts-on" },
      { tag: "ready", st: status({ contacts: true }), live: live({ contacts: "ready" }), want: "0 ready:" },
      { tag: "ready, older status", st: status({ requirements: [obex] }), live: live({ contacts: "ready" }), want: "0 ready:" }
    ]
  }
  function test_guide(d) { compare(step(d.st, d.live, d.opts), d.want) }

  function test_requirements() {
    const old = { id: "pipewire", ok: false, message: "PipeWire can't pass on calls yet.", fix: { label: "Update Omarchy", action: "update" } }
    const none = { id: "bluetooth", ok: false, message: "This computer has no Bluetooth.", fix: null }
    const sleeping = { id: "bluetooth", ok: false, message: "Bluetooth is off.", fix: { label: "Turn on", action: "bluetooth-on" } }
    const fine = { id: "pygobject", ok: true, message: "", fix: null }
    const down = live({ connected: false, contacts: "" })
    // what can't work is said before anything is turned on, what one button fixes in its own step
    compare(step(status({ enabled: false, requirements: [fine, old] }), down), "1 pipewire:update")
    compare(step(status({ enabled: false, requirements: [none] }), down), "1 bluetooth:recheck")
    compare(step(status({ enabled: false, requirements: [sleeping] }), down), "1 off:enable")
    compare(step(status({ requirements: [none] }), live(Object.assign({ service: "no-bluetooth" }, noPhone))), "2 bluetooth:recheck")
    const g = CallSetup.guide(status({ requirements: [old] }), live())
    compare(g.title, "PipeWire can't pass on calls yet.")
    compare(g.label, "Update Omarchy")
    compare(CallSetup.guide(status({ requirements: [none] }), down).label, "Check again")       // nothing else tells when it is there
  }

  // The password is announced only when there will be one.
  function test_password() {
    const text = r => CallSetup.guide(status({ requirements: r }), live({ contacts: "off" })).text
    verify(text([obex]).includes("password"))
    verify(!text([]).includes("password"))
  }

  // Every step names what to do; the text uses the names the iPhone shows, and none when there is none.
  function test_the_words() {
    for (const c of test_guide_data()) for (const late of [false, true]) {
      const g = CallSetup.waited(CallSetup.guide(c.st, c.live), late)
      if (!g || g.step === 0) continue
      verify(g.title !== "", c.tag)
      compare(g.label !== "", g.action !== "", c.tag)
      compare(g.hint !== "", late && g.wait !== "", c.tag)
      verify(!/undefined|null|“”/.test(g.title + g.text + g.hint), c.tag)
    }
    const g = (over) => CallSetup.guide(status({ contacts: true }), live(Object.assign({ contacts: "not-allowed" }, over)))
    verify(g({ computer: "omarchy" }).text.includes("next to “omarchy”"))
    verify(g({}).text.includes("next to this computer"))
    verify(!g({}).text.includes("off"))                         // the likely reason, not a fact
    compare(CallSetup.guide(status(), live({ phones: [], iphone: "paired", iphoneName: "Alex's iPhone" })).title, "Alex's iPhone isn't connected")
    compare(CallSetup.guide(status(), live({ phones: [], iphone: "paired" })).title, "Your iPhone isn't connected")
    // nobody can find this computer on the iPhone before it is paired
    const pair = CallSetup.guide(status(), live(Object.assign({ computer: "omarchy" }, noPhone)))
    verify(!(pair.text + pair.hint).includes("omarchy"))
  }

  function test_arrivedText() {
    compare(CallSetup.arrivedText(77, 281), "77 contacts and your recent calls are here")
    compare(CallSetup.arrivedText(1, 3), "1 contact and your recent calls are here")
    compare(CallSetup.arrivedText(1, 0), "1 contact is here")
    compare(CallSetup.arrivedText(5, 0), "5 contacts are here")
    compare(CallSetup.arrivedText(0, 3), "Your recent calls are here")
  }

  function test_connectedText() {
    compare(CallSetup.connectedText([]), "")
    compare(CallSetup.connectedText([{ name: "Alex's iPhone" }]), "Alex's iPhone is connected")
    compare(CallSetup.connectedText([{ name: "A" }, { name: "" }]), "A and Your iPhone are connected")
    verify(CallSetup.connectedText([{ name: "x".repeat(200) }]).length < 60)
  }
}
