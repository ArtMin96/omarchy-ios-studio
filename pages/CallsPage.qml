import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import qs.Commons
import "../components/callspage"
import "../components/common"
import "../components/people"
import "../lib/CallSetup.js" as CallSetup
import "../lib/Calls.js" as Calls
import "../lib/Model.js" as Model
import "../lib/PhoneBook.js" as PhoneBook

// Calls: one field for a name or a number, then the recent calls or the contacts. Dialling happens only here, on a
// click on a Call button or Enter: no link, IPC call or clipboard reaches it. The calls that are going on are beside the
// title, where they move nothing else.
// Every row shows the number its button dials, and only an ordinary number is dialled by a row at all: see "a number
// that isn't an ordinary one" below.
// Until everything is there, the guided setup (CallGuide) stands in place of what needs it: the field works from step 3 on.
PageFrame {
  id: page
  required property var app
  readonly property var setup: app.callSetup
  readonly property var svc: app.calls
  readonly property var book: app.phoneBook

  readonly property bool onScreen: app.page === "calls" && Window.visibility !== Window.Hidden && Window.visibility !== Window.Minimized
  Binding { target: page.setup; property: "pageShown"; value: page.onScreen }

  title: "Calls"
  subtitle: strip.two && _colWidth < Style.space(800) ? "\u00a0"          // two calls take its line; it keeps its height
          : svc.phones.length > 1 && svc.phones[0].name ? "Call with " + CallSetup.phoneName(svc.phones[0]) + "." : "Call with your iPhone from this computer."
  scrollable: false

  property string tab: "recents"
  readonly property string text: search.text.trim()
  readonly property string number: CallSetup.dialCheck(text).number
  readonly property bool searching: text !== ""
  readonly property var list: searching ? resultList : tab === "contacts" ? contactList : recentList
  property bool numberPicked: false             // the typed number's row is the selected one
  property string dialling: ""                  // who is being called: PhoneBook.key(person), or "number"

  // What stands in the way of calling at all, else of the lists. Until `calls status` has answered once nothing is known:
  // the page then shows neither the field nor a list, and claims nothing. Unless the listener has said meanwhile that
  // everything is there (setup.proven, a few milliseconds after the page opens): then the page is there too.
  readonly property bool checking: !setup.info && !setup.error && !setup.proven
  readonly property bool unknown: !!setup.error && !setup.info && !setup.proven
  readonly property var guide: setup.guide
  readonly property bool closed: checking || unknown || (!!guide && guide.step < 3)
  readonly property bool guided: !!guide && guide.step >= 3                  // no lists yet, but numbers can be called
  readonly property bool failed: !closed && !guided && !setup.aside && !!list.source.error && !list.source.loaded && !loading
  readonly property bool lists: !closed && !guided && !setup.aside && !failed
  readonly property bool loading: svc.contacts === "loading"
  // Nothing to show yet. Normally that takes a few milliseconds, so it says so only after half a second.
  readonly property bool waiting: onScreen && (checking || (lists && !searching && !list.source.loaded))
  property bool slow: false
  property int slowAfter: 500
  onWaitingChanged: slow = false
  Timer { interval: page.slowAfter; running: page.waiting; onTriggered: page.slow = true }
  // The field wasn't there when the page was opened: it takes the keys when it comes.
  onCheckingChanged: if (!checking) Qt.callLater(focusSearch)

  // The last word of the setup, "77 contacts … are here": long enough to read, or until the user goes on.
  readonly property bool arriving: onScreen && !!guide && guide.step === 4
  readonly property bool arrived: arriving && book.contacts.total >= 0 && book.recents.total >= 0
  // A list that can't be loaded says so itself, below. Ending the step changes what `lost` is made of, so it is ended
  // when `lost` has settled, not from inside its own change.
  readonly property bool lost: arriving && (!!book.contacts.error || !!book.recents.error)
  onLostChanged: if (lost) Qt.callLater(_giveUp)
  function _giveUp() { if (lost) setup.finish() }
  onArrivedChanged: if (arrived) enjoy.restart(); else enjoy.stop()
  property int readTime: 2500
  Timer { id: enjoy; interval: page.readTime; onTriggered: page.setup.finish() }

  // ------------------------------------------------------------ calling
  // A page that isn't shown calls nobody. PageSlot already keeps the keys from it; this holds if anything else reaches it.
  function call(number, who) {
    var n = CallSetup.dialCheck(number)
    if (dialling !== "" || !usable) return
    if (n.number === "") { if (n.problem !== "") app.toast(n.problem, "error"); return }
    if (blocked !== "") { app.toast(blocked + ".", "info"); return }
    if (!setup.ready) { app.toast("Your iPhone isn't connected yet. Try again in a moment.", "info"); return }
    dialling = who
    svc.dial(svc.phones[0].id, n.number, function(ok, e) {
      page.dialling = ""
      if (!ok) { page.app.toastError(e); return }
      // Nothing moves: a second click would land on another row. What was typed goes with the page, or the next key.
      page.called = true
      page.numberPicked = false
      page.list.select(-1)
      if (search.editing) search.focusField()
    })
  }
  property bool called: false                   // what is typed was for that call
  onOnScreenChanged: if (!onScreen && called) { called = false; search.clear() }
  // The iPhone takes one new call at a time, and at most two in all.
  readonly property string blocked: {
    var states = svc.calls.map(function(c) { return c.state })
    var has = function(s) { return states.indexOf(s) >= 0 }
    return has("incoming") || has("waiting") ? "Answer or decline the call first"
         : has("dialing") || has("alerting") ? "Your iPhone is already calling someone"
         : has("active") && has("held") ? "End one of the two calls first" : ""
  }
  // A menu that was open when a call came isn't for now any more.
  onBlockedChanged: if (blocked !== "") numbers.close()
  // Popups are in the window's overlay, so they don't go with the page by themselves.
  readonly property bool usable: onScreen && !closed
  onUsableChanged: if (!usable) { pad.close(); numbers.close() }
  Shortcut { sequence: "Esc"; enabled: pad.opened; onActivated: pad.close() }
  function callPerson(person, row, key) {
    if (!usable) return
    if (person.numbers.length > 1) numbers.openAt(row, person, searching ? PhoneBook.matchingNumber(person, text) : 0, key)
    else if (person.numbers.length === 1) callShown(person.numbers[0].number, PhoneBook.key(person), key ? null : pointer.point.scenePosition)
  }

  // ------------------------------------------------------------ a number that isn't an ordinary one
  // The contacts and recent calls are the iPhone's: a shared card or a synced address book can put a service code under
  // a name the user trusts (**21*…# forwards every call). So a row, the menu of numbers and a search result dial only
  // what PhoneBook.checkFirst lets through. Anything else goes into the number field: there the row "Call …" shows it
  // whole, and only the user's next, own click or Enter calls it. The button of such a row says so ("Check first").
  // `at`: where the pointer was at the click, null for a key.
  function callShown(number, who, at) {
    if (!PhoneBook.checkFirst(number)) { call(number, who); return }
    if (!usable) return
    var n = CallSetup.dialCheck(number).number
    _rest = at || null
    _shown = n
    search.text = n
    search.field.forceActiveFocus()
    search.field.cursorPosition = n.length
  }
  // That click brought "Call …" and new rows up, maybe right under the pointer: the second half of a double click
  // isn't a go-ahead for them. They take a click once the pointer has moved, by more than a hand shakes (`resting`
  // ends), or the user has typed on. Enter is always the user's own.
  property var _rest: null                      // where the pointer was, while it hasn't moved since
  property string _shown: ""                    // the number that was put into the field
  readonly property bool resting: _rest !== null
  function _moved(at) {
    var far = Qt.styleHints.startDragDistance
    if (_rest !== null && (Math.abs(at.x - _rest.x) > far || Math.abs(at.y - _rest.y) > far)) _rest = null
  }
  readonly property var checkFirst: ({ action: "Check first", actionGlyph: Model.Glyph.dialpad,
                                       tip: "Not an ordinary number. Check it in the number field, then call." })
  // What a row adds to its words when its one number is such a one.
  function careful(person, words) { return person.numbers.length === 1 && PhoneBook.checkFirst(person.numbers[0].number) ? Object.assign(words, checkFirst) : words }
  function callSelected() {
    if (!usable) return
    if (numberPicked) call(number, "number")
    else if (!searching || book.searched) list.act()       // never a row of an older search
  }
  function step(by) {
    if (by > 0 && !numberPicked && list.picked < 0 && number !== "") { numberPicked = true; return }
    if (numberPicked) { if (by > 0 && list.visible && list.count > 0) { numberPicked = false; list.select(0) } return }
    if (by < 0 && list.picked === 0 && number !== "") { list.select(-1); numberPicked = true; return }
    if (list.visible) list.step(by)
  }
  onTextChanged: {
    if (text !== _shown) { _rest = null; _shown = "" }       // typed on: it is the user's number now
    numberPicked = CallSetup.dialCheck(text).number !== ""
    if (numberPicked) resultList.select(-1)
  }

  // ------------------------------------------------------------ page contract
  function activated(params) {
    var t = String(params && params.tab || "")
    if (t === "contacts" || t === "recents") setTab(t)
    Qt.callLater(focusSearch)               // after the sidebar gave the focus back to the window
  }
  function setTab(t) { if (searching) search.clear(); tab = t; search.focusField() }
  function focusSearch() { if (page.onScreen && search.visible) search.focusField() }
  function refresh() { setup.load(true); book.refresh() }
  // The lists come again by themselves when the iPhone has answered (PhoneBook, `book`); this asks for the one on screen now.
  function retryList() { book.refresh(); list.source.reload(true) }
  function goBack() {
    if (search.text !== "") { search.clear(); return true }
    if (list.picked >= 0) { list.select(-1); return true }
    return false
  }
  function handleKey(event) {
    if (event.key === Qt.Key_Escape) return goBack()
    if (closed) return false
    var a = Model.keyAction(event)
    if (a === "down" || a === "up") step(a === "down" ? 1 : -1)
    else if (a === "pageDown" || a === "pageUp") { if (list.count > 0) list.step((a === "pageDown" ? 1 : -1) * Math.max(1, Math.floor(list.height / list.rowHeight) - 1)) }
    else if (a === "home" || a === "end") list.select(a === "home" ? 0 : list.count - 1)
    else if (a === "activate") { if (!event.isAutoRepeat) callSelected() }      // a held Enter counts once
    else if (a === "left" || a === "right") { if (!searching) setTab(tab === "recents" ? "contacts" : "recents") }
    else return false
    return true
  }

  Binding { target: page.book; property: "query"; value: page.number !== "" ? page.number : page.text }
  property real now: Date.now()
  Timer { interval: 60000; repeat: true; triggeredOnStart: true; running: page.onScreen; onTriggered: page.now = Date.now() }

  // ------------------------------------------------------------ content
  actions: RunningCalls { id: strip; app: page.app; shown: page.onScreen; room: page._colWidth }

  ErrorState {
    Layout.fillWidth: true
    Layout.fillHeight: true
    visible: page.unknown
    app: page.app
    error: page.setup.error
    title: "Couldn't check phone calls"
    onRetry: page.setup.load(true)
  }

  RowLayout {
    id: searchRow
    Layout.fillWidth: true
    visible: !page.closed
    spacing: Theme.gapMd
    FilterField {
      id: search
      Layout.fillWidth: true
      placeholder: page.lists || page.failed ? "Name or number" : "Number"
      field.maximumLength: PhoneBook.MAX_QUERY
      Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Down || event.key === Qt.Key_Up || event.key === Qt.Key_PageDown || event.key === Qt.Key_PageUp) event.accepted = page.handleKey(event)
      }
    }
    IconButton {
      id: padButton
      glyph: Model.Glyph.dialpad
      tooltip: pad.opened ? "" : "Keypad"
      checked: pad.opened
      onClicked: pad.opened ? pad.close() : pad.open()
      Keypad {
        id: pad
        x: padButton.width - width
        y: padButton.height + Theme.gapXs
        number: page.number
        disabled: page.blocked !== ""
        tooltip: page.blocked
        busy: page.dialling === "number"
        onKey: function(k) { search.text = (page.number !== "" || /^[+*#]$/.test(page.text) ? search.text : "") + k }
        onErased: search.text = search.text.slice(0, -1)
        onCalled: function(n) { page.call(n, "number"); close() }
      }
    }
  }

  ButtonGroupLite {
    visible: (page.lists || page.failed) && !page.searching
    options: [{ value: "recents", label: "Recents" }, { value: "contacts", label: "Contacts" }]
    value: page.tab
    onPicked: function(v) { page.setTab(v) }
  }

  Item {
    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.leftMargin: -Theme.rowPadX             // the rows' wash reaches into the gutter, their circles start on the edge
    Layout.rightMargin: -Theme.rowPadX
    Layout.bottomMargin: -page._margin            // the list scrolls to the window's edge, and ends above it
    visible: !page.unknown

    HoverHandler {                              // the pointer moved on, or left: what is under it next is meant
      id: pointer
      onPointChanged: page._moved(point.scenePosition)
      onHoveredChanged: if (!hovered) page._rest = null
    }

    Flickable {                                 // scrolls only in a very low window
      id: setupArea
      anchors.fill: parent
      visible: !!page.guide && page.number === ""
      contentHeight: guideView.y + guideView.height + page._margin
      interactive: contentHeight > height
      boundsBehavior: Flickable.StopAtBounds
      clip: interactive
      CallGuide {
        id: guideView
        // The marks stay where they are when the field comes above them, at step 3.
        y: Style.space(80) - (searchRow.visible ? searchRow.height + page.spacing : 0)
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width - 2 * Theme.rowPadX, Style.space(580))
        guide: page.guide
        busy: page.setup.acting
        computer: page.svc.computer
        arrived: page.arrived ? CallSetup.arrivedText(page.book.contacts.total, page.book.recents.total) : ""
        app: page.app
        error: page.guide ? page.setup.failureAt("page") : null      // what this step's button failed with
        onAction: page.setup.run(page.guide)
        onOther: page.setup.runOther(page.guide)
        onFixed: function(fix) { page.setup.fixed(fix) }
        onLater: page.setup.notNow()
      }
    }
    Row {                                       // the user said Not now: one quiet line to come back
      x: Theme.rowPadX
      visible: page.setup.aside && page.number === ""
      spacing: Theme.gapXs
      AppText { anchors.verticalCenter: parent.verticalCenter; text: "Your contacts and recent calls aren't here yet."; tone: "dim" }
      ActionButton { text: "Set up"; kind: "ghost"; onClicked: page.setup.resume() }
    }

    PersonRow {
      id: numberRow
      width: parent.width
      visible: page.number !== ""
      height: visible ? implicitHeight : 0
      title: "Call " + Calls.formatNumber(page.number)
      glyph: Model.Glyph.call
      tint: Theme.success
      current: page.numberPicked
      busy: page.dialling === "number"
      target: page.resting ? null : page.number
      hot: over.hovered && target !== null
      onClicked: page.call(target, "number")
      HoverHandler { id: over }
    }

    component People: PeopleList {
      anchors.top: numberRow.bottom
      anchors.bottom: parent.bottom
      width: parent.width
      bottomMargin: page._margin
      photos: page.book
      action: "Call"
      actionGlyph: Model.Glyph.call
      busyId: page.dialling
      shown: visible && page.onScreen
      busyWith: numbers.visible
      still: page.resting
      disabled: page.blocked !== ""
      tooltip: page.blocked
      onActed: function(person, row, key) { page.callPerson(person, row, key) }
      onPickedChanged: if (picked >= 0) page.numberPicked = false
    }
    People {
      id: recentList
      visible: !page.searching && page.tab === "recents" && page.lists
      source: page.book.recents
      describe: function(p) {
        return page.careful(p, { title: Calls.past(p), level: p.kind === "missed" ? "error" : "", number: PhoneBook.recentNumber(p),
                                 detail: PhoneBook.recentLine(p, function(t) { return Model.relativeTime(t * 1000, page.now) }) })
      }
    }
    People {
      id: contactList
      visible: !page.searching && page.tab === "contacts" && page.lists
      source: page.book.contacts
      describe: function(p) { return page.careful(p, Object.assign({ title: PhoneBook.title(p), level: "" }, PhoneBook.numberParts(p, ""))) }
    }
    People {
      id: resultList
      visible: page.searching && page.lists
      source: page.book.results
      selectFirst: page.number === ""
      describe: function(p) { return page.careful(p, Object.assign({ title: PhoneBook.title(p), level: "" }, PhoneBook.numberParts(p, page.text))) }
    }

    EmptyState {
      anchors.fill: parent
      anchors.bottomMargin: page._margin
      visible: title !== "" && page.number === "" && page.lists
      compact: true
      title: !page.list.source.loaded || page.list.source.total > 0 ? ""
           : page.searching ? (page.book.searched ? "No contact matches “" + page.text + "”" : "")
           : page.tab === "recents" ? "No recent calls" : "No contacts on this iPhone"
    }
    // The listener says why (docs/calls-protocol.md, `not-ready`). Trying again asks the iPhone, not only the listener.
    ErrorState {
      anchors.fill: parent
      anchors.bottomMargin: page._margin
      visible: page.failed && page.number === ""
      compact: true
      app: page.app
      error: page.list.source.error
      title: "Couldn't load this list"
      onRetry: page.retryList()
    }
    LoadingState {
      anchors.fill: parent
      anchors.bottomMargin: page._margin
      visible: page.waiting && page.slow
      // The helper hasn't answered, or the listener hasn't. Once that one has, there is an iPhone (else a step of the
      // guide stands here) and what is missing are its lists.
      text: page.checking || !page.svc.connected ? "Checking phone calls…" : "Reading your iPhone's contacts and recent calls…"
    }
  }

  NumberMenu {
    id: numbers
    note: function(n) { return PhoneBook.checkFirst(n) ? page.checkFirst.action : "" }
    onPicked: function(n) { page.callShown(n, PhoneBook.key(person), pickedAt) }
  }
}
