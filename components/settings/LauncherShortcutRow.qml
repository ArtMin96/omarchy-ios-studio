import QtQuick
import Quickshell
import qs.Commons
import "../common"
import "../../lib/Model.js" as Model

// Settings › Desktop integration › Launcher shortcut: the key combo that opens iOS Studio, picked by pressing it.
//   LauncherShortcutRow { app: page.app; status: page.integration ? page.integration.keybinding : null
//                         onChanged: page.refresh() }
// status = `app status`.keybinding: { enabled, key, label, combo, conflict, suggested, suggestedLabel, suggestedCombo }.
// Click the key box (or press Enter on it), press the combo: `app key-check` says whether Omarchy or you already use
// it; Save writes it with `app keybinding --enabled true --key …`, Remove with `--enabled false`. Esc cancels.
// While capturing, a Wayland shortcuts inhibitor (Quickshell ≥ 0.2, when the compositor offers it) lets combos
// Hyprland already binds reach the box, so a taken one is named instead of run.
SettingRow {
  id: root

  property var app: null
  property var status: null

  signal changed()

  // idle | capturing | checking | ready (a free pick to save) | taken | invalid | saving
  property string state_: "idle"
  property string heldCombo: ""                 // modifiers held while capturing: "Super+Alt"
  property var pick: null                       // `app key-check` answer for the pressed combo
  readonly property bool enabledNow: !!status && status.enabled === true
  readonly property bool capturing: state_ === "capturing"
  readonly property bool pending: pick !== null && state_ !== "idle" && state_ !== "capturing"
  readonly property string shownCombo: capturing ? heldCombo
                                     : state_ === "invalid" ? ""
                                     : pending && pick.combo ? pick.combo
                                     : status ? (enabledNow ? status.combo : status.suggestedCombo) || "" : ""

  title: "Launcher shortcut"
  description: enabledNow ? "Opens iOS Studio from anywhere. Click the keys to change them."
                          : "Pick keys that open iOS Studio from anywhere. They're added to your Hyprland key bindings."
  note: {
    if (capturing) return "Press the keys you want, starting with Super. Esc cancels."
    if (state_ === "taken") return pick.label + " is already used for “" + pick.conflict + "”. Press other keys."
    if (state_ === "invalid") return pick.problem
    if (state_ === "ready") return pick.label + " is free."
    if (!status) return ""
    if (enabledNow && status.conflict) return status.label + " is also used for “" + status.conflict + "”, so both run. Pick other keys."
    if (!enabledNow && status.conflict) return status.label + " is already used for “" + status.conflict + "”. Pick other keys."
    if (!enabledNow) return status.suggestedLabel + " is free. Add it, or click the keys to pick others."
    return ""
  }
  noteLevel: state_ === "taken" || state_ === "invalid" || (status && status.conflict && state_ === "idle") ? "warn"
           : state_ === "ready" ? "ok" : "info"

  // ---- capture
  function startCapture() {
    if (!status || state_ === "saving") return
    pick = null
    heldCombo = ""
    state_ = "capturing"
    keyBox.forceActiveFocus()
  }
  function cancel() {
    pick = null
    heldCombo = ""
    state_ = "idle"
  }
  function _mods(m) {
    var out = []
    if (m & Qt.MetaModifier) out.push("Super")
    if (m & Qt.ControlModifier) out.push("Ctrl")
    if (m & Qt.AltModifier) out.push("Alt")
    if (m & Qt.ShiftModifier) out.push("Shift")
    return out
  }
  // xkb keycodes (Wayland's nativeScanCode) of the US digits and punctuation, for when Shift changes the symbol.
  readonly property var _codes: ({ 10: "1", 11: "2", 12: "3", 13: "4", 14: "5", 15: "6", 16: "7", 17: "8", 18: "9", 19: "0",
                                   20: "minus", 21: "equal", 34: "bracketleft", 35: "bracketright", 47: "semicolon",
                                   48: "apostrophe", 49: "grave", 51: "backslash", 59: "comma", 60: "period", 61: "slash" })
  // The Hyprland name of a pressed key, "" for a modifier alone, null for a key a shortcut can't use.
  function keyName(event) {
    var k = event.key
    if (k === Qt.Key_Meta || k === Qt.Key_Super_L || k === Qt.Key_Super_R || k === Qt.Key_Control || k === Qt.Key_Alt
        || k === Qt.Key_Shift || k === Qt.Key_AltGr || k === Qt.Key_Hyper_L || k === Qt.Key_Hyper_R) return ""
    if (k >= Qt.Key_A && k <= Qt.Key_Z) return String.fromCharCode(k)
    if (k >= Qt.Key_F1 && k <= Qt.Key_F24) return "F" + (k - Qt.Key_F1 + 1)
    if (root._codes[event.nativeScanCode] !== undefined) return root._codes[event.nativeScanCode]
    if (k >= Qt.Key_0 && k <= Qt.Key_9) return String.fromCharCode(k)
    var named = {}
    named[Qt.Key_Return] = "RETURN"; named[Qt.Key_Enter] = "RETURN"; named[Qt.Key_Space] = "SPACE"
    named[Qt.Key_Tab] = "TAB"; named[Qt.Key_Backtab] = "TAB"; named[Qt.Key_Backspace] = "BACKSPACE"
    named[Qt.Key_Delete] = "DELETE"; named[Qt.Key_Insert] = "INSERT"; named[Qt.Key_Home] = "HOME"; named[Qt.Key_End] = "END"
    named[Qt.Key_PageUp] = "PRIOR"; named[Qt.Key_PageDown] = "NEXT"; named[Qt.Key_Up] = "UP"; named[Qt.Key_Down] = "DOWN"
    named[Qt.Key_Left] = "LEFT"; named[Qt.Key_Right] = "RIGHT"; named[Qt.Key_Comma] = "comma"; named[Qt.Key_Period] = "period"
    named[Qt.Key_Slash] = "slash"; named[Qt.Key_Backslash] = "backslash"; named[Qt.Key_Semicolon] = "semicolon"
    named[Qt.Key_Apostrophe] = "apostrophe"; named[Qt.Key_QuoteLeft] = "grave"; named[Qt.Key_Minus] = "minus"
    named[Qt.Key_Equal] = "equal"; named[Qt.Key_BracketLeft] = "bracketleft"; named[Qt.Key_BracketRight] = "bracketright"
    return named[k] !== undefined ? named[k] : null
  }
  function pressed(event) {
    var mods = root._mods(event.modifiers)
    if (event.key === Qt.Key_Escape && mods.length === 0) { cancel(); return }
    var name = keyName(event)
    if (name === "") { heldCombo = mods.join("+"); return }          // a modifier alone: show what's held so far
    if (name === null) {
      pick = { key: "", label: mods.concat([event.text || "that key"]).join(" + "), combo: "", conflict: "",
               problem: "iOS Studio can't use that key for the shortcut. Pick a letter, a digit or an F key." }
      state_ = "invalid"
      return
    }
    check(mods.concat([name]).join(" + "))
  }
  function check(spec) {
    state_ = "checking"
    pick = { key: "", label: spec, combo: spec.replace(/ \+ /g, "+"), conflict: "", problem: "" }
    root.app.cli.call(["app", "key-check", "--key", spec], "",
      function(d) {
        if (root.state_ !== "checking") return
        root.pick = d
        root.state_ = d.problem ? "invalid" : d.conflict ? "taken" : (root.enabledNow && d.key === root.status.key) ? "idle" : "ready"
        if (root.state_ === "idle") root.pick = null
      },
      function(e) { if (root.state_ === "checking") { root.cancel(); root.app.toastError(e, "Couldn't check the shortcut") } })
  }

  // ---- save / remove
  function save(spec) {
    state_ = "saving"
    root.app.cli.call(["app", "keybinding", "--enabled", "true", "--key", spec], "",
      function(d) { root.cancel(); root.app.toast((d.label || "The shortcut") + " now opens iOS Studio", "ok"); root.changed() },
      function(e) { root.cancel(); root.app.toastError(e); root.changed() })
  }
  function remove() {
    state_ = "saving"
    root.app.cli.call(["app", "keybinding", "--enabled", "false"], "",
      function(d) { root.cancel(); root.app.toast("Shortcut removed", "ok"); root.changed() },
      function(e) { root.cancel(); root.app.toastError(e); root.changed() })
  }

  // Hyprland runs the combos it binds before the app sees them; while capturing, ask it not to (feature-detected:
  // an older Quickshell without ShortcutInhibitor just captures free combos).
  property var _inhibitor: null
  Component.onCompleted: {
    try {
      root._inhibitor = Qt.createQmlObject("import Quickshell.Wayland; ShortcutInhibitor { enabled: false }", root, "inhibitor")
      root._inhibitor.window = Qt.binding(function() { return root.QsWindow.window })
      root._inhibitor.enabled = Qt.binding(function() { return root.capturing && keyBox.activeFocus })
    } catch (e) {
      root._inhibitor = null
    }
  }

  // ---- the control: key box, then one or two buttons
  Rectangle {
    id: keyBox
    anchors.verticalCenter: parent.verticalCenter
    width: Math.max(Style.space(176), combo.implicitWidth + Theme.controlPadX * 2)
    height: Theme.controlHeight
    radius: Theme.radiusSmall
    activeFocusOnTab: true
    readonly property bool hot: boxMouse.containsMouse || activeFocus
    color: root.capturing ? Theme.tintFill(Theme.accent, false) : boxMouse.containsMouse ? Theme.surfaceHover : Theme.trackSubtle
    border.width: Style.normalBorderWidth
    border.color: root.capturing || activeFocus ? Theme.hotBorder(Theme.accent)
                : root.state_ === "taken" || root.state_ === "invalid" ? Theme.tintBorder(Theme.levelColor("warn"), true)
                : hot ? Theme.hairlineHot : Theme.hairline
    opacity: root.status ? 1 : 0.6
    Behavior on color { ColorAnimation { duration: Theme.durHover } }
    Behavior on border.color { ColorAnimation { duration: Theme.durHover } }

    KeyCombo {
      id: combo
      anchors.centerIn: parent
      visible: root.shownCombo !== ""
      keys: root.shownCombo
      compact: true
      hot: keyBox.hot
      opacity: !root.enabledNow && !root.pending && !root.capturing ? 0.7 : 1
    }
    AppText {
      anchors.centerIn: parent
      visible: root.shownCombo === ""
      width: parent.width - Theme.controlPadX * 2
      horizontalAlignment: Text.AlignHCenter
      elide: Text.ElideRight
      text: root.capturing ? "Press keys…" : root.state_ === "invalid" ? root.pick.label : "Not set"
      size: "small"
      tone: root.capturing ? "accent" : root.state_ === "invalid" ? "warn" : "faint"
    }

    MouseArea {
      id: boxMouse
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: root.status ? Qt.PointingHandCursor : Qt.ArrowCursor
      onClicked: root.capturing ? root.cancel() : root.startCapture()
    }

    Keys.onPressed: function(event) {
      event.accepted = true
      if (root.capturing) { root.pressed(event); return }
      if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) root.startCapture()
      else if (event.key === Qt.Key_Escape && root.pending) root.cancel()
      else event.accepted = false
    }
    Keys.onReleased: function(event) {
      if (!root.capturing) return
      event.accepted = true
      if (root.keyName(event) === "") root.heldCombo = root._mods(event.modifiers).join("+")
    }
    onActiveFocusChanged: if (!activeFocus && root.capturing) root.cancel()
  }

  // Pending pick: Save (when free) and Cancel. Otherwise: Add the suggestion, or Remove the saved one.
  ActionButton {
    anchors.verticalCenter: parent.verticalCenter
    visible: root.state_ === "ready" || (root.state_ === "saving" && root.pick !== null)
    text: "Save"
    kind: "primary"
    busy: root.state_ === "saving"
    onClicked: root.save(root.pick.key)
  }
  ActionButton {
    anchors.verticalCenter: parent.verticalCenter
    visible: root.capturing || root.state_ === "checking" || root.state_ === "taken" || root.state_ === "invalid" || root.state_ === "ready"
    text: "Cancel"
    onClicked: root.cancel()
  }
  ActionButton {
    anchors.verticalCenter: parent.verticalCenter
    visible: !root.enabledNow && (root.state_ === "idle" || (root.state_ === "saving" && root.pick === null))
    text: "Add"
    glyph: Model.Glyph.plus
    disabled: !root.status || !!root.status.conflict
    tooltip: root.status && root.status.conflict ? "Already used; click the keys to pick others" : ""
    busy: root.state_ === "saving"
    onClicked: root.save(root.status.suggested)
  }
  ActionButton {
    anchors.verticalCenter: parent.verticalCenter
    visible: root.enabledNow && (root.state_ === "idle" || (root.state_ === "saving" && root.pick === null))
    text: "Remove"
    glyph: Model.Glyph.trash
    busy: root.state_ === "saving"
    onClicked: root.remove()
  }
}
