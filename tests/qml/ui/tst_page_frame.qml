import QtQuick
import QtQuick.Layouts
import QtTest
import "../components/common"

// components/common/PageFrame.qml: a link to a section (Settings › Phone calls) keeps it in place while the sections
// above it load, however long they take.
TestCase {
  id: test
  name: "PageFrame"
  when: windowShown
  visible: true
  width: 800
  height: 500

  Component {
    id: comp
    PageFrame {
      width: 800; height: 500
      property alias slow: slow
      property alias wanted: wanted
      title: "Settings"
      Rectangle { id: slow; Layout.fillWidth: true; implicitHeight: 100 }
      Rectangle { id: wanted; Layout.fillWidth: true; implicitHeight: 200 }
      Rectangle { Layout.fillWidth: true; implicitHeight: 900 }
    }
  }
  property var page
  function init() { page = createTemporaryObject(comp, test); waitForRendering(page) }
  function at() { return Math.round(page.wanted.mapToItem(page.flickable, 0, 0).y) }
  function grow(h) { page.slow.implicitHeight = h; page.Window.window.update(); waitForRendering(page) }

  function test_a_slow_section_above() {
    page.pinToTop(page.wanted)
    const y = at()
    wait(1700)                              // longer than any guess about how long loading takes
    grow(800)
    compare(at(), y)
    grow(250)
    compare(at(), y)
  }
  function test_until_the_user_scrolls() {
    page.pinToTop(page.wanted)
    const y = at()
    mouseWheel(page, 400, 300, 0, -120)
    tryVerify(() => at() < y)
    tryCompare(page.flickable, "moving", false)
    const top = page.flickable.contentY
    grow(800)
    compare(page.flickable.contentY, top)
  }
  function test_until_the_scroll_bar_moves_it() {
    page.pinToTop(page.wanted)
    page.flickable.contentY = 20
    grow(800)
    compare(page.flickable.contentY, 20)
  }
  function test_until_the_page_is_left() {
    page.pinToTop(page.wanted)
    const top = page.flickable.contentY
    page.visible = false
    page.slow.implicitHeight = 800
    page.visible = true
    waitForRendering(page)
    compare(page.flickable.contentY, top)
  }
}
