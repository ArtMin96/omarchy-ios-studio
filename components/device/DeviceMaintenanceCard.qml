import QtQuick
import QtQuick.Layouts
import "../common"
import "../../lib/Model.js" as Model

// Info tab, below the details: collect a sysdiagnose, restart the iPhone.
Card {
  id: root
  required property var app
  readonly property var svc: app.device
  readonly property var diag: svc.sysdiagnose || ({})
  readonly property bool collecting: diag.running === true
  property bool asking: false             // waiting for device.restart

  title: "Maintenance"
  glyph: Model.Glyph.wrench
  glyphBadge: true
  glyphColor: Theme.hueDevice

  function collect() {
    root.app.confirm({
      title: "Collect a sysdiagnose?",
      message: "Your iPhone gathers its logs, crash reports and network state. The archive contains personal data, "
               + "so share it only with people you trust. It takes several minutes and is often a few hundred MB. "
               + "Keep the iPhone awake and iOS Studio open.",
      confirmText: "Collect", glyph: Model.Glyph.logs,
      onConfirm: function() {
        root.svc.request("sysdiagnose.start", {}, function(ok, d) { if (!ok) root.app.toastError(d) })
      }
    })
  }
  function cancel() {
    root.svc.request("sysdiagnose.cancel", {}, function(ok, d) { if (!ok) root.app.toastError(d) })
  }

  function restart() {
    root.asking = true
    root.svc.request("device.restart", { check: true }, function(ok, d) {
      root.asking = false
      if (!ok) { root.app.toastError(d); return }
      if (d.busy.length > 0) {
        root.app.toast("Your iPhone is busy with " + d.busy.join(" and ") + ". Stop that first, then restart it.", "warn")
        return
      }
      root.app.confirm({
        title: "Restart " + (root.svc.current ? root.svc.current.name : "your iPhone") + "?",
        message: "Every app on it closes. You need to type the passcode on the iPhone afterwards; iOS Studio then reconnects by itself.",
        confirmText: "Restart", destructive: true, glyph: Model.Glyph.restart,
        onConfirm: function() {
          root.asking = true
          root.svc.request("device.restart", {}, function(ok, d) {
            root.asking = false
            if (ok) root.app.toast("Your iPhone is restarting. Type its passcode when it's back.", "ok")
            else root.app.toastError(d)
          })
        }
      })
    })
  }

  SettingRow {
    Layout.fillWidth: true
    title: "Sysdiagnose"
    description: "iOS's full diagnostic archive, for problems the logs don't explain. It contains personal data."
    ActionButton {
      text: root.collecting ? "Cancel" : "Collect…"
      glyph: root.collecting ? Model.Glyph.close : Model.Glyph.logs
      enabled: root.svc.connected || root.collecting
      onClicked: root.collecting ? root.cancel() : root.collect()
    }
  }

  ProgressTrack {
    Layout.fillWidth: true
    Layout.bottomMargin: Theme.gapSm
    visible: root.collecting
    indeterminate: root.diag.phase === "collecting"
    value: root.diag.total ? root.diag.bytes / root.diag.total : 0
    label: root.diag.phase === "copying" ? "Copying " + Model.formatBytes(root.diag.bytes) + " of " + Model.formatBytes(root.diag.total)
                                         : "Your iPhone is collecting. This takes several minutes."
  }

  ErrorState {
    Layout.fillWidth: true
    visible: root.diag.phase === "failed"
    banner: true
    app: root.app
    error: root.diag.error || null
    onRetry: root.collect()
  }

  RowLayout {
    Layout.fillWidth: true
    Layout.bottomMargin: Theme.gapSm
    visible: root.diag.phase === "done"
    spacing: Theme.buttonGap
    Icon { glyph: Model.Glyph.checkCircle; color: Theme.levelColor("ok") }
    AppText {
      Layout.fillWidth: true
      size: "small"; tone: "dim"; elide: Text.ElideMiddle
      text: (root.diag.name || "") + " · " + Model.formatBytes(root.diag.bytes)
    }
    ActionButton { compact: true; text: "Show in folder"; glyph: Model.Glyph.folderOpen; onClicked: root.app.showInFolder(root.diag.path) }
  }

  SettingRow {
    Layout.fillWidth: true
    title: "Restart iPhone"
    description: "Closes every app. The iPhone needs its passcode afterwards."
    ActionButton {
      text: "Restart…"; glyph: Model.Glyph.restart; kind: "danger"
      busy: root.asking
      enabled: root.svc.connected
      onClicked: root.restart()
    }
  }
}
