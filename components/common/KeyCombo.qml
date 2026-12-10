import QtQuick
import qs.Commons
import qs.Commons as Commons

// A shortcut as keycaps, from the text Model.SHORTCUTS uses:
//   "Ctrl+Tab"   one combo: caps joined by a faint "+" (also "Ctrl Tab": a modifier joins the next key)
//   "j k"        keys side by side (a pair: j down, k up)
//   "n  a"       two spaces, or " / ": alternatives, with a faint "/" between them
//   "1 – 8"      a range: a faint "–" between the caps
// Given a `width` too narrow for everything on one line, the alternatives stack: one per line, each starting
// at the left edge, without the "/" (widestAlternative is the narrowest width that never cuts one).
//   KeyCombo { keys: "Ctrl+Shift+Tab"; compact: true }
Item {
  id: root
  property string keys: ""
  property bool compact: false
  property bool hot: false
  readonly property var alternatives: parse(root.keys)
  property real widestAlternative: 0
  // Stacked when the one-line form doesn't fit the given width (the one-line row is always measured, so
  // the choice never feeds back into itself).
  readonly property bool stacked: root.width > 0 && line.implicitWidth > root.width + 0.5 && root.alternatives.length > 1
  implicitWidth: line.implicitWidth
  implicitHeight: stacked ? stack.implicitHeight : line.implicitHeight

  readonly property var _mods: ({ "Ctrl": 1, "Shift": 1, "Alt": 1, "Super": 1 })

  // [[{ kind: "key" | "plus" | "or" | "range", text }]], one list per alternative
  function parse(s) {
    let out = []
    let alts = String(s || "").trim().split(/\s{2,}|\s+\/\s+/)
    for (let a = 0; a < alts.length; a++) {
      let cur = []
      if (a > 0) cur.push({ kind: "or", text: "/" })
      let toks = alts[a].trim().split(/\s+/)
      for (let i = 0; i < toks.length; i++) {
        let t = toks[i]
        if (t === "") continue
        if (t === "–" || t === "-" || t === "—") { cur.push({ kind: "range", text: "–" }); continue }
        // "Ctrl+Tab" (but a lone "+" is the plus key)
        let parts = t.length > 1 ? t.split("+").filter(function(p) { return p !== "" }) : [t]
        for (let p = 0; p < parts.length; p++) {
          if (p > 0) cur.push({ kind: "plus", text: "+" })
          cur.push({ kind: "key", text: parts[p] })
        }
        // "Ctrl Tab": a modifier joins the key after it
        if (root._mods[parts[parts.length - 1]] && i + 1 < toks.length) cur.push({ kind: "plus", text: "+" })
      }
      if (cur.length) out.push(cur)
    }
    return out
  }

  // A part: a keycap, or a faint "+", "/" or "–".
  property Component _part: Component {
    Item {
      id: part
      property var modelData: parent ? parent.partData : null
      readonly property bool isKey: !!modelData && modelData.kind === "key"
      implicitWidth: isKey ? cap.implicitWidth : sep.implicitWidth
      implicitHeight: cap.implicitHeight
      Keycap { id: cap; visible: part.isKey; text: part.isKey ? part.modelData.text : ""; compact: root.compact; hot: root.hot }
      AppText { id: sep; visible: !part.isKey; anchors.centerIn: parent; text: part.modelData ? part.modelData.text : ""; size: "caption"; tone: "faint" }
    }
  }

  // Everything on one line, "/" between the alternatives.
  Row {
    id: line
    opacity: root.stacked ? 0 : 1
    spacing: Theme.gapXs
    Repeater {
      model: root.alternatives
      delegate: Row {
        required property var modelData
        spacing: Theme.gapXs
        Repeater { model: parent.modelData; delegate: Loader { required property var modelData; readonly property var partData: modelData; sourceComponent: root._part } }
      }
    }
  }

  // One alternative per line, no "/".
  Column {
    id: stack
    opacity: root.stacked ? 1 : 0
    spacing: Theme.gapXs
    Repeater {
      model: root.alternatives
      delegate: Row {
        required property var modelData
        spacing: Theme.gapXs
        onImplicitWidthChanged: if (implicitWidth > root.widestAlternative) root.widestAlternative = implicitWidth
        Repeater { model: parent.modelData.filter(function(x) { return x.kind !== "or" }); delegate: Loader { required property var modelData; readonly property var partData: modelData; sourceComponent: root._part } }
      }
    }
  }
}
