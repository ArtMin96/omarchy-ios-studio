import QtQuick
import QtTest
import Quickshell
import "../components/settings"
import "../pages"
import "../services"

// Settings › Phone calls with real clicks (components/settings/CallsSection.qml with services/CallSetupService.qml), and
// the ways that lead to it on the Settings page: a link, and the fix of an error. `app` is the helper and the listener.
TestCase {
  id: test
  name: "CallsSettings"
  when: windowShown
  width: 900
  height: 700
  visible: true

  Component {
    id: appComponent
    QtObject {
      id: app
      property string page: "home"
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
        if (page !== "settings" || !test.view || typeof test.view.activated !== "function") return
        app.page = page
        test.view.activated(params || {})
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

      // ---- the helper: the `calls` commands answer when the test says so (slow), or with `refuses`
      property var status: ({ enabled: false, running: false, sound: "computer", contacts: false, requirements: [] })
      property var broken: null                                   // `calls status` can't be read
      property var refuses: null                                  // a switch that the helper refuses
      property var ran: []
      property int checked: 0
      property bool slow: false
      property var waiting: null
      property var cli: QtObject {
        function call(args, input, done, fail) {
          if (args[0] !== "calls") return
          app.ran = app.ran.concat([args.join(" ")])
          const a = args.slice(1).join(" ")
          const now = () => {
            if (app.refuses) return fail(app.refuses)
            const s = Object.assign({}, app.status)
            if (a === "enable" || a === "disable") { s.enabled = s.running = a === "enable"; app.calls.connected = s.enabled }
            if (a === "contacts --on" || a === "contacts --off") { s.contacts = a === "contacts --on"; app.calls.contacts = s.contacts ? "loading" : "off" }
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
        property var phones: []
        property var calls: []
        property string contacts: "off"
        property string sound: "computer"
        property var sounds: []                                   // what was asked for
        property var soundError: null
        property int book: 0
        property string folder: ""
        function request(cmd, cb) {}
        function connectPhone(cb) {}
        function watchContacts(on) {}
        function setSound(where, cb) { sounds = sounds.concat([where]); if (soundError) cb(false, soundError); else { sound = where; cb(true, null) } }
      }
      property var callSetup: CallSetupService { app: app }
      property var phoneBook: PhoneBook { svc: app.calls; active: false }
    }
  }
  Component { id: sectionComponent; CallsSection {} }
  Component { id: callsPageComponent; CallsPage { width: 900; height: 700 } }
  Component { id: pageComponent; SettingsPage { width: 900; height: 700 } }

  property var app
  property var view
  property var other                                              // a second page, over the first
  readonly property Item win: Window.window ? Window.window.contentItem : null

  function init() {
    failOnWarning(/activeFocusOnTab/)                             // Qt's, when a focused item is taken out of Tab's way
    Quickshell.started = []; app = createTemporaryObject(appComponent, test); view = null
  }
  function cleanup() { if (other) other.destroy(); if (view) view.destroy(); other = view = null; wait(0) }
  // Settings is opened, with the world as the test has made it.
  function section(width) {
    app.page = "settings"
    view = sectionComponent.createObject(test, { app: app, width: width || 700 })
    app.callSetup.load(true)
    frame()
  }
  function on() { app.status = Object.assign({}, app.status, { enabled: true, running: true }); app.calls.connected = true }
  function phone() { app.calls.iphone = "ready"; app.calls.iphoneName = "Alex's iPhone"; app.calls.phones = [{ id: "ag0", name: "Alex's iPhone", audio: false, switching: false }] }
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
  function click(item) {
    verify(item)
    const p = item.mapToItem(null, item.width / 2, item.height / 2)
    mouseMove(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
    frame()
  }
  function button(text) { return find(i => i.text === text && i.kind !== undefined) }
  // The row with that title, its switch, and one choice of its picker.
  function row(title) { return find(i => i.title === title && i.description !== undefined && i.noteLevel !== undefined) }
  function toggle(title) { const r = row(title); return r ? find(i => i.toggled !== undefined && i.trackWidth !== undefined, r) : null }
  function choice(title, label) { const r = row(title); return r ? find(i => i.text === label && i.kind === undefined && i.lineCount === 1, r) : null }
  function picker(title) { const r = row(title); return r ? find(i => i.picked !== undefined && i.options !== undefined, r) : null }
  readonly property string calls: "Show iPhone calls on this computer"
  readonly property string contacts: "Contacts and recent calls"
  readonly property string sound: "Sound of a call"

  // ------------------------------------------------------------ the switch

  function test_the_switch_turns_calls_on_and_off() {
    section()
    compare(toggle(calls).checked, false)
    compare(row(contacts), null)                                  // nothing about calls that are off
    compare(row(sound), null)
    app.slow = true
    click(toggle(calls))
    compare(app.ran.join(), "calls enable")
    compare(toggle(calls).busy, true)                             // until the helper has answered
    click(toggle(calls))                                          // and a second click does nothing meanwhile
    compare(app.ran.length, 1)
    app.waiting()
    frame()
    compare(toggle(calls).busy, false)
    compare(toggle(calls).checked, true)
    verify(row(contacts) && row(sound))

    click(toggle(calls))
    compare(app.ran.join(), "calls enable,calls disable")
    compare(toggle(calls).checked, true)                          // not before it is true
    app.waiting()
    frame()
    compare(toggle(calls).checked, false)
    compare(row(contacts), null)
    compare(app.toasts.length, 0)
  }
  // What it says then, and where: tst_calls_failures.qml.
  function test_a_switch_the_helper_refuses() {
    section()
    app.refuses = { code: "systemd", message: "The calls service couldn't be started." }
    click(toggle(calls))
    verify(sees("The calls service couldn't be started."))
    compare(app.toasts.length, 0)
    compare(toggle(calls).checked, false)
    compare(toggle(calls).busy, false)
    app.refuses = null
    click(toggle(calls))                                          // and it can be tried again
    compare(toggle(calls).checked, true)
  }
  // `calls enable` takes about 10 s when the listener fails at its start (systemd tries again first), and the switch
  // only moves when it is true. Meanwhile something turns beside it, in room that is always there: nothing else moves.
  function test_a_switch_that_takes_long_shows_that_it_works_data() {
    return [{ tag: "calls", title: calls, on: false }, { tag: "contacts", title: contacts, on: true }]
  }
  function test_a_switch_that_takes_long_shows_that_it_works(d) {
    if (d.on) { on(); phone() }
    section()
    const turning = () => find(i => i.lineWidth !== undefined && i.running === true, row(d.title))
    const place = () => { const t = toggle(d.title), p = t.mapToItem(view, 0, 0), r = row(d.title); return [p.x, p.y, r.height].join() }
    compare(turning(), null)
    const before = place()
    app.slow = true
    click(toggle(d.title))
    compare(toggle(d.title).busy, true)
    const spinner = turning()
    verify(spinner, "something turns in the row")
    compare(place(), before)
    const s = spinner.mapToItem(view, 0, 0), t = toggle(d.title).mapToItem(view, 0, 0)
    verify(s.x + spinner.width <= t.x, "beside the switch, not on it")
    fuzzyCompare(s.y + spinner.height / 2, t.y + toggle(d.title).height / 2, 0.51)
    app.waiting()
    frame()
    compare(turning(), null)
    compare(place().split(",").slice(0, 2), before.split(",").slice(0, 2))        // the row itself may have got rows below it
  }
  // Space and Enter do what a click does.
  function test_the_switch_by_keyboard() {
    section()
    toggle(calls).forceActiveFocus()
    keyClick(Qt.Key_Space)
    compare(app.ran.join(), "calls enable")
    compare(toggle(calls).checked, true)
  }
  // The user is still at the switch while the helper works: it keeps the focus and its ring, its keys do nothing
  // meanwhile, and Space works again when it is done.
  function test_the_switch_keeps_the_focus_while_it_works() {
    section()
    app.slow = true
    const s = toggle(calls)
    s.forceActiveFocus()
    keyClick(Qt.Key_Space)
    compare(app.ran.join(), "calls enable")
    compare(s.interactive, false)
    compare(s.activeFocus, true)
    keyClick(Qt.Key_Space)
    keyClick(Qt.Key_Return)
    compare(app.ran.length, 1)
    app.waiting()
    frame()
    compare(s.checked, true)
    compare(s.activeFocus, true)
    app.slow = false
    keyClick(Qt.Key_Space)
    compare(app.ran.join(), "calls enable,calls disable")
    compare(s.checked, false)
  }
  // A switch that can't be used right now isn't in Tab's way and takes no key, also when it had the focus before.
  // One that is left while it can't be used is out of Tab's way until it can be used again.
  function test_a_switch_that_cant_be_used_is_out_of_tabs_way() {
    on(); phone()
    section()
    app.slow = true
    const s = toggle(calls), c = toggle(contacts)
    let toggled = 0
    s.toggled.connect(() => toggled++)
    s.forceActiveFocus()
    click(c)                                                      // the other switch works now: one thing at a time
    compare(app.ran.join(), "calls contacts --on")
    compare(s.interactive, false)
    compare(s.activeFocus, true)
    keyClick(Qt.Key_Space)
    compare(toggled, 0)
    keyClick(Qt.Key_Tab)                                          // on to what can be used: not to the busy switch
    compare(s.activeFocus, false)
    compare(c.activeFocus, false)
    compare(s.activeFocusOnTab, false)
    compare(c.activeFocusOnTab, false)
    app.waiting()
    frame()
    compare(s.activeFocusOnTab, true)
    compare(c.activeFocusOnTab, true)
    keyClick(Qt.Key_Backtab)
    compare(c.activeFocus, true)
  }

  // ------------------------------------------------------------ contacts

  function test_the_contacts_switch() {
    on(); phone()
    section()
    compare(toggle(contacts).checked, false)
    app.slow = true
    click(toggle(contacts))
    compare(app.ran.join(), "calls contacts --on")
    compare(toggle(contacts).busy, true)
    compare(toggle(calls).interactive, false)                     // one thing at a time
    app.waiting()
    frame()
    compare(toggle(contacts).checked, true)
    compare(toggle(contacts).busy, false)
    app.slow = false
    click(toggle(contacts))
    compare(app.ran.join(), "calls contacts --on,calls contacts --off")
    compare(toggle(contacts).checked, false)
    compare(app.setting("callsContactsLater", false), true)       // the Calls page doesn't ask for what was just switched off
  }
  // The package that reading contacts needs is installed by the same click: one password.
  function test_the_contacts_switch_installs_what_it_needs() {
    on(); phone()
    app.status = Object.assign({}, app.status, { requirements: [{ id: "obex", ok: false, message: "x", fix: { label: "Install", action: "contacts-install" } }] })
    section()
    verify(sees("you're asked for your password once"))
    click(toggle(contacts))
    compare(Quickshell.started.length, 1)
    compare(Quickshell.started[0].command.slice(1).join(" "), "calls contacts --install")
    compare(toggle(contacts).busy, true)
    Quickshell.started[0].stdout.read(JSON.stringify({ event: "done", ok: true, data: Object.assign({}, app.status, { requirements: [] }) }))
    Quickshell.started[0].end(0)
    frame()
    compare(toggle(contacts).busy, false)
    verify(!sees("password"))
  }

  // ------------------------------------------------------------ where the sound of a call goes

  function test_the_sound_of_a_call() {
    on(); phone()
    section()
    compare(picker(sound).value, "computer")
    click(choice(sound, "This computer"))                         // what it is already: nothing is sent
    compare(app.calls.sounds.length, 0)
    click(choice(sound, "iPhone"))
    compare(app.calls.sounds.join(), "iphone")
    compare(picker(sound).value, "iphone")
    app.calls.soundError = { code: "busy", message: "Not during a call." }
    click(choice(sound, "This computer"))
    compare(app.toasts.join(), "Not during a call.")
    compare(picker(sound).value, "iphone")                        // what the listener has, not what was clicked
  }
  // Without the listener nothing can be chosen: it shows what was saved.
  function test_the_sound_without_the_listener() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true, sound: "iphone" })
    section()
    compare(picker(sound).value, "iphone")
    compare(picker(sound).enabled, false)
    click(choice(sound, "This computer"))
    compare(app.calls.sounds.length, 0)
  }

  // ------------------------------------------------------------ when it can't be checked, and the two small buttons

  function test_the_status_cant_be_read() {
    app.broken = { code: "helper-timeout", message: "The helper took too long to answer.", fix: { label: "Open Setup", page: "setup", action: "tools" } }
    section()
    verify(sees("The helper took too long to answer."))
    compare(toggle(calls).busy, true)                             // nobody knows whether it is on
    click(toggle(calls))
    compare(app.ran.length, 0)
    click(button("Open Setup"))
    compare(app.went.join(), "setup tools")
    app.broken = null
    click(find(i => i.tooltip === "Check again"))
    verify(!sees("The helper took too long to answer."))
    compare(toggle(calls).busy, false)
  }
  function test_a_status_that_cant_be_read_can_be_tried_again() {
    app.broken = { code: "failed", message: "Phone calls couldn't be checked." }
    section()
    const before = app.checked
    click(button("Try again"))
    compare(app.checked, before + 1)
  }
  function test_help_and_check_again() {
    section()
    click(find(i => i.tooltip === "How it works, and what is sent where"))
    compare(app.opened.join(), "/x/docs/features/calls.md")
    const before = app.checked
    click(find(i => i.tooltip === "Check again"))
    compare(app.checked, before + 1)
  }

  // ------------------------------------------------------------ a narrow window
  // Nothing reaches out of the card, no control is squeezed, and every line of text is whole.
  function test_the_section_in_a_narrow_window_data() { return [{ tag: "wide", width: 700 }, { tag: "narrow", width: 440 }] }
  function test_the_section_in_a_narrow_window(d) {
    on(); phone()
    app.calls.contacts = "not-allowed"
    app.status = Object.assign({}, app.status, { contacts: true })
    section(d.width)
    verify(sees("Share your contacts from the iPhone"))
    const right = view.mapToItem(null, view.width, 0).x
    const check = item => {
      for (const k of item.children) {
        if (!k.visible) continue
        const edge = k.mapToItem(null, k.width, 0).x
        if (k.toggled !== undefined || k.picked !== undefined || k.kind !== undefined) {
          verify(edge <= right + 0.5, "a control ends at " + edge + ", the card at " + right)
          verify(k.width >= k.implicitWidth, "a control is " + k.width + " wide and needs " + k.implicitWidth)
        }
        if (typeof k.text === "string" && k.lineCount !== undefined && k.text !== "") {
          compare(k.truncated, false, k.text)
          verify(edge <= right + 0.5, k.text)
        }
        check(k)
      }
    }
    check(view)
    click(toggle(contacts))                                       // and the switches still take a click there
    compare(app.ran.join(), "calls contacts --off")
  }

  // ------------------------------------------------------------ the ways to the section on the Settings page

  function settings() { app.page = "settings"; view = pageComponent.createObject(test, { app: app }); frame() }
  function card() { return find(i => i.title === "Phone calls" && i.contentSpacing !== undefined) }
  // How far the section is below the top of what is shown: the page's section gap when it was brought there.
  function below() { return card().mapToItem(view.flickable, 0, 0).y }
  function test_a_link_or_a_fix_shows_the_section_data() {
    return [{ tag: "section", params: { section: "calls" }, shown: true },
            { tag: "settings:calls", params: { tab: "calls" }, shown: true },
            { tag: "a fix with action calls", params: { label: "Open Settings", page: "settings", action: "calls" }, shown: true },
            { tag: "a fix with a longer action", params: { label: "Open Settings", page: "settings", action: "calls-contacts" }, shown: true },
            { tag: "a fix with step calls", params: { label: "Open Settings", page: "settings", step: "calls" }, shown: true },
            { tag: "the fix of an install that failed", params: { label: "Try again", page: "settings", action: "contacts-install" }, shown: true },
            { tag: "another section", params: { section: "editor" }, shown: false },
            { tag: "another action", params: { action: "recalls" }, shown: false },
            { tag: "nothing", params: {}, shown: false }]
  }
  function test_a_link_or_a_fix_shows_the_section(d) {
    settings()
    const gap = view.spacing
    verify(below() > view.flickable.height / 2, "the section starts far down: " + below())
    view.activated(d.params)
    if (d.shown) tryVerify(() => Math.abs(below() - gap) < 1, 5000, "the section is " + below() + " below the top")
    else { wait(0); compare(view.wantsCalls(d.params), false) }
    compare(app.ran.length, 0)                                    // a link shows the section: it switches nothing
    compare(toggle(calls).checked, false)
  }
  // From the helper's error to the switch: `calls status` fails with an error that leads back to Settings › Phone calls
  // (the fix of helper/iosstudio/features/calls/unit.py, SETTINGS). The Calls page shows it with that button, and the
  // button opens Settings at the section. It switches nothing.
  function test_the_fix_of_a_calls_error_opens_the_section() {
    app.broken = { code: "systemd-timeout", message: "The system didn't answer in time. It may be busy: wait a moment, then try again.",
                   fix: { label: "Open Settings", page: "settings", section: "calls" } }
    settings()
    verify(below() > view.flickable.height / 2, "the section starts far down: " + below())
    app.page = "calls"
    other = callsPageComponent.createObject(test, { app: app })
    frame()
    verify(sees("Couldn't check phone calls") && sees("The system didn't answer in time."))
    click(button("Open Settings"))
    compare(app.went.join(), "settings ")
    compare(app.page, "settings")
    tryVerify(() => Math.abs(below() - view.spacing) < 1, 5000, "the section is " + below() + " below the top")
    compare(app.ran.length, 0)
  }
}
