import QtQuick
import Quickshell.Io
import "../core"
import "../lib/CallSetup.js" as CallSetup

// Phone calls as Settings and the Calls page see them: is the feature on, what is missing, and the one-click fixes.
// `guide` is the step to show, for both.
// The calls themselves come from app.calls (CallService, the listener's socket), which connects only while `wanted`:
// the feature is on and a page that shows calls is on screen.
Item {
  id: root
  required property var app
  visible: false

  readonly property var info: status_.data                 // `calls status`, null until it loaded
  readonly property var error: status_.error
  readonly property bool enabled_: !!info && info.enabled === true
  property bool pageShown: false                           // the Calls page is on screen
  readonly property bool shown: app.page === "settings" || pageShown
  readonly property bool wanted: enabled_ && shown
  property bool sectionShown: false                        // Settings › Phone calls is on screen
  property string busy: ""                                 // "switch" | "contacts" | a fix's action while it runs
  property bool connecting: false                          // `connect` runs, up to 35 s; it holds nothing else up

  readonly property var svc: app.calls
  property bool silent: false                              // the listener had time to answer and didn't
  readonly property bool ready: enabled_ && svc.connected && svc.phones.length > 0
  readonly property string connectedText: ready ? CallSetup.connectedText(svc.phones) : ""
  readonly property bool contactsOn: !!info && info.contacts === true

  // ---------------------------------------------------------------- the guided setup (CallSetup.guide)
  // `guide` is the step on screen, null when there is none: everything is there, or nobody knows yet. Step 4 is the word
  // that the lists arrived, until finish(). A step stays while the next one isn't known (`passing`), with its button busy.
  // `current` is the same without regard to Not now: Settings goes on saying what its switch waits for.
  readonly property var current: CallSetup.waited(_at, late)
  property var _at: null
  readonly property var guide: current && !current.aside ? current : null
  readonly property var now: CallSetup.guide(info, { connected: svc.connected, silent: silent, service: svc.serviceState, phones: svc.phones,
    computer: svc.computer, iphone: svc.iphone, iphoneName: svc.iphoneName, contacts: svc.contacts }, { later: later })
  readonly property bool passing: !!now && now.passing === true
  readonly property bool aside: !!current && current.aside === true              // no contacts, and the user knows
  readonly property bool later: app.setting("callsContactsLater", false) === true
  readonly property bool acting: passing || (!!current && current.action !== "" && (current.action === "connect" ? connecting : busy !== ""))
  property bool late: false
  readonly property string _waitsAt: shown && _at && _at.wait !== "" ? _at.id : ""
  on_WaitsAtChanged: { late = false; if (_waitsAt !== "") slow.restart(); else slow.stop() }
  Timer { id: slow; interval: 30000; onTriggered: root.late = true }             // then it says what the reason usually is
  onNowChanged: {
    if (!now || now.passing) return
    if (now.id === "ready" && later && contactsOn) Qt.callLater(resume)      // if it breaks again, that is a step again
    if (now.usual && (!guide || guide.step < 3)) _at = null      // read again as on every day, no step
    else if (now.step > 0) _at = now
    else _at = now.id === "ready" && guide && guide.step >= 3 ? { step: 4, id: "arrived", title: "", text: "", label: "", action: "", wait: "", hint: "" } : null
  }
  function finish() { if (guide && guide.step === 4) _at = null }
  function notNow() { app.setSetting("callsContactsLater", true) }
  function resume() { app.setSetting("callsContactsLater", false) }

  // The listener asks the iPhone every few seconds, but only while somebody looks at that step.
  readonly property bool watching: !!current && current.id === "sync-contacts" && svc.connected && (sectionShown || (pageShown && !aside))
  onWatchingChanged: svc.watchContacts(watching)

  Resource {
    id: status_
    ttl: 15000
    fetch: root.app.cli.fetcher(["calls", "status"], "", { timeout: 20000 })
  }
  function load(force) { status_.load(force === true) }
  onShownChanged: if (shown) load()
  onWantedChanged: if (!wanted) silent = false

  Timer {                                                  // the limit for a listener that never answers
    interval: 5000
    running: root.wanted && !root.svc.connected && root.busy === ""
    onTriggered: { root.silent = true; root.load(true) }
  }
  Connections {
    target: root.svc
    function onConnectedChanged() { if (root.svc.connected) root.silent = false }
  }

  function setEnabled(on) {
    if (root.busy !== "") return
    root.busy = "switch"
    root._helper(on ? "enable" : "disable", function() { root.busy = "" })
  }
  // On also installs the package it needs, so it is one click with one password.
  function setContacts(on) {
    if (root.busy !== "") return
    root.busy = "contacts"
    if (on) root.resume()
    root._helper(["contacts", on ? "--on" : "--off"], function(d) {
      root.busy = ""
      if (!on) root.notNow()                               // the page doesn't ask for what was just switched off
      if (on && (d.requirements || []).some(function(r) { return r.id === "obex" && r.ok === false })) root._install()
    })
  }
  function _install() {
    root.busy = "contacts-install"
    installer.start(["calls", "contacts", "--install"])
  }
  function _helper(action, done) {
    root.app.cli.call(["calls"].concat(action), "", function(d) { root.silent = false; status_.set(d); done(d) },
      function(e) { root.busy = ""; root.app.toastError(e); root.load(true) }, { timeout: 40000 })
  }

  // ---------------------------------------------------------------- fixes
  readonly property var _commands: ({
    // Omarchy's own commands: its panel and menu over the shell's IPC, its Bluetooth switch (remembered across
    // restarts) and its sound restart.
    "bluetooth-panel": { argv: ["omarchy-shell", "shell", "summon", "omarchy.bluetooth"],
                         failed: "Couldn't open Omarchy's Bluetooth panel. Try Super + Ctrl + B." },
    "bluetooth-on": { argv: ["omarchy-bluetooth", "on"], failed: "Couldn't turn on Bluetooth. This computer may not have it." },
    "update": { argv: ["omarchy-menu", "summon", "update"], failed: "Couldn't open Omarchy's menu. Choose Update there." },
    "audio": { argv: ["omarchy-restart-audio"], failed: "The sound service didn't restart. Restart the computer to fix it." }
  })
  function run(step) {
    if (step.action === "connect") { root._connect(); return }
    if (root.busy !== "") return
    if (step.action === "enable") { root.setEnabled(true); return }
    if (step.action === "contacts-on") { root.setContacts(true); return }
    if (step.action === "contacts-install") { root._install(); return }
    if (step.action === "restart") {
      root.busy = "restart"
      root._helper("disable", function() { root._helper("enable", function() { root.busy = "" }) })
      return
    }
    const c = root._commands[step.action]
    if (!c) return
    if (root.app.demo !== "" && step.action === "bluetooth-panel") { root.svc.connectPhone(null); return }      // the demo's iPhone pairs itself
    if (root.app.demo !== "") { root.app.toast("Demo mode: nothing is changed on this computer.", "info"); return }
    root.busy = step.action
    fixer.failed = c.failed
    fixer.command = ["timeout", "60"].concat(c.argv)
    fixer.running = true
  }
  function _connect() {
    if (root.connecting) return
    root.connecting = true
    root.svc.connectPhone(function(ok, e) {
      root.connecting = false
      if (!ok && !root.ready) root.app.toastError(e)
    })
  }
  Process {
    id: fixer
    property string failed: ""
    stdout: StdioCollector { id: said }
    onExited: function(code) {
      root.busy = ""
      // The shell's IPC answers "false" when the bar has no Bluetooth button to open the panel from.
      if (code !== 0 || String(said.text).trim() === "false") root.app.toast(failed, "error")
      root.load(true)
    }
  }
  Stream {
    id: installer
    program: [root.app.helperPath]
    onFinished: function(ok, data, error) {
      root.busy = ""
      if (ok) status_.set(data)
      else if (!error || error.code !== "cancelled") { root.app.toastError(error); root.load(true) }
    }
    onExited: if (root.busy === "contacts-install") root.busy = ""
  }
}
