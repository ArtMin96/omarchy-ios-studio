import QtQuick
import QtQuick.Layouts
import QtTest
import "../components/common"

// components/common/Card.qml, a header with actions, measured:
// - a subtitle never runs under a button's box: while a button with a fill or an outline reaches below the title's
//   line the subtitle wraps before the actions, and in a card too narrow for that it starts below them
// - ghost and icon buttons are bare until hovered: the subtitle keeps its full width under them, clear of their text
//   and glyphs (one that is drawn on, `checked`, counts as a box)
// - no action leaves the content edge (a trailing ghost button's text ends on it; any other button's box does)
// - the title and the subtitle stand as far apart as in a card without actions
TestCase {
  id: test
  name: "CardHeaderActions"
  when: windowShown
  width: 1000
  height: 600
  visible: true

  readonly property string words: "Removes the launcher entry, the ios-studio command and iOS Studio's Hyprland rules, turns off phone "
                                + "calls and automatic re-signing, then quits. Your projects, settings and the iOS toolchain stay."

  Component {
    id: withBody
    Card {
      id: card
      property alias action: action
      property alias bodyItem: bodyItem
      property string actionKind: "danger"
      property bool compactAction: false
      title: "Uninstall iOS Studio"
      subtitle: test.words
      subtitleWrap: true
      glyph: "x"
      height: implicitHeight
      actions: [ ActionButton { id: action; text: "Uninstall"; glyph: "x"; kind: card.actionKind; compact: card.compactAction } ]
      Rectangle { id: bodyItem; Layout.fillWidth: true; implicitHeight: 20; color: "grey" }
    }
  }
  Component {
    id: iconAction
    Card {
      id: iconCard
      property alias action: action
      property alias bodyItem: bodyItem
      title: "Certificates"
      subtitle: test.words
      height: implicitHeight
      property alias firstAction: firstAction
      property bool on: false
      actions: [ IconButton { id: firstAction; glyph: "x"; tooltip: "Refresh"; checked: iconCard.on }, IconButton { id: action; glyph: "x"; tooltip: "More" } ]
      Rectangle { id: bodyItem; Layout.fillWidth: true; implicitHeight: 20; color: "grey" }
    }
  }
  // One row for a pill and an icon button, so they share a vertical centre (iPhone › Debug › Debug symbols).
  Component {
    id: pillAndIcon
    Card {
      id: pillCard
      property alias action: action
      property alias firstAction: pill
      property alias bodyItem: bodyItem
      property bool tall: false
      title: "Debug symbols"
      subtitle: test.words
      glyph: "x"
      glyphBadge: true
      height: implicitHeight
      actions: [
        RowLayout {
          spacing: Theme.gapXs
          StatusPill { id: pill; dot: true; level: "ok"; text: "Ready"; visible: !pillCard.tall }
          ActionButton { text: "Download"; visible: pillCard.tall }
          IconButton { id: action; glyph: "x"; tooltip: "Remove" }
        }
      ]
      Rectangle { id: bodyItem; Layout.fillWidth: true; implicitHeight: 20; color: "grey" }
    }
  }
  Component {
    id: noAction
    Card {
      property alias bodyItem: bodyItem
      title: "Uninstall iOS Studio"
      subtitle: test.words
      subtitleWrap: true
      glyph: "x"
      height: implicitHeight
      Rectangle { id: bodyItem; Layout.fillWidth: true; implicitHeight: 20; color: "grey" }
    }
  }
  Component {
    id: headerOnly
    Card {
      property alias action: action
      title: "Uninstall iOS Studio"
      subtitle: test.words
      subtitleWrap: true
      height: implicitHeight
      actions: [ ActionButton { id: action; text: "Uninstall"; kind: "danger" } ]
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
  // An item's box in the card's coordinates.
  function box(item, card) {
    const at = item.mapToItem(card, 0, 0)
    return { left: at.x, top: at.y, right: at.x + item.width, bottom: at.y + item.height }
  }
  function overlap(a, b) { return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom }
  function parts(card) {
    return { title: box(find(i => i.text === card.title && i.lineCount !== undefined, card), card),
             subtitle: box(find(i => i.text === card.subtitle && i.lineCount !== undefined, card), card),
             subtitleText: find(i => i.text === card.subtitle && i.lineCount !== undefined, card),
             action: card.action ? box(card.action, card) : null,                              // the last one
             first: card.firstAction ? box(card.firstAction, card) : card.action ? box(card.action, card) : null,
             content: card.bodyItem ? box(card.bodyItem, card) : null,
             edge: card.width - card.padding }
  }
  function say(b) { return JSON.stringify(b) }

  function test_a_subtitle_never_runs_under_an_action_data() {
    return [{ tag: "1000 px window", width: 880 }, { tag: "560 px window", width: 408 }, { tag: "between", width: 600 },
            { tag: "compact button", width: 880, compactAction: true }, { tag: "secondary", width: 600, actionKind: "secondary" },
            { tag: "primary", width: 600, actionKind: "primary" }, { tag: "an icon button drawn on", width: 408, component: iconAction, more: { on: true } },
            { tag: "with a fold chevron", width: 880, more: { collapsible: true } }, { tag: "with a glyph badge", width: 408, more: { glyphBadge: true } },
            { tag: "with meta", width: 600, more: { meta: "updated 2 min ago" } }, { tag: "two lines, then …", width: 408, more: { subtitleWrap: false } },
            { tag: "too narrow to wrap beside", width: 230 }, { tag: "tiny", width: 170 }]
  }
  function test_a_subtitle_never_runs_under_an_action(d) {
    const props = Object.assign({ width: d.width }, d.more || {})
    if (d.actionKind) props.actionKind = d.actionKind
    if (d.compactAction) props.compactAction = true
    const card = show(d.component || withBody, props)
    const p = parts(card)
    verify(!overlap(p.subtitle, p.action), "subtitle " + say(p.subtitle) + " under the action " + say(p.action))
    verify(!overlap(p.subtitle, p.first), "subtitle " + say(p.subtitle) + " under the first action " + say(p.first))
    verify(p.subtitle.right <= p.edge + 0.01, "subtitle inside the content: " + say(p.subtitle))
    verify(p.subtitle.right - p.subtitle.left >= Math.min(120, (p.edge - card.padding) / 2), "the subtitle keeps room to read: " + say(p.subtitle))
    verify(!overlap(p.title, p.action), "title " + say(p.title) + " under the action " + say(p.action))
    // beside the actions it ends a row's gap before them; below them it starts the title's gap under them
    if (p.subtitle.top < p.action.bottom) fuzzyCompare(p.subtitle.right, p.first.left - Theme.gapLg, 1)
    else { compare(p.subtitle.top, p.action.bottom + Theme.gapXxs); compare(p.subtitle.right, p.edge) }
    // the body starts below both
    verify(p.content.top >= p.subtitle.bottom + card.contentSpacing - 0.01, "body " + say(p.content) + " after the subtitle " + say(p.subtitle))
    verify(p.content.top >= p.action.bottom, "body " + say(p.content) + " below the action " + say(p.action))
    compare(card.height, p.content.bottom + card.padding)
  }

  // Bare until hovered: nothing to keep clear of but their text and glyphs, which stay on the title's line.
  function test_a_subtitle_keeps_its_width_under_bare_buttons_data() {
    return [{ tag: "icon buttons", width: 880, component: iconAction }, { tag: "icon buttons, narrow", width: 408, component: iconAction },
            { tag: "ghost button", width: 880, actionKind: "ghost" }, { tag: "compact ghost button", width: 408, actionKind: "ghost", compactAction: true }]
  }
  function test_a_subtitle_keeps_its_width_under_bare_buttons(d) {
    const props = { width: d.width }
    if (d.actionKind) props.actionKind = d.actionKind
    if (d.compactAction) props.compactAction = true
    const card = show(d.component || withBody, props)
    const p = parts(card)
    compare(p.subtitle.right, p.edge)
    compare(p.subtitle.top, p.title.bottom + Theme.gapXxs)
    // what the buttons show: a glyph, a label
    const inks = []
    const collect = from => { for (let i = 0; i < from.children.length; i++) { const k = from.children[i]; if (k.visible && k.lineCount !== undefined) inks.push(box(k, card)); else if (k.visible) collect(k) } }
    collect(card.action)
    if (card.firstAction) collect(card.firstAction)
    verify(inks.length >= 1)
    for (let i = 0; i < inks.length; i++)
      verify(inks[i].bottom <= p.subtitle.top, "a button's text or glyph " + say(inks[i]) + " ends above the subtitle " + say(p.subtitle))
  }

  // The actions in a row of their own: what counts is what they show, not the row.
  function test_a_row_of_actions_counts_for_what_it_shows() {
    let card = show(pillAndIcon, { width: 408 })
    let p = parts(card)
    verify(card.firstAction.height < card.action.height)         // a 22 px pill beside a 28 px icon button
    verify(!overlap(p.subtitle, p.first), "subtitle " + say(p.subtitle) + " under the pill " + say(p.first))
    compare(p.subtitle.right, p.edge)                            // the pill ends above the subtitle: nothing to keep clear of
    cleanup()
    card = show(pillAndIcon, { width: 408, tall: true })
    p = parts(card)
    const button = box(find(i => i.text === "Download" && i.kind !== undefined, card), card)
    verify(!overlap(p.subtitle, button), "subtitle " + say(p.subtitle) + " under the button " + say(button))
    fuzzyCompare(p.subtitle.right, button.left - Theme.gapLg, 1)
    card.tall = false                                            // and back, when the button goes
    tryVerify(() => parts(card).subtitle.right === p.edge)
  }

  function test_no_action_leaves_the_content_edge_data() {
    return [{ tag: "danger", kind: "danger", bleed: 0 }, { tag: "secondary", kind: "secondary", bleed: 0 },
            { tag: "primary", kind: "primary", bleed: 0 }, { tag: "ghost", kind: "ghost", bleed: Theme.controlPadX },
            { tag: "danger, narrow", kind: "danger", bleed: 0, width: 408 }, { tag: "danger, tiny", kind: "danger", bleed: 0, width: 170 }]
  }
  function test_no_action_leaves_the_content_edge(d) {
    const card = show(withBody, { width: d.width || 880, actionKind: d.kind })
    const p = parts(card)
    // the box of a button with a fill or an outline ends on the edge; a ghost button's text does (its wash bleeds)
    compare(p.action.right, p.edge + d.bleed)
    verify(p.action.left >= card.padding, "the action starts inside the content: " + say(p.action))
    verify(p.action.top >= 0 && p.action.bottom <= card.height, "the action stays in the card: " + say(p.action))
  }

  function test_a_header_only_card_keeps_its_actions_centred() {
    const card = show(headerOnly, { width: 600 })
    const p = parts(card)
    verify(!overlap(p.subtitle, p.action))
    compare(p.action.right, p.edge)
    fuzzyCompare((p.action.top + p.action.bottom) / 2, (p.title.top + p.subtitle.bottom) / 2, 0.5)
  }

  // The title and the subtitle are as far apart with an action as without one, and a subtitle that ends before the
  // actions keeps the card as it was: nothing moves.
  function test_title_and_subtitle_stand_as_without_actions_data() {
    return [{ tag: "1000 px window", width: 880 }, { tag: "560 px window", width: 408 }]
  }
  function test_title_and_subtitle_stand_as_without_actions(d) {
    const plain = parts(show(noAction, { width: d.width }))
    cleanup()
    const p = parts(show(withBody, { width: d.width }))
    compare(plain.subtitle.top - plain.title.bottom, Theme.gapXxs)
    compare(p.subtitle.top - p.title.bottom, Theme.gapXxs)
    compare(p.title.top, plain.title.top)
    compare(p.subtitle.top, plain.subtitle.top)
    compare(p.subtitle.left, plain.subtitle.left)
  }
  function test_a_short_subtitle_moves_nothing() {
    const plain = show(noAction, { width: 880, subtitle: "Free team" })
    const before = parts(plain), tall = plain.height
    cleanup()
    const card = show(withBody, { width: 880, subtitle: "Free team" })
    const p = parts(card)
    compare(card.height, tall)
    compare(p.subtitle.top, before.subtitle.top)
    compare(p.content.top, before.content.top)
    verify(!overlap(p.subtitle, p.action))
  }
}
