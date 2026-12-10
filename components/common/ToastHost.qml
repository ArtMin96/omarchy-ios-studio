import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// Bottom-right stack of transient messages. shell.qml hosts one; pages call
//   app.toast("Copied UDID")                                  one line
//   app.toast("Build failed", "error")
//   app.toast("Build failed", "error", { body: "3 errors in ContentView.swift",      a bold title over a dim body
//             action: { text: "Show", onClick: function() { … } }, timeout: 8000 })  and a button
// Levels: info (default) | ok | warn | error. Errors stay longer, and so does a toast with an action.
// A toast is a card: a level IconBadge, the text and the action. It slides in from the right and fades out;
// hovering holds it, clicking it dismisses it.
Item {
  id: root
  property int maxToasts: 4
  property int _seq: 0
  property var _actions: ({})     // uid → { text, onClick }: functions can't live in a ListModel

  function show(text, level, opts) {
    let lv = Model.level(level || "info")
    if (lv === "busy") lv = "info"
    let o = opts || {}
    let action = o.action || (o.actionText ? { text: o.actionText, onClick: o.onAction } : null)
    // collapse an identical toast that's already showing
    for (let i = 0; i < toasts.count; i++) if (toasts.get(i).text === String(text) && !toasts.get(i).leaving) { _drop(toasts.get(i).uid); break }
    root._seq++
    if (action && action.text) root._actions[root._seq] = action
    let ttl = o.timeout || (lv === "error" ? 7000 : (lv === "warn" ? 5000 : 3200))
    if (action && action.text && !o.timeout) ttl += 3000
    toasts.append({ uid: root._seq, text: String(text), body: String(o.body || ""), level: lv, ttl: ttl,
                    actionText: action && action.text ? String(action.text) : "", leaving: false })
    let live = 0
    for (let j = toasts.count - 1; j >= 0; j--) if (!toasts.get(j).leaving && ++live > root.maxToasts) _remove(toasts.get(j).uid)
  }

  // Animate out, then drop.
  function _remove(uid) {
    for (let i = 0; i < toasts.count; i++) if (toasts.get(i).uid === uid) { toasts.setProperty(i, "leaving", true); return }
  }
  function _drop(uid) {
    for (let i = 0; i < toasts.count; i++) if (toasts.get(i).uid === uid) { toasts.remove(i); break }
    delete root._actions[uid]
  }
  function _act(uid) {
    let a = root._actions[uid]
    root._remove(uid)
    if (a && typeof a.onClick === "function") a.onClick()
  }

  ListModel { id: toasts }

  Column {
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    anchors.margins: Theme.gapXxl
    spacing: Theme.buttonGap

    move: Transition { NumberAnimation { properties: "y"; duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
    add: Transition {
      NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.durBase }
      NumberAnimation { property: "x"; from: Style.space(32); to: 0; duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease }
    }

    Repeater {
      model: toasts
      delegate: Rectangle {
        id: toast
        required property int uid
        required property string text
        required property string body
        required property string level
        required property int ttl
        required property string actionText
        required property bool leaving
        readonly property color tint: level === "info" ? Commons.Color.accent : Theme.levelColor(level)

        width: Style.space(360)
        implicitHeight: row.implicitHeight + Theme.tilePadding * 2
        radius: Theme.radius
        color: Commons.Color.notifications.background
        border.width: 1
        border.color: level === "error" ? Util.alpha(Commons.Color.urgent, 0.45) : Theme.hairlineHot

        // leaving: fade and slide back out to the right, then leave the model
        opacity: leaving ? 0 : 1
        transform: Translate { x: toast.leaving ? Style.space(24) : 0; Behavior on x { NumberAnimation { duration: Theme.durBase; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } } }
        Behavior on opacity { NumberAnimation { duration: Theme.durBase; onRunningChanged: if (!running && toast.leaving) root._drop(toast.uid) } }
        onLeavingChanged: if (leaving && Theme.durBase === 0) root._drop(toast.uid)

        HoverHandler { id: th }
        // First, so the action and close buttons on top get their own clicks. A MouseArea (not a passive
        // TapHandler), so dismissing a toast doesn't also click what's under it.
        MouseArea { anchors.fill: parent; onClicked: root._remove(toast.uid) }
        Timer { interval: toast.ttl; running: !th.hovered && !toast.leaving; onTriggered: root._remove(toast.uid) }

        RowLayout {
          id: row
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          anchors.leftMargin: Theme.tilePadding
          anchors.rightMargin: Theme.tilePadding
          spacing: Theme.gapLg

          // Centred on the text block, like the action button.
          IconBadge {
            Layout.alignment: Qt.AlignVCenter
            glyph: Model.levelGlyph(toast.level)
            tint: toast.tint
          }
          ColumnLayout {
            id: textCol
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: Theme.gapXxs
            AppText { Layout.fillWidth: true; text: toast.text; strong: toast.body !== ""; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight }
            AppText { Layout.fillWidth: true; visible: toast.body !== ""; text: toast.body; size: "small"; tone: "dim"; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight }
          }
          ActionButton {
            visible: toast.actionText !== ""
            Layout.alignment: Qt.AlignVCenter
            text: toast.actionText
            compact: true
            onClicked: root._act(toast.uid)
          }
        }
      }
    }
  }
}
