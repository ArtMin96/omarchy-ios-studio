import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../lib/Model.js" as Model

// Simulated GPS location for testing location-aware apps.
ColumnLayout {
  id: root
  required property var app
  readonly property var svc: app.device

  readonly property var presets: [
    { label: "Apple Park", lat: 37.3349, lon: -122.0090 },
    { label: "San Francisco", lat: 37.7749, lon: -122.4194 },
    { label: "New York", lat: 40.7128, lon: -74.0060 },
    { label: "London", lat: 51.5074, lon: -0.1278 },
    { label: "Paris", lat: 48.8566, lon: 2.3522 },
    { label: "Yerevan", lat: 40.1792, lon: 44.4991 },
    { label: "Tokyo", lat: 35.6762, lon: 139.6503 },
    { label: "Sydney", lat: -33.8688, lon: 151.2093 }
  ]

  function parse(s) { var v = parseFloat(String(s).replace(",", ".")); return isFinite(v) ? v : NaN }
  readonly property real latV: parse(latField.text)
  readonly property real lonV: parse(lonField.text)
  readonly property bool valid: isFinite(latV) && isFinite(lonV) && Math.abs(latV) <= 90 && Math.abs(lonV) <= 180

  readonly property bool moving: !!root.svc.route && root.svc.route.active === true

  function apply(label) { if (root.valid) root.svc.setLocation(root.latV, root.lonV, label || "") }

  spacing: Theme.pageGap

  // current state: the page's one prominent card while a place is simulated
  Card {
    Layout.fillWidth: true
    title: root.svc.location ? (root.svc.location.label || "Custom place") : "Real location"
    subtitle: root.svc.location
              ? root.moving ? "Apps see it moving along this route."
              : root.svc.location.lat.toFixed(4) + ", " + root.svc.location.lon.toFixed(4) + " — every app on the iPhone sees this until you restore it or restart the phone."
              : "Apps see where the iPhone really is. Pick a place to make them think it's somewhere else."
    subtitleWrap: true
    glyph: Model.Glyph.location
    glyphBadge: true
    glyphColor: root.svc.location ? Commons.Color.accent : Theme.hueDevice
    prominent: !!root.svc.location
    actions: [
      ActionButton {
        visible: !!root.svc.location
        text: "Restore real location"; glyph: Model.Glyph.close
        busy: root.svc.locating
        onClicked: root.svc.clearLocation()
      }
    ]
  }

  DeviceRouteCard { Layout.fillWidth: true; app: root.app }

  Card {
    Layout.fillWidth: true
    title: "Places"
    glyph: Model.Glyph.location
    glyphBadge: true
    glyphColor: Theme.hueDevice
    Flow {
      Layout.fillWidth: true
      spacing: Theme.buttonGap
      Repeater {
        model: root.presets
        delegate: ActionButton {
          required property var modelData
          readonly property bool on: !!root.svc.location && root.svc.location.label === modelData.label
          text: modelData.label
          glyph: on ? Model.Glyph.check : ""
          compact: true
          enabled: root.svc.connected && !root.svc.locating
          onClicked: {
            latField.text = String(modelData.lat); lonField.text = String(modelData.lon)
            root.svc.setLocation(modelData.lat, modelData.lon, modelData.label)
          }
        }
      }
    }
  }

  Card {
    Layout.fillWidth: true
    title: "Coordinates"
    glyph: Model.Glyph.edit
    glyphBadge: true
    glyphColor: Theme.hueDevice
    contentSpacing: Theme.gapMd
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.buttonGap
      ColumnLayout {
        spacing: Theme.gapXs
        AppText { text: "Latitude"; size: "small"; tone: "dim" }
        AppTextField { id: latField; Layout.preferredWidth: Style.space(160); placeholderText: "37.3349"; onAccepted: lonField.forceActiveFocus() }
      }
      ColumnLayout {
        spacing: Theme.gapXs
        AppText { text: "Longitude"; size: "small"; tone: "dim" }
        AppTextField { id: lonField; Layout.preferredWidth: Style.space(160); placeholderText: "-122.0090"; onAccepted: root.apply() }
      }
      ActionButton {
        Layout.alignment: Qt.AlignBottom
        text: "Set location"; glyph: Model.Glyph.location; kind: "primary"
        enabled: root.valid && root.svc.connected
        busy: root.svc.locating
        onClicked: root.apply()
      }
      Item { Layout.fillWidth: true }
    }
    AppText {
      Layout.fillWidth: true
      visible: (latField.text !== "" || lonField.text !== "") && !root.valid
      text: "Latitude goes from -90 to 90 and longitude from -180 to 180, e.g. 51.5074 and -0.1278."
      size: "small"; tone: "warn"; wrapMode: Text.Wrap
    }
    AppText {
      Layout.fillWidth: true
      text: "Tip: in Google Maps, right-click a place and click the numbers to copy them."
      size: "small"; tone: "faint"; wrapMode: Text.Wrap
    }
  }
}
