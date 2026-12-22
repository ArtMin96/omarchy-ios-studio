.pragma library

// Phone calls in the app window: what is missing before calls come through, and the check of a typed number.
// Pure, tested in tests/qml/tst_calls_app.qml. The listener and its protocol: docs/calls-protocol.md.

var MAX_NUMBER = 40

// The typed number as the listener takes it: {number, problem}. `number` is "" while it can't be dialled, and
// `problem` says why, or is "" when there is nothing to dial yet.
function dialCheck(text) {
  var n = String(text === undefined || text === null ? "" : text).replace(/[\s.\-\u2010-\u2015()\[\]]/g, "")
  if (/[^0-9+*#]/.test(n)) return { number: "", problem: "A number can only have digits, +, * and #." }
  if (n.length > MAX_NUMBER) return { number: "", problem: "That number is too long. The most is " + MAX_NUMBER + " digits." }
  return { number: /[0-9]/.test(n) ? n : "", problem: "" }
}

function phoneName(phone) {
  var n = String((phone && phone.name) || "").trim()
  if (n === "") return "Your iPhone"
  return n.length > 40 ? n.slice(0, 39) + "…" : n
}

// "Alex's iPhone is connected", "" with no phone
function connectedText(phones) {
  var names = (phones || []).map(phoneName)
  if (names.length === 0) return ""
  if (names.length === 1) return names[0] + " is connected"
  if (names.length === 2) return names[0] + " and " + names[1] + " are connected"
  return names.length + " iPhones are connected"
}

// iOS's ⓘ, from the icons in the theme's font: ⓘ itself comes from another font and makes its line higher.
var INFO = String.fromCodePoint(0xF02FD)

// The guided setup, on the Calls page and in Settings › Phone calls: the one step that is next, or what is shown instead.
//   st:   `calls status`, or null before it loaded
//   live: {connected, service, phones, computer, iphone, iphoneName, contacts} from CallService, and `silent` once the
//         listener had time to answer and didn't
//   opts: {later: the user chose Not now}
// null = nothing is known yet. Else {step, id, title, text, label, action, wait, hint}:
//   step    1 Turn on, 2 Connect iPhone, 3 Contacts, 0 all there. The user can call from step 3 on
//   action  one of CallSetupService.run's, `label` its button; both "" without one
//   wait    what it waits for by itself; hint: the usual reason, for when it takes long (`waited`)
// `passing`: between two steps for a moment, so what is shown stays. `aside`: step 3 after Not now, which only Settings
// still shows. `usual`: also happens on every day, not only during the setup.
// `patient`: its button too is only for when it takes long.
var STEPS = ["Turn on", "Connect iPhone", "Contacts"]

function guide(st, live, opts) {
  if (!st) return null
  var pc = live.computer ? "“" + live.computer + "”" : "this computer"
  var missing = _missing(st)
  var blocked = missing.filter(function(r) { return r.id !== "obex" && r.id !== "sync-contacts" && r.id !== "bluetooth" })[0]
  if (blocked) return _step(1, blocked)
  var bluetooth = missing.filter(function(r) { return r.id === "bluetooth" })[0]
  if (bluetooth && bluetooth.action === "" && !live.connected) return _step(1, bluetooth)
  if (!st.enabled) {
    return _step(1, { id: "off", title: "Your iPhone's calls on this computer", text: "Answer and make calls here, without picking up the iPhone.",
                      label: "Turn on phone calls", action: "enable" })
  }

  if (!live.connected) {
    if (bluetooth && live.silent) return _step(2, _bluetoothOff())
    if (!live.silent) return { step: 0, id: "starting", passing: true }
    return _step(1, { id: "listener", title: "The calls service isn't running", text: "It watches for calls in the background. Without it, nothing shows here.",
                      label: "Start it again", action: "restart" })
  }
  if (live.service === "no-bluetooth") return _step(2, bluetooth && bluetooth.action === "" ? bluetooth : _bluetoothOff())
  if (live.service === "no-telephony") {
    return _step(1, { id: "telephony", title: "This computer's sound service isn't ready for calls", text: "Restarting it usually helps. Sound stops for a few seconds.",
                      label: "Restart sound", action: "audio" })
  }
  if ((live.phones || []).length === 0) {
    var who = live.iphoneName ? phoneName({ name: live.iphoneName }) : "Your iPhone"
    if (live.iphone === "paired") {
      return _step(2, { id: "paired", title: who + " isn't connected", text: "Keep it near this computer, with Bluetooth on.",
                        label: "Connect", action: "connect", wait: "Waiting for your iPhone…",
                        hint: "You can also connect from the iPhone: tap " + pc + " in Settings › Bluetooth." })
    }
    if (live.iphone === "connected") {
      return _step(2, { id: "connected", title: "Connecting " + (live.iphoneName ? who : "your iPhone"), text: "This takes a few seconds.",
                        label: "Try again", action: "connect", patient: true, wait: "Waiting for your iPhone…",
                        hint: "If that doesn't help, turn Bluetooth off and on again on the iPhone." })
    }
    return _step(2, { id: "pair", title: "Connect your iPhone",
                      text: "On your iPhone, open Settings › Bluetooth and stay there.\nOpen Bluetooth here, pick your iPhone and confirm the code on both.",
                      label: "Open Bluetooth", action: "bluetooth-panel", wait: "Waiting for your iPhone…",
                      hint: "Not in the list? Your iPhone can only be found while its screen is on and shows Settings › Bluetooth." })
  }

  if (live.contacts === "ready") return { step: 0, id: "ready" }
  if (live.contacts === "" && st.contacts === true) return { step: 0, id: "starting", passing: true }
  if (live.contacts === "loading") {
    return Object.assign(_step(3, { id: "loading", title: "Reading your contacts and recent calls", text: "", wait: "Waiting for your iPhone…",
                                    hint: "A long list can take a few minutes." }), { usual: true })
  }
  var password = asksPassword(st)
  var three
  if (live.contacts === "not-allowed") {
    three = { id: "sync-contacts", title: "Share your contacts from the iPhone",
              text: "Your iPhone hasn't sent any yet. On it, open Settings › Bluetooth, tap " + INFO + " next to " + pc + " and turn on Sync Contacts.", wait: "Waiting for your iPhone…",
              hint: "Is the switch missing? Leave that page on the iPhone and open it again: it can take a few minutes to appear." }
  } else if (live.contacts === "unavailable" && password) {
    three = { id: "obex", title: "One part of Bluetooth is missing", text: "It reads your contacts. iOS Studio installs it and asks for your password once.",
              label: "Install", action: "contacts-install" }
  } else if (live.contacts === "unavailable") {
    three = { id: "contacts-failed", title: "Couldn't read your iPhone's contacts", text: "Calls work without them.", label: "Try again", action: "contacts-on" }
  } else {
    three = { id: "contacts-off", title: "See your contacts and recent calls here",
              text: "Call people with one click and see who is calling.\nThey stay in this computer's memory only."
                    + (password ? PASSWORD : ""),
              label: "Show contacts", action: "contacts-on" }
  }
  return Object.assign(_step(3, three), { aside: !!opts && opts.later === true })
}

// Turning the contacts on installs a package first.
var PASSWORD = " One part of Bluetooth is installed for it: you're asked for your password once."
function asksPassword(st) { return !!st && _missing(st).some(function(r) { return r.id === "obex" }) }

// The step as it is shown: the hint and a patient button only once it waited for long.
function waited(step, late) {
  if (!step || late) return step
  return Object.assign({}, step, { hint: "" }, step.patient ? { label: "", action: "" } : {})
}

// The step's last word before the page itself, from the lengths of the two lists.
function arrivedText(contacts, recents) {
  if (contacts <= 0) return recents > 0 ? "Your recent calls are here" : "Your iPhone is ready"
  return (contacts === 1 ? "1 contact" : contacts + " contacts") + (recents > 0 ? " and your recent calls are here" : contacts === 1 ? " is here" : " are here")
}

function _bluetoothOff() {
  return { id: "bluetooth", title: "Bluetooth is off", text: "Your iPhone passes its calls to this computer over it.", label: "Turn on Bluetooth", action: "bluetooth-on" }
}
// The way to a page on the iPhone doesn't break at the end of a line.
function _whole(text) { return String(text || "").replace(/ › /g, "\u00a0›\u00a0") }
function _step(n, s) {
  return { step: n, id: s.id, title: s.title, text: _whole(s.text), label: s.action ? s.label || "" : "", action: s.action || "", wait: s.wait || "", hint: _whole(s.hint), patient: s.patient === true }
}
function _missing(st) {
  return (st.requirements || []).filter(function(r) { return r && r.ok === false }).map(function(r) {
    var fix = r.fix && r.fix.label && r.fix.action ? r.fix : null
    return { id: String(r.id), title: String(r.message || "Something is missing"), text: "", label: fix ? String(fix.label) : "", action: fix ? String(fix.action) : "" }
  })
}
