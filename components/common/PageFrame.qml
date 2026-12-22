import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

// Standard page scaffold: comfortable margins, a PageHeader, and a vertically
// scrolling ColumnLayout for content. Content is width-capped for readability
// on wide windows.
//   PageFrame {
//     title: "Projects"; subtitle: "Build and run your apps"
//     actions: [ ActionButton { … } ]
//     Card { Layout.fillWidth: true; … }       // children go into the ColumnLayout
//   }
// Set `scrollable: false` when the content manages its own scrolling (LogView,
// big lists) — the content area then fills the remaining height.
Item {
  id: root
  property string title: ""
  property string subtitle: ""
  property string glyph: ""
  property alias actions: header.actions
  property alias status: header.status
  property bool scrollable: true
  property real maxContentWidth: Style.space(980)
  property real spacing: Theme.pageGap
  default property alias content: body.data
  readonly property alias flickable: flick

  // A link to a section: it comes to the top and stays there while what is above it loads and grows, until the user
  // scrolls or leaves the page.
  property Item _pinned: null
  property bool _placing: false
  function pinToTop(item) { _pinned = item; _place() }
  function _place() {
    if (!_pinned) return
    _placing = true
    var y = _pinned.mapToItem(flick.contentItem, 0, 0).y - Theme.pageGap
    flick.contentY = Math.max(0, Math.min(y, flick.contentHeight - flick.height))
    _placing = false
  }
  onVisibleChanged: if (!visible) _pinned = null
  readonly property Item _pinnedSection: { var i = _pinned; while (i && i.parent !== body) i = i.parent; return i }
  Connections { target: root._pinnedSection; function onYChanged() { root._place() } }
  Connections {
    target: root._pinned ? flick : null
    function onContentHeightChanged() { root._place() }
    function onHeightChanged() { root._place() }
    function onMovementStarted() { root._pinned = null }
    function onContentYChanged() { if (!root._placing) root._pinned = null }
  }

  function scrollToItem(item) {
    if (!item || !root.scrollable) return
    var p = item.mapToItem(flick.contentItem, 0, 0)
    var top = p.y, bottom = p.y + item.height
    if (top < flick.contentY) flick.contentY = Math.max(0, top - Theme.gapMd)
    else if (bottom > flick.contentY + flick.height) flick.contentY = bottom - flick.height + Theme.gapMd
  }

  // Focus rings are drawn a little outside their field: the clipped area starts this much above the content.
  readonly property real _bleed: Theme.gapXs
  readonly property real _margin: Style.spacing.huge + Theme.gapLg
  readonly property real _colWidth: Math.min(width - _margin * 2, maxContentWidth)

  PageHeader {
    id: header
    x: (root.width - root._colWidth) / 2
    y: root._margin
    width: root._colWidth
    title: root.title
    subtitle: root.subtitle
    glyph: root.glyph
  }

  Flickable {
    id: flick
    anchors.top: header.bottom
    anchors.topMargin: root.spacing - root._bleed
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    clip: true
    interactive: root.scrollable
    contentWidth: width
    contentHeight: root.scrollable ? root._bleed + body.implicitHeight + root._margin : height
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: root.scrollable && flick.contentHeight > flick.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

    ColumnLayout {
      id: body
      x: (root.width - root._colWidth) / 2
      y: root._bleed
      width: root._colWidth
      height: root.scrollable ? implicitHeight : flick.height - root._bleed - root._margin
      spacing: root.spacing
    }
  }
}
