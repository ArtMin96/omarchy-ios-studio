import QtQuick
import qs.Commons
import "../../core"
import "../common"
import "../people"
import "../../lib/Calls.js" as Calls
import "../../lib/Model.js" as Model

// The calls that are going on, a slim row each beside the page's title: End, or Answer and Decline while it rings. The
// popup can be closed during a call; these buttons can't.
//   PageFrame { actions: RunningCalls { app: page.app; shown: page.onScreen; room: page._colWidth } }
// It always takes the same place, also without a call, so nothing on the page moves when one comes or goes. A call keeps
// its row while it lasts, and End stands where Decline was, away from Answer.
// In a narrow window (`compact`) the buttons are round, with their glyph only, so the caller's number has room. That
// follows the width alone, never the caller or the call: no button changes its place under the pointer because a name
// arrived, and End is still exactly where Decline was.
Item {
  id: root
  required property var app
  property bool shown: false
  property real room: 0                   // the page's width
  readonly property var svc: app.calls
  readonly property var calls: svc.calls
  property var waiting: ({})             // call id -> the command that is on its way

  // What the title leaves: its word and one gap between unrelated blocks.
  implicitWidth: Math.max(Style.space(200), Math.min(Style.space(400), room - Style.space(96)))
  implicitHeight: Theme.controlHeight
  // Two buttons with their words leave a ringing row about 150 px for the caller from here on: the longest number, grouped.
  readonly property bool compact: root.width < Style.space(360)

  // The row of each call: the title's line, then under it, then above it. More calls than rows (a conference) are
  // counted; the one that rings always gets a row.
  readonly property int rows: 3
  property var places: ["", "", ""]
  onCallsChanged: _place()
  Component.onCompleted: _place()
  function _place() {
    var rings = Calls.ringing(calls)
    var next = places.map(function(id) { return calls.some(function(c) { return c.id === id }) ? id : "" })
    calls.forEach(function(c) { if (next.indexOf(c.id) < 0 && next.indexOf("") >= 0) next[next.indexOf("")] = c.id })
    if (rings && next.indexOf(rings.id) < 0) next[rows - 1] = rings.id
    if (next.join("\n") !== places.join("\n")) places = next
  }
  readonly property bool two: places[1] !== ""               // the line under the title is taken
  readonly property int more: calls.length - places.filter(function(id) { return id !== "" }).length

  function send(command, id) {
    if (!shown || id === "" || waiting[id]) return
    _mark(id, command)
    svc[command](id, function(ok, e) { root._mark(id, ""); if (!ok) root.app.toastError(e) })
  }
  function _mark(id, command) {
    var w = Object.assign({}, waiting)
    if (command) w[id] = command; else delete w[id]
    waiting = w
  }

  // Ticks only while a call that has started is on screen.
  property real now: Clock.now()
  Timer {
    interval: 1000
    repeat: true
    triggeredOnStart: true
    running: root.shown && root.calls.some(c => c.since !== null)
    onTriggered: root.now = Clock.now()
  }

  Repeater {
    model: root.rows
    // The rows and their buttons are always there, also unseen: that is how a button knows that it became another
    // call's, or another command, under a resting pointer (ActionButton.strict).
    delegate: Rectangle {
      id: row
      required property int index
      readonly property string callId: root.places[index]
      readonly property var call: root.calls.find(c => c.id === callId) || null
      readonly property bool rings: call !== null && (call.state === "incoming" || call.state === "waiting")
      readonly property color tint: call && call.state === "held" ? Theme.warn : Theme.success
      readonly property string command: root.waiting[callId] || ""
      readonly property bool canEnd: Calls.canHangup(root.calls, call)
      width: root.width
      height: Style.space(28)
      y: Math.round((root.height - height) / 2) + [0, 1, -1][index] * (height + Style.space(3))
      opacity: call ? 1 : 0
      radius: Theme.radiusSmall
      color: Qt.tint(Theme.bg, Theme.tintFill(tint, false))
      border.width: Style.normalBorderWidth
      border.color: Theme.tintBorder(tint, false)

      // A number without a name or picture has only the plain glyph before it: that one gives way before a digit is cut.
      readonly property bool plain: call !== null && call.name === "" && call.photo === ""
      readonly property real beside: status.x - who.anchors.rightMargin - (circle.x + circle.width + Theme.gapMd)
      // Without its word a button is round, and says the word to a pointer that rests on it.
      readonly property bool bare: root.compact

      PersonCircle {
        id: circle
        x: Style.space(3)
        anchors.verticalCenter: parent.verticalCenter
        visible: !(row.plain && who.implicitWidth > row.beside)
        size: Style.space(22)
        name: row.call ? row.call.name : ""
        picture: row.call ? row.call.photo : ""
      }
      AppText {
        id: who
        anchors.left: circle.visible ? circle.right : parent.left
        anchors.leftMargin: Theme.gapMd
        anchors.right: status.left
        anchors.rightMargin: status.text !== "" ? Theme.gapMd : 0
        anchors.verticalCenter: parent.verticalCenter
        text: row.call ? Calls.caller(row.call) : ""
        strong: true
        horizontalAlignment: Text.AlignLeft
        elide: Text.ElideRight
      }
      AppText {
        id: status
        anchors.right: row.rings ? answer.left : end.left
        anchors.rightMargin: Theme.gapMd
        anchors.verticalCenter: parent.verticalCenter
        text: {
          var what = !row.call || row.rings ? "" : row.call.state === "active" && row.call.since !== null ? Calls.duration(row.call.since, root.now) : Calls.stateLabel(row.call)
          var more = root.more > 0 && row.index === root.rows - 1 ? root.more + " more" : ""
          return what !== "" && more !== "" ? what + " · " + more : what + more
        }
        size: "small"
        tone: "dim"
      }
      ActionButton {
        id: answer
        anchors.right: end.left
        anchors.rightMargin: Theme.gapSm
        anchors.verticalCenter: parent.verticalCenter
        width: row.bare ? answer.height : answer.implicitWidth
        opacity: row.rings ? 1 : 0
        compact: true
        text: row.bare ? "" : "Answer"
        tooltip: row.bare && row.rings ? "Answer" : ""
        Accessible.role: Accessible.Button
        Accessible.name: "Answer"
        Accessible.ignored: !row.rings
        glyph: Model.Glyph.call
        kind: "primary"
        strict: true
        target: row.rings ? "answer " + row.callId : null
        busy: row.command === "answer"
        disabled: row.command === "hangup"
        onClicked: root.send("answer", row.callId)
      }
      ActionButton {
        id: end
        readonly property string word: row.rings ? "Decline" : "End"
        anchors.right: parent.right
        anchors.rightMargin: Math.round((row.height - height) / 2)
        anchors.verticalCenter: parent.verticalCenter
        width: row.bare ? end.height : end.implicitWidth
        compact: true
        text: row.bare ? "" : word
        Accessible.role: Accessible.Button
        Accessible.name: word
        Accessible.ignored: row.call === null
        glyph: Model.Glyph.callEnd
        kind: "danger"
        strict: true
        target: row.call ? word + " " + row.callId : null
        busy: row.command === "hangup"
        disabled: row.call !== null && (!row.canEnd || row.command === "answer")
        tooltip: row.call === null ? "" : !row.canEnd ? "End this one on your iPhone: another call is in the way" : row.bare ? word : ""
        onClicked: root.send("hangup", row.callId)
      }
    }
  }
}
