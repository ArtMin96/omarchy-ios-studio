import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../common"
import "../../lib/Model.js" as Model

// Location tab: play a GPX route (location.play). The daemon moves the iPhone once a second and sends
// `locationRoute`; it brings the real location back when the route is stopped or iOS Studio closes.
Card {
  id: root
  required property var app
  readonly property var svc: app.device
  readonly property var route: svc.route || ({})
  readonly property bool playing: route.active === true
  readonly property bool atEnd: route.state === "finished"
  property var picked: null               // location.check's reply for the chosen file
  property bool picking: false
  property bool starting: false
  property real chosenSpeed: 1
  readonly property real speed: playing ? route.speed : chosenSpeed
  readonly property var shown: playing ? route : picked     // what the card describes

  title: "Route"
  subtitle: playing ? (atEnd ? "Your iPhone stays at the end of the route until you stop it." : "Your iPhone is moving along this route.")
                    : "Play a GPX file to test navigation, running and delivery apps."
  glyph: Model.Glyph.route
  glyphBadge: true
  glyphColor: playing ? Commons.Color.accent : Theme.hueDevice

  function choose() {
    root.picking = true
    root.app.cli.call(["location", "pick-gpx"], "", function(d) {
      if (!d.path) { root.picking = false; return }
      root.svc.request("location.check", { path: d.path }, function(ok, r) {
        root.picking = false
        if (ok) root.picked = r
        else root.app.toastError(r)
      })
    }, function(err) { root.picking = false; root.app.toastError(err) }, { timeout: 600000 })
  }
  function play() {
    root.starting = true
    root.svc.request("location.play", { path: root.picked.file, speed: root.speed }, function(ok, r) {
      root.starting = false
      if (!ok) root.app.toastError(r)
    }, 90000)
  }
  function stop() {
    root.svc.request("location.stop", {}, function(ok, r) {
      if (ok) root.app.toast("Real location restored", "ok")
      else root.app.toastError(r)
    })
  }
  function pickSpeed(v) {
    root.chosenSpeed = v
    if (root.playing && !root.atEnd) root.svc.request("location.speed", { speed: v }, function(ok, r) { if (!ok) root.app.toastError(r) })
  }
  function lengthText(m) { return m >= 1000 ? (m / 1000).toFixed(1) + " km" : Math.round(m) + " m" }

  ColumnLayout {
    Layout.fillWidth: true
    visible: !!root.shown
    spacing: Theme.gapXs
    AppText { Layout.fillWidth: true; text: root.shown ? root.shown.name : ""; elide: Text.ElideRight }
    AppText {
      Layout.fillWidth: true
      size: "small"; tone: "dim"; wrapMode: Text.Wrap
      text: !root.shown ? "" : root.lengthText(root.shown.metres) + " · " + Model.formatDuration(root.shown.duration / root.speed)
            + (root.speed !== 1 ? " at " + root.speed + "×" : "") + " · " + root.shown.points + (root.shown.points === 1 ? " point" : " points")
            + (root.shown.timed ? "" : " · no times in the file, so it moves at walking pace")
    }
  }

  ProgressTrack {
    Layout.fillWidth: true
    visible: root.playing
    value: root.route.progress || 0
    label: Model.clock(root.route.elapsed) + " / " + Model.clock(root.route.duration)
    trailing: root.playing && root.route.lat !== undefined ? root.route.lat.toFixed(4) + ", " + root.route.lon.toFixed(4) : ""
  }

  Flow {
    Layout.fillWidth: true
    spacing: Theme.buttonGap
    ActionButton {
      visible: root.playing
      text: "Stop"; glyph: Model.Glyph.stop
      onClicked: root.stop()
    }
    ActionButton {
      visible: !root.playing && !!root.picked
      text: "Play route"; glyph: Model.Glyph.play; kind: "primary"
      busy: root.starting
      enabled: root.svc.connected
      onClicked: root.play()
    }
    ActionButton {
      visible: !root.playing
      text: root.picked ? "Choose another…" : "Choose GPX file…"; glyph: Model.Glyph.folderOpen
      busy: root.picking
      onClicked: root.choose()
    }
    ButtonGroupLite {
      id: speeds
      property bool ready: false         // its highlight needs the value to change once the options exist
      Component.onCompleted: ready = true
      visible: !!root.shown && !root.atEnd
      options: [{ value: "1", label: "1×" }, { value: "2", label: "2×" }, { value: "5", label: "5×" }, { value: "10", label: "10×" }]
      value: ready ? String(root.speed) : ""
      onPicked: function(v) { root.pickSpeed(Number(v)) }
    }
  }
}
