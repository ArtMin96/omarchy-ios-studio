import QtQuick
import QtTest
import "../components/people"
import "../services"

// components/people/PeopleList.qml with services/PhoneBook.qml: every row on screen whose contact has a picture shows
// it, in a tall window and after the list was scrolled away and back, and no more is kept than the bounds say. The
// listener stand-in keeps 64 files as the real one does, and answers when the test says.
TestCase {
  id: test
  name: "PeopleListPhotos"
  when: windowShown
  width: 600
  height: 1560
  visible: true

  Component {
    id: rig
    Item {
      property alias svc: svc_
      property alias book: book_
      property alias list: view
      QtObject {
        id: svc_
        property bool connected: true
        property string contacts: "ready"
        property int book: 1
        property string folder: "/run/x"
        property var waiting: []
        property var files: []               // ids, the one asked for longest ago first
        property int most: 0                 // files there ever were at once
        property int photosAsked: 0
        function request(cmd, cb) {
          if (cmd.cmd === "photo") { photosAsked++; waiting.push({ cmd: cmd, cb: cb }); return }
          if (!cb) return
          const items = []
          if (cmd.cmd === "contacts" && cmd.query === "")
            for (let i = cmd.offset; i < Math.min(1000, cmd.offset + cmd.limit); i++) items.push({ id: "1-" + i, name: "Test Person " + i, photo: true, numbers: [{ label: "", number: "1" }] })
          cb(true, null, { total: items.length ? 1000 : 0, items: items })
        }
        function has(path) { return files.some(id => path === folder + "/call-photos/" + id + ".jpg") }
        function flush() {
          while (waiting.length) {
            const w = waiting.shift(), id = w.cmd.contact
            files = files.filter(x => x !== id).concat([id]).slice(-64)
            most = Math.max(most, files.length)
            w.cb(true, null, { path: folder + "/call-photos/" + id + ".jpg" })
          }
        }
      }
      PhoneBook { id: book_; svc: svc_; active: true }
      PeopleList {
        id: view
        source: book_.contacts
        photos: book_
        width: 600
        describe: function(p) { return { title: p.name, detail: "", number: "", level: "" } }
      }
    }
  }

  property var svc
  property var book
  property var list
  function make(height) {
    const made = createTemporaryObject(rig, test)
    svc = made.svc; book = made.book; list = made.list
    list.height = height
    frame()
  }
  function frame() { list.Window.window.update(); waitForRendering(list) }
  // The rows on screen that show no picture, or one whose file the listener has deleted.
  function without() {
    const first = Math.floor((list.contentY - list.originY) / list.rowHeight), last = Math.ceil((list.contentY - list.originY + list.height) / list.rowHeight) - 1
    const none = []
    for (let i = first; i <= last; i++) {
      const row = list.itemAtIndex(i)
      verify(row !== null && row.person !== null, "row " + i + " is there")
      if (row.picture === "" || !svc.has(row.picture)) none.push(i)
    }
    compare(last - first + 1, Math.ceil(list.height / list.rowHeight))
    return none
  }
  // A wheel or a drag: the rows go by one after another.
  function scroll(rows, answered) {
    for (let i = 0; i < Math.abs(rows); i++) {
      list.contentY += Math.sign(rows) * list.rowHeight
      frame()
      if (answered) svc.flush()
    }
  }
  function kept() { return Object.keys(book._photos).length }

  function test_a_tall_window() {
    make(1508)                               // 29 rows
    svc.flush()
    compare(without(), [])
    verify(kept() <= book.maxPhotos, kept() + " paths")
  }
  function test_down_and_back_data() {
    return [{ tag: "800 px, answers keep up", height: 624, answered: true }, { tag: "800 px, answers come later", height: 624, answered: false },
            { tag: "tall, answers keep up", height: 1508, answered: true }, { tag: "tall, answers come later", height: 1508, answered: false }]
  }
  function test_down_and_back(d) {
    make(d.height)
    svc.flush()
    compare(without(), [])
    scroll(40, d.answered)
    svc.flush()
    compare(without(), [])
    scroll(-40, d.answered)
    svc.flush()
    compare(list.contentY - list.originY, 0)
    compare(without(), [])
    verify(kept() <= book.maxPhotos, kept() + " paths")
    verify(svc.most <= 64)
    verify(book._wanted.length === 0)
    // nobody is counted who isn't a row any more
    const shown = Object.keys(book._shown).length, rows = list.contentItem.children.filter(r => r.showing !== undefined && r.showing !== "").length
    compare(shown, rows)
    if (!d.answered) verify(svc.photosAsked <= 3 * (Math.ceil(d.height / 52) + 8) + 2, svc.photosAsked + " asked")    // rows that only went by weren't
  }
  // A long way down and back, three times: the same bounds, and the rows on screen have theirs each time.
  function test_far() {
    make(624)
    svc.flush()
    for (let n = 0; n < 3; n++) {
      scroll(120, true)
      compare(without(), [])
      scroll(-120, true)
      compare(without(), [])
    }
    verify(kept() <= book.maxPhotos, kept() + " paths")
    verify(svc.most <= 64)
  }
  // A list nobody sees (another tab) doesn't hold pictures: its rows say so, and ask again when it is seen.
  function test_a_hidden_list() {
    make(624)
    svc.flush()
    compare(without(), [])
    list.visible = false
    compare(Object.keys(book._shown).length, 0)
    list.visible = true
    frame()
    svc.flush()
    compare(without(), [])
    list.destroy()
    wait(0)
    compare(Object.keys(book._shown).length, 0)
  }
}
