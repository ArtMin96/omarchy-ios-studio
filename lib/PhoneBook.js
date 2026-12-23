.pragma library
.import "Calls.js" as Calls

// The iPhone's contacts and recent calls as the app shows them. The texts come from the phone and are untrusted:
// checked and cleaned here, shown as plain text. Pure, tested in tests/qml/tst_phone_book.qml.

var MAX_QUERY = 64
var MAX_NUMBERS = 5
var KINDS = { missed: "Missed call", incoming: "Incoming call", outgoing: "Outgoing call" }

function _id(v) { return typeof v === "string" && v.length <= 200 ? v : "" }

// A contact of the `contacts` answer: {id, name, photo, numbers: [{label, number}]}, or null when it isn't one.
function contact(o) {
  if (!o || typeof o !== "object" || _id(o.id) === "") return null
  var numbers = []
  for (var i = 0; Array.isArray(o.numbers) && i < o.numbers.length && numbers.length < MAX_NUMBERS; i++) {
    var n = o.numbers[i], number = n && typeof n === "object" ? Calls.clean(n.number) : ""
    if (number !== "") numbers.push({ label: Calls.clean(n.label, 40), number: number })
  }
  return { id: o.id, name: Calls.clean(o.name), photo: o.photo === true, numbers: numbers }
}

// An item of the `recents` answer: {id, name, photo, kind, time, count, numbers}, or null.
function recent(o) {
  if (!o || typeof o !== "object" || !KINDS.hasOwnProperty(o.kind)) return null
  var number = Calls.clean(o.number)
  return { id: _id(o.id), name: Calls.clean(o.name), photo: o.photo === true && _id(o.id) !== "", kind: o.kind,
           time: typeof o.time === "number" && isFinite(o.time) && o.time > 0 ? o.time : null,
           count: typeof o.count === "number" && o.count > 1 ? Math.min(999, Math.floor(o.count)) : 1,
           numbers: number !== "" ? [{ label: "", number: number }] : [] }
}

// Who it is: the name, else the number. The listener sends no contact without a number; a row that has neither reads
// as it does in the recent calls (Calls.past), so the app has one wording for it.
function title(p) { return Calls.past(p) }

// What tells one person from another while the lists stay the same; a caller who isn't a contact has only a number.
function key(p) { return p.id || (p.numbers.length > 0 ? p.numbers[0].number : "?") }

// Which of a contact's numbers has the typed digits (three or more, like the listener's search): its index, or -1.
function matchingNumber(p, query) {
  var digits = String(query || "").replace(/[^0-9]/g, "")
  if (digits.length < 3) return -1
  for (var i = 0; i < p.numbers.length; i++) if (p.numbers[i].number.replace(/[^0-9]/g, "").indexOf(digits) >= 0) return i
  return -1
}

// The second line of a contact: the label of the number, or how many there are. Found by its digits: that number.
function numberLine(p, query) {
  var found = matchingNumber(p, query)
  if (found >= 0) {
    var n = p.numbers[found]
    return (n.label ? n.label + " · " : "") + Calls.formatNumber(n.number)
  }
  if (p.numbers.length === 0) return "No number"
  if (p.numbers.length > 1) return p.numbers.length + " numbers"
  return p.numbers[0].label || (p.name ? "phone" : "")
}

// The second line of a recent call: "Missed call · 5 minutes ago", "3 missed calls · yesterday". ago(time): the words.
function recentLine(r, ago) {
  var what = r.count > 1 ? r.count + " " + KINDS[r.kind].toLowerCase() + "s" : KINDS[r.kind]
  return r.time ? what + " · " + ago(r.time) : what
}

// One or two letters for a circle without a picture: the first of the first and the last word. "" when the name has none.
function initials(name) {
  var words = Calls.clean(name).split(/[\s\-]+/).filter(function(w) { return /^[^\u0000-\u0040\u005b-\u0060\u007b-\u00bf\u2000-\u2bff]/.test(w) })
  if (words.length === 0) return ""
  var first = Array.from(words[0])[0], last = words.length > 1 ? Array.from(words[words.length - 1])[0] : ""
  return (first + last).toUpperCase()
}

// ------------------------------------------------------------ pages of a long list

// The page to ask for next so that rows first..last are there, or -1: the visible ones, then the one after them.
//   has(page) -> bool
function wantedPage(first, last, total, size, has) {
  if (total === 0) return -1
  var end = total < 0 ? 0 : Math.floor((total - 1) / size)
  var a = Math.max(0, Math.min(end, Math.floor(first / size))), b = Math.max(a, Math.min(end, Math.floor(last / size)))
  for (var p = a; p <= b; p++) if (!has(p)) return p
  return b < end && !has(b + 1) ? b + 1 : -1
}

// The pages to forget so that at most `max` stay: the ones farthest from `page`.
function farPages(pages, page, max) {
  if (pages.length <= max) return []
  return pages.slice().sort(function(x, y) { return Math.abs(y - page) - Math.abs(x - page) }).slice(0, pages.length - max)
}
