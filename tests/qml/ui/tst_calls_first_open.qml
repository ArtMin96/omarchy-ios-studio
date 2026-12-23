import QtQuick
import QtTest
import Quickshell
import "../pages"
import "../services"

// The first open of the Calls page with the real services (CallSetupService, CallService, PhoneBook) wired as in
// AppState.qml: a helper that hasn't answered `calls status` yet, and a stand-in for the listener's socket that answers
// at once. The page is there with the listener's first lines; it doesn't wait for the helper's process.
TestCase {
  id: test
  name: "CallsFirstOpen"
  when: windowShown
  width: 1000
  height: 700
  visible: true

  property var link: null                // the service's transport
  property bool listening: true          // a listener is at the socket
  Component {
    id: socket
    Item {
      id: sock
      property string path: "/run/ios/calls.sock"
      property bool wanted: false
      property int tries: 0
      property var cmds: []
      readonly property bool there: test.listening
      property int people: 7
      signal line(string text)
      signal closed()
      onWantedChanged: {
        if (!wanted) return
        tries++
        if (!there) { Qt.callLater(closed); return }
        line(JSON.stringify({ event: "state", seq: 1, service: "ready", sound: "computer", muted: false, contacts: "ready", book: 1, computer: "omarchy",
                              iphone: "ready", iphoneName: "Test iPhone", connecting: false, phones: [{ id: "ag0", name: "Test iPhone", audio: false }], calls: [] }))
      }
      function send(text) {
        const c = JSON.parse(text)
        cmds = cmds.concat([c.cmd])
        if (c.cmd !== "recents" && c.cmd !== "contacts") { line(JSON.stringify({ id: c.id, ok: true })); return }
        const items = []
        for (let i = c.offset; i < Math.min(people, c.offset + c.limit); i++)
          items.push(c.cmd === "contacts" ? { id: "p" + i, name: "Test Person " + i, photo: false, numbers: [{ label: "", number: "+1555550" + (100 + i) }] }
                                          : { id: "p" + i, name: "Test Person " + i, photo: false, number: "+1555550" + (100 + i), kind: "missed", time: 1000, count: 1 })
        line(JSON.stringify({ id: c.id, ok: true, total: people, items: items }))
      }
      Component.onCompleted: test.link = this
    }
  }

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
      function nav(page, params) {}
      function setting(key, fallback) { return fallback }
      function setSetting(key, value) {}

      // ---- the helper: `calls status` answers only when the test says so
      property var waiting: []
      property int asked: 0
      function answer(status) { const w = waiting; waiting = []; w.forEach(q => q.done(status)) }
      property var cli: QtObject {
        function call(args, input, done, fail) {}
        function fetcher(args) { return (done, fail) => { app.asked++; app.waiting = app.waiting.concat([{ done: done, fail: fail }]) } }
      }
      // ---- as in AppState.qml
      property var callSetup: CallSetupService { app: app }
      property var calls: CallService { active: app.callSetup.wanted; transport: socket }
      property var phoneBook: PhoneBook { svc: app.calls; active: app.callSetup.pageShown }
    }
  }
  Component { id: pageComponent; CallsPage { width: 1000; height: 700; slowAfter: 3600000 } }

  property var app
  property var view
  readonly property Item win: Window.window ? Window.window.contentItem : null
  function init() { Quickshell.started = []; link = null; listening = true; app = createTemporaryObject(appComponent, test); view = null }
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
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

  function test_the_lists_dont_wait_for_the_helper() {
    compare(link, null)                                           // nothing connects before the page is opened
    view = pageComponent.createObject(test, { app: app })
    compare(app.asked, 1)                                         // the helper is asked, and hasn't answered
    verify(link !== null, "the socket is tried while the helper is still at it")
    compare(link.tries, 1)
    compare(app.calls.connected, true)
    compare(view.lists, true)
    compare(view.checking, false)
    compare(app.callSetup.info, null)
    tryCompare(app.phoneBook.recents, "total", 7)
    frame()
    compare(view.list.count, 7)
    verify(sees("Test Person 0"))
    verify(!sees("Checking phone calls"))
    compare(link.cmds.filter(c => c === "recents").length, 1)

    const cmds = link.cmds.length
    app.answer({ enabled: true, running: true, sound: "computer", contacts: true, requirements: [] })
    frame()
    compare(link.tries, 1)                                        // the helper agrees: the same connection, the same lists
    compare(link.cmds.length, cmds)
    compare(view.list.count, 7)
    compare(app.asked, 1)
  }

  // No listener: the socket is tried while the helper is at it, with CallService's own growing waits, and let go when
  // the helper says that calls are off.
  function test_calls_are_off() {
    listening = false
    view = pageComponent.createObject(test, { app: app })
    compare(app.asked, 1)
    compare(link.tries, 1)
    compare(view.checking, true)
    compare(app.calls.connected, false)
    for (const said of ["Recents", "No recent calls", "Turn on", "Checking phone calls"]) verify(!sees(said), said)
    app.answer({ enabled: false, running: false, sound: "computer", contacts: false, requirements: [] })
    frame()
    compare(link.wanted, false)
    compare(app.callSetup.wanted, false)
    verify(sees("Turn on phone calls"))
    const tries = link.tries
    wait(0)
    compare(link.tries, tries)                                    // and nothing tries again
  }
}
