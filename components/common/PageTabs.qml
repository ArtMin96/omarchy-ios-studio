import QtQuick
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// In-page tabs with an accent underline that slides to the current tab.
//   PageTabs {
//     tabs: [ { key: "live", label: "Live log", glyph: Model.Glyph.console },
//             { key: "crashes", label: "Crashes", glyph: Model.Glyph.crash, count: 3, level: "warn" } ]
//     current: page.tab
//     onSelected: function(key) { page.tab = key }
//   }
//
// Narrow windows: when the tabs don't fit, their padding tightens first; if they still don't fit, the
// strip scrolls sideways (mouse wheel or drag) with faded edges, and the current tab (also when the page
// changes it from the keyboard) is scrolled into view. Labels never truncate.
//
// Edges: like a bled ListRow, the first tab's glyph starts on the page's content edge (and, scrolled to the
// end, the last tab's content ends on the right edge); the tab padding and hover wash reach out by `pad` into
// the page gutter. The underline spans the current tab's content.
Item {
  id: root
  property var tabs: []
  property string current: ""
  property int cursorIndex: -1
  signal selected(string key)

  readonly property int fullPad: Theme.gapLg
  readonly property int tightPad: Theme.gapMd
  // Sum of the tab contents (padding-independent), so the fit test doesn't depend on the padding it picks.
  // (The measuring Row's own width, so it follows the tabs as they load and their badges change.)
  readonly property real contentSum: measureRow.implicitWidth + Math.max(0, measure.count - 1) * row.spacing
  // The strip has the outer padding of the first and last tab as extra room (it bleeds into the gutter).
  readonly property int pad: width <= 0 || contentSum + Math.max(0, measure.count - 1) * fullPad * 2 <= width ? fullPad : tightPad
  readonly property bool overflowing: flick.contentWidth > flick.width + 1

  implicitHeight: Style.space(34)
  implicitWidth: contentSum + Math.max(0, measure.count - 1) * fullPad * 2

  // Transparent copies of the tab contents, measured only.
  Row {
    id: measureRow
    opacity: 0
    enabled: false
    Repeater {
      id: measure
      model: root.tabs
      delegate: TabContent {
        required property var modelData
        tabData: modelData
        selected: root.current === modelData.key
      }
    }
  }

  Rectangle {
    anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
    height: Style.spacing.hairline
    color: Theme.hairline
  }

  Flickable {
    id: flick
    anchors.fill: parent
    anchors.leftMargin: -root.pad
    anchors.rightMargin: -root.pad
    contentWidth: row.width
    contentHeight: height
    flickableDirection: Flickable.HorizontalFlick
    boundsBehavior: Flickable.StopAtBounds
    interactive: root.overflowing
    clip: true
    Behavior on contentX { id: scrollAnim; enabled: false; NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }

    Row {
      id: row
      height: flick.height
      spacing: Theme.gapXs

      Repeater {
        id: tabRepeater
        model: root.tabs
        delegate: Item {
          id: tab
          required property var modelData
          required property int index
          readonly property bool isCurrent: root.current === modelData.key
          readonly property bool hot: hover.hovered || root.cursorIndex === index
          width: content.implicitWidth + root.pad * 2
          height: row.height

          Rectangle {
            anchors.fill: parent
            anchors.topMargin: Style.space(3)
            anchors.bottomMargin: Style.space(5)
            radius: Theme.radiusSmall
            color: tab.hot && !tab.isCurrent ? Theme.hoverWash : "transparent"
            Behavior on color { ColorAnimation { duration: Theme.dur(120) } }
          }
          TabContent {
            id: content
            anchors.centerIn: parent
            tabData: tab.modelData
            selected: tab.isCurrent
          }
          HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
          TapHandler { onTapped: root.selected(tab.modelData.key) }
        }
      }
    }

    // One underline that slides (x and width) to the current tab.
    Rectangle {
      id: underline
      readonly property Item target: {
        var n = tabRepeater.count   // re-evaluate when the delegates are (re)built
        for (let i = 0; i < root.tabs.length && i < n; i++) if (root.tabs[i].key === root.current) return tabRepeater.itemAt(i)
        return null
      }
      property bool ready: false
      visible: target !== null
      x: target ? target.x + root.pad : 0
      width: target ? target.width - root.pad * 2 : 0
      y: row.height - height
      height: Style.space(2)
      radius: height / 2
      color: Commons.Color.accent
      Behavior on x { enabled: underline.ready; NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
      Behavior on width { enabled: underline.ready; NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
      // no slide in from 0 when the page first lays out
      onTargetChanged: if (target && !ready) Qt.callLater(function() { underline.ready = true })
    }

    // The wheel scrolls the strip sideways only while it overflows; at either end it goes on to the page.
    WheelHandler {
      enabled: root.overflowing
      acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
      onWheel: function(event) {
        var d = event.angleDelta.x !== 0 ? event.angleDelta.x : event.angleDelta.y
        var max = flick.contentWidth - flick.width
        var x = Math.max(0, Math.min(max, flick.contentX - d / 2))
        if (x === flick.contentX) { event.accepted = false; return }
        scrollAnim.enabled = false
        flick.contentX = x
      }
    }
  }

  // Faded edges show there is more to scroll to.
  Rectangle {
    anchors.left: flick.left; anchors.top: parent.top; anchors.bottom: parent.bottom
    anchors.bottomMargin: Style.spacing.hairline
    width: Style.space(48)
    visible: root.overflowing && flick.contentX > 1
    gradient: Gradient {
      orientation: Gradient.Horizontal
      GradientStop { position: 0.0; color: Theme.bg }
      GradientStop { position: 1.0; color: Util.alpha(Theme.bg, 0) }
    }
  }
  Rectangle {
    anchors.right: flick.right; anchors.top: parent.top; anchors.bottom: parent.bottom
    anchors.bottomMargin: Style.spacing.hairline
    width: Style.space(48)
    visible: root.overflowing && flick.contentX < flick.contentWidth - flick.width - 1
    gradient: Gradient {
      orientation: Gradient.Horizontal
      GradientStop { position: 0.0; color: Util.alpha(Theme.bg, 0) }
      GradientStop { position: 1.0; color: Theme.bg }
    }
  }

  // Keep the current tab, plus a sliver of its neighbours so they stay discoverable, in view.
  function revealCurrent(animate) {
    if (!root.overflowing) { scrollAnim.enabled = false; flick.contentX = 0; return }
    var idx = -1
    for (var i = 0; i < root.tabs.length; i++) if (root.tabs[i].key === root.current) idx = i
    var it = idx >= 0 ? tabRepeater.itemAt(idx) : null
    if (!it) return
    var margin = Style.space(40)
    var x = flick.contentX
    if (it.x - margin < x) x = it.x - margin
    else if (it.x + it.width + margin > x + flick.width) x = it.x + it.width + margin - flick.width
    x = Math.max(0, Math.min(flick.contentWidth - flick.width, x))
    scrollAnim.enabled = animate
    flick.contentX = x
  }
  onCurrentChanged: Qt.callLater(revealCurrent, true)
  onWidthChanged: Qt.callLater(revealCurrent, false)
  onTabsChanged: Qt.callLater(revealCurrent, false)
  onPadChanged: Qt.callLater(revealCurrent, false)
  onOverflowingChanged: Qt.callLater(revealCurrent, false)
  Connections { target: flick; function onContentWidthChanged() { Qt.callLater(root.revealCurrent, false) } }

  component TabContent: Row {
    id: tc
    property var tabData: ({})
    property bool selected: false
    spacing: Theme.iconGap
    Icon { visible: !!tc.tabData.glyph; glyph: tc.tabData.glyph || ""; size: Style.font.iconSmall; color: tc.selected ? Commons.Color.accent : Theme.dim; anchors.verticalCenter: parent.verticalCenter }
    AppText { text: tc.tabData.label || ""; size: "body"; strong: tc.selected; tone: tc.selected ? "primary" : "dim"; anchors.verticalCenter: parent.verticalCenter }
    Badge {
      visible: tc.tabData.count !== undefined && tc.tabData.count !== null && tc.tabData.count !== ""
      text: String(tc.tabData.count === undefined ? "" : tc.tabData.count)
      level: tc.tabData.level || "info"
      anchors.verticalCenter: parent.verticalCenter
    }
  }
}
