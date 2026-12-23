import QtQuick
import qs.Commons
import qs.Commons as Commons

// The app's on/off switch: a pill track with a round knob that slides (Theme.durSlide). Use it instead of
// qs.Ui ToggleSwitch, which is square when Hyprland rounding is 0. Same API, so it is a drop-in:
//   AppSwitch { checked: app.settings.notifications; onToggled: app.setSetting("notifications", !checked) }
// The caller owns the value: bind `checked` and flip it in `onToggled`. `busy` swallows clicks while an
// operation runs; `interactive: false` when the surrounding row owns the click; `compact` is the small size.
// Keyboard: Tab focuses it (accent ring), Space/Enter toggles. `enabled: false` dims it. One that isn't `interactive`
// is out of Tab's way and takes no key; one that has the focus when that begins keeps it (see below).
// rounded / cursorRing / cursorPad exist only so ToggleSwitch call sites keep compiling (no ring padding here).
Item {
  id: root
  property bool checked: false
  property bool busy: false
  property bool interactive: true
  property bool hasCursor: false
  property bool compact: false
  property bool rounded: true
  readonly property bool cursorRing: false
  readonly property int cursorPad: 0
  readonly property alias containsMouse: mouse.containsMouse
  readonly property bool hot: hasCursor || mouse.containsMouse

  signal toggled()
  signal hovered(bool isHovered)

  readonly property int trackHeight: compact ? Style.space(16) : Style.space(20)
  readonly property int trackWidth: compact ? Style.space(28) : Style.space(36)
  readonly property int knobInset: Style.space(3)
  readonly property int knobSize: trackHeight - knobInset * 2

  implicitWidth: trackWidth
  implicitHeight: trackHeight
  opacity: enabled ? (busy ? 0.7 : 1) : 0.45
  // In Tab's way while it can be used. One that has the focus keeps it, and its place, while it can't be used for a
  // moment (its row works): the user is still there, and presses Space again when that is done. Qt doesn't take a
  // focused item out of Tab's way either. Once the focus has moved on, it is out of the way like any other.
  activeFocusOnTab: interactive || activeFocus
  Keys.onPressed: function(event) {
    if ((event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && root.interactive && !root.busy) {
      root.toggled(); event.accepted = true
    }
  }

  // focus ring (keyboard only: a click doesn't take focus)
  Rectangle {
    anchors.centerIn: track
    width: track.width + Style.space(6)
    height: track.height + Style.space(6)
    radius: height / 2
    color: "transparent"
    border.width: Style.space(2)
    border.color: Util.alpha(Commons.Color.accent, 0.55)
    visible: root.activeFocus
  }

  Rectangle {
    id: track
    anchors.centerIn: parent
    width: root.trackWidth
    height: root.trackHeight
    radius: height / 2
    color: root.checked ? (root.hot ? Qt.lighter(Commons.Color.accent, 1.08) : Commons.Color.accent)
                        : Util.alpha(Commons.Color.foreground, root.hot ? 0.14 : 0.09)
    border.width: Style.normalBorderWidth
    border.color: root.checked ? Util.alpha(Commons.Color.accent, 0.9) : Util.alpha(Commons.Color.foreground, root.hot ? 0.3 : 0.18)
    Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
    Behavior on border.color { ColorAnimation { duration: Theme.dur(120) } }

    Rectangle {
      id: knob
      width: root.knobSize
      height: width
      radius: width / 2
      y: root.knobInset
      x: root.checked !== LayoutMirroring.enabled ? track.width - width - root.knobInset : root.knobInset
      color: root.checked ? Theme.onColor(Commons.Color.accent) : Util.alpha(Commons.Color.foreground, root.hot ? 0.85 : 0.6)
      Behavior on x { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
      Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
    }
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    anchors.margins: -Style.space(4)      // a slightly larger hit area than the track
    enabled: root.interactive
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    onContainsMouseChanged: root.hovered(containsMouse)
    onClicked: if (!root.busy) root.toggled()
  }
}
