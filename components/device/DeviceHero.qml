import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// The iPhone hero: one card with a small drawn phone (the latest screen; click it for the Screen tab), the
// name with model · iOS, readiness pills, a fix when something needs the user, and battery and storage tiles.
Card {
  id: root
  required property var app
  readonly property var svc: app.device
  readonly property var dev: svc.current || ({})
  readonly property var info: svc.info || ({})
  readonly property var batt: info.battery || null
  readonly property var store: info.storage || null
  readonly property string st: svc.connState
  readonly property bool online: svc.connected
  readonly property bool hasBattery: online && !!batt && batt.level !== null && batt.level !== undefined
  readonly property bool ddiOld: info.ddiMounted === true && info.ddiOutdated === true && info.developerMode !== false
  readonly property string ddiText: !visible || info.developerMode === false ? "" : Model.ddiProgressText(svc.ddiProgress, svc.mountingDdi)
  readonly property bool ddiFailed: ddiText !== "" && svc.ddiProgress.phase === "failed"
  readonly property bool narrow: width > 0 && width < Style.space(620)

  signal openScreen()
  signal devModeHelp()

  RowLayout {
    Layout.fillWidth: true
    spacing: Theme.gapXl

    DevicePhoneFrame {
      Layout.preferredWidth: Style.space(88)
      Layout.preferredHeight: Style.space(192)
      Layout.alignment: Qt.AlignVCenter
      source: root.svc.screenSource
      live: root.svc.mirroring
      onFrameShown: function(url) { root.svc.ackFrame(url) }
      mirrorService: root.svc
      dimmed: !root.online
      clickable: root.online
      glyph: root.online ? Model.Glyph.camera : (root.st === "locked" ? Model.Glyph.lock : Model.Glyph.phoneLink)
      HoverHandler { id: frameHover; enabled: root.online }
      PanelToolTip { visible: frameHover.hovered; text: "See the screen" }
      onClicked: root.openScreen()
    }

    ColumnLayout {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      spacing: Theme.gapMd

      // identity
      ColumnLayout {
        Layout.fillWidth: true
        spacing: Theme.gapXxs
        AppText {
          Layout.fillWidth: true
          text: root.dev.name || root.dev.model || "Your iPhone"
          size: "display"; strong: true
          elide: Text.ElideRight
        }
        AppText {
          Layout.fillWidth: true
          tone: "dim"; size: "small"
          elide: Text.ElideRight
          text: {
            var parts = []
            if (root.dev.model) parts.push(root.dev.model)
            if (root.dev.ios) parts.push("iOS " + root.dev.ios + (root.dev.build ? " (" + root.dev.build + ")" : ""))
            return parts.length ? parts.join("  ·  ") : "Details appear once it's connected"
          }
        }
      }

      // readiness
      Flow {
        Layout.fillWidth: true
        spacing: Theme.gapSm

        StatusPill {
          dot: root.st !== "connecting" && root.st !== "searching"
          level: root.st === "connected" ? "ok" : (root.st === "connecting" || root.st === "searching" ? "busy"
                 : (root.st === "locked" || root.st === "untrusted" || root.st === "not-paired" ? "warn" : "info"))
          text: root.svc.connection.message || "…"
        }
        StatusPill {
          visible: root.online && root.info.developerMode !== undefined && root.info.developerMode !== null
          level: root.info.developerMode ? "ok" : "warn"
          glyph: Model.Glyph.developer
          text: root.info.developerMode ? "Developer Mode on" : "Developer Mode off"
        }
        StatusPill {
          visible: root.online && root.info.ddiMounted !== undefined && root.info.ddiMounted !== null
          level: root.info.ddiMounted ? "ok" : "info"
          glyph: Model.Glyph.toolbox
          text: root.info.ddiMounted ? "Developer tools ready" : "Developer tools not loaded"
        }
        StatusPill {
          visible: !!root.svc.location
          level: "info"
          glyph: Model.Glyph.location
          text: root.svc.location ? "Simulated location" + (root.svc.location.label ? ": " + root.svc.location.label : "") : ""
        }
      }

      // a fix, shown only when something needs the user: connected but not ready…
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.buttonGap
        visible: root.online && (root.info.developerMode === false || root.info.ddiMounted === false || root.ddiOld)
        // The note, or the progress in its place. The note keeps its room meanwhile, so nothing below moves.
        Item {
          id: noteArea
          property real room: 0          // the note's height beside the usual button ("Try again" is narrower)
          Layout.fillWidth: true
          Layout.preferredWidth: 0
          implicitHeight: Math.max(root.ddiFailed ? room : note.implicitHeight, progress.implicitHeight)
          AppText {
            id: note
            width: parent.width
            anchors.verticalCenter: parent.verticalCenter
            visible: root.ddiText === ""
            onImplicitHeightChanged: if (!root.ddiFailed) noteArea.room = implicitHeight
            wrapMode: Text.Wrap
            size: "small"; tone: "dim"
            text: root.info.developerMode === false
                  ? "Developer Mode is needed to run your own apps."
                  : root.ddiOld ? "A newer developer image is available, and some features need it. Stop mirroring and debugging before you update."
                  : "The screen view, location and app launching need the developer tools loaded on the iPhone (about 20 MB, once per restart)."
          }
          AppText {
            id: progress
            width: parent.width
            anchors.verticalCenter: parent.verticalCenter
            wrapMode: Text.Wrap
            size: "small"; tone: "dim"
            text: root.ddiText
          }
        }
        ActionButton {
          visible: root.info.developerMode === false
          text: "Turn on Developer Mode"; glyph: Model.Glyph.developer; kind: "primary"; compact: true
          onClicked: root.devModeHelp()
        }
        ActionButton {
          visible: root.info.developerMode !== false && root.info.ddiMounted === false
          text: root.ddiFailed ? "Try again" : "Load developer tools"
          glyph: root.ddiFailed ? Model.Glyph.refresh : Model.Glyph.download; kind: "primary"; compact: true
          busy: root.svc.ddiBusy
          onClicked: root.svc.mountDdi()
        }
        ActionButton {
          visible: root.ddiOld
          text: root.ddiFailed ? "Try again" : "Update developer image"
          glyph: root.ddiFailed ? Model.Glyph.refresh : Model.Glyph.download; compact: true
          busy: root.svc.ddiBusy
          onClicked: root.svc.updateDdi()
        }
      }

      // …or unreachable / untrusted
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.buttonGap
        visible: !root.online && root.st !== "connecting" && root.st !== "searching"
        AppText {
          Layout.fillWidth: true
          Layout.preferredWidth: 0
          wrapMode: Text.Wrap
          size: "small"; tone: "dim"
          text: root.st === "untrusted" ? "Unlock your iPhone and tap “Trust”, or pair it again."
              : root.st === "not-paired" ? "This iPhone isn't paired with this computer yet."
              : root.st === "locked" ? "Unlock your iPhone to continue."
              : "Wake the iPhone and keep it on the same Wi-Fi, or plug it in." + (root.svc.connection.retryIn ? " Trying again in " + root.svc.connection.retryIn + " s." : "")
        }
        ActionButton {
          visible: root.st === "untrusted" || root.st === "not-paired"
          text: "Pair"; glyph: Model.Glyph.link; kind: "primary"; compact: true
          onClicked: root.app.nav("device", { action: "pair" })
        }
        ActionButton { text: "Try now"; glyph: Model.Glyph.refresh; compact: true; onClicked: root.svc.reconnect() }
      }

      // vitals
      GridLayout {
        Layout.fillWidth: true
        visible: root.hasBattery || !!root.store
        columns: root.narrow ? 1 : 2
        columnSpacing: Theme.gridGap
        rowSpacing: Theme.gridGap

        StatTile {
          Layout.fillWidth: true
          Layout.preferredWidth: 1
          visible: root.hasBattery
          compact: true
          readonly property bool low: !!root.batt && root.batt.level <= 15 && !root.batt.charging
          label: "Battery"
          glyph: root.batt && root.batt.charging ? Model.Glyph.batteryCharging : Model.Glyph.battery
          tint: low ? Theme.warn : Theme.success
          valueColor: low ? Theme.warn : Commons.Color.foreground
          value: root.hasBattery ? root.batt.level + "%" : ""
          unit: root.batt && root.batt.charging ? "charging" : (root.batt && root.batt.external ? "plugged in" : "")
          meter: root.hasBattery ? root.batt.level / 100 : -1
        }
        StatTile {
          Layout.fillWidth: true
          Layout.preferredWidth: 1
          visible: !!root.store
          compact: true
          readonly property bool low: !!root.store && !!root.store.total && root.store.free / root.store.total < 0.08
          label: "Storage"
          glyph: Model.Glyph.disk
          tint: low ? Theme.warn : Theme.hueDevice
          valueColor: low ? Theme.warn : Commons.Color.foreground
          value: root.store ? Model.formatBytes(root.store.free) : ""
          unit: root.store ? "free of " + Model.formatBytes(root.store.total) : ""
          meter: root.store && root.store.total ? root.store.used / root.store.total : -1
        }
      }
    }
  }
}
