import QtQuick
import QtTest
import Quickshell
import "../pages"
import "../services"

// pages/CallsPage.qml in the states that aren't the ordinary day, with the real services/CallSetupService.qml: nothing is
// known yet, `calls status` can't be read, an empty list, a slow one, the last word of the setup. `app` is the helper
// and the listener; a test says when each of them answers, and no test waits for a time to pass.
TestCase {
  id: test
  name: "CallsPageStates"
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
      property var went: []                                       // nav(): "setup swift"
      function toast(text) { toasts = toasts.concat([text]) }
      function toastError(e) { toast(e.message) }
      function nav(page, params) { went = went.concat([page + " " + (params && params.step || "")]) }
      property var settings: ({})
      function setting(key, fallback) { return settings[key] === undefined ? fallback : settings[key] }
      function setSetting(key, value) { settings = Object.assign({}, settings, { [key]: value }) }

      // ---- the helper: `calls status` answers when the test says so (hold), with `status` or with `broken`
      property var status: ({ enabled: true, running: true, sound: "computer", contacts: true, requirements: [] })
      property var broken: null
      property bool hold: false
      property var waiting: []                                    // questions that have no answer yet
      property int asked: 0
      function answer() { const w = waiting; waiting = []; w.forEach(q => broken ? q.fail(broken) : q.done(status)) }
      property var cli: QtObject {
        function call(args, input, done, fail) { done(app.status) }
        function fetcher(args) {
          return (done, fail) => {
            app.asked++
            if (app.hold) app.waiting = app.waiting.concat([{ done: done, fail: fail }])
            else if (app.broken) fail(app.broken)
            else done(app.status)
          }
        }
      }

      // ---- the listener
      property var calls: QtObject {
        property bool connected: true
        property string serviceState: "ready"
        property string computer: "omarchy"
        property string iphone: "ready"
        property string iphoneName: "Alex's iPhone"
        property var phones: [{ id: "ag0", name: "Alex's iPhone", audio: false, switching: false }]
        property var calls: []
        property string contacts: "ready"
        property string sound: "computer"
        property int book: 1
        property string folder: "/run/x"
        property int people: 0                                    // how many contacts, and recent calls, the iPhone has
        property var refuses: null                                // the listener's error for a list
        property var dialled: []
        function connectPhone(cb) {}
        function watchContacts(on) {}
        function dial(phone, number, cb) { dialled = dialled.concat([number]); cb(true) }
        function request(cmd, cb) {
          if (!cb) return
          if (cmd.cmd === "photo") return cb(true, null, { path: "" })
          if (refuses) return cb(false, refuses, null)
          const n = cmd.cmd === "contacts" && cmd.query ? 0 : people
          const items = []
          for (let i = cmd.offset; i < Math.min(n, cmd.offset + cmd.limit); i++)
            items.push(cmd.cmd === "contacts" ? { id: "p" + i, name: "Person " + i, photo: false, numbers: [{ label: "", number: "+14155550100" }] }
                                              : { id: "p" + i, name: "Person " + i, photo: false, number: "+14155550100", kind: "missed", time: 1000, count: 1 })
          cb(true, null, { total: n, items: items })
        }
      }
      property var callSetup: CallSetupService { app: app }
      property var phoneBook: PhoneBook { svc: app.calls; active: true }
    }
  }
  // `slowAfter` and `readTime` are the page's two waits: a test sets the one it is about to 0 when that time is to be over.
  Component { id: pageComponent; CallsPage { width: 1000; height: 760; slowAfter: 3600000; readTime: 3600000 } }

  property var app
  property var view
  readonly property Item win: Window.window ? Window.window.contentItem : null

  function init() { Quickshell.started = []; app = createTemporaryObject(appComponent, test); view = null }
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function open() { view = pageComponent.createObject(test, { app: app }); frame() }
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
  function field() { return find(i => i.placeholder !== undefined && i.focusField !== undefined) }
  function step() { const g = app.callSetup.guide; return g ? g.step + " " + g.id : "none" }
  function off() { app.status = Object.assign({}, app.status, { enabled: false, running: false, contacts: false }); app.calls.connected = false; app.calls.phones = []; app.calls.iphone = "none" }
  function have(n) { app.calls.people = n; app.calls.book++; frame() }       // the iPhone's lists were read
  function tab(label) {
    const t = find(i => i.text === label && i.elide === Text.ElideNone && i.kind === undefined)
    verify(t, "the tab " + label)
    const p = t.mapToItem(null, t.width / 2, t.height / 2)
    mouseClick(win, p.x, p.y)
    frame()
  }
  function slow() { view.slowAfter = 0; tryCompare(view, "slow", true); frame() }
  // Everything the page shows when it has nothing to say yet.
  function claimsNothing() {
    compare(field(), null)
    verify(!button("Recents") && !sees("Recents") && !sees("Contacts"))
    for (const said of ["Looking for your iPhone", "Reading your", "No recent calls", "No contacts", "Turn on", "Connect iPhone", "aren't here yet", "Couldn't"])
      verify(!sees(said), said)
  }

  // ------------------------------------------------------------ before `calls status` has answered

  function test_nothing_is_claimed_before_the_first_answer_data() {
    return [{ tag: "calls are off", off: true, then: "1 off", says: "Turn on phone calls" },
            { tag: "calls are on", off: false, then: "none", says: "No recent calls" }]
  }
  function test_nothing_is_claimed_before_the_first_answer(d) {
    if (d.off) off()
    app.hold = true
    open()
    compare(app.asked, 1)
    compare(view.checking, true)
    claimsNothing()
    verify(!sees("Checking phone calls"))                          // usually it is over before anybody could read it
    slow()
    verify(sees("Checking phone calls…"))
    claimsNothing()
    view.call("+14155550123", "number")                           // and nothing can be called
    keyClick(Qt.Key_Return)
    compare(app.calls.dialled.length, 0)

    app.answer()
    frame()
    compare(view.checking, false)
    verify(!sees("Checking phone calls"))
    compare(step(), d.then)
    verify(d.off ? button(d.says) : sees(d.says))
    compare(field() !== null, !d.off)
  }

  // The field wasn't there when the page was opened, so it couldn't take the keys then.
  function test_the_field_takes_the_keys_when_it_comes() {
    app.hold = true
    open()
    view.activated({})                                            // as the window does when the page is shown
    wait(0)                                                       // and what it asked for has happened: there was no field
    compare(field(), null)
    app.calls.people = 2
    app.answer()
    tryVerify(() => field() !== null && field().editing)
    for (const k of "4155550123") keyClick(k)
    frame()
    verify(sees("Call 415"))
    keyClick(Qt.Key_Return)
    compare(app.calls.dialled.join(), "4155550123")
  }

  // ------------------------------------------------------------ `calls status` can't be read

  function test_the_status_cant_be_read() {
    app.broken = { code: "helper-timeout", message: "The helper took too long to answer.", fix: { label: "Open Setup", page: "setup", step: "tools" } }
    open()
    verify(sees("Couldn't check phone calls"))
    verify(sees("The helper took too long to answer."))           // the reason, and its way out
    compare(field(), null)
    verify(!sees("Recents") && !sees("Looking for your iPhone") && !sees("Checking phone calls"))
    press("Open Setup")
    compare(app.went.join(), "setup tools")

    const before = app.asked
    press("Try again")
    compare(app.asked, before + 1)
    verify(sees("The helper took too long to answer."))
    off()
    app.broken = null
    press("Try again")
    compare(step(), "1 off")
    verify(!sees("Couldn't check phone calls"))
  }
  // Without a fix there is only the one button.
  function test_the_status_cant_be_read_and_nothing_fixes_it() {
    app.broken = { code: "failed", message: "Phone calls couldn't be checked." }
    open()
    verify(sees("Phone calls couldn't be checked."))
    verify(button("Try again"))
    compare(find(i => i.kind === "primary"), null)
  }
  // Known once, it stays known: a later check that fails doesn't take the page away.
  function test_a_later_check_that_fails_changes_nothing() {
    open()
    have(2)
    verify(sees("Person 0"))
    app.broken = { code: "failed", message: "Phone calls couldn't be checked." }
    app.callSetup.load(true)
    frame()
    verify(sees("Person 0"))
    verify(!sees("Couldn't check phone calls"))
  }

  // ------------------------------------------------------------ lists with nothing in them, and slow ones

  function test_an_empty_list_says_so() {
    open()
    verify(sees("No recent calls"))
    tab("Contacts")
    verify(sees("No contacts on this iPhone"))
    view.focusSearch()
    for (const k of "zz") keyClick(k)
    tryCompare(app.phoneBook, "searched", true)
    frame()
    verify(sees("No contact matches “zz”"))
    verify(!sees("No contacts on this iPhone"))
  }
  function test_a_slow_list_says_what_it_waits_for_data() {
    return [{ tag: "read again", contacts: "loading", connected: true, says: "Reading your iPhone's contacts and recent calls…" },
            { tag: "the listener starts", contacts: "", connected: false, says: "Checking phone calls…" },
            { tag: "the listener hasn't said yet what the iPhone shares", contacts: "", connected: true, says: "Reading your iPhone's contacts and recent calls…" }]
  }
  function test_a_slow_list_says_what_it_waits_for(d) {
    app.calls.contacts = d.contacts
    app.calls.connected = d.connected
    open()
    compare(step(), "none")
    verify(!sees(d.says) && !sees("No recent calls"))             // not at once: it usually takes a moment only
    slow()
    verify(sees(d.says))
    verify(!sees("No recent calls"))
    app.calls.people = 1
    app.calls.connected = true
    app.calls.contacts = "ready"
    tryVerify(() => sees("Person 0"))
    verify(!sees(d.says))
    compare(view.slow, false)
  }

  // ------------------------------------------------------------ the last word of the setup

  function reach3() { app.calls.contacts = "not-allowed"; open(); compare(step(), "3 sync-contacts") }
  function test_the_last_word_stays_long_enough_to_read() {
    reach3()
    app.calls.people = 3
    app.calls.contacts = "ready"
    frame()
    compare(step(), "4 arrived")
    verify(sees("All set"))
    verify(sees("3 contacts and your recent calls are here"))
    compare(sees("Person 0"), false)
    view.readTime = 0                                             // read
    tryVerify(() => step() === "none")
    frame()
    verify(sees("Person 0"))
  }
  // A list that can't be loaded says so itself: nothing "arrived".
  function test_no_last_word_for_lists_that_cant_be_loaded() {
    failOnWarning(/Binding loop/)
    reach3()
    app.calls.refuses = { code: "not-ready", message: "Your iPhone's recent calls couldn't be read." }
    app.calls.contacts = "ready"
    tryVerify(() => step() === "none")
    frame()
    verify(!sees("All set"))
    verify(sees("Couldn't load this list"))
    verify(sees("Your iPhone's recent calls couldn't be read."))
    compare(view.lost, false)
    app.calls.contacts = "not-allowed"                            // and the same once more: it ends the same way
    compare(step(), "3 sync-contacts")
    app.calls.contacts = "ready"
    tryVerify(() => step() === "none")
    frame()
    verify(sees("Couldn't load this list"))
  }
  // Somebody who leaves the page during the last word doesn't find it again.
  function test_the_last_word_only_while_the_page_is_shown() {
    reach3()
    app.page = "home"
    app.calls.people = 3
    app.calls.contacts = "ready"
    compare(view.arriving, false)
    app.page = "calls"
    frame()
    compare(step(), "4 arrived")
    view.readTime = 0
    tryVerify(() => step() === "none")
  }
}
