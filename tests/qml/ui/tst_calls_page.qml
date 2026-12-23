import QtQuick
import QtTest
import "../core"
import "../pages"
import "../services"

// pages/CallsPage.qml with real clicks and keys: whatever changes on the page around a click, the number that is dialled
// is the one that was shown at the press, or nothing is. No test waits for a time to pass.
TestCase {
  id: test
  name: "CallsPage"
  when: windowShown
  width: 1000
  height: 700
  visible: true

  Component {
    id: appComponent
    QtObject {
      id: app
      property string page: "calls"
      property var toasts: []
      property var went: []                  // nav() calls: "settings calls"
      function toast(text) { toasts.push(text) }
      function toastError(e) { toasts.push(e.message) }
      function nav(page, params) { went.push(page + " " + (params && params.action || "")) }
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
        property var people: []              // what the listener has: contacts, and as recent calls
        property var done: []                // "dial +1…", "hangup a", "answer b"
        property var cbs: []
        property var asked: []               // every question about the lists: "recents", "contacts", "book-refresh"
        property var refuses: null           // the listener's error for a list, while it has none
        function dial(phone, number, cb) { done.push("dial " + number); cbs.push(cb) }
        function hangup(id, cb) { done.push("hangup " + id); cbs.push(cb) }
        function answer(id, cb) { done.push("answer " + id); cbs.push(cb) }
        function request(cmd, cb) {
          if (cmd.cmd !== "photo") asked.push(cmd.cmd)
          if (!cb) return
          if (cmd.cmd === "photo") return cb(true, null, { path: "" })
          if (refuses) return cb(false, refuses, null)
          let rows = people
          if (cmd.cmd === "contacts" && cmd.query) rows = rows.filter(p => p.name.toLowerCase().startsWith(cmd.query.toLowerCase()))
          const items = rows.slice(cmd.offset, cmd.offset + cmd.limit)
            .map(p => cmd.cmd === "contacts" ? { id: book + p.name, name: p.name, photo: false, numbers: p.numbers.map(n => ({ label: "", number: n })) }
                                             : { id: book + p.name, name: p.name, photo: false, number: p.numbers[0], kind: "missed", time: 1000, count: 1 })
          cb(true, null, { total: rows.length, items: items })
        }
        function change(rows) { people = rows; book++ }        // the lists were read again
      }
      property var phoneBook: PhoneBook { svc: app.calls; active: true }
    }
  }
  Component { id: pageComponent; CallsPage { width: 1000; height: 700 } }

  readonly property var yan: ({ name: "Yan", numbers: ["+14155550101"] })
  readonly property var zoe: ({ name: "Zoe", numbers: ["+14155550102"] })
  readonly property var two: ({ name: "Two", numbers: ["+14155550103", "+14155550104"] })
  property var app
  property var page
  property var svc

  function init() {
    app = createTemporaryObject(appComponent, test)
    svc = app.calls
    svc.change([yan, two])
    page = pageComponent.createObject(test, { app: app })
    page.setTab("recents")
    page.focusSearch()
    frame()
    mouseMove(win, 2, 2)
  }

  function cleanup() { page.destroy(); page = null; wait(0) }

  // The visible item for which ok(item), topmost first.
  function find(ok, from) {
    const kids = (from || win).children
    for (let i = kids.length - 1; i >= 0; i--) {
      if (!kids[i].visible || kids[i].opacity === 0) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function row(title) { return find(i => i.title === title && i.acted !== undefined) }
  function button(text, inside) { return find(i => i.text === text && i.kind !== undefined, inside) }
  function middle(item) { return item.mapToItem(null, item.width / 2, item.height / 2) }
  readonly property Item win: Window.window ? Window.window.contentItem : null
  // One frame is drawn: rows and buttons are where they belong, and the pointer is on what is there now.
  function frame() { win.Window.window.update(); waitForRendering(page) }
  function list() { return page.list }
  function key(k) { keyClick(k); frame() }
  function call(id, state, extra) { return Object.assign({ id: id, phone: "ag0", state: state, number: "+14155550199", withheld: false, name: id, photo: "", since: null }, extra || {}) }
  function dialled() { return svc.done.join() }
  // Puts the pointer on the Call button of a row, coming from the left, as a hand does.
  function aim(title) {
    const r = row(title), at = r.mapToItem(null, 0, r.height / 2)
    mouseMove(win, at.x + 100, at.y)
    frame()
    const b = button("Call", r)
    verify(b, "a Call button on " + title)
    const p = middle(b)
    mouseMove(win, p.x, p.y)
    return p
  }

  // ------------------------------------------------------------ a click on Call

  function test_a_click_calls_that_person() {
    const p = aim("Yan")
    mouseClick(win, p.x, p.y)
    compare(dialled(), "dial +14155550101")
  }

  // The list changes at every step of a click on Yan's button: Yan may be called, or nobody. Nobody waits in between.
  readonly property var steps: ["before the pointer comes", "on the row", "on the button", "on the button, still moving", "pressed"]
  function test_the_list_changes_around_a_click_data() {
    const changes = [{ tag: "a new call on top", rows: [zoe, yan, two] }, { tag: "somebody else there", rows: [zoe, two] },
                     { tag: "another number", rows: [{ name: "Yan", numbers: ["+14155550102"] }, two] },
                     { tag: "two numbers now", rows: [{ name: "Yan", numbers: ["+14155550102", "+14155550101"] }, two] },
                     { tag: "nobody", rows: [] }]
    const all = []
    steps.forEach((s, i) => changes.forEach(c => { for (const held of [true, false]) for (const drawn of [true, false]) for (const tab of ["recents", "contacts"])
      all.push({ tab: tab, tag: tab + ", " + s + ", " + c.tag + (held ? "" : ", not held back") + (drawn ? ", drawn" : ""), step: i, rows: c.rows, held: held, drawn: drawn }) }))
    return all
  }
  function test_the_list_changes_around_a_click(d) {
    page.setTab(d.tab)
    frame()
    const p = aim("Yan")                               // where Yan's button is
    const y = p.y
    mouseMove(win, 2, 2)
    frame()
    if (!d.held && page.list.patience !== undefined) page.list.patience = 0      // the pointer was there for long
    const change = () => {
      svc.change(d.rows)
      if (!d.held && page.list.source.late !== undefined) tryCompare(page.list.source, "late", false)
      if (d.drawn) frame()
    }
    if (d.step === 0) change()
    mouseMove(win, 500, y); frame()
    if (d.step === 1) change()
    mouseMove(win, p.x, y); frame()
    if (d.step === 2) change()
    if (d.step === 3) { change(); mouseMove(win, p.x + 1, y); frame() }
    // Whoever has a button under the pointer before anything changes behind it may be called; that is Zoe when she was there first.
    const zoeFirst = d.step === 0
    mousePress(win, p.x, y)
    if (d.step === 4) change()
    mouseRelease(win, p.x, y)
    if (!zoeFirst) verify(dialled().indexOf("0102") < 0, dialled())
    if (!zoeFirst) verify(find(i => i.text === "+1\u00a0415\u00a0555\u00a00102" && i.visible && i.parent.parent.modelData) === null)    // no menu with it
  }
  function test_a_click_that_was_on_the_button_still_works() {
    const p = aim("Yan")
    svc.change([zoe, yan, two])
    frame()
    mouseClick(win, p.x, p.y)
    compare(dialled(), "dial +14155550101")
    mouseMove(win, 2, 2)
    frame()
    verify(row("Zoe"))                                 // shown as soon as the pointer is off the list
  }
  function test_the_list_doesnt_wait_without_the_pointer() {
    svc.change([zoe, yan, two])
    frame()
    verify(row("Zoe"))
    page.list.patience = 1                             // nor for ever under it
    mouseMove(win, 500, middle(row("Two")).y)
    svc.change([yan, two])
    tryVerify(() => row("Zoe") === null)
  }
  function test_a_person_who_got_under_the_pointer_can_be_called_after_it_left() {
    page.list.patience = 0
    const p = aim("Yan")
    svc.change([zoe, yan, two])
    tryCompare(page.list.source, "late", false)
    frame()
    verify(row("Zoe"))
    compare(button("Call", row("Zoe")), null)          // and it looks like that
    mouseMove(win, p.x, p.y + 52)
    frame()
    mouseMove(win, p.x, p.y)
    frame()
    mouseClick(win, p.x, p.y)
    compare(dialled(), "dial +14155550102")
  }
  function test_a_selected_row_under_the_pointer() {
    page.list.patience = 0
    page.list.select(0)                                // Yan is selected, the pointer is on Two below
    const p = aim("Two")
    svc.change([zoe, yan, two])
    tryCompare(page.list.source, "late", false)
    frame()
    compare(page.list.selected.name, "Yan")
    mouseClick(win, p.x, p.y)
    compare(dialled(), "")
    verify(!open())
  }

  // ------------------------------------------------------------ the keyboard
  function test_enter_calls_the_selected_person_data() {
    return [{ tag: "moved down", rows: [zoe, yan, two], calls: true }, { tag: "moved far", rows: [zoe, two, zoe, two, zoe, yan], calls: true },
            { tag: "gone", rows: [zoe, two], calls: false }, { tag: "other number", rows: [{ name: "Yan", numbers: ["+14155550102"] }], calls: false },
            { tag: "nobody", rows: [], calls: false }]
  }
  function test_enter_calls_the_selected_person(d) {
    keyClick(Qt.Key_Down)
    compare(page.list.selected.name, "Yan")
    svc.change(d.rows)
    keyClick(Qt.Key_Return)
    compare(dialled(), d.calls ? "dial +14155550101" : "")
  }
  function test_enter_for_somebody_scrolled_away() {
    const many = []
    for (let i = 0; i < 90; i++) many.push({ name: "P" + i, numbers: ["+1415555" + (1000 + i)] })
    svc.change([yan].concat(many))
    keyClick(Qt.Key_Down)
    page.list.positionViewAtEnd()
    frame()
    keyClick(Qt.Key_Return)
    compare(dialled(), "dial +14155550101")
  }
  function test_enter_in_a_search() {
    search("yan")
    keyClick(Qt.Key_Return)
    compare(dialled(), "dial +14155550101")
    svc.cbs[0](true, null)
    compare(row("Yan") !== null, true)                 // nothing moved
    keyClick(Qt.Key_Return)                            // and nobody is selected any more
    compare(svc.done.length, 1)
  }
  function test_enter_before_the_answer_calls_nobody() {
    search("yan")
    keyClick(Qt.Key_End)
    for (let i = 0; i < 3; i++) keyClick(Qt.Key_Backspace)
    typeText("two")                                    // Yan is still on screen
    keyClick(Qt.Key_Return)
    compare(dialled(), "")
  }
  function typeText(t) { for (const c of t) keyClick(c) }
  function search(t) { typeText(t); tryCompare(app.phoneBook, "searched", true); frame() }
  function hold(isRepeat) { return { key: Qt.Key_Return, text: "\r", modifiers: 0, isAutoRepeat: isRepeat, accepted: false } }
  function test_a_held_enter_counts_once() {
    keyClick(Qt.Key_Down)
    page.handleKey(hold(true))
    compare(dialled(), "")
    page.handleKey(hold(false))
    compare(dialled(), "dial +14155550101")
  }

  // ------------------------------------------------------------ the menu of numbers
  readonly property string first: "+1\u00a0415\u00a0555\u00a00103"
  readonly property string second: "+1\u00a0415\u00a0555\u00a00104"
  function open() { return find(i => i.text === first && i.parent && i.parent.parent && i.parent.parent.modelData !== undefined) }
  function test_a_held_enter_opens_the_menu_and_picks_nothing() {
    page.setTab("contacts")
    frame()
    keyClick(Qt.Key_Down); keyClick(Qt.Key_Down)
    keyPress(Qt.Key_Return)
    verify(open())
    frame()
    keyPress(Qt.Key_Return)                            // the key repeats
    keyPress(Qt.Key_Return)
    compare(dialled(), "")
    verify(open())
    keyRelease(Qt.Key_Return)
    compare(dialled(), "")
    keyClick(Qt.Key_Down)
    keyClick(Qt.Key_Return)
    compare(dialled(), "dial +14155550104")
    keyClick(Qt.Key_Return)                            // while it fades out, and after
    frame()
    compare(svc.done.length, 1)
  }
  function test_the_menu_keeps_its_person() {
    page.setTab("contacts")
    frame()
    const p = aim("Two")
    mouseClick(win, p.x, p.y)
    verify(open())
    svc.change([zoe, yan])
    frame()
    verify(open())
    const n = middle(find(i => i.text === second))
    mouseMove(win, n.x, n.y); mouseMove(win, n.x + 1, n.y)
    mousePress(win, n.x, n.y)
    svc.change([zoe])
    mouseRelease(win, n.x, n.y)
    compare(dialled(), "dial +14155550104")
    mouseClick(win, n.x, n.y)
    compare(svc.done.length, 1)
  }
  function test_the_menu_under_a_resting_pointer_keeps_the_first_number() {
    page.setTab("contacts")
    frame()
    const at = middle(row("Two"))
    keyClick(Qt.Key_Down); keyClick(Qt.Key_Down)
    mouseMove(win, 850, at.y + 26 + 4 + 4 + 44 + 2 + 20)                 // where the second number will be
    frame()
    keyClick(Qt.Key_Return)
    frame(); frame()
    keyClick(Qt.Key_Return)
    compare(dialled(), "dial +14155550103")
  }
  function test_a_call_closes_the_menu() {
    page.setTab("contacts")
    frame()
    keyClick(Qt.Key_Down); keyClick(Qt.Key_Down); keyClick(Qt.Key_Return)
    verify(open())
    svc.calls = [call("a", "incoming")]
    keyClick(Qt.Key_Return)
    compare(dialled(), "")
  }

  // ------------------------------------------------------------ a typed number
  function test_the_typed_number_at_the_press() {
    typeText("+14155550120")
    frame()
    const p = middle(find(i => String(i.title).indexOf("Call +1") === 0))
    mouseMove(win, p.x, p.y)
    mousePress(win, p.x, p.y)
    keyClick("7")
    mouseRelease(win, p.x, p.y)
    compare(dialled(), "")
    mouseClick(win, p.x, p.y)
    compare(dialled(), "dial +141555501207")
  }
  function test_the_keypad_calls_the_number_at_the_press() {
    typeText("+14155550120")
    const k = middle(find(i => i.tooltip === "Keypad"))
    mouseClick(win, k.x, k.y)
    frame()
    const b = find(i => i.text === "Call" && i.kind === "primary"), p = middle(b)
    mousePress(win, p.x, p.y)
    keyClick("7")
    mouseRelease(win, p.x, p.y)
    compare(dialled(), "")
    mousePress(win, p.x, p.y)                          // typed under a resting pointer: that is the user's own change
    mouseRelease(win, p.x, p.y)
    compare(dialled(), "dial +141555501207")
    svc.cbs[0](true, null)
    svc.calls = [call("new", "dialing")]
    mouseClick(win, p.x, p.y)                          // the second half of a double click, on what is under the keypad
    compare(svc.done.length, 1)
  }

  // ------------------------------------------------------------ calls that are going on
  function test_nothing_moves_when_calls_come_and_go() {
    const before = middle(row("Yan")).y
    for (const calls of [[call("a", "incoming")], [call("a", "active")], [call("a", "active"), call("b", "waiting")], [call("b", "active")], []]) {
      svc.calls = calls
      frame()
      compare(middle(row("Yan")).y, before)
    }
  }
  function test_a_call_starts_around_a_click_data() { return [{ tag: "incoming" }, { tag: "dialing" }, { tag: "active" }] }
  function test_a_call_starts_around_a_click(d) {
    const p = aim("Yan")
    svc.calls = [call("a", d.tag)]
    mouseClick(win, p.x, p.y)
    compare(dialled(), d.tag === "active" ? "dial +14155550101" : "")
    svc.done = []; svc.calls = []
    frame()
    mousePress(win, p.x, p.y)
    svc.calls = [call("a", d.tag)]
    mouseRelease(win, p.x, p.y)
    verify(dialled() === "" || d.tag === "active")
  }
  property var lastAt
  function calls(before, after, text, step, drawn) {
    svc.calls = before
    frame()
    const b = button(text), p = middle(b)
    lastAt = p
    mouseMove(win, 300, 40); mouseMove(win, p.x, p.y)
    frame()
    if (step === 1) { svc.calls = after; if (drawn) frame() }
    mousePress(win, p.x, p.y)
    if (step === 2) { svc.calls = after; if (drawn) frame() }
    mouseRelease(win, p.x, p.y)
    return dialled()
  }
  function test_a_click_never_reaches_another_call_data() {
    const all = []
    for (const step of [1, 2]) for (const drawn of [false, true]) for (const text of ["Answer", "Decline", "End"]) {
      const a = call("a", text === "End" ? "active" : "incoming")
      const add = (tag, after) => all.push({ tag: [text, tag, step, drawn].join(" "), text: text, before: [a], after: after, step: step, drawn: drawn })
      add("another rings", [call("b", "incoming")])
      add("another is on", [call("b", "active")])
      add("over", [])
      if (text !== "End") add("answered on the phone", [call("a", "active")])
    }
    return all
  }
  function test_a_click_never_reaches_another_call(d) {
    compare(calls(d.before, d.after, d.text, d.step, d.drawn), "")
  }
  function test_the_buttons_work() {
    compare(calls([call("a", "incoming")], [], "Answer", 0), "answer a")
    svc.calls = [call("a", "active")]                                      // a double click on Answer doesn't end it
    frame()
    const p = middle(row("Yan"))
    svc.cbs[0](true, null)
    svc.done = []
    compare(calls([call("a", "active")], [], "End", 0), "hangup a")
    svc.done = []
    svc.cbs[1](true, null)
    compare(calls([call("b", "incoming")], [], "Decline", 0), "hangup b")
  }
  function test_a_double_click_on_answer() {
    calls([call("a", "incoming")], [], "Answer", 0)
    const b = button("Answer") || button("End")
    svc.cbs[0](true, null)
    svc.calls = [call("a", "active")]
    frame()
    mousePress(win, lastAt.x, lastAt.y); mouseRelease(win, lastAt.x, lastAt.y)
    compare(dialled(), "answer a")
  }
  function test_a_call_keeps_its_row() {
    svc.calls = [call("a", "active"), call("b", "waiting")]
    frame()
    const y = middle(find(i => i.text === "b" && i.elide !== undefined)).y
    svc.calls = [call("b", "active")]
    frame()
    compare(middle(find(i => i.text === "b" && i.elide !== undefined)).y, y)
    svc.calls = [call("b", "active"), call("c", "held"), call("d", "held"), call("e", "waiting")]    // the one that rings is there
    frame()
    verify(button("Answer"))
  }

  // ------------------------------------------------------------ the rows of the calls (a narrow window: tst_calls_page_narrow.qml)
  // Wide enough, the buttons have their words.
  function test_wide_buttons_have_their_words() {
    svc.calls = [call("a", "active"), call("b", "waiting")]
    frame()
    for (const word of ["Answer", "Decline", "End"]) { compare(button(word).text, word); compare(button(word).Accessible.name, word) }
  }
  // End is inside the place where Decline was, away from Answer: the second half of a double click on Answer can't reach it.
  function test_end_stands_where_decline_was() {
    svc.calls = [call("a", "incoming")]
    frame()
    const answer = button("Answer"), decline = button("Decline")
    const a = answer.mapToItem(null, 0, 0), from = decline.mapToItem(null, 0, 0).x, to = from + decline.width
    svc.calls = [call("a", "active")]
    frame()
    const end = button("End"), e = end.mapToItem(null, 0, 0)
    verify(e.x >= from && e.x + end.width <= to, "End from " + e.x + " to " + (e.x + end.width) + ", Decline was from " + from + " to " + to)
    verify(e.x >= a.x + answer.width)
  }
  // More calls than rows: the last row counts them, after what it says itself or alone.
  function test_more_calls_than_rows() {
    svc.calls = [call("a", "active"), call("b", "held"), call("c", "held"), call("d", "held")]
    frame()
    verify(find(i => i.text === "On hold · 1 more"))
    svc.calls = [call("a", "active"), call("b", "held"), call("c", "held"), call("d", "waiting")]
    frame()
    verify(find(i => i.text === "1 more"))
  }

  // ------------------------------------------------------------ no second call by accident
  function test_no_second_call_data() {
    return [{ tag: "one rings", calls: [call("a", "incoming")], why: "Answer or decline the call first." },
            { tag: "a second one rings", calls: [call("a", "active"), call("b", "waiting")], why: "Answer or decline the call first." },
            { tag: "one is being called", calls: [call("a", "dialing")], why: "Your iPhone is already calling someone." },
            { tag: "it rings there", calls: [call("a", "alerting")], why: "Your iPhone is already calling someone." },
            { tag: "two calls", calls: [call("a", "active"), call("b", "held")], why: "End one of the two calls first." }]
  }
  function test_no_second_call(d) {
    svc.calls = d.calls
    frame()
    const r = row("Yan"), at = r.mapToItem(null, 100, r.height / 2)
    mouseMove(win, at.x, at.y)
    frame()
    const b = button("Call", r), p = middle(b)
    compare(b.disabled, true)
    compare(b.tooltip + ".", d.why)                    // the button says why
    mouseClick(win, p.x, p.y)
    compare(dialled().indexOf("dial"), -1)
    compare(app.toasts.length, 0)
    mouseMove(win, 2, 2)
    keyClick(Qt.Key_Down)                              // the keyboard reaches no button: it is told
    keyClick(Qt.Key_Return)
    compare(dialled().indexOf("dial"), -1)
    compare(app.toasts.join(), d.why)
    typeText("+14155550120")
    keyClick(Qt.Key_Return)
    compare(dialled().indexOf("dial"), -1)
    compare(app.toasts.length, 2)
  }
  function test_a_number_that_cant_be_dialled() {
    svc.change([{ name: "Yan", numbers: ["0800-EXAMPLE"] }])
    frame()
    const p = aim("Yan")
    mouseClick(win, p.x, p.y)
    compare(dialled(), "")
    compare(app.toasts.join(), "A number can only have digits, +, * and #.")
  }
  function test_no_call_while_the_iphone_isnt_ready() {
    app.callSetup.ready = false
    const p = aim("Yan")
    mouseClick(win, p.x, p.y)
    compare(dialled(), "")
    compare(app.toasts.join(), "Your iPhone isn't connected yet. Try again in a moment.")
  }
  function test_a_call_that_fails_can_be_tried_again() {
    const p = aim("Yan")
    mouseClick(win, p.x, p.y)
    mouseClick(win, p.x, p.y)                          // while the iPhone hasn't answered: once
    compare(svc.done.length, 1)
    svc.cbs[0](false, { code: "failed", message: "Your iPhone didn't take the call." })
    compare(app.toasts.join(), "Your iPhone didn't take the call.")
    frame()
    mouseClick(win, p.x, p.y)
    compare(svc.done.join(), "dial +14155550101,dial +14155550101")
  }

  // ------------------------------------------------------------ a list that can't be loaded
  // The lists are read anew (the iPhone came back), and the listener can't give them.
  function unread(error) {
    svc.contacts = "loading"
    svc.refuses = error
    svc.contacts = "ready"
    frame()
  }
  function test_a_list_that_cant_be_loaded_says_why() {
    unread({ code: "not-ready", message: "Your iPhone's recent calls couldn't be read.", fix: { label: "Open Settings", page: "settings", action: "calls" } })
    verify(find(i => i.text === "Couldn't load this list"))
    verify(find(i => i.text === "Your iPhone's recent calls couldn't be read."))
    compare(row("Yan"), null)
    let p = middle(button("Open Settings"))
    mouseClick(win, p.x, p.y)
    compare(app.went.join(), "settings calls")
    svc.asked = []
    p = middle(button("Try again"))
    mouseClick(win, p.x, p.y)
    compare(svc.asked.join(), "book-refresh,recents")     // the iPhone is asked, then the list
    svc.refuses = null
    svc.change([yan])                                    // the iPhone answered: the list comes by itself
    frame()
    verify(row("Yan"))
    compare(find(i => i.text === "Couldn't load this list"), null)
  }
  // A typed number can be called without the list.
  function test_a_number_without_the_list() {
    unread({ code: "not-ready", message: "Your iPhone's recent calls couldn't be read." })
    typeText("+14155550120")
    frame()
    compare(find(i => i.text === "Couldn't load this list"), null)
    keyClick(Qt.Key_Return)
    compare(dialled(), "dial +14155550120")
  }

  // ------------------------------------------------------------ keys the window passes on, and the keypad
  function pass(k, text) { const e = { key: k, text: text || "", modifiers: 0, isAutoRepeat: false, accepted: false }; const took = page.handleKey(e); frame(); return took }
  // A list builds its rows when it is first seen, not with the page: the tab that is open doesn't pay for the other one.
  function lists(from, all) {
    all = all || []
    const kids = (from || page).children
    for (let i = 0; i < kids.length; i++) { if (kids[i].describe !== undefined && kids[i].rowHeight !== undefined) all.push(kids[i]); else lists(kids[i], all) }
    return all
  }
  function built(list) { return list.contentItem.children.filter(r => r.person !== undefined).length }
  function test_a_list_that_isnt_seen_builds_no_rows() {
    const people = []
    for (let i = 0; i < 40; i++) people.push({ name: "Test Person " + String(i).padStart(2, "0"), numbers: ["+1415555" + (1000 + i)] })
    svc.change(people)
    frame()
    const all = lists(), recents = all.find(l => l.source === app.phoneBook.recents), contacts = all.find(l => l.source === app.phoneBook.contacts), results = all.find(l => l.source === app.phoneBook.results)
    compare(all.length, 3)
    compare(app.phoneBook.contacts.total, 40)                     // known ahead: the tab opens with its people
    verify(built(recents) >= 11, built(recents) + " rows of recent calls")
    compare(built(contacts), 0)
    compare(built(results), 0)
    page.setTab("contacts")
    frame()
    verify(built(contacts) >= 11, built(contacts) + " rows of contacts")
    verify(row("Test Person 03") !== null)
    compare(built(results), 0)
    contacts.positionViewAtIndex(20, ListView.Beginning)
    const at = contacts.contentY
    page.setTab("recents")                                        // and back: both keep their rows and their place
    frame()
    verify(built(contacts) >= 11)
    page.setTab("contacts")
    frame()
    compare(contacts.contentY, at)
    search("test person 1")
    verify(built(results) >= 10, built(results) + " results")
  }
  function test_left_and_right_switch_the_list() {
    compare(pass(Qt.Key_Right), true)
    compare(page.tab, "contacts")
    compare(pass(Qt.Key_Left), true)
    compare(page.tab, "recents")
    search("yan")
    pass(Qt.Key_Right)                                 // a search has no tabs
    compare(page.tab, "recents")
    compare(page.text, "yan")
  }
  function test_the_long_keys_move_the_selection() {
    const many = []
    for (let i = 0; i < 90; i++) many.push({ name: "P" + i, numbers: ["+1415555" + (1000 + i)] })
    svc.change(many)
    frame()
    const jump = Math.max(1, Math.floor(page.list.height / page.list.rowHeight) - 1)
    pass(Qt.Key_Down)
    compare(page.list.picked, 0)
    pass(Qt.Key_PageDown)
    compare(page.list.picked, jump)
    pass(Qt.Key_PageUp)
    compare(page.list.picked, 0)
    pass(Qt.Key_End)
    compare(page.list.picked, 89)
    pass(Qt.Key_Home)
    compare(page.list.picked, 0)
  }
  function test_escape_clears_the_search_then_the_selection() {
    search("yan")
    compare(page.list.picked, 0)
    compare(pass(Qt.Key_Escape), true)
    compare(page.text, "")
    pass(Qt.Key_Down)
    compare(page.list.picked, 0)
    compare(pass(Qt.Key_Escape), true)
    compare(page.list.picked, -1)
    compare(pass(Qt.Key_Escape), false)                // nothing left: the window may use it
  }
  function keypad() {
    const k = middle(find(i => i.tooltip === "Keypad"))
    mouseClick(win, k.x, k.y)
    frame()
  }
  function digit(d) {
    const c = find(i => i.modelData === d && i.width === 56)
    verify(c, "the key " + d)
    const p = middle(c)
    mouseClick(win, p.x, p.y)
  }
  function test_the_keypad_types_erases_and_calls() {
    keypad()
    for (const d of ["4", "1", "5", "*", "0", "#"]) digit(d)
    compare(page.text, "415*0#")
    const erase = find(i => i.Accessible.name === "Delete the last digit" && i.glyph !== undefined), e = middle(erase)
    mouseClick(win, e.x, e.y)
    mouseClick(win, e.x, e.y)
    compare(page.text, "415*")
    digit("7")
    frame()
    const b = find(i => i.text === "Call" && i.kind === "primary"), p = middle(b)
    mouseMove(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
    compare(dialled(), "dial 415*7")
    frame()
    compare(find(i => i.modelData === "5" && i.width === 56), null)      // it closed
  }
  // A name that was typed makes room for the number that is clicked.
  function test_the_keypad_starts_a_number_after_a_name() {
    typeText("yan")
    keypad()
    digit("4")
    compare(page.text, "4")
  }
  function test_the_keypad_calls_nobody_during_a_call_that_rings() {
    typeText("+14155550120")
    keypad()
    svc.calls = [call("a", "incoming")]
    frame()
    const b = find(i => i.text === "Call" && i.kind === "primary"), p = middle(b)
    compare(b.disabled, true)
    mouseClick(win, p.x, p.y)
    compare(dialled(), "")
  }
  // What was typed was for that call: it goes when the page is left, not before.
  function test_the_number_goes_with_the_page_after_its_call() {
    typeText("+14155550120")
    keyClick(Qt.Key_Return)
    svc.cbs[0](true, null)
    compare(page.text, "+14155550120")
    app.page = "home"
    compare(page.text, "")
    app.page = "calls"
    typeText("+14155550121")                           // one that wasn't called stays
    app.page = "home"
    app.page = "calls"
    compare(page.text, "+14155550121")
  }

  // ------------------------------------------------------------ the line under the title
  function test_the_subtitle_names_the_iphone_when_there_are_two() {
    const line = () => find(i => i.text === page.subtitle && i.maximumLineCount === 2)
    compare(page.subtitle, "Call with your iPhone from this computer.")
    verify(line())
    svc.phones = [{ id: "ag0", name: "Alex's iPhone" }, { id: "ag1", name: "Work" }]
    compare(page.subtitle, "Call with Alex's iPhone.")
    frame()
    verify(line())
  }

  // ------------------------------------------------------------ not on screen, and other clocks
  function test_a_hidden_page_calls_nobody() {
    typeText("+14155550120")
    svc.calls = [call("a", "active")]
    frame()
    const strip = find(i => i.send !== undefined)
    app.page = "home"
    page.callSelected()
    page.call("+14155550120", "number")
    page.callPerson({ name: "Yan", numbers: [{ number: "+14155550101" }] }, page, false)
    page.handleKey(hold(false))
    keyClick(Qt.Key_Return)
    strip.send("hangup", "a")
    compare(dialled(), "")
  }
  readonly property var realNow: Date.now
  function test_the_clock_is_set_data() { return [{ tag: "back", by: -3600000 }, { tag: "forward", by: 3600000 }] }
  function test_the_clock_is_set(d) {
    svc.calls = [call("a", "active", { since: Clock.now() / 1000 - 65 })]
    frame()
    // The seconds on screen, and what the clock that only goes forward says they are at most: the test may take as long as it likes.
    const since = svc.calls[0].since
    const shown = () => { const t = find(i => /^\d+:\d\d$/.test(i.text || "")).text.split(":"); return Number(t[0]) * 60 + Number(t[1]) }
    const atMost = () => Math.floor(Clock.now() / 1000 - since)
    let s = shown()
    verify(s >= 65 && s <= atMost(), "shows " + s)
    Date.now = () => realNow() + d.by
    try {
      Date.passed = (Date.passed || 0) + 10000
      svc.calls = [call("a", "active", svc.calls[0]), call("b", "held")]            // drawn again
      tryVerify(() => shown() >= 75)                   // at the strip's next tick
      s = shown()
      verify(s <= atMost(), "shows " + s)
      compare(calls([svc.calls[0]], [], "End", 0), "hangup a")
      svc.done = []; svc.calls = []
      frame()
      const p = aim("Yan")
      mouseClick(win, p.x, p.y)
      compare(dialled(), "dial +14155550101")
    } finally { Date.now = realNow }
  }
}
