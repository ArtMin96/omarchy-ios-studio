import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// Filter box (an AppTextField well, 28 px; `compact` 24) with a magnifier and a clear button. Esc clears, then gives
// focus back to the page (the global `/` key calls `focusField()`).
//   FilterField { id: search; placeholder: "Filter apps"; onTextChanged: list.filter = text }
//   function focusSearch() { search.focusField() }      // page hook for `/`
Item {
  id: root
  property alias text: input.text
  property string placeholder: "Search"
  property alias field: input
  readonly property bool editing: input.activeFocus
  property bool compact: false

  signal accepted(string text)
  signal cleared()

  function focusField() { input.forceActiveFocus(); input.selectAll() }
  function clear() { input.text = ""; root.cleared() }

  implicitWidth: Style.space(260)
  implicitHeight: input.implicitHeight

  AppTextField {
    id: input
    anchors.fill: parent
    compact: root.compact
    placeholderText: root.placeholder
    leadingInset: Style.font.icon + Theme.iconGap
    trailingInset: input.text !== "" ? Style.font.icon + Theme.iconGap : 0
    onAccepted: root.accepted(input.text)
    Keys.onEscapePressed: function(event) {
      if (input.text !== "") { root.clear(); event.accepted = true }
      else { input.focus = false; event.accepted = false }
    }
  }
  Icon {
    anchors.left: parent.left
    anchors.leftMargin: input.horizontalPadding
    anchors.verticalCenter: parent.verticalCenter
    width: Style.font.icon
    glyph: Model.Glyph.search
    size: root.compact ? Style.font.bodySmall : Style.font.icon
    color: input.activeFocus ? Commons.Color.accent : Theme.faint
  }
  Icon {
    visible: input.text !== ""
    anchors.right: parent.right
    anchors.rightMargin: input.horizontalPadding
    anchors.verticalCenter: parent.verticalCenter
    width: Style.font.icon
    glyph: Model.Glyph.close
    size: root.compact ? Style.font.bodySmall : Style.font.icon
    color: clearHover.hovered ? Commons.Color.foreground : Theme.faint
    HoverHandler { id: clearHover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: root.clear() }
  }
}
