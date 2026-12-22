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
            if (a === "contacts --on" || a === "contacts --off") {
              s.contacts = a === "contacts --on"; app.status = s
              app.calls.contacts = !s.contacts ? "off" : app.missing ? "unavailable" : "loading"
            }
            done(app.status)
          }
          if (app.slow) app.waiting = { done: now, fail: fail }
          else now()
        }
        function fetcher(args) { return (done, fail) => done(app.status) }
      }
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
        property var connecting: null
        property var dialled: []
        function up(on) { connected = on }
        function connectPhone(cb) { connecting = cb }
        function watchContacts(on) { if (connected || !on) told = told.concat([on]) }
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
    verify(app.calls.connecting)
    verify(app.callSetup.acting)
    phone("ready")
    app.calls.connecting(true, null)
    compare(step(), "3 contacts-off")
    compare(app.toasts.length, 0)
  }
  function phone_ready_before(how) { app.calls.iphone = how; app.calls.iphoneName = "Alex's iPhone"; open() }

  function test_connecting_failed() {
    phone_ready_before("paired")
    press("Turn on phone calls")
    press("Connect")
    app.calls.connecting(false, { code: "timeout", message: "Your iPhone didn't answer." })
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
}
