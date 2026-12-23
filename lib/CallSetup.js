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
//   live: {connected, service, phones, computer, iphone, iphoneName, connecting, contacts} from CallService, and `silent`
//         once the listener had time to answer and didn't
//   opts: {later: the user chose Not now}
// null = nothing is known yet. Else {step, id, title, text, label, action, otherLabel, other, wait, hint}:
//   step    1 Turn on, 2 Connect iPhone, 3 Contacts, 0 all there. The user can call from step 3 on
//   action  one of CallSetupService.run's, `label` its button; both "" without one
//   other   a second, quieter one beside it, `otherLabel` its button
//   wait    what it waits for by itself; hint: the usual reason. A step that waits says it only when that takes long
// What is shown is `shown(step, how)`: the step as it is after what happened at it.
// `passing`: between two steps for a moment, so what is shown stays. `aside`: step 3 after Not now, which only Settings
// still shows. `usual`: also happens on every day, not only during the setup.
// `patient`: its button too is only for when it takes long. `check`: something this computer lacks, which nothing
// reports when it is there: read again when the user comes back to the window.
var STEPS = ["Turn on", "Connect iPhone", "Contacts"]

function guide(st, live, opts) {
  if (!st) return null
  var pc = live.computer ? "“" + live.computer + "”" : "this computer"
  var missing = _missing(st)
  var blocked = missing.filter(function(r) { return r.id !== "obex" && r.id !== "sync-contacts" && r.id !== "bluetooth" })[0]
  if (blocked) return _step(1, _required(blocked))
  var bluetooth = missing.filter(function(r) { return r.id === "bluetooth" })[0]
  if (bluetooth && bluetooth.action === "" && !live.connected) return _step(1, _required(bluetooth))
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
  if (live.service === "no-bluetooth") return _step(2, bluetooth && bluetooth.action === "" ? _required(bluetooth) : _bluetoothOff())
  if (live.service === "no-telephony") {
    return _step(1, { id: "telephony", title: "This computer's sound service isn't ready for calls", text: "Restarting it usually helps. Sound stops for a few seconds.",
                      label: "Restart sound", action: "audio" })
  }
  if ((live.phones || []).length === 0) {
    var who = live.iphoneName ? phoneName({ name: live.iphoneName }) : "Your iPhone"
    if (live.iphone === "paired") {
      // "Connect" can't reach an iPhone that has forgotten this computer, or one that was never paired: the panel can.
      return _step(2, { id: "paired", title: who + " isn't connected",
                        text: "Keep it near this computer, with Bluetooth on.\nAnother iPhone, or this one never connects? Open Bluetooth and pair it again.",
                        label: "Connect", action: "connect", otherLabel: "Open Bluetooth", other: "bluetooth-panel", wait: "Waiting for your iPhone…",
                        hint: "You can also connect from the iPhone: tap " + pc + " in Settings › Bluetooth." })
    }
    // The listener connects it for calls by itself and says when that is over (`connecting` false). One that doesn't say
    // is waited for by the clock.
    if (live.iphone === "connected" && live.connecting === false) {
      // The title takes two lines in the guide: "not for calls" stays together, so the second isn't one word.
      return _step(2, { id: "not-for-calls", title: who + " is connected, but not\u00a0for\u00a0calls",
                        text: "On the iPhone, open Settings › Bluetooth.\nTap " + (live.computer ? pc : "this computer's name") + " to disconnect, and tap it again.",
                        label: "Try again", action: "connect", wait: "Waiting for your iPhone…",
                        hint: "If that doesn't help, turn Bluetooth off and on again on the iPhone." })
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

// How long the listener goes on asking the iPhone, from its answer to `contacts-watch`: seconds, 0 when it doesn't say.
function watchSeconds(reply) {
  var s = reply ? reply.seconds : 0
  return typeof s === "number" && isFinite(s) && s > 0 ? Math.min(s, 86400) : 0
}

// The step as it is shown, after what happened at it. how: {late, tried, watchOver} from CallSetupService:
//   watchOver  the listener stopped asking the iPhone for its contacts (`contacts-watch` has a limit): nothing waits
//              any more, and the button asks again
//   tried      the fix that ran for this step. A restart of the sound service can't change a setting that turns calls
//              off, so the step then leads to what can. An update runs in another window and takes its time, so the
//              step then asks whether it is there
//   late       it waited for long (`waited`)
function shown(step, how) {
  if (!step) return step
  var s = step
  if (s.id === "sync-contacts" && how.watchOver === true) {
    s = Object.assign({}, s, { wait: "", label: "Check again", action: "contacts-watch" })
  } else if (s.id === "telephony" && how.tried === "audio") {
    s = Object.assign({}, s, { otherLabel: "Troubleshooting", other: "sound-help",
                               hint: "Still not ready after a restart? Your own WirePlumber settings may turn off hands-free." })
  } else if (s.check && s.action === "update" && how.tried === "update") {
    s = Object.assign({}, s, { label: "Check again", action: "recheck", hint: "Choose Omarchy in the menu that opened, and check again when the update is done." })
  }
  return waited(s, how.late === true)
}

// While a step waits, the hint and a patient button come only once that took long.
function waited(step, late) {
  if (!step || late || step.wait === "") return step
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
  return { step: n, id: s.id, title: s.title, text: _whole(s.text), label: s.action ? s.label || "" : "", action: s.action || "",
           otherLabel: s.other ? s.otherLabel || "" : "", other: s.other || "", wait: s.wait || "", hint: _whole(s.hint),
           patient: s.patient === true, check: s.check === true }
}
// Something this computer lacks. Nothing reports when it is there, so the step asks: when the user comes back to the
// window (`check`), and with its button when there is nothing else to press.
function _required(r) {
  return Object.assign({}, r, { check: true }, r.action === "" ? { label: "Check again", action: "recheck" } : {})
}
function _missing(st) {
  return (st.requirements || []).filter(function(r) { return r && r.ok === false }).map(function(r) {
    var fix = r.fix && r.fix.label && r.fix.action ? r.fix : null
    return { id: String(r.id), title: String(r.message || "Something is missing"), text: "", label: fix ? String(fix.label) : "", action: fix ? String(fix.action) : "" }
  })
}
