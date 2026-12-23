import QtCore
import QtQuick
import QtTest
import "../components/calls"
import "../core"
import "../lib/Calls.js" as Calls

// The calls popup as it is drawn (components/calls/): what it says in every state, that nothing of it is outside its
// shape or on top of something else in any corner of the screen, its keys, its tips, a caller's photo, and the
// arithmetic that keeps it sharp on a scaled screen. tst_calls_popup.qml has the clicks.
TestCase {
  id: test
  name: "CallsPopupLook"
  when: windowShown
  visible: true
  width: 400
  height: 500

  Component {
    id: serviceComponent
    QtObject {
      property bool connected: true
      property var phones: [{ id: "ag0", name: "Test iPhone", audio: true }]
      property var calls: []
      property bool muted: false
      property string sound: "computer"
      property var asked: []
      function _ask(what, cb) { asked = asked.concat([what]) }
      function answer(id, cb) { _ask("answer " + id, cb) }
      function hangup(id, cb) { _ask("hangup " + id, cb) }
      function swap(phone, cb) { _ask("swap " + phone, cb) }
      function tones(phone, t, cb) { _ask("tones " + t, cb) }
      function setMuted(on, cb) { _ask("mute " + on, cb) }
      function setSound(where, cb) { _ask("sound " + where, cb) }
      function hide(ids, cb) { _ask("hide " + ids.join("+"), cb) }
    }
  }
  Component { id: stateComponent; CallState {} }
  Component { id: popupComponent; CallPopup { width: 352; height: 440 } }
  Component { id: avatarComponent; CallAvatar {} }
  Rectangle { id: paint; width: 64; height: 64; color: "#3060c0"; Rectangle { x: 16; y: 16; width: 32; height: 32; color: "#f0c040" } }

  property var service
  property var popup
  property var view
  readonly property string number: Calls.formatNumber("+15550100")             // as it is written for people
  // `since` below zero: that many seconds before it is shown (a call that is on: 65).
  function call(id, state, extra) {
    return Object.assign({ id: id, phone: "ag0", state: state, number: "+15550100", withheld: false, name: "Caller " + id, photo: "",
                           since: state === "active" || state === "held" ? -65 : null }, extra || {})
  }
  function now(calls) { return calls.map(c => c.since < 0 ? Object.assign({}, c, { since: Clock.now() / 1000 + c.since }) : c) }
  // l: {calls, open, keypad, away (the sound is on the iPhone), muted, offline, left, bottom}
  function show(l) {
    if (view) view.destroy()
    service = createTemporaryObject(serviceComponent, test, { calls: now(l.calls), muted: l.muted === true, connected: l.offline !== true,
                                                              phones: [{ id: "ag0", name: "Test iPhone", audio: !l.away }] })
    popup = createTemporaryObject(stateComponent, test, { service: service, endedFor: 600000, lostFor: 600000 })
    popup.open = l.open === true
    popup.keypad = l.keypad === true
    view = popupComponent.createObject(test, { popup: popup, focus: true, atLeft: l.left === true, atBottom: l.bottom === true })
    popup.framed = true
    waitForRendering(view)
    Date.passed = (Date.passed || 0) + 1000
  }
  function init() { failOnWarning(/activeFocusOnTab/) }                        // Qt's, when a focused item is taken out of Tab's way
  function cleanup() { if (view) view.destroy(); view = null; Px.ratio = 1; wait(0) }

  // Everything that is on screen now, from `from` down.
  function seen(from, pick, out) {
    out = out || []
    for (const c of (from || view).children) {
      if (!c.visible || c.opacity === 0) continue
      if (pick(c)) out.push(c)
      seen(c, pick, out)
    }
    return out
  }
  function words() { return seen(view, c => c.wrapMode !== undefined && c.text !== "").map(c => c.text) }
  function controls() { return seen(view, c => c.enabled && c.activated !== undefined && c.guard !== undefined && c.containsMouse !== undefined) }
  function control(label) {
    const found = controls().filter(c => c.label === label)
    compare(found.length, 1, label + " in " + controls().map(c => c.label).join(" | "))
    return found[0]
  }
  function box(item) { const p = item.mapToItem(view, 0, 0); return { x: p.x, y: p.y, r: p.x + item.width, b: p.y + item.height } }

  // ------------------------------------------------------------ what it says
  function test_what_it_says_data() {
    const a = call("a", "active"), h = call("b", "held")
    return [
      { tag: "ringing", l: { calls: [call("a", "incoming")] }, has: ["Caller a", number, "Calling Test iPhone", "Decline", "Answer"], hasnt: ["Hold and answer"] },
      { tag: "ringing, no name", l: { calls: [call("a", "incoming", { name: "" })] }, has: [number, "Calling Test iPhone"], hasnt: ["Caller a"] },
      { tag: "ringing, hidden number", l: { calls: [call("a", "incoming", { name: "", number: "", withheld: true })] }, has: ["Hidden number"] },
      { tag: "ringing, number not here yet", l: { calls: [call("a", "incoming", { name: "", number: "" })] }, has: ["Unknown caller"] },
      { tag: "a second call rings", l: { calls: [a, call("b", "waiting")] }, has: ["Caller b", "Decline", "Hold and answer", "Caller a", "@otherTime"], hasnt: ["Answer"] },
      { tag: "dialling", l: { calls: [call("a", "dialing")] }, has: ["Caller a", "Calling…", "Cancel"], hasnt: ["Decline", "Answer"] },
      { tag: "it rings there", l: { calls: [call("a", "alerting")] }, has: ["Ringing…", "Cancel"] },
      { tag: "pill", l: { calls: [a] }, has: ["Caller a", "@time"], hasnt: ["Keypad", number] },
      { tag: "pill, on hold", l: { calls: [call("a", "held")] }, has: ["Caller a", "On hold"], hasnt: ["@time"] },
      { tag: "card", l: { calls: [a], open: true }, has: ["Caller a", number, "@time", "· Test iPhone", "Keypad", "Sound on this computer", "Change it on your iPhone"], hasnt: ["Move sound here", "Swap", "Resume"] },
      { tag: "card, sound on the iPhone", l: { calls: [a], open: true, away: true }, has: ["Keypad", "Move sound here"], hasnt: ["Sound on this computer"] },
      { tag: "card, on hold", l: { calls: [call("a", "held")], open: true }, has: ["On hold", "Keypad", "Resume"], hasnt: ["Swap"] },
      { tag: "two calls", l: { calls: [a, h] }, has: ["Caller a", "@time", "Keypad", "Swap", "Caller b", "On hold"], hasnt: ["Resume"] },
      { tag: "two calls, sound on the iPhone", l: { calls: [a, h], away: true }, has: ["Keypad", "Swap", "Sound here"], hasnt: ["Move sound here"] },
      { tag: "three calls", l: { calls: [a, h, call("c", "held")] }, has: ["Caller b", "On hold · 1 more"] },
      { tag: "keypad", l: { calls: [a], open: true, keypad: true }, has: ["Type here or on your keyboard", "1", "5", "9", "*", "0", "#"] },
      { tag: "the listener is gone", l: { calls: [a], open: true, offline: true }, has: ["Caller a", "· Reconnecting…"], hasnt: ["· Test iPhone"] }
    ]
  }
  // "@time", "@otherTime": the call's time as the popup counts it now (tst_calls_state.qml has the counting).
  function test_what_it_says(d) {
    show(d.l)
    const said = words(), word = w => w === "@time" ? popup.time : w === "@otherTime" ? popup.otherTime : w
    for (const w of d.has) verify(word(w) !== "" && said.includes(word(w)), "\"" + w + "\" is missing in: " + said.join(" | "))
    for (const w of d.hasnt || []) verify(!said.includes(word(w)), "\"" + w + "\" is there: " + said.join(" | "))
  }
  function test_what_it_says_after_the_call() {
    show({ calls: [call("a", "active")] })
    service.calls = []
    tryVerify(() => popup.ended)
    verify(words().includes("Call ended"), words().join(" | "))
    verify(/^1:0\d$/.test(popup.time) && words().includes(popup.time), words().join(" | "))        // how long it was
    compare(controls().length, 0)                                              // nothing to press any more
    show({ calls: [call("a", "active")], open: true })
    service.calls = []
    tryVerify(() => popup.ended)
    verify(words().includes("· Call ended"), words().join(" | "))              // after the time, on the card
    compare(controls().length, 0)
  }
  function test_the_keypad_shows_what_was_typed() {
    show({ calls: [call("a", "active")], open: true, keypad: true })
    popup.type("4")
    popup.type("2")
    popup.type("#")
    verify(words().includes("42#"), words().join(" | "))
    verify(!words().includes("Type here or on your keyboard"))
  }
  function test_a_failed_command_is_said_on_the_card() {
    show({ calls: [call("a", "active")] })
    verify(popup.small)
    popup.error = "Your iPhone didn't take that."
    tryVerify(() => words().includes("Your iPhone didn't take that."))
    compare(view.shape.width, 352)                                             // the card: the pill has no room for it
    popup.touched()
    tryVerify(() => !words().includes("Your iPhone didn't take that."))
  }

  // ------------------------------------------------------------ where everything is
  readonly property var corners: [{ tag: "top right" }, { tag: "top left", left: true }, { tag: "bottom right", bottom: true }, { tag: "bottom left", left: true, bottom: true }]
  readonly property var shapes: ({
    "ringing": { calls: [call("a", "incoming")] },
    "ringing, a long name": { calls: [call("a", "incoming", { name: "A caller with a name that is much longer than the card is wide" })] },
    "a second call rings": { calls: [call("a", "active"), call("b", "waiting")] },
    "dialling, a long name": { calls: [call("a", "dialing", { name: "A caller with a name that is much longer than the card is wide" })] },
    "pill": { calls: [call("a", "active")] },
    "pill, a long name": { calls: [call("a", "active", { name: "A caller with a name that is much longer than the card is wide" })] },
    "pill, on hold": { calls: [call("a", "held")] },
    "card, a long name": { calls: [call("a", "active", { name: "A caller with a name that is much longer than the card is wide" })], open: true },
    "card, sound on the iPhone": { calls: [call("a", "active")], open: true, away: true },
    "keypad": { calls: [call("a", "active")], open: true, keypad: true },
    "two calls, sound on the iPhone": { calls: [call("a", "active"), call("b", "held", { name: "Another caller with a name that is longer than its row" })], away: true }
  })
  function test_everything_is_inside_and_nothing_overlaps_data() {
    const all = []
    for (const name in shapes) for (const c of corners) for (const ratio of [1, 1.25, 1.5])
      all.push({ tag: name + ", " + c.tag + ", " + ratio * 100 + " %", l: Object.assign({}, shapes[name], c), ratio: ratio })
    return all
  }
  function test_everything_is_inside_and_nothing_overlaps(d) {
    Px.ratio = d.ratio
    show(d.l)
    const shape = box(view.shape), near = 0.01
    // the shape is in the corner of the screen it is at, and grows away from it
    fuzzyCompare(shape.x, d.l.left ? 0 : view.width - view.shape.width, near)
    fuzzyCompare(shape.y, d.l.bottom ? view.height - view.shape.height : 0, near)
    verify(view.shape.width > 0 && view.shape.height > 0 && shape.r <= view.width + near && shape.b <= view.height + near)
    // sizes and places are whole screen pixels
    for (const v of [shape.x, shape.y, view.shape.width, view.shape.height])
      verify(Math.abs(v * d.ratio - Math.round(v * d.ratio)) < near, "not on a pixel: " + v)
    const press = controls(), texts = seen(view, c => c.wrapMode !== undefined && c.text !== "")
    verify(press.length > 0)
    for (const item of press.concat(texts)) {
      const b = box(item), what = item.label || item.text
      verify(b.x >= shape.x - near && b.r <= shape.r + near && b.y >= shape.y - near && b.b <= shape.b + near,
             what + " is outside: " + JSON.stringify(b) + " in " + JSON.stringify(shape))
    }
    for (let i = 0; i < press.length; i++) for (let j = i + 1; j < press.length; j++) {
      const a = box(press[i]), b = box(press[j])
      verify(a.r <= b.x + near || b.r <= a.x + near || a.b <= b.y + near || b.b <= a.y + near, press[i].label + " is on " + press[j].label)
    }
    // no words under a button
    for (const t of texts) for (const p of press) {
      if (seen(p.parent, c => c === t).length) continue                        // a button's own label
      const a = box(t), b = box(p), drawn = Math.min(t.width, t.paintedWidth)
      const left = t.horizontalAlignment === Text.AlignHCenter ? a.x + (t.width - drawn) / 2 : a.x
      verify(left + drawn <= b.x + near || b.r <= left + near || a.b <= b.y + near || b.b <= a.y + near, "\"" + t.text + "\" is under " + p.label)
    }
  }
  function test_at_the_bottom_it_opens_upwards() {
    show({ calls: [call("a", "incoming")] })
    const down = box(control("Answer")).y - box(seen(view, c => c.text === "Caller a" && c.wrapMode !== undefined)[0]).y
    show({ calls: [call("a", "incoming")], bottom: true })
    const up = box(control("Answer")).y - box(seen(view, c => c.text === "Caller a" && c.wrapMode !== undefined)[0]).y
    verify(down > 0, "the buttons are under the caller at the top")
    verify(up < 0, "and above the caller at the bottom, so the caller stays where the pill was")
  }

  // ------------------------------------------------------------ keys
  function focused() { return controls().filter(c => c.activeFocus) }
  function test_tab_and_space_press_a_button() {
    show({ calls: [call("a", "incoming")] })
    compare(focused().length, 0)                                               // nothing has a ring before Tab
    keyClick(Qt.Key_Tab)
    compare(focused().length, 1)
    const order = [focused()[0].label]
    for (let i = 0; i < 2; i++) { keyClick(Qt.Key_Tab); order.push(focused()[0].label) }
    compare(order.slice().sort().join(), "Answer,Decline,Hide this. Your iPhone keeps ringing")
    while (focused()[0].label !== "Answer") keyClick(Qt.Key_Tab)
    keyClick(Qt.Key_Space)
    compare(service.asked.join(), "answer a")
  }
  function test_enter_presses_it_too_data() { return [{ tag: "Return", key: Qt.Key_Return }, { tag: "Enter", key: Qt.Key_Enter }] }
  function test_enter_presses_it_too(d) {
    show({ calls: [call("a", "incoming")] })
    do keyClick(Qt.Key_Tab); while (focused()[0].label !== "Decline")
    keyClick(d.key)
    compare(service.asked.join(), "hangup a")
  }
  function test_no_key_in_the_first_moment() {
    show({ calls: [call("a", "incoming")] })
    do keyClick(Qt.Key_Tab); while (focused()[0].label !== "Answer")
    service.calls = [call("b", "incoming")]                                    // another call, the same button
    wait(0)
    keyClick(Qt.Key_Space)
    compare(service.asked.length, 0)
  }
  function test_the_focus_starts_over_when_the_buttons_change() {
    show({ calls: [call("a", "active")] })
    keyClick(Qt.Key_Tab)
    compare(focused()[0].label, "Show the controls")
    keyClick(Qt.Key_Space)                                                     // the card opens: other buttons
    tryVerify(() => !popup.small)
    compare(focused().length, 0)
    Date.passed = (Date.passed || 0) + 1000
    keyClick(Qt.Key_Space)                                                     // so this presses nothing
    compare(popup.small, false)
    compare(service.asked.length, 0)
    keyClick(Qt.Key_Tab)
    compare(focused().length, 1)
  }
  function test_a_focused_button_that_cant_be_pressed_any_more_gives_the_focus_back() {
    show({ calls: [call("a", "incoming")] })
    do keyClick(Qt.Key_Tab); while (focused()[0].label !== "Answer")
    service.connected = false                                                  // the listener is gone: nothing can be pressed
    compare(seen(view, c => c.activeFocus && c.guard !== undefined).length, 0) // so no button has the ring
    keyClick(Qt.Key_Tab)
    compare(seen(view, c => c.activeFocus && c.guard !== undefined).length, 0) // and Tab finds none
    service.connected = true
    keyClick(Qt.Key_Tab)                                                       // back: Tab starts over
    compare(focused().length, 1)
    keyClick(Qt.Key_Escape)                                                    // and the popup still has the keys
    verify(view.activeFocus)
  }
  function test_tab_skips_what_cant_be_pressed() {
    show({ calls: [call("a", "active")], open: true, away: true })             // mute is the iPhone's now
    const reached = []
    for (let i = 0; i < 8; i++) { keyClick(Qt.Key_Tab); for (const c of focused()) if (!reached.includes(c.label)) reached.push(c.label) }
    verify(reached.includes("End call"), reached.join())
    verify(reached.includes("Keypad"), reached.join())
    verify(!reached.includes("Mute"), reached.join())
  }
  function test_digits_go_to_the_open_keypad_and_escape_closes() {
    show({ calls: [call("a", "active")], open: true, keypad: true })
    keyClick(Qt.Key_5)
    keyClick(Qt.Key_NumberSign)
    keyClick(Qt.Key_A)
    compare(service.asked.join(), "tones 5,tones #")
    keyClick(Qt.Key_Escape)
    compare(popup.keypadOpen, false)
    keyClick(Qt.Key_5)
    compare(service.asked.length, 2)
    keyClick(Qt.Key_Escape)
    compare(popup.small, true)
  }

  // ------------------------------------------------------------ tips
  function tip() { return seen(test, c => c.words !== undefined && c.target !== undefined) }
  function test_a_tip_says_why_it_cant_be_pressed() {
    show({ calls: [call("a", "active")], open: true, away: true })
    const mute = seen(view, c => c.label === "Mute" && c.containsMouse !== undefined)[0], p = mute.mapToItem(view, mute.width / 2, mute.height / 2)
    compare(tip().length, 0)
    mouseMove(view, p.x, p.y)
    tryVerify(() => tip().length === 1)                                        // after a moment under the mouse
    compare(tip()[0].words, "The call is on your iPhone. Mute it there")
    const t = box(tip()[0]), m = box(mute)
    verify(t.x >= 0 && t.r <= view.width, "the tip stays inside the popup")
    verify(t.y >= m.b, "under its button")
    mouseMove(view, 2, view.height - 2)
    tryVerify(() => tip().length === 0)
  }
  function test_a_tip_goes_with_a_click_and_stands_above_at_the_bottom() {
    show({ calls: [call("a", "active")], bottom: true })
    const end = control("End call"), p = end.mapToItem(view, end.width / 2, end.height / 2)
    mouseMove(view, p.x, p.y)
    tryVerify(() => tip().length === 1)
    compare(tip()[0].words, "End call")
    verify(box(tip()[0]).b <= box(end).y, "above its button, where the popup has room")
    mouseClick(view, p.x, p.y)
    compare(tip().length, 0)
    compare(service.asked.join(), "hangup a")
  }
  function test_a_button_with_words_has_no_tip() {
    show({ calls: [call("a", "incoming")] })
    const answer = control("Answer"), p = answer.mapToItem(view, answer.width / 2, answer.height / 2)
    mouseMove(view, p.x, p.y)
    tryVerify(() => answer.containsMouse)
    compare(popup.hovered, null)
  }

  // ------------------------------------------------------------ a caller's photo
  function picture() {
    const path = StandardPaths.writableLocation(StandardPaths.TempLocation).toString().replace(/^file:\/\//, "") + "/tst calls photo #1.png"
    let saved = null
    paint.grabToImage(result => { saved = result.saveToFile(path) })
    tryVerify(() => saved !== null)
    verify(saved, path)
    return path
  }
  // Every photo that is being read or shown, from `from` down (also what isn't visible).
  function photos(from, out) {
    out = out || []
    for (const c of from.children) { if (c.path !== undefined && c.loading !== undefined) out.push(c); photos(c, out) }
    return out
  }
  function test_a_photo_takes_the_icons_place_when_it_is_decoded() {
    const path = picture()
    const avatar = createTemporaryObject(avatarComponent, test, { call: call("a", "incoming", { photo: path }), form: "ringing", hold: true })
    compare(avatar.settled, false)                                             // one is wanted, and it isn't asked for yet
    compare(photos(avatar).length, 0)
    avatar.hold = false
    compare(photos(avatar).length, 1)
    compare(photos(avatar)[0].path, path)
    tryVerify(() => avatar.settled)
    compare(avatar.shows, true)
    avatar.call = call("a", "active")                                          // the contact has none any more
    compare(avatar.shows, false)
    compare(avatar.settled, true)
  }
  // The next two look at the screen and don't ask the avatar: these tests run on the software renderer, which draws
  // nothing that needs a shader, and there a photo that "shows" was an empty ring.
  readonly property var beside: ({ x: 120, y: 120, fades: false })             // off the picture the photo is made from
  // The colour on the screen at a place in the avatar, both from 0 to 1.
  function drawn(avatar, x, y) { return grabImage(avatar).pixel(Math.round(x * avatar.width), Math.round(y * avatar.height)) }
  function near(a, b) { return Math.abs(a.r - b.r) + Math.abs(a.g - b.g) + Math.abs(a.b - b.b) < 0.1 }
  function test_the_photo_is_drawn_as_a_circle_data() { return [{ tag: "small", size: 40 }, { tag: "large", size: 64 }, { tag: "odd", size: 51 }] }
  function test_the_photo_is_drawn_as_a_circle(d) {
    const avatar = createTemporaryObject(avatarComponent, test, Object.assign({ call: call("a", "incoming", { photo: picture() }), form: "ringing", size: d.size }, beside))
    tryVerify(() => avatar.shows)
    tryVerify(() => near(drawn(avatar, 0.5, 0.5), Qt.color("#f0c040")), 5000, "its middle is in the middle: " + drawn(avatar, 0.5, 0.5))
    for (const [x, y] of [[0.5, 0.14], [0.5, 0.86], [0.14, 0.5], [0.86, 0.5]])
      verify(near(drawn(avatar, x, y), Qt.color("#3060c0")), "all of it, to the ring: " + drawn(avatar, x, y) + " at " + x + ", " + y)
    for (const [x, y] of [[0.06, 0.06], [0.94, 0.06], [0.06, 0.94], [0.94, 0.94]])
      verify(near(drawn(avatar, x, y), drawn(avatar, 0, 0)), "nothing in the corners of its square: " + drawn(avatar, x, y) + " at " + x + ", " + y)
  }
  function test_a_photo_that_isnt_square_keeps_its_shape() {
    paint.width = 128                                                          // twice as wide: the yellow square is its middle half, as before
    paint.children[0].x = 48
    const avatar = createTemporaryObject(avatarComponent, test, Object.assign({ call: call("a", "incoming", { photo: picture() }), form: "ringing", size: 64 }, beside))
    paint.width = 64
    paint.children[0].x = 16
    tryVerify(() => avatar.shows)
    tryVerify(() => near(drawn(avatar, 0.5, 0.5), Qt.color("#f0c040")), 5000, "" + drawn(avatar, 0.5, 0.5))
    verify(near(drawn(avatar, 0.5, 0.14), Qt.color("#3060c0")), "its whole height: " + drawn(avatar, 0.5, 0.14))
    verify(near(drawn(avatar, 0.3, 0.5), Qt.color("#f0c040")), "and so only the middle of its width: " + drawn(avatar, 0.3, 0.5))
    verify(near(drawn(avatar, 0.14, 0.5), Qt.color("#3060c0")), "" + drawn(avatar, 0.14, 0.5))
  }
  function test_a_photo_that_cant_be_shown_leaves_the_icon() {
    const avatar = createTemporaryObject(avatarComponent, test, { call: call("a", "incoming", { photo: "/nonexistent/call-photos/x.png" }), form: "ringing" })
    if (test.GraphicsInfo.api !== GraphicsInfo.Software) ignoreWarning(/Cannot open/)   // an Image says so, a Canvas doesn't
    tryVerify(() => avatar.settled)
    compare(avatar.shows, false)
  }
  function test_no_photo_is_loaded_before_the_first_frame() {
    const path = picture()
    if (view) view.destroy()
    service = createTemporaryObject(serviceComponent, test, { calls: [call("a", "incoming", { photo: path })] })
    popup = createTemporaryObject(stateComponent, test, { service: service })
    view = popupComponent.createObject(test, { popup: popup })
    waitForRendering(view)
    compare(photos(view).length, 0)                                            // the first frame doesn't wait for a file
    compare(view.ready, false)                                                 // what a second view of the call waits for
    popup.framed = true
    verify(photos(view).length > 0)
    tryVerify(() => view.ready)
  }
  function test_the_icon_says_what_kind_of_call_it_is() {
    const avatar = createTemporaryObject(avatarComponent, test, { call: call("a", "incoming"), form: "ringing" })
    const seenGlyphs = {}
    for (const form of ["ringing", "outgoing", "active", "held", "ended"]) { avatar.form = form; seenGlyphs[avatar.glyph] = form }
    compare(Object.keys(seenGlyphs).length, 5)
    avatar.form = "held"
    const held = String(avatar.tint)
    avatar.form = "active"
    verify(held !== String(avatar.tint))
  }

  // ------------------------------------------------------------ whole pixels on a scaled screen
  function test_px_data() {
    return [
      { tag: "100 %", ratio: 1, line: 1, snap: [[10.4, 10], [0.6, 1]], whole: [[357, 357], [356.2, 357]] },
      { tag: "125 %", ratio: 1.25, line: 0.8, snap: [[10.4, 10.4], [10.5, 10.4], [1, 0.8]], whole: [[357, 360], [360, 360], [0.5, 4]] },
      { tag: "150 %", ratio: 1.5, line: 4 / 3, snap: [[10, 10], [5, 16 / 3]], whole: [[357, 358], [358, 358]] },
      { tag: "175 %", ratio: 1.75, line: 8 / 7, snap: [[4, 4]], whole: [[357, 360]] },
      { tag: "200 %", ratio: 2, line: 1, snap: [[10.3, 10.5], [10.2, 10]], whole: [[356.5, 357]] },
      { tag: "a scale no length fits", ratio: 1.337, line: 1 / 1.337, snap: [], whole: [[357, 357]] }
    ]
  }
  function test_px(d) {
    Px.ratio = d.ratio
    fuzzyCompare(Px.line, d.line, 1e-9)
    fuzzyCompare(Px.line * d.ratio, Math.round(Px.line * d.ratio), 1e-9)       // a hairline is whole pixels, never none
    verify(Px.line > 0)
    for (const [v, want] of d.snap) fuzzyCompare(Px.snap(v), want, 1e-9)
    for (const [v, want] of d.whole) compare(Px.whole(v), want)
  }
}
