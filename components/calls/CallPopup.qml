import QtQuick
import qs.Commons
import "../common"
import "../../lib/Calls.js" as Calls
import "../../lib/Model.js" as Model

// The calls popup as it is drawn: a card the size of a notification while it rings or dials, a slim pill during the
// call, and the card again, with number and controls, when the pill is opened. All it knows is in `popup` (CallState).
//
// It fills its parent and stays in the corner its place names (`atLeft`, `atBottom`), so it grows away from that
// corner: at the bottom, what unfolds comes above the caller. `shape` is the part that takes the mouse.
FocusScope {
  id: root
  required property CallState popup
  property bool atLeft: false
  property bool atBottom: false
  property bool enters: true             // fade in when made
  readonly property Item shape: popup.small && pill.item ? pill : card
  // Everything it shows is decoded, so it can take the place of another view of the same call.
  readonly property bool ready: header.avatar.settled && (!popup.small || (pill.item !== null && pill.item.avatar.settled))

  Keys.onPressed: event => popup.key(event)
  Item { id: start; focus: true }        // where Tab starts from
  Connections {   // Tab starts over: no button keeps the focus when its place or meaning changed
    target: root.popup
    function onCallKeyChanged() { start.forceActiveFocus() }
    function onSmallChanged() { start.forceActiveFocus() }
    function onLeavingChanged() { if (root.popup.leaving && Theme.durBase === 0) root.popup.faded() }
  }

  // Between the two sizes the one that comes in is quick and the one that goes out slower, so there is never a moment
  // with neither.
  component Swap: NumberAnimation {
    property bool wanted
    duration: wanted ? Theme.durPress : Theme.durBase
    onRunningChanged: if (!running && root.popup.leaving) root.popup.faded()
  }

  // ---------------------------------------------------------- the card
  Item {
    id: card
    property bool entered: !root.enters
    readonly property bool wanted: entered && !root.popup.small && !root.popup.leaving
    readonly property real pad: Px.snap(Theme.tilePadding)
    x: root.atLeft ? 0 : Px.snap(root.width - width)
    y: root.atBottom ? Px.snap(root.height - height) : 0
    width: Px.snap(Style.space(352))
    height: failed.to
    visible: opacity > 0
    enabled: wanted
    opacity: wanted ? 1 : 0
    Behavior on opacity { Swap { wanted: card.wanted } }
    transform: Scale {
      origin.x: root.atLeft ? 0 : card.width
      origin.y: root.atBottom ? card.height : 0
      xScale: card.wanted ? 1 : 0.96
      yScale: xScale
      Behavior on xScale { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
    }
    Component.onCompleted: entered = true

    CallSurface { anchors.fill: parent; fromBottom: root.atBottom }

    // The parts, measured from the edge that stays put: the caller next to it, then in this order the ringing buttons
    // or the tiles, the second call, the keypad and a failed command. At the bottom of the screen they go upwards.
    Item {
      id: parts
      x: card.pad
      y: root.atBottom ? card.height : 0
      width: Px.snap(card.width - card.pad * 2)

      component Block: Loader {
        id: block
        property real from: 0            // where the part before it ends
        readonly property real to: active ? Px.snap(from + height + card.pad) : from
        width: parts.width
        y: root.atBottom ? -from - height : from
        opacity: active ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.durBase } }
      }

      CallHeader {
        id: header
        y: root.atBottom ? -card.pad - height : card.pad
        width: parts.width
        call: root.popup.main
        settled: root.popup.framed
        avatar.hold: !root.popup.framed
        avatar.fades: root.enters
        form: root.popup.form
        time: root.popup.form === "active" || root.popup.ended ? root.popup.time : ""
        endInset: action.item ? action.width + Theme.gapLg : 0
        status: root.popup.ended ? "Call ended"
              : !root.popup.connected ? "Reconnecting…"
              : root.popup.form === "ringing" ? "Calling " + root.popup.phone
              : root.popup.form === "outgoing" || root.popup.form === "held" ? Calls.stateLabel(root.popup.main) : root.popup.phone
        Loader {   // beside the caller: hide while it rings, Cancel while it dials, then the chevron, mute and end
          id: action
          anchors.right: parent.right
          y: Px.snap((parent.height - height) / 2)
          sourceComponent: root.popup.form === "outgoing" ? cancel : root.popup.talking ? during
                         : root.popup.form === "ringing" && !root.popup.other ? hide : null
        }
      }

      Block { id: ringing; from: Px.snap(card.pad * 2 + header.height); active: root.popup.form === "ringing"; sourceComponent: CallRinging { popup: root.popup } }
      Block { id: tiles; from: ringing.to; active: root.popup.talking && !root.popup.small; sourceComponent: CallTiles { popup: root.popup } }
      Block { id: second; from: tiles.to; active: !!root.popup.other; sourceComponent: CallRow { popup: root.popup } }
      Block { id: keys; from: second.to; active: root.popup.keypadOpen; sourceComponent: CallKeypad { popup: root.popup } }
      Block {
        id: failed
        from: keys.to
        active: root.popup.error !== ""
        sourceComponent: Row {
          spacing: Theme.gapMd
          CallGlyph { id: mark; glyph: Model.Glyph.warn; color: Theme.error }
          AppText {
            width: parent.width - mark.width - parent.spacing
            text: root.popup.error
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
          }
        }
      }
    }
  }
  onAtBottomChanged: if (Theme.durBase > 0) turn.restart()        // the card's parts changed places
  NumberAnimation { id: turn; target: parts; property: "opacity"; from: 0; to: 1; duration: Theme.durBase }

  Component {
    id: cancel
    CallButton {
      guard: root.popup
      callId: root.popup.main ? root.popup.main.id : ""
      glyph: Model.Glyph.callEnd
      text: "Cancel"
      tint: Theme.urgent
      usable: root.popup.canHangup(root.popup.main)
      busy: root.popup.isBusy("hangup", callId)
      onActivated: id => root.popup.hangup(id)
    }
  }
  Component {
    id: hide
    CallButton {
      guard: root.popup
      ghost: true
      glyph: Model.Glyph.close
      label: "Hide this. Your iPhone keeps ringing"
      usable: root.popup.live
      onActivated: root.popup.hide()
    }
  }
  Component { id: during; CallActions { popup: root.popup; upwards: root.atBottom } }

  // ---------------------------------------------------------- the pill
  Loader {
    id: pill
    readonly property bool wanted: root.popup.small && !root.popup.leaving
    x: root.atLeft ? 0 : Px.snap(root.width - width)
    y: root.atBottom ? Px.snap(root.height - height) : 0
    active: wanted || root.popup.framed  // made while it rings, so answering has nothing left to load
    visible: opacity > 0
    enabled: wanted
    opacity: wanted ? 1 : 0
    Behavior on opacity { Swap { wanted: pill.wanted } }
    sourceComponent: CallPill { popup: root.popup; avatar.fades: root.enters; upwards: root.atBottom }
  }

  CallTip { target: root.enabled ? root.popup.hovered : null; above: root.atBottom }
}
