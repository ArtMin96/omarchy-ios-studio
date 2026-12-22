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
Item {
  id: root
  required property var app
  property bool shown: false
  property real room: 0                   // the page's width
  readonly property var svc: app.calls
  readonly property var calls: svc.calls
  property var waiting: ({})             // call id -> the command that is on its way

  implicitWidth: Math.max(Style.space(200), Math.min(Style.space(400), room - Style.space(120)))
  implicitHeight: Theme.controlHeight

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

      PersonCircle {
        id: circle
        x: Style.space(3)
        anchors.verticalCenter: parent.verticalCenter
        size: Style.space(22)
        name: row.call ? row.call.name : ""
        picture: row.call ? row.call.photo : ""
      }
      AppText {
        anchors.left: circle.right
        anchors.leftMargin: Theme.gapMd
        anchors.right: status.left
        anchors.rightMargin: Theme.gapMd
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
        text: (!row.call || row.rings ? "" : row.call.state === "active" && row.call.since !== null ? Calls.duration(row.call.since, root.now) : Calls.stateLabel(row.call))
              + (root.more > 0 && row.index === root.rows - 1 ? " · " + root.more + " more" : "")
        size: "small"
        tone: "dim"
      }
      ActionButton {
        id: answer
        anchors.right: end.left
        anchors.rightMargin: Theme.gapSm
        anchors.verticalCenter: parent.verticalCenter
        opacity: row.rings ? 1 : 0
        compact: true
        text: "Answer"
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
        anchors.right: parent.right
        anchors.rightMargin: Math.round((row.height - height) / 2)
        anchors.verticalCenter: parent.verticalCenter
        compact: true
        text: row.rings ? "Decline" : "End"
        glyph: Model.Glyph.callEnd
        kind: "danger"
        strict: true
        target: row.call ? text + " " + row.callId : null
        busy: row.command === "hangup"
        disabled: row.call !== null && (!row.canEnd || row.command === "answer")
        tooltip: row.call === null || row.canEnd ? "" : "End this one on your iPhone: another call is in the way"
        onClicked: root.send("hangup", row.callId)
      }
    }
  }
}
