import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../core"
import "../../lib/Model.js" as Model

// The `?` overlay: every keyboard shortcut, grouped (Model.SHORTCUTS by `group`, plus the page numbers from
// Model.PAGES), each key drawn as a Keycap. Two columns on a wide window, one on a narrow one; the keys sit in
// one fixed-width column so every description starts at the same x. `currentPage` (a Model.PAGES key) marks
// that page's group "This page".
Item {
  id: root
  property bool opened: false
  property string currentPage: ""
  signal dismissed()
  function dismiss() { root.dismissed() }

  onOpenedChanged: {
    if (opened) { Host.push(root); flick.contentY = 0 }
    else Host.pop(root)
  }
  z: 150
  visible: opacity > 0.001
  opacity: opened ? 1 : 0
  enabled: opened
  Behavior on opacity { NumberAnimation { duration: Theme.durBase; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }

  // ---------------------------------------------------------------- data
  function groupGlyph(title) {
    switch (title) {
    case "Anywhere": case "Navigate": return Model.Glyph.keyboard
    case "Pages": return Model.Glyph.layers
    case "Lists": case "Actions": return Model.Glyph.list
    case "Dialogs": return Model.Glyph.window
    case "Help": return Model.Glyph.help
    }
    for (let i = 0; i < Model.PAGES.length; i++) if (Model.PAGES[i].label === title) return Model.PAGES[i].glyph
    return Model.Glyph.keyboard
  }
  readonly property string currentLabel: {
    let i = Model.pageIndex(root.currentPage)
    return i >= 0 ? Model.PAGES[i].label : ""
  }
  // Model's groups with "Pages" (1–8) after the first one.
  readonly property var groups: {
    let g = Model.shortcutGroups()
    let pages = { title: "Pages", grid: true, entries: Model.PAGES.map(function(p, i) { return { keys: String(i + 1), text: p.label, glyph: p.glyph } }) }
    return g.length ? [g[0], pages].concat(g.slice(1)) : [pages]
  }
  // Two columns of whole groups, split where the heights come closest to even (order kept).
  readonly property bool twoColumns: flick.width >= Style.space(600)
  function weight(g) { return (g.grid ? Math.ceil(g.entries.length / 2) : g.entries.length) + 1.6 }
  readonly property var columns: {
    if (!root.twoColumns) return [root.groups]
    let total = 0
    for (let i = 0; i < root.groups.length; i++) total += weight(root.groups[i])
    let best = 1, bestD = 1e9, acc = 0
    for (let k = 1; k < root.groups.length; k++) {
      acc += weight(root.groups[k - 1])
      let d = Math.abs(total - 2 * acc)
      if (d < bestD) { bestD = d; best = k }
    }
    return [root.groups.slice(0, best), root.groups.slice(best)]
  }
  // The key column: as wide as the widest single alternative ("Ctrl+Shift+Tab"), so descriptions line up
  // across every group; a row with alternatives that don't fit side by side stacks them.
  property real keyColumn: Style.space(108)     // at least "j k / ↑ ↓" on one line
  readonly property int rowHeight: Style.space(26)
  readonly property int capInset: Math.round((rowHeight - Style.space(20)) / 2)       // Keycap height
  readonly property int textInset: Math.round((rowHeight - bodyLine.height) / 2)
  FontMetrics { id: bodyLine; font.family: Style.font.family; font.pixelSize: Style.font.body }
  readonly property bool scrolls: flick.contentHeight > flick.height + 1
  function fitKeys(w) { if (w > root.keyColumn) root.keyColumn = Math.ceil(w) }

  // ---------------------------------------------------------------- view
  Rectangle {
    anchors.fill: parent
    color: Theme.scrim
    MouseArea { anchors.fill: parent; hoverEnabled: true; onClicked: root.dismissed(); onWheel: function(wheel) { wheel.accepted = true } }
  }

  Rectangle {
    id: panel
    anchors.centerIn: parent
    width: Math.min(root.width - Style.space(40) * 2, Style.space(800))
    height: Math.min(root.height - Style.space(40) * 2, layout.implicitHeight + Theme.sheetPadding * 2)
    radius: Theme.radiusLarge
    color: Commons.Color.popups.background
    border.width: 1
    border.color: Theme.hairlineHot
    MouseArea { anchors.fill: parent; onWheel: function(wheel) { wheel.accepted = false } }   // clicks stop here; wheels scroll

    transform: [
      Translate { y: root.opened ? 0 : Style.space(12); Behavior on y { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } } },
      Scale {
        origin.x: panel.width / 2; origin.y: panel.height / 2
        xScale: root.opened ? 1 : 0.98; yScale: xScale
        Behavior on xScale { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
      }
    ]

    ColumnLayout {
      id: layout
      anchors.fill: parent
      anchors.margins: Theme.sheetPadding
      spacing: Theme.gapXl

      SheetHeader {
        Layout.fillWidth: true
        glyph: Model.Glyph.keyboard
        title: "Keyboard shortcuts"
        subtitle: "They work anywhere outside a text field."
        onCloseRequested: root.dismissed()
      }

      Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredHeight: cols.implicitHeight
        Flickable {
          id: flick
          anchors.fill: parent
          contentWidth: width
          contentHeight: cols.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: root.scrolls ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

          RowLayout {
            id: cols
            width: flick.width - (root.scrolls ? Style.space(12) : 0)    // room for the scrollbar
            spacing: Style.space(40)
            Repeater {
              model: root.columns
              delegate: ColumnLayout {
                id: column
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1          // equal columns
                Layout.alignment: Qt.AlignTop
                spacing: Theme.gapXl
                Repeater {
                  model: column.modelData
                  // One group: a header (glyph, bold title, "This page" on the current page's group, a hairline)
                  // over its rows.
                  delegate: ColumnLayout {
                    id: group
                    required property var modelData
                    readonly property bool here: root.currentLabel !== "" && modelData.title === root.currentLabel
                    Layout.fillWidth: true
                    spacing: 0

                    RowLayout {
                      Layout.fillWidth: true
                      Layout.preferredHeight: Style.space(20)      // the same with or without the "This page" pill
                      Layout.bottomMargin: Theme.gapSm
                      spacing: Theme.gapSm
                      Icon { Layout.alignment: Qt.AlignVCenter; glyph: root.groupGlyph(group.modelData.title); size: Style.font.bodySmall; color: group.here ? Commons.Color.accent : Theme.dim }
                      AppText { Layout.alignment: Qt.AlignVCenter; text: group.modelData.title; size: "small"; strong: true; tone: group.here ? "accent" : "dim" }
                      StatusPill { Layout.alignment: Qt.AlignVCenter; visible: group.here; text: "This page"; level: "info"; compact: true; showGlyph: false }
                      Rectangle { Layout.fillWidth: true; Layout.alignment: Qt.AlignVCenter; Layout.leftMargin: Theme.gapXs; implicitHeight: 1; color: Theme.hairline }
                    }

                    // Pages: a two-column grid of number, glyph and name (half the rows of a list).
                    GridLayout {
                      visible: !!group.modelData.grid
                      Layout.fillWidth: true
                      columns: 2
                      columnSpacing: Theme.gapLg
                      rowSpacing: 0
                      Repeater {
                        model: group.modelData.grid ? group.modelData.entries : []
                        delegate: RowLayout {
                          id: cell
                          required property var modelData
                          Layout.fillWidth: true
                          Layout.preferredWidth: 1          // two equal halves
                          Layout.preferredHeight: root.rowHeight
                          spacing: Theme.gapLg
                          Keycap { Layout.alignment: Qt.AlignVCenter; text: cell.modelData.keys }
                          Icon { Layout.alignment: Qt.AlignVCenter; glyph: cell.modelData.glyph; size: Style.font.bodySmall; color: Theme.dim }
                          AppText { Layout.fillWidth: true; Layout.alignment: Qt.AlignVCenter; Layout.leftMargin: Theme.iconGap - Theme.gapLg; text: cell.modelData.text; elide: Text.ElideRight }
                        }
                      }
                    }

                    Repeater {
                      model: group.modelData.grid ? [] : group.modelData.entries
                      delegate: RowLayout {
                        id: entry
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: Theme.gapLg
                        // Keys and description share a top line: the first keycap row and the first text line are both
                        // centred in the first rowHeight, so stacked keys and wrapped text grow downwards together.
                        Item {
                          Layout.preferredWidth: root.keyColumn
                          Layout.alignment: Qt.AlignTop
                          implicitHeight: combo.implicitHeight + root.capInset * 2
                          KeyCombo {
                            id: combo
                            y: root.capInset
                            width: root.keyColumn
                            keys: entry.modelData.keys
                            onWidestAlternativeChanged: root.fitKeys(widestAlternative)
                          }
                        }
                        AppText {
                          Layout.fillWidth: true
                          Layout.alignment: Qt.AlignTop
                          Layout.topMargin: root.textInset
                          Layout.bottomMargin: root.textInset
                          text: entry.modelData.text
                          wrapMode: Text.Wrap
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
        // More below: the last rows fade into the panel instead of being cut.
        Rectangle {
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.rightMargin: root.scrolls ? Style.space(12) : 0
          anchors.bottom: parent.bottom
          height: Style.space(28)
          visible: root.scrolls && !flick.atYEnd
          gradient: Gradient {
            GradientStop { position: 0; color: Util.alpha(Commons.Color.popups.background, 0) }
            GradientStop { position: 1; color: Commons.Color.popups.background }
          }
        }
      }

      // Footer: how to close, in keycaps, on the content's left edge.
      Row {
        Layout.fillWidth: true
        spacing: Theme.gapSm
        AppText { anchors.verticalCenter: parent.verticalCenter; text: "Press"; size: "small"; tone: "faint" }
        Keycap { anchors.verticalCenter: parent.verticalCenter; text: "?"; compact: true }
        AppText { anchors.verticalCenter: parent.verticalCenter; text: "or"; size: "small"; tone: "faint" }
        Keycap { anchors.verticalCenter: parent.verticalCenter; text: "Esc"; compact: true }
        AppText { anchors.verticalCenter: parent.verticalCenter; text: "to close"; size: "small"; tone: "faint" }
      }
    }
  }
}
