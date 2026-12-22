import QtQuick
import "../lib/PhoneBook.js" as PhoneBook

// A long list that stays in the listener: only the pages around what is on screen are here, so 10,000 rows cost as
// little as 100. The view shows `total` rows, reads each with row(i) (null while it isn't here yet) and calls
// show(first, last) when it moves. One request at a time, always for what is on screen now: a question that changed
// meanwhile is asked when the answer to the old one is here, so they never pile up.
//   PagedList { active: …; fetch: function(offset, limit, done) { … done(reply or null) }; read: PhoneBook.contact }
QtObject {
  id: root
  property bool active: false              // false forgets everything
  property var fetch: null                 // done({total, items}) or done(null, error)
  property var read: function(item) { return item }       // checks one item; null leaves a row that says nothing
  property int pageSize: 50
  property int maxPages: 12
  property bool hold: false                // the rows stay as they are: a reload(false) waits, and `late` says so

  readonly property alias total: d.total            // -1: not loaded yet
  readonly property alias revision: d.revision      // goes up when rows changed: read it in a binding before row(i)
  readonly property alias error: d.error
  readonly property bool loaded: d.total >= 0
  readonly property alias fresh: d.fresh            // the rows are the ones last asked for, not older ones
  readonly property alias late: d.late              // newer rows wait for `hold` to end

  signal replaced()                                 // the rows are other ones now (a new search): go to the top

  function row(i) {
    var p = d.pages[Math.floor(i / pageSize)]
    return p && p[i % pageSize] || null
  }
  function show(first, last) { d.first = first; d.last = last; d.next() }
  // Ask again. top: for other rows; else the same place, after a change.
  function reload(top) {
    if (!active) return
    if (hold && top !== true && d.fresh) { d.late = true; return }
    d.gen++
    d.late = false
    d.fresh = false
    d.top = d.top || top === true
    if (d.top) { d.first = 0; d.last = 0 }
    d.next()
  }

  onHoldChanged: if (!hold && d.late) reload(false)
  onActiveChanged: { d.clear(); if (active) reload(true) }

  readonly property QtObject _d: QtObject {
    id: d
    property var pages: ({})
    property int total: -1
    property int revision: 0
    property var error: null
    property bool fresh: false
    property bool top: false
    property bool late: false
    property bool busy: false
    property int gen: 0
    property int first: 0
    property int last: 0

    function clear() {
      gen++
      pages = ({}); total = -1; error = null; fresh = false; top = false; late = false; first = 0; last = 0
      revision++
    }
    function next() {
      if (busy || !root.active || typeof root.fetch !== "function") return
      var size = root.pageSize
      var p = fresh ? PhoneBook.wantedPage(first, last, total, size, function(i) { return !!d.pages[i] }) : Math.floor(first / size)
      if (p < 0) return
      if (late) { gen++; late = false; fresh = false }     // scrolled on: old and new pages don't go together
      load(p, [])
    }
    // An answer can be shorter than asked for: go on behind it until the page is full.
    function load(p, rows) {
      var size = root.pageSize, mine = gen
      busy = true
      root.fetch(p * size + rows.length, size - rows.length, function(reply, e) {
        d.busy = false
        if (mine !== d.gen) return d.next()
        if (!reply) { d.error = e || { message: "" }; return }        // the next show() or reload() tries again
        var got = Array.isArray(reply.items) ? reply.items.slice(0, size - rows.length) : []
        rows = rows.concat(got.map(root.read))
        var total = typeof reply.total === "number" ? Math.max(0, Math.min(100000, Math.floor(reply.total))) : 0
        if (got.length > 0 && rows.length < size && p * size + rows.length < total) return d.load(p, rows)
        d.keep(p, rows, total)
      })
    }
    function keep(p, rows, total) {
      var wasTop = !fresh && top
      if (!fresh) pages = ({})
      fresh = true
      top = false
      error = null
      pages[p] = rows
      var far = PhoneBook.farPages(Object.keys(pages).map(Number), Math.floor(first / root.pageSize), root.maxPages)
      for (var i = 0; i < far.length; i++) delete pages[far[i]]
      if (p * root.pageSize >= total && p > 0) { first = Math.max(0, total - 1); last = first }     // it got shorter
      d.total = total
      revision++
      if (wasTop) root.replaced()
      next()
    }
  }
}
