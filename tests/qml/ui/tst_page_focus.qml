import QtQuick
import QtTest
import "../components/common"
import "../core"

// components/common/PageSlot.qml, as shell.qml uses it: only the page on screen has the keyboard. Keys that no field
// takes reach the window (`keys` here), like in shell.qml's rootScope.
TestCase {
  id: test
  name: "PageFocus"
  when: windowShown
  visible: true
  width: 600
  height: 300

  property string page: "a"
  property string shown: page
  property string keys: ""
  Component {
    id: fieldPage
    Item {
      property alias field: field
      AppTextField { id: field; width: 200; onAccepted: test.keys += "!" }
    }
  }
  Component {
    id: windowComponent
    FocusScope {
      property alias a: a
      property alias b: b
      property alias dialog: dialog
      width: 600; height: 300
      focus: true
      Keys.onPressed: event => { test.keys += event.key === Qt.Key_Return ? "<" : event.text; event.accepted = true }
      PageSlot { id: a; current: test.page === "a"; keys: current && test.shown === "a" && Host.depth === 0; visible: test.shown === "a"; sourceComponent: fieldPage }
      PageSlot { id: b; current: test.page === "b"; keys: current && test.shown === "b" && Host.depth === 0; visible: test.shown === "b"; sourceComponent: fieldPage }
      FocusScope { id: dialog; AppTextField { id: inner; focus: true } }
    }
  }
  property var win
  function init() {
    page = "a"; shown = Qt.binding(() => page); keys = ""
    win = createTemporaryObject(windowComponent, test)
    win.forceActiveFocus()
    win.a.item.field.forceActiveFocus()
    keyClick("x")
    compare(win.a.item.field.text, "x")
    compare(keys, "")
  }
  function test_a_page_that_was_left_gets_no_key_data() { return [{ tag: "sidebar", again: true }, { tag: "link or shortcut", again: false }] }
  function test_a_page_that_was_left_gets_no_key(d) {
    page = "b"
    if (d.again) win.forceActiveFocus()                      // what the sidebar does
    verify(!win.a.item.field.activeFocus)
    keyClick("1"); keyClick(Qt.Key_Return)
    compare(keys, "1<")
    compare(win.a.item.field.text, "x")
    verify(!win.a.item.field.cursorVisible)
  }
  function test_a_page_that_was_left_cant_take_the_focus() {
    page = "b"
    win.a.item.field.forceActiveFocus()                      // a Qt.callLater that comes late
    verify(!win.a.item.field.activeFocus)
    keyClick("1")
    compare(keys, "1")
    win.b.item.field.forceActiveFocus()
    win.a.item.field.forceActiveFocus()
    keyClick("2")
    compare(win.a.item.field.text, "x")
  }
  function test_while_the_next_page_still_loads() {
    shown = "a"
    page = "b"
    win.forceActiveFocus()
    keyClick("1")
    compare(keys, "1")
    shown = "b"
    win.b.item.field.forceActiveFocus()
    keyClick("2")
    compare(win.b.item.field.text, "2")
  }
  function test_coming_back() {
    page = "b"
    page = "a"
    keyClick("1")                                            // the page starts like at first: its keys, not its field
    compare(keys, "1")
    win.a.item.field.forceActiveFocus()
    keyClick("y")
    verify(win.a.item.field.text.indexOf("y") >= 0)
  }
  function test_under_a_dialog() {
    const dialog = ({})
    Host.push(dialog)
    keyClick(Qt.Key_Return)                                  // for the dialog, through the window's keys
    compare(keys, "<")
    Host.pop(dialog)
    keyClick("y")
    compare(win.a.item.field.text, "xy")
    // a sheet with its own field
    Host.push(dialog)
    win.dialog.forceActiveFocus()
    keyClick("z")
    compare(win.a.item.field.text, "xy")
    compare(keys, "<")
    Host.pop(dialog)
    keyClick("z")
    compare(win.a.item.field.text, "xyz")
    // the page was left meanwhile
    Host.push(dialog)
    page = "b"
    Host.pop(dialog)
    page = "a"
    keyClick("q")
    compare(win.a.item.field.text, "xyz")
  }
  // A field that isn't shown takes the focus (a page that is opened with a tab while its field is hidden): it is taken
  // back, and without a binding that changes what it is made of.
  function test_a_field_that_takes_the_focus_unseen_data() { return [{ tag: "from the window", from: "window" }, { tag: "from itself, shown before", from: "field" }] }
  function test_a_field_that_takes_the_focus_unseen(d) {
    failOnWarning(/Binding loop/)
    const field = win.a.item.field
    if (d.from === "window") win.forceActiveFocus()
    field.visible = false
    verify(!field.activeFocus)
    field.forceActiveFocus()
    verify(!field.activeFocus)
    keyClick("1")
    compare(keys, "1")
    compare(field.text, "x")
    field.visible = true                                     // shown again: it takes the keys when asked, as before
    field.forceActiveFocus()
    keyClick("y")
    compare(field.text, "xy")
    field.visible = false                                    // and hidden while it has them
    verify(!field.activeFocus)
    keyClick("2")
    compare(keys, "12")
  }
  function test_a_tab_of_the_page_that_was_left() {
    win.a.item.field.visible = false                         // another tab of the page
    keyClick("1")
    compare(keys, "1")
    const dialog = ({})
    Host.push(dialog)
    Host.pop(dialog)
    keyClick("2")
    win.forceActiveFocus()                                   // the sidebar, on the same page
    keyClick("3")
    compare(keys, "123")
    compare(win.a.item.field.text, "x")
    win.a.item.field.visible = true
    keyClick("4")
    compare(keys, "1234")
  }
}
