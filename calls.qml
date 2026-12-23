//@ pragma AppId ios-studio-calls
//@ pragma Env QT_QPA_PLATFORMTHEME=
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import "components/calls"
import "components/base"
import "core"
import "services"
import "lib/Calls.js" as Calls

// The popup for iPhone calls, its own small process: `qs -n -p calls.qml`, started by the calls listener while there
// is a call (docs/calls-protocol.md) and gone when the call is. It needs neither the app nor its window.
//
// A ringing call is seen when this has drawn, and Quickshell first reads every file of every folder that a file here
// imports. So this file and components/calls/ import small folders only: never components/common (50 files, and
// Omarchy's Ui kit through them) but components/base, which names the few parts of it the popup shares with the app.
// tests/qml/test_calls_popup_start.py counts the files that a start reads.
//
// The popup lives in `window`, a layer surface not much larger than the card that takes the mouse only on the popup's
// own shape. While it is dragged, `lifted` draws a second view of the same CallState on a surface over the whole free
// area that takes no input at all. `window` stays where it is until the drop and keeps the pointer, so positions are
// measured against something that doesn't move, and there is never an input area larger than the popup.
ShellRoot {
  id: shell
  readonly property CallState popup: state.item
  readonly property real gap: Px.snap(Style.gapsOut)
  property bool started: false

  CallService {
    id: calls
    active: true
    onConnectedChanged: if (connected) Qt.callLater(shell.start)
  }
  Loader {
    id: state
    active: shell.started
    sourceComponent: CallState {
      service: calls
      moving: mover.moving
      onFinished: Qt.quit()
      onKeysWanted: function(wanted) {
        if (wanted === window.keys) return
        window.keys = wanted
        if (wanted && !(view.item && view.item.focused)) prime.restart()
        else prime.stop()
      }
    }
  }
  CallPulse { service: calls; popup: shell.popup }

  CallPlace { id: place; monitor: window.screen ? window.screen.name : "" }

  // The first frame waits for the theme's files, so it has the right colours, and with several monitors for Hyprland
  // to say which one has the focus.
  function start() {
    if (started) return
    for (const f of [Commons.Color.colorsFile, Commons.Color.shellFile, Commons.Color.userShellFile, Theme._colors])
      if (f && typeof f.waitForJob === "function") f.waitForJob()
    if (place.screen || focusWait.done) started = true
    else focusWait.start()
  }
  // The limit for a monitor nobody names: a ringing call is shown anyway.
  Timer { id: focusWait; property bool done: false; interval: 100; onTriggered: { done = true; shell.start() } }
  Connections { target: place; function onScreenChanged() { if (focusWait.running && place.screen) shell.start() } }
  Timer { interval: 3000; running: !shell.started; onTriggered: Qt.exit(1) }     // nobody answers (0 would mean that the user closed it)

  PanelWindow {
    id: window
    property bool keys: false              // the user clicked the popup: it may have the keyboard
    readonly property var at: place.current
    readonly property size area: mover.area.width > 0 ? mover.area
      : Qt.size(screen ? screen.width : 1e5, screen ? screen.height - Style.bar.sizeHorizontal : 1e5)
    property var off: ({ x: 0, y: 0 })     // kept while it is dragged: the pointer is measured against this window
    Binding on off {
      when: !mover.dragging
      value: Calls.offsets(window.at, view.shapeSize, { w: window.area.width, h: window.area.height }, shell.gap)
      restoreMode: Binding.RestoreNone
    }

    visible: shell.started
    screen: place.screen
    color: "transparent"
    anchors { top: !window.at.bottom; bottom: window.at.bottom; left: !window.at.right; right: window.at.right }
    margins { top: window.off.y; bottom: window.off.y; left: window.off.x; right: window.off.x }
    exclusiveZone: 0                       // reserves nothing, and stays clear of the bar
    implicitWidth: Px.whole(view.width + shell.gap)
    implicitHeight: Px.whole(view.height + shell.gap)
    mask: Region { item: grip }
    WlrLayershell.namespace: "ios-studio-calls"
    WlrLayershell.layer: WlrLayer.Overlay
    // None until a click. Then Exclusive until it has the focus, which is what moves the focus to a surface that is
    // already there, and OnDemand after it, so a click on another window takes the keyboard back.
    WlrLayershell.keyboardFocus: !keys ? WlrKeyboardFocus.None : prime.running ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.OnDemand
    Timer { id: prime; interval: 1000 }    // the limit when the compositor doesn't give it (a locked screen)
    Binding { target: Px; property: "ratio"; value: window.devicePixelRatio }

    // Everything of the popup that isn't a button: a click on the pill's caller opens the card, a drag moves the
    // popup, a double click puts it back in the top right corner.
    MouseArea {
      id: grip
      property point from
      property bool dragged: false         // this press became a drag
      property bool opened: false          // the last click opened the card
      property string layout: ""           // the popup's at the press
      x: view.x + (view.item ? view.item.shape.x : 0)
      y: view.y + (view.item ? view.item.shape.y : 0)
      readonly property bool there: shell.popup !== null && !shell.popup.leaving      // nothing invisible takes a click
      width: there ? view.shapeSize.w : 0
      height: there ? view.shapeSize.h : 0
      enabled: there && (!mover.moving || mover.dragging)
      hoverEnabled: true
      cursorShape: mover.dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor
      onPressed: mouse => {
        from = mapToItem(null, mouse.x, mouse.y)
        dragged = false
        layout = shell.popup.layoutKey
      }
      onPositionChanged: mouse => {
        if (!pressed) return
        const p = mapToItem(null, mouse.x, mouse.y)
        if (!dragged) {
          if (Math.hypot(p.x - from.x, p.y - from.y) < Theme.gapXs) return
          dragged = true
          mover.lift()
        }
        mover.by = Qt.point(p.x - from.x, p.y - from.y)
      }
      onReleased: if (mover.dragging) mover.drop(null)
      onCanceled: if (mover.dragging) mover.drop(null)
      onClicked: {
        if (dragged) return
        opened = shell.popup.small && layout === shell.popup.layoutKey && shell.popup.accepts()
        shell.popup.touched()
        if (opened) shell.popup.unfold(true)
      }
      onDoubleClicked: {
        if (opened) shell.popup.unfold(false)          // that was this double click's first half
        opened = false
        dragged = true                                 // no click follows
        if (JSON.stringify(place.current) !== JSON.stringify(Calls.HOME)) mover.drop(Calls.HOME)
      }
    }

    Loader {
      id: view
      readonly property var shapeSize: item ? { w: item.shape.width, h: item.shape.height } : { w: width, h: 0 }
      x: Px.snap(window.at.right ? window.width - shell.gap - width : shell.gap)
      y: Px.snap(window.at.bottom ? window.height - shell.gap - height : shell.gap)
      width: Px.snap(Style.space(352))
      height: Px.snap(Style.space(440))
      active: shell.popup !== null
      focus: true
      opacity: mover.shown ? 0 : 1
      sourceComponent: CallPopup {
        id: content
        focus: true
        popup: shell.popup
        atLeft: !window.at.right
        atBottom: window.at.bottom
        readonly property bool focused: Window.active
        onFocusedChanged: {
          if (focused) prime.stop()
          else if (!prime.running) window.keys = false
        }
        Connections {
          target: content.Window.window
          enabled: !shell.popup.framed || mover.landing
          function onFrameSwapped() {
            shell.popup.framed = true
            if (mover.landing && !landed.running) landed.start()
          }
        }
      }
    }
    Loader { active: shell.popup !== null && shell.popup.framed; sourceComponent: ThemeWatcher {} }
  }

  // ---------------------------------------------------------- dragging
  QtObject {
    id: mover
    property bool moving: false            // from the first moved pixels until it has settled
    property bool dragging: false          // the button is down
    property bool shown: false             // `lifted` is on screen, the popup in `window` is hidden
    property bool landing: false           // it settled: `window` shows the popup again, then `lifted` goes
    property point by: Qt.point(0, 0)      // from the popup's place to where it is drawn
    property size area: Qt.size(0, 0)      // the free area, known once `lifted` was there
    property var target: null              // a drop that waits for `lifted`; {} = where it is now

    function lift() {
      by = Qt.point(0, 0)
      landing = false
      dragging = true
      moving = true
    }
    // Let go: to `to`, or to the place nearest to where it is.
    function drop(to) {
      if (!moving) lift()
      dragging = false
      target = to || {}
      if (shown) settle()
    }
    function settle() {
      const size = view.shapeSize, a = { w: area.width, h: area.height }
      const box = lifted.item.box
      const next = target.x === undefined ? Calls.placeAt(box.x, box.y, size, a, shell.gap, Theme.gapXxl) : target
      target = null
      place.keep(next)
      const end = Calls.boxOf(next, size, a, shell.gap)
      by = Qt.point(box.x - end.x, box.y - end.y)
      if (Theme.durSlide > 0 && (by.x !== 0 || by.y !== 0)) glide.restart()
      else land()
    }
    function land() {
      by = Qt.point(0, 0)
      shown = false
      landing = true
    }
  }
  PropertyAnimation {
    id: glide
    target: mover
    property: "by"
    to: Qt.point(0, 0)
    duration: Theme.durSlide
    easing.type: Easing.Bezier
    easing.bezierCurve: Theme.ease
    onFinished: mover.land()
  }
  // The compositor doesn't say when a frame is on screen: both are there for two more, so nothing flickers.
  Timer { id: landed; interval: 40; onTriggered: { mover.landing = false; mover.moving = false } }

  LazyLoader {
    id: lifted
    active: mover.moving || grip.pressed    // made at the press, so it is there when the press becomes a drag
    component: PanelWindow {
      id: sheet
      readonly property var at: place.current
      readonly property var size: ({ w: ghost.shape.width, h: ghost.shape.height })
      readonly property var room: ({ w: width, h: height })
      readonly property var home: Calls.boxOf(at, size, room, shell.gap)
      readonly property var box: Calls.clampBox(home.x + mover.by.x, home.y + mover.by.y, size, room, shell.gap)
      screen: window.screen
      color: "transparent"
      anchors { top: true; bottom: true; left: true; right: true }
      exclusiveZone: 0
      mask: Region {}
      WlrLayershell.namespace: "ios-studio-calls-drag"
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

      CallPopup {
        id: ghost
        enabled: false
        enters: false
        opacity: mover.moving ? 1 : 0
        popup: shell.popup
        atLeft: !sheet.at.right
        atBottom: sheet.at.bottom
        width: view.width
        height: view.height
        x: Px.snap(sheet.box.x) - shape.x
        y: Px.snap(sheet.box.y) - shape.y
        Connections {
          target: ghost.Window.window
          enabled: mover.moving && !mover.shown && !mover.landing
          function onFrameSwapped() {
            if (sheet.width < ghost.width || !ghost.ready) return
            mover.area = Qt.size(sheet.width, sheet.height)
            mover.shown = true
            if (mover.target) mover.settle()
          }
        }
      }
    }
  }
}
