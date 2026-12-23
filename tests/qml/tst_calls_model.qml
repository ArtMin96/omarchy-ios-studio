import QtQuick
import QtTest
import "../../lib/Calls.js" as Calls

// lib/Calls.js: the wire format of docs/calls-protocol.md and how a call reads on screen.
TestCase {
  name: "CallsModel"

  function call(id, state, extra) {
    return Object.assign({ id: id, phone: "ag0", state: state, number: "", withheld: false, name: "", photo: "", since: null }, extra || {})
  }
  function state(extra) { return Object.assign({ event: "state", seq: 1, service: "ready", sound: "computer", muted: false, phones: [], calls: [] }, extra || {}) }

  function test_a_line_must_be_a_short_json_object() {
    compare(Calls.parseLine('{"a": 1}').a, 1)
    for (const bad of ["", "null", "[1]", "3", "{", undefined]) compare(Calls.parseLine(bad), null)
    const over = '{"a": "' + "x".repeat(Calls.MAX_LINE) + '"}'
    compare(Calls.parseLine(over), null)
    compare(Calls.parseLine('{"a": "' + "ж".repeat(Calls.MAX_LINE / 2) + '"}'), null)       // counted in bytes
    verify(Calls.parseLine('{"a": "' + "x".repeat(Calls.MAX_LINE - 9) + '"}') !== null)
    compare(Calls.byteLength("aж€😀"), 1 + 2 + 3 + 4)
  }

  function test_names_are_one_harmless_line() {
    compare(Calls.clean("  Anna\n\u202ePetrosyan\u0007 "), "AnnaPetrosyan")
    compare(Calls.clean("x".repeat(200)).length, 80)
    compare(Calls.clean("😀".repeat(200)), "😀".repeat(80))          // 80 characters, each whole (Array.from() would count halves)
    compare(Calls.clean(null), "")
    compare(Calls.clean({}), "")
  }

  function test_state() {
    const s = Calls.parseState(state({ contacts: "ready", muted: true, sound: "nonsense", phones: [{ id: "ag0", name: "Phone", audio: true }, { name: "no id" }, null],
      calls: [call("a", "incoming", { name: "Anna", number: "+37499000000" }), call("", "active"), call("b", "dancing"), "text"] }))
    compare(s.contacts, "ready")
    compare(s.muted, true)
    compare(s.sound, "computer")
    compare(JSON.stringify(s.phones), '[{"id":"ag0","name":"Phone","audio":true,"switching":false}]')
    compare(s.calls.length, 1)
    compare(s.calls[0].name, "Anna")
    for (const bad of [null, {}, { event: "state" }, state({ seq: "1" }), state({ seq: NaN })]) compare(Calls.parseState(bad), null)
    compare(Calls.parseState(state({ calls: null, phones: {} })).calls.length, 0)
    const many = []
    for (let i = 0; i < 40; i++) many.push(call("c" + i, "held"))
    compare(Calls.parseState(state({ calls: many })).calls.length, Calls.MAX_CALLS)
    compare(Calls.parseState(state({ calls: [call("a", "incoming", { withheld: true, number: "+1555" })] })).calls[0].number, "")
  }

  function test_the_way_to_the_iphone() {
    const s = o => Calls.parseState(state(Object.assign({ phones: [] }, o)))
    compare(s({ computer: "oma\nrchy", iphone: "paired", iphoneName: "Alex's\u202e iPhone" }).computer, "omarchy")
    compare(s({ iphoneName: "Alex's\u202e iPhone" }).iphoneName, "Alex's iPhone")
    for (const c of [["none", "none"], ["paired", "paired"], ["connected", "connected"], ["ready", "none"], [undefined, "none"], [7, "none"]])
      compare(s({ iphone: c[0] }).iphone, c[1])                 // ready is what `phones` says
    compare(s({ iphone: "connected", phones: [{ id: "ag0" }] }).iphone, "ready")
  }

  function test_what_did_not_change_stays_the_same_object() {
    const one = Calls.parseState(state({ calls: [call("a", "active"), call("b", "held")], phones: [{ id: "ag0", name: "P" }] }))
    const same = Calls.parseState(state({ seq: 2, calls: [call("a", "active"), call("b", "held")], phones: [{ id: "ag0", name: "P" }] }), one)
    verify(same.calls === one.calls)
    verify(same.phones === one.phones)
    const next = Calls.parseState(state({ seq: 3, calls: [call("a", "active"), call("b", "active")] }), one)
    verify(next.calls !== one.calls)
    verify(next.calls[0] === one.calls[0])
    verify(next.calls[1] !== one.calls[1])
  }

  function test_a_photo_is_a_plain_path_in_the_folder_data() {
    return [
      { tag: "in it", path: "/run/u/ios/call-photos/3f.jpg", ok: true },
      { tag: "odd name", path: "/run/u/ios/a b#%?.png", ok: true },
      { tag: "folder with slash", path: "/run/u/ios/x.jpg", folder: "/run/u/ios/", ok: true },
      { tag: "outside", path: "/etc/passwd" },
      { tag: "neighbour", path: "/run/u/ios-other/x.jpg" },
      { tag: "up", path: "/run/u/ios/../x.jpg" },
      { tag: "up inside", path: "/run/u/ios/call-photos/../../x.jpg" },
      { tag: "dot", path: "/run/u/ios/./x.jpg" },
      { tag: "double slash", path: "/run/u/ios//x.jpg" },
      { tag: "the folder", path: "/run/u/ios/" },
      { tag: "url", path: "file:///run/u/ios/x.jpg" },
      { tag: "web", path: "https://example.org/run/u/ios/x.jpg" },
      { tag: "image provider", path: "image://icon/x" },
      { tag: "relative", path: "call-photos/x.jpg" },
      { tag: "line break", path: "/run/u/ios/x\n.jpg" },
      { tag: "too long", path: "/run/u/ios/" + "x".repeat(600) },
      { tag: "not text", path: { a: 1 } },
      { tag: "no folder", path: "/x.jpg", folder: "" },
      { tag: "no absolute folder", path: "run/x.jpg", folder: "run" },
    ]
  }
  function test_a_photo_is_a_plain_path_in_the_folder(d) {
    const folder = d.folder === undefined ? "/run/u/ios" : d.folder
    compare(Calls.photoPath(d.path, folder), d.ok ? d.path : "")
    compare(Calls.parseState(state({ calls: [call("a", "active", { photo: d.path })] }), null, folder).calls[0].photo, d.ok ? d.path : "")
  }
  function test_file_url() {
    compare(Calls.fileUrl("/run/a b#%?.png"), "file:///run/a%20b%23%25%3F.png")
    compare(Calls.fileUrl(""), "")
  }

  function test_view() {
    const a = call("a", "active"), h = call("h", "held"), w = call("w", "waiting"), d = call("d", "dialing"), i = call("i", "incoming")
    const see = calls => { const v = Calls.view(calls); return [v.form, v.main ? v.main.id : "", v.other ? v.other.id : "", v.more].join(" ") }
    compare(see([]), "   0")
    compare(see(undefined), "   0")
    compare(see([i]), "ringing i  0")
    compare(see([d]), "outgoing d  0")
    compare(see([a]), "active a  0")
    compare(see([h]), "held h  0")
    compare(see([a, w]), "ringing w a 0")
    compare(see([h, a]), "active a h 0")
    compare(see([h, d]), "outgoing d h 0")
    compare(see([h, i]), "ringing i h 0")
    compare(see([a, h, w]), "ringing w a 1")
  }

  function test_what_bluetooth_would_do_to_another_call_is_not_offered() {
    const a = call("a", "active"), h = call("h", "held"), w = call("w", "waiting"), i = call("i", "incoming"), far = call("x", "held", { phone: "ag1" })
    verify(Calls.canHangup([i], i))
    verify(!Calls.canHangup([i, h], i))
    verify(Calls.canHangup([i, far], i))                       // on hold on another iPhone
    verify(Calls.canHangup([a, w], w))
    verify(Calls.canHangup([a, w], a))
    verify(!Calls.canHangup([a, h, w], a))
    verify(!Calls.canHangup([a, h, w], h))
    verify(!Calls.canHangup([h, w], h))
    verify(Calls.canHangup([a, h], h))
    verify(!Calls.canHangup([a], null))
    verify(!Calls.canSwap([a], "ag0"))
    verify(Calls.canSwap([h], "ag0"))
    verify(Calls.canSwap([a, h], "ag0"))
    verify(!Calls.canSwap([a, h, w], "ag0"))
    verify(!Calls.canSwap([a, far], "ag0"))
  }

  function test_who_it_is() {
    compare(Calls.caller(call("a", "active", { name: "Anna", number: "+37499000000" })), "Anna")
    compare(Calls.callerDetail(call("a", "active", { name: "Anna", number: "+37499000000" })), "+374\u00a099\u00a0000\u00a0000")
    compare(Calls.caller(call("a", "active", { number: "+37499000000" })), "+374\u00a099\u00a0000\u00a0000")
    compare(Calls.callerDetail(call("a", "active", { number: "+37499000000" })), "")
    compare(Calls.caller(call("a", "active", { withheld: true })), "Hidden number")
    compare(Calls.caller(call("a", "active")), "Unknown caller")
    compare(Calls.caller(null), "")
    compare(Calls.phoneName([{ id: "ag0", name: "P" }], "ag0"), "P")
    compare(Calls.phoneName([{ id: "ag0", name: "" }], "ag0"), "your iPhone")
    compare(Calls.phoneName([], "ag0"), "your iPhone")
  }

  function test_numbers_data() {
    return [["+14155550167", "+1 415 555 0167"], ["+447700900123", "+44 770 090 0123"], ["+37499000000", "+374 99 000 000"], ["0990000000", "099 000 0000"],
            ["*100#", "*100#"], ["112", "112"], ["+7 (999) 1", "+7 (999) 1"], ["1234567890123456789", "1234567890123456789"]]
      .map(r => ({ tag: r[0], number: r[0], out: r[1] }))
  }
  function test_numbers(d) { compare(Calls.formatNumber(d.number).replace(/\u00a0/g, " "), d.out) }

  function test_duration() {
    compare(Calls.duration(1000, 1007000), "0:07")
    compare(Calls.duration(1000, 1000000 + 754900), "12:34")
    compare(Calls.duration(1000, 1000000 + 3723000), "1:02:03")
    compare(Calls.duration(1000, 900000), "0:00")
    compare(Calls.duration(-60.5, 5000), "1:05")               // a call older than the program that shows it
    compare(Calls.duration(null, 5), "")
    compare(Calls.untilNextSecond(100.25, 101000), 250)
    compare(Calls.untilNextSecond(100, 100000), 1000)
    verify(Calls.untilNextSecond(200, 100000) >= 1)
  }
  // `since` is read against the computer's clock once, however that clock is set later.
  function test_since_is_read_once() {
    const read = (seq, calls, prev, date, now) => Calls.parseState(state({ seq: seq, calls: calls }), prev, "", { date: date * 1000, now: now * 1000 })
    const one = read(1, [call("a", "active", { since: 5000 })], null, 5065, 100)
    compare(Calls.duration(one.calls[0].since, 100000), "1:05")
    for (const jump of [-3600, 3600]) {
      const next = read(2, [call("a", "held", { since: 5000 }), call("b", "active", { since: 5070 + jump })], one, 5075 + jump, 110)
      compare(Calls.duration(next.calls[0].since, 110000), "1:15")
      compare(Calls.duration(next.calls[1].since, 110000), "0:05")
    }
    compare(Calls.duration(read(1, [call("a", "active", { since: 9000 })], null, 5000, 100).calls[0].since, 100000), "0:00")   // never negative
  }
}
