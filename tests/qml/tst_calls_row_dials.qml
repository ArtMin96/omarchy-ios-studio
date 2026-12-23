import QtQuick
import QtTest
import "../../lib/CallSetup.js" as CallSetup
import "../../lib/Calls.js" as Calls
import "../../lib/PhoneBook.js" as Book

// A row of the Calls page shows the number its button dials, and a number that isn't plain digits is never dialled by a
// row (lib/PhoneBook.js). The contacts come from the iPhone, where a shared card or a synced address book can put
// anything under a name the user trusts. Run by tests/qml/test_qml_core.py.
TestCase {
  name: "CallsRowDials"

  readonly property string forward: "**21*+19005550199#"          // "forward all my calls to …", as a contact's number
  function contact(name, numbers) { return Book.contact({ id: "p1", name: name, numbers: numbers.map(n => ({ label: n[0], number: n[1] })) }) }
  function recent(name, number) { return Book.recent({ id: "p1", name: name, number: number, kind: "missed", time: 1000, count: 1 }) }

  // ---------------------------------------------------------------- what a row shows
  function test_one_number_is_shown_data() {
    return [{ tag: "with a label", numbers: [["mobile", "+14155550101"]], detail: "mobile", number: "+1\u00a0415\u00a0555\u00a00101" },
            { tag: "without a label", numbers: [["", "+14155550101"]], detail: "", number: "+1\u00a0415\u00a0555\u00a00101" },
            { tag: "a service code", numbers: [["mobile", forward]], detail: "mobile", number: forward },
            { tag: "a long one", numbers: [["", "+" + "1234567890".repeat(4).slice(1)]], detail: "", number: "+" + "1234567890".repeat(4).slice(1) }]      // never cut here: the row gives it the room
  }
  function test_one_number_is_shown(d) {
    const parts = Book.numberParts(contact("Test Person", d.numbers), "")
    compare(parts.detail, d.detail)
    compare(parts.number, d.number)
    compare(Book.numberLine(contact("Test Person", d.numbers), ""), d.detail ? d.detail + " · " + d.number : d.number)
  }
  // The title already is the number: it isn't said twice.
  function test_a_number_that_is_the_title() {
    const c = contact("", [["mobile", "+14155550101"]])
    compare(Book.title(c), "+1\u00a0415\u00a0555\u00a00101")
    compare(Book.numberParts(c, "").number, "")
    compare(Book.numberParts(c, "").detail, "mobile")
    compare(Book.recentNumber(recent("", "+14155550101")), "")
    compare(Book.recentNumber(recent("", forward)), "")
    compare(Book.title(recent("", forward)), forward)
  }
  // Several numbers: the row's button opens the menu, which shows each one. Found by its digits: that one.
  function test_several_numbers() {
    const c = contact("Test Person", [["mobile", "+14155550101"], ["work", "+14155550102"]])
    compare(Book.numberParts(c, "").detail, "2 numbers")
    compare(Book.numberParts(c, "").number, "")
    compare(Book.numberParts(c, "0102").detail, "work")
    compare(Book.numberParts(c, "0102").number, "+1\u00a0415\u00a0555\u00a00102")
    compare(Book.numberParts(contact("Test Person", []), "").detail, "No number")
  }
  function test_a_recent_call_shows_its_number() {
    compare(Book.recentNumber(recent("Test Person", "+14155550101")), "+1\u00a0415\u00a0555\u00a00101")
    compare(Book.recentNumber(recent("Test Person", forward)), forward)
    compare(Book.recentNumber(Book.recent({ kind: "incoming" })), "")           // a caller who hid the number
  }

  // ---------------------------------------------------------------- what a row dials by itself
  function test_only_plain_numbers_are_dialled_by_a_row_data() {
    return [{ tag: "international", number: "+14155550101", first: false }, { tag: "local", number: "4155550101", first: false },
            { tag: "short", number: "112", first: false }, { tag: "spaced", number: "+1 (415) 555-0101", first: false },
            { tag: "forward all calls", number: forward, first: true }, { tag: "hide my number", number: "#31#14155550123", first: true },
            { tag: "erase forwarding", number: "##002#", first: true }, { tag: "the phone's serial", number: "*#06#", first: true },
            { tag: "a star in it", number: "415*7", first: true }, { tag: "a plus in the middle", number: "0+1", first: true },
            { tag: "two plus signs", number: "++14155550101", first: true },
            { tag: "as long as a number gets", number: "+" + "1".repeat(20), first: false }, { tag: "with a prefix", number: "011" + "4".repeat(15), first: false },
            { tag: "longer than a number is", number: "+" + "1".repeat(21), first: true }, { tag: "the longest that is dialled", number: "1".repeat(40), first: true },
            // Not a number the listener takes at all: nothing to check, the click says why (CallsPage.call).
            { tag: "letters", number: "0800-EXAMPLE", first: false }, { tag: "nothing", number: "", first: false }]
  }
  function test_only_plain_numbers_are_dialled_by_a_row(d) {
    compare(Book.checkFirst(d.number), d.first)
  }

  // Pauses and waits (a conference line's "number, then the PIN") are refused wherever a number is dialled: the iPhone
  // would send the digits after them as tones to whoever answers.
  function test_pauses_are_never_dialled_data() {
    return [{ tag: "comma", number: "+14155550101,123" }, { tag: "two commas and a code", number: "+14155550101,,123456#" },
            { tag: "semicolon", number: "+14155550101;123" }, { tag: "p", number: "+14155550101p123" }, { tag: "w", number: "+14155550101w123" },
            { tag: "P", number: "+14155550101P123" }, { tag: "W", number: "+14155550101W123" }]
  }
  function test_pauses_are_never_dialled(d) {
    const n = CallSetup.dialCheck(d.number)
    compare(n.number, "")
    compare(n.problem, "A number can only have digits, +, * and #.")
    compare(Book.checkFirst(d.number), false)                            // so a row doesn't offer to check it either
  }

  // ---------------------------------------------------------------- cutting a text (Calls.clean)
  function test_clean_cuts_by_characters() {
    compare(Calls.clean("x".repeat(80)), "x".repeat(80))
    compare(Calls.clean("x".repeat(81)), "x".repeat(80))
    compare(Calls.clean("x".repeat(5000)).length, 80)
    compare(Calls.clean("ab", 1), "a")
    const pair = "\ud83d\ude00"                                    // one character, two UTF-16 units
    compare(Calls.clean(pair.repeat(80)), pair.repeat(80))        // 160 units, 80 characters: whole
    compare(Calls.clean(pair.repeat(81)), pair.repeat(80))        // never half a character
    compare(Calls.clean("a" + pair.repeat(40), 40), "a" + pair.repeat(39))
    compare(Calls.clean("  a\u202eb\n "), "ab")
    compare(Calls.clean(5), "")
  }
  // Nor is the first letter of a name half a character.
  function test_initials_are_whole_characters() {
    const rare = "\ud840\udc0b"                                   // a Chinese character beyond the first 65,536
    compare(Book.initials(rare + "\u5b50 Test"), rare + "T")
    compare(Book.initials("Test " + rare), "T" + rare)
    compare(Book.initials("Test Person"), "TP")
  }
}
