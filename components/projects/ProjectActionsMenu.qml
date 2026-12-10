import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../core"
import "../../lib/Model.js" as Model

// A project card's "More actions" menu (projects slice), opened from its ⋮ button (or `m` on the
// highlighted card). The actions are grouped in labelled sections, in two columns:
//   Build: Check build, Build .ipa, Run tests, Debug in editor     Signing: Re-sign & reinstall, Auto-renew
//   Code: Format, Lint, Packages, Open in editor, Open folder      Project: Icon, Run presets, Build settings,
//                                                                           Check settings, Remove from list
//   ProjectActionsMenu { id: menu; sections: [...]; onPicked: function(id) { … } }
// Each action is { id, label, glyph, key (the page's shortcut, shown as a keycap), disabled, busy, tip (the
// hover tooltip; says why when disabled), danger, toggle (true/false draws a switch instead of a keycap) }.
// Keys: ↑/↓ (j/k) move, ←/→ (h/l) switch column, Enter picks, Esc closes; an action's own shortcut letter
// picks it too. Picking closes the menu, except a switch row (it stays open to show the new state).
Popup {
  id: root

  // [{ title, column: 0 | 1, items: [action…] }]
  property var sections: []
  property int cursor: -1

  signal picked(string id)

  // Flat list of actions with their column, for the keyboard cursor.
  readonly property var flat: {
    let out = []
    for (let c = 0; c < 2; c++)
      for (let i = 0; i < sections.length; i++)
        if ((sections[i].column || 0) === c)
          for (let j = 0; j < sections[i].items.length; j++) {
            let a = sections[i].items[j]
            if (a.hidden) continue
            out.push(Object.assign({ column: c }, a))
          }
    return out
  }

  function indexOf(id) { for (let i = 0; i < flat.length; i++) if (flat[i].id === id) return i; return -1 }
  function activate(i) {
    let a = flat[i]
    if (!a || a.disabled || a.busy) return
    if (a.toggle === undefined) close()
    picked(a.id)
  }
  function move(step) {
    if (!flat.length) return
    let i = cursor
    for (let n = 0; n < flat.length; n++) {
      i = (i + step + flat.length) % flat.length
      if (!flat[i].disabled) { cursor = i; return }
    }
  }
  function switchColumn() {
    if (cursor < 0) { move(1); return }
    let want = flat[cursor].column === 0 ? 1 : 0
    for (let i = 0; i < flat.length; i++) if (flat[i].column === want && !flat[i].disabled) { cursor = i; return }
  }

  padding: Theme.gapMd
  margins: Theme.gapMd
  closePolicy: Popup.CloseOnPressOutsideParent | Popup.CloseOnEscape
  focus: true
  onOpened: { cursor = -1; body.forceActiveFocus() }

  enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(120) } }
  exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.dur(90) } }

  background: Rectangle {
    radius: Theme.radius
    color: Commons.Color.popups.background
    border.width: Style.normalBorderWidth
    border.color: Theme.hairlineHot
    // Clicks on the padding stop here too, never reaching the card under the menu.
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
  }

  contentItem: RowLayout {
    id: body
    spacing: Theme.gapMd
    focus: true
    Keys.onPressed: function(event) {
      let a = Model.keyAction(event)
      if (a === "down") { root.move(1); event.accepted = true }
      else if (a === "up") { root.move(-1); event.accepted = true }
      else if (a === "left" || a === "right" || event.text === "h" || event.text === "l") { root.switchColumn(); event.accepted = true }
      else if (a === "activate") { root.activate(root.cursor); event.accepted = true }
      else if (event.key === Qt.Key_Escape) { root.close(); event.accepted = true }
      else if (event.text !== "") {
        for (let i = 0; i < root.flat.length; i++)
          if (root.flat[i].key === event.text || (event.text === "B" && root.flat[i].key === "Shift+B")) {
            root.cursor = i; root.activate(i); event.accepted = true; return
          }
      }
    }

    Repeater {
      model: 2
      delegate: ColumnLayout {
        id: column
        required property int index
        Layout.alignment: Qt.AlignTop
        Layout.preferredWidth: Style.space(232)
        spacing: Theme.gapMd

        Repeater {
          model: root.sections.filter(function(s) { return (s.column || 0) === column.index })
          delegate: ColumnLayout {
            id: section
            required property var modelData
            Layout.fillWidth: true
            spacing: 0

            AppText {
              Layout.fillWidth: true
              Layout.leftMargin: Theme.controlPadXCompact
              Layout.bottomMargin: Theme.gapXs
              text: section.modelData.title
              size: "caption"
              strong: true
              tone: "faint"
            }

            Repeater {
              model: section.modelData.items.filter(function(a) { return !a.hidden })
              delegate: Rectangle {
                id: item
                required property var modelData
                readonly property int flatIndex: root.indexOf(modelData.id)
                readonly property bool isCursor: root.cursor === flatIndex
                readonly property bool usable: !modelData.disabled && !modelData.busy
                Layout.fillWidth: true
                implicitHeight: Theme.controlHeight
                radius: Theme.radiusSmall
                color: isCursor && usable ? (modelData.danger ? Util.alpha(Theme.error, 0.12) : Theme.hoverWash) : "transparent"
                Behavior on color { ColorAnimation { duration: Theme.durHover } }

                RowLayout {
                  anchors.fill: parent
                  anchors.leftMargin: Theme.controlPadXCompact
                  anchors.rightMargin: Theme.controlPadXCompact
                  spacing: Theme.gapMd
                  opacity: item.modelData.disabled ? 0.45 : 1
                  Icon {
                    Layout.alignment: Qt.AlignVCenter
                    Layout.preferredWidth: Style.font.icon
                    glyph: item.modelData.busy ? String.fromCodePoint(0xF04E6) : item.modelData.glyph
                    spinning: !!item.modelData.busy
                    size: Style.font.bodySmall
                    color: item.modelData.danger && item.isCursor ? Theme.error : (item.isCursor ? Commons.Color.foreground : Theme.dim)
                  }
                  AppText {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                    Layout.preferredWidth: 0
                    text: item.modelData.label
                    size: "small"
                    tone: item.modelData.danger && item.isCursor ? "error" : "primary"
                    elide: Text.ElideRight
                  }
                  AppSwitch {
                    Layout.alignment: Qt.AlignVCenter
                    visible: item.modelData.toggle !== undefined
                    compact: true
                    interactive: false
                    checked: !!item.modelData.toggle
                  }
                  // The page's shortcut for this action, in the same keycaps as the shortcut sheet
                  KeyCombo {
                    Layout.alignment: Qt.AlignVCenter
                    visible: !!item.modelData.key && item.modelData.toggle === undefined
                    keys: item.modelData.key || ""
                    compact: true
                    hot: item.isCursor
                  }
                }

                MouseArea {
                  id: itemMouse
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: item.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
                  onContainsMouseChanged: if (containsMouse) root.cursor = item.flatIndex
                  onClicked: root.activate(item.flatIndex)
                }
                PanelToolTip {
                  visible: itemMouse.containsMouse && !!item.modelData.tip
                  text: item.modelData.tip || ""
                  width: Math.min(implicitWidth, Style.space(320))
                }
              }
            }
          }
        }
      }
    }
  }
}
