import QtQuick
import QtTest
import "../core"
import "../lib/Calls.js" as Calls
import "../services"

// services/CallService.qml with a stand-in for its socket (services/CallSocket.qml needs Quickshell).
TestCase {
  id: tc
  name: "CallsService"

  property var link: null                // the service's transport, the last one made
  property int links: 0
  Component {
    id: fake
    Item {
      property string path: "/run/ios/calls.sock"
      property bool wanted: false
      property int tries: 0
      property var sent: []
      signal line(string text)
      signal closed()
      onWantedChanged: if (wanted) tries++
      function send(text) { sent.push(JSON.parse(text)) }
      Component.onCompleted: { tc.link = this; tc.links++ }
    }
  }
  Component { id: comp; CallService { transport: fake; firstWait: 20; longestWait: 80; replyTimeout: 150 } }

  property var results: []
  function cb(name) { return function(ok, error) { tc.results.push(name + ":" + (ok ? "ok" : error.code)) } }
  function init() { link = null; links = 0; results = [] }
  function make(props) { return createTemporaryObject(comp, tc, Object.assign({ active: true }, props || {})) }
  function state(seq, extra) {
    link.line(JSON.stringify(Object.assign({ event: "state", seq: seq, service: "ready", sound: "computer", muted: false, contacts: "ready",
      phones: [{ id: "ag0", name: "P", audio: true }], calls: [{ id: "c1", phone: "ag0", state: "incoming", number: "+1555", name: "", photo: "/run/ios/call-photos/a.jpg" }] }, extra || {})))
  }
  function reply(id, ok, error) { link.line(JSON.stringify({ id: id, ok: ok, error: error })) }

  function test_nothing_runs_until_it_is_active() {
    const s = make({ active: false })
    compare(links, 0)
    compare(s.connected, false)
    compare(s.calls.length, 0)
    s.active = true
    compare(link.wanted, true)
    compare(s.connected, false)                              // not before the first state
    state(1)
    compare(s.connected, true)
    s.active = false
    compare(link.wanted, false)
    compare(s.connected, false)
    compare(s.calls.length, 0)
    wait(60)
    compare(link.tries, 1)
  }

  function test_the_state() {
    const s = make()
    state(5)
    compare(s.serviceState, "ready")
    compare(s.contacts, "ready")
    compare(s.sound, "computer")
    compare(s.phones[0].audio, true)
    compare(s.calls[0].state, "incoming")
    compare(s.calls[0].photo, "/run/ios/call-photos/a.jpg")
    state(4, { calls: [] })                                  // older than what is shown
    compare(s.calls.length, 1)
    state(6, { muted: true, calls: [{ id: "c1", phone: "ag0", state: "held", photo: "/etc/passwd" }] })
    compare(s.muted, true)
    compare(s.calls[0].state, "held")
    compare(s.calls[0].photo, "")
    // only what something shows: which call rings is Calls.ringing(calls), and a merged call looks like any other
    for (const gone of ["ringing", "current", "held"]) compare(s[gone], undefined, gone)
    verify(!("multiparty" in s.calls[0]))
  }

  function test_lines_it_does_not_understand_are_dropped() {
    const s = make()
    state(1)
    for (const bad of ["", "nonsense", "[]", "null", '{"event": "state"}', '{"event": "other"}', '{"id": 99, "ok": true}', '{"event":"state","seq":9,"calls":[],"x":"' + "x".repeat(17000) + '"}'])
      link.line(bad)
    compare(s.connected, true)
    compare(s.calls.length, 1)
  }

  function test_every_command() {
    const s = make()
    state(1)
    s.answer("c1", cb("a")); s.hangup("c1"); s.swap("ag0"); s.tones("ag0", "1#"); s.setMuted(true); s.setSound("computer"); s.dial("ag0", "112")
    compare(JSON.stringify(link.sent), JSON.stringify([{ cmd: "answer", call: "c1", id: 1 }, { cmd: "hangup", call: "c1", id: 2 }, { cmd: "swap", phone: "ag0", id: 3 },
      { cmd: "tones", phone: "ag0", tones: "1#", id: 4 }, { cmd: "mute", on: true, id: 5 }, { cmd: "sound", where: "computer", id: 6 }, { cmd: "dial", phone: "ag0", number: "112", id: 7 }]))
  }

  // Closing the popup is a command for a call: it has a place when the lists have taken theirs, and always gets an answer.
  function test_hide() {
    const s = make()
    state(1)
    for (let i = 0; i < 30; i++) s.request({ cmd: "contacts" }, null)
    s.hide(["c1", "c2"], cb("hide"))
    compare(JSON.stringify(link.sent[link.sent.length - 1]), JSON.stringify({ cmd: "hide", calls: ["c1", "c2"], id: 9 }))
    reply(9, true)
    s.hide(["c1"], cb("old listener"))
    reply(10, false, { code: "bad-args", message: "No such command." })
    s.hide(["c1"], cb("no answer"))
    tryVerify(() => results.length === 3)
    s.hide(["c1"], cb("gone"))
    link.closed()
    s.hide(["c1"], cb("after"))
    compare(results.join(), "hide:ok,old listener:bad-args,no answer:timeout,gone:disconnected,after:disconnected")
  }

  SignalSpy { id: pinged; signalName: "pinged" }
  function test_ping() {
    const s = make()
    pinged.target = s
    pinged.clear()
    state(7)
    link.line(JSON.stringify({ event: "ping" }))
    compare(pinged.count, 1)
    compare(pinged.signalArguments[0][0], 7)
    // whatever waits: every place taken, no answer to any of them
    for (let i = 0; i < 30; i++) s.swap("ag0")
    const n = link.sent.length
    for (let i = 0; i < 40; i++) s.alive(7)
    compare(link.sent.length, n + 40)
    compare(link.sent[n].cmd, "alive")
    compare(link.sent[n].seq, 7)
    reply(link.sent[n].id, true)                             // its answer is nobody's
    reply(1, true)
    s.hangup("c1", cb("place"))                              // none of them took a place
    compare(link.sent[link.sent.length - 1].cmd, "hangup")
  }

  // Connecting takes up to 30 s; a command sent after it still has its own, shorter limit. Each limit is far from the
  // other, so no pause of the computer can make both run out in one go.
  function test_connect_has_its_own_limit() {
    const s = make({ connectTimeout: 600000 })
    state(1, { computer: "omarchy", iphone: "paired", iphoneName: "Alex's iPhone", phones: [], calls: [] })
    compare([s.computer, s.iphone, s.iphoneName].join(), "omarchy,paired,Alex's iPhone")
    s.connectPhone(cb("connect"))
    compare(link.sent[0].cmd, "connect")
    s.setMuted(true, cb("mute"))
    tryVerify(() => results.length >= 1)
    compare(results.join(), "mute:timeout")
    const deadline = findChild(s, "deadline")
    verify(deadline.running)
    verify(deadline.interval > 300000, deadline.interval)    // the rest of connect's own limit
    s.active = false
    compare(results.join(), "mute:timeout,connect:disconnected")
  }
  function test_connect_runs_out_too() {
    const s = make({ connectTimeout: 20, replyTimeout: 600000 })
    state(1, { iphone: "paired", phones: [], calls: [] })
    s.setMuted(true, cb("mute"))
    s.connectPhone(cb("connect"))
    tryVerify(() => results.length >= 1)
    compare(results.join(), "connect:timeout")
  }

  // The listener says when its own try to connect the iPhone for calls is over. One that doesn't say is taken as at it.
  function test_connecting_for_calls() {
    const s = make()
    compare(s.connecting, true)
    state(1, { iphone: "connected", phones: [], calls: [] })                        // a listener from before the field
    compare(s.connecting, true)
    state(2, { iphone: "connected", connecting: true, phones: [], calls: [] })
    compare(s.connecting, true)
    state(3, { iphone: "connected", connecting: false, phones: [], calls: [] })
    compare([s.iphone, s.connecting].join(), "connected,false")
    state(4, { iphone: "connected", connecting: "no", phones: [], calls: [] })
    compare(s.connecting, true)
    state(5, { iphone: "connected", connecting: false, phones: [], calls: [] })
    s.active = false
    compare(s.connecting, true)                              // nothing is known again
  }

  function test_watching_the_contacts_step() {
    const s = make()
    let got = []
    const told = (ok, error, reply) => got.push(ok ? "seconds:" + (reply.seconds || 0) : error.code)
    s.watchContacts(true, told)                              // nobody there yet
    compare(link.sent.length, 0)
    compare(got.join(), "disconnected")
    state(1)
    s.watchContacts(true, told); s.watchContacts(false)
    compare(link.sent.map(m => m.cmd + m.on).join(), "contacts-watchtrue,contacts-watchfalse")
    link.line(JSON.stringify({ id: link.sent[0].id, ok: true, seconds: 600 }))       // for how long it goes on asking
    reply(link.sent[1].id, true)                             // off waits for no answer, and takes no place
    compare(got.join(), "disconnected,seconds:600")
    s.watchContacts(true, told)
    reply(link.sent[2].id, true)                             // a listener from before `seconds`
    s.watchContacts(true, told)
    link.closed()
    compare(got.join(), "disconnected,seconds:600,seconds:0,disconnected")
  }

  readonly property var realNow: Date.now
  function test_the_clock_is_set_data() { return [{ tag: "back", by: -3600000 }, { tag: "forward", by: 3600000 }] }
  function test_the_clock_is_set(d) {
    const s = make({ replyTimeout: 1000 })
    const on = since => [{ id: "c1", phone: "ag0", state: "active", number: "", name: "", photo: "", since: since }]
    const since = realNow() / 1000 - 65
    state(1, { calls: on(since) })
    s.answer("c1", cb("one"))
    try {
      Date.now = () => realNow() + d.by
      state(2, { calls: on(since), muted: true })
      compare(Calls.duration(s.calls[0].since, Clock.now()), "1:05")
      s.hangup("c1", cb("two"))
      compare(results.length, 0)
      const deadline = findChild(s, "deadline")
      verify(deadline.running)
      verify(deadline.interval > 500 && deadline.interval <= 1000, deadline.interval)        // not over too early, nor in an hour
      tryVerify(() => results.length === 2)
      compare(results.join(), "one:timeout,two:timeout")
    } finally { Date.now = realNow }
  }

  function test_each_callback_once() {
    const s = make()
    s.answer("c1", cb("early"))
    compare(results.join(), "early:disconnected")
    state(1)
    s.answer("c1", cb("one")); s.hangup("c1", cb("two")); s.swap("ag0", cb("late"))
    reply(3, false, { code: "call-changed", message: "The call changed.\nReally" })                 // out of order
    reply(2, true)                                             // `early` never got an id
    reply(2, true)
    reply(3, true)
    compare(results.join(), "early:disconnected,late:call-changed,two:ok")
    tryVerify(() => results.length === 4)
    compare(results.join(), "early:disconnected,late:call-changed,two:ok,one:timeout")
    reply(1, true)
    compare(results.length, 4)
  }

  function test_a_lost_connection_answers_what_waits_and_comes_back() {
    const s = make()
    state(9)
    s.answer("c1", cb("one")); s.hangup("c1", cb("two"))
    link.closed()
    compare(results.join(), "one:disconnected,two:disconnected")
    compare(s.connected, false)
    tryCompare(link, "tries", 2)
    compare(links, 1)                                        // the same object, not one per try
    state(1, { calls: [] })                                  // a new listener counts from the start
    compare(s.connected, true)
    compare(s.calls.length, 0)
    reply(1, true)
    compare(results.length, 2)
  }

  // The waits the service asks for, not how long the computer took over them.
  function test_waits_grow() {
    const s = make({ firstWait: 30, longestWait: 120 })
    const retry = findChild(s, "retry"), asked = []
    for (let i = 0; i < 4; i++) {
      const n = link.tries
      link.closed()
      verify(retry.running)
      asked.push(retry.interval)
      tryCompare(link, "tries", n + 1)
    }
    compare(asked.join(), "30,60,120,120")
    state(1)                                                 // it answers: the next break starts short again
    link.closed()
    compare(retry.interval, 30)
  }

  function test_no_more_than_16_wait() {
    const s = make()
    state(1)
    for (let i = 0; i < 40; i++) s.tones("ag0", "1", cb("t"))
    compare(link.sent.length, 16)
    compare(results.join(), Array(24).fill("t:busy").join())
    s.active = false
    compare(results.length, 40)
  }

  function test_a_request_gets_the_whole_answer() {
    const s = make()
    compare(s.folder, "")
    compare(s.book, 0)
    state(1, { book: 7 })
    compare(s.folder, "/run/ios")
    compare(s.book, 7)
    let got = null
    const cmd = { cmd: "contacts", query: "an", offset: 0, limit: 50 }
    s.request(cmd, function(ok, error, answer) { got = [ok, error, answer] })
    compare(cmd.id, undefined)                               // it sends a copy
    compare(link.sent[0].query, "an")
    link.line(JSON.stringify({ id: link.sent[0].id, ok: true, total: 1, book: 7, items: [{ id: "p1", name: "Anna" }] }))
    compare(got[0], true)
    compare(got[2].items[0].name, "Anna")
    s.request(cmd, function(ok, error, answer) { got = [ok, error, answer] })
    s.active = false
    compare(got[0], false)
    compare(got[1].code, "disconnected")
    compare(got[2], null)
  }

  function test_lists_leave_room_for_the_call() {
    const s = make()
    state(1)
    for (let i = 0; i < 20; i++) s.request({ cmd: "photo", contact: "p" + i }, cb("list"))
    compare(link.sent.length, 8)
    s.answer("c1", cb("answer"))
    compare(link.sent.length, 9)
    compare(link.sent[8].cmd, "answer")
    link.line(JSON.stringify({ id: link.sent[8].id, ok: true }))                                  // before the lists
    compare(results[results.length - 1], "answer:ok")
  }

  function test_a_callback_may_throw_or_send_again() {
    const s = make()
    state(1)
    ignoreWarning(/a command's callback failed/)
    s.answer("c1", function() { throw new Error("oops") })
    s.hangup("c1", function() { s.swap("ag0", cb("again")) })
    link.closed()
    compare(results.join(), "again:disconnected")
  }

  function test_another_path_connects_again() {
    const s = make({ socketPath: "/run/one/calls.sock" })
    compare(link.path, "/run/one/calls.sock")
    state(1, { calls: [{ id: "c1", phone: "ag0", state: "active", photo: "/run/one/p.jpg" }] })
    compare(s.calls[0].photo, "/run/one/p.jpg")
    s.socketPath = "/run/two/calls.sock"
    compare(link.path, "/run/two/calls.sock")
    compare(link.tries, 2)
    compare(s.connected, false)
  }
}
