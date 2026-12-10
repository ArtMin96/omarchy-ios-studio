import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../components/common"
import "../components/toolchain"
import "../lib/Model.js" as Model

// Toolchain: updates (the channel is chosen in Settings), what's installed (versions, SDKs), how much disk each
// piece takes, safe cleanup, and removing everything. Four cards, one left edge: every row's glyph sits on its
// card's content edge.
PageFrame {
  id: page
  required property var app
  readonly property var svc: app.toolchain

  title: "Toolchain"
  subtitle: "Updates, versions, the iOS SDK, disk usage and cleanup."
  actions: [
    IconButton { glyph: Model.Glyph.refresh; tooltip: "Refresh (r)"; busy: page.svc.infoResource.busy || page.svc.diskResource.busy; onClicked: page.svc.refresh() },
    ActionButton { text: "Open Setup"; glyph: Model.Glyph.rocket; kind: "ghost"; onClicked: page.app.nav("setup") }
  ]

  property int cursor: -1
  property bool removeAuth: false

  function refresh() { page.svc.refresh() }
  Component.onCompleted: page.svc.diskWanted = true      // disk usage (du over the toolchain) only once this page is open
  // ios-studio toolchain / nav("toolchain", { action: "remove-all" }) from Settings › Uninstall
  function activated(params) {
    if (params && params.action === "remove-all") Qt.callLater(function() { page.scrollToItem(dangerZone) })
  }

  // Disk rows in display order, which is also the cursor order: what can be cleaned, then what's in use, each
  // biggest first.
  readonly property var _diskAll: page.svc.disk && page.svc.disk.items
    ? page.svc.disk.items.filter(function(i) { return i.size > 0 }).sort(function(a, b) { return b.size - a.size }) : []
  readonly property var cleanRows: page._diskAll.filter(function(i) { return i.cleanable })
  readonly property var usedRows: page._diskAll.filter(function(i) { return !i.cleanable })
  readonly property var diskRows: page.cleanRows.concat(page.usedRows)
  readonly property real diskMax: page._diskAll.length ? page._diskAll[0].size : 1

  // SDK copies, appended to the iOS SDK row's subtitle: the spare copy is what repairs need without Xcode
  readonly property string sdkNote: {
    var c = page.svc.sdks.caches || []
    var spare = c.filter(function(x) { return x.current && x.complete }).length
    var old = c.filter(function(x) { return !x.current }).length
    var sdk = page.svc.items.filter(function(i) { return i.id === "sdk" })[0] || {}
    var parts = []
    if (spare && !/spare/i.test(sdk.detail || "")) parts.push("spare copy for repairs")
    if (old) parts.push(old + " outdated cop" + (old === 1 ? "y" : "ies") + " to clean below")
    return parts.join(" · ")
  }

  // keyboard: j/k over the version rows then the disk rows; Enter = Repair / Clean
  function handleKey(event) {
    var a = Model.keyAction(event)
    var n = page.svc.items.length + page.diskRows.length
    if (!n) return false
    if (a === "down") { page.cursor = Math.min(n - 1, page.cursor + 1); return true }
    if (a === "up") { page.cursor = Math.max(0, page.cursor - 1); return true }
    if (a === "activate" && page.cursor >= 0) {
      if (page.cursor < page.svc.items.length) {
        var it = page.svc.items[page.cursor]
        if (it.status === "update") page.update(it)
        else if (it.status !== "ok") page.app.openSetupStep(it.step)
      } else {
        var d = page.diskRows[page.cursor - page.svc.items.length]
        if (d && d.cleanable) page.askClean(d)
      }
      return true
    }
    return false
  }

  // "update": works as it is, the channel's version is ready (an older iOS build scripts checkout): accent, not an error
  function levelOf(status) { return status === "ok" ? "ok" : status === "error" ? "error" : status === "warn" ? "warn" : status === "update" ? "busy" : "info" }
  function statusText(i) {
    if (i.status === "ok") return i.version ? i.version : "Installed"
    if (i.status === "update") return (i.version ? i.version + " · " : "") + "update available"
    if (i.status === "error") return "Needs repair"
    return i.optional ? "Not installed" : "Missing"
  }
  // A long store path ("~/.local/lib/omarchy-apple-dev/xtool-7cc5…599f/xtool") keeps its start and its last
  // folder: "~/.local/lib/…/xtool". Short paths and other text pass through.
  function shortPath(s) {
    return String(s || "").split(" · ").map(function(part) {
      if (part.length <= 40 || !/^(~|\/)/.test(part) || part.indexOf(" ") >= 0) return part
      var seg = part.split("/")
      return seg.length > 4 ? seg.slice(0, 3).join("/") + "/…/" + seg[seg.length - 1] : part
    }).join(" · ")
  }
  // disk colours: one per kind, shared by the stacked bar, the legend, the row badges and the share bars
  function diskColor(d) { return d.cleanable && d.safe ? Theme.success : d.cleanable ? Theme.warn : Theme.faint }
  function diskGlyph(d) {
    switch (d.id) {
    case "sdk": case "sdk-cache": case "sdk-cache-old": return Model.Glyph.apple
    case "xip": return Model.Glyph.cloudDownload
    case "swift": return Model.Glyph.swift
    case "venv": return Model.Glyph.phone
    case "aur": return Model.Glyph.package
    case "xtool": case "xtool-old": case "build-trees": case "project-builds": return Model.Glyph.hammer
    default: return Model.Glyph.box
    }
  }

  // The Updates section's update when it lists the part (backup and roll-back; its row shows the progress), else
  // the same install Setup's Update button runs (Setup shows its progress and log).
  function update(i) {
    if (Model.updateOffered(page.svc.updates, i.id)) { page.svc.update(i.id); return }
    if (page.app.setup.installing) { page.app.toast("Wait for the current step to finish.", "warn"); return }
    page.app.setup.install(i.step)
    page.app.openSetupStep(i.step)
  }

  function askClean(d) {
    page.app.confirm({
      title: "Delete " + d.name.toLowerCase() + "?",
      message: d.note + "\n\nThis frees " + Model.formatBytes(d.size) + ".",
      confirmText: "Delete " + Model.formatBytes(d.size),
      destructive: true,
      glyph: Model.Glyph.broom,
      onConfirm: function() { page.svc.clean(d.id) }
    })
  }

  // ------------------------------------------------------------ updates
  UpdatesSection { Layout.fillWidth: true; app: page.app }

  // ------------------------------------------------------------ versions
  Card {
    id: installedCard
    Layout.fillWidth: true
    readonly property int okCount: page.svc.items.filter(function(i) { return i.status === "ok" || i.status === "update" }).length
    title: "Installed"
    glyph: Model.Glyph.toolbox
    glyphBadge: true
    glyphColor: Theme.hueToolchain
    badge: page.svc.items.length ? okCount + " of " + page.svc.items.length : ""
    badgeLevel: okCount === page.svc.items.length ? "ok" : "warn"

    StateView {
      Layout.fillWidth: true
      app: page.app
      resource: page.svc.infoResource
      isEmpty: function(d) { return !d || !d.items || d.items.length === 0 }
      skeletonLines: 6
      skeletonRowHeight: Theme.rowHeight
      skeletonGap: Theme.gapXs
      emptyGlyph: Model.Glyph.toolbox
      emptyTitle: "Nothing to show yet"
      contentSpacing: 0

      Repeater {
        model: page.svc.items
        delegate: ListRow {
          required property var modelData
          required property int index
          readonly property bool fine: modelData.status === "ok" || modelData.status === "update"
          Layout.fillWidth: true
          bleed: true
          glyph: Model.toolchainGlyph(modelData.id)
          glyphBadge: true
          glyphColor: fine ? Theme.hueToolchain : Theme.levelColor(page.levelOf(modelData.status))
          title: modelData.name
          subtitle: {
            var s = page.shortPath(modelData.detail || "")
            if (modelData.id === "swift" && modelData.held) s += " · held at this version"
            if (modelData.id === "xtool" && modelData.hasFix) s += " · Apple sign-in fix included"
            if (modelData.pinned && modelData.version && modelData.pinned !== modelData.version && fine) s += " · " + (modelData.pinWord || "tested") + ": " + modelData.pinned
            if (modelData.id === "sdk" && page.sdkNote !== "") s += " · " + page.sdkNote
            return s
          }
          hasCursor: page.cursor === index
          onHovered: function(h) { if (h) page.cursor = index }
          // meta (the version pill) then the action, 8 px apart, on one centre line
          trailing: [
            Row {
              anchors.verticalCenter: parent ? parent.verticalCenter : undefined
              spacing: Theme.buttonGap
              StatusPill {
                anchors.verticalCenter: parent.verticalCenter
                level: page.levelOf(modelData.status)
                text: page.statusText(modelData)
                dot: true
                compact: true
              }
              ActionButton {
                anchors.verticalCenter: parent.verticalCenter
                // an update the Updates card offers has its button there, not a second one here
                visible: modelData.status !== "ok" && !(modelData.status === "update" && Model.updateOffered(page.svc.updates, modelData.id))
                compact: true
                text: modelData.status === "update" ? "Update" : modelData.status === "error" ? "Repair" : "Install"
                glyph: modelData.status === "error" ? Model.Glyph.wrench : Model.Glyph.download
                busy: modelData.status === "update" && page.app.setup.runningStep === modelData.step
                onClicked: modelData.status === "update" ? page.update(modelData) : page.app.openSetupStep(modelData.step)
              }
            }
          ]
        }
      }
    }
  }

  // ------------------------------------------------------------ disk
  Card {
    Layout.fillWidth: true
    title: "Disk usage"
    glyph: Model.Glyph.disk
    glyphBadge: true
    glyphColor: Theme.hueToolchain
    meta: page.svc.diskStale ? "Updating…" : ""
    // header → first block 8 px as in the other cards; blocks after it 12 px apart (gapMd + gapXs)

    Skeleton { Layout.fillWidth: true; visible: !page.svc.disk && page.svc.diskResource.status !== "error"; lines: 4; rowHeight: Style.space(28) }
    ErrorState { Layout.fillWidth: true; visible: !page.svc.disk && page.svc.diskResource.status === "error"; banner: true; app: page.app; error: page.svc.diskResource.error; onRetry: page.svc.refreshDisk() }

    // headline numbers
    GridLayout {
      id: diskHead
      Layout.fillWidth: true
      visible: !!page.svc.disk
      columns: 3
      columnSpacing: Theme.gridGap
      rowSpacing: Theme.gridGap
      readonly property var d: page.svc.disk || { total: 0, reclaimable: 0, free: 0 }
      StatTile {
        Layout.fillWidth: true; Layout.preferredWidth: 1
        compact: true
        label: "Used by iOS tools"; glyph: Model.Glyph.disk; tint: Theme.hueToolchain
        value: Model.formatBytes(diskHead.d.total)
      }
      StatTile {
        Layout.fillWidth: true; Layout.preferredWidth: 1
        compact: true
        label: "Can be freed safely"; glyph: Model.Glyph.broom; tint: Theme.success
        value: Model.formatBytes(diskHead.d.reclaimable)
        valueColor: diskHead.d.reclaimable > 0 ? Theme.success : Commons.Color.foreground
      }
      StatTile {
        Layout.fillWidth: true; Layout.preferredWidth: 1
        compact: true
        label: "Free on disk"; glyph: Model.Glyph.database; tint: Theme.dim
        value: Model.formatBytes(diskHead.d.free)
      }
    }

    // one stacked bar for the whole toolchain: pill segments 2 px apart, in the order of the rows below
    ColumnLayout {
      Layout.fillWidth: true
      Layout.topMargin: Theme.gapXs
      visible: !!page.svc.disk
      spacing: Theme.gapMd

      Item {
        id: stack
        Layout.fillWidth: true
        implicitHeight: Style.space(8)
        readonly property real total: page.diskRows.reduce(function(a, i) { return a + i.size }, 0)
        readonly property real gap: Theme.gapXxs
        // segment widths: proportional, at least 2 px, and the tiny ones' extra taken from the biggest, so the
        // bar ends exactly on the card's right edge
        readonly property var widths: {
          var n = page.diskRows.length
          if (!n || stack.total <= 0 || stack.width <= 0) return []
          var avail = stack.width - stack.gap * (n - 1), minW = Style.space(2), extra = 0, big = 0
          var w = page.diskRows.map(function(d, i) {
            var x = avail * d.size / stack.total
            if (x < minW) { extra += minW - x; x = minW }
            if (d.size > page.diskRows[big].size) big = i
            return x
          })
          w[big] = Math.max(minW, w[big] - extra)
          return w
        }
        Row {
          anchors.fill: parent
          spacing: stack.gap
          Repeater {
            model: page.diskRows
            delegate: Rectangle {
              required property var modelData
              required property int index
              height: stack.height
              width: stack.widths.length > index ? stack.widths[index] : 0
              radius: Math.min(height, width) / 2
              color: page.diskColor(modelData)
              opacity: segHover.hovered ? 1 : 0.85
              Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
              HoverHandler { id: segHover }
              PanelToolTip { visible: segHover.hovered; text: modelData.name + " · " + Model.formatBytes(modelData.size) }
            }
          }
        }
      }

      Flow {
        Layout.fillWidth: true
        spacing: Theme.gapXl
        Repeater {
          model: [
            { c: Theme.success, t: "Safe to clean" },
            { c: Theme.warn, t: "Clean with care" },
            { c: Theme.faint, t: "In use" }
          ]
          delegate: Row {
            required property var modelData
            spacing: Theme.iconGap
            Rectangle {
              anchors.verticalCenter: parent.verticalCenter
              width: Style.space(7); height: width; radius: width / 2
              color: modelData.c
              border.width: Style.normalBorderWidth
              border.color: Util.alpha(Commons.Color.foreground, 0.12)
            }
            AppText { anchors.verticalCenter: parent.verticalCenter; text: modelData.t; size: "small"; tone: "dim" }
          }
        }
      }
    }

    // the pieces, grouped: what can be cleaned, then what's in use
    DiskGroup { title: "Can be cleaned"; rows: page.cleanRows; offset: 0 }
    DiskGroup { title: "In use"; rows: page.usedRows; offset: page.cleanRows.length }
  }

  // ------------------------------------------------------------ danger zone
  Card {
    id: dangerZone
    Layout.fillWidth: true
    title: "Remove the toolchain"
    glyph: Model.Glyph.trash
    glyphBadge: true
    glyphColor: Commons.Color.urgent
    prominent: true
    accent: Commons.Color.urgent
    contentSpacing: 0
    actions: [
      ActionButton {
        text: "Remove everything"
        glyph: Model.Glyph.trash
        kind: "danger"
        compact: true
        busy: page.svc.busyItem === "remove-all"
        enabled: !page.svc.busy || page.svc.busyItem === "remove-all"
        onClicked: page.app.confirm({
          title: "Remove the whole iOS toolchain?",
          message: "Swift, xtool, the iOS SDK and their caches are deleted, and you'll be asked for your password once to uninstall Swift."
                   + (page.removeAuth ? " You'll also be signed out of your Apple Account." : " You stay signed in to your Apple Account.")
                   + "\n\nYour projects and iPhone pairing are kept.",
          confirmText: "Remove everything",
          destructive: true,
          glyph: Model.Glyph.trash,
          onConfirm: function() { page.svc.removeAll(page.removeAuth) }
        })
      }
    ]

    AppText {
      Layout.fillWidth: true
      Layout.topMargin: Theme.gapMd
      text: "Uninstalls Swift, xtool, the iOS SDK and all caches (about " + (page.svc.disk ? Model.formatBytes(page.svc.disk.total - (page.diskRows.filter(function(i) { return i.id === "project-builds" || i.id === "xip" }).reduce(function(a, i) { return a + i.size }, 0))) : "20 GB") + "). Your projects, your Xcode download and your iPhone pairing stay. You can set everything up again from Setup."
      size: "small"; tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.2
    }

    SettingRow {
      separator: false
      title: "Also sign out of Apple"
      description: "Deletes the saved Apple Account sign-in. Signing in again needs your password and a 2-factor code."
      AppSwitch { checked: page.removeAuth; onToggled: page.removeAuth = !page.removeAuth }
    }

    ProgressTrack {
      Layout.fillWidth: true
      Layout.topMargin: Theme.gapLg
      visible: page.svc.busyItem === "remove-all"
      value: page.svc.busyFraction >= 0 ? page.svc.busyFraction : 0
      indeterminate: page.svc.busyFraction < 0
      label: page.svc.busyDetail
    }
  }

  // A labelled group of disk rows inside the Disk usage card: a quiet label with a count pill, then the rows.
  component DiskGroup: ColumnLayout {
    id: grp
    property string title: ""
    property var rows: []
    property int offset: 0
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapXs
    visible: rows.length > 0
    spacing: Theme.gapXs

    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapSm
      AppText { text: grp.title; strong: true }
      Badge { text: String(grp.rows.length); quiet: true }
      Item { Layout.fillWidth: true }
    }
    Repeater {
      model: grp.rows
      delegate: DiskRow {
        required property var modelData
        required property int index
        item: modelData
        flat: page.svc.items.length + grp.offset + index
      }
    }
  }

  // One piece of the toolchain on disk, in ListRow's anatomy: badge, 12 px, name, note, then a 3 px share bar (of the
  // biggest piece) 6 px below them, then the size and Clean on the right, 8 px apart. Its content sits on the card's edges
  // (the cursor wash bleeds into the padding, as ListRow's), and the sizes line up in one column.
  component DiskRow: Rectangle {
    id: drow
    property var item: ({})
    property int flat: 0
    readonly property bool hot: page.cursor === flat
    readonly property bool running: page.svc.busyItem === item.id
    readonly property color tint: page.diskColor(item)
    Layout.fillWidth: true
    // bleed, as ListRow's `bleed`: the wash reaches rowPadX into the card padding on both sides and the
    // content sits on the card's edges
    Layout.leftMargin: -Theme.rowPadX
    Layout.rightMargin: -Theme.rowPadX
    implicitHeight: Math.max(Theme.rowHeight, dcol.implicitHeight + Theme.gapMd * 2)
    radius: Theme.radiusSmall
    color: hot ? Theme.hoverWash : "transparent"
    Behavior on color { ColorAnimation { duration: Theme.durHover } }
    HoverHandler { onHoveredChanged: if (hovered) page.cursor = drow.flat }

    RowLayout {
      id: dcol
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Theme.rowPadX
      anchors.rightMargin: Theme.rowPadX
      spacing: Theme.gapLg

      IconBadge {
        Layout.alignment: Qt.AlignVCenter
        glyph: page.diskGlyph(drow.item)
        tint: drow.item.cleanable ? drow.tint : Commons.Color.foreground
        fillAlpha: drow.item.cleanable ? 0.15 : 0.07
        glyphColor: drow.item.cleanable ? drow.tint : (drow.hot ? Commons.Color.foreground : Theme.dim)
      }
      ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        spacing: Theme.gapXxs       // title → note as in ListRow
        AppText { Layout.fillWidth: true; text: drow.item.name || ""; strong: true; elide: Text.ElideRight }
        AppText { Layout.fillWidth: true; text: drow.item.note || ""; size: "small"; tone: "dim"; wrapMode: Text.Wrap; visible: text !== "" }
        // the share bar under the text, 6 px below it
        Rectangle {
          Layout.fillWidth: true
          Layout.topMargin: Theme.gapSm - Theme.gapXxs
          implicitHeight: Style.space(3)
          radius: height / 2
          color: Theme.track
          Rectangle {
            width: parent.width * Math.min(1, (drow.item.size || 0) / Math.max(1, page.diskMax))
            height: parent.height; radius: parent.radius
            color: drow.item.cleanable ? drow.tint : Util.alpha(Commons.Color.foreground, 0.32)
            Behavior on width { NumberAnimation { duration: Theme.dur(260); easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
          }
        }
        AppText {
          Layout.fillWidth: true
          visible: drow.hot && (drow.item.paths || []).length > 0
          text: (drow.item.paths || []).map(function(p) { return p.path }).join("\n")
          size: "caption"; tone: "faint"; wrapMode: Text.WrapAnywhere
        }
        ProgressTrack {
          Layout.fillWidth: true
          visible: drow.running
          value: page.svc.busyFraction >= 0 ? page.svc.busyFraction : 0
          indeterminate: page.svc.busyFraction < 0
          label: page.svc.busyDetail
        }
      }
      // the size column: one width for every row, so the numbers line up
      AppText {
        Layout.alignment: Qt.AlignVCenter
        Layout.preferredWidth: Style.space(64)
        horizontalAlignment: Text.AlignRight
        text: Model.formatBytes(drow.item.size || 0)
        strong: true
        tone: drow.item.cleanable && drow.item.safe ? "ok" : "primary"
      }
      // rows that can't be cleaned keep the button's room (invisible), so the size column lines up across groups
      ActionButton {
        Layout.alignment: Qt.AlignVCenter
        opacity: drow.item.cleanable ? 1 : 0
        enabled: !!drow.item.cleanable && (!page.svc.busy || drow.running)
        compact: true
        text: "Clean"
        glyph: Model.Glyph.broom
        kind: "secondary"
        busy: drow.running
        onClicked: page.askClean(drow.item)
      }
    }
  }
}
