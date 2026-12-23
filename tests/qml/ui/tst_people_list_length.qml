import QtQuick
import QtTest
import "../components/people"
import "../services"

// components/people/PeopleList.qml on a real services/PagedList.qml: a list that gets longer or shorter (a contact more,
// a call more, another search) stays where it is scrolled to and keeps its rows. Counted, not timed.
TestCase {
  id: test
  name: "PeopleListLength"
  when: windowShown
  width: 600
  height: 640
  visible: true

  property int people: 1000
  property string prefix: "Test Person "
  property int built: 0                    // rows ever made

  Component {
    id: rig
    Item {
      property alias source: paged
      property alias list: view
      PagedList {
        id: paged
        active: true
        fetch: function(offset, limit, done) {
          const items = []
          for (let i = offset; i < Math.min(test.people, offset + limit); i++) items.push({ id: "p" + i, name: test.prefix + i, numbers: [] })
          done({ total: test.people, items: items })
        }
      }
      PeopleList {
        id: view
        source: paged
        width: 600
        height: 624                         // 12 rows
        describe: function(p) { return { title: p.name, detail: "", number: "", level: "" } }
      }
    }
  }

  property var source
  property var list
  function init() {
    people = 1000
    prefix = "Test Person "
    const made = createTemporaryObject(rig, test)
    source = made.source
    list = made.list
    frame()
    settle()
  }
  // The rows on screen and the ones a ListView keeps ready beyond them (cacheBuffer; built one by one in the frames
  // that follow) are all there: a row that is built after this was built for a change.
  function settle() {
    let last = -1, same = 0
    for (let i = 0; i < 200 && same < 5; i++) { frame(); const n = rows().length; same = n === last ? same + 1 : 0; last = n }
    verify(same >= 5 && last > 12, "the list's rows are built: " + last)
  }
  function frame() { list.Window.window.update(); waitForRendering(list) }
  function rows() { return list.contentItem.children.filter(r => r.person !== undefined) }
  // How many of the rows that are there now weren't before.
  function made(before) { return rows().filter(r => before.indexOf(r) < 0).length }
  function changed(n) { people = n; source.reload(false); frame() }           // the iPhone's list was read again (PhoneBook, `book`)

  function test_a_longer_or_shorter_list_stays_where_it_is_data() {
    return [{ tag: "one fewer", to: 999 }, { tag: "one more", to: 1001 }, { tag: "many more", to: 5000 }, { tag: "half", to: 500 }]
  }
  function test_a_longer_or_shorter_list_stays_where_it_is(d) {
    list.positionViewAtIndex(300, ListView.Beginning)
    settle()
    compare(list.contentY, 300 * list.rowHeight)
    const row = list.itemAtIndex(300), before = rows()
    verify(row && row.person && row.person.name === "Test Person 300")
    compare(list.count, 1000)

    changed(d.to)
    compare(list.count, d.to)
    compare(list.contentY, 300 * list.rowHeight)                  // not back at the top
    verify(list.itemAtIndex(300) === row, "row 300 is the same object")
    compare(made(before), 0)                                      // no row was built again
    compare(list.itemAtIndex(300).person.name, "Test Person 300")
  }
  // The end of the list goes away under the view: it ends at the new end, with the rows that are still people of it.
  function test_a_list_that_ends_above_the_view_data() {
    return [{ tag: "far above", to: 100, kept: 0 }, { tag: "in the rows on screen", to: 305, kept: 5 }, { tag: "shorter than the view", to: 5, kept: 0 }]
  }
  function test_a_list_that_ends_above_the_view(d) {
    failOnWarning(/DelegateModel/)
    list.positionViewAtIndex(300, ListView.Beginning)
    settle()
    const before = rows(), were = []
    for (let i = 0; i < d.kept; i++) were.push(list.itemAtIndex(300 + i))
    changed(d.to)
    compare(list.count, d.to)
    const last = list.itemAtIndex(d.to - 1)
    verify(last !== null && last.person !== null)
    compare(last.person.name, "Test Person " + (d.to - 1))
    compare(last.mapToItem(list, 0, 0).y, Math.min(d.to, 12) * list.rowHeight - list.rowHeight)       // the last row is the last one seen
    for (let i = 0; i < d.kept; i++) verify(list.itemAtIndex(300 + i) === were[i], "row " + (300 + i) + " is the same object")
    if (d.kept > 0) compare(made(before), 0)                      // and the ones above it come from the rows put aside
    verify(rows().length <= before.length + 12 + 1, rows().length + " rows, from " + before.length)
    list.destroy()                                                // nothing of the longer list is left in the view
    wait(0)
  }
  // A list that is cut while the view still builds the rows it keeps ready: Qt would warn about the one it was at
  // ("DelegateModel::cancel: index out range"). Not settled first, on purpose.
  function test_a_list_that_is_cut_while_rows_are_built_data() {
    const all = []
    for (const frames of [1, 2, 3, 4]) for (const to of [0, 3, 12, 13]) all.push({ tag: "after " + frames + " frames, to " + to, frames: frames, to: to })
    return all
  }
  function test_a_list_that_is_cut_while_rows_are_built(d) {
    failOnWarning(/DelegateModel/)
    const made = createTemporaryObject(rig, test)
    const view = made.list, shown = () => { view.Window.window.update(); waitForRendering(view) }
    const there = () => view.contentItem.children.filter(r => r.person !== undefined && r.person !== null && r.visible).length
    for (let i = 0; i < d.frames; i++) shown()
    people = d.to
    made.source.reload(false)
    shown()
    compare(view.count, d.to)
    compare(there(), d.to)
    people = 3                                                    // and what follows it
    made.source.reload(false)
    shown()
    compare(there(), 3)
    made.source.active = false                                    // the page is left, and opened again
    compare(view.count, 0)
    made.source.active = true
    shown()
    compare(there(), 3)
    made.destroy()                                                // and the list goes, as short as it is
    wait(0)
  }
  // Another search: other people, another length. The view goes to the top (PagedList.replaced) with the rows it has.
  function test_another_search_keeps_the_rows_data() { return [{ tag: "more", to: 1113 }, { tag: "fewer", to: 111, then: 5 }, { tag: "as many", to: 1000 }, { tag: "a few", to: 5, then: 1 }] }
  function test_another_search_keeps_the_rows(d) {
    const first = list.itemAtIndex(0), before = rows()
    compare(first.person.name, "Test Person 0")
    list.select(3)
    people = d.to
    prefix = "Sample Person "
    source.reload(true)
    frame()
    compare(list.count, d.to)
    compare(list.contentY, 0)
    verify(list.itemAtIndex(0) === first, "the first row is the same object")
    compare(first.person.name, "Sample Person 0")
    compare(made(before), 0)
    if (d.then === undefined) return
    people = d.then                                               // and the next key: a few are left
    source.reload(true)
    frame()
    compare(list.count, d.then)
    verify(list.itemAtIndex(0) === first, "the first row is the same object")
    compare(made(before), 0)
    compare(list.picked, -1)                                      // nobody of the new list is selected
  }
  function test_an_empty_and_a_forgotten_list() {
    changed(0)
    compare(list.count, 0)
    changed(3)
    compare(list.count, 3)
    compare(list.itemAtIndex(2).person.name, "Test Person 2")
    source.active = false                                         // the page was left: nothing is known
    compare(list.count, 0)
    source.active = true
    frame()
    compare(list.count, 3)
  }
  // The longest list there is (PagedList stops at 100,000) costs a few rows, as every other.
  function test_the_longest_list() {
    changed(100000)
    compare(list.count, 100000)
    verify(rows().length < 40, rows().length + " rows")
    list.positionViewAtEnd()
    frame()
    tryVerify(() => list.itemAtIndex(99999) !== null && list.itemAtIndex(99999).person !== null)
    compare(list.itemAtIndex(99999).person.name, "Test Person 99999")
  }
}
