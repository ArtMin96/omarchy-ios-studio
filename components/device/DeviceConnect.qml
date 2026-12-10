import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// "Connect your iPhone": shown when no iPhone is known (or the known one isn't paired).
// Two ways in: a cable (Trust once, Wi-Fi is set up for free) or Wi-Fi only (iOS 27+).
ColumnLayout {
  id: root
  required property var app
  readonly property var svc: app.device
  readonly property bool usbPresent: {
    for (var i = 0; i < svc.devices.length; i++) if (svc.devices[i].usb) return true
    return false
  }
  signal pairRequested(string method)

  readonly property bool narrow: width > 0 && width < Style.space(640)

  spacing: Theme.pageGap

  // ---- the hero: a small drawn phone beside what to do
  Card {
    Layout.fillWidth: true
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapXl

      DevicePhoneFrame {
        Layout.preferredWidth: Style.space(88)
        Layout.preferredHeight: Style.space(192)
        Layout.alignment: Qt.AlignVCenter
        glyph: root.usbPresent ? Model.Glyph.usb : Model.Glyph.phoneLink
      }

      ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        spacing: Theme.gapMd

        AppText { Layout.fillWidth: true; text: "Connect your iPhone"; size: "display"; strong: true; wrapMode: Text.Wrap }
        AppText {
          Layout.fillWidth: true
          Layout.maximumWidth: Style.space(560)
          wrapMode: Text.Wrap
          tone: "dim"
          text: "There's no iOS Simulator on Linux, so your iPhone is where your apps run. Pair it once, and after that iOS Studio finds it on its own, over the cable or over Wi-Fi."
        }
        Flow {
          Layout.fillWidth: true
          Layout.topMargin: Theme.gapXs
          spacing: Theme.buttonGap
          visible: root.svc.status !== "needs-setup"
          StatusPill {
            dot: true
            level: root.usbPresent ? "ok" : "info"
            text: root.usbPresent ? "Cable detected" : "No cable detected"
          }
          StatusPill {
            visible: !!root.svc.connection && !!root.svc.connection.message
            dot: true
            level: "info"
            text: root.svc.connection.message || ""
          }
        }
        RowLayout {
          Layout.topMargin: Theme.gapXs
          spacing: Theme.buttonGap
          visible: root.svc.status === "needs-setup"
          StatusPill { level: "warn"; dot: true; text: "The iPhone tools aren't installed yet" }
          ActionButton { text: "Install them"; glyph: Model.Glyph.download; kind: "primary"; onClicked: root.app.openSetupStep("pymobiledevice3") }
        }
      }
    }
  }

  // ---- the two ways in, side by side (stacked when narrow)
  GridLayout {
    Layout.fillWidth: true
    columns: root.narrow ? 1 : 2
    columnSpacing: Theme.pageGap
    rowSpacing: Theme.pageGap
    visible: root.svc.status !== "needs-setup"

    Card {
      Layout.fillWidth: true
      Layout.preferredWidth: 1
      Layout.fillHeight: true
      title: "With a cable"
      subtitle: "Works with every iPhone · recommended"
      glyph: Model.Glyph.usb
      glyphBadge: true
      glyphColor: root.usbPresent ? Theme.success : Theme.hueDevice
      prominent: root.usbPresent
      accent: Theme.success
      contentSpacing: Theme.gapLg

      DeviceSteps {
        Layout.fillWidth: true
        discSize: Theme.badgeSize
        steps: [
          { text: "Plug your iPhone into this computer and unlock it.", done: root.usbPresent },
          { text: "Tap “Trust” on the iPhone and enter its passcode." },
          { text: "iOS Studio sets up Wi-Fi access too, so next time you won't need the cable." }
        ]
      }
      Item { Layout.fillHeight: true }
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.buttonGap
        StatusPill {
          dot: true
          level: root.usbPresent ? "ok" : "info"
          text: root.usbPresent ? "Plugged in" : "Waiting for a cable…"
        }
        Item { Layout.fillWidth: true }
        ActionButton {
          text: "Pair over USB"
          glyph: Model.Glyph.link
          kind: root.usbPresent ? "primary" : "secondary"
          disabled: !root.usbPresent || root.svc.pairing
          tooltip: root.usbPresent ? "" : "Plug the iPhone in first"
          onClicked: root.pairRequested("usb")
        }
      }
    }

    Card {
      Layout.fillWidth: true
      Layout.preferredWidth: 1
      Layout.fillHeight: true
      title: "Over Wi-Fi only"
      subtitle: "iOS 27 or later · no cable needed"
      glyph: Model.Glyph.wifi
      glyphBadge: true
      glyphColor: Theme.hueDevice
      contentSpacing: Theme.gapLg

      DeviceSteps {
        Layout.fillWidth: true
        discSize: Theme.badgeSize
        steps: [
          { text: "Put the iPhone on the same Wi-Fi as this computer." },
          { text: "Turn on Developer Mode: Settings › Privacy & Security › Developer Mode." },
          { text: "Open Settings › Developer › Paired Macs and tap this computer, then type the code iOS Studio shows." }
        ]
      }
      Item { Layout.fillHeight: true }
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.buttonGap
        Item { Layout.fillWidth: true }
        ActionButton {
          text: "Pair over Wi-Fi"
          glyph: Model.Glyph.wifi
          kind: root.usbPresent ? "secondary" : "primary"
          disabled: root.svc.pairing
          onClicked: root.pairRequested("wifi")
        }
      }
    }
  }
}
