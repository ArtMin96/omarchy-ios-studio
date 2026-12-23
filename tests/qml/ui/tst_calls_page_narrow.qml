import QtQuick
import QtTest
import "../pages"
import "../services"

// pages/CallsPage.qml in a narrow window (560 wide: the page beside the sidebar's icons is 500), where the rows of the
// calls beside the title (components/callspage/RunningCalls.qml) have round buttons with their glyph only: the caller's
// number is whole, and a click still reaches only the call and the command it was meant for.
TestCase {
  id: test
  name: "CallsPageNarrow"
  when: windowShown
  width: 720
  height: 700
  visible: true

  Component {
    id: appComponent
    QtObject {
      id: app
      property string page: "calls"
      property var toasts: []
      function toast(text) { toasts.push(text) }
      function toastError(e) { toasts.push(e.message) }
      property var callSetup: QtObject {
        property bool pageShown
        property var info: ({ enabled: true })
        property var error: null
        property bool enabled_: true
        property var guide: null
        property bool aside: false
        property string busy: ""
        property bool acting: false
        property bool ready: true
      }
      property var calls: QtObject {
        property bool connected: true
        property var phones: [{ id: "ag0", name: "P" }]
        property var calls: []
        property string contacts: "ready"
        property string computer: "omarchy"
        property int book: 1
        property string folder: "/run/x"
        property var done: []                // "dial +1…", "hangup a", "answer b"
        property var cbs: []
        function dial(phone, number, cb) { done.push("dial " + number); cbs.push(cb) }
        function hangup(id, cb) { done.push("hangup " + id); cbs.push(cb) }
        function answer(id, cb) { done.push("answer " + id); cbs.push(cb) }
        function request(cmd, cb) {
          if (!cb) return
          if (cmd.cmd === "photo") return cb(true, null, { path: "" })
          const yan = cmd.cmd === "contacts" ? { id: "1", name: "Yan", photo: false, numbers: [{ label: "", number: "+14155550101" }] }
                                             : { id: "1", name: "Yan", photo: false, number: "+14155550101", kind: "missed", time: 1000, count: 1 }
          cb(true, null, { total: cmd.query ? 0 : 1, items: cmd.query || cmd.offset > 0 ? [] : [yan] })
        }
      }
      property var phoneBook: PhoneBook { svc: app.calls; active: true }
    }
  }
  Component { id: pageComponent; CallsPage { width: 500; height: 700 } }

  property var app
  property var page
  property var svc
  readonly property Item win: Window.window ? Window.window.contentItem : null
  readonly property string longest: "+123456789012345"            // 15 digits: no number is longer

  function init() {
    app = createTemporaryObject(appComponent, test)
    svc = app.calls
    page = pageComponent.createObject(test, { app: app })
    page.focusSearch()
    frame()
    mouseMove(win, 2, 2)
  }
  function cleanup() { page.destroy(); page = null; wait(0) }

  function find(ok, from) {
    const kids = (from || win).children
    for (let i = kids.length - 1; i >= 0; i--) {
      if (!kids[i].visible || kids[i].opacity === 0) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function frame() { win.Window.window.update(); waitForRendering(page) }
  function middle(item) { return item.mapToItem(null, item.width / 2, item.height / 2) }
  function call(id, state, extra) { return Object.assign({ id: id, phone: "ag0", state: state, number: "+14155550199", withheld: false, name: id, photo: "", since: null }, extra || {}) }
  function done() { return svc.done.join() }
  // A button by its word: the one it says to a pointer that rests on it, or the one on it.
  function button(word, inside) { return find(i => i.kind !== undefined && (i.text === "" ? i.tooltip === word : i.text === word), inside) }
  function strip(id) { return find(i => i.callId === id) }
  function who(id) { return find(i => i.elide !== undefined && i.font.bold, strip(id)) }
  function circle(id) { return find(i => i.picture !== undefined && i.size !== undefined, strip(id)) }

  // ------------------------------------------------------------ what a row shows

  function test_the_longest_number_is_whole_data() {
    return [{ tag: "a second call", calls: [call("a", "active", { name: "", number: "+14155550118" }), call("b", "waiting", { name: "", number: longest })] },
            { tag: "the first call", calls: [call("b", "incoming", { name: "", number: longest })] },
            { tag: "being called", calls: [call("b", "alerting", { name: "", number: longest })] },
            { tag: "on hold", calls: [call("a", "active", { name: "", number: "+14155550118" }), call("b", "held", { name: "", number: longest })] }]
  }
  function test_the_longest_number_is_whole(d) {
    svc.calls = d.calls
    frame()
    verify(who("b").text.indexOf("+1\u00a023") === 0)
    compare(who("b").truncated, false)
    verify(who("b").width >= who("b").implicitWidth)
  }
  // Round, and each says what it is: to a pointer that rests on it, and to a screen reader.
  function test_the_buttons_say_what_they_are() {
    svc.calls = [call("a", "active"), call("b", "waiting")]
    frame()
    for (const word of ["Answer", "Decline", "End"]) {
      const b = button(word)
      verify(b, word)
      compare(b.text, "")
      compare(b.width, b.height)
      compare(b.Accessible.name, word)
    }
    compare(button("Answer").y, button("Decline").y)
    verify(button("Answer").x + button("Answer").width < button("Decline").x)
  }
  // The rows and their buttons are always there, also unseen: one without a call has nothing to say to a pointer.
  function test_no_word_where_no_call_is() {
    const said = () => {
      const out = [], walk = item => { for (const k of item.children) { if (k.kind !== undefined && k.strict === true && k.tooltip !== "") out.push(k.tooltip); walk(k) } }
      walk(find(i => i.send !== undefined))
      return out.sort().join()
    }
    compare(said(), "")
    svc.calls = [call("a", "active")]
    compare(said(), "End")
    svc.calls = [call("a", "active"), call("b", "waiting")]
    compare(said(), "Answer,Decline,End")
    svc.calls = []
    compare(said(), "")
  }
  // A button that can't be used says why instead of its word.
  function test_a_button_that_cant_be_used_says_why() {
    svc.calls = [call("a", "held"), call("b", "incoming")]         // Bluetooth has no command that declines only this one
    frame()
    const b = find(i => i.kind === "danger" && i.target === "Decline b")
    compare(b.disabled, true)
    compare(b.tooltip, "End this one on your iPhone: another call is in the way")
    compare(b.Accessible.name, "Decline")
  }
  // End is exactly where Decline was: the second half of a double click on Answer can't reach it.
  function test_end_stands_where_decline_was() {
    svc.calls = [call("a", "incoming")]
    frame()
    const answer = button("Answer").mapToItem(null, 0, 0), decline = button("Decline").mapToItem(null, 0, 0), width = button("Decline").width
    svc.calls = [call("a", "active")]
    frame()
    const end = button("End").mapToItem(null, 0, 0)
    compare(end.x, decline.x)
    compare(end.y, decline.y)
    compare(button("End").width, width)
    verify(end.x > answer.x + width)
  }
  // The plain glyph before a number gives way before a digit is cut, and only then; a name's circle never does. Looked at
  // in every width, so it holds with whatever font the computer has.
  function test_the_plain_glyph_gives_way_to_a_number_data() {
    return [{ tag: "a number", name: "", gives: true }, { tag: "a name", name: "Alexander Longname-Example of Somewhere", gives: false }]
  }
  function test_the_plain_glyph_gives_way_to_a_number(d) {
    svc.calls = [call("b", "alerting", { name: d.name, number: longest })]
    let hidden = 0, shown = 0
    for (let w = 700; w >= 360; w -= 8) {
      page.width = w
      frame()
      const row = strip("b"), text = who("b"), glyph = circle("b"), end = button("End")
      verify(end.x + end.width <= row.width && text.x + text.width <= end.x, "the row holds its button at " + w)
      if (glyph) {
        shown++
        verify(text.x >= glyph.x + glyph.width)
        if (d.gives) compare(text.truncated, false, "cut beside the glyph at " + w)
      } else {
        hidden++
        verify(text.implicitWidth > text.width - (3 + 22), "the glyph went without need at " + w)      // its inset and its size
      }
    }
    verify(shown > 0)
    compare(hidden > 0, d.gives)
    if (!d.gives) compare(who("b").truncated, true)                // a long name ends in …, its button stays whole
  }
  // Two calls take the subtitle's line; it keeps its height, so nothing below moves.
  function test_two_calls_take_the_subtitles_line() {
    const line = () => find(i => i.text === page.subtitle && i.maximumLineCount === 2)
    const h = line().height, list = middle(find(i => i.title === "Yan" && i.acted !== undefined)).y
    svc.calls = [call("a", "active"), call("b", "waiting")]
    frame()
    compare(page.subtitle, "\u00a0")
    compare(line().height, h)
    compare(middle(find(i => i.title === "Yan" && i.acted !== undefined)).y, list)
  }

  // ------------------------------------------------------------ a click

  property var lastAt
  function click(before, after, word, step, drawn) {
    svc.calls = before
    frame()
    const p = middle(button(word))
    lastAt = p
    mouseMove(win, 300, 200); mouseMove(win, p.x, p.y)
    frame()
    if (step === 1) { svc.calls = after; if (drawn) frame() }
    mousePress(win, p.x, p.y)
    if (step === 2) { svc.calls = after; if (drawn) frame() }
    mouseRelease(win, p.x, p.y)
    return done()
  }
  function test_the_buttons_work() {
    compare(click([call("a", "incoming")], [], "Answer", 0), "answer a")
    svc.calls = [call("a", "active")]
    frame()
    svc.cbs[0](true, null)
    svc.done = []
    compare(click([call("a", "active")], [], "End", 0), "hangup a")
    svc.done = []
    svc.cbs[1](true, null)
    compare(click([call("b", "incoming")], [], "Decline", 0), "hangup b")
  }
  function test_a_double_click_on_answer() {
    click([call("a", "incoming")], [], "Answer", 0)
    svc.cbs[0](true, null)
    svc.calls = [call("a", "active")]
    frame()
    mousePress(win, lastAt.x, lastAt.y); mouseRelease(win, lastAt.x, lastAt.y)
    compare(done(), "answer a")
  }
  // Whatever changes around a click on a button, it never does anything to another call, or another thing to this one.
  function test_a_click_never_reaches_another_call_data() {
    const all = []
    for (const step of [1, 2]) for (const drawn of [false, true]) for (const word of ["Answer", "Decline", "End"]) {
      const a = call("a", word === "End" ? "active" : "incoming")
      const add = (tag, after) => all.push({ tag: [word, tag, step, drawn].join(" "), word: word, before: [a], after: after, step: step, drawn: drawn })
      add("another rings", [call("b", "incoming")])
      add("another is on", [call("b", "active")])
      add("over", [])
      if (word !== "End") add("answered on the phone", [call("a", "active")])
    }
    return all
  }
  function test_a_click_never_reaches_another_call(d) {
    compare(click(d.before, d.after, d.word, d.step, d.drawn), "")
  }
  // The list works as in a wide window.
  function test_a_click_calls_that_person() {
    const r = find(i => i.title === "Yan" && i.acted !== undefined), at = r.mapToItem(null, 100, r.height / 2)
    mouseMove(win, at.x, at.y)
    frame()
    const p = middle(button("Call", r))
    mouseMove(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
    compare(done(), "dial +14155550101")
  }
}
