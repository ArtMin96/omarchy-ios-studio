import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Toolchain › Updates, the first card of the Toolchain page: when it last checked + Check now, the current update
// channel (chosen in Settings; a link goes there), one row per tool with an update, notices, and progress while
// updating. When everything is current it is one quiet status line. Data and actions: app.toolchain (updates,
// channel, checkUpdates, update, …).
//   UpdatesSection { Layout.fillWidth: true; app: page.app }
Card {
  id: root
  required property var app
  readonly property var svc: app.toolchain
  readonly property var st: svc.updates                       // `updates status`, null until read
  readonly property var rows: Model.updateRows(st)
  readonly property int updatable: rows.filter(function(c) { return c.state === "update" }).length
  readonly property var blocked: Model.updateBlocked(st)
  readonly property var notices: Model.updateNotices(st)
  readonly property var interrupted: Model.updateInterrupted(st)
  readonly property var failure: Model.updateFailureNote(svc.lastFailure)
  readonly property bool locked: svc.applying || svc.checking
  // the status line and the channel stack below this width, like ListRow's narrow layout
  readonly property bool narrow: width > 0 && width < Style.space(560)
  property real now: Date.now()
  readonly property var line: Model.updatesLine(st, svc.checking, now)
  // "Up to date · checked 2 h ago" → a status pill and a caption
  readonly property int _sep: line.text.lastIndexOf(" · ")
  readonly property bool upToDate: line.level === "ok" && _sep > 0

  title: "Updates"
  glyph: Model.Glyph.download
  glyphBadge: true
  glyphColor: Theme.hueToolchain
  badge: rows.length
  actions: [
    ActionButton {
      visible: root.updatable > 1
      compact: true
      text: "Update all"
      glyph: Model.Glyph.download
      busy: root.svc.applying && root.svc.applyTarget === "all"
      enabled: !root.locked || busy
      onClicked: root.svc.updateAll()
    }
  ]

  // "checked 3 h ago" stays true while the page is on screen (a fresh check reads "just now" on its own)
  Timer { interval: 60000; repeat: true; running: root.visible && root.app.windowFocused; onTriggered: root.now = Date.now() }
  onVisibleChanged: if (visible) root.now = Date.now()

  function openFix(fix) {
    if (!fix) return
    if (fix.url) Qt.openUrlExternally(fix.url)
    else if (fix.page) root.app.nav(fix.page, fix)
  }

  Skeleton {
    Layout.fillWidth: true
    visible: !root.st && root.svc.updatesResource.status === "loading"
    lines: 1
    rowHeight: Style.space(20)
  }
  ErrorState {
    Layout.fillWidth: true
    visible: !root.st && root.svc.updatesResource.status === "error"
    banner: true
    app: root.app
    error: root.svc.updatesResource.error
    onRetry: root.svc.updatesResource.load(true)
  }

  // status + Check now on the left, the channel (set in Settings) on the right; stacked when narrow
  GridLayout {
    Layout.fillWidth: true
    visible: !!root.st
    columns: root.narrow ? 1 : 2
    columnSpacing: Theme.gapXl
    rowSpacing: Theme.gapMd

    // both halves are one control high and centred on the grid row, so the pill, the status text and the
    // channel text share one centre line
    RowLayout {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      Layout.minimumHeight: Theme.controlHeightCompact
      spacing: Theme.buttonGap
      StatusPill {
        visible: root.upToDate
        Layout.alignment: Qt.AlignVCenter
        level: "ok"; dot: true; compact: true
        text: root.upToDate ? root.line.text.substring(0, root._sep) : ""
      }
      AppText {
        visible: root.upToDate
        Layout.alignment: Qt.AlignVCenter
        text: root.upToDate ? root.line.text.substring(root._sep + 3) : ""
        size: "small"; tone: "faint"
      }
      // any other state: a glyph on the text's first line and the line itself, which may wrap
      Item {
        visible: !root.upToDate
        Layout.alignment: Qt.AlignTop
        implicitWidth: Style.font.bodySmall
        implicitHeight: lineMetrics.height
        Icon {
          anchors.centerIn: parent
          glyph: root.line.level === "warn" ? Model.Glyph.warn : Model.Glyph.clock
          size: Style.font.bodySmall
          color: root.line.level === "warn" ? Theme.warn : Theme.dim
        }
      }
      AppText {
        id: lineText
        visible: !root.upToDate
        Layout.fillWidth: true
        Layout.maximumWidth: Math.ceil(lineNatural.advanceWidth) + 1
        Layout.alignment: Qt.AlignVCenter
        text: root.line.text
        size: "small"; tone: "dim"
        wrapMode: Text.WordWrap
        TextMetrics { id: lineNatural; font: lineText.font; text: root.line.text }
        FontMetrics { id: lineMetrics; font: lineText.font }
        HoverHandler { id: lineHover }
        PanelToolTip { visible: lineHover.hovered && root.line.tip !== ""; text: root.line.tip }
      }
      ActionButton {
        Layout.alignment: Qt.AlignVCenter
        compact: true
        kind: "ghost"
        text: "Check now"
        glyph: Model.Glyph.refresh
        busy: root.svc.checking
        enabled: !root.svc.applying
        onClicked: root.svc.checkUpdates(true)
      }
      Item { Layout.fillWidth: true }
    }

    // the channel is machine-wide and rarely changed, so it is chosen in Settings; here it is only shown
    RowLayout {
      Layout.alignment: root.narrow ? (Qt.AlignLeft | Qt.AlignVCenter) : (Qt.AlignRight | Qt.AlignVCenter)
      Layout.minimumHeight: Theme.controlHeightCompact
      spacing: Theme.buttonGap
      AppText {
        Layout.alignment: Qt.AlignVCenter
        size: "small"; tone: "faint"
        // svc.channel already shows a switch made in Settings while it's saved
        text: "Channel: " + (root.svc.channel === "latest" ? "Latest (untested)" : "Tested")
        HoverHandler { id: channelHover }
        PanelToolTip {
          visible: channelHover.hovered
          text: "Tested: the versions this iOS Studio release was tested with.\nLatest: the newest releases, not tested with iOS Studio yet."
        }
      }
      ActionButton {
        id: changeButton
        Layout.alignment: Qt.AlignVCenter
        // wide, its ink ends on the card's content edge (as a card header's trailing ghost button)
        Layout.rightMargin: root.narrow ? 0 : -Theme.ghostBleed(changeButton)
        compact: true
        kind: "ghost"
        text: "Change"
        glyph: Model.Glyph.settings
        tooltip: "Choose the update channel in Settings"
        onClicked: root.app.nav("settings", { section: "updates" })
      }
    }
  }

  // one row per tool with an update; the rows' content lines up with the card header (the wash bleeds into the padding)
  Repeater {
    model: root.rows
    delegate: ListRow {
      id: urow
      required property var modelData
      readonly property bool back: Model.updateIsBack(root.st, modelData)
      readonly property bool repair: Model.updateIsRepair(modelData)
      readonly property bool running: root.svc.applying && root.svc.applyStep === modelData.id
      Layout.fillWidth: true
      bleed: true
      glyph: Model.toolchainGlyph(modelData.id)
      glyphBadge: true
      glyphColor: Theme.hueToolchain
      title: modelData.name
      subtitle: Model.updateVersions(modelData, root.st)
      trailing: [
        Row {
          anchors.verticalCenter: parent ? parent.verticalCenter : undefined
          spacing: Theme.buttonGap
          StatusPill {
            anchors.verticalCenter: parent.verticalCenter
            visible: !!urow.modelData.untested
            level: "warn"; dot: true; compact: true
            text: "Untested"
          }
          IconButton {
            anchors.verticalCenter: parent.verticalCenter
            visible: !!urow.modelData.notesUrl
            compact: true
            glyph: Model.Glyph.openExternal
            tooltip: "Release notes"
            onClicked: Qt.openUrlExternally(urow.modelData.notesUrl)
          }
          ActionButton {
            anchors.verticalCenter: parent.verticalCenter
            compact: true
            text: urow.back ? "Use tested" : urow.repair ? "Repair" : "Update"
            glyph: urow.back ? Model.Glyph.reinstall : urow.repair ? Model.Glyph.wrench : Model.Glyph.download
            busy: urow.running
            enabled: !root.locked || urow.running
            onClicked: root.svc.update(urow.modelData.id)
          }
        }
      ]
    }
  }

  // while updating (also a switch back to Tested, which may have no rows). Cancel is centred on the bar and its
  // label together, as DeviceTransferBar's.
  RowLayout {
    Layout.fillWidth: true
    visible: root.svc.applying
    spacing: Theme.gapXl
    ProgressTrack {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      value: root.svc.applyFraction >= 0 ? root.svc.applyFraction : 0
      indeterminate: root.svc.applyFraction < 0
      label: root.svc.applyDetail
    }
    ActionButton {
      Layout.alignment: Qt.AlignVCenter
      compact: true
      kind: "ghost"
      text: "Cancel"
      glyph: Model.Glyph.close
      onClicked: root.svc.cancelUpdate()
    }
  }

  // An update whose process died mid-way (its previous version is set aside until it's put back), the last
  // failed update (stays until a good check or update, or Dismiss), newer versions that can't be installed yet
  // and notices. QuietNote { bleed: true } puts its glyph on the card's content edge with the rows' badges.
  RowLayout {
    Layout.fillWidth: true
    visible: !!root.interrupted
    spacing: Theme.buttonGap
    QuietNote {
      Layout.fillWidth: true
      bleed: true
      level: "warn"
      glyph: Model.Glyph.warn
      title: root.interrupted ? root.interrupted.title : ""
      text: root.interrupted ? root.interrupted.text : ""
    }
    ActionButton {
      compact: true
      text: "Put back"
      glyph: Model.Glyph.reinstall
      busy: root.svc.applying && root.svc.applyTarget === "restore"
      enabled: !root.locked || busy
      onClicked: root.svc.putBack()
    }
  }

  RowLayout {
    Layout.fillWidth: true
    visible: !!root.failure && !root.svc.applying
    spacing: Theme.buttonGap
    QuietNote {
      Layout.fillWidth: true
      bleed: true
      level: "warn"
      glyph: Model.Glyph.warn
      title: root.failure ? root.failure.title : ""
      text: root.failure ? root.failure.text : ""
    }
    IconButton {
      compact: true
      glyph: Model.Glyph.close
      tooltip: "Dismiss"
      onClicked: root.svc.dismissFailure()
    }
  }

  Repeater {
    model: root.blocked
    delegate: QuietNote {
      required property var modelData
      Layout.fillWidth: true
      bleed: true
      glyph: Model.toolchainGlyph(modelData.id)
      title: modelData.name + " " + Model.updateVersion(modelData.latest) + " can't be installed yet"
      text: modelData.blockedReason || ""
    }
  }

  Repeater {
    model: root.notices
    delegate: RowLayout {
      id: nrow
      required property var modelData
      Layout.fillWidth: true
      spacing: Theme.buttonGap
      QuietNote {
        Layout.fillWidth: true
        bleed: true
        glyph: nrow.modelData.level === "warn" ? Model.Glyph.warn : Model.Glyph.info
        level: nrow.modelData.level === "warn" ? "warn" : ""
        title: nrow.modelData.message
      }
      ActionButton {
        visible: !!nrow.modelData.fix
        compact: true
        text: nrow.modelData.fix ? nrow.modelData.fix.label || "Open" : ""
        onClicked: root.openFix(nrow.modelData.fix)
      }
    }
  }
}
