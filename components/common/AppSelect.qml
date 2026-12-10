import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// The app's single-select dropdown, a drop-in for qs.Ui Dropdown (same API) drawn like AppTextField: a rounded
// well at the button height (28; `compact` 24) with a chevron that turns when open, hover and focus states, and a
// rounded popup whose chosen row is accent-tinted with a check.
//   AppSelect { Layout.preferredWidth: Style.space(220); showLabel: false
//               options: [{ value: "auto", label: "First connected" }, …]; value: v; onChanged: function(v) { … } }
// options: string[] or [{ value, label, glyph? }]. `label` + `showLabel` put a small caption above it.
// Keyboard: Tab focuses, Enter/Space/↓/j opens, ↑/↓/j/k walk, Enter picks, Esc closes.
Item {
  id: root
  property string label: ""
  property string value: ""
  property var options: []
  property bool showLabel: true
  property bool hasCursor: false
  property bool compact: false
  property int rowHeight: compact ? Theme.controlHeightCompact : Theme.controlHeight
  property int popupRowHeight: Theme.controlHeight
  property string placeholder: ""
  readonly property bool popupOpen: popup.opened

  function open() { popup.open() }
  function close() { popup.close() }
  function toggle() { popup.opened ? popup.close() : popup.open() }
  function optionValue(o) { return (o && typeof o === "object") ? String(o.value) : String(o) }
  function optionLabel(o) { return (o && typeof o === "object") ? String(o.label) : String(o) }
  function optionGlyph(o) { return (o && typeof o === "object" && o.glyph) ? String(o.glyph) : "" }
  function indexOfValue(v) {
    for (let i = 0; i < options.length; i++) if (optionValue(options[i]) === v) return i
    return -1
  }
  readonly property int currentIndex: indexOfValue(value)

  signal changed(string value)
  signal hovered(bool isHovered)

  implicitWidth: Style.space(220)
  implicitHeight: showLabel && label !== "" ? rowHeight + caption.implicitHeight + Theme.gapXs : rowHeight
  opacity: enabled ? 1 : 0.45

  PointerMoveGate { id: pointerGate; referenceItem: list }

  ColumnLayout {
    anchors.fill: parent
    spacing: Theme.gapXs
    AppText { id: caption; visible: root.showLabel && root.label !== ""; text: root.label; size: "caption"; strong: true; tone: "dim" }

    Item {
      id: trigger
      Layout.fillWidth: true
      Layout.preferredHeight: root.rowHeight
      activeFocusOnTab: true
      readonly property bool hot: hover.hovered || root.hasCursor || popup.opened

      Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space
            || event.key === Qt.Key_Down || event.text === "j") { root.toggle(); event.accepted = true }
        else if (event.key === Qt.Key_Escape && popup.opened) { popup.close(); event.accepted = true }
      }

      Rectangle {   // focus ring
        anchors.fill: parent
        anchors.margins: -Style.space(3)
        radius: Theme.radiusSmall + Style.space(3)
        color: "transparent"
        border.width: Style.space(2)
        border.color: Util.alpha(Commons.Color.accent, 0.22)
        visible: trigger.activeFocus && !popup.opened
      }
      Rectangle {
        anchors.fill: parent
        radius: Theme.radiusSmall
        color: trigger.hot ? Theme.surfaceHover : Theme.trackSubtle
        border.width: Style.normalBorderWidth
        border.color: trigger.activeFocus || popup.opened ? Util.alpha(Commons.Color.accent, 0.6)
                    : trigger.hot ? Theme.hairlineHot : Util.alpha(Commons.Color.foreground, 0.12)
        Behavior on color { ColorAnimation { duration: Theme.durHover } }
        Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
      }
      RowLayout {
        anchors.fill: parent
        anchors.leftMargin: root.compact ? Theme.controlPadXCompact : Theme.controlPadX
        anchors.rightMargin: root.compact ? Theme.gapMd : Theme.controlPadXCompact
        spacing: Theme.iconGap
        Icon {
          readonly property string g: root.currentIndex >= 0 ? root.optionGlyph(root.options[root.currentIndex]) : ""
          visible: g !== ""
          glyph: g
          size: Style.font.bodySmall
          color: Theme.dim
        }
        AppText {
          Layout.fillWidth: true
          text: root.currentIndex >= 0 ? root.optionLabel(root.options[root.currentIndex]) : (root.value !== "" ? root.value : root.placeholder)
          tone: root.currentIndex < 0 && root.value === "" ? "faint" : "primary"
          size: root.compact ? "small" : "body"
          elide: Text.ElideRight
        }
        Icon {
          glyph: Model.Glyph.chevronDown
          size: Style.font.bodySmall
          color: trigger.hot ? Commons.Color.foreground : Theme.dim
          rotation: popup.opened ? 180 : 0
          Behavior on rotation { NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }
        }
      }
      HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor; onHoveredChanged: root.hovered(hovered) }
      TapHandler { onTapped: { trigger.forceActiveFocus(); root.toggle() } }

      Popup {
        id: popup
        y: trigger.height + Theme.gapXs
        width: trigger.width
        padding: Theme.gapXs
        closePolicy: Popup.CloseOnPressOutsideParent | Popup.CloseOnEscape
        focus: true
        implicitHeight: Math.min(root.options.length, 8) * root.popupRowHeight + Math.max(0, Math.min(root.options.length, 8) - 1) * Theme.gapXxs + padding * 2
        background: Rectangle {
          radius: Theme.radius
          color: Commons.Color.popups.background
          border.width: Style.normalBorderWidth
          border.color: Theme.hairlineHot
        }
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(120) } }
        exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.dur(90) } }
        onOpened: {
          pointerGate.reset()
          list.currentIndex = Math.max(0, root.currentIndex)
          list.positionViewAtIndex(list.currentIndex, ListView.Contain)
          list.forceActiveFocus()
        }
        onClosed: trigger.forceActiveFocus()

        contentItem: ListView {
          id: list
          implicitHeight: contentHeight
          clip: true
          spacing: Theme.gapXxs
          boundsBehavior: Flickable.StopAtBounds
          model: root.options
          currentIndex: -1
          ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
          WheelScroll { flickable: list; stepHeight: root.popupRowHeight; gate: pointerGate }
          Keys.priority: Keys.BeforeItem
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Escape) { popup.close(); event.accepted = true }
            else if (event.key === Qt.Key_Down || event.text === "j") { pointerGate.reset(); list.currentIndex = Math.min(root.options.length - 1, list.currentIndex + 1); event.accepted = true }
            else if (event.key === Qt.Key_Up || event.text === "k") { pointerGate.reset(); list.currentIndex = Math.max(0, list.currentIndex - 1); event.accepted = true }
            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) { list.pick(list.currentIndex); event.accepted = true }
          }
          function pick(i) {
            if (i < 0 || i >= root.options.length) return
            const v = root.optionValue(root.options[i])
            root.value = v
            root.changed(v)
            popup.close()
          }
          delegate: Rectangle {
            id: opt
            required property var modelData
            required property int index
            readonly property bool chosen: index === root.currentIndex
            width: list.width
            height: root.popupRowHeight
            radius: Theme.radiusSmall - Style.space(2)
            color: index === list.currentIndex ? Theme.hoverWash : (chosen ? Util.alpha(Commons.Color.accent, 0.1) : "transparent")
            RowLayout {
              anchors.fill: parent
              anchors.leftMargin: Theme.gapMd
              anchors.rightMargin: Theme.gapMd
              spacing: Theme.iconGap
              Icon { visible: root.optionGlyph(opt.modelData) !== ""; glyph: root.optionGlyph(opt.modelData); size: Style.font.bodySmall; color: opt.chosen ? Commons.Color.accent : Theme.dim }
              AppText { Layout.fillWidth: true; text: root.optionLabel(opt.modelData); strong: opt.chosen; elide: Text.ElideRight }
              Icon { visible: opt.chosen; glyph: Model.Glyph.check; size: Style.font.bodySmall; color: Commons.Color.accent }
            }
            MouseArea {
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              onPositionChanged: function(mouse) { if (pointerGate.moved(opt, mouse)) list.currentIndex = opt.index }
              onClicked: list.pick(opt.index)
            }
          }
        }
      }
    }
  }
}
