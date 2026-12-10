import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// Preference row: title + description on the left, the control on the right.
//   SettingRow {
//     title: "Notifications"; description: "Tell me when a build finishes while I'm in another window."
//     AppSwitch { checked: app.settings.notifications; onToggled: app.setSetting("notifications", !checked) }
//   }
// `note` adds a coloured line under the description (level: ok/warn/error/info).
// Use AppSwitch / AppSelect / AppTextField for the control (the kit ones are square when rounding is off).
Item {
  id: root
  property string title: ""
  property string description: ""
  property string glyph: ""
  property string note: ""
  property string noteLevel: "info"
  property bool separator: true
  default property alias control: slot.data

  Layout.fillWidth: true
  // The last visible row of a group drops its bottom margin, so it doesn't stack with the card's padding.
  // (The top margin stays: cards of SettingRows use `spacing: 0`, so it is the header → first row gap.)
  readonly property bool _first: _edge(true)
  readonly property bool _last: _edge(false)
  function _edge(first) {
    const c = parent ? parent.children : []
    for (let i = first ? 0 : c.length - 1; first ? i < c.length : i >= 0; i += first ? 1 : -1) {
      if (c[i].visible && !String(c[i]).startsWith("QQuickRepeater")) return c[i] === root
    }
    return false
  }
  readonly property real _top: Theme.gapLg
  readonly property real _bottom: _last ? 0 : Theme.gapLg
  implicitHeight: row.implicitHeight + _top + _bottom

  readonly property real _ringInset: {
    var c = slot.children
    for (var i = c.length - 1; i >= 0; i--) {
      if (!c[i].visible) continue
      return c[i].cursorRing === true && c[i].cursorPad > 0 ? c[i].cursorPad : 0
    }
    return 0
  }
  implicitWidth: Style.space(520)

  Rectangle {
    visible: root.separator && !root._first
    anchors.top: parent.top
    width: parent.width
    height: Style.spacing.hairline
    color: Theme.hairline
  }

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.topMargin: root._top
    anchors.bottomMargin: root._bottom
    spacing: Theme.gapXl

    Icon { visible: root.glyph !== ""; glyph: root.glyph; color: Theme.dim; Layout.alignment: Qt.AlignTop; Layout.topMargin: Style.spacing.xxs }
    ColumnLayout {
      Layout.fillWidth: true
      spacing: Theme.gapXs
      AppText { Layout.fillWidth: true; text: root.title; strong: true; wrapMode: Text.Wrap }
      AppText { Layout.fillWidth: true; visible: root.description !== ""; text: root.description; size: "small"; tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.2 }
      AppText { Layout.fillWidth: true; visible: root.note !== ""; text: root.note; size: "small"; tone: root.noteLevel === "info" ? "accent" : root.noteLevel; wrapMode: Text.Wrap }
    }
    // A switch keeps clear space around its track for the keyboard-cursor ring; pull it out
    // so the track lines up with the fields and buttons in the rows around it.
    Row { id: slot; spacing: Theme.buttonGap; Layout.alignment: Qt.AlignVCenter; Layout.rightMargin: -root._ringInset }
  }
}
