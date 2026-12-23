import QtQuick
import QtTest
import "../../lib/CallSetup.js" as CallSetup

// The steps of the guided setup that have a way on of their own: an iPhone that doesn't come, what this computer lacks,
// a listener that stopped asking. The other steps are in tst_calls_app.qml. Run by tests/qml/test_qml_core.py.
TestCase {
  name: "CallSetupSteps"

  function status(over) { return Object.assign({ enabled: true, running: true, sound: "computer", requirements: [] }, over || {}) }
  function live(over) { return Object.assign({ connected: true, silent: false, service: "ready", computer: "omarchy", phones: [], iphone: "none", iphoneName: "" }, over || {}) }
  function shown(st, l, how) { return CallSetup.shown(CallSetup.guide(st, l), how || {}) }
  function brief(g) { return g.step + " " + g.id + ":" + g.action + "|" + g.other + (g.wait !== "" ? " waits" : "") + (g.hint !== "" ? " hint" : "") }

  readonly property var old: ({ id: "pipewire", ok: false, message: "This computer's PipeWire can't pass on phone calls yet.", fix: { label: "Update Omarchy", action: "update" } })
  readonly property var noAdapter: ({ id: "bluetooth", ok: false, message: "This computer has no Bluetooth, or its adapter isn't working.", fix: null })
  readonly property var off: ({ id: "bluetooth", ok: false, message: "Bluetooth is off.", fix: { label: "Turn on Bluetooth", action: "bluetooth-on" } })
  readonly property var down: live({ connected: false, silent: true })
  readonly property var sharing: live({ phones: [{ id: "ag0", name: "Alex's iPhone" }], iphone: "ready", contacts: "not-allowed" })

  function test_steps_data() {
    const alex = { iphoneName: "Alex's iPhone" }
    return [
      // ---- an iPhone that doesn't come
      { tag: "paired: Connect, and the panel for another one", st: status(), live: live(Object.assign({ iphone: "paired" }, alex)), want: "2 paired:connect|bluetooth-panel waits" },
      { tag: "paired, long", st: status(), live: live(Object.assign({ iphone: "paired" }, alex)), how: { late: true }, want: "2 paired:connect|bluetooth-panel waits hint" },
      { tag: "connecting for calls", st: status(), live: live(Object.assign({ iphone: "connected", connecting: true }, alex)), want: "2 connected:| waits" },
      { tag: "connecting, long", st: status(), live: live(Object.assign({ iphone: "connected", connecting: true }, alex)), how: { late: true }, want: "2 connected:connect| waits hint" },
      { tag: "a listener that doesn't say", st: status(), live: live(Object.assign({ iphone: "connected" }, alex)), want: "2 connected:| waits" },
      { tag: "not for calls: the button at once", st: status(), live: live(Object.assign({ iphone: "connected", connecting: false }, alex)), want: "2 not-for-calls:connect| waits" },
      { tag: "not for calls, long", st: status(), live: live(Object.assign({ iphone: "connected", connecting: false }, alex)), how: { late: true }, want: "2 not-for-calls:connect| waits hint" },
      { tag: "the field is about a connected iPhone only", st: status(), live: live(Object.assign({ iphone: "paired", connecting: false }, alex)), want: "2 paired:connect|bluetooth-panel waits" },
      { tag: "no iPhone", st: status(), live: live({ connecting: false }), want: "2 pair:bluetooth-panel| waits" },
      // ---- what this computer lacks
      { tag: "no adapter", st: status({ enabled: false, requirements: [noAdapter] }), live: down, want: "1 bluetooth:recheck|" },
      { tag: "no adapter, the listener runs", st: status({ requirements: [noAdapter] }), live: live({ service: "no-bluetooth" }), want: "2 bluetooth:recheck|" },
      { tag: "Bluetooth is off", st: status({ requirements: [off] }), live: live({ service: "no-bluetooth" }), want: "2 bluetooth:bluetooth-on|" },
      { tag: "PipeWire too old", st: status({ enabled: false, requirements: [old] }), live: down, want: "1 pipewire:update|" },
      { tag: "the update was started", st: status({ enabled: false, requirements: [old] }), live: down, how: { tried: "update" }, want: "1 pipewire:recheck| hint" },
      { tag: "another fix was", st: status({ enabled: false, requirements: [old] }), live: down, how: { tried: "audio" }, want: "1 pipewire:update|" },
      { tag: "sound not ready", st: status(), live: live({ service: "no-telephony" }), want: "1 telephony:audio|" },
      { tag: "sound restarted", st: status(), live: live({ service: "no-telephony" }), how: { tried: "audio" }, want: "1 telephony:audio|sound-help hint" },
      // ---- the listener stopped asking
      { tag: "sharing: it asks", st: status({ contacts: true }), live: sharing, want: "3 sync-contacts:| waits" },
      { tag: "sharing, long", st: status({ contacts: true }), live: sharing, how: { late: true }, want: "3 sync-contacts:| waits hint" },
      { tag: "sharing: it stopped", st: status({ contacts: true }), live: sharing, how: { watchOver: true }, want: "3 sync-contacts:contacts-watch| hint" },
      { tag: "stopped is about that step only", st: status(), live: live({ iphone: "paired" }), how: { watchOver: true }, want: "2 paired:connect|bluetooth-panel waits" }
    ]
  }
  function test_steps(d) { compare(brief(shown(d.st, d.live, d.how)), d.want) }

  // Every step says what it is and names its buttons; nothing claims to wait when nothing does.
  function test_the_words() {
    for (const d of test_steps_data()) {
      const g = shown(d.st, d.live, d.how)
      verify(g.title !== "", d.tag)
      compare(g.label !== "", g.action !== "", d.tag)
      compare(g.otherLabel !== "", g.other !== "", d.tag)
      verify(g.other === "" || g.action !== "", d.tag)             // the second button is beside a first
      verify(!/undefined|null|“”/.test(g.title + g.text + g.hint + g.label + g.otherLabel + g.wait), d.tag)
    }
  }

  function test_what_they_say() {
    const paired = shown(status(), live({ iphone: "paired", iphoneName: "Alex's iPhone" }))
    compare(paired.label + "," + paired.otherLabel, "Connect,Open Bluetooth")
    verify(paired.text.includes("Another iPhone, or this one never connects? Open Bluetooth and pair it again."))

    const not = l => shown(status(), live(Object.assign({ iphone: "connected", connecting: false }, l)))
    // "not for calls" stays on one line: the title is two lines in the guide, and the second isn't "calls" alone
    compare(not({ iphoneName: "Alex's iPhone" }).title, "Alex's iPhone is connected, but not\u00a0for\u00a0calls")
    compare(not({}).title, "Your iPhone is connected, but not\u00a0for\u00a0calls")
    compare(not({}).text, "On the iPhone, open Settings\u00a0›\u00a0Bluetooth.\nTap “omarchy” to disconnect, and tap it again.")
    verify(not({ computer: "" }).text.includes("Tap this computer's name to disconnect"))
    compare(not({}).label, "Try again")

    const none = shown(status({ enabled: false, requirements: [noAdapter] }), down)
    compare(none.title, "This computer has no Bluetooth, or its adapter isn't working.")
    compare(none.label, "Check again")
    const updating = shown(status({ enabled: false, requirements: [old] }), down, { tried: "update" })
    compare(updating.label, "Check again")
    compare(updating.hint, "Choose Omarchy in the menu that opened, and check again when the update is done.")

    const sound = shown(status(), live({ service: "no-telephony" }), { tried: "audio" })
    compare(sound.label + "," + sound.otherLabel, "Restart sound,Troubleshooting")
    compare(sound.hint, "Still not ready after a restart? Your own WirePlumber settings may turn off hands-free.")

    const over = shown(status({ contacts: true }), sharing, { watchOver: true })
    compare(over.label, "Check again")
    compare(over.wait, "")
    verify(over.text.includes("turn on Sync Contacts"))
  }

  // What this computer lacks is read again when the user comes back to the window; nothing else is.
  function test_what_is_checked_again() {
    const check = (st, l) => CallSetup.guide(st, l).check
    compare(check(status({ enabled: false, requirements: [old] }), down), true)
    compare(check(status({ enabled: false, requirements: [noAdapter] }), down), true)
    compare(check(status({ requirements: [noAdapter] }), live({ service: "no-bluetooth" })), true)
    compare(check(status({ requirements: [off] }), live({ service: "no-bluetooth" })), false)       // the listener sees that itself
    compare(check(status({ enabled: false }), down), false)
    compare(check(status(), live({ iphone: "paired" })), false)
  }

  // Not now is kept through what happened at the step, and nothing is shown before anything is known.
  function test_shown_keeps_the_rest() {
    const aside = CallSetup.shown(CallSetup.guide(status({ contacts: true }), sharing, { later: true }), { watchOver: true })
    compare(aside.aside, true)
    compare(aside.action, "contacts-watch")
    compare(CallSetup.shown(null, { late: true }), null)
    const passing = CallSetup.shown(CallSetup.guide(status(), live({ connected: false })), {})
    compare(passing.passing, true)
  }

  function test_watchSeconds_data() {
    return [
      { tag: "said", reply: { id: 3, ok: true, seconds: 600 }, want: 600 },
      { tag: "a part of one", reply: { seconds: 0.5 }, want: 0.5 },
      { tag: "an older listener", reply: { id: 3, ok: true }, want: 0 },
      { tag: "no answer", reply: null, want: 0 },
      { tag: "none", reply: { seconds: 0 }, want: 0 },
      { tag: "negative", reply: { seconds: -5 }, want: 0 },
      { tag: "text", reply: { seconds: "600" }, want: 0 },
      { tag: "not a number", reply: { seconds: NaN }, want: 0 },
      { tag: "for ever", reply: { seconds: Infinity }, want: 0 },
      { tag: "longer than a day", reply: { seconds: 1e9 }, want: 86400 }
    ]
  }
  function test_watchSeconds(d) { compare(CallSetup.watchSeconds(d.reply), d.want) }
}
