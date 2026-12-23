import QtQuick
import QtQuick.Controls
import qs.Commons
import "../common"
import "../../lib/PhoneBook.js" as PhoneBook

// A long list of people from a PagedList, with one selected row. It knows nothing about what its button does.
//   PeopleList { source: book.contacts; photos: book; action: "Call"; actionGlyph: …
//                describe: function(p) { return { title: …, detail: …, number: …, level: "" } }
//                onActed: function(person, row, key) { … } }
// What describe() says of a person is all the row shows: `number` is the one the button acts on. A person whose button
// does something else than the list's says so there too: {action, actionGlyph, tip}, the button's word, glyph and tooltip.
// Every action is for the person it was meant for, however the list changes meanwhile (a call ended, the contacts were
// read again): the selection follows its person, a click counts only for the person the pointer came to, and a new
// state of the list waits while the pointer is on it.
// Rows are reused, and only the pages around the visible ones are loaded: a row that isn't here yet shows a faint shape.
ListView {
  id: root
  required property var source
  property var photos: null                  // {photo(id), wantPhoto(id), forgetPhoto(id), photoRevision}
  property var describe: function(p) { return { title: p.name, detail: "", number: "", level: "" } }
  property string action: ""
  property string actionGlyph: ""
  property string busyId: ""                 // PhoneBook.key of the person whose button is at work
  property bool selectFirst: false           // new rows (search results) come with the first one selected
  property bool shown: visible               // false while hidden: nothing is asked for
  property bool busyWith: false              // something of the list is open (a menu): it doesn't change meanwhile
  property bool disabled: false              // every row's button, with the reason in `tooltip`
  property string tooltip: ""
  property bool still: false                 // the list came under a pointer that hasn't moved since: no row takes a click
  readonly property int rowHeight: Style.space(52)
  property int picked: -1                    // the selected row; not currentIndex, which a ListView moves to 0 by itself
  readonly property var selected: { source.revision; return picked >= 0 ? source.row(picked) : null }

  signal acted(var person, Item row, bool key)         // key: by act(), not by a click

  function step(by) { select(picked < 0 ? (by > 0 ? 0 : -1) : Math.max(0, picked + by)) }
  function select(i) {
    if (count === 0 || i < 0) { picked = -1; return }
    picked = Math.min(count - 1, i)
    positionViewAtIndex(picked, ListView.Contain)
    _aim(true)
  }
  function act() {
    if (picked < 0) return
    positionViewAtIndex(picked, ListView.Contain)
    forceLayout()                             // its row may not be there yet: scrolled away, or just loaded
    var row = itemAtIndex(picked)
    if (selected && row && row.action !== "") acted(selected, row, true)
  }

  function look() {
    if (!source || !shown || height <= 0) return       // also while it is being made: the source comes last
    var first = Math.max(0, Math.floor((contentY - originY) / rowHeight))
    source.show(first, Math.max(first, Math.ceil((contentY - originY + height) / rowHeight) - 1))
  }
  onContentYChanged: { look(); _aim(moving) }
  onHeightChanged: look()
  onShownChanged: { _fit(); look() }
  onCountChanged: look()

  // Who a row is, by what its button uses. Not the id: that one changes when the contacts are read again.
  function who(i) { var p = i >= 0 ? source.row(i) : null; return p ? JSON.stringify([p.name, p.numbers]) : "" }

  // The selection stays with its person. One who isn't in the loaded rows any more deselects it.
  property string _who: ""
  onPickedChanged: _who = who(picked)
  function _follow() {
    var now = who(picked)
    if (now === "" || now === _who) return
    if (_who === "") { _who = now; return }
    var was = _who, to = -1
    for (var d = 1; d < source.pageSize && to < 0; d++) to = who(picked + d) === was ? picked + d : who(picked - d) === was ? picked - d : -1
    picked = to
  }

  // Who the pointer came to. Another person who got under it by a change of the list isn't who the user aims at: that
  // row takes no click until the pointer has been on another row, or off the list.
  property int _aimRow: -1
  property string _aimWho: ""
  property point _aimAt: Qt.point(-1, -1)
  function _aim(anew) {
    var at = pointer.point.scenePosition
    var i = pointer.hovered ? Math.floor((contentItem.mapFromItem(null, at.x, at.y).y - originY) / rowHeight) : -1
    if (i === _aimRow && _aimWho !== "" && anew !== true) return
    if (anew === true || i < 0 || _aimWho === "") _aimWho = who(i)
    _aimRow = i
  }
  HoverHandler {
    id: pointer
    onHoveredChanged: { root._aim(true); root._aimAt = point.scenePosition; waited.over = false }
    onPointChanged: {
      var at = point.scenePosition
      if (at.x === root._aimAt.x && at.y === root._aimAt.y) return          // the list moved, not the pointer
      root._aimAt = at
      if (Math.floor((root.contentItem.mapFromItem(null, at.x, at.y).y - root.originY) / root.rowHeight) !== root._aimRow) root._aim(true)
    }
  }
  // Rows don't change while the pointer is on them. After five seconds they do, so that a list under a forgotten pointer
  // isn't an old one; what makes a click right then is _aim(), not this time.
  property int patience: 5000
  Binding { target: root.source; property: "hold"; value: root.shown && (root.busyWith || (pointer.hovered && !waited.over)); restoreMode: Binding.RestoreNone }
  Timer { id: waited; property bool over: false; interval: root.patience; running: root.source.late && pointer.hovered && !over; onTriggered: over = true }

  Component.onDestruction: if (source) source.hold = false

  Connections {
    target: root.source
    function onTotalChanged() { root._fit() }
    function onRevisionChanged() { root._follow(); root._aim(false) }
    function onReplaced() {
      root.picked = root.selectFirst && root.count > 0 ? 0 : -1
      root._who = root.who(root.picked)
      root.positionViewAtBeginning()
      root._aim(true)                        // the answer to what the user just typed or opened
    }
  }

  // As many rows as the source has, in a model that grows and shrinks at its end. A number as the model would be a
  // new model whenever it changes: every row built again, and the view back at the top, for one contact more. The rows
  // carry nothing: a row reads its person with source.row(index).
  ListModel { id: rows }
  property bool _cutting: false
  property bool _seen: false                 // rows are built from when the list is first shown: a tab nobody opened has none
  function _fit() {
    if (shown) _seen = true
    var want = source && _seen ? Math.max(0, source.total) : 0, have = rows.count
    if (want === have) return
    if (want > have) {
      const more = []
      for (let i = have; i < want; i++) more.push({})
      rows.append(more)
      return
    }
    // The rows the view has built, and the one it may be building right now for the room it keeps ready past them
    // (cacheBuffer), all come before `edge`. A cut beyond them is only a shorter list.
    var top = contentY - originY, past = top > Math.max(0, want * rowHeight - height)
    var edge = Math.floor((top + height + cacheBuffer) / rowHeight) + 1
    if (want >= edge) { rows.remove(want, have - want); return }
    // A cut into them: the rows before it stay. The view lets go of the model for the cut when none of its rows stays,
    // or while it is still building one (the room it keeps ready isn't full): it would keep the number of that row,
    // which the model no longer has, and Qt warns when it cancels it later. It starts on the short list afresh then,
    // with the rows it has put aside. A view that was beyond the new end ends there.
    _cutting = want <= Math.floor(top / rowHeight) || itemAtIndex(Math.min(have, edge) - 1) === null
    rows.remove(want, have - want)
    _cutting = false
    if (past) positionViewAtEnd()
  }
  onSourceChanged: { _fit(); look() }
  Component.onCompleted: _fit()

  model: _cutting ? null : rows
  clip: true
  reuseItems: true
  cacheBuffer: rowHeight * 4
  boundsBehavior: Flickable.StopAtBounds
  highlightFollowsCurrentItem: false
  ScrollBar.vertical: ScrollBar { policy: root.contentHeight > root.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

  delegate: PersonRow {
    id: row
    required property int index
    readonly property var person: { root.source.revision; return root.source.row(index) }
    readonly property string who: { root.source.revision; return root.who(index) }
    readonly property var words: person ? root.describe(person) : null
    readonly property string photoId: person && person.photo && root.photos ? person.id : ""
    width: root.width
    height: root.rowHeight
    title: words ? words.title : ""
    detail: words ? words.detail : ""
    detailLevel: words ? words.level : ""
    number: words && words.number || ""
    name: person ? person.name : ""
    picture: { if (root.photos) root.photos.photoRevision; return photoId !== "" ? root.photos.photo(photoId) : "" }
    action: person && person.numbers.length > 0 ? words.action || root.action : ""
    actionGlyph: words && words.action ? words.actionGlyph || "" : root.actionGlyph
    busy: person !== null && root.busyId !== "" && root.busyId === PhoneBook.key(person)
    current: root.picked === index && person !== null
    target: person === null || root.still || (index === root._aimRow && who !== root._aimWho) ? null : who
    hot: index === root._aimRow && target !== null
    disabled: root.disabled
    tooltip: root.tooltip !== "" ? root.tooltip : words && words.tip || ""
    onClicked: root.picked = index
    onActed: { root.picked = index; root.acted(person, row, false) }

    // Whose picture this row shows, said once when it starts and once when it ends: the pictures of rows on screen stay
    // (PhoneBook). A row that is put aside, or in a list nobody sees, shows none.
    property bool aside: false
    readonly property string showing: aside || !root.shown ? "" : photoId
    property string _told: ""
    function _tell() {
      if (showing === _told) return
      var was = _told
      _told = showing
      if (was !== "" && root.photos) root.photos.forgetPhoto(was)
      if (_told !== "") root.photos.wantPhoto(_told)
    }
    onShowingChanged: _tell()
    Component.onCompleted: _tell()
    Component.onDestruction: if (_told !== "" && root.photos) root.photos.forgetPhoto(_told)
    ListView.onPooled: aside = true
    ListView.onReused: aside = false

    Rectangle {
      visible: row.person === null
      x: Theme.rowPadX + Style.space(36) + Theme.gapLg
      anchors.verticalCenter: parent.verticalCenter
      width: Style.space(140)
      height: Style.font.body
      radius: height / 2
      color: Theme.surfaceRaised
    }
  }
}
