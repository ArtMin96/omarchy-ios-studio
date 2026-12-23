import QtQuick
import "../core"
import "../lib/Calls.js" as Calls

// Calls on the iPhone, from the calls listener (docs/calls-protocol.md): a client of its socket, used by the popup
// (calls.qml) and the app. Connected while `active`, and reconnects by itself with growing waits (0.25 s to 15 s);
// nothing runs while it isn't active.
//   CallService { id: calls; active: true }
//   calls.answer(call.id, function(ok, error) { … })       // error: {code, message}
// The properties hold the last state the listener sent (empty ones when not active): check `connected` before you
// offer a button. A call's `since` is in seconds of Clock.now(), which no change of the computer's clock moves. Every command
// calls its `cb` exactly once: with the listener's reply, after 12 s without one, or when the connection ends.
Item {
  id: root
  visible: false

  property bool active: false
  property string socketPath: ""                    // "" = calls.sock in the usual runtime folder (CallSocket)
  readonly property bool connected: d.answered      // the listener answers: its first state is here
  readonly property var phones: d.state.phones
  readonly property var calls: d.state.calls
  readonly property string serviceState: d.state.service
  readonly property string computer: d.state.computer              // this computer's Bluetooth name
  readonly property string iphone: d.state.iphone                  // none, paired, connected, ready
  readonly property string iphoneName: d.state.iphoneName
  // The listener is still connecting that iPhone for calls by itself. False once it says that this is over (then, with
  // `iphone` "connected", it didn't work); true for a listener that doesn't say.
  readonly property bool connecting: d.state.connecting
  readonly property string contacts: d.state.contacts
  readonly property int book: d.state.book          // goes up when the contacts or the recent calls changed
  readonly property string folder: connected ? d.folder() : ""       // the socket's, where photos are
  readonly property string sound: d.state.sound
  readonly property bool muted: d.state.muted

  function answer(id, cb) { d.send({ cmd: "answer", call: String(id) }, cb) }
  function hangup(id, cb) { d.send({ cmd: "hangup", call: String(id) }, cb) }
  function swap(phone, cb) { d.send({ cmd: "swap", phone: String(phone) }, cb) }
  function tones(phone, t, cb) { d.send({ cmd: "tones", phone: String(phone), tones: String(t) }, cb) }
  function setMuted(on, cb) { d.send({ cmd: "mute", on: on === true }, cb) }
  function setSound(where, cb) { d.send({ cmd: "sound", where: String(where) }, cb) }
  function dial(phone, number, cb) { d.send({ cmd: "dial", phone: String(phone), number: String(number) }, cb) }
  // Connects the paired iPhone. The listener gives it 30 s, so it has a limit of its own.
  function connectPhone(cb) { d.send({ cmd: "connect" }, cb, 0, connectTimeout) }
  // "The step about Sync Contacts is on screen": the listener asks the iPhone again and again until this ends, the
  // connection does, or its own limit is over: cb(ok, error, reply), and `reply.seconds` is that limit (CallSetup.watchSeconds).
  // Off wants no answer.
  function watchContacts(on, cb) {
    if (on === true) d.send({ cmd: "contacts-watch", on: true }, cb)
    else d.tell({ cmd: "contacts-watch", on: false })
  }
  // The listener asks the popup whether it still works; `seq` is the state it had sent before. The answer to it isn't a
  // command: nothing waits for it, so neither a full list of commands nor a slow listener holds it back.
  signal pinged(int seq)
  function alive(seq) { d.tell({ cmd: "alive", seq: seq }) }
  // The popup doesn't show these calls any more: the listener doesn't start it again for them.
  function hide(ids, cb) { d.send({ cmd: "hide", calls: ids.map(String) }, cb) }
  // Any other command (the lists of the app's Calls page): cb(ok, error, reply), with the listener's whole reply. Half
  // of the places are kept for the commands above, so lists never stand in the way of a call.
  function request(cmd, cb) { d.send(Object.assign({}, cmd), cb, d.maxPending / 2) }

  // For tests: a component with CallSocket's names, and shorter waits.
  property Component transport: null
  property int replyTimeout: 12000                  // the listener itself gives the phone 10 s
  property int connectTimeout: 35000
  property int firstWait: 250
  property int longestWait: 15000

  onActiveChanged: d.sync()
  onSocketPathChanged: if (active) { d.drop(); d.sync() }
  Component.onCompleted: { d.ready = true; d.sync() }
  Component.onDestruction: d.pending = []

  QtObject {
    id: d
    readonly property int maxPending: 16            // what the listener takes from one client
    property bool ready: false
    property var link: null
    property bool answered: false
    property int seq: -1                            // of this connection: a new listener counts from the start again
    readonly property var none: ({ seq: -1, service: "", computer: "", iphone: "none", iphoneName: "", connecting: true, contacts: "", book: 0, sound: "computer", muted: false, phones: [], calls: [] })
    property var state: none
    property int wait: 0
    property int nextId: 1
    property var pending: []                        // [{id, cb, due}], oldest first; never longer than maxPending

    function folder() { return link ? link.path.replace(/\/[^\/]*$/, "") : "" }

    function sync() {
      if (!ready) return
      if (root.active) { wait = root.firstWait; open() }
      else { drop(); state = none }
    }

    function open() {
      retry.stop()
      if (!link) {
        const comp = root.transport || Qt.createComponent("CallSocket.qml")
        link = comp.status === Component.Ready ? comp.createObject(root) : null
        if (!link) { console.warn("calls: no socket:", comp.errorString()); return }
        link.line.connect(read)
        link.closed.connect(closed)
      }
      if (link.wanted) return
      if (root.socketPath !== "") link.path = root.socketPath
      link.wanted = true
    }

    function drop() {
      retry.stop()
      if (link) link.wanted = false
      gone()
    }

    function closed() {
      if (link) link.wanted = false
      gone()
      if (!root.active) return
      retry.interval = wait
      wait = Math.min(root.longestWait, wait * 2)
      retry.restart()
    }

    function gone() {
      answered = false
      seq = -1
      const all = pending
      pending = []
      deadline.stop()
      for (let i = 0; i < all.length; i++) settle(all[i].cb, false, { code: "disconnected", message: "The connection to the calls service ended." })
    }

    function read(line) {
      if (!link || !link.wanted) return
      const o = Calls.parseLine(line)
      if (!o) return
      if (o.event === "state") {
        const s = Calls.parseState(o, state, folder(), { date: Date.now(), now: Clock.now() })
        if (!s || s.seq < seq) return
        seq = s.seq
        state = s
        answered = true
        wait = root.firstWait
      } else if (o.event === "ping") {
        root.pinged(seq)
      } else if (typeof o.id === "number") {
        for (let i = 0; i < pending.length; i++) if (pending[i].id === o.id) {
          const p = pending.splice(i, 1)[0]
          arm()
          const ok = o.ok === true
          settle(p.cb, ok, ok ? null : problem(o.error), o)
          return
        }
      }
    }

    function problem(e) {
      const msg = e ? Calls.clean(e.message, 200) : ""
      return { code: e ? Calls.clean(e.code, 40) || "failed" : "failed", message: msg || "That didn't work. Use your iPhone for this call." }
    }

    function send(cmd, cb, limit, timeout) {
      if (!answered) return settle(cb, false, { code: "disconnected", message: "The calls service isn't answering." })
      if (pending.length >= (limit || maxPending)) return settle(cb, false, { code: "busy", message: "Your iPhone is still busy with the last command." })
      cmd.id = nextId++
      pending.push({ id: cmd.id, cb: cb, due: Clock.now() + (timeout || root.replyTimeout) })
      arm()
      link.send(JSON.stringify(cmd))
    }

    function tell(cmd) {
      if (!answered) return
      cmd.id = nextId++
      link.send(JSON.stringify(cmd))
    }

    function settle(cb, ok, error, reply) {
      if (typeof cb !== "function") return
      try { cb(ok, error, reply || null) } catch (e) { console.warn("calls: a command's callback failed:", e) }
    }

    // One timer for the command that is due first, running only while one waits.
    function arm() {
      if (!pending.length) { deadline.stop(); return }
      deadline.interval = Math.max(1, Math.min.apply(null, pending.map(p => p.due)) - Clock.now())
      deadline.restart()
    }
    function expire() {
      const now = Clock.now(), late = []
      pending = pending.filter(p => p.due > now || (late.push(p), false))
      arm()
      for (let i = 0; i < late.length; i++) settle(late[i].cb, false, { code: "timeout", message: "Your iPhone didn't answer in time." })
    }
  }

  Timer { id: retry; objectName: "retry"; onTriggered: if (root.active) d.open() }
  Timer { id: deadline; objectName: "deadline"; onTriggered: d.expire() }
}
