import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../core"
import "../../lib/Model.js" as Model

// In-window modal panel for forms and focused tasks (sign-in, 2FA, pickers).
// Declare it anywhere in a page; it lifts itself into the window's overlay
// layer so the scrim covers the whole app. Esc / the close button / a scrim
// click (if `dismissible`) close it. Its header is a SheetHeader (badge, title, subtitle, close) and its
// footer a right-aligned button row, 8 px apart, the primary button last.
//   Sheet {
//     id: signIn
//     title: "Sign in to Apple ID"; subtitle: "Your password goes straight to Apple."; glyph: Model.Glyph.apple
//     AppTextField { Layout.fillWidth: true; placeholderText: "Apple ID email" }      // body (ColumnLayout)
//     footer: [
//       ActionButton { text: "Cancel"; kind: "ghost"; onClicked: signIn.close() },
//       ActionButton { text: "Sign in"; kind: "primary"; onClicked: … }
//     ]
//     onShown: emailField.forceActiveFocus()
//   }
//   signIn.open()
Item {
  id: root
  property string title: ""
  property string subtitle: ""
  property string glyph: ""
  property bool opened: false
  property bool dismissible: true
  property bool busy: false                 // shows a progress strip, blocks scrim dismissal
  property real preferredWidth: Style.space(480)
  default property alias content: body.data
  property alias footer: footerRow.data
  property int margin: Style.space(40)      // the least room kept around the panel on a small window
  property Item _home: null

  // `opened` is the state; `shown()` / `closed()` are the transitions to hook.
  signal shown()
  signal closed()

  function open() { root.opened = true }
  function close() { root.opened = false }
  function dismiss() { if (root.dismissible && !root.busy) root.close() }

  z: 100
  visible: opacity > 0.001
  opacity: opened ? 1 : 0
  enabled: opened
  Behavior on opacity { NumberAnimation { duration: Theme.durBase; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }

  Component.onCompleted: {
    if (Host.layer) { root._home = root.parent; root.parent = Host.layer }
  }
  // Explicit geometry instead of anchors: a Sheet declared inside a layout warns about anchors.
  x: 0
  y: 0
  width: parent ? parent.width : 0
  height: parent ? parent.height : 0

  onOpenedChanged: {
    if (opened) {
      Host.push(root)
      Qt.callLater(function() { scope.forceActiveFocus(); root.shown() })
    } else {
      Host.pop(root)
      root.closed()
    }
  }
  Component.onDestruction: Host.pop(root)

  Rectangle {
    anchors.fill: parent
    color: Theme.scrim
    // A wheel or hover over the scrim or the panel never reaches the page behind the sheet.
    MouseArea { anchors.fill: parent; hoverEnabled: true; onClicked: root.dismiss(); onWheel: function(wheel) { wheel.accepted = true } }
  }

  FocusScope {
    id: scope
    anchors.centerIn: parent
    width: Math.min(root.width - root.margin * 2, root.preferredWidth)
    height: Math.min(root.height - root.margin * 2, panel.implicitHeight)
    focus: root.opened
    Keys.onEscapePressed: function(event) { root.dismiss(); event.accepted = true }

    // Enter: a 12 px rise and a slight scale-up from 0.98, both on the conductor ease.
    transform: [
      Translate { y: root.opened ? 0 : Style.space(12); Behavior on y { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } } },
      Scale {
        origin.x: scope.width / 2; origin.y: scope.height / 2
        xScale: root.opened ? 1 : 0.98; yScale: xScale
        Behavior on xScale { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }
      }
    ]

    Rectangle {
      id: panel
      anchors.fill: parent
      radius: Theme.radiusLarge
      color: Commons.Color.popups.background
      border.width: 1
      border.color: Theme.hairlineHot
      implicitHeight: layout.implicitHeight + Theme.sheetPadding * 2
      MouseArea { anchors.fill: parent; onWheel: function(wheel) { wheel.accepted = true } }   // swallow clicks and wheels

      ColumnLayout {
        id: layout
        anchors.fill: parent
        anchors.margins: Theme.sheetPadding
        spacing: Theme.gapXl

        SheetHeader {
          Layout.fillWidth: true
          glyph: root.glyph
          title: root.title
          subtitle: root.subtitle
          closable: root.dismissible
          closeEnabled: !root.busy
          onCloseRequested: root.dismiss()
        }

        ProgressTrack { Layout.fillWidth: true; visible: root.busy; indeterminate: true; thickness: Style.space(2) }

        Flickable {
          id: flick
          readonly property real bleed: Theme.gapXs      // room for focus rings, which are drawn outside their field
          Layout.fillWidth: true
          Layout.fillHeight: true
          Layout.margins: -bleed
          Layout.preferredHeight: contentHeight
          contentHeight: body.implicitHeight + bleed * 2
          contentWidth: width
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          ScrollBar.vertical: ScrollBar { policy: flick.contentHeight > flick.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
          ColumnLayout { id: body; x: flick.bleed; y: flick.bleed; width: flick.width - flick.bleed * 2; spacing: Theme.gapLg }
        }

        // Buttons sit at the right content edge, 8 px apart, the primary one last.
        RowLayout {
          Layout.fillWidth: true
          Layout.topMargin: Theme.gapXs
          visible: footerRow.children.length > 0
          Item { Layout.fillWidth: true }
          Row { id: footerRow; spacing: Theme.buttonGap }
        }
      }
    }
  }
}
