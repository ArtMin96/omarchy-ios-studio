import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../components/common"
import "../core"
import "../components/settings"
import "../lib/CallSetup.js" as CallSetup
import "../lib/Model.js" as Model

// Settings: preferences in ~/.config/ios-studio/settings.json, plus desktop
// integration (launcher key, window rule) done by the helper's `app` group.
PageFrame {
  id: page
  required property var app

  title: "Settings"
  subtitle: "Preferences are saved as you change them."

  Resource { id: integrationRes; fetch: page.app.cli.fetcher(["app", "status"]) }   // helper `app status`
  Resource { id: aboutRes; fetch: page.app.cli.fetcher(["app", "about"]) }          // helper `app about`
  readonly property var integration: integrationRes.data
  readonly property var integrationError: integrationRes.error
  readonly property var about: aboutRes.data
  property bool windowBusy: false
  property bool opaqueBusy: false

  function refresh() {
    integrationRes.load(true)
    aboutRes.load(true)
    page.app.callSetup.load(page.integration !== null)     // the first load comes with the page (CallSetupService.shown)
  }
  function activated(params) {
    if (!page.integration) refresh()
    var p = params || {}
    if (p.section === "editor" || p.tab === "editor") {
      page.app.projects.loadEditors()
      Qt.callLater(function() { page.pinToTop(editorSection) })
    }
    if (p.section === "agents" || p.tab === "agents" || String(p.action || "").indexOf("agents") === 0) {
      agents.refresh()
      if (p.action === "agents-repair") agents.prepare(true)
      Qt.callLater(function() { page.pinToTop(agents) })
    }
    // Settings › Phone calls: app.nav("settings", { section: "calls" }), `ios-studio settings:calls`, and the fix of an
    // error of the `calls` group ({page: "settings", section: "calls"}, or with an action such as "contacts-install").
    // It shows the section and switches nothing.
    if (page.wantsCalls(p)) Qt.callLater(function() { page.pinToTop(callsSection) })
    // Settings › Project folders (where to type a folder when the desktop has no chooser):
    // app.nav("settings", { section: "projects" }), the `projects pick-folder` error's fix.
    if (p.section === "projects") {
      Qt.callLater(function() { page.pinToTop(foldersCard); foldersFlash.restart(); rootField.forceActiveFocus() })
    }
    // Settings › General › Toolchain versions (the update channel): app.nav("settings", { section: "updates" })
    if (p.section === "updates" || p.section === "channel" || p.section === "toolchain") {
      Qt.callLater(function() { page.pinToTop(channelRow); channelFlash.restart() })
    }
  }
  // "calls" under any of the names a link or a fix uses for a place (CallSetup.isSection: the section itself asks the same,
  // to offer no button that leads to where the user is).
  function wantsCalls(p) { return CallSetup.isSection(p) }
  Component.onCompleted: refresh()

  // Saved folders, or (until the user edits the list) the detected defaults the helper scans.
  function roots() {
    var saved = page.app.settings.projectRoots || []
    if (saved.length) return saved
    return page.app.projects ? (page.app.projects.defaultRoots || []) : []
  }
  function addRoot(path) {
    var p = String(path || "").trim()
    if (p === "") return
    if (p.indexOf("~/") === 0) p = page.app.home + p.substring(1)
    var r = roots().slice()
    if (r.indexOf(p) >= 0) { page.app.toast("That folder is already in the list"); return }
    r.push(p)
    page.app.setSetting("projectRoots", r)
    page.app.toast("Added " + p, "ok")
    if (page.app.projects && typeof page.app.projects.refresh === "function") page.app.projects.refresh()
  }
  function removeRoot(path) {
    page.app.confirm({
      title: "Stop looking in this folder?",
      message: path + "\n\nYour files stay where they are; iOS Studio just won't list projects from here.",
      confirmText: "Remove", destructive: true,
      onConfirm: function() {
        var r = roots().filter(function(x) { return x !== path })
        page.app.setSetting("projectRoots", r)
        if (page.app.projects && typeof page.app.projects.refresh === "function") page.app.projects.refresh()
      }
    })
  }

  function setWindowMode(mode) {
    page.windowBusy = true
    page.app.cli.call(["app", "window-rule", "--mode", mode], "",
      function(d) { page.windowBusy = false; page.app.toast(mode === "float" ? "iOS Studio will open as a floating window" : "iOS Studio will tile like other apps", "ok"); page.refresh() },
      function(e) { page.windowBusy = false; page.app.toastError(e); page.refresh() })
  }

  function setOpaque(on) {
    page.opaqueBusy = true
    page.app.cli.call(["app", "opacity", "--opaque", on ? "on" : "off"], "",
      function(d) { page.opaqueBusy = false; page.app.setSetting("opaqueWindow", on); page.app.toast(on ? "iOS Studio stays solid when Omarchy makes windows see-through" : "iOS Studio now follows Omarchy's window transparency", "ok"); page.refresh() },
      function(e) { page.opaqueBusy = false; page.app.toastError(e); page.refresh() })
  }

  // Uninstall: install.sh --uninstall turns off phone calls, removes the launcher entry, icon, hooks and Hyprland rules,
  // turns off automatic re-signing and disconnects the AI tools; then the app quits. The checkout, settings and
  // toolchain stay (Toolchain › Remove everything).
  // Phone calls are turned off here first, through the helper: its error comes with the button that leads to the
  // switch, and nothing is uninstalled. The script turns them off first too, and stops in the same way.
  // What didn't work is said in the card (`uninstallError`): the helper's error, or the script's own reason, which is
  // the last line it wrote to stderr.
  property bool uninstalling: false
  property var uninstallError: null
  readonly property int uninstallLimit: 300                    // seconds; its steps take a few, each with a limit of its own
  Process {
    id: uninstaller
    // Its end and the end of what it wrote come in either order. Done is done at once; a reason is waited for.
    property int code: 0
    property bool ended: false
    property bool read: false
    command: ["timeout", String(page.uninstallLimit), page.app.repoPath + "/install.sh", "--uninstall"]
    stderr: StdioCollector { id: uninstallSaid; onStreamFinished: { uninstaller.read = true; uninstaller.finish() } }
    onExited: function(exitCode) {
      if (exitCode === 0) { page.uninstalling = false; Qt.quit(); return }
      uninstaller.code = exitCode
      uninstaller.ended = true
      uninstaller.finish()
    }
    function finish() {
      if (!ended || !read) return
      page.uninstalling = false
      page.uninstallError = { code: "uninstall", message: page.uninstallReason(code, uninstallSaid.text) }
      page.app.callSetup.load(true)                            // phone calls may be off now
    }
  }
  // Why the script stopped, in its own words. `timeout` ends it with 124 and says nothing.
  function uninstallReason(code, said) {
    if (code === 124) return "iOS Studio wasn't uninstalled completely: it took too long and was stopped. Uninstall again to finish."
    var lines = String(said || "").trim().split("\n")
    var last = lines[lines.length - 1].trim()
    if (last === "") return "iOS Studio wasn't uninstalled. Something went wrong."
    return last.length > 300 ? last.substring(0, 299) + "…" : last
  }
  function uninstall() {
    page.uninstalling = true
    page.uninstallError = null
    page.app.cli.call(["calls", "disable"], "", function() { uninstaller.ended = uninstaller.read = false; uninstaller.running = true },
      function(e) {
        page.uninstalling = false
        page.uninstallError = Object.assign({}, e, { message: "iOS Studio wasn't uninstalled. " + Model.errorMessage(e) })
        page.app.callSetup.load(true)
      }, { timeout: 40000 })
  }
  function askUninstall() {
    page.app.confirm({
      title: "Uninstall iOS Studio?",
      message: "Removes iOS Studio from the app launcher, its icon, the ios-studio command, the theme hook and its Hyprland rules and shortcut, then quits."
               + "\n\nPhone calls and automatic re-signing are turned off, and AI tools are disconnected."
               + "\n\nSwift, xtool, the iOS SDK, your projects and your settings stay. To remove the toolchain too, use Toolchain › Remove everything first."
               + "\n\nThe app folder (" + page.app.repoPath.replace(page.app.home, "~") + ") stays; delete it to finish.",
      confirmText: "Uninstall",
      destructive: true,
      glyph: Model.Glyph.trash,
      onConfirm: function() { page.uninstall() }
    })
  }

  // Browse…: the desktop's folder chooser (helper `projects pick-folder`, the xdg-desktop-portal first).
  property bool picking: false
  function browseRoot() {
    if (page.picking || !page.app.projects) return
    page.picking = true
    var start = rootField.text.trim().replace(/^~(?=\/|$)/, page.app.home)
    page.app.projects.pickFolder(start, function(d) {
      page.picking = false
      if (d && d.path) page.addRoot(d.path)
    }, function() { page.picking = false })   // the service toasts the error with its fix link
  }

  // ---------------------------------------------------------------- projects
  // Every card here: header → first item 12 px (contentSpacing 0 + SettingRow's own top margin, or
  // contentSpacing gapLg); rows sit on the card's inner edges; cards are Theme.pageGap apart (PageFrame).
  Card {
    id: foldersCard
    Layout.fillWidth: true
    title: "Project folders"
    subtitle: "iOS Studio looks for xtool projects (Package.swift + xtool.yml) in these folders."
    glyph: Model.Glyph.folder
    contentSpacing: Theme.gapLg

    // Rows bleed into the card padding (ListRow.bleed), so the badges and the buttons sit on the card's
    // content edges; open and remove show on hover.
    ColumnLayout {
      Layout.fillWidth: true
      visible: page.roots().length > 0
      spacing: 0
      Repeater {
        model: page.roots()
        delegate: ListRow {
          required property var modelData
          required property int index
          Layout.fillWidth: true
          bleed: true
          glyph: Model.Glyph.folderOpen
          glyphBadge: true
          glyphColor: Theme.hueProjects
          title: String(modelData).replace(page.app.home, "~")
          subtitle: String(modelData).indexOf(page.app.home + "/") === 0 ? "In your home folder" : String(modelData)
          hasCursor: rowHover.hovered
          trailingOnHover: true
          HoverHandler { id: rowHover }
          onClicked: page.app.openPath(modelData)
          trailing: [
            IconButton { glyph: Model.Glyph.openExternal; tooltip: "Open folder"; onClicked: page.app.openPath(modelData) },
            IconButton { glyph: Model.Glyph.trash; tooltip: "Remove from list"; danger: true; onClicked: page.removeRoot(String(modelData)) }
          ]
        }
      }
    }
    AppText {
      visible: page.roots().length === 0
      text: "No folders yet. Add the folder where you keep your code."
      size: "small"; tone: "dim"
    }
    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.buttonGap
      AppTextField {
        id: rootField
        Layout.fillWidth: true
        placeholderText: "Add a folder, e.g. ~/Developer"
        onAccepted: { page.addRoot(text); text = "" }
      }
      // Add appears once there is something to add; Browse… picks a folder instead of typing it.
      ActionButton { visible: rootField.text.trim() !== ""; text: "Add"; glyph: Model.Glyph.plus; onClicked: { page.addRoot(rootField.text); rootField.text = "" } }
      ActionButton { text: "Browse…"; glyph: Model.Glyph.folderPlus; enabled: !page.picking; onClicked: page.browseRoot() }
    }
  }

  // The deep-link highlight on the Project folders card: an accent ring over the card's border that fades.
  Rectangle {
    id: foldersGlow
    parent: foldersCard
    z: 10
    anchors.fill: parent
    radius: foldersCard.radius
    color: Theme.tintFill(Commons.Color.accent, true)
    border.width: Style.normalBorderWidth
    border.color: Theme.tintBorder(Commons.Color.accent, true)
    opacity: 0
    SequentialAnimation {
      id: foldersFlash
      NumberAnimation { target: foldersGlow; property: "opacity"; to: 1; duration: Theme.durBase }
      PauseAnimation { duration: Theme.dur(1400) }
      NumberAnimation { target: foldersGlow; property: "opacity"; to: 0; duration: Theme.dur(600) }
    }
  }

  // ---------------------------------------------------------------- general
  Card {
    id: generalCard
    Layout.fillWidth: true
    title: "General"
    glyph: Model.Glyph.gear
    contentSpacing: 0

    SettingRow {
      title: "Default iPhone"
      description: "Used for Run when more than one iPhone is connected."
      AppSelect {
        showLabel: false
        width: Style.space(240)
        value: page.app.settings.defaultDevice || ""
        options: {
          var opts = [{ value: "", label: "First connected" }]
          var devs = page.app.device && page.app.device.devices ? page.app.device.devices : []
          for (var i = 0; i < devs.length; i++) {
            var d = devs[i]
            opts.push({ value: d.udid || d.id || "", label: d.name || d.udid || "iPhone" })
          }
          var cur = page.app.settings.defaultDevice || ""
          if (cur !== "" && !opts.some(function(o) { return o.value === cur })) opts.push({ value: cur, label: "Saved device (not connected)" })
          return opts
        }
        onChanged: function(v) { page.app.setSetting("defaultDevice", v) }
      }
    }
    SettingRow {
      title: "Notifications"
      description: "Desktop notifications when a build finishes, your iPhone connects or signing is about to expire — only while you're in another window."
      AppSwitch {
        checked: page.app.settings.notifications !== false
        onToggled: page.app.setSetting("notifications", !checked)
      }
    }
    SettingRow {
      title: "Re-sign apps automatically"
      description: "Free Apple IDs sign apps for 7 days. When an installed app is about to expire and your iPhone is connected, iOS Studio rebuilds and reinstalls it."
      note: page.app.settings.autoRenew ? "Renews " + (page.app.settings.autoRenewDays || 2) + " days before expiry" : ""
      AppSwitch {
        checked: !!page.app.settings.autoRenew
        onToggled: page.app.setSetting("autoRenew", !checked)
      }
    }
    // The toolchain update channel (machine-wide, so it lives here; Toolchain › Updates shows what it offers).
    // Deep link: app.nav("settings", { section: "updates" }).
    SettingRow {
      id: channelRow
      title: "Toolchain versions"
      description: "Tested: the versions this iOS Studio release was tested with. Latest: the newest releases of Swift, xtool and the iPhone tools, not tested with iOS Studio yet."
      ButtonGroupLite {
        options: [{ value: "tested", label: "Tested" }, { value: "latest", label: "Latest" }]
        value: page.app.toolchain.channel
        enabled: !page.app.toolchain.applying
        onPicked: function(v) { page.app.toolchain.setChannel(v) }
      }
    }
  }

  // The deep-link highlight on the channel row: an accent wash (bleeding like a row's hover wash) that fades.
  Rectangle {
    id: channelGlow
    parent: channelRow
    z: -1
    anchors.fill: parent
    anchors.leftMargin: -Theme.rowPadX
    anchors.rightMargin: -Theme.rowPadX
    radius: Theme.radiusSmall
    color: Theme.tintFill(Commons.Color.accent, true)
    border.width: Style.normalBorderWidth
    border.color: Theme.tintBorder(Commons.Color.accent, true)
    opacity: 0
    SequentialAnimation {
      id: channelFlash
      NumberAnimation { target: channelGlow; property: "opacity"; to: 1; duration: Theme.durBase }
      PauseAnimation { duration: Theme.dur(1400) }
      NumberAnimation { target: channelGlow; property: "opacity"; to: 0; duration: Theme.dur(600) }
    }
  }

  // ---------------------------------------------------------------- phone calls
  CallsSection { id: callsSection; Layout.fillWidth: true; app: page.app }

  // ---------------------------------------------------------------- code editor (+ Swift completion)
  EditorSection { id: editorSection; Layout.fillWidth: true; app: page.app }

  // ---------------------------------------------------------------- AI agents
  AgentsSection { id: agents; Layout.fillWidth: true; app: page.app }

  // ---------------------------------------------------------------- desktop
  Card {
    Layout.fillWidth: true
    title: "Desktop integration"
    subtitle: "Changes your Hyprland config safely: a backup is made first and the change is undone if Hyprland rejects it."
    glyph: Model.Glyph.window
    contentSpacing: 0
    actions: [ IconButton { glyph: Model.Glyph.refresh; tooltip: "Re-check"; onClicked: page.refresh() } ]

    ErrorState { Layout.fillWidth: true; Layout.topMargin: Theme.gapLg; visible: !!page.integrationError; banner: true; app: page.app; error: page.integrationError; onRetry: page.refresh() }

    // Pick the keys by pressing them; checked against Hyprland's bindings (components/settings/LauncherShortcutRow.qml).
    LauncherShortcutRow {
      app: page.app
      status: page.integration ? page.integration.keybinding : null
      onChanged: page.refresh()
    }
    SettingRow {
      title: "Window"
      description: "Tile like other apps, or open as a centred floating window."
      Spinner { visible: page.windowBusy; running: page.windowBusy; size: Style.font.body; anchors.verticalCenter: parent.verticalCenter }
      ButtonGroupLite {
        enabled: !page.windowBusy && !!page.integration
        options: [{ value: "tile", label: "Tile" }, { value: "float", label: "Float" }]
        value: page.integration ? page.integration.windowRule.mode : "tile"
        onPicked: function(v) { if (page.integration && v !== page.integration.windowRule.mode) page.setWindowMode(v) }
      }
    }
    SettingRow {
      title: "Keep the window solid"
      description: "Omarchy can make windows see-through (Window Transparency › Glassy, or Super + Backspace). This keeps iOS Studio solid, so text stays easy to read."
      AppSwitch {
        checked: page.integration ? page.integration.opaque === true : true
        busy: page.opaqueBusy || !page.integration
        interactive: !!page.integration && !page.opaqueBusy
        onToggled: page.setOpaque(!checked)
      }
    }
  }

  // ---------------------------------------------------------------- about
  Card {
    Layout.fillWidth: true
    title: "About iOS Studio"
    meta: "Version " + page.app.version + (page.about && page.about.commit ? " · " + page.about.commit : "")
    glyph: Model.Glyph.info
    contentSpacing: Theme.gapLg

    KeyValueList {
      Layout.fillWidth: true
      rows: [
        { label: "Omarchy", value: page.about ? page.about.omarchy : "" },
        { label: "Quickshell", value: page.about ? String(page.about.quickshell).replace(/ \(revision.*$/, "") : "" },
        { label: "App folder", value: page.app.repoPath.replace(page.app.home, "~"), copy: true },
        { label: "Settings", value: page.app.configDir.replace(page.app.home, "~") + "/settings.json", copy: true },
        { label: "Data", value: page.app.stateDir.replace(page.app.home, "~"), copy: true }
      ]
      onCopied: function(v) { page.app.toast("Copied") }
    }
    // footer: quiet pills, 8 px apart
    Flow {
      Layout.fillWidth: true
      spacing: Theme.buttonGap
      ActionButton { text: "Run setup again"; glyph: Model.Glyph.rocket; onClicked: page.app.nav("setup") }
      ActionButton { text: "Open settings folder"; glyph: Model.Glyph.folderOpen; kind: "ghost"; onClicked: page.app.openPath(page.app.configDir) }
      ActionButton { text: "Keyboard shortcuts"; glyph: Model.Glyph.keyboard; kind: "ghost"; onClicked: page.app.shortcutsOpen = true }
    }
  }

  // ---------------------------------------------------------------- danger zone
  Card {
    Layout.fillWidth: true
    prominent: true
    accent: Theme.errorTint
    title: "Uninstall iOS Studio"
    subtitle: "Removes the launcher entry, the ios-studio command and iOS Studio's Hyprland rules, turns off phone calls and automatic re-signing, then quits. Your projects, settings and the iOS toolchain stay."
    subtitleWrap: true                           // all of it, in a narrow window too: it says what is turned off
    glyph: Model.Glyph.trash
    contentSpacing: Theme.gapLg
    actions: [
      ActionButton {
        text: "Uninstall"
        glyph: Model.Glyph.trash
        kind: "danger"
        busy: page.uninstalling
        enabled: !page.uninstalling
        onClicked: page.askUninstall()
      }
    ]
    // Why it wasn't uninstalled. Phone calls that couldn't be turned off: the error's button leads up to Settings ›
    // Phone calls.
    ErrorState {
      Layout.fillWidth: true
      visible: !!page.uninstallError
      banner: true
      showRetry: false                           // "Uninstall" above is the way to try again
      app: page.app
      error: page.uninstallError
    }
    Flow {
      Layout.fillWidth: true
      ActionButton {
        text: "Remove the toolchain first…"
        glyph: Model.Glyph.arrowRight
        onClicked: page.app.nav("toolchain", { action: "remove-all" })
      }
    }
  }
}
