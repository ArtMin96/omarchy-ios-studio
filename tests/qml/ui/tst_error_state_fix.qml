import QtQuick
import QtTest
import "../components/common"

// ErrorState's button (components/common/ErrorState.qml): it says `fixed(fix)` and then goes where the fix leads. Whoever
// hears `fixed` may take the error away at once (a new try starts clean): the button still goes there.
TestCase {
  id: test
  name: "ErrorStateFix"
  when: windowShown
  width: 700
  height: 300
  visible: true

  QtObject {
    id: app
    property var went: []
    function nav(page, params) { went = went.concat([page + " " + (params && params.action || "")]) }
  }
  Component { id: strip; ErrorState { width: 600; banner: true; showRetry: false } }
  Component { id: full; ErrorState { width: 600; height: 300 } }

  readonly property var elsewhere: ({ code: "helper-timeout", message: "The helper took too long to answer.",
                                      fix: { label: "Open Setup", page: "setup", action: "tools" } })
  property var view
  property var heard: []
  readonly property Item win: Window.window ? Window.window.contentItem : null

  function init() { failOnWarning(/.?/); app.went = []; heard = []; view = null }      // a TypeError in the button is a warning
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function show(component, error) {
    view = component.createObject(test, { app: app, error: error })
    view.fixed.connect(function(fix) { test.heard = test.heard.concat([fix.label]); view.error = null })      // a new try: the error goes
    win.Window.window.update()
    waitForRendering(view)
  }
  function find(ok, from) {
    const kids = (from || view).children
    for (let i = kids.length - 1; i >= 0; i--) {
      if (!kids[i].visible) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function press(label) {
    const b = find(i => i.text === label && i.kind !== undefined)
    verify(b, "a button " + label)
    const p = b.mapToItem(null, b.width / 2, b.height / 2)
    mouseMove(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
  }

  function test_the_button_goes_there_when_the_handler_takes_the_error_away_data() {
    return [{ tag: "strip", component: strip }, { tag: "full", component: full }]
  }
  function test_the_button_goes_there_when_the_handler_takes_the_error_away(d) {
    show(d.component, elsewhere)
    press("Open Setup")
    compare(heard.join(), "Open Setup")
    compare(view.error, null)
    compare(app.went.join(), "setup tools")
  }

  // A fix with nowhere to go ({label, action}) is only said: its owner does it.
  function test_a_fix_without_a_place_goes_nowhere() {
    show(strip, { code: "x", message: "It didn't work.", fix: { label: "Try again", action: "contacts-install" } })
    press("Try again")
    compare(heard.join(), "Try again")
    compare(app.went.length, 0)
  }

  function test_nothing_without_a_fix() {
    show(strip, { code: "x", message: "It didn't work." })
    view.runFix()
    compare(heard.length, 0)
    compare(app.went.length, 0)
  }
}
