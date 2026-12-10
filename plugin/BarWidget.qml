pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

// iOS Studio's Omarchy bar button (the plugin's only entry point). A click opens iOS Studio, or brings its window to
// the front, through its own launcher. When iOS Studio isn't installed, a panel asks first, runs install.sh from
// this plugin folder, then opens iOS Studio on its Setup page. When `omarchy plugin update` has brought this folder
// past the installed copy, the panel offers "Update iOS Studio" (install.sh --update), then opens it. A failure says
// why and offers Try again. Nothing runs until a click: no polling, no status badge.
Panel {
  id: root
  moduleName: "io.github.artmin96.ios-studio"
  manageIpc: false

  readonly property string helper: Model.localPath(Qt.resolvedUrl("app.sh"))
  // "confirm" asks, "installing" runs install.sh, "failed" says why.
  property string stage: "confirm"
  // What the panel offers: "install" (not installed) or "update" (the installed copy is behind this plugin folder).
  property string action: "install"
  readonly property bool updating: action === "update"
  property string reason: ""
  property var output: []
  // The highlighted button: 0 Cancel/Close, 1 Install/Try again.
  property int choice: 1

  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property string glyph: String.fromCodePoint(0xF011C)   // the phone glyph iOS Studio's sidebar shows

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function activate() {
    if (installer.running || opened) { toggle(); return }
    if (!status.running) status.running = true
  }

  function install() {
    if (installer.running) return
    stage = "installing"
    reason = ""
    output = []
    installer.running = true
  }

  function choose(index) {
    if (stage === "installing") return
    if (index === 1) install()
    else close()
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onOpenedChanged: if (opened) {
    choice = 1
    Qt.callLater(function() { if (panel.loadedContent) panel.loadedContent.forceActiveFocus() })
  }

  Process {
    id: status
    command: [root.helper, "status"]
    stdout: StdioCollector { id: statusOut }
    onExited: function(exitCode) {
      var next = Model.statusAction(exitCode, statusOut.text)
      if (next === "open") {
        Quickshell.execDetached([root.helper, "open"])
      } else {
        root.action = next
        root.stage = "confirm"
        root.open()
      }
    }
  }

  Process {
    id: installer
    command: [root.helper, root.action]
    stdout: SplitParser { onRead: data => Model.keepLine(root.output, data) }
    onExited: function(exitCode) {
      if (exitCode === 0) {
        root.stage = "confirm"
        root.close()
        Quickshell.execDetached(root.updating ? [root.helper, "open"] : [root.helper, "open", "setup"])
      } else {
        root.reason = Model.failureReason(root.output, exitCode, strings.t("timedOut"))
        root.stage = "failed"
        root.open()
      }
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.glyph
    tooltipText: "iOS Studio"
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.LeftButton) root.activate()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(340))
    // Room for the whole consent list at larger font sizes; the screen's height still caps it.
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(560))

    content: PanelKeyCatcher {
      implicitHeight: column.implicitHeight
      anchors.fill: parent
      onMoveRequested: function(dx, dy) { if (dx !== 0) root.choice = dx > 0 ? 1 : 0 }
      onActivateRequested: root.choose(root.choice)
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }

      Column {
        id: column
        width: parent.width
        spacing: Style.space(14)

        PanelHero {
          width: parent.width
          title: "iOS Studio"
          meta: root.stage === "installing" ? strings.t(root.updating ? "updating" : "installing")
            : root.stage === "failed" ? strings.t(root.updating ? "updateFailed" : "failed")
            : strings.t(root.updating ? "updateAvailable" : "notInstalled")
          foreground: root.foreground
          fontFamily: root.fontFamily
          iconComponent: Component {
            Text {
              textFormat: Text.PlainText
              text: root.glyph
              color: root.stage === "failed" ? Commons.Color.urgent : Commons.Color.accent
              font.family: root.fontFamily
              font.pixelSize: Style.font.display
            }
          }
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: root.stage === "installing" ? strings.t(root.updating ? "updatingDetail" : "installingDetail")
            : root.stage === "failed" ? strings.t(root.updating ? "updateFailedDetail" : "failedDetail")
            : strings.t(root.updating ? "askUpdate" : "askInstall")
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.body
          wrapMode: Text.WordWrap
        }

        Text {
          width: parent.width
          visible: text !== ""
          textFormat: Text.PlainText   // install.sh output: never rich text
          text: root.stage === "failed" ? root.reason : root.stage === "confirm" ? strings.t(root.updating ? "askUpdateDetail" : "askDetail") : ""
          color: root.stage === "failed" ? Commons.Color.urgent : root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
          // The confirm text lists every change install.sh makes, so it is never cut; a failure reason is.
          maximumLineCount: root.stage === "failed" ? 4 : 1000
          elide: Text.ElideRight
        }

        Row {
          anchors.right: parent.right
          visible: root.stage !== "installing"
          spacing: Style.space(8)

          Repeater {
            model: root.stage === "failed" ? [strings.t("close"), strings.t("retry")] : [strings.t("cancel"), strings.t(root.updating ? "update" : "install")]

            Button {
              required property int index
              required property string modelData
              text: modelData
              bordered: true
              hasCursor: root.choice === index
              foreground: root.foreground
              fontFamily: root.fontFamily
              onHovered: function(isHovered) { if (isHovered) root.choice = index }
              onClicked: root.choose(index)
            }
          }
        }
      }
    }
  }
}
