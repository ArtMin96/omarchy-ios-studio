import QtQuick
import QtQuick.Layouts
import QtTest
import "../components/common"

// components/common/InfoRow.qml (and KeyValueList, which stacks them): a value longer than its room elides in the
// middle and stays inside the row, with the copy button after it still in the row; a short value keeps its own width
// with the copy button right after it. A shortened value shows whole in a tooltip while it is pointed at.
TestCase {
  id: test
  name: "InfoRowElide"
  when: windowShown
  width: 900
  height: 300
  visible: true

  readonly property string path: "/run/user/1000/ios-studio-demo/config/ios-studio/settings.json"

  Component { id: single; InfoRow { height: implicitHeight } }
  Component {
    id: list
    ColumnLayout {
      property alias rows: kv.rows
      KeyValueList { id: kv; Layout.fillWidth: true }
    }
  }

  property var view
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function show(component, props) {
    view = component.createObject(test, props)
    Window.window.update()
    waitForRendering(view)
    return view
  }
  function find(ok, from) {
    const kids = from.children
    for (let i = 0; i < kids.length; i++) {
      if (!kids[i].visible) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function leftOf(item, row) { return item.mapToItem(row, 0, 0).x }
  function rightOf(item, row) { return item.mapToItem(row, item.width, 0).x }
  function valueOf(row, text) { return find(i => i.text === text && i.lineCount !== undefined, row) }
  function copyOf(row) { return find(i => i.tooltip === "Copy", row) }

  function test_a_long_value_elides_inside_the_row_data() {
    return [{ tag: "560 px window, copy", width: 376, copyable: true }, { tag: "560 px window", width: 376, copyable: false },
            { tag: "narrower", width: 300, copyable: true }, { tag: "with a level", width: 376, copyable: true, level: "warn" }]
  }
  function test_a_long_value_elides_inside_the_row(d) {
    const row = show(single, { width: d.width, label: "Settings", value: path, copyable: d.copyable, level: d.level || "" })
    const value = valueOf(row, path)
    verify(value.width > 0)
    verify(rightOf(value, row) <= row.width + 0.01, "the value ends in the row: " + rightOf(value, row) + " of " + row.width)
    verify(value.contentWidth <= value.width + 0.01, "what is painted fits: " + value.contentWidth + " in " + value.width)
    compare(value.truncated, true)
    compare(value.elide, Text.ElideMiddle)                      // a path keeps its start and its file name
    compare(leftOf(value, row), row.labelWidth + Theme.gapMd + (d.level ? Theme.gapMd + find(i => i.glyph !== undefined && i.spinning !== undefined && i.color === Theme.levelColor(d.level), row).width : 0))
    if (!d.copyable) { fuzzyCompare(rightOf(value, row), row.width, 0.5); return }
    const copy = copyOf(row)
    compare(leftOf(copy, row) - rightOf(value, row), Theme.gapMd - Theme.gapXs)
    // the button's glyph ends on the row's edge (its hover wash reaches past it, as a card header's icon button does)
    fuzzyCompare(rightOf(copy, row) - Theme.ghostBleed(copy), row.width, 0.5)
    verify(Theme.ghostBleed(copy) > 0 && Theme.ghostBleed(copy) <= Theme.gapMd)
    compare(copy.width, copy.implicitWidth)
  }

  function test_a_short_value_keeps_its_own_width() {
    const row = show(single, { width: 600, label: "Data", value: "~/.local/state", copyable: true })
    const value = valueOf(row, "~/.local/state")
    compare(value.truncated, false)
    compare(value.width, Math.ceil(value.implicitWidth))
    compare(leftOf(value, row), row.labelWidth + Theme.gapMd)
    fuzzyCompare(leftOf(copyOf(row), row) - rightOf(value, row), Theme.gapMd - Theme.gapXs, 0.5)   // the copy button follows the value, not the row's end
  }

  // Whatever its width comes to in fractions of a pixel, a value with room is shown whole.
  function test_no_value_with_room_is_shortened() {
    const row = show(single, { width: 700, label: "When", copyable: true })
    const texts = ["iPhone OS 27.2 (24B115)", "2026-12-23 22:33:00.00", "1.2.0 (14)", "11111111-2222-4333-8444-555555555555"]
    for (let n = 1; n <= 40; n++) texts.push("abcdefghijklmnopqrstuvwxyz0123456789-_./".slice(0, n))
    for (const size of [11, 12, 13]) {
      for (const text of texts) {
        row.value = text
        const value = valueOf(row, text)
        value.font.pixelSize = size + 0.37 * (text.length % 3)        // widths with every kind of fraction
        waitForRendering(row)
        verify(!value.truncated, "\"" + text + "\" at " + value.font.pixelSize + " px: " + value.width + " of " + value.implicitWidth)
        verify(value.width >= value.implicitWidth)
        verify(value.width < value.implicitWidth + 1)
      }
    }
  }

  // A value that fits beside its label is shown whole even when the copy button's box wouldn't fit after it: the
  // button's glyph may end on the row's edge.
  function test_the_copy_button_takes_only_its_glyphs_room() {
    const text = "iPhone 17 Pro  (iPhone18,1)"
    const probe = show(single, { width: 700, label: "Model", value: text, copyable: true, labelWidth: 180 })
    const needs = 180 + Theme.gapMd + Math.ceil(valueOf(probe, text).implicitWidth) + (Theme.gapMd - Theme.gapXs) + copyOf(probe).width
    cleanup()
    const row = show(single, { width: needs - 3, label: "Model", value: text, copyable: true, labelWidth: 180 })   // 3 px short of the button's box
    compare(valueOf(row, text).truncated, false)
    verify(rightOf(copyOf(row), row) - Theme.ghostBleed(copyOf(row)) <= row.width)
  }

  // A row narrower than twice its label column (a crash report beside its list in a 560 px window): the label takes
  // half and elides, the value has the other half, and a short value is still shown whole.
  function test_a_narrow_row_shares_its_width_data() {
    return [{ tag: "long value", value: "XTL-A1B2C3D4E5.com.example.weatherglance", whole: false },
            { tag: "short value", value: "0", whole: true }, { tag: "short value, copy", value: "0", whole: true, copyable: true }]
  }
  function test_a_narrow_row_shares_its_width(d) {
    const row = show(single, { width: 150, label: "Crashed thread", value: d.value, copyable: !!d.copyable })
    const label = find(i => i.text === "Crashed thread" && i.lineCount !== undefined, row)
    const value = valueOf(row, d.value)
    compare(leftOf(label, row), 0)
    compare(rightOf(label, row), 75)
    compare(label.truncated, true)
    compare(leftOf(value, row), 75 + Theme.gapMd)
    verify(value.width > 0)
    verify(rightOf(value, row) <= 150 + 0.01, "the value ends in the row: " + rightOf(value, row))
    compare(value.truncated, !d.whole)
    cleanup()
    const wide = show(single, { width: 280, label: "Crashed thread", value: d.value })       // twice the label column: as ever
    compare(leftOf(valueOf(wide, d.value), wide), wide.labelWidth + Theme.gapMd)
  }

  function test_a_trailing_item_keeps_its_place_at_the_end() {
    const row = show(single, { width: 376, label: "Settings", value: path, copyable: true })
    const pill = Qt.createQmlObject('import QtQuick; Rectangle { implicitWidth: 40; implicitHeight: 10; width: 40; height: 10 }', row, "pill")
    row.trailing = [pill]
    waitForRendering(row)
    const value = valueOf(row, path)
    compare(rightOf(pill, row), row.width)
    verify(rightOf(copyOf(row), row) <= leftOf(pill, row) - Theme.gapMd + 0.01)
    compare(value.truncated, true)
  }

  function test_in_a_list_every_row_stays_inside() {
    const rows = [{ label: "Quickshell", value: "0.3.2" }, { label: "App folder", value: "/tmp/app", copy: true }, { label: "Settings", value: path, copy: true }]
    const col = show(list, { width: 376, rows: rows })
    const value = valueOf(col, path)
    const copy = find(i => i.tooltip === "Copy" && i.mapToItem(col, 0, 0).y > value.mapToItem(col, 0, 0).y - 8, col)
    verify(rightOf(value, col) <= leftOf(copy, col), "ends before the copy button: " + rightOf(value, col) + " / " + leftOf(copy, col))
    verify(rightOf(copy, col) - Theme.ghostBleed(copy) <= 376 + 0.5)
    compare(value.truncated, true)
    compare(valueOf(col, "/tmp/app").truncated, false)
    compare(leftOf(valueOf(col, "/tmp/app"), col), leftOf(value, col))                    // values share one edge
  }

  // The whole value, for a row that had to shorten it.
  function test_a_shortened_value_shows_whole_in_a_tooltip() {
    const row = show(single, { width: 376, label: "Settings", value: path })
    const tip = valueTip(row)
    verify(tip, "the value has a tooltip")
    compare(tip.text, path)
    compare(tip.visible, false)
    mouseMove(row, 60, row.height / 2)                           // the label: not the value
    wait(0)
    compare(tip.visible, false)
    mouseMove(row, 200, row.height / 2)
    tryCompare(tip, "visible", true)
    mouseMove(test, 890, 290)
    tryCompare(tip, "visible", false)
  }
  function test_a_whole_value_has_no_tooltip() {
    const row = show(single, { width: 600, label: "Data", value: "~/.local/state" })
    mouseMove(row, 200, row.height / 2)
    wait(0)
    compare(valueTip(row).visible, false)
  }
  // The value's tooltip: a ToolTip among its children (a popup isn't a visual child).
  function valueTip(row) {
    const value = find(i => i.lineCount !== undefined && i.elide === Text.ElideMiddle, row)
    for (let i = 0; i < value.data.length; i++)
      if (value.data[i].delay !== undefined && value.data[i].text !== undefined) return value.data[i]
    return null
  }
}
