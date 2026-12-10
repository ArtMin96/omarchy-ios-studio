import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../core"
import "../../lib/Model.js" as Model

// The app's confirm dialog. shell.qml hosts one; pages call
//   var handle = app.confirm({ title, message, confirmText, cancelText, destructive, glyph, onConfirm, onCancel })
//   app.closeConfirm(handle)     // drop it unanswered (no callback), e.g. the job that asked has ended
// Cancel is the default (Enter on open cancels). ←/→/Tab switch, Esc or n cancels. y confirms,
// except in a destructive dialog: there the confirm button has to be chosen first.
// A dialog asked for while another is open waits its turn, so no question is lost.
Item {
  id: root
  property bool opened: false
  property string title: ""
  property string message: ""
  property string confirmText: "Confirm"
  property string cancelText: "Cancel"
  property string glyph: ""
  property bool destructive: false
  property int selectedIndex: 0
  property var _current: null     // the opts object being shown (also the caller's handle)
  property var _queue: []

  function show(opts) {
    var o = opts || {}
    if (root.opened) { root._queue = root._queue.concat([o]); return o }
    root.title = o.title || "Are you sure?"
    root.message = o.message || ""
    root.confirmText = o.confirmText || (o.destructive ? "Remove" : "Confirm")
    root.cancelText = o.cancelText || "Cancel"
    root.destructive = !!o.destructive
    root.glyph = o.glyph || (o.destructive ? Model.Glyph.warn : Model.Glyph.help)
    root._current = o
    root.selectedIndex = 0
    root.opened = true
    return o
  }

  // Close (or unqueue) one dialog without calling either callback.
  function close(handle) {
    if (!handle) return
    if (root.opened && root._current === handle) { root._current = null; root.opened = false; Qt.callLater(root._next); return }
    root._queue = root._queue.filter(function(o) { return o !== handle })
  }

  function _next() {
    if (root.opened || root._queue.length === 0) return
    var o = root._queue[0]
    root._queue = root._queue.slice(1)
    root.show(o)
  }

  function _finish(ok) {
    var o = root._current
    var cb = o ? (ok ? o.onConfirm : o.onCancel) : null
    root._current = null
    root.opened = false
    // The callback may ask another question; it goes before the queued ones.
    Qt.callLater(function() { if (cb) cb(); root._next() })
  }
  function dismiss() { _finish(false) }

  function handleKey(event) {
    if (!root.opened) return false
    if (event.key === Qt.Key_Escape) { _finish(false); return true }
    if (event.key === Qt.Key_Left || event.key === Qt.Key_Right || event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab
        || event.text === "h" || event.text === "l") { root.selectedIndex = 1 - root.selectedIndex; return true }
    if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) { _finish(root.selectedIndex === 1); return true }
    if (event.text === "y" && !root.destructive) { _finish(true); return true }
    if (event.text === "n") { _finish(false); return true }
    return true   // swallow everything else while open
  }

  onOpenedChanged: opened ? Host.push(root) : Host.pop(root)

  z: 200
  visible: opacity > 0.001
  opacity: opened ? 1 : 0
  enabled: opened
  Behavior on opacity { NumberAnimation { duration: Theme.durBase; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }

  readonly property color _tone: root.destructive ? Commons.Color.urgent : Commons.Color.accent

  Rectangle {
    anchors.fill: parent
    color: Theme.scrim
    MouseArea { anchors.fill: parent; hoverEnabled: true; onClicked: root._finish(false); onWheel: function(wheel) { wheel.accepted = true } }
  }

  // Same panel as Sheet (radiusLarge, hairline, sheetPadding, SheetHeader); a destructive question gets an
  // urgent badge and border, and its confirm button is the danger kind.
  Rectangle {
    id: card
    anchors.centerIn: parent
    width: Math.min(parent.width - Style.space(40) * 2, Style.space(440))
    implicitHeight: col.implicitHeight + Theme.sheetPadding * 2
    height: implicitHeight
    radius: Theme.radiusLarge
    color: Commons.Color.popups.background
    border.width: 1
    border.color: root.destructive ? Util.alpha(Commons.Color.urgent, 0.45) : Theme.hairlineHot
    MouseArea { anchors.fill: parent; onWheel: function(wheel) { wheel.accepted = true } }
    transform: Scale {
      origin.x: card.width / 2; origin.y: card.height / 2
      xScale: root.opened ? 1 : 0.96; yScale: xScale
      Behavior on xScale { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
    }

    ColumnLayout {
      id: col
      anchors.fill: parent
      anchors.margins: Theme.sheetPadding
      spacing: Theme.gapXl

      SheetHeader {
        Layout.fillWidth: true
        glyph: root.glyph
        tint: root.destructive ? Theme.errorTint : Commons.Color.accent
        glyphColor: root._tone
        title: root.title
        subtitle: root.message
        closable: false
      }
      // Buttons at the right content edge, 8 px apart, the answer last. The highlighted one (Enter presses it)
      // carries the cursor ring.
      RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: Theme.gapXs
        spacing: Theme.buttonGap
        Item { Layout.fillWidth: true }
        ActionButton {
          text: root.cancelText; kind: "ghost"
          hasCursor: root.selectedIndex === 0
          onHovered: function(h) { if (h) root.selectedIndex = 0 }
          onClicked: root._finish(false)
        }
        ActionButton {
          text: root.confirmText; kind: root.destructive ? "danger" : "primary"
          hasCursor: root.selectedIndex === 1
          onHovered: function(h) { if (h) root.selectedIndex = 1 }
          onClicked: root._finish(true)
        }
      }
    }
  }
}
