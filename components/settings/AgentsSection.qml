import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../core"
import "../../lib/Model.js" as Model

// Settings › AI agents: one-click registration of iOS Studio's MCP server with the AI coding tools
// installed on this computer (helper `agents` group, see docs/mcp.md).
//   AgentsSection { Layout.fillWidth: true; app: page.app }
// prepare(repair) and refresh() are public so the page can deep-link into them.
Card {
  id: root
  required property var app

  title: "AI agents"
  subtitle: "Let AI coding tools like Claude Code build, run and debug your iPhone apps through iOS Studio."
  glyph: Model.Glyph.robot
  contentSpacing: 0      // the groups below set their own gaps (SettingRows carry theirs)
  actions: [
    IconButton { glyph: Model.Glyph.help; tooltip: "How it works"; onClicked: root.app.openPath(root.app.repoPath + "/docs/mcp.md") },
    IconButton { glyph: Model.Glyph.refresh; tooltip: "Check again"; busy: root.loading; onClicked: root.refresh() }
  ]

  Resource { id: listRes; fetch: root.app.cli.fetcher(["agents", "list"]) }   // helper `agents list`
  readonly property var info: listRes.data
  readonly property var error: listRes.error
  readonly property bool loading: listRes.busy
  property var busy: ({})              // client id -> "connect" | "disconnect" | "test"
  property bool preparing: false
  property string prepareDetail: ""
  property var prepareError: null

  readonly property var server: info ? info.server : null
  readonly property var clients: info ? info.clients : []
  readonly property int installedCount: clients.filter(function(c) { return c.installed }).length
  readonly property int connectedCount: clients.filter(function(c) { return c.registered }).length
  readonly property bool demoMode: !!root.app.settings.agentsDemo

  readonly property var glyphs: ({
    claude: Model.Glyph.asterisk, codex: Model.Glyph.hexagon, opencode: Model.Glyph.consoleLine,
    cursor: Model.Glyph.cursorArrow, gemini: Model.Glyph.starFour, crush: Model.Glyph.heart, zed: Model.Glyph.lightning
  })

  function refresh() { listRes.load(true) }
  Component.onCompleted: refresh()

  function _busy(id, what) {
    var b = Object.assign({}, root.busy)
    if (what) b[id] = what; else delete b[id]
    root.busy = b
  }

  function connect(c) {
    _busy(c.id, "connect")
    var args = ["agents", "connect", "--client", c.id]
    if (root.demoMode) args.push("--demo")
    root.app.cli.call(args, "",
      function(d) {
        _busy(c.id, "")
        root.app.toast(c.name + " is connected" + (d.demo ? " in demo mode" : "") + ". " + (d.restartHint || ""), "ok")
        refresh()
        if (root.server && !root.server.ready && !root.preparing) prepare(false)
      },
      function(e) { _busy(c.id, ""); root.app.toastError(e); refresh() })
  }

  function askDisconnect(c) {
    root.app.confirm({
      title: "Disconnect " + c.name + "?",
      message: c.name + " won't be able to use iOS Studio anymore. Nothing else in its settings changes"
               + (c.method === "file" ? ", and a backup of " + c.whereShort + " is saved first." : ".")
               + "\n\nYou can connect it again any time.",
      confirmText: "Disconnect",
      destructive: true,
      glyph: Model.Glyph.linkOff,
      onConfirm: function() {
        _busy(c.id, "disconnect")
        root.app.cli.call(["agents", "disconnect", "--client", c.id], "",
          function(d) { _busy(c.id, ""); root.app.toast(c.name + " is disconnected", "ok"); refresh() },
          function(e) { _busy(c.id, ""); root.app.toastError(e); refresh() })
      }
    })
  }

  function test(c) {
    _busy(c.id, "test")
    root.app.cli.call(["agents", "test", "--client", c.id], "",
      function(d) {
        _busy(c.id, "")
        root.app.toast(c.name + " can use " + d.tools + " iOS Studio tools" + (d.demo ? " (demo data)" : ""), "ok")
      },
      function(e) { _busy(c.id, ""); root.app.toastError(e) },
      { timeout: 200000 })
  }

  function copySnippet(c) {
    if (!c.snippet) return
    root.app.copyText(c.snippet.text, c.snippet.where ? "the config. Paste it into " + c.snippet.where
                                                      : "the command. Run it in a terminal to connect " + c.name)
  }

  function prepare(repair) {
    if (prepStream.running) return
    root.preparing = true
    root.prepareError = null
    root.prepareDetail = "Starting…"
    prepStream.start(repair ? ["agents", "prepare", "--repair"] : ["agents", "prepare"])
  }

  Stream {
    id: prepStream
    onEvent: function(ev) {
      if (ev.event === "progress" && ev.detail) root.prepareDetail = ev.detail
      else if (ev.event === "step" && ev.state === "running") root.prepareDetail = ev.detail || ev.title
    }
    onFinished: function(ok, data, error) {
      root.preparing = false
      if (ok) { root.app.toast("The iOS Studio server is ready", "ok"); root.prepareError = null }
      else root.prepareError = error || { code: "failed", message: "Couldn't set up the server." }
      root.refresh()
    }
  }

  // ---------------------------------------------------------------- server status
  readonly property string serverLevel: root.preparing ? "busy"
                                      : root.prepareError ? "error"
                                      : !root.server ? "info"
                                      : root.server.ready ? "ok" : "warn"

  // Row anatomy as ListRow: a 28 px IconBadge, 12 px, title + line, the flexible gap, then the action.
  RowLayout {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapLg
    spacing: Theme.gapLg

    IconBadge {
      Layout.alignment: Qt.AlignTop
      readonly property string lv: root.serverLevel === "busy" ? "info" : root.serverLevel
      glyph: root.serverLevel === "ok" ? Model.Glyph.check
           : root.serverLevel === "error" ? Model.Glyph.error
           : root.serverLevel === "busy" ? Model.Glyph.sync
           : Model.Glyph.download
      spinning: root.preparing
      tint: lv === "info" ? Commons.Color.accent : Theme.levelColor(lv)
    }
    ColumnLayout {
      Layout.fillWidth: true
      spacing: Theme.gapXxs
      AppText { Layout.fillWidth: true; text: "iOS Studio server"; strong: true }
      AppText {
        Layout.fillWidth: true
        wrapMode: Text.Wrap; lineHeight: 1.2
        size: "small"; tone: "dim"
        text: root.preparing ? "Getting the server ready. This takes a few seconds, longer the first time."
            : root.prepareError ? "The server isn't ready yet."
            : !root.server ? "Checking…"
            : root.server.ready ? "Ready. Your AI tool starts it by itself whenever it needs iOS Studio."
            : root.server.state === "outdated" ? "An update is waiting. Prepare it now so your AI tool doesn't have to wait."
            : "Not set up yet. Prepare it now (a one-time download of about 30 MB) so your AI tool starts instantly."
      }
      ProgressTrack {
        Layout.fillWidth: true
        Layout.topMargin: Theme.gapSm
        visible: root.preparing
        indeterminate: true
        label: root.prepareDetail
      }
    }
    ActionButton {
      Layout.alignment: Qt.AlignVCenter
      visible: !!root.server
      text: root.server && root.server.ready && !root.prepareError ? "Check" : "Prepare"
      glyph: root.server && root.server.ready && !root.prepareError ? Model.Glyph.refresh : Model.Glyph.download
      kind: root.server && !root.server.ready ? "primary" : "secondary"
      compact: true
      busy: root.preparing
      tooltip: root.server ? "Python environment: " + root.server.venvShort : ""
      onClicked: root.prepare(false)
    }
  }

  ErrorState {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapMd
    visible: !!root.prepareError && !root.preparing
    banner: true
    app: root.app
    error: root.prepareError
    showRetry: true
    retryText: "Rebuild"
    onRetry: root.prepare(true)
  }

  // ---------------------------------------------------------------- tools
  SectionHeader {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapXl
    Layout.bottomMargin: Theme.gapMd
    text: "Your AI tools"
    trailing: [ Badge {
      visible: !!root.info
      quiet: root.connectedCount === 0
      text: root.info ? (root.connectedCount > 0 ? root.connectedCount + " connected" : root.installedCount + " found") : ""
    } ]
  }

  ErrorState {
    Layout.fillWidth: true
    visible: !!root.error && !root.info
    banner: true
    app: root.app
    error: root.error
    onRetry: root.refresh()
  }

  Skeleton {
    Layout.fillWidth: true
    visible: !root.info && !root.error
    lines: 4
    rowHeight: Theme.rowHeight
    gap: Theme.gapXs
  }

  // One switch row per tool, with ListRow's geometry and `bleed` (a custom row for the status pill beside the
  // name): it reaches Theme.rowPadX into the card padding on both sides and insets its content by the same, so
  // the badge and the switch sit on the card's content edges. Clicking the row flips the switch; the copy and
  // test buttons show on hover.
  Repeater {
    model: root.clients
    delegate: Rectangle {
      id: row
      required property var modelData
      required property int index
      readonly property var c: modelData
      readonly property string busyState: root.busy[c.id] || ""
      readonly property bool usable: c.installed || c.registered
      readonly property bool hot: usable && (rowHover.hovered || sw.hot)
      readonly property string pillLevel: c.stale ? "warn" : c.registered ? "ok" : "info"
      readonly property string pillText: c.stale ? "Needs update" : c.registered ? (c.demo ? "Connected · demo" : "Connected") : ""

      Layout.fillWidth: true
      Layout.leftMargin: -Theme.rowPadX
      Layout.rightMargin: -Theme.rowPadX
      implicitHeight: Theme.rowHeight + Theme.gapSm * 2
      radius: Theme.radiusSmall
      color: hot ? Theme.hoverWash : "transparent"
      Behavior on color { ColorAnimation { duration: Theme.durHover } }

      function flip() {
        if (!row.usable || row.busyState !== "" || row.c.error) return
        if (row.c.registered && !row.c.stale) root.askDisconnect(row.c)
        else if (!row.c.registered) root.connect(row.c)
      }

      HoverHandler { id: rowHover; cursorShape: row.usable ? Qt.PointingHandCursor : Qt.ArrowCursor }
      TapHandler { enabled: row.usable; onTapped: row.flip() }

      RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.rowPadX
        anchors.rightMargin: Theme.rowPadX
        spacing: Theme.gapLg
        opacity: row.usable ? 1 : 0.55

        IconBadge {
          glyph: root.glyphs[row.c.id] || Model.Glyph.robot
          tint: row.c.registered ? Commons.Color.accent : Commons.Color.foreground
          fillAlpha: row.c.registered ? 0.15 : 0.07
          glyphColor: row.c.registered ? Commons.Color.accent : (row.c.installed ? Commons.Color.foreground : Theme.dim)
        }

        ColumnLayout {
          Layout.fillWidth: true
          spacing: Theme.gapXxs
          RowLayout {
            Layout.fillWidth: true
            spacing: Theme.gapMd
            AppText { text: row.c.name; strong: true; elide: Text.ElideRight; Layout.maximumWidth: row.width * 0.4 }
            StatusPill { visible: row.pillText !== ""; dot: true; compact: true; level: row.pillLevel; text: row.pillText }
            Item { Layout.fillWidth: true }
          }
          AppText {
            Layout.fillWidth: true
            size: "small"; tone: row.c.error ? "warn" : "dim"
            elide: Text.ElideMiddle
            text: row.c.error ? row.c.error.message
                : !row.c.installed && !row.c.registered ? "Not installed"
                : row.c.stale ? "Points to an old copy of iOS Studio (" + (row.c.command || "").replace(root.app.home, "~") + ")"
                : row.c.registered ? (row.c.method === "cli" ? "Set up through " + row.c.name + "'s own settings" : "Saved in " + row.c.whereShort)
                : row.c.method === "cli" ? "Connects through " + row.c.name + "'s own settings"
                : "Adds one entry to " + row.c.fileShort
          }
        }

        // Hover tools, left of the switch; they take no room until shown (the switch is always last, so the
        // switches still line up), and a row without a switch ends with them.
        Row {
          spacing: Theme.gapXs
          Layout.alignment: Qt.AlignVCenter
          visible: rowHover.hovered && (copyBtn.visible || testBtn.visible)
          IconButton {
            id: copyBtn
            visible: !!row.c.snippet
            glyph: Model.Glyph.copy
            tooltip: "Copy setup snippet"
            onClicked: root.copySnippet(row.c)
          }
          IconButton {
            id: testBtn
            visible: row.c.registered && !row.c.stale
            glyph: Model.Glyph.testTube
            tooltip: "Test the connection"
            busy: row.busyState === "test"
            enabled: row.busyState === ""
            onClicked: root.test(row.c)
          }
        }
        ActionButton {
          Layout.alignment: Qt.AlignVCenter
          visible: !!row.c.stale
          compact: true
          text: "Update"
          glyph: Model.Glyph.sync
          busy: row.busyState === "connect"
          enabled: row.busyState === "" && !row.c.error
          onClicked: root.connect(row.c)
        }
        AppSwitch {
          id: sw
          Layout.alignment: Qt.AlignVCenter
          visible: row.usable
          enabled: !row.c.error
          checked: !!row.c.registered
          busy: row.busyState === "connect" || row.busyState === "disconnect"
          onToggled: row.flip()
        }
      }
    }
  }

  // ---------------------------------------------------------------- new projects, demo + safety
  SettingRow {
    Layout.topMargin: Theme.gapMd
    title: "Add agent instructions to new apps"
    description: "New and converted projects get AGENTS.md and CLAUDE.md, which tell coding agents to build through iOS Studio instead of Xcode. Existing files are never changed."
    AppSwitch {
      checked: root.app.settings.agentInstructions !== false
      onToggled: root.app.setSetting("agentInstructions", !checked)
    }
  }

  SettingRow {
    title: "Connect in demo mode"
    description: "Tools you connect next see a made-up iPhone, Apple ID and projects, so you can try things out without changing anything real."
    AppSwitch {
      checked: root.demoMode
      onToggled: root.app.setSetting("agentsDemo", !checked)
    }
  }

  // A quiet closing note on the card's edges (no inner box, so nothing is inset twice).
  Rectangle { Layout.fillWidth: true; implicitHeight: Style.spacing.hairline; color: Theme.hairline }
  RowLayout {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapLg
    spacing: Theme.gapLg
    IconBadge { Layout.alignment: Qt.AlignTop; glyph: Model.Glyph.shieldCheck; tint: Theme.success }
    ColumnLayout {
      Layout.fillWidth: true
      spacing: Theme.gapXxs
      AppText { Layout.fillWidth: true; text: "You stay in charge"; strong: true }
      AppText {
        Layout.fillWidth: true
        wrapMode: Text.Wrap; lineHeight: 1.2
        size: "small"; tone: "dim"
        text: "Agents can't sign in to your Apple ID, pair your iPhone or delete anything on their own. Those steps open here in iOS Studio for you, and anything that removes something asks you first."
      }
    }
  }
}
