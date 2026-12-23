import QtQuick
import QtQuick.Layouts
import QtTest
import "../components/common"

// The slim error strip (ErrorState { banner: true }), measured:
// - on its own the glyph takes only its own width and the message follows after Theme.gapLg, a row's gap from glyph
//   to text; no empty column between them
// - among the rows of a card (`bleed`) it has ListRow's anatomy, so its glyph and its message stand on the rows' own
// - its fix button is the view's primary button unless the view has one already (`fixKind`)
TestCase {
  id: test
  name: "ErrorStateBanner"
  when: windowShown
  width: 700
  height: 400
  visible: true

  QtObject { id: app; function nav(page, params) {} }
  readonly property var withFix: ({ code: "systemd", message: "The background service for calls didn't start.",
                                    fix: { label: "Open Settings", page: "settings", section: "calls" } })
  readonly property var plain: ({ code: "x", message: "Couldn't read your projects folder." })

  Component { id: alone; ErrorState { banner: true } }
  // A card's content column with a bled row, as on the Home page.
  Component {
    id: amongRows
    ColumnLayout {
      property alias strip: strip
      property alias row: row
      spacing: 4
      ErrorState { id: strip; Layout.fillWidth: true; banner: true; bleed: true }
      ListRow { id: row; Layout.fillWidth: true; bleed: true; glyph: "x"; title: "WeatherGlance"; subtitle: "com.example.weatherglance" }
    }
  }

  property var view
  readonly property Item win: Window.window ? Window.window.contentItem : null
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function show(component, props) {
    view = component.createObject(test, props)
    win.Window.window.update()
    waitForRendering(view)
    return view
  }
  function find(ok, from) {
    const kids = from.children                                    // in the order they stand in: the strip's glyph is its first
    for (let i = 0; i < kids.length; i++) {
      if (!kids[i].visible) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function leftOf(item) { return item.mapToItem(null, 0, 0).x }
  function rightOf(item) { return item.mapToItem(null, item.width, 0).x }
  function centerY(item) { return item.mapToItem(null, 0, item.height / 2).y }
  // The parts of a strip: its box, the glyph (and the column it stands in), the message, the button.
  function parts(strip) {
    const glyph = find(i => i.glyph !== undefined && i.spinning !== undefined, strip)
    return { box: find(i => i.radius !== undefined && i.border !== undefined && i.kind === undefined, strip), glyph: glyph, column: glyph.parent,
             words: find(i => i.text === strip.message && i.lineCount !== undefined, strip),
             button: find(i => i.kind !== undefined && i.text !== "", strip) }
  }
  TextMetrics { id: ink }
  function inkOf(glyph) { ink.font = glyph.font; ink.text = glyph.text; return ink.tightBoundingRect }

  // ------------------------------------------------------------ on its own

  function test_on_its_own_the_message_follows_the_glyph_data() {
    return [{ tag: "wide", width: 600, error: withFix }, { tag: "narrow", width: 300, error: withFix },
            { tag: "no fix", width: 600, error: plain }, { tag: "no button", width: 600, error: plain, showRetry: false }]
  }
  function test_on_its_own_the_message_follows_the_glyph(d) {
    const p = parts(show(alone, { app: app, error: d.error, width: d.width, showRetry: d.showRetry !== false }))
    const rect = inkOf(p.glyph)
    // the glyph's ink starts at the row inset and its column is as wide as the ink
    fuzzyCompare(leftOf(p.glyph) + rect.x, leftOf(p.box) + Theme.rowPadX, 1)
    compare(p.column.width, Math.ceil(rect.width))
    verify(p.column.width < Theme.badgeSize / 2 + 4, "no badge column: " + p.column.width)
    // then a row's gap from glyph to text, then the message
    compare(leftOf(p.words) - rightOf(p.column), Theme.gapLg)
    verify(p.words.width >= 100)
    compare(p.words.truncated, false)
    if (d.showRetry === false) { compare(p.button, null); fuzzyCompare(rightOf(p.words), rightOf(p.box) - Theme.gapMd, 0.5); return }
    // the button: Theme.gapLg after the message, Theme.gapMd before the strip's edge, never squeezed
    compare(leftOf(p.button) - rightOf(p.words), Theme.gapLg)
    fuzzyCompare(rightOf(p.button), rightOf(p.box) - Theme.gapMd, 0.5)
    verify(p.button.width >= p.button.implicitWidth)
    // one line: everything on one centre line; more: the glyph on the first line
    if (p.words.lineCount === 1) fuzzyCompare(centerY(p.column), centerY(p.words), 0.5)
    else fuzzyCompare(centerY(p.column), p.words.mapToItem(null, 0, 0).y + p.words.height / p.words.lineCount / 2, 1)
    compare(d.width < 400, p.words.lineCount > 1)
  }

  // ------------------------------------------------------------ among rows

  function test_among_rows_it_stands_on_the_rows_columns() {
    const v = show(amongRows, { width: 500 })
    v.strip.app = app
    v.strip.error = plain
    waitForRendering(v)
    const p = parts(v.strip)
    const rowGlyph = find(i => i.glyph !== undefined && i.spinning !== undefined, v.row)
    const rowTitle = find(i => i.text === "WeatherGlance", v.row)
    compare(p.column.width, Theme.badgeSize)
    compare(leftOf(p.words) - rightOf(p.column), Theme.gapLg)
    fuzzyCompare(leftOf(p.words), leftOf(rowTitle), 0.5)                         // one title x
    fuzzyCompare(leftOf(p.glyph) + inkOf(p.glyph).x, leftOf(rowGlyph) + inkOf(rowGlyph).x, 1)      // one glyph x
    compare(leftOf(p.box), leftOf(v) - Theme.rowPadX)                            // it reaches into the card's padding as the row does
    compare(rightOf(p.box), rightOf(v) + Theme.rowPadX)
  }

  // ------------------------------------------------------------ the fix button

  function test_the_fix_is_the_primary_button_unless_the_view_has_one() {
    let p = parts(show(alone, { app: app, error: withFix, width: 600 }))
    compare(p.button.text, "Open Settings")
    compare(p.button.kind, "primary")
    compare(p.button.compact, true)
    view.destroy()
    p = parts(show(alone, { app: app, error: withFix, width: 600, fixKind: "secondary" }))
    compare(p.button.text, "Open Settings")
    compare(p.button.kind, "secondary")
    compare(p.button.compact, true)
  }
  function test_try_again_stays_quiet() {
    const p = parts(show(alone, { app: app, error: plain, width: 600 }))
    compare(p.button.text, "Try again")
    compare(p.button.kind, "ghost")
  }
}
