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

      // ---- the listener: at the socket or not (`there`), and connected only for a service that asks, as AppState binds
      // CallService.active to callSetup.wanted. `opened` counts how often it was asked to connect.
      property var calls: QtObject {
        property bool there: true
        readonly property bool active: !!app.callSetup && app.callSetup.wanted
        property int opened: 0
        onActiveChanged: if (active) opened++
        property bool connected: there && active
        property var asked: []                                    // the questions about the lists, without the photos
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
          asked = asked.concat([cmd.cmd])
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
  function off() { app.status = Object.assign({}, app.status, { enabled: false, running: false, contacts: false }); app.calls.there = false; app.calls.phones = []; app.calls.iphone = "none" }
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

  // Neither the helper nor the listener has answered: calls are off, or the listener is only starting.
  function test_nothing_is_claimed_before_the_first_answer_data() {
    return [{ tag: "calls are off", off: true, then: "1 off", says: "Turn on phone calls" },
            { tag: "calls are on", off: false, then: "none", says: "No recent calls" }]
  }
  function test_nothing_is_claimed_before_the_first_answer(d) {
    if (d.off) off()
    app.calls.there = false
    app.hold = true
    open()
    compare(app.asked, 1)
    compare(app.calls.opened, 1)                                  // the socket is tried at once, beside the helper
    compare(view.checking, true)
    claimsNothing()
    verify(!sees("Checking phone calls"))                          // usually it is over before anybody could read it
    slow()
    verify(sees("Checking phone calls…"))
    claimsNothing()
    view.call("+14155550123", "number")                           // and nothing can be called
    keyClick(Qt.Key_Return)
    compare(app.calls.dialled.length, 0)

    app.calls.there = !d.off
    app.answer()
    frame()
    compare(view.checking, false)
    verify(!sees("Checking phone calls"))
    compare(step(), d.then)
    verify(d.off ? button(d.says) : sees(d.says))
    compare(field() !== null, !d.off)
    compare(app.calls.active, !d.off)                             // calls are off: the socket is let go
  }

  // ------------------------------------------------------------ the listener answers before the helper
  // `calls status` is a process (0.2 to 1 s); the listener's socket answers in milliseconds, and a listener with an iPhone
  // whose lists it has read says all there is to know. Whatever comes first, nothing untrue is shown for a moment.

  function rows() { return find(i => i.rowHeight !== undefined && i.source !== undefined).contentItem.children.filter(r => r.person !== undefined && r.person !== null) }
  function test_the_listener_first_then_the_helper() {
    app.calls.people = 3
    app.hold = true
    open()
    compare(app.callSetup.info, null)                             // the helper hasn't answered
    compare(app.asked, 1)
    compare(view.checking, false)
    verify(field() !== null)
    verify(sees("Recents") && sees("Person 0"))
    for (const said of ["Checking phone calls", "Turn on", "Connect iPhone", "Couldn't"]) verify(!sees(said), said)
    for (const k of "4155550123") keyClick(k)                     // and it can call
    keyClick(Qt.Key_Return)
    compare(app.calls.dialled.join(), "4155550123")
    view.goBack()
    frame()

    const before = rows(), asked = app.calls.asked.length, opened = app.calls.opened
    verify(before.length === 3)
    app.answer()                                                  // the helper agrees: nothing happens
    frame()
    verify(app.callSetup.info !== null)
    compare(step(), "none")
    compare(app.calls.asked.length, asked)                        // no list is asked for again
    compare(app.calls.opened, opened)                             // nor the socket
    const after = rows()
    compare(after.length, 3)
    for (let i = 0; i < 3; i++) verify(after[i] === before[i], "row " + i + " is the same object")
    verify(sees("Person 0"))
  }
  // The listener can only say that everything is there. What is missing has its reasons with the helper: until that
  // one answers, the page says nothing about it, and never an empty list.
  function test_the_listener_first_and_something_is_missing_data() {
    return [{ tag: "no iPhone", phones: [], iphone: "none", contacts: "", then: "2 pair" },
            { tag: "the iPhone doesn't share its contacts", contacts: "not-allowed", then: "3 sync-contacts" },
            { tag: "contacts are off", contacts: "off", status: { contacts: false }, then: "3 contacts-off" },
            { tag: "the lists are being read", contacts: "loading", then: "none" }]         // an ordinary day: no step, and no list yet
  }
  function test_the_listener_first_and_something_is_missing(d) {
    if (d.phones) { app.calls.phones = d.phones; app.calls.iphone = d.iphone; app.calls.iphoneName = "" }
    app.calls.contacts = d.contacts
    if (d.status) app.status = Object.assign({}, app.status, d.status)
    app.calls.people = 3
    app.hold = true
    open()
    compare(app.calls.connected, true)
    compare(view.checking, true)
    claimsNothing()
    verify(!sees("Person 0"))
    app.answer()
    frame()
    compare(app.callSetup.current ? app.callSetup.current.step + " " + app.callSetup.current.id : "none", d.then)
    verify(!sees("No recent calls") && !sees("Person 0"))
  }
  // The helper says off although a listener answered (it is being stopped): the helper is who knows.
  function test_the_listener_first_and_the_helper_says_off() {
    app.status = Object.assign({}, app.status, { enabled: false, running: false, contacts: false })
    app.calls.people = 3
    app.hold = true
    open()
    verify(sees("Person 0"))
    app.answer()
    frame()
    compare(step(), "1 off")
    compare(app.calls.active, false)
    verify(!sees("Person 0") && !sees("Recents"))
    compare(field(), null)
  }
  // The helper can't be run at all, and the listener works: so does the page.
  function test_the_listener_first_and_the_helper_fails() {
    app.calls.people = 3
    app.hold = true
    app.broken = { code: "helper-timeout", message: "The helper took too long to answer." }
    open()
    verify(sees("Person 0"))
    app.answer()
    frame()
    verify(app.callSetup.error !== null)
    compare(app.calls.active, true)
    verify(sees("Person 0"))
    verify(!sees("Couldn't check phone calls"))
    app.calls.there = false                                       // the listener goes: now nothing is known
    frame()
    verify(sees("Couldn't check phone calls"))
    compare(app.calls.active, false)                              // and nothing goes on trying behind the error
    verify(!sees("Person 0"))
  }

  // ------------------------------------------------------------ the helper answers, the listener never does

  function test_the_helper_first_and_the_listener_never() {
    app.calls.there = false
    app.hold = true
    open()
    compare(view.checking, true)
    compare(app.calls.opened, 1)
    verify(!timer("silent").running)                              // calls may as well be off: nothing is counted yet
    app.answer()                                                  // they are on
    frame()
    compare(view.checking, false)
    compare(app.calls.opened, 1)                                  // the same try goes on
    compare(app.calls.active, true)
    verify(timer("silent").running)
    for (const said of ["Turn on", "Connect iPhone", "No recent calls", "No contacts", "Couldn't", "Person 0"]) verify(!sees(said), said)
    verify(!sees("Checking phone calls"))                         // usually the listener is only a moment late
    slow()
    verify(sees("Checking phone calls…"))
    verify(!sees("No recent calls"))
    timer("silent").triggered()                                   // it had its time
    frame()
    compare(step(), "1 listener")
    verify(sees("The calls service isn't running"))
    verify(!sees("Checking phone calls") && !sees("No recent calls"))
  }
  function timer(name) {
    const all = app.callSetup.data
    for (let i = 0; i < all.length; i++) if (all[i] && all[i].objectName === name) return all[i]
    return null
  }

  // The field wasn't there when the page was opened, so it couldn't take the keys then.
  function test_the_field_takes_the_keys_when_it_comes_data() { return [{ tag: "with the helper's answer", by: "helper" }, { tag: "with the listener's", by: "listener" }] }
  function test_the_field_takes_the_keys_when_it_comes(d) {
    app.calls.there = false
    app.hold = true
    open()
    view.activated({})                                            // as the window does when the page is shown
    wait(0)                                                       // and what it asked for has happened: there was no field
    compare(field(), null)
    app.calls.people = 2
    app.calls.there = true
    if (d.by === "helper") app.answer()
    tryVerify(() => field() !== null && field().editing)
    for (const k of "4155550123") keyClick(k)
    frame()
    verify(sees("Call 415"))
    keyClick(Qt.Key_Return)
    compare(app.calls.dialled.join(), "4155550123")
  }

  // Opened with a tab (`ios-studio calls:contacts`) while there is no field to see: nothing unseen takes the keys.
  function test_opened_with_a_tab_while_the_field_is_hidden_data() {
    return [{ tag: "off", make: () => off() }, { tag: "checking", make: () => { app.calls.there = false; app.hold = true } }]
  }
  function test_opened_with_a_tab_while_the_field_is_hidden(d) {
    failOnWarning(/Binding loop/)
    d.make()
    open()
    view.forceActiveFocus()
    view.activated({ tab: "contacts" })
    wait(0)
    compare(field(), null)
    compare(view.tab, "contacts")
    const has = win.Window.window.activeFocusItem
    verify(has === null || has.visible, "what has the keys is seen")
    for (let i = has; i; i = i.parent) verify(i.placeholder === undefined, "the hidden field doesn't have the keys")
  }

  // ------------------------------------------------------------ `calls status` can't be read

  function test_the_status_cant_be_read() {
    app.broken = { code: "helper-timeout", message: "The helper took too long to answer.", fix: { label: "Open Setup", page: "setup", step: "tools" } }
    app.calls.there = false                                       // and no listener says anything either
    open()
    compare(app.calls.active, false)                              // nothing goes on trying behind the error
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
    app.calls.there = false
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
    app.calls.there = d.connected
    open()
    compare(step(), "none")
    verify(!sees(d.says) && !sees("No recent calls"))             // not at once: it usually takes a moment only
    slow()
    verify(sees(d.says))
    verify(!sees("No recent calls"))
    app.calls.people = 1
    app.calls.there = true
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
