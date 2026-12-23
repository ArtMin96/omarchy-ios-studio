import QtQuick
import "../lib/Calls.js" as Calls
import "../lib/PhoneBook.js" as PhoneBook

// The iPhone's contacts, recent calls and pictures (docs/calls-protocol.md, "Lists for the Calls page"), over the
// listener's socket (`svc`: app.calls). Only while `active`: everything is forgotten when the page is left, and the
// listener deletes the pictures when the socket closes.
//   book.query = "ann"; book.results.row(0); book.contacts.row(3); book.recents.total; book.photo(id)
Item {
  id: root
  visible: false
  required property var svc
  property bool active: false
  property string query: ""                        // what `results` has; asked for 120 ms after the last change

  readonly property bool ready: active && svc.connected && svc.contacts === "ready"
  readonly property alias contacts: contacts_
  readonly property alias recents: recents_
  readonly property alias results: results_
  readonly property bool searched: results_.fresh && _asked === _clean(query)       // the results match what is typed
  property string _asked: ""

  function refresh() { if (ready) svc.request({ cmd: "book-refresh" }, null) }
  function _clean(q) { return String(q).trim().slice(0, PhoneBook.MAX_QUERY) }
  function _list(cmd, args, done) {
    svc.request(Object.assign({ cmd: cmd }, args), function(ok, e, reply) { done(ok ? reply : null, e) })
  }

  PagedList {
    id: contacts_
    active: root.ready
    read: PhoneBook.contact
    fetch: function(offset, limit, done) { root._list("contacts", { query: "", offset: offset, limit: limit }, done) }
  }
  PagedList {                                      // its own list: the contacts stay where they were scrolled to
    id: results_
    active: root.ready && root._asked !== ""
    read: PhoneBook.contact
    maxPages: 4
    fetch: function(offset, limit, done) { root._list("contacts", { query: root._asked, offset: offset, limit: limit }, done) }
  }
  PagedList {
    id: recents_
    active: root.ready
    read: PhoneBook.recent
    fetch: function(offset, limit, done) { root._list("recents", { list: "all", offset: offset, limit: limit }, done) }
  }

  onReadyChanged: {
    _photos = ({}); _order = []; _wanted = ready ? Object.keys(_shown).slice(-maxPhotos) : []; _photoGen++; photoRevision++
    if (ready) { refresh(); _nextPhoto() }
  }
  // The first letter is looked up at once, an empty field forgets the results at once.
  onQueryChanged: {
    var q = _clean(query)
    if (q === _asked) debounce.stop()
    else if (q === "" || _asked === "") { debounce.stop(); _asked = q }
    else debounce.restart()
  }
  Timer {                                          // only fewer questions while typing: answers to older ones are dropped
    id: debounce
    interval: 120
    onTriggered: { root._asked = root._clean(root.query); results_.reload(true) }
  }
  Connections {
    target: root.svc
    enabled: root.ready
    function onBookChanged() { contacts_.reload(false); recents_.reload(false); results_.reload(false) }
  }

  // ---------------------------------------------------------------- pictures
  // Asked for by the rows that show a contact, one at a time, the newest first. A row says wantPhoto(id) when it shows
  // one and forgetPhoto(id) when it doesn't any more, once each: that is how a picture on screen is known.
  // The listener keeps the files of the 64 contacts asked for last and deletes the others. `_order` is that same list,
  // so no path here is one of a deleted file; a picture a row still shows is asked for again when its file went.
  // More rows than files at once (a window over 3,000 px tall) leave the ones asked for first without a picture.
  readonly property int maxPhotos: 64               // MAX_PICTURES in helper/iosstudio/calls/phonebook.py
  property int photoRevision: 0
  property var _photos: ({})                        // id -> path, "" when there is none
  property var _order: []                           // the ids of _photos, the one asked for longest ago first
  property var _shown: ({})                         // id -> how many rows show it
  property var _wanted: []                          // shown and not asked for yet: at most as many as rows, and maxPhotos
  property bool _photoBusy: false
  property string _photoNow: ""
  property int _photoGen: 0

  function photo(id) { return _photos[id] || "" }
  function wantPhoto(id) {
    if (id === "") return
    _shown[id] = (_shown[id] || 0) + 1
    if (ready && _photos[id] === undefined) _ask(id)
  }
  function forgetPhoto(id) {
    if (!_shown[id]) return
    if (--_shown[id] > 0) return
    delete _shown[id]
    _wanted = _wanted.filter(function(x) { return x !== id })
  }
  function _ask(id) {
    if (_wanted.indexOf(id) >= 0 || (_photoBusy && _photoNow === id)) return
    _wanted.push(id)
    if (_wanted.length > maxPhotos) _wanted.shift()
    _nextPhoto()
  }
  function _nextPhoto() {
    if (_photoBusy || !ready || _wanted.length === 0) return
    var id = _wanted.pop(), gen = _photoGen
    _photoBusy = true
    _photoNow = id
    svc.request({ cmd: "photo", contact: id }, function(ok, e, reply) {
      root._photoBusy = false
      if (gen !== root._photoGen) return root._nextPhoto()
      if (!ok) return root._nextPhoto()             // asked again when its row shows again
      root._photos[id] = Calls.photoPath(reply.path, root.svc.folder)
      root._order.push(id)
      var again = Object.keys(root._shown).length <= root.maxPhotos
      while (root._order.length > root.maxPhotos) {
        const gone = root._order.shift()
        delete root._photos[gone]
        if (again && root._shown[gone]) root._ask(gone)
      }
      root.photoRevision++
      root._nextPhoto()
    })
  }
}
