.pragma library
.import "CallSetup.js" as CallSetup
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

// The second line of a contact, in its two parts: {detail, number}. `number` is the one a click on the row dials, as it
// is shown: a row never dials a number it doesn't show. It is "" when the title already is that number, and when the
// row dials none by itself (no number, or several: its button opens the menu, which shows each one). `detail` is the
// number's label, or how many numbers there are. Found by its digits: that number.
function numberParts(p, query) {
  var found = matchingNumber(p, query)
  var n = found >= 0 ? p.numbers[found] : p.numbers.length === 1 ? p.numbers[0] : null
  if (n) {
    var shown = Calls.formatNumber(n.number)
    return { detail: n.label, number: shown === title(p) ? "" : shown }
  }
  return { detail: p.numbers.length === 0 ? "No number" : p.numbers.length + " numbers", number: "" }
}
// The same as one line: "mobile · +1 415 555 0101".
function numberLine(p, query) {
  var parts = numberParts(p, query)
  return parts.detail !== "" && parts.number !== "" ? parts.detail + " · " + parts.number : parts.detail || parts.number
}

// The second line of a recent call: "Missed call · 5 minutes ago", "3 missed calls · yesterday". ago(time): the words.
function recentLine(r, ago) {
  var what = r.count > 1 ? r.count + " " + KINDS[r.kind].toLowerCase() + "s" : KINDS[r.kind]
  return r.time ? what + " · " + ago(r.time) : what
}
// The number a click on a recent call dials, as it is shown beside that line; "" when the title is that number, or the
// caller hid it.
function recentNumber(r) {
  var shown = r.numbers.length > 0 ? Calls.formatNumber(r.numbers[0].number) : ""
  return shown === title(r) ? "" : shown
}

// A number that can be dialled, but not by one click on a row: its button puts the number into the number field, where
// it is shown whole and has its own Call (pages/CallsPage.qml). That is
//   - a service code, anything with * or # in it: **21*…# (forward my calls), #31#… (hide my number), *#06#. The iPhone
//     would run it;
//   - anything but digits with one + before them, or longer than a phone number is (MAX_PLAIN digits): a row and the
//     menu of numbers show every shorter one whole.
// Typing one by hand works as ever. False for what can't be dialled at all (CallSetup.dialCheck: letters, pauses): the
// click says why.
var MAX_PLAIN = 20                // 15 digits in a number (E.164) and a prefix such as 011 before them
function checkFirst(number) {
  var n = CallSetup.dialCheck(number).number
  return n !== "" && !(/^\+?[0-9]+$/.test(n) && n.replace("+", "").length <= MAX_PLAIN)
}

// One or two letters for a circle without a picture: the first of the first and the last word. "" when the name has none.
function initials(name) {
  var words = Calls.clean(name).split(/[\s\-]+/).filter(function(w) { return /^[^\u0000-\u0040\u005b-\u0060\u007b-\u00bf\u2000-\u2bff]/.test(w) })
  if (words.length === 0) return ""
  var letter = function(w) { return String.fromCodePoint(w.codePointAt(0)) }       // whole, also when it is a surrogate pair
  var first = letter(words[0]), last = words.length > 1 ? letter(words[words.length - 1]) : ""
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
