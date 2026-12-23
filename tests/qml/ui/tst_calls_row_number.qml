import QtQuick
import QtTest
import "../pages"
import "../services"

// pages/CallsPage.qml: a row shows the number its button dials, and a number that isn't an ordinary one (a service code
// with * or #, lib/PhoneBook.js checkFirst) is never dialled by a row, the menu of numbers or a search result: it goes
// to the number field, and only the user's next, own click or Enter calls it. Real clicks and keys; no test waits for a
// time to pass.
TestCase {
  id: test
  name: "CallsRowNumber"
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
      function toast(text) { toasts.push(text) }
      function toastError(e) { toasts.push(e.message) }
      function nav(page, params) {}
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
        property var people: []              // {name, numbers: [[label, number]], kind}
        property var done: []                // "dial +1…"
        property var cbs: []
        function dial(phone, number, cb) { done.push("dial " + number); cbs.push(cb) }
        function request(cmd, cb) {
          if (!cb) return
          if (cmd.cmd === "photo") return cb(true, null, { path: "" })
          let rows = people
          if (cmd.cmd === "contacts" && cmd.query) {
            const q = cmd.query.toLowerCase(), digits = q.replace(/[^0-9]/g, "")
            rows = rows.filter(p => p.name.toLowerCase().startsWith(q) || (digits.length >= 3 && p.numbers.some(n => n[1].replace(/[^0-9]/g, "").includes(digits))))
          }
          const items = rows.slice(cmd.offset, cmd.offset + cmd.limit)
            .map(p => cmd.cmd === "contacts" ? { id: book + p.name, name: p.name, photo: false, numbers: p.numbers.map(n => ({ label: n[0], number: n[1] })) }
                                             : { id: book + p.name, name: p.name, photo: false, number: p.numbers.length ? p.numbers[0][1] : "", kind: p.kind || "missed", time: 1000, count: 1 })
          cb(true, null, { total: rows.length, items: items })
        }
        function change(rows) { people = rows; book++ }
      }
      property var phoneBook: PhoneBook { svc: app.calls; active: true }
    }
  }
  Component { id: pageComponent; CallsPage { } }

  readonly property string forward: "**21*+19005550199#"          // "forward all my calls to …"
  readonly property string plain: "+1\u00a0415\u00a0555\u00a00101"
  readonly property var one: ({ name: "Test Person", numbers: [["mobile", "+14155550101"]] })
  readonly property var bare: ({ name: "Sample Person", numbers: [["", "+14155550102"]] })
  readonly property var coded: ({ name: "Test Code", numbers: [["mobile", forward]] })
  readonly property var several: ({ name: "Test Several", numbers: [["mobile", "+14155550103"], ["work", forward]] })
  readonly property var hidden: ({ name: "", numbers: [] })
  readonly property var nameless: ({ name: "", numbers: [["", "+14155550105"]] })
  readonly property var lengthy: ({ name: "Test Long", numbers: [["a label that is as long as a label of the iPhone gets", "+123456789012345"]] })
  readonly property var tooLong: ({ name: "Test Longer", numbers: [["", "1234567890".repeat(4)]] })
  readonly property var paused: ({ name: "Test Pause", numbers: [["", "+14155550101,,123#"]] })
  property var app
  property var page
  property var svc

  function init() {
    app = createTemporaryObject(appComponent, test)
    svc = app.calls
    svc.change([coded, one, bare, several, hidden, nameless, lengthy, tooLong, paused])
    open(1000)
  }
  function open(wide) {
    if (page) page.destroy()
    page = pageComponent.createObject(test, { app: app, width: wide, height: 700 })
    page.setTab("contacts")
    page.focusSearch()
    frame()
    mouseMove(win, 2, 2)
  }
  function cleanup() { page.destroy(); page = null; wait(0) }

  readonly property Item win: Window.window ? Window.window.contentItem : null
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
  function anyButton(inside) { return find(i => i.kind !== undefined && i.text !== undefined && i.clicked !== undefined, inside) }
  function middle(item) { return item.mapToItem(null, item.width / 2, item.height / 2) }
  function frame() { win.Window.window.update(); waitForRendering(page) }
  function dialled() { return svc.done.join() }
  function says(item, text) { return find(i => typeof i.text === "string" && i.text.includes(text), item) !== null }
  function field() { return find(i => i.placeholder !== undefined && i.focusField !== undefined) }
  // The pointer on the button of a row, coming from the left as a hand does: where it is.
  function aim(title) {
    const r = row(title)
    verify(r, "a row " + title)
    const at = r.mapToItem(null, 0, r.height / 2)
    mouseMove(win, at.x + 100, at.y)
    frame()
    const b = anyButton(r)
    verify(b, "a button on " + title)
    const p = middle(b)
    mouseMove(win, p.x, p.y)
    frame()
    return p
  }
  function click(p) { mouseClick(win, p.x, p.y); frame() }
  // The row "Call <number>" of the number field, and the pointer brought to it by hand.
  function numberRow() { return find(i => String(i.title).indexOf("Call ") === 0 && i.acted !== undefined) }
  function goTo(item) { const p = middle(item); mouseMove(win, p.x - 40, p.y + 3); mouseMove(win, p.x - 20, p.y + 1); mouseMove(win, p.x, p.y); frame(); return p }
  function typeText(t) { for (const c of t) keyClick(c) }

  // ------------------------------------------------------------ a row shows what it dials

  function test_a_contact_shows_its_number() {
    verify(says(row("Test Person"), "mobile"))
    verify(says(row("Test Person"), plain))
    verify(says(row("Sample Person"), "+1\u00a0415\u00a0555\u00a00102"))
    verify(says(row("Test Code"), forward))
    verify(says(row("Test Several"), "2 numbers"))                // its button opens the menu, which shows them
    verify(!says(row("Test Several"), "0103"))
    const p = aim("Test Person")
    click(p)
    compare(dialled(), "dial +14155550101")                       // and that is the number
  }
  function test_a_recent_call_shows_its_number() {
    page.setTab("recents")
    frame()
    verify(says(row("Test Person"), "Missed call"))
    verify(says(row("Test Person"), plain))
    verify(says(row("Test Code"), forward))
    const own = row("+1\u00a0415\u00a0555\u00a00105")              // nobody's name: the title is the number, said once
    verify(own)
    compare(find(i => i !== undefined && typeof i.text === "string" && i.text.includes("0105") && !i.font.bold, own), null)
    verify(row("Hidden number"))
    click(aim("Test Person"))
    compare(dialled(), "dial +14155550101")
  }
  // The number is the last to give way: at the narrowest window it is whole, and the label is cut.
  function test_the_number_stays_whole_in_a_narrow_window_data() { return [{ tag: "wide", width: 1000 }, { tag: "narrow", width: 380 }] }
  function test_the_number_stays_whole_in_a_narrow_window(d) {
    open(d.width)
    const r = row("Test Long")
    const number = find(i => typeof i.text === "string" && i.text.includes("+1\u00a023\u00a0456"), r)
    verify(number, "the number of Test Long")
    compare(number.truncated, false)
    const label = find(i => typeof i.text === "string" && i.text.indexOf("a label") === 0, r)
    verify(label)
    compare(label.truncated, d.width < 500)
    verify(label.x + label.width <= number.x + 0.5)
    compare(Math.round(number.x), Math.round(label.x + label.contentWidth))      // the number follows the words, cut or not: no hole
    // With its button: nothing reaches under it, and it is inside the row.
    const p = aim("Test Long"), b = anyButton(r)
    const left = b.mapToItem(r, 0, 0).x
    verify(left + b.width <= r.width, "the button ends at " + (left + b.width) + " of " + r.width)
    verify(number.x + number.width <= left, "the number ends at " + (number.x + number.width) + ", the button starts at " + left)
    compare(number.truncated, false)
    compare(Math.round(number.x), Math.round(label.x + label.contentWidth))
  }

  // ------------------------------------------------------------ a number that isn't an ordinary one

  function test_a_click_never_dials_a_code_data() { return [{ tag: "contacts", tab: "contacts" }, { tag: "recents", tab: "recents" }] }
  function test_a_click_never_dials_a_code(d) {
    page.setTab(d.tab)
    frame()
    const p = aim("Test Code")
    const b = anyButton(row("Test Code"))
    compare(b.text, "Check first")                                // the button says what it does
    verify(b.tooltip !== "")
    click(p)
    compare(dialled(), "")
    compare(page.text, forward)                                   // in the number field, whole
    verify(field().editing)
    const call = numberRow()
    verify(call, "the row that calls what is in the field")
    compare(call.title, "Call " + forward)
    compare(app.toasts.length, 0)
  }
  // The second half of a double click lands on what came up under the pointer: that isn't the user's go-ahead.
  function test_a_double_click_never_dials_a_code_data() { return [{ tag: "the first row", who: "Test Code", rows: [coded, one] }, { tag: "a row further down", who: "Test Code", rows: [one, bare, coded] }] }
  function test_a_double_click_never_dials_a_code(d) {
    svc.change(d.rows)
    frame()
    const p = aim(d.who)
    mouseClick(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
    frame()
    mouseClick(win, p.x, p.y)
    mouseClick(win, p.x + 2, p.y + 1)                             // a hand isn't still to the pixel
    compare(dialled(), "")
    compare(page.text, forward)
  }
  // Then it is the user's: a click on "Call …" after the pointer went there, or Enter.
  function test_the_users_own_click_calls_it() {
    click(aim("Test Code"))
    const p = goTo(numberRow())
    click(p)
    compare(dialled(), "dial " + forward)
  }
  function test_enter_never_dials_a_code_but_the_next_enter_does() {
    keyClick(Qt.Key_Down)                                         // Test Code is the first row
    compare(page.list.selected.name, "Test Code")
    keyClick(Qt.Key_Return)
    compare(dialled(), "")
    compare(page.text, forward)
    keyPress(Qt.Key_Return, Qt.NoModifier)                        // held on: it counts once, for nothing new
    compare(dialled(), "dial " + forward)
  }
  function test_a_held_enter_never_dials_a_code() {
    keyClick(Qt.Key_Down)
    page.handleKey({ key: Qt.Key_Return, text: "\r", modifiers: 0, isAutoRepeat: false, accepted: false })
    for (let i = 0; i < 5; i++) page.handleKey({ key: Qt.Key_Return, text: "\r", modifiers: 0, isAutoRepeat: true, accepted: false })
    compare(dialled(), "")
    compare(page.text, forward)
  }
  // After Enter put it there, a click is a new decision wherever the pointer rests.
  function test_a_click_after_enter_calls_it() {
    keyClick(Qt.Key_Down)
    keyClick(Qt.Key_Return)
    frame()
    const p = middle(numberRow())
    mouseMove(win, p.x, p.y)
    click(p)
    compare(dialled(), "dial " + forward)
  }
  // What the user types under a resting pointer is theirs too.
  function test_typing_on_makes_it_the_users_number() {
    const p = aim("Test Code")
    click(p)
    keyClick(Qt.Key_Backspace)                                    // the # at its end
    frame()
    const at = middle(numberRow())
    mouseMove(win, at.x, at.y)
    click(at)
    compare(dialled(), "dial " + forward.slice(0, -1))
  }
  function test_a_number_longer_than_a_number_is_goes_to_the_field() {
    page.list.positionViewAtEnd()
    frame()
    const p = aim("Test Longer")
    compare(anyButton(row("Test Longer")).text, "Check first")
    click(p)
    compare(dialled(), "")
    compare(page.text, "1234567890".repeat(4))
  }
  // Pauses are dialled from nowhere: the click says why.
  function test_a_number_with_a_pause_is_never_dialled() {
    page.list.positionViewAtEnd()
    frame()
    const p = aim("Test Pause")
    compare(anyButton(row("Test Pause")).text, "Call")
    click(p)
    compare(dialled(), "")
    compare(page.text, "")
    compare(app.toasts.join(), "A number can only have digits, +, * and #.")
  }

  // ------------------------------------------------------------ the menu of numbers

  function menuRow(text) { return find(i => i.modelData !== undefined && i.modelData.number !== undefined && says(i, text)) }
  function test_the_menu_never_dials_a_code_data() { return [{ tag: "by a click" , key: false }, { tag: "by Enter", key: true }] }
  function test_the_menu_never_dials_a_code(d) {
    const p = aim("Test Several")
    compare(anyButton(row("Test Several")).text, "Call")
    click(p)
    const code = menuRow(forward)
    verify(code, "the menu's row of the code")
    verify(says(code, "Check first"))                             // it says what a pick does
    verify(!says(menuRow("0103"), "Check first"))
    if (d.key) { keyClick(Qt.Key_Down); keyClick(Qt.Key_Return); keyClick(Qt.Key_Return) }
    else {
      const n = middle(code)
      mouseMove(win, n.x - 3, n.y); mouseMove(win, n.x, n.y)
      mouseClick(win, n.x, n.y)
      mouseClick(win, n.x, n.y)                                   // a double click
      frame()
      mouseClick(win, n.x, n.y)
    }
    if (!d.key) compare(dialled(), "")
    else compare(dialled(), "dial " + forward)                    // Enter, and Enter again for what the field then shows
    compare(page.text, forward)
  }
  function test_the_menu_still_calls_an_ordinary_number() {
    click(aim("Test Several"))
    const n = middle(menuRow("0103"))
    mouseMove(win, n.x - 3, n.y); mouseMove(win, n.x, n.y)
    mouseClick(win, n.x, n.y)
    compare(dialled(), "dial +14155550103")
  }

  // ------------------------------------------------------------ search results

  function test_a_search_result_never_dials_a_code() {
    typeText("test c")
    tryCompare(app.phoneBook, "searched", true)
    frame()
    verify(says(row("Test Code"), forward))
    keyClick(Qt.Key_Return)                                       // the first result is selected
    compare(dialled(), "")
    compare(page.text, forward)
    tryCompare(app.phoneBook, "searched", true)
    frame()
    compare(numberRow().title, "Call " + forward)
  }
  function test_a_search_result_shows_its_number() {
    typeText("sample")
    tryCompare(app.phoneBook, "searched", true)
    frame()
    verify(says(row("Sample Person"), "+1\u00a0415\u00a0555\u00a00102"))
    keyClick(Qt.Key_Return)
    compare(dialled(), "dial +14155550102")
  }
}
