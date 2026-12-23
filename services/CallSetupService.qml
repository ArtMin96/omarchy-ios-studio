import QtQuick
import Quickshell.Io
import "../core"
import "../lib/CallSetup.js" as CallSetup

// Phone calls as Settings and the Calls page see them: is the feature on, what is missing, and the one-click fixes.
// `guide` is the step to show, for both.
// The calls themselves come from app.calls (CallService, the listener's socket), which connects only while `wanted`:
// the feature is on and a page that shows calls is on screen, or the Calls page is and nothing is known yet (`early`).
Item {
  id: root
  required property var app
  visible: false

  readonly property var info: status_.data                 // `calls status`, null until it loaded
  readonly property var error: status_.error
  readonly property bool enabled_: !!info && info.enabled === true
  property bool pageShown: false                           // the Calls page is on screen
  property bool sectionShown: false                        // Settings › Phone calls is on screen
  readonly property bool shown: sectionShown || pageShown  // both look at the window too: nothing runs behind a hidden one
  // `calls status` is a process and takes 0.2 to 1 s; the listener's socket is there or not, and answers in a few
  // milliseconds. So the Calls page doesn't make the one wait for the other: while the helper hasn't answered, the socket
  // is tried as well. A helper that can't be run ends the trying, but not a connection that is there.
  readonly property bool early: pageShown && !info && (!error || svc.connected)
  readonly property bool wanted: (enabled_ && shown) || early
  // The listener alone says that everything is there, before the helper has said anything: calls are on (it runs only
  // then), an iPhone is connected for calls and its lists are read. The page shows them at once. Everything else has its
  // reasons with the helper (what this computer lacks, whether contacts are on), so the page waits for it then, and
  // claims nothing meanwhile. Once the helper has answered, it is who knows (`info`).
  readonly property bool proven: !info && svc.connected && svc.phones.length > 0 && svc.contacts === "ready"
  property string busy: ""                                 // "switch" | "contacts" | a fix's action while it runs
  property bool connecting: false                          // `connect` runs, up to 35 s; it holds nothing else up

  readonly property var svc: app.calls
  property bool silent: false                              // the listener had time to answer and didn't
  readonly property bool ready: (enabled_ || !info) && svc.connected && svc.phones.length > 0
  readonly property string connectedText: ready ? CallSetup.connectedText(svc.phones) : ""
  readonly property bool contactsOn: !!info && info.contacts === true

  // ---------------------------------------------------------------- the guided setup (CallSetup.guide)
  // `guide` is the step on screen, null when there is none: everything is there, or nobody knows yet. Step 4 is the word
  // that the lists arrived, until finish(). A step stays while the next one isn't known (`passing`), with its button busy.
  // `current` is the same without regard to Not now: Settings goes on saying what its switch waits for.
  readonly property var current: CallSetup.shown(_at, { late: late, tried: tried, watchOver: watchOver })
  property var _at: null
  readonly property var guide: current && !current.aside ? current : null
  readonly property var now: CallSetup.guide(info, { connected: svc.connected, silent: silent, service: svc.serviceState, phones: svc.phones,
    computer: svc.computer, iphone: svc.iphone, iphoneName: svc.iphoneName, connecting: svc.connecting, contacts: svc.contacts },
    { later: later })
  readonly property bool passing: !!now && now.passing === true
  readonly property bool aside: !!current && current.aside === true              // no contacts, and the user knows
  readonly property bool later: app.setting("callsContactsLater", false) === true
  readonly property bool acting: passing || (!!current && current.action !== "" && (current.action === "connect" ? connecting : busy !== ""))
  property bool late: false
  readonly property string _waitsAt: shown && _at && _at.wait !== "" ? _at.id : ""
  on_WaitsAtChanged: { late = false; if (_waitsAt !== "") slow.restart(); else slow.stop() }
  Timer { id: slow; objectName: "late"; interval: 30000; onTriggered: root.late = true }     // then it says what the reason usually is
  // The fix that ran for the step on screen ("audio", "update"), while it is still the step: the step then says what is next.
  property string tried: ""
  readonly property string _triedAt: _at ? _at.id : ""
  on_TriedAtChanged: tried = ""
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

  // The listener asks the iPhone every few seconds, but only while somebody looks at that step, and not for ever: it says
  // for how long. After that (`watchOver`) the step waits for nothing and has a button that asks again; so it does when
  // nobody knows whether the listener asks. Looking away and back asks again too.
  readonly property bool watchable: !!_at && _at.id === "sync-contacts" && svc.connected && (sectionShown || (pageShown && !_at.aside))
  property bool watchOver: false
  property bool _asking: false                             // the listener was told to, and not to stop
  property int _watch: 0                                   // the answer to an older question isn't this one's
  onWatchableChanged: _ask(watchable)
  function _ask(on) {
    watchLimit.stop()
    const mine = ++_watch
    watchOver = false
    if (!on) { if (_asking) { _asking = false; svc.watchContacts(false) } return }
    _asking = true
    svc.watchContacts(true, function(ok, e, reply) {
      if (mine !== root._watch) return
      const seconds = CallSetup.watchSeconds(reply)
      if (!ok) { root._asking = false; root.watchOver = true }
      else if (seconds > 0) { watchLimit.interval = seconds * 1000; watchLimit.restart() }
    })
  }
  Timer { id: watchLimit; objectName: "watchLimit"; onTriggered: { root._ask(false); root.watchOver = true } }

  Resource {
    id: status_
    ttl: 15000
    fetch: root.app.cli.fetcher(["calls", "status"], "", { timeout: 20000 })
  }
  function load(force) { status_.load(force === true) }
  onShownChanged: if (shown) load()
  // What this computer lacks (a step with `check`) changes outside the app, by an update or a Bluetooth stick: it is
  // read again when the user comes back to the window, and by the step's own button (`recheck`).
  property bool appActive: Qt.application.state === Qt.ApplicationActive
  onAppActiveChanged: if (appActive && shown && _at && _at.check) load(true)
  Connections {
    target: status_
    function onSucceeded() { root._rechecked(null) }
    function onFailed(e) { root._rechecked(e) }
  }
  function _rechecked(error) {
    if (busy !== "recheck") return
    busy = ""
    tried = ""                                             // an update that isn't there yet can be started again
    if (error) _failed("check", error)
  }
  onWantedChanged: if (!wanted) silent = false

  Timer {                                                  // the limit for a listener that never answers
    objectName: "silent"
    interval: 5000
    running: root.enabled_ && root.shown && !root.svc.connected && root.busy === ""      // not while calls may as well be off
    onTriggered: { root.silent = true; root.load(true) }
  }
  Connections {
    target: root.svc
    function onConnectedChanged() { if (root.svc.connected) root.silent = false; root._settle() }
    function onContactsChanged() { root._settle() }
  }

  // ---------------------------------------------------------------- what didn't work
  // What the user asked for with a switch or a step's button and the helper refused: {what, error} (lib/CallSetup.js,
  // "what didn't work"). Settings and the Calls page show it beside that control, with the error's button
  // (failureAt). It stays until something is tried again or it has come true another way. Somebody who is elsewhere
  // when it fails is told there.
  property var failure: null
  function _failed(what, e) {
    if (!shown) app.toastError(e)
    failure = { what: what, error: e }
    _settle()
  }
  function _settle() {
    if (failure && CallSetup.over(failure.what, info, { connected: svc.connected, contacts: svc.contacts }, !error)) failure = null
  }
  onInfoChanged: _settle()
  onErrorChanged: _settle()
  function failureAt(where) { return CallSetup.failureAt(failure, where, current) }
  // The button of such an error that leads nowhere: one of run()'s actions (CallSetup.errorAt). Running it takes the
  // error away.
  function fixed(fix) { if (fix && !fix.url && !fix.page && fix.action) run({ action: fix.action }) }

  function setEnabled(on) {
    if (root.busy !== "") return
    root.busy = "switch"
    root._helper(on ? "on" : "off", on ? "enable" : "disable", function() { root.busy = "" })
  }
  // On also installs the package it needs, so it is one click with one password.
  function setContacts(on) {
    if (root.busy !== "") return
    root.busy = "contacts"
    if (on) root.resume()
    root._helper(on ? "contacts-on" : "contacts-off", ["contacts", on ? "--on" : "--off"], function(d) {
      root.busy = ""
      if (!on) root.notNow()                               // the page doesn't ask for what was just switched off
      if (on && (d.requirements || []).some(function(r) { return r.id === "obex" && r.ok === false })) root._install()
    })
  }
  function _install() {
    root.failure = null
    root.busy = "contacts-install"
    installer.start(["calls", "contacts", "--install"])
  }
  // One `calls` command for `what` (CallSetup.over). A new try: what the last one failed with is forgotten.
  function _helper(what, action, done) {
    root.failure = null
    root.app.cli.call(["calls"].concat(action), "", function(d) { root.silent = false; status_.set(d); done(d) },
      function(e) { root.busy = ""; root._failed(what, e); root.load(true) }, { timeout: 40000 })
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
    if (step.action === "contacts-watch") { root._ask(root.watchable); return }
    if (step.action === "sound-help") { root.app.openPath(root.app.repoPath + "/docs/troubleshooting.md"); return }
    if (root.busy !== "") return
    if (step.action === "recheck") { root.failure = null; root.busy = "recheck"; root.load(true); return }
    if (step.action === "enable") { root.setEnabled(true); return }
    if (step.action === "contacts-on") { root.setContacts(true); return }
    if (step.action === "contacts-install") { root._install(); return }
    // One command, not off and on: what it fails with is about starting, and calls stay on (`calls restart`).
    if (step.action === "restart") { root.busy = "restart"; root._helper("restart", "restart", function() { root.busy = "" }); return }
    const c = root._commands[step.action]
    if (!c) return
    if (root.app.demo !== "" && step.action === "bluetooth-panel") { root.svc.connectPhone(null); return }      // the demo's iPhone pairs itself
    if (root.app.demo !== "") { root.app.toast("Demo mode: nothing is changed on this computer.", "info"); return }
    root.busy = step.action
    fixer.action = step.action
    fixer.failed = c.failed
    fixer.command = ["timeout", "60"].concat(c.argv)
    fixer.running = true
  }
  function runOther(step) { root.run({ action: step.other }) }         // the step's second button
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
    property string action: ""
    property string failed: ""
    stdout: StdioCollector { id: said }
    onExited: function(code) {
      root.busy = ""
      // The shell's IPC answers "false" when the bar has no Bluetooth button to open the panel from.
      if (code !== 0 || String(said.text).trim() === "false") root.app.toast(failed, "error")
      else root.tried = action
      root.load(true)
    }
  }
  Stream {
    id: installer
    program: [root.app.helperPath]
    onFinished: function(ok, data, error) {
      root.busy = ""
      if (ok) status_.set(data)
      else if (!error || error.code !== "cancelled") { root._failed("install", error || { code: "failed", message: "Something went wrong." }); root.load(true) }
    }
    onExited: if (root.busy === "contacts-install") root.busy = ""
  }
}
