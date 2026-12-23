import QtQuick
import QtTest
import Quickshell
import "../components/settings"
import "../pages"
import "../services"

// A switch of Settings › Phone calls or a step's button of the Calls page that the helper refuses: the error is said
// where the user is looking, beside the control that failed, with the button it has there. `app` is the helper and the
// listener; the errors are the helper's own (helper/iosstudio/features/calls/unit.py, contacts.py).
TestCase {
  id: test
  name: "CallsFailures"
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
      property string home: "/home/me"
      property string repoPath: "/x"
      property string helperPath: "/x/bin/iosstudio-helper"
      property string configDir: "/home/me/.config/ios-studio"
      property string stateDir: "/home/me/.local/state/ios-studio"
      property string version: "0"
      property bool shortcutsOpen: false
      property var toasts: []
      property var opened: []
      property var went: []
      function toast(text) { toasts = toasts.concat([text]) }
      function toastError(e) { toast(e.message) }
      function openPath(path) { opened = opened.concat([path]) }
      // To Settings as shell.qml does it: the page that is there gets the params.
      function nav(page, params) {
        went = went.concat([page + " " + (params && params.action || "")])
        if (page !== "settings" || !test.other || typeof test.other.activated !== "function") return
        app.page = page
        test.other.activated(params || {})
      }
      function confirm(o) {}
      function copyText(t) {}
      property var settings: ({})
      function setting(key, fallback) { return settings[key] === undefined ? fallback : settings[key] }
      function setSetting(key, value) { settings = Object.assign({}, settings, { [key]: value }) }
      property var projects: QtObject {
        property var defaultRoots: []
        property var editorInfo: ({ editors: [] })
        property bool editorInfoLoading: false
        function loadEditors() {}
        function refresh() {}
        function pickFolder(start, done, fail) {}
      }
      property var device: QtObject { property var devices: [] }
      property var toolchain: QtObject { property string channel: "tested"; property bool applying: false; function setChannel(v) {} }

      // ---- the helper. A `calls` command answers when the test says so (slow), and with `refuses` when that is set:
      // the error, and `refuses.status` is what `calls status` says afterwards (a switch that got half-way).
      property var status: ({ enabled: false, running: false, sound: "computer", contacts: false, requirements: [] })
      property var broken: null                                   // `calls status` can't be read
      property var refuses: null
      property var ran: []
      property int checked: 0
      property bool slow: false
      property var waiting: null
      readonly property bool missing: status.requirements.some(r => r.id === "obex" && !r.ok)
      property var cli: QtObject {
        function call(args, input, done, fail) {
          if (args[0] !== "calls") return
          app.ran = app.ran.concat([args.join(" ")])
          const a = args.slice(1).join(" ")
          const now = () => {
            if (app.refuses) {
              const e = Object.assign({}, app.refuses)
              if (e.status) app.status = e.status
              delete e.status
              return fail(e)
            }
            const s = Object.assign({}, app.status)
            if (a === "enable" || a === "disable") { s.enabled = s.running = a === "enable"; app.calls.connected = s.enabled }
            if (a === "contacts --on" || a === "contacts --off") {
              s.contacts = a === "contacts --on"
              if (!app.calls.deaf) app.calls.contacts = !s.contacts ? "off" : app.missing ? "unavailable" : "loading"
            }
            app.status = s
            done(s)
          }
          if (app.slow) app.waiting = now
          else now()
        }
        function fetcher(args) {
          if (args[0] === "calls") return (done, fail) => { app.checked++; app.broken ? fail(app.broken) : done(app.status) }
          if (args.join(" ") === "app status") return (done, fail) => done({ keybinding: { bound: false, key: "", conflicts: [] }, windowRule: { mode: "tile" }, opaque: true })
          if (args.join(" ") === "app about") return (done, fail) => done({ commit: "abc", omarchy: "4", quickshell: "0.2" })
          return (done, fail) => done({ agents: [], clients: [], editors: [] })
        }
      }

      // ---- the listener
      property var calls: QtObject {
        property bool connected: false
        property string serviceState: "ready"
        property string computer: "omarchy"
        property string iphone: "none"
        property string iphoneName: ""
        property bool connecting: true
        property var phones: []
        property var calls: []
        property string contacts: "off"
        property bool deaf: false                                 // it doesn't take what the helper tells it
        property string sound: "computer"
        property int book: 0
        property string folder: ""
        function request(cmd, cb) { if (cb) cb(true, null, cmd.cmd === "photo" ? { path: "" } : { total: 0, items: [] }) }
        function connectPhone(cb) {}
        function watchContacts(on, cb) { if (on && cb) cb(connected, null, { seconds: 600 }) }
        function setSound(where, cb) {}
        function dial(phone, number, cb) {}
      }
      property var callSetup: CallSetupService { app: app }
      property var phoneBook: PhoneBook { svc: app.calls; active: false }
    }
  }
  Component { id: sectionComponent; CallsSection {} }
  Component { id: callsPageComponent; CallsPage { width: 1000; height: 760 } }
  Component { id: settingsPageComponent; SettingsPage { width: 1000; height: 760 } }

  property var app
  property var view
  property var other                                              // the Settings page, under the Calls page
  readonly property Item win: Window.window ? Window.window.contentItem : null

  function init() { Quickshell.started = []; app = createTemporaryObject(appComponent, test); view = other = null }
  function cleanup() { if (view) view.destroy(); if (other) other.destroy(); view = other = null; wait(0) }
  function section(width) {
    app.page = "settings"
    view = sectionComponent.createObject(test, { app: app, width: width || 700 })
    app.callSetup.load(true)
    frame()
  }
  function page(width) { app.page = "calls"; view = callsPageComponent.createObject(test, Object.assign({ app: app }, width ? { width: width } : {})); frame() }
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
  function text(part, from) { return find(i => typeof i.text === "string" && i.lineCount !== undefined && i.text.includes(part), from) }
  function sees(part) { return text(part) !== null }
  function button(label, from) { return find(i => i.text === label && i.kind !== undefined, from) }
  function click(item) {
    verify(item, "something to click")
    const p = item.mapToItem(null, item.width / 2, item.height / 2)
    mouseMove(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
    frame()
  }
  // Every solid button on screen.
  function primaries(from) {
    let out = []
    const kids = (from || win).children
    for (let i = 0; i < kids.length; i++) {
      if (!kids[i].visible || kids[i].opacity === 0) continue
      if (kids[i].kind === "primary" && typeof kids[i].text === "string") out.push(kids[i])
      else out = out.concat(primaries(kids[i]))
    }
    return out
  }
  function press(label) { frame(); const b = button(label); verify(b, "a button " + label); click(b) }
  function row(title) { return find(i => i.title === title && i.description !== undefined && i.noteLevel !== undefined) }
  function toggle(title) { const r = row(title); return r ? find(i => i.toggled !== undefined && i.trackWidth !== undefined, r) : null }
  // The strip that says what didn't work: not the one at the top of the section, which is about `calls status`.
  function strip() { return find(i => i.banner === true && i.showRetry === false && i.runFix !== undefined) }
  function topOf(item) { return item.mapToItem(null, 0, 0).y }
  function bottomOf(item) { return item.mapToItem(null, 0, item.height).y }
  function step() { const g = app.callSetup.guide; return g ? g.step + " " + g.id : "none" }
  readonly property string calls: "Show iPhone calls on this computer"
  readonly property string contacts: "Contacts and recent calls"
  readonly property string sound: "Sound of a call"

  // The helper's errors, as it sends them.
  readonly property var here: ({ label: "Open Settings", page: "settings", section: "calls" })
  readonly property var noStart: ({ code: "systemd", message: "The background service for calls didn't start.", fix: here, detail: "Job failed." })
  readonly property var noStop: ({ code: "systemd", message: "Couldn't turn off phone calls.", fix: here })
  readonly property var notTold: ({ code: "not-told", message: "The background service for calls didn't take the change. Turn phone calls off and on again.", fix: here })
  readonly property var noPackage: ({ code: "not-installed", message: "The package bluez-obex was installed, but its service isn't there.",
                                      fix: { label: "Try again", page: "settings", action: "contacts-install" } })
  function on() { app.status = Object.assign({}, app.status, { enabled: true, running: true }); app.calls.connected = true }
  function phone() { app.calls.iphone = "ready"; app.calls.iphoneName = "Alex's iPhone"; app.calls.phones = [{ id: "ag0", name: "Alex's iPhone", audio: false, switching: false }] }
  function needsPackage() { app.status = Object.assign({}, app.status, { requirements: [{ id: "obex", ok: false, message: "x", fix: { label: "Install", action: "contacts-install" } }] }) }
  function installFails(i, error) {
    Quickshell.started[i].stdout.read(JSON.stringify({ event: "done", ok: false, error: error }))
    Quickshell.started[i].end(1)
    frame()
  }

  // ------------------------------------------------------------ Settings › Phone calls

  // The message is under the switch that failed and above the next one. Its fix leads to this very section, so it is no
  // button here: the switch above the message is the way to try again.
  function test_a_switch_that_fails_says_why_under_it_data() {
    return [{ tag: "calls on", title: calls, error: noStart, was: false, next: "" },
            { tag: "calls off", title: calls, error: noStop, was: true, next: contacts },
            { tag: "contacts on", title: contacts, error: notTold, was: false, next: sound },
            { tag: "contacts off", title: contacts, error: notTold, was: true, next: sound }]
  }
  function test_a_switch_that_fails_says_why_under_it(d) {
    if (d.title === contacts || d.was) { on(); phone() }
    if (d.title === contacts && d.was) { app.status = Object.assign({}, app.status, { contacts: true }); app.calls.contacts = "ready" }
    section()
    compare(toggle(d.title).checked, d.was)
    compare(strip(), null)
    app.refuses = d.error
    click(toggle(d.title))
    compare(app.toasts.length, 0)                                 // not somewhere else on the screen, and gone after a moment
    const said = strip()
    verify(said, "the strip")
    verify(text(d.error.message, said), "it says why")
    verify(topOf(said) >= bottomOf(row(d.title)) - 0.5, "under its switch")
    if (d.next !== "") verify(bottomOf(said) < topOf(row(d.next)), "above the next one")
    const left = view.mapToItem(null, 0, 0).x
    verify(said.mapToItem(null, 0, 0).x >= left && said.mapToItem(null, said.width, 0).x <= left + view.width)
    compare(button("Open Settings"), null)
    compare(button("Try again"), null)
    compare(toggle(d.title).checked, d.was)                       // the switch says what is true
    compare(toggle(d.title).busy, false)
    compare(app.went.length, 0)
  }

  // Trying again takes the message away at once: it was about the last try.
  function test_the_message_goes_with_the_next_try() {
    section()
    app.refuses = noStart
    click(toggle(calls))
    verify(sees(noStart.message))
    app.refuses = null
    app.slow = true
    click(toggle(calls))
    verify(!sees(noStart.message))
    compare(toggle(calls).busy, true)
    app.waiting()
    frame()
    compare(toggle(calls).checked, true)
    compare(strip(), null)
  }

  // The other switch is a try of its own too.
  function test_the_message_goes_with_another_switch() {
    on(); phone()
    section()
    app.refuses = notTold
    click(toggle(contacts))
    verify(sees(notTold.message))
    app.refuses = null
    click(toggle(calls))                                          // "Turn phone calls off and on again."
    compare(app.ran.join(), "calls contacts --on,calls disable")
    compare(strip(), null)
  }

  // Half-way: switched on, and the listener didn't start. The message stays while that is so, and goes when it runs.
  function test_a_failure_is_over_when_it_came_true_another_way() {
    section()
    app.refuses = Object.assign({ status: Object.assign({}, app.status, { enabled: true, running: false }) }, noStart)
    click(toggle(calls))
    compare(toggle(calls).checked, true)
    verify(sees(noStart.message))
    app.callSetup.load(true)                                      // looked again: nothing has changed
    frame()
    verify(sees(noStart.message))
    app.calls.connected = true                                    // systemd's next try worked
    frame()
    compare(strip(), null)
    app.calls.connected = false                                   // and what breaks later is another story
    frame()
    compare(strip(), null)
  }

  // A fix that leads somewhere else is a button, as everywhere in the app.
  function test_a_fix_that_leads_elsewhere_is_a_button() {
    section()
    app.refuses = { code: "helper-timeout", message: "The helper took too long to answer.", fix: { label: "Open Setup", page: "setup", action: "tools" } }
    click(toggle(calls))
    verify(sees("The helper took too long to answer."))
    compare(button("Open Setup", strip()).kind, "primary")        // the section has no solid button of its own
    click(button("Open Setup", strip()))
    compare(app.went.join(), "setup tools")
  }

  // An error without a fix is its message.
  function test_an_error_without_a_fix() {
    section()
    app.refuses = { code: "no-systemd", message: "Phone calls need systemd to wait for calls in the background, and this computer doesn't have it. They can't be turned on here." }
    click(toggle(calls))
    verify(sees("They can't be turned on here."))
    compare(find(i => i.kind !== undefined && i.text !== "", strip()), null)
  }

  // The switch itself couldn't be read (`calls status`): that strip, at the top, doesn't offer the way here either. It
  // has "Try again", which reads it again.
  function test_the_status_error_has_no_button_that_leads_here() {
    app.broken = { code: "systemd-timeout", message: "The system didn't answer in time.", fix: here }
    section()
    verify(sees("The system didn't answer in time."))
    compare(button("Open Settings"), null)
    const before = app.checked
    click(button("Try again"))
    compare(app.checked, before + 1)
    compare(app.went.length, 0)
  }

  // Somebody who went elsewhere while the helper worked is told there, and finds it at the switch when they come back.
  function test_told_elsewhere_when_nobody_looks() {
    section()
    app.slow = true
    app.refuses = noStart
    click(toggle(calls))
    view.visible = false                                          // another page
    compare(app.callSetup.shown, false)
    app.waiting()
    compare(app.toasts.join(), noStart.message)
    view.visible = true
    frame()
    verify(sees(noStart.message))
    compare(app.toasts.length, 1)
  }

  // ---- the package for contacts

  // The step under the switch has "Install": the error's "Try again" would be a second button for the same thing.
  function test_an_install_that_fails_data() { return [{ tag: "wide", width: 700 }, { tag: "narrow", width: 440 }] }
  function test_an_install_that_fails(d) {
    on(); phone(); needsPackage()
    section(d.width)
    click(toggle(contacts))
    compare(Quickshell.started.length, 1)
    installFails(0, noPackage)
    compare(app.toasts.length, 0)
    verify(sees(noPackage.message))
    compare(button("Try again"), null)
    verify(topOf(strip()) >= bottomOf(button("Install")), "under the step with its button")
    verify(bottomOf(strip()) < topOf(row(sound)))
    click(button("Install"))
    compare(Quickshell.started.length, 2)
    compare(strip(), null)                                        // a new try
    compare(app.went.length, 0)
  }
  // Without that step (the listener hasn't said that the package is what it lacks), the error's own button tries again,
  // here: it leads nowhere.
  function test_try_again_installs_again_where_the_user_is() {
    on(); phone(); needsPackage()
    app.calls.deaf = true
    section()
    click(toggle(contacts))
    installFails(0, noPackage)
    compare(button("Install"), null)
    click(button("Try again", strip()))
    compare(Quickshell.started.length, 2)
    compare(Quickshell.started[1].command.slice(1).join(" "), "calls contacts --install")
    compare(app.went.length, 0)
    compare(strip(), null)
  }
  // A password that wasn't given is no error: the user knows.
  function test_a_refused_password_says_nothing() {
    on(); phone(); needsPackage()
    section()
    click(toggle(contacts))
    installFails(0, { code: "cancelled", message: "Cancelled." })
    compare(strip(), null)
    compare(app.toasts.length, 0)
  }

  // ---- nothing is squeezed or cut in a narrow section, with one button or none
  function test_the_strip_in_a_narrow_section_data() {
    return [{ tag: "no button, wide", width: 700, error: notTold, button: "" }, { tag: "no button, narrow", width: 440, error: notTold, button: "" },
            { tag: "a button, narrow", width: 440, button: "Open Setup",
              error: { code: "helper-timeout", message: "The helper took too long to answer. It may be busy with something else.", fix: { label: "Open Setup", page: "setup" } } }]
  }
  function test_the_strip_in_a_narrow_section(d) {
    on(); phone()
    section(d.width)
    app.refuses = d.error
    click(toggle(contacts))
    const said = strip(), words = text(d.error.message, said)
    verify(words)
    compare(words.truncated, false)
    const left = view.mapToItem(null, 0, 0).x, right = left + view.width
    verify(words.mapToItem(null, 0, 0).x > left && words.mapToItem(null, words.width, 0).x <= right)
    verify(words.width >= 150, "the message keeps room: " + words.width)
    if (d.button !== "") {
      const b = button(d.button, said)
      verify(b.mapToItem(null, b.width, 0).x <= right && b.width >= b.implicitWidth)
    }
    // As far from the row above as from the line of the row below: a row's own padding.
    fuzzyCompare(topOf(said) - bottomOf(text("They stay in this computer's memory only")), row(sound)._top, 0.51)
    fuzzyCompare(topOf(row(sound)) - bottomOf(said), row(sound)._top, 0.51)
  }

  // ------------------------------------------------------------ the Calls page

  // Under the step's button, in the step's column. "Open Settings" is a way on from here: the section has "Check again",
  // the other switch and what the service says.
  function test_a_step_that_fails_says_why_under_its_button_data() {
    return [{ tag: "turn on", label: "Turn on phone calls", error: noStart, step: "1 off", make: () => {} },
            { tag: "show contacts", label: "Show contacts", error: notTold, step: "3 contacts-off", make: () => { on(); phone() } },
            { tag: "read again", label: "Try again", error: notTold, step: "3 contacts-failed",
              make: () => { on(); phone(); app.status = Object.assign({}, app.status, { contacts: true }); app.calls.contacts = "unavailable" } }]
  }
  function test_a_step_that_fails_says_why_under_its_button(d) {
    d.make()
    page()
    compare(step(), d.step)
    compare(strip(), null)
    app.refuses = d.error
    press(d.label)
    compare(app.toasts.length, 0)
    compare(step(), d.step)
    const said = strip(), b = button(d.label)
    verify(said && text(d.error.message, said))
    verify(topOf(said) > bottomOf(b), "under the button")
    const title = find(i => i.text === app.callSetup.guide.title && i.lineCount !== undefined)
    fuzzyCompare(said.mapToItem(null, said.width / 2, 0).x, title.mapToItem(null, title.width / 2, 0).x, 0.51)   // in the step's column
    verify(bottomOf(said) <= bottomOf(view))
    compare(b.busy, false)
    // One solid button: the step's own. The error's is the quieter one, and still a button.
    compare(b.kind, "primary")
    compare(button("Open Settings", said).kind, "secondary")
    compare(primaries().length, 1)
    app.refuses = null
    press(d.label)                                                // and the step's own button tries again
    compare(strip(), null)
  }

  // "Start it again" is one command (`calls restart`): what it fails with is about starting, and calls stay on.
  function test_starting_again_fails() {
    app.status = Object.assign({}, app.status, { enabled: true, running: false })
    page()
    findChild(app.callSetup, "silent").triggered()
    frame()
    compare(step(), "1 listener")
    app.refuses = noStart
    press("Start it again")
    compare(app.ran.join(), "calls restart")
    verify(sees(noStart.message))
    compare(step(), "1 listener")                                 // still on: the same step, with its button
    compare(button("Start it again").busy, false)
    compare(app.toasts.length, 0)
  }

  // From the page's error to the switch, and there the same message without the button that led there.
  function test_open_settings_leads_to_the_switch() {
    other = settingsPageComponent.createObject(test, { app: app })
    page()
    app.refuses = noStart
    press("Turn on phone calls")
    click(button("Open Settings", strip()))
    compare(app.went.join(), "settings ")
    compare(app.page, "settings")
    view.destroy(); view = other; other = null
    frame()
    const card = find(i => i.title === "Phone calls" && i.contentSpacing !== undefined)
    tryVerify(() => Math.abs(card.mapToItem(view.flickable, 0, 0).y - view.spacing) < 1, 5000, "the section is at the top")
    verify(sees(noStart.message))
    compare(button("Open Settings"), null)
    compare(app.ran.join(), "calls enable")                       // the way there switched nothing
  }

  // What failed at another step isn't this step's: the page has no button that turns anything off.
  function test_only_at_the_step_it_belongs_to() {
    on(); phone()
    page()
    app.refuses = notTold
    press("Show contacts")
    verify(sees(notTold.message))
    app.calls.phones = []; app.calls.iphone = "paired"            // the iPhone went away
    frame()
    compare(step(), "2 paired")
    compare(strip(), null)
    phone()
    frame()
    compare(step(), "3 contacts-off")
    verify(sees(notTold.message))                                 // still what the last try said
  }

  // "Check again" that can't check.
  function test_checking_again_fails() {
    app.status = Object.assign({}, app.status, { requirements: [{ id: "bluetooth", ok: false, message: "This computer has no Bluetooth, or its adapter isn't working.", fix: null }] })
    page()
    compare(step(), "1 bluetooth")
    app.broken = { code: "helper-timeout", message: "The helper took too long to answer.", fix: { label: "Open Setup", page: "setup", action: "tools" } }
    press("Check again")
    compare(app.toasts.length, 0)
    verify(sees("The helper took too long to answer."))
    compare(step(), "1 bluetooth")
    compare(button("Check again").busy, false)
    click(button("Open Setup", strip()))
    compare(app.went.join(), "setup tools")
    app.broken = null
    app.callSetup.load(true)                                      // read again, by anything
    frame()
    compare(strip(), null)
  }

  // The package, from the page: "Install" is the step's button, so the error brings no second one.
  function test_an_install_that_fails_on_the_page() {
    on(); phone(); needsPackage()
    page()
    press("Show contacts")
    installFails(0, noPackage)
    compare(step(), "3 obex")
    verify(sees(noPackage.message))
    compare(button("Try again"), null)
    verify(topOf(strip()) > bottomOf(button("Install")))
    compare(app.toasts.length, 0)
    press("Install")
    compare(Quickshell.started.length, 2)
    compare(strip(), null)
  }

  // In the narrowest window the strip stays in the step's column, with its words whole and its button in it.
  function test_the_strip_in_a_narrow_window() {
    on(); phone()
    page(500)                                                     // a window 560 wide, beside the sidebar's icons
    app.refuses = notTold
    press("Show contacts")
    const said = strip(), words = text(notTold.message, said), b = button("Open Settings", said)
    compare(words.truncated, false)
    const left = view.mapToItem(null, 0, 0).x, right = left + view.width
    verify(said.mapToItem(null, 0, 0).x >= left && said.mapToItem(null, said.width, 0).x <= right)
    verify(b.mapToItem(null, b.width, 0).x <= said.mapToItem(null, said.width, 0).x && b.width >= b.implicitWidth)
    verify(words.width >= 150, "the message keeps room: " + words.width)
  }
}
