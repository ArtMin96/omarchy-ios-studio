pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Installed apps on the iPhone: search, launch, stop, remove; click a row for the app's details
// (DeviceAppDetailView: its data and files). The page owns the cursor.
// The rows are a ListView over `shown`, which changes only with the app list, the filter or the sort;
// icons and sizes come from svc.appIcons / svc.appSizes, so a batch of icons only rebinds those images.
// The page scrolls (PageFrame's Flickable), not the list: the list is as tall as its content and only
// creates the rows inside the page's viewport (PageViewport), so long lists stay cheap.
ColumnLayout {
  id: root
  required property var app
  property int cursor: -1
  readonly property var svc: app.device
  property alias search: searchField
  property string sortBy: "dev"            // dev (yours first) | az | size (largest first; asks for sizes)
  signal cursorMoved(int index)
  signal openApp(string bundleId)

  readonly property var shown: {
    var q = searchField.text
    var list = svc.apps.filter(function(a) { return Model.matches(a.name + " " + a.bundleId, q) })
    var by = root.sortBy, sizes = by === "size" ? svc.appSizes : null
    list.sort(function(a, b) {
      if (sizes) {
        var sa = sizes[a.bundleId] || 0, sb = sizes[b.bundleId] || 0
        if (sa !== sb) return sb - sa
      }
      if (by === "dev" && a.developer !== b.developer) return a.developer ? -1 : 1
      return String(a.name).toLowerCase().localeCompare(String(b.name).toLowerCase())
    })
    return list
  }
  onSortByChanged: if (sortBy === "size") svc.wantAppSizes()
  readonly property int devCount: svc.apps.filter(function(a) { return a.developer }).length

  function current() { return cursor >= 0 && cursor < shown.length ? shown[cursor] : null }

  spacing: Theme.gapLg

  // toolbar: filter, sort and reload, one height, 8 px apart
  RowLayout {
    Layout.fillWidth: true
    spacing: Theme.buttonGap
    FilterField { id: searchField; Layout.fillWidth: true; placeholder: root.svc.appsResource.loaded ? "Filter " + Model.plural(root.svc.apps.length, "app") + " by name or bundle ID" : "Filter apps by name or bundle ID" }
    ButtonGroupLite {
      options: [{ value: "dev", label: "Yours first" }, { value: "az", label: "A–Z" }, { value: "size", label: "Size" }]
      value: root.sortBy
      onPicked: function(v) { root.sortBy = v }
    }
    IconButton { glyph: Model.Glyph.refresh; tooltip: "Reload apps"; busy: root.svc.appsStatus === "loading"; onClicked: root.svc.refreshApps(true) }
  }

  // the list itself stays outside: its rows are placed against the page (PageViewport)
  StateView {
    Layout.fillWidth: true
    visible: phase !== "ready"
    app: root.app
    resource: root.svc.appsResource
    isEmpty: function() { return root.shown.length === 0 }
    retry: function() { root.svc.refreshApps(true) }
    errorTitle: "Couldn't list the apps"
    emptyGlyph: Model.Glyph.apps
    emptyTitle: searchField.text ? "No app matches “" + searchField.text + "”" : "No apps installed yet"
    emptyText: searchField.text ? "Try part of the name or the bundle ID." : "Build one in Projects and run it on this iPhone."
    emptyActionText: searchField.text ? "Clear filter" : "Open Projects"
    onEmptyAction: searchField.text ? searchField.clear() : root.app.nav("projects")
    skeletonLines: 6; skeletonRowHeight: Theme.rowHeight + Theme.gapMd; skeletonGap: Theme.gapXxs
  }

  ListView {
    id: list
    Layout.fillWidth: true
    Layout.preferredHeight: contentHeight
    interactive: false
    spacing: Theme.gapXxs
    model: root.shown
    reuseItems: true

    // Only rows inside the page's viewport (plus a screen of slack each way) exist.
    PageViewport { id: viewport; view: list }
    displayMarginBeginning: viewport.marginBeginning
    displayMarginEnd: viewport.marginEnd

    // "Yours first" groups the list under two headers (when both groups have apps). Each group's first row
    // carries its header, so rows stay one height plus a known header height (reveal() relies on that).
    readonly property int shownDev: root.shown.filter(function(a) { return a.developer }).length
    readonly property bool grouped: root.sortBy === "dev" && shownDev > 0 && shownDev < count
    readonly property real headerFirst: Style.space(28)
    readonly property real headerNext: Style.space(28) + Theme.gapLg

    // Keyboard moves keep the cursor's row on screen (rows have one height, so it may not exist yet).
    function reveal(i) {
      if (i < 0 || i >= count || count === 0) return
      var headers = grouped ? headerFirst + headerNext : 0
      var stride = (contentHeight + spacing - headers) / count
      var y = i * stride + (grouped ? headerFirst + (i >= shownDev ? headerNext : 0) : 0)
      viewport.reveal(y, y + stride - spacing)
    }
    Connections { target: root; function onCursorChanged() { list.reveal(root.cursor) } }

    delegate: Column {
      id: cell
      required property var modelData
      required property int index
      readonly property bool firstOfGroup: list.grouped && (index === 0 || index === list.shownDev)
      width: ListView.view.width

      // group header: label + count badge, its text on the page's left edge
      Item {
        width: parent.width
        visible: cell.firstOfGroup
        height: visible ? (cell.index === 0 ? list.headerFirst : list.headerNext) : 0
        RowLayout {
          anchors.left: parent.left
          anchors.bottom: parent.bottom
          anchors.bottomMargin: Theme.gapXs
          spacing: Theme.gapSm
          AppText { text: cell.index === 0 ? "Yours" : "Other apps"; strong: true }
          Badge {
            text: String(cell.index === 0 ? list.shownDev : list.count - list.shownDev)
            level: "info"
            quiet: cell.index !== 0
          }
        }
      }

      ListRow {
        id: row
        readonly property var modelData: cell.modelData
        readonly property int index: cell.index
        readonly property string bid: modelData.bundleId
        readonly property string busy: root.svc.busyApps[bid] || ""
        readonly property var size: root.svc.appSizes[bid] || modelData.size
        readonly property string iconPath: root.svc.appIcons[bid] || modelData.icon || ""
        readonly property string metaText: {
          var p = []
          if (modelData.version) p.push(modelData.version + (modelData.build && modelData.build !== modelData.version ? " (" + modelData.build + ")" : ""))
          if (row.size) p.push(Model.formatBytes(row.size))
          return p.join("  ·  ")
        }
        readonly property bool showActions: row.hot || row.busy !== ""
        // bleed: the icon and the chevron sit on the page's content edges and the wash reaches rowPadX past
        // them (a Column ignores Layout margins, so the row is placed by hand)
        bleed: true
        x: -Theme.rowPadX
        width: parent.width + Theme.rowPadX * 2
        hasCursor: root.cursor === index
        title: modelData.name
        subtitle: modelData.bundleId
        // wide rows centre the meta with the other trailing items; narrow ones put it under the subtitle
        meta: row.narrow ? metaText : ""
        onHovered: function(h) { if (h) root.cursorMoved(index) }
        onClicked: root.openApp(modelData.bundleId)

        leading: [
          Item {
            width: Style.space(36); height: width
            Rectangle {
              anchors.fill: parent
              radius: width * 0.225
              color: Theme.surfaceRaised
              visible: icon.status !== Image.Ready
              Icon { anchors.centerIn: parent; glyph: Model.Glyph.apps; size: Style.font.icon; color: Theme.faint }
            }
            Image {
              id: icon
              anchors.fill: parent
              source: Util.fileUrl(row.iconPath)
              sourceSize.width: width * 2; sourceSize.height: height * 2
              asynchronous: true; smooth: true; mipmap: true
              fillMode: Image.PreserveAspectFit
            }
          }
        ]
        // Trailing, all centred on the row, 8 px apart, ending on the right edge: status slot | meta | chevron.
        // The status slot has a fixed sub-slot per chip (Yours, Running) and the meta column one width (the
        // longest meta in the list), so chips and meta keep their x on every row. On hover or cursor the meta
        // and the chevron cross-fade to the row's actions (Stop while running, Open) in the same place, so
        // nothing is reserved for hover. Copy and Remove live in the app's details (and on c / x).
        trailing: [
          Row {
            spacing: Theme.buttonGap
            Item {
              id: slot
              anchors.verticalCenter: parent.verticalCenter
              // narrow rows, and grouped lists (the "Yours" header says it), have no Yours sub-slot
              readonly property bool yoursSlot: !row.narrow && !list.grouped
              width: (yoursSlot ? yoursProbe.implicitWidth + Theme.gapSm : 0) + runningProbe.implicitWidth
              height: Theme.controlHeight
              StatusPill {
                visible: slot.yoursSlot && !!row.modelData.developer
                x: 0; anchors.verticalCenter: parent.verticalCenter
                quiet: true; compact: true; level: "info"; glyph: Model.Glyph.developer; text: "Yours"
              }
              StatusPill {
                visible: !!row.modelData.running
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                dot: true; compact: true; level: "ok"; text: "Running"
              }
            }
            Item {
              id: tail
              anchors.verticalCenter: parent.verticalCenter
              readonly property real restWidth: (row.narrow ? 0 : root.metaWidth + Theme.buttonGap) + chevron.implicitWidth
              width: Math.max(restWidth, acts.implicitWidth)
              height: Theme.controlHeight
              Row {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.buttonGap
                opacity: row.showActions ? 0 : 1
                Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
                AppText {
                  visible: !row.narrow
                  width: root.metaWidth
                  anchors.verticalCenter: parent.verticalCenter
                  horizontalAlignment: Text.AlignRight
                  text: row.metaText; size: "small"; tone: "faint"; elide: Text.ElideLeft
                }
                Icon {
                  id: chevron
                  anchors.verticalCenter: parent.verticalCenter
                  glyph: Model.Glyph.chevronRight
                  size: Style.font.bodySmall
                  color: Theme.faint
                }
              }
              Row {
                id: acts
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.gapXs
                opacity: row.showActions ? 1 : 0
                enabled: opacity > 0.01
                Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
                IconButton { visible: !!row.modelData.running; glyph: Model.Glyph.stop; tooltip: "Stop"; busy: row.busy === "kill"; enabled: row.busy === ""; onClicked: root.svc.stopApp(row.modelData) }
                IconButton { glyph: Model.Glyph.play; tooltip: "Open on iPhone (o)"; busy: row.busy === "launch"; enabled: row.busy === ""; onClicked: root.svc.launchApp(row.modelData) }
              }
            }
          }
        ]
      }
    }
  }

  // The meta column's width: the longest version · size in the list (monospace, so the longest string).
  function metaOf(a) {
    var p = []
    if (a.version) p.push(a.version + (a.build && a.build !== a.version ? " (" + a.build + ")" : ""))
    var sz = root.svc.appSizes[a.bundleId] || a.size
    if (sz) p.push(Model.formatBytes(sz))
    return p.join("  ·  ")
  }
  readonly property string longestMeta: {
    var best = ""
    for (var i = 0; i < shown.length; i++) { var m = metaOf(shown[i]); if (m.length > best.length) best = m }
    return best
  }
  readonly property real metaWidth: Math.min(metaProbe.implicitWidth, Style.space(200))
  AppText { id: metaProbe; visible: false; text: root.longestMeta; size: "small"; Layout.preferredWidth: 0; Layout.preferredHeight: 0 }

  // Widths of the two chips, for the status slot's fixed sub-slots (never shown).
  StatusPill { id: yoursProbe; visible: false; quiet: true; compact: true; level: "info"; glyph: Model.Glyph.developer; text: "Yours"; Layout.preferredWidth: 0; Layout.preferredHeight: 0 }
  StatusPill { id: runningProbe; visible: false; dot: true; compact: true; level: "ok"; text: "Running"; Layout.preferredWidth: 0; Layout.preferredHeight: 0 }

  AppText {
    Layout.fillWidth: true
    visible: root.svc.apps.length > 0
    text: "Enter opens details · o opens on the iPhone · x removes · c copies the bundle ID"
    size: "caption"; tone: "faint"; wrapMode: Text.Wrap
    horizontalAlignment: Text.AlignRight
  }
}
