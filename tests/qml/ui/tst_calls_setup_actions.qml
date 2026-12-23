import QtQuick
import QtTest
import Quickshell
import "../lib/CallSetup.js" as CallSetup
import "../services"

// services/CallSetupService.qml, what each of its actions does: the name a step's button or the helper's fix has for it
// (CallSetup.ACTIONS) against the command that goes out. And what its fixes do when they fail, in a demo, and while
// something else is at work. No page here: `app` is the helper and the listener, and the test says what they answer.
TestCase {
  id: test
  name: "CallsSetupActions"

  Component {
    id: appComponent
    QtObject {
      id: app
      property string demo: ""
      property string repoPath: "/x"
      property string helperPath: "/x/bin/iosstudio-helper"
      property var toasts: []
      property var opened: []
      function toast(text, level) { toasts = toasts.concat([text + (level ? " [" + level + "]" : "")]) }
      function toastError(e) { toast(e.message, "error") }
      function openPath(path) { opened = opened.concat([path]) }
      property var settings: ({})
      function setting(key, fallback) { return settings[key] === undefined ? fallback : settings[key] }
      function setSetting(key, value) { settings = Object.assign({}, settings, { [key]: value }) }

      // ---- the helper
      property var status: ({ enabled: true, running: true, sound: "computer", contacts: false, requirements: [] })
      property var ran: []
      property int fetched: 0
      property bool slow: false
      property var waiting: null
      property var refuses: ({})                                  // by command ("calls enable"): the helper's error
      property var cli: QtObject {
        function call(args, input, done, fail) {
          const command = args.join(" ")
          app.ran = app.ran.concat([command])
          const answer = () => app.refuses[command] ? fail(app.refuses[command]) : done(app.status)
          if (app.slow) app.waiting = answer
          else answer()
        }
        function fetcher(args) { return (done, fail) => { app.fetched++; done(app.status) } }
      }

      // ---- the listener
      property var calls: QtObject {
        property bool connected: true
        property string serviceState: "ready"
        property string computer: "omarchy"
        property string iphone: "ready"
        property string iphoneName: "Alex's iPhone"
        property bool connecting: true
        property var phones: [{ id: "ag0", name: "Alex's iPhone", audio: false, switching: false }]
        property var calls: []
        property string contacts: "off"
        property var told: []
        property var connects: []                                 // the callbacks of connectPhone
        function connectPhone(cb) { connects = connects.concat([cb]) }
        function watchContacts(on, cb) { told = told.concat([on]); if (on && cb) cb(true, null, { seconds: 600 }) }
      }
      property var callSetup: CallSetupService { app: app; pageShown: true }
    }
  }

  property var app
  readonly property var setup: app ? app.callSetup : null
  function init() {
    Quickshell.started = []
    app = createTemporaryObject(appComponent, test)
    verify(app.fetched > 0)                                       // the page is shown: `calls status` was read
    app.fetched = 0
  }
  function started() { return Quickshell.started.map(p => p.command.join(" ")).join(" | ") }
  // Everything that went out since the test began.
  function did() {
    const out = []
    if (app.ran.length) out.push("helper: " + app.ran.join(", "))
    if (Quickshell.started.length) out.push("started: " + started())
    if (app.calls.connects.length) out.push("listener: connect")
    if (app.calls.told.length) out.push("listener: contacts-watch " + app.calls.told.join())
    if (app.opened.length) out.push("opened: " + app.opened.join())
    if (app.fetched > 0) out.push("read `calls status` again")
    return out.join("; ")
  }
  function timer(name) { const t = findChild(setup, name); verify(t, "a timer " + name); return t }

  // ------------------------------------------------------------ every action

  function test_every_action_data() {
    return [
      { tag: "enable", does: "helper: calls enable" },
      { tag: "restart", does: "helper: calls restart" },
      { tag: "recheck", does: "read `calls status` again" },
      { tag: "connect", does: "listener: connect" },
      { tag: "contacts-on", does: "helper: calls contacts --on" },
      { tag: "contacts-install", does: "started: /x/bin/iosstudio-helper calls contacts --install" },
      { tag: "contacts-watch", does: "listener: contacts-watch true,true", sharing: true },      // it asked already, and asks again
      { tag: "sound-help", does: "opened: /x/docs/troubleshooting.md" },
      // Omarchy's own commands, each with a limit.
      { tag: "bluetooth-panel", does: "started: timeout 60 omarchy-shell shell summon omarchy.bluetooth" },
      { tag: "bluetooth-on", does: "started: timeout 60 omarchy-bluetooth on" },
      { tag: "update", does: "started: timeout 60 omarchy-menu summon update" },
      { tag: "audio", does: "started: timeout 60 omarchy-restart-audio" }
    ]
  }
  function test_every_action(d) {
    if (d.sharing) { app.status = Object.assign({}, app.status, { contacts: true }); app.calls.contacts = "not-allowed"; setup.load(true); app.fetched = 0 }
    compare(did(), d.sharing ? "listener: contacts-watch true" : "")
    setup.run({ action: d.tag })
    compare(did(), d.does)
  }
  // A new action gets a row above, so that no name is one that does nothing.
  function test_the_table_has_every_action() {
    compare(test_every_action_data().map(d => d.tag).sort().join(), CallSetup.ACTIONS.slice().sort().join())
  }
  function test_a_name_it_doesnt_know_does_nothing() {
    setup.run({ action: "calls" })
    setup.run({ action: "" })
    compare(did(), "")
    compare(setup.busy, "")
  }
  // The step's second button is its `other`.
  function test_the_second_button() {
    setup.runOther({ action: "connect", other: "bluetooth-panel" })
    compare(did(), "started: timeout 60 omarchy-shell shell summon omarchy.bluetooth")
  }

  // Starting again is one command of the helper (`calls restart`): nothing is turned off on the way, so what it fails
  // with is about starting, and that is what is said.
  function test_starting_again_that_fails() {
    app.calls.connected = false                                   // why it is started again
    app.refuses = { "calls restart": { code: "systemd", message: "The background service for calls didn't start." } }
    setup.run({ action: "restart" })
    compare(app.ran.join(", "), "calls restart")
    compare(setup.busy, "")
    compare(setup.failure.what, "restart")
    compare(setup.failure.error.message, "The background service for calls didn't start.")
    compare(app.toasts.length, 0)                                 // somebody looks at the page: it is said there
    compare(app.fetched, 1)                                       // what is so now is read again
  }
  function test_starting_again_takes_what_the_helper_answers() {
    app.calls.connected = false
    app.slow = true
    setup.run({ action: "restart" })
    compare(setup.busy, "restart")
    app.status = Object.assign({}, app.status, { running: true, sound: "iphone" })
    app.waiting()
    compare(setup.busy, "")
    compare(setup.info.sound, "iphone")                           // its answer is `calls status`
    compare(setup.failure, null)
    compare(app.fetched, 0)
  }

  // ------------------------------------------------------------ a fix that doesn't work

  function test_a_fix_that_fails_says_what_to_do_data() {
    return [{ tag: "bluetooth-panel", says: "Couldn't open Omarchy's Bluetooth panel. Try Super + Ctrl + B." },
            { tag: "bluetooth-on", says: "Couldn't turn on Bluetooth. This computer may not have it." },
            { tag: "update", says: "Couldn't open Omarchy's menu. Choose Update there." },
            { tag: "audio", says: "The sound service didn't restart. Restart the computer to fix it." }]
  }
  function test_a_fix_that_fails_says_what_to_do(d) {
    setup.run({ action: d.tag })
    compare(setup.busy, d.tag)
    Quickshell.started[0].end(1)
    compare(app.toasts.join(), d.says + " [error]")
    compare(setup.busy, "")
    compare(setup.tried, "")                                      // it didn't run: the step doesn't go on from it
    compare(app.fetched, 1)                                       // and what is so is read again
  }
  // The shell answers "false" when the bar has no Bluetooth button to open the panel from: its command still ends well.
  function test_a_panel_that_doesnt_open() {
    setup.run({ action: "bluetooth-panel" })
    Quickshell.started[0].stdout.text = "false\n"
    Quickshell.started[0].end(0)
    compare(app.toasts.join(), "Couldn't open Omarchy's Bluetooth panel. Try Super + Ctrl + B. [error]")
    compare(setup.tried, "")
  }
  function test_a_fix_that_worked() {
    setup.run({ action: "bluetooth-panel" })
    Quickshell.started[0].stdout.text = "true\n"
    Quickshell.started[0].end(0)
    compare(app.toasts.length, 0)
    compare(setup.busy, "")
    compare(setup.tried, "bluetooth-panel")
    compare(app.fetched, 1)
  }

  // ------------------------------------------------------------ a demo changes nothing on this computer

  function test_a_demo_data() {
    return [{ tag: "bluetooth-on", says: "Demo mode: nothing is changed on this computer. [info]", does: "" },
            { tag: "update", says: "Demo mode: nothing is changed on this computer. [info]", does: "" },
            { tag: "audio", says: "Demo mode: nothing is changed on this computer. [info]", does: "" },
            { tag: "bluetooth-panel", says: "", does: "listener: connect" }]      // the demo's iPhone pairs itself
  }
  function test_a_demo(d) {
    app.demo = "ready"
    setup.run({ action: d.tag })
    compare(app.toasts.join(), d.says)
    compare(did(), d.does)
    compare(setup.busy, "")
  }

  // ------------------------------------------------------------ one thing at a time

  // While the helper works, another of its commands doesn't start; what asks the listener or opens a file does.
  function test_one_thing_at_a_time() {
    app.slow = true
    setup.run({ action: "enable" })
    compare(setup.busy, "switch")
    for (const a of ["enable", "restart", "contacts-on", "contacts-install", "recheck", "bluetooth-on", "update", "audio", "bluetooth-panel"]) setup.run({ action: a })
    compare(did(), "helper: calls enable")
    setup.run({ action: "connect" })
    setup.run({ action: "sound-help" })
    compare(did(), "helper: calls enable; listener: connect; opened: /x/docs/troubleshooting.md")
    app.waiting()
    compare(setup.busy, "")
  }
  function test_connecting_once() {
    setup.run({ action: "connect" })
    setup.run({ action: "connect" })
    compare(app.calls.connects.length, 1)
    compare(setup.connecting, true)
    app.calls.connects[0](true, null)
    compare(setup.connecting, false)
    setup.run({ action: "connect" })
    compare(app.calls.connects.length, 2)
  }
  // The listener's answer came too late to matter: the iPhone is there.
  function test_a_connect_that_fails_with_the_iphone_there() {
    app.calls.phones = []; app.calls.iphone = "paired"
    setup.run({ action: "connect" })
    app.calls.phones = [{ id: "ag0", name: "Alex's iPhone", audio: false, switching: false }]; app.calls.iphone = "ready"
    app.calls.connects[0](false, { code: "timeout", message: "Your iPhone didn't answer." })
    compare(app.toasts.length, 0)
    compare(setup.connecting, false)
  }
  function test_a_connect_that_fails() {
    app.calls.phones = []; app.calls.iphone = "paired"
    setup.run({ action: "connect" })
    app.calls.connects[0](false, { code: "timeout", message: "Your iPhone didn't answer." })
    compare(app.toasts.join(), "Your iPhone didn't answer. [error]")
  }

  // ------------------------------------------------------------ the listener that says nothing

  // Its five seconds count only while nothing is being switched: `calls enable` alone can take longer than that.
  function test_the_silence_isnt_counted_while_the_helper_works() {
    app.calls.connected = false
    const silent = timer("silent")
    compare(silent.interval, 5000)
    verify(silent.running)
    app.slow = true
    setup.run({ action: "restart" })
    verify(!silent.running)
    app.waiting()                                                 // `calls restart` answered
    compare(setup.busy, "")
    verify(silent.running)
    silent.triggered()
    compare(setup.silent, true)
    compare(app.fetched, 1)                                       // what the helper says about it is read again
    app.calls.connected = true
    compare(setup.silent, false)
    verify(!silent.running)
  }
  // Nobody looks: nothing is counted.
  function test_no_silence_while_nobody_looks() {
    app.calls.connected = false
    verify(timer("silent").running)
    setup.pageShown = false
    verify(!timer("silent").running)
    compare(setup.wanted, false)
  }
}
