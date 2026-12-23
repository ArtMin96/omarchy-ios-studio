import QtQuick
import QtTest
import Quickshell
import "../lib/Calls.js" as Calls
import "../pages"
import "../services"

// A caller who hides the number has one name in the app window: on the row of the call that is going on (beside the
// title of the Calls page) and, afterwards, on its row in the recent calls. The popup says it with the same function
// (Calls.caller; tst_calls_popup_look.qml has its words).
TestCase {
  id: test
  name: "CallsHiddenCaller"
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
        property var dialled: []
        function connectPhone(cb) {}
        function watchContacts(on) {}
        function dial(phone, number, cb) { dialled = dialled.concat([number]); cb(true) }
        property var recent: []                                   // the iPhone's recent calls, as the listener sends them
        function request(cmd, cb) {
          if (!cb) return
          if (cmd.cmd === "photo") return cb(true, null, { path: "" })
          const all = cmd.cmd === "recents" ? recent : []
          cb(true, null, { total: all.length, items: all.slice(cmd.offset, cmd.offset + cmd.limit) })
        }
      }
      property var callSetup: CallSetupService { app: app }
      property var phoneBook: PhoneBook { svc: app.calls; active: true }
    }
  }
  Component { id: pageComponent; CallsPage { width: 1000; height: 760 } }

  property var app
  property var view
  readonly property Item win: Window.window ? Window.window.contentItem : null
  readonly property string hidden: "Hidden number"

  function init() { Quickshell.started = []; app = createTemporaryObject(appComponent, test); view = null }
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function open() { view = pageComponent.createObject(test, { app: app }); win.Window.window.update(); waitForRendering(view) }
  function all(ok, from, out) {
    out = out || []
    const kids = (from || win).children
    for (let i = 0; i < kids.length; i++) {
      if (!kids[i].visible || kids[i].opacity === 0) continue
      if (ok(kids[i])) out.push(kids[i])
      all(ok, kids[i], out)
    }
    return out
  }
  function texts() { return all(i => typeof i.text === "string" && i.lineCount !== undefined && i.text !== "").map(i => i.text) }
  function call(id, state, extra) { return Object.assign({ id: id, phone: "ag0", state: state, number: "", withheld: false, name: "", photo: "", since: null }, extra || {}) }

  function test_the_words() {
    compare(Calls.HIDDEN, hidden)
    compare(Calls.caller(call("a", "incoming", { withheld: true })), hidden)
    compare(Calls.caller(call("a", "incoming", { withheld: true, number: "+14155550123" })), "+1\u00a0415\u00a0555\u00a00123")      // a number that is there is shown
    compare(Calls.caller(call("a", "incoming")), "Unknown caller")       // not known yet isn't hidden
    compare(Calls.past({ name: "", numbers: [] }), hidden)
    compare(Calls.past({ name: "Anna", numbers: [] }), "Anna")
    compare(Calls.past({ name: "", numbers: [{ label: "", number: "+14155550123" }] }), "+1\u00a0415\u00a0555\u00a00123")
  }

  // The call that rings and the one from yesterday read the same.
  function test_a_call_and_its_recent_call_have_one_name() {
    app.calls.calls = [call("c1", "incoming", { withheld: true })]
    app.calls.recent = [{ id: "", name: "", photo: false, number: "", kind: "missed", time: 1000, count: 1 },
                        { id: "", name: "", photo: false, number: "+14155550123", kind: "incoming", time: 900, count: 1 }]
    app.calls.book++
    open()
    tryVerify(() => texts().filter(t => t === hidden).length === 2, 2000, texts().join(" | "))
    const said = texts()
    for (const other of ["Unknown number", "Unknown caller", "No caller ID", "Private number", "Withheld"]) verify(!said.some(t => t.includes(other)), other)
    verify(said.includes("+1\u00a0415\u00a0555\u00a00123"))            // a caller with a number is that number
    // Nobody to call back: the hidden caller's row has no Call button, the other one has.
    const rows = all(i => i.title !== undefined && i.detail !== undefined && i.action !== undefined)
    compare(rows.filter(r => r.title === hidden).map(r => r.action).join(), "")
    compare(rows.filter(r => r.title !== hidden).map(r => r.action).join(), "Call")
  }
}
