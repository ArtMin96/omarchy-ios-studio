import QtQuick
import QtTest
import "../../services"

// services/PhoneBook.qml, the pictures: a row that shows a contact has its picture, however many rows there are and
// wherever the list was scrolled to meanwhile, and the bounds still hold. The listener stand-in keeps files as the real
// one does (helper/iosstudio/calls/phonebook.py, picture(): 64, the one asked for longest ago goes first).
TestCase {
  id: test
  name: "PhoneBookPhotos"

  Component {
    id: serviceComponent
    QtObject {
      property bool connected: true
      property string contacts: "ready"
      property int book: 1
      property string folder: "/run/x"
      property var waiting: []
      property var files: []                 // ids, the oldest first
      property int photosAsked: 0
      function request(cmd, cb) {
        if (cmd.cmd === "photo") { photosAsked++; waiting.push({ cmd: cmd, cb: cb }) }
        else if (cb) cb(true, null, { total: 0, items: [] })
      }
      function path(id) { return folder + "/call-photos/" + id + ".jpg" }
      function has(path) { return files.some(id => path === test.svc.path(id)) }
      function flush() {
        while (waiting.length) {
          const w = waiting.shift(), id = w.cmd.contact
          files = files.filter(x => x !== id).concat([id]).slice(-64)
          w.cb(true, null, { path: path(id) })
        }
      }
    }
  }
  Component { id: bookComponent; PhoneBook {} }

  property var svc
  property var book
  function init() {
    svc = createTemporaryObject(serviceComponent, test)
    book = createTemporaryObject(bookComponent, test, { svc: svc, active: true })
  }
  function ids(from, to) { const all = []; for (let i = from; i < to; i++) all.push("p" + i); return all }
  function show(from, to) { ids(from, to).forEach(id => book.wantPhoto(id)) }
  function hide(from, to) { ids(from, to).forEach(id => book.forgetPhoto(id)) }
  function without(from, to) { return ids(from, to).filter(id => book.photo(id) === "" || !svc.has(book.photo(id))) }

  // A tall window: 30 rows ask at once, before the first answer.
  function test_every_row_on_screen_gets_its_picture() {
    show(0, 30)
    svc.flush()
    compare(without(0, 30), [])
    compare(svc.photosAsked, 30)
  }
  // 40 rows down and back: the rows at the top that never left what is kept don't lose theirs to the ones that come back.
  function test_down_and_back() {
    show(0, 16)
    svc.flush()
    for (let i = 16; i < 56; i++) { hide(i - 16, i - 15); show(i, i + 1); svc.flush() }      // one row out, one in
    for (let i = 55; i >= 16; i--) { hide(i, i + 1); show(i - 16, i - 15); svc.flush() }
    compare(without(0, 16), [])
    verify(Object.keys(book._photos).length <= book.maxPhotos, Object.keys(book._photos).length + " paths")
  }
  // Rows that are on screen keep theirs while others go by (another list, a search).
  function test_a_picture_on_screen_is_never_the_one_that_goes() {
    show(0, 12)
    svc.flush()
    for (let i = 100; i < 150; i++) { show(i, i + 1); svc.flush(); hide(i, i + 1) }
    compare(without(0, 12), [])
    compare(svc.photosAsked, 62)                                   // none twice: the listener has room for these
    for (let i = 150; i < 250; i++) { show(i, i + 1); svc.flush(); hide(i, i + 1) }
    compare(without(0, 12), [])                                    // asked for again when the listener deleted theirs
    compare(Object.keys(book._photos).length, book.maxPhotos)
    verify(svc.photosAsked <= 162 + 12 * 3, svc.photosAsked + " asked")
  }
  // More rows at once than the listener keeps files: the ones asked for first have none, and nothing is asked twice.
  function test_more_rows_than_files() {
    show(0, 64)
    svc.flush()
    compare(without(0, 64), [])
    compare(svc.photosAsked, 64)
    show(64, 200)                                                  // 200 rows that never go
    svc.flush()
    compare(svc.photosAsked, 64 + 1 + book.maxPhotos)              // one out at once, as many waiting as there are files; none twice
    const kept = Object.keys(book._photos)
    compare(kept.length, book.maxPhotos)
    compare(kept.filter(id => !svc.has(book.photo(id))), [])       // no path without its file
    for (let i = 300; i < 500; i++) book.wantPhoto("p" + i)        // and 200 more before any answer
    verify(book._wanted.length <= book.maxPhotos, book._wanted.length + " waiting")
  }
  // A row that shows the same contact as another one (a search result and the list under it) counts for itself.
  function test_two_rows_with_one_contact() {
    show(0, 1)
    show(0, 1)
    svc.flush()
    compare(svc.photosAsked, 1)
    hide(0, 1)
    for (let i = 100; i < 160; i++) { show(i, i + 1); svc.flush(); hide(i, i + 1) }
    compare(without(0, 1), [])                                     // still on screen once
    hide(0, 1)
    hide(0, 1)                                                     // once too often changes nothing
    for (let i = 200; i < 270; i++) { show(i, i + 1); svc.flush(); hide(i, i + 1) }
    compare(book.photo("p0"), "")
    verify(Object.keys(book._shown).length === 0)
  }
  // A row that left before its picture was asked for doesn't get one; nothing of it is kept.
  function test_rows_that_went_by() {
    show(0, 30)
    hide(0, 20)
    svc.flush()
    compare(svc.photosAsked, 11)                                   // the one that was out already, and the ten that stayed
    compare(without(20, 30), [])
  }
  function test_everything_is_forgotten_with_the_page() {
    show(0, 5)
    svc.flush()
    book.active = false
    compare(book.photo("p0"), "")
    compare(Object.keys(book._photos).length, 0)
    hide(0, 5)                                                     // its rows go
    book.active = true
    show(0, 5)
    svc.flush()
    compare(without(0, 5), [])
  }
}
