import QtQuick
import qs.Commons
import "../common"
import "../../lib/Calls.js" as Calls

// Who the call is with: avatar, name or number, the number under a name, and a status line; it looks the same in every
// state, so nothing moves when a call is answered. Always written from the left, also right-to-left names; what doesn't
// fit is cut with … before it reaches the controls at the end.
Item {
  id: root
  property var call: null
  property string form: ""               // Calls.view().form, or "ended"
  property string status: ""
  property string time: ""               // a running or final duration, in front of the status in its own colour
  property real endInset: 0              // kept free at the right for the controls
  property bool settled: true            // lines may move gently to a new place (not before the first frame)

  readonly property alias tint: face.tint
  property alias avatar: face
  readonly property string detail: Calls.callerDetail(call)

  // The words count from the top of the first line's capitals to the last baseline, so the room above and below them
  // looks like the card's padding and not like padding plus line height. It is as high as with three lines, also
  // without a name, so nothing under it moves when the name arrives.
  readonly property real _above: latin.ascent - capital.tightBoundingRect.height
  readonly property real _below: statusLine.height - statusText.baselineOffset
  readonly property real _ink: words.implicitHeight - _above - _below
  implicitHeight: Px.snap(Math.max(face.height, line.height + number.implicitHeight + statusLine.implicitHeight
                                                  + words.spacing * 2 - _above - _below))

  FontMetrics { id: latin; font: caller.font }
  TextMetrics { id: capital; font: caller.font; text: "H" }

  RingPulse {
    anchors.fill: face
    tint: root.tint
    running: root.form === "ringing"
  }
  CallAvatar {
    id: face
    y: Px.snap((root.height - height) / 2)
    size: Theme.heroBadgeSize
    marked: true
    fillAlpha: 0.18
    call: root.call
    form: root.form
  }

  Column {
    id: words
    anchors.left: face.right
    anchors.leftMargin: Theme.gapLg
    anchors.right: parent.right
    anchors.rightMargin: root.endInset
    y: Px.snap((root.height - root._ink) / 2 - root._above)
    spacing: Theme.gapXxs
    Behavior on y { enabled: root.settled; NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }

    Item {   // one height and baseline for every script: the font that steps in for Arabic has taller lines
      id: line
      width: parent.width
      height: Math.ceil(latin.height)
      AppText {
        id: caller
        y: latin.ascent - baselineOffset
        width: parent.width
        size: "heading"
        strong: true
        text: Calls.caller(root.call)
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignLeft
      }
    }
    AppText {
      id: number
      width: parent.width
      visible: root.detail !== ""
      text: root.detail
      elide: Text.ElideRight
      horizontalAlignment: Text.AlignLeft
    }
    Row {
      id: statusLine
      width: parent.width
      spacing: Theme.gapSm
      CallTime { id: clock; visible: root.time !== ""; text: root.time; size: "small"; strong: true; color: root.tint }
      AppText {
        id: statusText
        width: parent.width - (clock.visible ? clock.width + parent.spacing : 0)
        text: (clock.visible && root.status !== "" ? "· " : "") + root.status
        size: "small"
        tone: "dim"
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignLeft
      }
    }
  }
}
