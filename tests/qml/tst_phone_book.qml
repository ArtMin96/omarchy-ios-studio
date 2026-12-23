import QtQuick
import QtTest
import "../../services"
import "../../lib/PhoneBook.js" as Book
import "../../lib/Calls.js" as Calls

// The Calls page's data: checking what the iPhone sent, words and initials, and PagedList / PhoneBook against a
// stand-in for the listener (no socket). Run by tests/qml/test_qml_core.py.
TestCase {
  id: test
  name: "PhoneBook"

  // ---------------------------------------------------------------- texts
  function test_contact() {
    const c = Book.contact({ id: "p1", name: "Anna\u202e\n Petrosyan", photo: "/etc/passwd", numbers: [
      { label: "mobile", number: "+14155550100" }, null, { label: 3, number: "" }, { number: 5 },
      { label: "a", number: "1" }, { label: "b", number: "2" }, { label: "c", number: "3" }, { label: "d", number: "4" }, { label: "e", number: "5" }] })
    compare(c.name, "Anna Petrosyan")
    compare(c.photo, false)
    compare(c.numbers.length, 5)
    compare(c.numbers[0].number, "+14155550100")
    for (const bad of [null, 3, "x", {}, { id: 4 }, { id: "" }]) compare(Book.contact(bad), null)
    compare(Book.contact({ id: "p", name: "x".repeat(5000) }).name.length, 80)
  }
  function test_recent() {
    const r = Book.recent({ id: "p1", name: "Ben", number: "+14155550100", kind: "missed", time: 1000, count: 3, photo: true })
    compare(Book.recentLine(r, t => "t" + t), "3 missed calls · t1000")
    compare(Book.recentLine(Book.recent({ kind: "outgoing", time: "now", count: -4 }), t => t), "Outgoing call")
    compare(Book.title(Book.recent({ kind: "incoming", number: "+14155550123" })), "+1\u00a0415\u00a0555\u00a00123")
    compare(Book.recent({ kind: "incoming" }).numbers.length, 0)   // a caller who hid the number (title: test_title)
    compare(Book.recent({ kind: "toString" }), null)
    compare(Book.recent({ kind: "video" }), null)
  }
  // Who a row is: the name, else the number. One without either has the app's one name for it, the same as in the
  // popup and in the recent calls (Calls.HIDDEN), never a second wording.
  function test_title() {
    compare(Book.title(Book.contact({ id: "p1", name: "Anna Petrosyan", numbers: [{ label: "", number: "+14155550123" }] })), "Anna Petrosyan")
    compare(Book.title(Book.contact({ id: "p2", name: "", numbers: [{ label: "", number: "+14155550123" }] })), "+1\u00a0415\u00a0555\u00a00123")
    for (const row of [Book.contact({ id: "p3", name: "", numbers: [] }), Book.recent({ kind: "incoming" })]) {
      compare(Book.title(row), Calls.HIDDEN)
      compare(Book.title(row), Calls.past(row))
    }
    compare(Calls.HIDDEN, "Hidden number")
  }
  function test_numberLine() {
    const n = (...labels) => ({ name: "A", numbers: labels.map(l => ({ label: l, number: "1" })) })
    compare(Book.numberLine(n("work")), "work · 1")               // the number the row dials is always in it (tst_calls_row_dials.qml)
    compare(Book.numberLine(n("")), "1")
    compare(Book.numberLine(n("a", "b")), "2 numbers")
    compare(Book.numberLine(n()), "No number")
    compare(Book.key({ id: "3-1", numbers: [] }), "3-1")
    compare(Book.key({ id: "", numbers: [{ label: "", number: "+14155550123" }] }), "+14155550123")
    verify(Book.key({ id: "", numbers: [] }) !== "")               // "" would mean that nobody is being called
    // found by digits: that number, with its label
    const p = { name: "A", numbers: [{ label: "mobile", number: "+14155550123" }, { label: "", number: "+447700900199" }] }
    compare(Book.numberLine(p, "(555) 01"), "mobile · +1\u00a0415\u00a0555\u00a00123")
    compare(Book.numberLine(p, "0199"), "+44\u00a0770\u00a0090\u00a00199")
    compare(Book.numberLine(p, "99"), "2 numbers")
    compare(Book.numberLine(p, "ann"), "2 numbers")
  }
  function test_initials_data() {
    return [{ name: "Anna Petrosyan", want: "AP" }, { name: "anna maria de silva", want: "AS" }, { name: "Dentist", want: "D" },
            { name: "Rosa Moreau-Silva", want: "RS" }, { name: "Արամ Սարգսյան", want: "ԱՍ" }, { name: "李 小龙", want: "李小" },
            { name: "+1 415 555 0100", want: "" }, { name: "", want: "" }, { name: "(work) Ben", want: "B" }, { name: "Émile Zola", want: "ÉZ" }]
  }
  function test_initials(d) { compare(Book.initials(d.name), d.want) }

  function test_wantedPage() {
    const have = (...pages) => p => pages.indexOf(p) >= 0
    compare(Book.wantedPage(0, 10, -1, 50, have()), 0)
    compare(Book.wantedPage(0, 10, 0, 50, have()), -1)
    compare(Book.wantedPage(45, 55, 500, 50, have(0)), 1)
    compare(Book.wantedPage(0, 10, 500, 50, have(0)), 1)          // the next one, before it's needed
    compare(Book.wantedPage(0, 10, 30, 50, have(0)), -1)
    compare(Book.wantedPage(9990, 9999, 10000, 50, have()), 199)
    compare(Book.farPages([0, 1, 2, 9], 9, 2).sort(), [0, 1])
  }

  // ---------------------------------------------------------------- lists
  Component {
    id: serviceComponent
    QtObject {
      property bool connected: true
      property string contacts: "ready"
      property int book: 1
      property string folder: "/run/x"
      property var asked: []
      property var waiting: []
      property int people: 10000
      property int short: 50             // answers with at most this many items
      function request(cmd, cb) { asked.push(cmd); waiting.push({ cmd: cmd, cb: cb }) }
      function lists() { return asked.filter(c => c.cmd === "contacts") }
      function answer(w) {
        if (!w.cb) return
        const c = w.cmd
        if (c.cmd === "photo") return w.cb(true, null, { path: c.contact === "p7" ? "/etc/passwd" : "/run/x/call-photos/" + c.contact + ".jpg" })
        const total = c.cmd === "recents" ? 3 : c.query === "" ? people : c.query === "none" ? 0 : 60
        const items = []
        for (let i = c.offset; i < Math.min(total, c.offset + Math.min(c.limit, short)); i++)
          items.push(c.cmd === "recents" ? { id: "p" + i, kind: "missed", number: "1" } : { id: "p" + i, name: c.query + i, numbers: [] })
        w.cb(true, null, { total: total, items: items })
      }
      function flush() { while (waiting.length) answer(waiting.shift()) }
    }
  }
  Component { id: bookComponent; PhoneBook {} }

  function make(over) {
    const svc = createTemporaryObject(serviceComponent, test, over || {})
    const book = createTemporaryObject(bookComponent, test, { svc: svc, active: true })
    return { svc: svc, book: book }
  }

  function test_pages() {
    const m = make(), list = m.book.contacts
    m.svc.flush()
    compare(list.total, 10000)
    compare(list.row(3).name, "3")
    compare(list.row(9000), null)
    list.show(9000, 9010)
    m.svc.flush()
    compare(list.row(9005).name, "9005")
    // scrolling through everything keeps a few pages only
    for (let i = 0; i < 10000; i += 40) { list.show(i, i + 12); m.svc.flush() }
    verify(Object.keys(list._d.pages).length <= list.maxPages)
    compare(list.row(9999).name, "9999")
  }
  function test_oneRequestAtATime() {
    const m = make(), list = m.book.contacts
    m.svc.flush()
    const before = m.svc.lists().length
    for (let i = 0; i < 5000; i += 100) list.show(i, i + 12)       // a flick, faster than the answers
    compare(m.svc.lists().length, before + 1)
    m.svc.flush()
    compare(list.row(4900).name, "4900")
    verify(m.svc.lists().length <= before + 4)
  }
  function test_shortAnswers() {
    const m = make({ short: 7 })
    m.svc.flush()
    compare(m.book.contacts.row(49).name, "49")
    compare(m.svc.lists()[1].offset, 7)
    compare(m.svc.lists()[1].limit, 43)
  }
  function test_searchDebouncedAndStaleDropped() {
    const m = make(), book = m.book
    m.svc.flush()
    const before = m.svc.lists().length
    for (const q of ["a", "an", "ann"]) book.query = q
    compare(m.svc.lists().length, before + 1)                      // the first letter at once, the rest together
    compare(book.searched, false)
    compare(m.svc.waiting[0].cmd.query, "a")
    tryCompare(book, "_asked", "ann")
    compare(m.svc.waiting.length, 1)                               // asked when the first answer is here, not on top of it
    m.svc.answer(m.svc.waiting.shift())
    compare(book.results.total, -1)                                // the answer about "a" isn't shown
    compare(m.svc.waiting[0].cmd.query, "ann")
    book.query = "none"
    tryCompare(book, "_asked", "none")
    m.svc.flush()
    compare(book.results.total, 0)
    compare(book.searched, true)
    compare(book.contacts.total, 10000)                            // the contacts stay as they were
    book.query = ""
    compare(book.results.total, -1)
  }
  function test_changedBook() {
    const m = make(), list = m.book.contacts
    m.svc.flush()
    list.show(200, 210)
    m.svc.flush()
    m.svc.people = 5000
    m.svc.book = 2
    verify(list.row(205) !== null)                                 // the old rows stay until the new ones are there
    m.svc.flush()
    compare(list.total, 5000)
    compare(list.row(205).name, "205")
  }
  function test_listGotShorter() {
    const m = make(), list = m.book.contacts
    m.svc.flush()
    list.show(9000, 9010)
    m.svc.flush()
    m.svc.people = 20
    m.svc.book = 2
    m.svc.flush()
    compare(list.total, 20)
    compare(list.row(19).name, "19")
  }
  function test_forgetsWhenInactive() {
    const m = make(), book = m.book
    m.svc.flush()
    book.wantPhoto("p1")
    m.svc.flush()
    compare(book.photo("p1"), "/run/x/call-photos/p1.jpg")
    book.active = false
    compare(book.contacts.total, -1)
    compare(book.contacts.row(0), null)
    compare(book.photo("p1"), "")
    const n = m.svc.asked.length
    book.contacts.show(0, 10); book.wantPhoto("p2"); book.query = "x"
    wait(200)
    compare(m.svc.asked.length, n)
  }
  // However often the lists change while the listener is slow, each has one question out: never "busy", nothing to retry.
  function test_questionsDontPileUp() {
    const m = make(), book = m.book
    m.svc.flush()
    book.query = "a"
    book.wantPhoto("p1")
    for (let i = 2; i < 40; i++) { m.svc.book = i; book.query = "a" + i }
    tryCompare(book, "_asked", "a39")
    compare(m.svc.waiting.length, 4)
    m.svc.flush()
    compare(book.results.row(0).name, "a390")
    compare(book.searched, true)
    compare(book.photo("p1"), "/run/x/call-photos/p1.jpg")
    // left and opened again before the answers came
    m.svc.book = 40
    book.wantPhoto("p2")
    book.active = false
    book.forgetPhoto("p2")                                         // its row went with the list
    book.active = true
    verify(m.svc.waiting.length <= 5)                              // four old ones and the new "read them again"
    book.wantPhoto("p3")
    m.svc.flush()
    compare(book.contacts.total, 10000)
    compare(book.photo("p2"), "")
    compare(book.photo("p3"), "/run/x/call-photos/p3.jpg")
  }
  function test_a_failed_picture_is_asked_for_again_with_its_row() {
    const m = make(), book = m.book
    m.svc.flush()
    book.wantPhoto("p2")
    m.svc.waiting.shift().cb(false, { code: "timeout", message: "" }, null)
    compare(m.svc.waiting.length, 0)
    book.wantPhoto("p2")
    compare(m.svc.waiting.length, 1)
  }
  function test_hold() {
    const m = make(), list = m.book.contacts
    m.svc.flush()
    list.hold = true
    m.svc.people = 5000
    m.svc.book = 2
    m.svc.flush()
    compare(list.total, 10000)
    verify(list.late)
    list.show(100, 110)                                            // scrolled on: no mix of old and new pages
    m.svc.flush()
    compare(list.total, 5000)
    verify(!list.late)
    m.svc.people = 4000
    m.svc.book = 3
    m.svc.flush()
    compare(list.total, 5000)
    list.hold = false
    m.svc.flush()
    compare(list.total, 4000)
    list.hold = true
    list.reload(true)                                              // other rows were asked for: that doesn't wait
    m.svc.people = 3000
    m.svc.flush()
    compare(list.total, 3000)
  }
  function test_failure() {
    const m = make(), list = m.book.contacts
    while (m.svc.waiting.length) { const w = m.svc.waiting.shift(); if (w.cb) w.cb(false, { code: "timeout", message: "Late" }, null) }
    compare(list.error.message, "Late")
    compare(list.loaded, false)
    wait(400)
    compare(m.svc.waiting.length, 0)                               // no loop on its own
    list.reload(true)
    m.svc.flush()
    compare(list.error, null)
    compare(list.total, 10000)
  }
  function test_photos() {
    const m = make(), book = m.book
    m.svc.flush()
    book.wantPhoto("p7")
    m.svc.flush()
    compare(book.photo("p7"), "")                                  // outside the listener's folder
    for (let i = 100; i < 300; i++) { book.wantPhoto("p" + i); m.svc.flush(); book.forgetPhoto("p" + i) }      // rows that go by
    compare(Object.keys(book._photos).length, book.maxPhotos)
    const n = m.svc.asked.length
    for (let i = 300; i < 400; i++) book.wantPhoto("p" + i)        // rows that come before any answer: one asked for
    compare(m.svc.asked.length, n + 1)
    verify(book._wanted.length <= book.maxPhotos)
    for (let i = 300; i < 400; i++) book.forgetPhoto("p" + i)      // and go: nobody waits
    compare(book._wanted.length, 0)
    compare(Object.keys(book._shown), ["p7"])
  }
}
