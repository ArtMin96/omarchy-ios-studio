import QtQuick
import QtTest
import Quickshell
import "../components/settings"
import "../pages"
import "../services"

// The guided setup, with the real page, Settings section and services/CallSetupService.qml, as somebody meets it for the
// first time. `world` is the computer and the iPhone: the helper's answers and the listener's state. Nothing here presses
// "next": a step is over when the world changed.
TestCase {
  id: test
  name: "CallsSetup"
  when: windowShown
  width: 1000
  height: 760
  visible: true

  Component {
    id: appComponent
    QtObject {
      id: app
      property string page: "calls"
      property string demo: ""
      property string repoPath: "/x"
      property string helperPath: "/x/bin/iosstudio-helper"
      property var toasts: []
      function toast(text) { toasts = toasts.concat([text]) }
      function toastError(e) { toast(e.message) }
      property var opened: []
      function openPath(path) { opened = opened.concat([path]) }
      property var settings: ({})
      function setting(key, fallback) { return settings[key] === undefined ? fallback : settings[key] }
      function setSetting(key, value) { settings = Object.assign({}, settings, { [key]: value }) }

      // ---- the helper
      property var status: ({ enabled: false, running: false, sound: "computer", contacts: false, requirements: [] })
      property var ran: []
      property var waiting: null                                  // {done, fail}: a switch that hasn't answered yet
      property bool slow: false
      readonly property bool missing: status.requirements.some(r => r.id === "obex" && !r.ok)
      property var cli: QtObject {
        function call(args, input, done, fail) {
          app.ran = app.ran.concat([args.join(" ")])
          const a = args.slice(1).join(" ")
          const now = () => {
            const s = Object.assign({}, app.status)
            if (a === "enable" || a === "disable") { s.enabled = s.running = a === "enable"; app.status = s; app.calls.up(s.enabled) }
            if (a === "restart" && s.enabled) { s.running = true; app.status = s; app.calls.up(true) }      // on stays on
            if (a === "contacts --on" || a === "contacts --off") {
              s.contacts = a === "contacts --on"; app.status = s
              app.calls.contacts = !s.contacts ? "off" : app.missing ? "unavailable" : "loading"
            }
            done(app.status)
          }
          if (app.slow) app.waiting = { done: now, fail: fail }
          else now()
        }
        function fetcher(args) { return (done, fail) => { app.fetched++; if (app.broken) fail(app.broken); else done(app.status) } }
      }
      property int fetched: 0                                     // how often `calls status` was read
      property var broken: null                                   // the error it answers with
      function installed() { status = Object.assign({}, status, { requirements: [] }); return status }

      // ---- the listener
      property var calls: QtObject {
        id: svc
        property bool connected: false
        property string serviceState: "ready"
        property string computer: "omarchy"
        property string iphone: "none"
        property string iphoneName: ""
        property var phones: []
        property var calls: []
        property string contacts: app.status.contacts ? "loading" : "off"
        property string sound: "computer"
        property int book: 1
        property string folder: "/run/x"
        property var people: 0
        property var told: []
        property bool connecting: true                            // as CallService: false only when the listener says so
        property var connectCb: null
        property var dialled: []
        property real seconds: 600                                // what the listener answers to contacts-watch; 0: an older one
        property var watchError: null
        function up(on) { connected = on }
        function connectPhone(cb) { connectCb = cb }
        function watchContacts(on, cb) {
          if (connected || !on) told = told.concat([on])
          if (on && cb) cb(connected && !watchError, watchError, seconds > 0 ? { seconds: seconds } : {})
        }
        function setSound() {}
        function dial(phone, number, cb) { dialled = dialled.concat([number]); cb(true) }
        function request(cmd, cb) {
          if (!cb) return
          if (cmd.cmd === "photo") return cb(true, null, { path: "" })
          const items = []
          for (let i = cmd.offset; i < Math.min(people, cmd.offset + cmd.limit); i++)
            items.push(cmd.cmd === "contacts" ? { id: "p" + i, name: "Person " + i, photo: false, numbers: [{ label: "", number: "+14155550100" }] }
                                              : { id: "p" + i, name: "Person " + i, photo: false, number: "+14155550100", kind: "missed", time: 1000, count: 1 })
          cb(true, null, { total: people, items: items })
        }
      }
      property var callSetup: CallSetupService { app: app }
      property var phoneBook: PhoneBook { svc: app.calls; active: true }
    }
  }
  Component { id: pageComponent; CallsPage { width: 1000; height: 760 } }
  Component { id: sectionComponent; CallsSection { width: 700 } }

  property var app
  property var view
  readonly property Item win: Window.window ? Window.window.contentItem : null

  function init() { Quickshell.started = []; app = createTemporaryObject(appComponent, test); view = null }
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function open() { view = pageComponent.createObject(test, { app: app }); frame() }
  function settings() { app.page = "settings"; view = sectionComponent.createObject(test, { app: app }); frame() }
  function frame() { win.Window.window.update(); waitForRendering(view) }
  function find(ok, from) {
    const kids = (from || win).children
    for (let i = kids.length - 1; i >= 0; i--) {
      if (!kids[i].visible || kids[i].opacity === 0) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function sees(text) { return find(i => typeof i.text === "string" && i.text.includes(text)) !== null }
  function button(text) { return find(i => i.text === text && i.kind !== undefined) }
  function press(text) {
    frame()
    const b = button(text)
    verify(b, "a button " + text)
    const p = b.mapToItem(null, b.width / 2, b.height / 2)
    mouseClick(win, p.x, p.y)
    frame()
  }
  function step() { const g = app.callSetup.guide; return g ? g.step + " " + g.id : "none" }
  function phone(how) {
    const s = app.calls
    s.iphone = how
    s.iphoneName = how === "none" ? "" : "Alex's iPhone"
    s.phones = how === "ready" ? [{ id: "ag0", name: "Alex's iPhone", audio: false, switching: false }] : []
    frame()
  }
  function lists(n) { app.calls.people = n; app.calls.contacts = "ready"; frame() }

  // ------------------------------------------------------------ in order

  function test_from_nothing_to_the_first_call() {
    open()
    compare(step(), "1 off")
    verify(!sees("No contacts") && !sees("No recent calls"))
    press("Turn on phone calls")
    compare(app.ran.join(), "calls enable")

    compare(step(), "2 pair")
    verify(sees("open Settings\u00a0›\u00a0Bluetooth and stay there"))
    press("Open Bluetooth")
    compare(Quickshell.started.length, 1)
    verify(Quickshell.started[0].command.includes("omarchy.bluetooth"))
    Quickshell.started[0].end(0)
    phone("connected")
    compare(step(), "2 connected")
    verify(sees("Connecting Alex's iPhone"))
    phone("ready")

    compare(step(), "3 contacts-off")
    press("Show contacts")
    compare(app.ran.join(), "calls enable,calls contacts --on")
    compare(step(), "3 loading")
    app.calls.contacts = "not-allowed"
    frame()
    compare(step(), "3 sync-contacts")
    verify(sees("next to “omarchy”"))
    verify(sees("Waiting for your iPhone"))
    verify(!sees("No contacts") && !sees("No recent calls"))

    lists(77)
    verify(sees("77 contacts and your recent calls are here"))
    app.callSetup.finish()
    frame()
    compare(step(), "none")
    tryVerify(() => sees("Person 0"), 1000)
    const row = find(i => i.title === "Person 0"), at = row.mapToItem(null, 100, row.height / 2)
    mouseMove(win, at.x, at.y)
    press("Call")
    compare(app.calls.dialled.join(), "+14155550100")
  }

  // The last word goes by itself.
  function test_the_page_comes_after_the_last_word() {
    app.status = Object.assign({}, app.status, { enabled: true, contacts: true })
    app.calls.connected = true
    app.calls.contacts = "not-allowed"
    open()
    phone("ready")
    lists(3)
    verify(sees("3 contacts and your recent calls are here"))
    tryVerify(() => step() === "none" && sees("Person 0"), 5000)
  }

  // ------------------------------------------------------------ out of order

  function test_the_iphone_was_paired_before() {
    phone_ready_before("paired")
    press("Turn on phone calls")
    compare(step(), "2 paired")
    verify(sees("Alex's iPhone isn't connected"))
    press("Connect")
    verify(app.calls.connectCb)
    verify(app.callSetup.acting)
    phone("ready")
    app.calls.connectCb(true, null)
    compare(step(), "3 contacts-off")
    compare(app.toasts.length, 0)
  }
  function phone_ready_before(how) { app.calls.iphone = how; app.calls.iphoneName = "Alex's iPhone"; open() }

  function test_connecting_failed() {
    phone_ready_before("paired")
    press("Turn on phone calls")
    press("Connect")
    app.calls.connectCb(false, { code: "timeout", message: "Your iPhone didn't answer." })
    frame()
    compare(app.toasts.join(), "Your iPhone didn't answer.")
    compare(step(), "2 paired")
    verify(!app.callSetup.acting)
    press("Connect")                                              // and again
    verify(app.callSetup.acting)
  }

  function test_everything_was_there_already() {
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    app.calls.people = 2
    open()
    press("Turn on phone calls")
    compare(step(), "3 contacts-off")
    press("Show contacts")
    lists(2)
    app.callSetup.finish(); frame()
    verify(sees("Person 1"))
  }

  // Turned on, and the lists come at once: no guide appears for somebody who is done.
  function test_an_ordinary_day() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true, contacts: true })
    app.calls.connected = true
    app.calls.iphone = "ready"
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    const seen = []
    app.callSetup.currentChanged.connect(() => seen.push(step()))
    open()
    compare(step(), "none")
    lists(2)
    verify(sees("Person 0"))
    app.calls.contacts = "loading"; app.calls.contacts = "ready"  // read again
    frame()
    compare(seen.filter(s => s !== "none").join(), "")
  }

  // ------------------------------------------------------------ one password

  function missing() { app.status = Object.assign({}, app.status, { requirements: [{ id: "obex", ok: false, message: "x", fix: { label: "Install", action: "contacts-install" } }] }) }

  function test_the_package_is_installed_by_the_same_click() {
    missing()
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    open()
    press("Turn on phone calls")
    verify(sees("you're asked for your password once"))
    press("Show contacts")
    compare(Quickshell.started.length, 1)
    compare(Quickshell.started[0].command.slice(1).join(" "), "calls contacts --install")
    verify(app.callSetup.acting)
    Quickshell.started[0].stdout.read(JSON.stringify({ event: "done", ok: true, data: app.installed() }))
    Quickshell.started[0].end(0)
    lists(5)
    verify(sees("5 contacts and your recent calls are here"))
  }

  function test_the_password_was_refused() {
    missing()
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    open()
    press("Turn on phone calls")
    press("Show contacts")
    Quickshell.started[0].stdout.read(JSON.stringify({ event: "done", ok: false, error: { code: "cancelled", message: "Cancelled." } }))
    Quickshell.started[0].end(1)
    frame()
    compare(step(), "3 obex")
    compare(app.toasts.length, 0)                                 // they know
    verify(!app.callSetup.acting)
    press("Install")
    compare(Quickshell.started.length, 2)
  }

  // ------------------------------------------------------------ not now, and typing

  function reach3() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true, contacts: true })
    app.calls.connected = true
    app.calls.contacts = "not-allowed"
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    open()
  }

  function test_not_now_and_back() {
    reach3()
    compare(step(), "3 sync-contacts")
    press("Not now")
    compare(step(), "none")
    verify(sees("aren't here yet"))
    verify(!sees("No contacts") && !sees("No recent calls"))
    view.destroy(); open()                                        // it stays chosen
    compare(step(), "none")
    press("Set up")
    compare(step(), "3 sync-contacts")
    press("Not now")
    lists(4)                                                      // switched on later, on the iPhone
    verify(sees("Person 0"))
    verify(!sees("aren't here yet"))
    app.calls.contacts = "not-allowed"                            // and off again: that's news
    compare(step(), "3 sync-contacts")
  }

  function test_a_number_works_without_contacts() {
    reach3()
    view.focusSearch()
    for (const k of "4155550123") keyClick(k)
    frame()
    verify(sees("Call "))
    verify(!sees("Sync Contacts"))                                // the step makes room
    keyClick(Qt.Key_Return)
    compare(app.calls.dialled.join(), "4155550123")
    compare(step(), "3 sync-contacts")
  }

  // The page stays closed until there is an iPhone: Enter calls nobody.
  function test_no_call_before_the_iphone() {
    app.status = Object.assign({}, app.status, { enabled: true })
    app.calls.connected = true
    open()
    compare(step(), "2 pair")
    view.call("4155550123", "number")
    compare(app.calls.dialled.length, 0)
  }

  // ------------------------------------------------------------ when it breaks later

  function test_a_step_breaks_later() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true, contacts: true })
    app.calls.connected = true
    app.calls.people = 2
    app.calls.contacts = "ready"
    open()
    phone("ready")
    compare(step(), "none")
    phone("paired")
    compare(step(), "2 paired")
    app.calls.serviceState = "no-bluetooth"
    frame()
    compare(step(), "2 bluetooth")
    press("Turn on Bluetooth")
    compare(Quickshell.started[0].command.slice(-2).join(" "), "omarchy-bluetooth on")
    Quickshell.started[0].end(0)
    app.calls.serviceState = "ready"
    phone("ready")
    compare(step(), "none")
    tryVerify(() => sees("Person 0"), 1000)
  }

  // A listener that restarts for a moment changes nothing on the page.
  function test_a_short_break() {
    reach3()
    app.calls.connected = false
    compare(step(), "3 sync-contacts")
    app.calls.connected = true
    compare(step(), "3 sync-contacts")
  }

  // ------------------------------------------------------------ the listener asks only for who looks

  function test_watched_only_while_it_is_seen() {
    reach3()
    compare(app.calls.told.join(), "true")
    app.page = "home"
    compare(app.calls.told.join(), "true,false")
    app.page = "calls"
    compare(app.calls.told.join(), "true,false,true")
    press("Not now")
    compare(app.calls.told.join(), "true,false,true,false")
    app.callSetup.resume()
    app.calls.connected = false; app.calls.connected = true       // a new listener knows nothing
    compare(app.calls.told.join(), "true,false,true,false,true,false,true")
    lists(1)
    compare(app.calls.told.pop(), false)
  }

  // ⓘ isn't in the theme's font and would make its line higher, so the text has the theme's icon.
  function test_every_line_is_as_high() {
    const lines = text => { const t = find(i => typeof i.text === "string" && i.lineCount > 0 && i.text.includes(text)); return [t.lineCount, t.height / t.lineCount] }
    app.status = Object.assign({}, app.status, { enabled: true, running: true, contacts: true })
    app.calls.connected = true
    app.calls.contacts = "not-allowed"
    for (const show of [open, settings]) {
      show()
      phone("none")
      const pair = lines("pick your iPhone")
      phone("ready")
      const share = lines("tap " + String.fromCodePoint(0xF02FD) + " next to")
      compare(share[1], pair[1])
      view.destroy(); view = null
    }
  }

  // ------------------------------------------------------------ what this computer is missing

  function needs(list) { app.status = Object.assign({}, app.status, { requirements: list }) }
  function requirement(id, message, fix) { return { id: id, ok: false, message: message, fix: fix || null } }
  readonly property var update: ({ label: "Update Omarchy", action: "update" })
  function timer(name) { const t = findChild(app.callSetup, name); verify(t, "a timer " + name); return t }
  function turnedOn() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true })
    app.calls.connected = true
  }

  // Nothing tells the app that a Bluetooth stick was plugged in: the step has a button that looks again.
  function test_no_bluetooth_adapter() {
    needs([requirement("bluetooth", "This computer has no Bluetooth, or its adapter isn't working.")])
    open()
    compare(step(), "1 bluetooth")
    verify(sees("This computer has no Bluetooth"))
    verify(!button("Turn on phone calls"))
    const before = app.fetched
    press("Check again")                                          // nothing has changed
    compare(app.fetched, before + 1)
    compare(step(), "1 bluetooth")
    verify(!app.callSetup.acting)
    needs([])                                                     // the stick is in
    press("Check again")
    compare(step(), "1 off")
    verify(button("Turn on phone calls"))
  }

  function test_checking_again_fails() {
    needs([requirement("bluetooth", "This computer has no Bluetooth, or its adapter isn't working.")])
    open()
    app.broken = { code: "failed", message: "The helper didn't answer." }
    press("Check again")
    verify(sees("The helper didn't answer."))                     // at the step: tst_calls_failures.qml
    compare(app.toasts.length, 0)
    verify(!app.callSetup.acting)
    compare(step(), "1 bluetooth")
  }

  // An update runs in another window and takes its time: the step then asks whether it is there.
  function test_after_the_update() {
    needs([requirement("pipewire", "This computer's PipeWire can't pass on phone calls yet.", update)])
    open()
    compare(step(), "1 pipewire")
    verify(!button("Check again"))
    press("Update Omarchy")
    compare(Quickshell.started[0].command.slice(-3).join(" "), "omarchy-menu summon update")
    verify(app.callSetup.acting)
    Quickshell.started[0].end(0)
    frame()
    verify(!button("Update Omarchy"))
    verify(sees("when the update is done"))
    press("Check again")                                          // too early
    compare(step(), "1 pipewire")
    press("Update Omarchy")                                       // the menu opens again
    Quickshell.started[1].end(0)
    needs([])
    press("Check again")
    compare(step(), "1 off")
  }

  function test_the_update_menu_does_not_open() {
    needs([requirement("pipewire", "This computer's PipeWire can't pass on phone calls yet.", update)])
    open()
    press("Update Omarchy")
    Quickshell.started[0].end(1)
    frame()
    compare(app.toasts.join(), "Couldn't open Omarchy's menu. Choose Update there.")
    verify(button("Update Omarchy"))
    verify(!app.callSetup.acting)
  }

  // Back in the window after the update, or with the stick in: the step is read again without a click.
  function test_checked_again_when_the_window_is_back() {
    needs([requirement("pygobject", "A part of Omarchy that iOS Studio needs for calls is missing (python-gobject).", update)])
    open()
    compare(step(), "1 pygobject")
    app.callSetup.appActive = false                               // the update has the keyboard
    needs([])
    const before = app.fetched
    app.callSetup.appActive = true
    compare(app.fetched, before + 1)
    compare(step(), "1 off")
    app.callSetup.appActive = false; app.callSetup.appActive = true              // nothing is missing: nothing is read
    compare(app.fetched, before + 1)
  }

  // "Restart sound" can't change a WirePlumber setting: after a restart the step says so and leads to the fix.
  function test_the_sound_service_is_not_ready_data() { return [{ tag: "page", show: open }, { tag: "settings", show: settings }] }
  function test_the_sound_service_is_not_ready(d) {
    turnedOn()
    app.calls.serviceState = "no-telephony"
    d.show()
    compare(step(), "1 telephony")
    verify(sees("This computer's sound service isn't ready for calls"))
    verify(!sees("Still not ready") && !button("Troubleshooting"))
    press("Restart sound")
    compare(Quickshell.started[0].command.slice(-1).join(), "omarchy-restart-audio")
    Quickshell.started[0].end(0)
    frame()
    compare(step(), "1 telephony")
    verify(sees("Still not ready after a restart?"))
    verify(button("Restart sound") && button("Troubleshooting"))
    app.calls.serviceState = "ready"                              // it did help: that is forgotten
    frame()
    compare(step(), "2 pair")
    app.calls.serviceState = "no-telephony"
    frame()
    verify(!sees("Still not ready") && !button("Troubleshooting"))
  }

  function test_the_sound_service_does_not_restart() {
    turnedOn()
    app.calls.serviceState = "no-telephony"
    open()
    press("Restart sound")
    Quickshell.started[0].end(1)
    frame()
    compare(app.toasts.join(), "The sound service didn't restart. Restart the computer to fix it.")
    verify(!sees("Still not ready"))
  }

  function test_the_way_to_the_fix_for_sound() {
    turnedOn()
    app.calls.serviceState = "no-telephony"
    settings()
    press("Restart sound")
    Quickshell.started[0].end(0)
    press("Troubleshooting")
    compare(app.opened.join(), "/x/docs/troubleshooting.md")
    compare(Quickshell.started.length, 1)                         // and no second restart
  }

  // Turned on, and the listener says nothing: after its time the step says so, and its button starts it.
  function test_the_listener_says_nothing() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true })
    open()
    const silent = timer("silent")
    verify(silent.running)
    compare(silent.interval, 5000)
    verify(!sees("The calls service isn't running"))
    silent.triggered()
    frame()
    compare(step(), "1 listener")
    verify(sees("The calls service isn't running"))
    press("Start it again")
    compare(app.ran.join(), "calls restart")
    compare(step(), "2 pair")
    verify(!silent.running)
  }

  // ------------------------------------------------------------ an iPhone that doesn't come

  // Forgotten on the iPhone, or another iPhone: "Connect" fails every time, the Bluetooth panel is the way on.
  function test_another_iphone() {
    turnedOn()
    app.calls.iphone = "paired"; app.calls.iphoneName = "Alex's iPhone"
    settings()
    verify(sees("Another iPhone, or this one never connects?"))
    verify(button("Connect"))
    press("Open Bluetooth")
    compare(Quickshell.started.length, 1)
    verify(Quickshell.started[0].command.includes("omarchy.bluetooth"))
    Quickshell.started[0].end(0)
    compare(app.calls.connectCb, null)                            // it isn't "Connect"
    compare(app.toasts.length, 0)
  }

  // Two buttons in Settings: side by side on one line, and one under the other where the section is narrow. Both end
  // at the right edge either way, inside the row.
  function test_two_buttons_in_settings_data() { return [{ tag: "wide", width: 900, stacked: false }, { tag: "narrow", width: 440, stacked: true }] }
  function test_two_buttons_in_settings(d) {
    turnedOn()
    app.calls.iphone = "paired"; app.calls.iphoneName = "Alex's iPhone"
    settings()
    view.width = d.width
    frame()
    const main = button("Connect"), other = button("Open Bluetooth")
    verify(main.visible && other.visible)
    const m = main.mapToItem(view, 0, 0), o = other.mapToItem(view, 0, 0)
    compare(Math.round(o.y) > Math.round(m.y), d.stacked)
    if (d.stacked) fuzzyCompare(o.x + other.width, m.x + main.width, 0.5)
    else { fuzzyCompare(o.y + other.height / 2, m.y + main.height / 2, 0.5); verify(o.x + other.width < m.x) }
    verify(o.x >= 0 && m.x >= 0 && m.x + main.width <= d.width, m.x + " " + main.width)
    const text = find(i => typeof i.text === "string" && i.text.includes("Another iPhone"))
    verify(text.mapToItem(view, text.width, 0).x <= Math.min(m.x, o.x), "the text ends before the buttons")
    verify(text.width >= 200, "and keeps room: " + text.width)
  }

  function test_another_iphone_on_the_page() {
    phone_ready_before("paired")
    press("Turn on phone calls")
    verify(sees("Another iPhone, or this one never connects?"))
    verify(button("Connect") && button("Open Bluetooth"))
    press("Open Bluetooth")
    verify(Quickshell.started[0].command.includes("omarchy.bluetooth"))
    compare(app.calls.connectCb, null)
  }

  // Connected for music, not for calls. The listener says when its own try is over: the button and the reason come then.
  function test_connected_but_not_for_calls() {
    turnedOn()
    open()
    phone("connected")
    compare(step(), "2 connected")
    verify(sees("Connecting Alex's iPhone"))
    verify(!button("Try again"))
    app.calls.connecting = false                                  // it couldn't
    frame()
    compare(step(), "2 not-for-calls")
    verify(sees("Alex's iPhone is connected, but not\u00a0for\u00a0calls"))
    verify(sees("Tap “omarchy” to disconnect, and tap it again"))
    press("Try again")
    verify(app.calls.connectCb)
    verify(app.callSetup.acting)
    app.calls.connecting = true                                   // the listener is at it again
    frame()
    compare(step(), "2 connected")
    app.calls.connecting = false
    app.calls.connectCb(false, { code: "failed", message: "Your iPhone is connected, but not for calls." })
    frame()
    compare(step(), "2 not-for-calls")
    compare(app.toasts.length, 1)
    verify(!app.callSetup.acting)
    phone("ready")
    compare(step(), "3 contacts-off")
  }

  // A listener from before that field says nothing: then the button comes by the clock, as it did.
  function test_an_older_listener_is_waited_for() {
    turnedOn()
    open()
    phone("connected")
    const late = timer("late")
    verify(late.running)
    compare(late.interval, 30000)
    verify(!button("Try again"))
    late.triggered()
    frame()
    compare(step(), "2 connected")
    verify(button("Try again"))
    verify(sees("turn Bluetooth off and on again on the iPhone"))
  }

  // ------------------------------------------------------------ the listener stops asking

  function test_the_watch_runs_out_data() { return [{ tag: "page", show: open }, { tag: "settings", show: settings }] }
  function test_the_watch_runs_out(d) {
    app.status = Object.assign({}, app.status, { enabled: true, running: true, contacts: true })
    app.calls.connected = true
    app.calls.contacts = "not-allowed"
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    d.show()
    const limit = timer("watchLimit")
    verify(limit.running)
    compare(limit.interval, 600000)                               // what the listener said
    verify(sees("Waiting for your iPhone"))
    verify(!button("Check again"))
    limit.triggered()
    frame()
    compare(app.callSetup.current.id, "sync-contacts")
    verify(!sees("Waiting for your iPhone"))
    verify(sees("turn on Sync Contacts"))
    compare(app.calls.told.join(), "true,false")
    press("Check again")
    compare(app.calls.told.join(), "true,false,true")
    verify(sees("Waiting for your iPhone"))
    verify(!button("Check again"))
    verify(limit.running)
    lists(2)                                                      // switched on, on the iPhone
    verify(!limit.running)
    compare(app.calls.told.join(), "true,false,true,false")
  }

  // The listener asks the iPhone only while somebody can see the step that waits for it: every way of looking away
  // tells it to stop, at once, and stops the page's own clock for it. Looking again asks again.
  function test_the_watch_ends_with_who_looked_data() {
    const hide = v => () => { view.visible = v }
    const window = to => () => { win.Window.window.visibility = to }
    return [{ tag: "page: another page", show: open, away: () => { app.page = "home" }, back: () => { app.page = "calls" } },
            { tag: "page: the window is minimized", show: open, away: window(Window.Minimized), back: window(Window.Windowed) },
            { tag: "page: the window is hidden", show: open, away: window(Window.Hidden), back: window(Window.Windowed) },
            { tag: "settings: another section", show: settings, away: hide(false), back: hide(true) },
            { tag: "settings: the window is minimized", show: settings, away: window(Window.Minimized), back: window(Window.Windowed) },
            { tag: "settings: the window is hidden", show: settings, away: window(Window.Hidden), back: window(Window.Windowed) }]
  }
  function test_the_watch_ends_with_who_looked(d) {
    app.status = Object.assign({}, app.status, { enabled: true, running: true, contacts: true })
    app.calls.connected = true
    app.calls.contacts = "not-allowed"
    app.calls.phones = [{ id: "ag0", name: "P", audio: false, switching: false }]
    d.show()
    const limit = timer("watchLimit")
    compare(app.calls.told.join(), "true")
    verify(limit.running)
    try {
      d.away()
      tryCompare(app.callSetup, "watchable", false)
      compare(app.calls.told.join(), "true,false")
      verify(!limit.running)
      verify(!app.callSetup.wanted)                               // and nothing else of it runs: no socket, no clock
      verify(!timer("silent").running)
    } finally { d.back() }
    tryCompare(app.callSetup, "watchable", true)
    compare(app.calls.told.join(), "true,false,true")
    verify(limit.running)
  }

  // Over is over for who looked: coming back to the step asks again.
  function test_coming_back_starts_the_watch_again() {
    reach3()
    timer("watchLimit").triggered()
    frame()
    verify(button("Check again"))
    app.page = "home"
    app.page = "calls"
    frame()
    verify(!button("Check again"))
    verify(sees("Waiting for your iPhone"))
    compare(app.calls.told.join(), "true,false,true")
  }

  function test_a_listener_that_names_no_limit() {
    app.calls.seconds = 0
    reach3()
    verify(!timer("watchLimit").running)
    verify(sees("Waiting for your iPhone"))
  }

  // Whether the listener asks isn't known: the button is there at once, and nothing claims to wait.
  function test_the_watch_does_not_start() {
    app.calls.watchError = { code: "timeout", message: "Your iPhone didn't answer in time." }
    reach3()
    verify(button("Check again"))
    verify(!sees("Waiting for your iPhone"))
    compare(app.toasts.length, 0)
    app.calls.watchError = null
    press("Check again")
    verify(sees("Waiting for your iPhone"))
  }

  // ------------------------------------------------------------ Settings

  function test_the_same_steps_in_settings() {
    settings()
    verify(!sees("Contacts and recent calls"))
    app.callSetup.setEnabled(true); frame()
    verify(sees("Connect your iPhone"))
    verify(button("Open Bluetooth"))
    phone("paired")
    verify(sees("Alex's iPhone isn't connected"))
    phone("ready")
    verify(sees("Alex's iPhone is connected"))
    app.callSetup.setContacts(true)
    app.calls.contacts = "not-allowed"; frame()
    verify(sees("next to “omarchy”"))
    app.callSetup.notNow(); frame()                               // on the page. The switch here still has to explain itself
    verify(sees("next to “omarchy”"))
    lists(3)
    verify(!sees("next to “omarchy”"))
    app.callSetup.setContacts(false); frame()
    compare(app.callSetup.aside, true)                            // the page doesn't ask for it
  }

  function test_settings_announces_the_password() {
    missing()
    app.status = Object.assign({}, app.status, { enabled: true, running: true })
    app.calls.connected = true
    settings()
    phone("ready")
    verify(sees("you're asked for your password once"))
    verify(!button("Install"))                                    // calls work, nothing is missing yet
    app.installed(); app.callSetup.load(true); frame()
    verify(!sees("password"))
  }

  // "Not now" is about contacts: somebody who turns them on themselves is guided again.
  function test_settings_ends_not_now() {
    app.setSetting("callsContactsLater", true)
    app.status = Object.assign({}, app.status, { enabled: true, running: true })
    app.calls.connected = true
    settings()
    phone("ready")
    app.callSetup.setContacts(true)
    compare(app.setting("callsContactsLater", true), false)
  }

  // `calls status` fails: Settings says why, and its button reads it again.
  function test_the_status_cannot_be_read() {
    app.broken = { code: "failed", message: "The helper didn't answer." }
    settings()
    verify(sees("The helper didn't answer."))
    app.broken = null
    press("Try again")
    verify(!sees("The helper didn't answer."))
    app.callSetup.setEnabled(true); frame()
    verify(sees("Connect your iPhone"))
  }

  // No polling while hidden: with Settings open in a window nobody sees, nothing connects to the listener.
  function test_nothing_runs_behind_a_hidden_window() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true })
    settings()
    verify(app.callSetup.wanted)
    verify(timer("silent").running)
    view.visible = false
    verify(!app.callSetup.wanted)
    verify(!timer("silent").running)
    view.visible = true
    verify(app.callSetup.wanted)
    const window = win.Window.window
    try {
      window.visibility = Window.Minimized                        // the same, by the window
      tryVerify(() => !app.callSetup.wanted)
      verify(!timer("silent").running)
    } finally { window.visibility = Window.Windowed }
    tryVerify(() => app.callSetup.wanted)
  }
}
