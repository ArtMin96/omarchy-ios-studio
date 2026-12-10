import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Explains the "one certificate per computer" hazard of using the same Apple ID on
// two computers. Used on AccountPage; the projects slice can show it next to xtool's
// revoke prompt.   AccountRevokeWarning { Layout.fillWidth: true; compact: true }
Rectangle {
  id: root
  property bool compact: false
  property bool expanded: !compact

  // an alert: warn wash, the card radius and the card padding, so its edges match the cards around it
  radius: Theme.radius
  color: Theme.tintFill(Theme.warn)
  border.width: Style.normalBorderWidth
  border.color: Theme.tintBorder(Theme.warn)
  implicitHeight: col.implicitHeight + Theme.cardPadding * 2

  ColumnLayout {
    id: col
    anchors.fill: parent
    anchors.margins: Theme.cardPadding
    spacing: Theme.gapSm

    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapMd
      IconBadge { glyph: Model.Glyph.warn; tint: Theme.warn; size: Theme.controlHeightCompact }
      AppText { Layout.fillWidth: true; Layout.preferredWidth: 0; text: "Using this Apple ID on another computer?"; strong: true; wrapMode: Text.Wrap }
      ActionButton {
        visible: root.compact
        text: root.expanded ? "Less" : "What happens"
        glyph: root.expanded ? Model.Glyph.chevronUp : Model.Glyph.chevronDown
        kind: "secondary"; compact: true
        onClicked: root.expanded = !root.expanded
      }
    }
    // the body starts under the title, past the badge
    ColumnLayout {
      Layout.fillWidth: true
      Layout.leftMargin: Theme.controlHeightCompact + Theme.gapMd
      visible: root.expanded
      spacing: Theme.gapSm
      AppText {
        Layout.fillWidth: true
        text: "Each computer needs its own signing certificate, and the secret part of it never leaves the computer that made it. "
            + "When you build on a new computer, iOS Studio asks before replacing the old certificate."
        tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.15; size: "small"
      }
      AppText {
        Layout.fillWidth: true
        text: "If you replace it, apps you installed from the other computer stop opening until you install them again from here. "
            + "If you're not sure, choose “Don't revoke”: nothing changes."
        tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.15; size: "small"
      }
    }
  }
}
