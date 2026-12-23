import QtQuick
import QtTest
import "../components/people"

// components/people/PersonCircle.qml: the person icon is only there when it is what the circle shows. A circle with
// initials, which is nearly every row of a list, doesn't build one.
TestCase {
  id: test
  name: "PersonCircle"
  when: windowShown
  width: 200
  height: 100
  visible: true

  Component { id: circleComponent; PersonCircle {} }

  function all(item, ok, found) {
    found = found || []
    for (let i = 0; i < item.children.length; i++) { if (ok(item.children[i])) found.push(item.children[i]); all(item.children[i], ok, found) }
    return found
  }
  function icons(circle) { return all(circle, i => i.glyphSize !== undefined && i.fillAlpha !== undefined) }
  function letters(circle) { return all(circle, i => i.visible && typeof i.text === "string" && i.text !== "" && i.glyphSize === undefined).map(i => i.text).join() }

  function test_initials_and_no_icon() {
    const c = createTemporaryObject(circleComponent, test, { name: "Test Person" })
    compare(icons(c).length, 0)
    compare(letters(c), "TP")
  }
  function test_the_icon_when_there_is_no_name_data() {
    return [{ tag: "no name", name: "", glyph: "", shows: "\uf0004" }, { tag: "a number as the name", name: "+1 415 555 0100", glyph: "" }, { tag: "its own glyph", name: "Test Person", glyph: "\uf03f2", shows: "\uf03f2" }]
  }
  function test_the_icon_when_there_is_no_name(d) {
    const c = createTemporaryObject(circleComponent, test, { name: d.name, glyph: d.glyph })
    compare(c.letters, "")
    compare(icons(c).length, 1)
    const icon = icons(c)[0]
    verify(icon.visible)
    compare(icon.width, c.width)
    compare(icon.height, c.height)
    compare(icon.size, c.size)
    if (d.glyph !== "") compare(icon.glyph, d.glyph)
    else verify(icon.glyph !== "")
  }
  // A row that is reused for another person: the icon comes and goes with the name.
  function test_the_name_changes() {
    const c = createTemporaryObject(circleComponent, test, { name: "" })
    compare(icons(c).length, 1)
    c.name = "Sample Person"
    compare(icons(c).length, 0)
    compare(letters(c), "SP")
    c.name = ""
    compare(icons(c).length, 1)
    compare(c.letters, "")
  }
}
