import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Provisioning profiles installed on the iPhone (read-only). Free-team profiles last 7 days.
ColumnLayout {
  id: root
  required property var app
  readonly property var svc: app.device
  readonly property var active: svc.profiles.filter(function(p) { return !p.expired })
  readonly property var expired: svc.profiles.filter(function(p) { return p.expired })
  property bool showExpired: false

  spacing: Theme.pageGap

  AppText {
    Layout.fillWidth: true
    wrapMode: Text.Wrap
    tone: "dim"
    text: "A provisioning profile lets one of your apps run on this iPhone. With a free Apple ID each one lasts 7 days: when it runs out the app stops opening until you run it again from Projects."
  }

  // nothing at all before the first load (not connected yet), like the other tabs' quiet idle state
  StateView {
    Layout.fillWidth: true
    visible: root.svc.profilesResource.status !== "idle"
    app: root.app; resource: root.svc.profilesResource
    errorTitle: "Couldn't read the profiles"
    emptyGlyph: Model.Glyph.signature; emptyTitle: "No profiles on this iPhone"
    emptyText: "They're installed automatically when you run one of your apps from Projects."
    contentSpacing: Theme.pageGap

    Card {
      Layout.fillWidth: true
      visible: root.active.length > 0
      title: "Active"
      badge: root.active.length
      contentSpacing: Theme.gapMd
      actions: [ IconButton { glyph: Model.Glyph.refresh; tooltip: "Reload"; busy: root.svc.profilesResource.busy; onClicked: root.svc.refreshProfiles() } ]
      Repeater {
        model: root.active
        delegate: profileRow
      }
    }

    Card {
      Layout.fillWidth: true
      visible: root.expired.length > 0
      title: "Expired"
      badge: root.expired.length
      badgeLevel: "warn"
      contentSpacing: Theme.gapMd
      collapsible: true
      expanded: root.showExpired
      onToggled: function(e) { root.showExpired = e }
      Repeater {
        model: root.showExpired ? root.expired : []
        delegate: profileRow
      }
    }
  }

  Component {
    id: profileRow
    ListRow {
      id: prow
      required property var modelData
      readonly property var exp: Model.expiryStatus(modelData.expires)
      Layout.fillWidth: true
      bleed: true   // the badge and the actions on the card's content edges
      glyph: Model.Glyph.signature
      glyphBadge: true
      glyphColor: Theme.levelColor(exp.level)
      title: {
        var id = modelData.appId || ""
        var dot = id.indexOf(".")
        return dot > 0 ? id.substring(dot + 1) : (modelData.name || id)
      }
      subtitle: "Installed " + Model.relativeTime(modelData.created) + " · " + (modelData.teamName ? modelData.teamName + " · " : "") + "Team " + modelData.team
      trailing: [
        Row {
          spacing: Theme.buttonGap
          anchors.verticalCenter: parent ? parent.verticalCenter : undefined
          StatusPill { level: prow.exp.level; dot: true; compact: true; text: prow.exp.text; anchors.verticalCenter: parent.verticalCenter }
          IconButton {
            anchors.verticalCenter: parent.verticalCenter
            glyph: Model.Glyph.copy; tooltip: "Copy profile UUID"
            opacity: prow.hot ? 1 : 0
            enabled: opacity > 0.01
            Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
            onClicked: root.app.copyText(prow.modelData.uuid, "the profile UUID")
          }
        }
      ]
    }
  }
}
