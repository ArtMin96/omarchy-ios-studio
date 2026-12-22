import QtQuick
import QtQuick.Layouts
import qs.Commons
import "../common"
import "../../core"
import "../../lib/Model.js" as Model

// iPhone › Appearance: the phone's display settings (light/dark, text size, contrast, motion, ...) for testing an
// app in different conditions. They are the user's real settings: the daemon remembers their own values, each
// changed row says what that was, and Restore puts everything back. Protocol: appearance.* in docs/deviced-protocol.md.
ColumnLayout {
  id: root
  required property var app
  readonly property var svc: app.device
  property bool active: false               // the tab is on screen (DevicePage)

  Resource {
    id: look
    active: root.active && root.svc.connected
    autoLoad: true
    fetch: root.svc.fetcher("appearance.get")
    onSucceeded: function(d) { root.svc.appearanceChanged = d.changed }
  }
  readonly property int changed: look.data ? look.data.changed : 0
  readonly property bool held: !!look.data && !!look.data.heldBy     // a screenshot matrix is varying them
  property string setting: ""               // the setting being changed right now
  property bool restoring: false
  readonly property bool busy: setting !== "" || restoring

  spacing: Theme.pageGap

  function row(key) {
    var rows = look.data ? look.data.settings : []
    for (var i = 0; i < rows.length; i++) if (rows[i].key === key) return rows[i]
    return { key: key, value: null, readable: true, available: false, changed: false, original: null }
  }

  function change(key, value) {
    if (root.busy) return
    var values = {}
    values[key] = value
    root.setting = key
    root.svc.request("appearance.set", { values: values }, function(ok, d) {
      root.setting = ""
      if (!ok) { root.app.toastError(d); look.load(true); return }
      look.set(d)
      if (d.unconfirmed && d.unconfirmed.length) root.app.toast("Your iPhone hasn't taken that change. Unlock it and try again.", "warn")
    })
  }

  function restore() {
    root.restoring = true
    root.svc.request("appearance.reset", {}, function(ok, d) {
      root.restoring = false
      if (!ok) { root.app.toastError(d); look.load(true); return }
      look.set(d)
      if (d.failed.length) root.app.toast("Some settings didn't go back. Check Display & Brightness and Accessibility on your iPhone.", "warn")
      else root.app.toast("Your iPhone's display settings are back", "ok")
    })
  }

  Connections {
    target: root.svc
    function onDaemonEvent(name, data) {     // changed by an agent, or a screenshot matrix ended
      if (name === "appearance" && root.active && !root.busy && look.loaded) look.set(data)
    }
  }

  // ---------------------------------------------------------------- summary + restore
  // Not a Card header: its actions sit on the title's line, and here Restore belongs to both lines.
  Card {
    Layout.fillWidth: true
    prominent: root.changed > 0 || root.held
    accent: Theme.warn
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapLg
      IconBadge {
        Layout.alignment: Qt.AlignVCenter
        glyph: Model.Glyph.contrast
        tint: root.changed || root.held ? Theme.warn : Theme.hueDevice
      }
      ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        spacing: Theme.gapXxs
        AppText {
          Layout.fillWidth: true
          size: "title"; strong: true
          wrapMode: Text.Wrap
          text: root.held ? "A screenshot run is changing these"
              : root.changed ? Model.plural(root.changed, "setting") + " changed by iOS Studio" : "Test in other conditions"
        }
        AppText {
          Layout.fillWidth: true
          size: "small"; tone: "dim"
          wrapMode: Text.Wrap
          text: root.held ? "It puts them back when it ends. Restore does it now."
              : root.changed ? "The whole iPhone stays like this until you restore."
              : "Your own settings are remembered: one press puts them back."
        }
      }
      ActionButton {
        readonly property bool useful: root.changed > 0 || root.held
        Layout.alignment: Qt.AlignVCenter
        text: "Restore"; glyph: Model.Glyph.undo
        kind: useful ? "primary" : "secondary"
        busy: root.restoring
        disabled: !useful || !root.svc.connected || root.setting !== ""
        tooltip: useful ? "" : "Everything is as you had it"
        onClicked: root.restore()
      }
    }
  }

  // ---------------------------------------------------------------- the settings
  StateView {
    Layout.fillWidth: true
    app: root.app
    resource: look
    errorTitle: "Couldn't read the display settings"
    skeletonLines: 6; skeletonRowHeight: Theme.rowHeight
    contentSpacing: Theme.pageGap

    Card {
      Layout.fillWidth: true
      title: "Display"
      glyph: Model.Glyph.textSize
      glyphBadge: true
      glyphColor: Theme.hueDevice
      contentSpacing: 0
      LookRow {
        key: "style"; title: "Appearance"
        ButtonGroupLite {
          options: [{ value: "light", label: "Light" }, { value: "dark", label: "Dark" }]
          value: root.row("style").value || ""
          onPicked: function(v) { root.change("style", v) }
        }
      }
      LookRow {
        key: "textSize"; title: "Text size"
        description: "The Accessibility sizes are where text gets cut off."
        AppSelect {
          id: sizes
          readonly property string now: root.row("textSize").value || ""
          width: Style.space(200)
          showLabel: false
          options: Model.TEXT_SIZES
          onNowChanged: value = now
          Component.onCompleted: value = now
          onChanged: function(v) { root.change("textSize", v) }
          Connections { target: root; function onSettingChanged() { if (root.setting === "") sizes.value = sizes.now } }
        }
      }
      LookRow {
        key: "liquidGlass"; title: "Liquid Glass opacity"
        ButtonGroupLite {
          options: [{ value: "0", label: "0%" }, { value: "0.5", label: "50%" }, { value: "1", label: "100%" }]
          value: root.row("liquidGlass").value === null ? "" : String(root.row("liquidGlass").value)
          onPicked: function(v) { root.change("liquidGlass", Number(v)) }
        }
      }
    }

    Card {
      Layout.fillWidth: true
      title: "Accessibility"
      glyph: Model.Glyph.accessibility
      glyphBadge: true
      glyphColor: Theme.hueDevice
      contentSpacing: 0
      LookRow {
        key: "increaseContrast"; title: "Increase Contrast"
        // no switch: before the first change nobody knows whether it's on
        ButtonGroupLite {
          options: [{ value: "Off", label: "Off" }, { value: "On", label: "On" }]
          value: Model.appearanceText("increaseContrast", root.row("increaseContrast").value)
          onPicked: function(v) { root.change("increaseContrast", v === "On") }
        }
      }
      LookSwitch { key: "reduceMotion"; title: "Reduce Motion"; description: "Fades instead of slides and zooms." }
      LookSwitch { key: "reduceTransparency"; title: "Reduce Transparency"; description: "Solid backgrounds instead of blur." }
      LookRow {
        key: "colorFilter"; title: "Red/green colour filter"
        description: "Protanopia. Shows whether something is told apart by colour alone."
        AppSwitch {
          checked: root.row("colorFilter").value !== null && root.row("colorFilter").value !== "off"
          busy: root.setting === "colorFilter"
          onToggled: root.change("colorFilter", checked ? "off" : "Protanopia")
        }
      }
      LookSwitch { key: "showBorders"; title: "Show borders"; description: "Outlines the layout of every view." }
    }
  }

  // A setting: what it was before, when changed; hidden when this iPhone's iOS doesn't have it.
  component LookRow: SettingRow {
    required property string key
    readonly property var state_: root.row(key)
    visible: state_.available
    enabled: root.svc.connected && !root.held && !root.restoring
    readonly property string fallback: key === "liquidGlass" ? "100%" : "Off"
    note: !state_.readable ? (state_.changed ? "Restore sets it to " + fallback + ": your iPhone can't tell what yours was."
                                             : "Your iPhone can't tell what this is set to. Restore sets it to " + fallback + ".")
        : state_.changed ? "Yours: " + Model.appearanceText(key, state_.original) : ""
    noteLevel: state_.changed ? "warn" : "dim"
  }
  component LookSwitch: LookRow {
    id: sw
    AppSwitch {
      checked: sw.state_.value === true
      busy: root.setting === sw.key
      onToggled: root.change(sw.key, !checked)
    }
  }
}
