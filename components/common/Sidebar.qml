import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// App navigation (scaffold-internal). Badges come from each service's `summary`:
// summary.badge (short text) or summary.level ("warn"/"error" → dot). summary.quiet draws the badge dim
// (a count that isn't a problem, e.g. toolchain updates; summary.tip is its tooltip); compact mode shows a dim dot.
// While a watch (compile on save, app.watch) runs, Projects also shows a small eye: faint while
// watching, accent while compiling, red after a failed compile; its tooltip names the project.
Rectangle {
  id: root
  property var app: null
  property string current: "home"
  // Icons only (narrow / tiled windows): labels become tooltips, badges become dots.
  property bool compact: false
  signal selected(string key)

  color: Util.alpha(Commons.Color.foreground, Theme.isDark ? 0.025 : 0.04)
  implicitWidth: compact ? Style.space(60) : Style.space(212)

  Rectangle { anchors.right: parent.right; width: Style.spacing.hairline; height: parent.height; color: Theme.hairline }

  // Shared by the item rows (an item is a rounded tile: accent tint when current, a wash on hover).
  readonly property int itemHeight: compact ? Style.space(40) : Style.space(36)

  ColumnLayout {
    anchors.fill: parent
    anchors.topMargin: Style.spacing.huge + Style.spacing.md
    anchors.bottomMargin: Style.spacing.xxl
    anchors.leftMargin: root.compact ? Style.spacing.md : Style.spacing.xl
    anchors.rightMargin: (root.compact ? Style.spacing.md : Style.spacing.xl) + Style.spacing.hairline
    spacing: Style.space(3)

    // wordmark
    RowLayout {
      Layout.leftMargin: root.compact ? 0 : Style.space(4)
      Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignLeft
      Layout.fillWidth: !root.compact
      Layout.bottomMargin: Style.spacing.huge + Style.spacing.md
      spacing: Style.spacing.lg
      Rectangle {
        implicitWidth: Style.space(32)
        implicitHeight: implicitWidth
        radius: Theme.radiusSmall + Style.space(2)
        color: Util.alpha(Commons.Color.accent, 0.16)
        border.width: Style.normalBorderWidth
        border.color: Util.alpha(Commons.Color.accent, 0.5)
        Icon { anchors.centerIn: parent; glyph: Model.Glyph.phone; color: Commons.Color.accent; size: Style.font.heading }
      }
      ColumnLayout {
        visible: !root.compact
        spacing: 0
        AppText { text: "iOS Studio"; size: "title"; strong: true }
        AppText { text: "for Omarchy"; size: "caption"; tone: "inherit"; color: Util.alpha(Commons.Color.foreground, 0.38) }
      }
    }

    Repeater {
      model: Model.PAGES
      delegate: Item {
        id: item
        required property var modelData
        required property int index
        readonly property bool isCurrent: root.current === modelData.key
        readonly property var svc: root.app && modelData.service ? root.app[modelData.service] : null
        readonly property var summary: svc && svc.summary ? svc.summary : null
        readonly property string level: summary && summary.level ? String(summary.level) : ""
        readonly property string badge: summary && summary.badge ? String(summary.badge) : ""
        readonly property bool quietBadge: badge !== "" && !!(summary && summary.quiet)
        readonly property bool busy: svc ? svc.status === "loading" : false
        readonly property var watchState: modelData.key === "projects" && root.app && root.app.watch ? root.app.watch.current : null
        // A failed compile on save already turns the eye red: no second red marker for it.
        readonly property bool hideBadgeForWatch: item.watchState !== null && item.summary !== null && item.summary.title === "Last build failed"
        readonly property color watchTint: {
          var w = item.watchState
          if (!w) return Theme.faint
          if (w.state === "compiling" || w.state === "starting" || w.state === "running") return Commons.Color.accent
          if (w.last && !w.last.ok) return Commons.Color.urgent
          return Theme.faint
        }
        readonly property string watchTip: {
          var w = item.watchState
          if (!w || !root.app) return ""
          var l = root.app.watch.label(w)
          return "Watching " + w.name + (l ? " · " + l.text.replace(/^Watching · /, "").replace(/^Watching for changes$/, "no changes yet") : "")
        }

        Layout.fillWidth: !root.compact
        Layout.preferredWidth: root.compact ? root.itemHeight : -1
        Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignLeft
        implicitHeight: root.itemHeight
        // Settings sits apart, under a hairline
        Layout.topMargin: modelData.key === "settings" ? Style.spacing.lg * 2 + Style.spacing.hairline : 0

        Rectangle {
          visible: item.modelData.key === "settings"
          anchors.bottom: parent.top
          anchors.bottomMargin: Style.spacing.lg
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.leftMargin: root.compact ? 0 : Style.space(6)
          anchors.rightMargin: root.compact ? 0 : Style.space(6)
          height: Style.spacing.hairline
          color: Theme.hairline
        }
        Rectangle {
          anchors.fill: parent
          radius: Theme.radiusSmall
          color: item.isCurrent ? Util.alpha(Commons.Color.accent, 0.12) : (hover.hovered ? Theme.hoverWash : "transparent")
          border.width: item.isCurrent ? Style.normalBorderWidth : 0
          border.color: Util.alpha(Commons.Color.accent, 0.3)
          Behavior on color { ColorAnimation { duration: Theme.durPress } }
        }

        RowLayout {
          visible: !root.compact
          anchors.fill: parent
          anchors.leftMargin: Style.spacing.xl
          anchors.rightMargin: Style.spacing.lg
          spacing: Style.spacing.lg
          Icon {
            glyph: item.modelData.glyph
            size: Style.font.icon
            color: item.isCurrent ? Commons.Color.accent : (hover.hovered ? Commons.Color.foreground : Theme.dim)
            Layout.preferredWidth: Style.font.icon * 1.3
          }
          AppText {
            Layout.fillWidth: true
            text: item.modelData.label
            tone: item.isCurrent || hover.hovered ? "primary" : "dim"
            strong: item.isCurrent
            elide: Text.ElideRight
          }
          Icon {
            visible: item.watchState !== null
            glyph: Model.Glyph.eye
            size: Style.font.bodySmall
            color: item.watchTint
            HoverHandler { id: watchHover }
            PanelToolTip { visible: watchHover.hovered && item.watchTip !== ""; text: item.watchTip }
          }
          Spinner { visible: item.busy; running: item.busy; size: Style.font.bodySmall }
          Badge {
            visible: !item.busy && !item.hideBadgeForWatch && !item.quietBadge && (item.badge !== "" || item.level === "warn" || item.level === "error")
            level: item.level === "" ? "info" : item.level
            text: item.badge
          }
          // quiet count: informs without calling for action
          Badge {
            visible: !item.busy && item.quietBadge
            quiet: true
            text: item.badge
            HoverHandler { id: quietHover }
            PanelToolTip { visible: quietHover.hovered && !!item.summary.tip; text: item.summary ? item.summary.tip || "" : "" }
          }
          AppText {
            visible: hover.hovered && item.watchState === null && item.badge === "" && !item.busy && item.level !== "warn" && item.level !== "error"
            text: String(item.index + 1)
            size: "caption"
            tone: "inherit"
            color: Util.alpha(Commons.Color.foreground, 0.35)
          }
        }
        // compact: centred icon with a status dot
        Item {
          visible: root.compact
          anchors.fill: parent
          Icon {
            anchors.centerIn: parent
            glyph: item.modelData.glyph
            size: Style.font.icon
            color: item.isCurrent ? Commons.Color.accent : (hover.hovered ? Commons.Color.foreground : Theme.dim)
          }
          Badge {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Style.spacing.xs
            visible: !item.busy && !item.hideBadgeForWatch && (item.level === "warn" || item.level === "error")
            level: item.level
          }
          // a quiet count (toolchain updates) becomes a dim dot
          Badge {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Style.spacing.xs
            visible: !item.busy && item.quietBadge && item.level !== "warn" && item.level !== "error"
            quiet: true
          }
          // watch mode: a small eye in the bottom corner
          Icon {
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Style.spacing.xs
            visible: item.watchState !== null
            glyph: Model.Glyph.eye
            size: Style.font.caption
            color: item.watchTint
          }
        }
        PanelToolTip {
          visible: root.compact && hover.hovered
          text: item.modelData.label + "  " + (item.index + 1) + (item.watchTip !== "" ? "  ·  " + item.watchTip : "")
                + (item.quietBadge && item.summary.tip ? "  ·  " + item.summary.tip : "")
        }
        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: root.selected(item.modelData.key) }
      }
    }

    Item { Layout.fillHeight: true }

    // footer: shortcut hint, a ghost row with a keycap pill
    Rectangle {
      id: foot
      Layout.fillWidth: !root.compact
      Layout.preferredWidth: root.compact ? root.itemHeight : -1
      Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignLeft
      implicitHeight: Style.space(32)
      radius: Theme.radiusSmall
      color: footHover.hovered ? Theme.hoverWash : "transparent"
      Behavior on color { ColorAnimation { duration: Theme.durPress } }
      RowLayout {
        anchors.fill: parent
        anchors.leftMargin: root.compact ? 0 : Style.space(10)
        spacing: Style.spacing.md
        Rectangle {
          Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignVCenter
          implicitWidth: Math.max(implicitHeight, k.implicitWidth + Style.spacing.md * 2)
          implicitHeight: Style.space(20)
          radius: height / 2
          color: Util.alpha(Commons.Color.foreground, footHover.hovered ? 0.1 : 0.06)
          AppText { id: k; anchors.centerIn: parent; text: "?"; size: "caption"; strong: true; tone: footHover.hovered ? "primary" : "dim" }
        }
        AppText { visible: !root.compact; Layout.fillWidth: true; text: "Keyboard shortcuts"; size: "caption"; tone: footHover.hovered ? "primary" : "faint"; elide: Text.ElideRight }
      }
      HoverHandler { id: footHover; cursorShape: Qt.PointingHandCursor }
      TapHandler { onTapped: if (root.app) root.app.shortcutsOpen = !root.app.shortcutsOpen }
      PanelToolTip { visible: root.compact && footHover.hovered; text: "Keyboard shortcuts  ?" }
    }
  }
}
