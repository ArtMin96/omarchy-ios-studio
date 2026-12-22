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
    _photos = ({}); _wanted = []; _photoGen++; photoRevision++
    if (ready) refresh()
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
  // Asked for by the rows on screen, one at a time, the newest first. The listener keeps 64 files, this fewer paths.
  readonly property int maxPhotos: 48
  property int photoRevision: 0
  property var _photos: ({})                        // id -> path, "" when there is none
  property var _wanted: []
  property bool _photoBusy: false
  property string _photoNow: ""
  property int _photoGen: 0

  function photo(id) { return _photos[id] || "" }
  function wantPhoto(id) {
    if (!ready || id === "" || _photos[id] !== undefined || _wanted.indexOf(id) >= 0 || (_photoBusy && _photoNow === id)) return
    _wanted.push(id)
    if (_wanted.length > 24) _wanted.shift()        // rows that went by while scrolling
    _nextPhoto()
  }
  function forgetPhoto(id) { _wanted = _wanted.filter(function(x) { return x !== id }) }
  function _nextPhoto() {
    if (_photoBusy || !ready || _wanted.length === 0) return
    var id = _wanted.pop(), gen = _photoGen
    _photoBusy = true
    _photoNow = id
    svc.request({ cmd: "photo", contact: id }, function(ok, e, reply) {
      root._photoBusy = false
      if (gen !== root._photoGen) return root._nextPhoto()
      if (!ok) return root._nextPhoto()             // asked again when its row shows again
      var ids = Object.keys(root._photos)
      if (ids.length >= root.maxPhotos) delete root._photos[ids[0]]
      root._photos[id] = Calls.photoPath(reply.path, root.svc.folder)
      root.photoRevision++
      root._nextPhoto()
    })
  }
}
