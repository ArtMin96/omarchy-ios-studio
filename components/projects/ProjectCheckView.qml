import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Project settings check on a ProjectCard (projects slice): config mistakes xtool only reports late
// or never (misspelled xtool.yml keys, missing usage descriptions, icon, entitlements, bundle id,
// version), from `projects check` (helper/iosstudio/features/project_check.py) via ProjectService.check/checkFor.
//   ProjectCheckView { id: check; project: root.project; svc: root.svc; open: root.checkOpen }
// The card shows the summary as a pill on its chip row (`pillText` / `pillLevel`, "" when there's nothing to
// say) and binds `open` to it: open, this shows the headline with "Check again" and the issues
// (BuildDiagnosticRow; a click opens the file at its line). Loading, error and "No problems found" states.
// Clicking the headline emits closeRequested(). Warnings only: nothing here blocks a build.
ColumnLayout {
  id: root

  property var project: ({})
  property var svc: null
  property bool open: false

  readonly property var entry: svc && project && project.path ? svc.checkFor(project.path) : null
  readonly property string checkState: entry ? entry.state : "none"
  readonly property var result: entry && entry.result ? entry.result : null
  readonly property var issues: result && result.issues ? result.issues : []
  readonly property int total: result ? (result.total !== undefined ? result.total : issues.length) : 0
  readonly property bool loading: checkState === "loading"
  readonly property bool failed: checkState === "error"
  readonly property int warnings: result && result.counts ? (result.counts.warning || 0) + (result.counts.error || 0) : issues.length
  readonly property string level: total === 0 ? "ok" : (warnings > 0 ? "warn" : "info")
  readonly property bool busyBuilding: !!(svc && svc.building && svc.build.path === project.path)
  // The card's chip: "" hides it (clean, or the first check still running).
  readonly property string pillText: failed ? "Settings check failed"
    : total === 0 ? ""
    : warnings > 0 ? Model.plural(warnings, "warning") : Model.plural(total, "settings note")
  readonly property string pillLevel: failed ? "error" : warnings > 0 ? "warn" : "info"
  readonly property string pillTip: failed ? "Couldn't check this project's settings. Click for details."
    : (root.open ? "Hide the settings check" : "xtool.yml, Info.plist, icon or entitlements need a look. Click to see them.")

  signal closeRequested()

  visible: open && checkState !== "none"
  spacing: Theme.gapXs

  function headline() {
    if (failed) return "Couldn't check this project's settings"
    if (loading && !result) return "Checking project settings…"
    if (total === 0) return "Project settings: no problems found"
    if (warnings === 0) return Model.plural(total, "settings note")
    return Model.plural(warnings, "settings warning") + (total > warnings ? " · " + Model.plural(total - warnings, "note") : "")
  }

  function detail() {
    if (failed) return Model.errorMessage(entry.error)
    if (loading && !result) return ""
    if (total === 0) return "xtool.yml, Info.plist, icon, entitlements and bundle ID look right."
    return "Fix these before building; they don't stop a build."
  }

  Rectangle { Layout.fillWidth: true; Layout.bottomMargin: Theme.gapXs; implicitHeight: Style.normalBorderWidth; color: Theme.hairline }

  // ---- summary row
  Rectangle {
    id: head
    Layout.fillWidth: true
    // Bled like the issue rows (BuildDiagnosticRow { bleed: true }): the glyph and the chevron sit on the
    // card's content edges, the hover wash reaches rowPadX past them on both sides.
    Layout.leftMargin: -Theme.rowPadX
    Layout.rightMargin: -Theme.rowPadX
    implicitHeight: headRow.implicitHeight + Theme.gapMd * 2
    radius: Theme.radiusSmall
    color: headHover.hovered ? Theme.hoverWash : "transparent"
    Behavior on color { ColorAnimation { duration: Theme.durHover } }

    // Same insets, glyph column and gap as the BuildDiagnosticRow issues below it, so the glyphs share a
    // left edge and the texts too. The glyph is centred across the two lines.
    RowLayout {
      id: headRow
      anchors.fill: parent
      anchors.leftMargin: Theme.rowPadX
      anchors.rightMargin: Theme.rowPadX
      spacing: Theme.gapLg

      Item {
        Layout.alignment: Qt.AlignVCenter
        Layout.preferredWidth: Theme.badgeSize
        Layout.preferredHeight: Style.font.iconLarge
        Spinner { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; visible: root.loading && !root.result; running: visible; size: Style.font.icon }
        // the ink on the left edge, like the rows' glyphs
        TextMetrics { id: headInk; font: headIcon.font; text: headIcon.glyph }
        Icon {
          id: headIcon
          x: -Math.round(headInk.tightBoundingRect.x)
          horizontalAlignment: Text.AlignLeft
          anchors.verticalCenter: parent.verticalCenter
          visible: !(root.loading && !root.result)
          glyph: root.failed ? Model.Glyph.error : root.total === 0 ? Model.Glyph.shieldCheck : Model.Glyph.warn
          color: root.failed ? Theme.error : Theme.levelColor(root.level)
          size: Style.font.iconLarge
        }
      }
      ColumnLayout {
        Layout.fillWidth: true
        spacing: Theme.gapXxs
        AppText { Layout.fillWidth: true; text: root.headline(); strong: true; elide: Text.ElideRight }
        AppText { Layout.fillWidth: true; visible: text !== ""; text: root.detail(); tone: root.failed ? "error" : "dim"; size: "small"; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
      }
      ActionButton {
        Layout.alignment: Qt.AlignVCenter
        text: root.failed ? "Try again" : "Check again"
        glyph: Model.Glyph.refresh
        kind: "ghost"
        compact: true
        busy: root.loading
        disabled: root.busyBuilding
        tooltip: root.loading ? "Checking…" : root.busyBuilding ? "The build is checking this project already" : "Check xtool.yml, Info.plist, icon and entitlements again"
        onClicked: if (root.svc) root.svc.check(root.project)
      }
      // Same size and right inset as the rows' open-in-editor glyph, so the two line up.
      Icon {
        glyph: Model.Glyph.chevronUp
        color: headHover.hovered ? Commons.Color.foreground : Theme.dim
        size: Style.font.bodySmall
        Layout.alignment: Qt.AlignVCenter
      }
    }
    HoverHandler { id: headHover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: root.closeRequested() }
  }

  // ---- issues
  Repeater {
    model: root.open && !root.failed ? root.issues : []
    delegate: BuildDiagnosticRow {
      required property var modelData
      Layout.fillWidth: true
      bleed: true
      diag: modelData
      projectPath: root.project.path || ""
      app: root.svc ? root.svc.app : null
      showChip: false
      onClicked: if (root.svc) root.svc.openInEditor(root.project, modelData.file, modelData.line, modelData.col)
    }
  }
  AppText {
    Layout.fillWidth: true
    Layout.leftMargin: Theme.badgeSize + Theme.gapLg   // the rows' text edge (their glyph column + gap)
    visible: root.open && !root.failed && !!root.result && root.result.truncated === true
    text: "Showing " + root.issues.length + " of " + root.total + ". Fix these and check again to see the rest."
    tone: "faint"
    size: "small"
    wrapMode: Text.Wrap
  }
}
