.pragma library

// Phone calls: the wire format of docs/calls-protocol.md and how a call reads on screen. Pure functions, used by
// services/CallService.qml, the popup (calls.qml, components/calls/) and the app.

var MAX_LINE = 16 * 1024        // bytes, each way
var MAX_CALLS = 12              // more calls or phones than this in one state are left out
var MAX_TEXT = 80

// ------------------------------------------------------------ wire

function byteLength(s) {
  var n = 0
  for (var i = 0; i < s.length; i++) {
    var c = s.charCodeAt(i)
    n += c < 0x80 ? 1 : c < 0x800 ? 2 : c >= 0xD800 && c <= 0xDFFF ? 2 : 3    // each half of a surrogate pair: 2
  }
  return n
}

// One line from the listener as an object, or null when it is too long, not JSON or not an object.
function parseLine(line) {
  if (typeof line !== "string" || line.length > MAX_LINE) return null
  if (line.length * 3 > MAX_LINE && byteLength(line) > MAX_LINE) return null
  try {
    var o = JSON.parse(line)
    return o !== null && typeof o === "object" && !Array.isArray(o) ? o : null
  } catch (e) { return null }
}

// Text from the network: one line, no control or bidi characters, at most `max` characters. The listener cleans it
// too; a name that could reorder or break the line must never reach a button's row.
function clean(v, max) {
  if (typeof v !== "string") return ""
  var s = v.slice(0, 1024).replace(/[\u0000-\u001f\u007f-\u009f\u061c\u200b\u200e\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g, "").trim()
  var most = max || MAX_TEXT
  if (s.length <= most) return s                  // nearly every text: as many UTF-16 units are at most as many characters
  // Cut by characters, never through one: a pair of surrogates (an emoji, a rare Chinese character) is one. Counted by
  // hand: Array.from() splits a string into UTF-16 units in Qt's engine.
  var end = 0
  for (var n = 0; n < most && end < s.length; n++) end += s.codePointAt(end) > 0xffff ? 2 : 1
  return s.slice(0, end)
}

var STATES = ["incoming", "waiting", "dialing", "alerting", "active", "held"]

// The path of a contact's photo, or "" for anything but a plain absolute path to a file inside `folder` (the socket's).
function photoPath(path, folder) {
  var dir = typeof folder === "string" ? folder.replace(/\/+$/, "") : ""
  if (typeof path !== "string" || path.length > 512 || dir.charAt(0) !== "/" || path.indexOf(dir + "/") !== 0) return ""
  if (/[\u0000-\u001f\u007f]/.test(path)) return ""
  var parts = path.slice(dir.length + 1).split("/")
  for (var i = 0; i < parts.length; i++) if (parts[i] === "" || parts[i] === "." || parts[i] === "..") return ""
  return path
}
function fileUrl(path) { return path ? "file://" + String(path).split("/").map(encodeURIComponent).join("/") : "" }

// The start of a call on a clock that only goes forward (Clock.now), read once from the listener's Unix time: setting the
// computer's clock doesn't change how long a call has lasted. `clock`: {date, now}, both in ms.
function _began(c, prev, clock) {
  if (typeof c.since !== "number" || !isFinite(c.since) || c.since <= 0) return null
  for (var i = 0; prev && i < prev.length; i++) if (prev[i].id === c.id && prev[i].began === c.since && prev[i].since !== null) return prev[i].since
  return clock ? clock.now / 1000 - Math.max(0, clock.date / 1000 - c.since) : c.since
}

function _call(c, folder, prev, clock) {
  if (!c || typeof c !== "object" || typeof c.id !== "string" || c.id === "" || STATES.indexOf(c.state) < 0) return null
  var withheld = c.withheld === true
  return { id: c.id, phone: typeof c.phone === "string" ? c.phone : "", state: c.state,
           number: withheld ? "" : clean(c.number), withheld: withheld, name: clean(c.name),
           photo: photoPath(c.photo, folder),
           since: _began(c, prev, clock), began: c.since || null }
}

function _phone(p) {
  return p && typeof p === "object" && typeof p.id === "string" && p.id !== "" ? { id: p.id, name: clean(p.name), audio: p.audio === true, switching: p.switching === true } : null
}

// A list of the wire's objects through `read`, keeping the previous object of each one that hasn't changed (and the
// previous list when none has), so bindings on an unchanged call don't run again.
function _list(raw, read, prev) {
  var out = [], old = prev || [], same = true
  for (var i = 0; Array.isArray(raw) && i < raw.length && out.length < MAX_CALLS; i++) {
    var item = read(raw[i])
    if (!item) continue
    for (var j = 0; j < old.length; j++)
      if (old[j].id === item.id && JSON.stringify(old[j]) === JSON.stringify(item)) { item = old[j]; break }
    if (old[out.length] !== item) same = false
    out.push(item)
  }
  return same && old.length === out.length ? old : out
}

// A state line, checked, or null when it isn't one. prev: the state before it ({phones, calls}); folder: the socket's,
// where photos may be.
// A call's `since` is on `clock.now`'s scale, in seconds. `connecting` is false only when the listener says so: one from
// before that field is taken as still at it.
function parseState(o, prev, folder, clock) {
  if (!o || o.event !== "state" || typeof o.seq !== "number" || !isFinite(o.seq)) return null
  var p = prev || {}, phones = _list(o.phones, _phone, p.phones)
  return { seq: o.seq, service: clean(o.service, 40), contacts: clean(o.contacts, 40), book: typeof o.book === "number" ? o.book : 0, sound: o.sound === "iphone" ? "iphone" : "computer",
           muted: o.muted === true, phones: phones,
           computer: clean(o.computer), iphoneName: clean(o.iphoneName),
           iphone: phones.length > 0 ? "ready" : o.iphone === "paired" || o.iphone === "connected" ? o.iphone : "none",
           connecting: o.connecting !== false,
           calls: _list(o.calls, function(c) { return _call(c, folder, p.calls, clock) }, p.calls) }
}

// ------------------------------------------------------------ which call

function _first(calls, states) {
  for (var i = 0; calls && i < calls.length; i++) if (states.indexOf(calls[i].state) >= 0) return calls[i]
  return null
}
function ringing(calls) { return _first(calls, ["incoming", "waiting"]) }
function current(calls) { return _first(calls, ["active"]) || _first(calls, ["dialing", "alerting"]) }
function held(calls) { return _first(calls, ["held"]) }

// What the popup shows: {form: "ringing" | "outgoing" | "active" | "held" | "", main, other, more}. `main` has the
// buttons, `other` is the call under it (or null), `more` counts the calls beyond those two.
function view(calls) {
  var r = ringing(calls), c = current(calls), h = held(calls)
  var main = r || c || h
  if (!main) return { form: "", main: null, other: null, more: 0 }
  var other = main === r ? (c || h) : main === c ? h : null
  for (var i = 0; !other && i < calls.length; i++) if (calls[i] !== main) other = calls[i]
  return { form: main === r ? "ringing" : main === h ? "held" : main.state === "active" ? "active" : "outgoing",
           main: main, other: other, more: calls.length - (other ? 2 : 1) }
}

// Bluetooth's commands mean "the held call" or "the other call", so the listener refuses what would reach another one
// (docs/calls-protocol.md, call-changed). These say it before the click.
function _others(calls, call) {
  return (calls || []).filter(function(c) { return c.phone === call.phone && c.id !== call.id })
}
function canHangup(calls, call) {
  if (!call) return false
  var others = _others(calls, call), rings = ringing(others) !== null, holds = held(others) !== null
  if (call.state === "incoming") return !holds
  if (call.state === "waiting") return true
  return call.state === "held" ? !rings : !(rings && holds)
}
// Swap or resume: only with a held call and nothing ringing. A single active call can't be put on hold.
function canSwap(calls, phone) {
  var own = (calls || []).filter(function(c) { return c.phone === phone })
  return held(own) !== null && ringing(own) === null
}

// ------------------------------------------------------------ words

// A caller who hides the number: the one name for it, in the popup, on the Calls page and in the recent calls.
var HIDDEN = "Hidden number"

// Who it is, as one line: the name, else the number, else HIDDEN / "Unknown caller" (also until the number is here).
function caller(call) {
  if (!call) return ""
  return call.name || formatNumber(call.number) || (call.withheld ? HIDDEN : "Unknown caller")
}

// Who a recent call was with (a row of lib/PhoneBook.js: {name, numbers}), in the words caller() had for it while it
// rang. The iPhone's list has no number for a caller who hid it (docs/calls-protocol.md, `recents`).
function past(recent) {
  return caller({ name: recent.name, number: recent.numbers.length > 0 ? recent.numbers[0].number : "", withheld: true })
}

// The number under the name; "" when the caller line already is the number, or there is none.
function callerDetail(call) { return call && call.name ? formatNumber(call.number) : "" }

var _CC2 = ["20", "27", "30", "31", "32", "33", "34", "36", "39", "40", "41", "43", "44", "45", "46", "47", "48", "49",
            "51", "52", "53", "54", "55", "56", "57", "58", "60", "61", "62", "63", "64", "65", "66", "81", "82", "84",
            "86", "90", "91", "92", "93", "94", "95", "98"]

function _groups(d) {
  if (d.length <= 4) return [d]
  if (d.length === 5) return [d.slice(0, 2), d.slice(2)]
  var out = [], head = d.length % 3
  // 7, 10, 13: a last group of four; 8, 11: a first group of two; else threes
  var end = head === 1 ? d.length - 4 : d.length, i = 0
  if (head === 2) { out.push(d.slice(0, 2)); i = 2 }
  for (; i < end; i += 3) out.push(d.slice(i, i + 3))
  if (head === 1) out.push(d.slice(end))
  return out
}

// "+14155550118" → "+1 415 555 0118". Only plain digits are grouped, with no-break spaces: anything else (a short
// code with * or #, a number the network already spaced) stays as it came.
function formatNumber(number) {
  var s = clean(number)
  var m = /^(\+?)(\d{5,15})$/.exec(s)
  if (!m) return s
  var d = m[2], parts = []
  if (m[1]) {
    var cc = d.charAt(0) === "1" || d.charAt(0) === "7" ? 1 : _CC2.indexOf(d.slice(0, 2)) >= 0 ? 2 : 3
    parts.push("+" + d.slice(0, cc))
    d = d.slice(cc)
  }
  return parts.concat(_groups(d)).join("\u00a0")
}

// Whole seconds from `since` to `nowMs` (Clock.now()), never negative.
function elapsed(since, nowMs) {
  return typeof since === "number" && isFinite(since) ? Math.max(0, Math.floor(nowMs / 1000 - since) || 0) : 0
}

// "0:07", "12:34", "1:02:03"; "" when the call never became active.
function duration(since, nowMs) {
  if (since === null || since === undefined) return ""
  var s = elapsed(since, nowMs), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, ss = s % 60
  return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (ss < 10 ? "0" : "") + ss
}

// Milliseconds (1 to 1000) until duration() changes.
function untilNextSecond(since, nowMs) {
  var into = (nowMs - (since || 0) * 1000) % 1000
  return Math.max(1, Math.ceil(1000 - (into < 0 ? into + 1000 : into)))
}

function stateLabel(call) {
  switch (call ? call.state : "") {
  case "incoming": return "Incoming call"
  case "waiting": return "Second call"
  case "dialing": return "Calling…"
  case "alerting": return "Ringing…"
  case "active": return "On a call"
  case "held": return "On hold"
  default: return ""
  }
}

function phoneOf(phones, id) {
  for (var i = 0; phones && i < phones.length; i++) if (phones[i].id === id) return phones[i]
  return null
}
function phoneName(phones, id) {
  var p = phoneOf(phones, id)
  return p && p.name || "your iPhone"
}

// ------------------------------------------------------------ where the popup is

// A place is the corner of the screen's free area (without the bar) the popup is nearest to, and how far it is from
// there beyond the usual gap: {right, bottom, x, y}, logical pixels. It holds on another resolution or scale, and the
// popup grows away from that corner. An `area` is {w, h}, a `size` the popup's {w, h}, `gap` the distance to the edges.
var HOME = { right: true, bottom: false, x: 0, y: 0 }
var MAX_PLACES = 16

function _between(v, lo, hi) { return Math.max(lo, Math.min(Math.max(lo, hi), v)) }

// The top left corner {x, y} that keeps the whole popup in the area.
function clampBox(x, y, size, area, gap) {
  return { x: _between(x, gap, area.w - gap - size.w), y: _between(y, gap, area.h - gap - size.h) }
}

// The offsets of a place that keep a popup of this size on the screen: less than the place's own on a smaller screen,
// or while the popup is too tall for where it was put.
function offsets(place, size, area, gap) {
  return { x: _between(place.x, 0, area.w - gap * 2 - size.w), y: _between(place.y, 0, area.h - gap * 2 - size.h) }
}

function boxOf(place, size, area, gap) {
  var o = offsets(place, size, area, gap)
  return { x: place.right ? area.w - gap - o.x - size.w : gap + o.x,
           y: place.bottom ? area.h - gap - o.y - size.h : gap + o.y }
}

// The place for a popup dropped at x, y: the nearest corner, and right on an edge when it is closer than `near`.
function placeAt(x, y, size, area, gap, near) {
  var b = clampBox(x, y, size, area, gap)
  var right = b.x + size.w / 2 >= area.w / 2, bottom = b.y + size.h / 2 > area.h / 2
  var dx = Math.round(right ? area.w - gap - size.w - b.x : b.x - gap)
  var dy = Math.round(bottom ? area.h - gap - size.h - b.y : b.y - gap)
  return { right: right, bottom: bottom, x: dx < near ? 0 : Math.max(0, dx), y: dy < near ? 0 : Math.max(0, dy) }
}

function _place(p) {
  if (!p || typeof p !== "object" || typeof p.right !== "boolean" || typeof p.bottom !== "boolean") return null
  if (typeof p.x !== "number" || typeof p.y !== "number" || !(p.x >= 0 && p.x < 1e5) || !(p.y >= 0 && p.y < 1e5)) return null
  return { right: p.right, bottom: p.bottom, x: Math.round(p.x), y: Math.round(p.y) }
}

// The saved places by monitor name. A missing or damaged file, or entry, counts as not there.
function readPlaces(text) {
  var out = {}, n = 0, o = null
  try { o = JSON.parse(String(text || "").slice(0, MAX_LINE)) } catch (e) { return out }
  var all = o && typeof o === "object" && o.places && typeof o.places === "object" ? o.places : {}
  for (var name in all) {
    var p = _place(all[name])
    if (p && n < MAX_PLACES && name.length <= 64) { out[name] = p; n++ }
  }
  return out
}

// The file's text with this monitor's place changed (the newest last; the oldest go beyond MAX_PLACES).
function writePlaces(places, name, place) {
  var out = {}, names = Object.keys(places || {}).filter(function(n) { return n !== name })
  names.slice(-(MAX_PLACES - 1)).forEach(function(n) { out[n] = places[n] })
  if (name) out[name] = place
  return JSON.stringify({ version: 1, places: out }) + "\n"
}
