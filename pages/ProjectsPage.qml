import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../components/common"
import "../components/projects"
import "../lib/Model.js" as Model

// Projects (projects slice): your xtool apps, Run on iPhone, .ipa builds, 7-day renewal,
// new-app templates, project settings checks (each card's warnings pill), watch mode (compile on save, app.watch:
// in each card's Run menu, `w` for the highlighted one), format and lint (⋮ › Code › Format project… / Lint
// project, `F` / `L` for the highlighted one: ProjectFormatSheet, style warnings in the drawer's
// Problems), Swift packages (⋮ › Code › Packages…, `P`: ProjectPackagesSheet), the app icon (⋮ › Project › Set
// icon…: ProjectIconSheet; deep link {action: "icon", path}), hot reload (each card's chip, `H` for the highlighted
// one; app.hotReload; deep links {action: "hot-reload-start" | "hot-reload-stop" | "hot-reload-restart" |
// "hot-reload-enable", path}), unit tests (⋮ › Build › Run tests, `T` for the highlighted one: ProjectTestsSheet;
// deep link {action: "test", path}) and the build drawer. `m` opens the highlighted card's ⋮ menu.
Item {
  id: page
  required property var app
  readonly property var svc: app.projects

  property int cursor: 0
  property bool panelOpen: false
  property string query: ""

  readonly property real panelWidth: Math.max(Style.space(440), Math.min(Style.space(620), width * 0.48))
  readonly property bool pushLayout: width - panelWidth >= Style.space(620)

  readonly property var shown: svc.items.filter(function(p) {
    return Model.matches((p.name || "") + " " + (p.bundleId || "") + " " + (p.displayPath || ""), page.query)
  })
  // Names two listed apps share (a copy of an app in another folder): their build rows name the folder too.
  readonly property var sharedNames: Model.sharedNames(svc.items)
  readonly property var expiring: svc.items.filter(function(p) {
    return p.signing && p.signing.daysLeft !== null && p.signing.daysLeft !== undefined && p.signing.daysLeft < 2
  }).sort(function(a, b) { return a.signing.daysLeft - b.signing.daysLeft })

  // ---------------------------------------------------------------- page contract
  function activated(params) {
    var p = params || {}
    if (svc.status === "unknown") svc.refresh()
    else svc.checkAll()            // project settings checks (skipped for ones checked in the last minute)
    app.hotReload.refresh()
    if (p.action === "new") Qt.callLater(function() { newSheet.open() })
    else if (p.action === "renew") {
      var target = p.path ? svc.projectByPath(p.path) : (page.expiring[0] || null)
      if (target) { svc.renew(target); page.panelOpen = true }
      else app.toast("Nothing needs re-signing right now.", "info")
    }
    else if (p.action === "run" && p.path) { var t = svc.projectByPath(p.path); if (t) { svc.run(t); page.panelOpen = true } }
    else if (p.action === "build" || p.action === "log" || p.action === "open-diagnostic") page.panelOpen = true
    else if (p.action === "add") page.addExisting()
    else if (p.action === "retry") { if (svc.build.path) { svc.runAgain(); page.panelOpen = true } }
    else if (p.action === "reveal" && p.path) { var r = svc.projectByPath(p.path); svc.reveal(r || { path: p.path }) }
    else if (p.action === "convert" && p.path) svc.convert(p.path)
    else if (p.action === "icon" && p.path) {
      const ip = svc.projectByPath(p.path)
      if (ip) Qt.callLater(function() { iconSheet.openFor(ip) })
    }
    else if (p.action === "build-settings") {
      var bp = p.path ? svc.projectByPath(p.path) : (svc.build.path ? svc.projectByPath(svc.build.path) : null)
      if (bp) Qt.callLater(function() { buildSettingsSheet.openFor(bp) })
    }
    else if (String(p.action || "").indexOf("hot-reload-") === 0) {
      // A hot reload fix from elsewhere (a toast, the MCP server): its project, else the one session that shows.
      let hp = p.path ? svc.projectByPath(p.path) : null
      if (!hp) { const ks = Object.keys(app.hotReload.entries); if (ks.length === 1) hp = svc.projectByPath(ks[0]) }
      if (hp) app.hotReload.runFix(hp, { action: p.action })
    }
    else if (p.action === "test" && p.path) {
      const tp = svc.projectByPath(p.path)
      if (tp) Qt.callLater(function() { testsSheet.openFor(tp, false) })
    }
    else if (p.action === "remove" && p.path) {
      var gone = svc.projectByPath(p.path) || { path: p.path, name: p.path.split("/").pop(), displayPath: p.path.replace(app.home, "~") }
      svc.remove(gone)
    }
  }

  function refresh() { svc.refresh() }
  function lookIn() {
    var home = page.app.home
    var r = (svc.roots || []).map(function(x) { return String(x).indexOf(home) === 0 ? "~" + String(x).substring(home.length) : String(x) })
    var dir = svc.defaultDir ? (svc.defaultDir.indexOf(home) === 0 ? "~" + svc.defaultDir.substring(home.length) : svc.defaultDir) : "~/Developer"
    return r.length ? r.join(", ") : dir + " (new apps go there)"
  }
  function focusSearch() { search.focusField() }

  function goBack() { if (page.panelOpen) page.panelOpen = false }

  function handleKey(event) {
    var a = Model.keyAction(event)
    var n = page.shown.length
    if (a === "down" && n) { page.cursor = Math.min(n - 1, page.cursor + 1); frame.scrollToItem(cards.itemAt(page.cursor)); return true }
    if (a === "up" && n) { page.cursor = Math.max(0, page.cursor - 1); frame.scrollToItem(cards.itemAt(page.cursor)); return true }
    if (a === "home" && n) { page.cursor = 0; frame.scrollToItem(cards.itemAt(0)); return true }
    if (a === "end" && n) { page.cursor = n - 1; frame.scrollToItem(cards.itemAt(n - 1)); return true }
    var cur = n ? page.shown[Math.min(page.cursor, n - 1)] : null
    if (a === "activate" && cur) { page.runProject(cur); return true }
    if (event.text === "n") { newSheet.open(); return true }
    if (event.text === "B" && cur) { page.startKind(cur, "compile"); return true }
    if (event.text === "b") { page.panelOpen = !page.panelOpen; return true }
    if (event.text === "e" && cur) { svc.openInEditor(cur); return true }
    if (event.text === "o" && cur) { svc.reveal(cur); return true }
    if (event.text === "m" && cur) { var it = cards.itemAt(page.cursor); if (it) it.toggleMenu(); return true }
    if (event.text === "a") { page.addExisting(); return true }
    if (event.text === "w" && cur) { page.toggleWatch(cur); return true }
    if (event.text === "F" && cur) { formatSheet.openFor(cur); return true }
    if (event.text === "L" && cur) { page.lintProject(cur); return true }
    if (event.text === "P" && cur) { packagesSheet.openFor(cur); return true }
    if (event.text === "D" && cur) { app.editorDebug.toggle(cur); return true }
    if (event.text === "H" && cur) { app.hotReload.toggle(cur); return true }
    if (event.text === "T" && cur) { page.runTests(cur); return true }
    return false
  }

  // ---------------------------------------------------------------- actions
  function runProject(p) { svc.run(p); if (svc.building) page.panelOpen = true }
  function startKind(p, kind) {
    if (kind === "ipa") svc.buildIpa(p)
    else if (kind === "compile") svc.compile(p)
    else if (kind === "renew") svc.renew(p)
    if (svc.building) page.panelOpen = true
  }

  // Watch mode: the card's state line opens the last compile-on-save build's problems.
  function toggleWatch(p) {
    if (!app.watch.isWatching(p) && svc.blocked(p)) { app.toast("Allow its generated xtool.yml in Build settings first.", "warn"); return }
    app.watch.toggle(p)
  }
  function showWatchProblems(p) {
    var w = app.watch.forProject(p)
    if (w && w.last && !svc.building && !(svc.build.watch && svc.build.path === p.path)) app.watch.showLast()
    panel.tab = "problems"
    page.panelOpen = true
  }

  // Unit tests: the sheet, with a run started (unless this project's build runs: the tests build the same code).
  function runTests(p) {
    if (svc.building && svc.build.path === p.path) { app.toast("Wait for " + p.name + "'s build to finish, then run its tests.", "warn"); return }
    testsSheet.openFor(p, true)
  }
  function showTestProblems() {
    panel.tab = "problems"
    page.panelOpen = true
  }

  // Lint: style warnings in the drawer's Problems (svc.showLint picks whose).
  function lintProject(p) {
    svc.showLint(p)
    panel.tab = "problems"
    page.panelOpen = true
  }

  function addExisting() {
    svc.pickFolder("", function(d) {
      if (!d.path) return
      if (d.isProject) { svc.addFolder(d.path); return }
      if (d.isPackage) {
        app.confirm({
          title: "Make this package an iPhone app?",
          message: "This Swift package has no xtool.yml yet. iOS Studio can add one (with a bundle ID), so it builds as an app. Your code isn't changed."
                   + (app.settings.agentInstructions !== false ? "\n\nAGENTS.md and CLAUDE.md are added too if the folder doesn't have them, so coding agents build through iOS Studio." : ""),
          confirmText: "Add xtool.yml",
          glyph: Model.Glyph.package,
          onConfirm: function() { svc.convert(d.path) }
        })
        return
      }
      app.toast("That folder doesn't contain an iPhone app (Package.swift and xtool.yml).", "warn")
    })
  }

  Connections {
    target: page.svc
    function onBuildStarted() { page.panelOpen = true }
  }

  // ---------------------------------------------------------------- content
  PageFrame {
    id: frame
    anchors.top: parent.top
    anchors.bottom: parent.bottom
    anchors.left: parent.left
    width: page.panelOpen && page.pushLayout ? page.width - page.panelWidth : page.width
    Behavior on width { NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease } }

    title: "Projects"
    subtitle: "Build your apps and run them on your iPhone."
    status: StatusPill {
      visible: page.svc.building
      level: page.svc.building ? "busy" : "info"      // a hidden busy pill would still spin
      text: page.svc.building ? "Building " + page.svc.build.name : ""
    }
    actions: [
      ActionButton {
        text: page.panelOpen ? "Hide build" : "Build log"
        glyph: Model.Glyph.console
        kind: "ghost"
        tooltip: page.panelOpen ? "Hide the build panel (b)" : "Show the build panel (b)"
        visible: !!page.svc.build.kind
        onClicked: page.panelOpen = !page.panelOpen
      },
      ActionButton { text: "Add folder"; glyph: Model.Glyph.folderPlus; kind: "ghost"; tooltip: "Add an existing project folder (a)"; onClicked: page.addExisting() },
      ActionButton { text: "New app"; glyph: Model.Glyph.plus; kind: "primary"; tooltip: "Create an app from a template (n)"; onClicked: newSheet.open() }
    ]

    // ---- loading / error / setup
    Skeleton {
      Layout.fillWidth: true
      visible: page.svc.status === "loading" && !page.svc.loadedOnce
      lines: 3
      rowHeight: Style.space(92)
      gap: Theme.pageGap
    }

    ErrorState {
      Layout.fillWidth: true
      visible: page.svc.status === "error"
      app: page.app
      title: "Couldn't look for your projects"
      error: page.svc.error
      onRetry: page.svc.refresh()
    }

    ErrorState {
      Layout.fillWidth: true
      visible: page.svc.status === "needs-setup"
      app: page.app
      banner: true
      showRetry: false
      error: ({ code: "missing-xtool", message: "xtool isn't installed yet, so apps can't be built. Setup installs it for you.", fix: { label: "Install xtool", page: "setup", step: "xtool" } })
    }

    // ---- hints: no iPhone, signing about to expire (prominent cards: a wash, an icon badge, one compact action)
    Card {
      Layout.fillWidth: true
      visible: page.svc.loadedOnce && page.svc.items.length > 0 && !page.svc.canRun
      prominent: true
      accent: Theme.info
      glyph: Model.Glyph.phone
      glyphBadge: true
      title: "Connect your iPhone to run apps on it"
      subtitle: "You can still build .ipa files without it."
      actions: [ ActionButton { text: "Open iPhone"; glyph: Model.Glyph.chevronRight; compact: true; onClicked: page.app.nav("device") } ]
    }

    Card {
      Layout.fillWidth: true
      visible: page.expiring.length > 0
      prominent: true
      accent: Theme.warn
      glyph: Model.Glyph.timer
      glyphBadge: true
      title: {
        var p = page.expiring[0]
        if (!p) return ""
        var d = p.signing.daysLeft
        var when = d <= 0 ? "has stopped opening" : d < 1 ? "stops opening in " + Math.max(1, Math.round(d * 24)) + " hours" : "stops opening tomorrow"
        return p.name + " " + when + (page.expiring.length > 1 ? " (and " + Model.plural(page.expiring.length - 1, "more app") + ")" : "")
      }
      subtitle: "Free Apple IDs sign apps for 7 days. Re-signing reinstalls it on your iPhone; its data stays."
      actions: [ ActionButton {
        text: "Re-sign now"; glyph: Model.Glyph.sync; compact: true
        disabled: page.svc.building
        tooltip: page.svc.building ? "Wait for the running build to finish." : ""
        onClicked: page.startKind(page.expiring[0], "renew")
      } ]
    }

    // ---- empty
    EmptyState {
      Layout.fillWidth: true
      Layout.topMargin: Theme.gapXxl
      visible: page.svc.loadedOnce && page.svc.status !== "error" && page.svc.items.length === 0
      glyph: Model.Glyph.sparkles
      title: "Make your first iPhone app"
      text: "Start from a template that builds on Linux, or add a project you already have. iOS Studio looks for apps in " + page.lookIn() + "."
      actionText: "New app"
      actionGlyph: Model.Glyph.plus
      onAction: newSheet.open()
      secondaryText: "Add existing folder"
      secondaryGlyph: Model.Glyph.folderPlus
      onSecondary: page.addExisting()
    }

    // ---- list
    SectionHeader {
      Layout.fillWidth: true
      visible: page.svc.items.length > 0
      text: "Your apps"
      badge: page.query ? page.shown.length + " of " + page.svc.items.length : page.svc.items.length
      trailing: [ FilterField {
        id: search
        visible: page.svc.items.length > 3
        width: Style.space(220)
        compact: true
        placeholder: "Filter apps  /"
        onTextChanged: { page.query = text; page.cursor = 0 }
      } ]
    }

    Repeater {
      id: cards
      model: page.shown
      delegate: ProjectCard {
        required property var modelData
        required property int index
        Layout.fillWidth: true
        project: modelData
        sameName: page.sharedNames[modelData.name] === true
        svc: page.svc
        watchSvc: page.app.watch
        hasCursor: page.cursor === index
        onHovered: function(h) { if (h) page.cursor = index }
        onRun: page.runProject(modelData)
        onBuildIpa: page.startKind(modelData, "ipa")
        onCheckBuild: page.startKind(modelData, "compile")
        onRunTests: page.runTests(modelData)
        onRenew: page.startKind(modelData, "renew")
        onOpenEditor: page.svc.openInEditor(modelData)
        onOpenFolder: page.svc.reveal(modelData)
        onRemoveFromList: page.svc.remove(modelData)
        onToggleAutoRenew: page.svc.setAutoRenew(modelData, !modelData.autoRenew)
        onOpenBuildSettings: buildSettingsSheet.openFor(modelData)
        onEditPresets: runPresetsSheet.openFor(modelData)
        onShowBuild: { page.svc.lintFocus = ""; page.panelOpen = true }
        onFormatProject: formatSheet.openFor(modelData)
        onLintProject: page.lintProject(modelData)
        onManagePackages: packagesSheet.openFor(modelData)
        onSetIcon: iconSheet.openFor(modelData)
        onShowProblems: page.showWatchProblems(modelData)
      }
    }

    AppText {
      Layout.fillWidth: true
      visible: page.query !== "" && page.shown.length === 0 && page.svc.items.length > 0
      text: "No app matches “" + page.query + "”."
      tone: "dim"
      horizontalAlignment: Text.AlignHCenter
    }

    // ---- packages that could become apps
    Card {
      Layout.fillWidth: true
      visible: page.svc.convertible.length > 0
      title: "Swift packages that could be apps"
      subtitle: "They have a Package.swift but no xtool.yml yet."
      badge: page.svc.convertible.length
      contentSpacing: Theme.gapXs
      Repeater {
        model: page.svc.convertible
        delegate: ListRow {
          required property var modelData
          Layout.fillWidth: true
          bleed: true          // badge and buttons on the card's inner edges
          glyphBadge: true
          glyph: Model.Glyph.package
          glyphColor: Theme.dim
          title: modelData.name
          subtitle: modelData.displayPath
          trailing: [ ActionButton { text: "Make it an app"; compact: true; kind: "ghost"; onClicked: page.svc.convert(modelData.path) } ]
        }
      }
    }

    // ---- recent builds
    Card {
      Layout.fillWidth: true
      visible: page.svc.history.length > 0
      title: "Recent builds"
      badge: Math.min(6, page.svc.history.length)
      badgeLevel: "ok"
      contentSpacing: Theme.gapXs
      actions: [ ActionButton { text: "All build logs"; glyph: Model.Glyph.arrowRight; kind: "ghost"; compact: true; onClicked: page.app.nav("logs", { tab: "builds" }) } ]
      Repeater {
        model: page.svc.history.slice(0, 6)
        delegate: ListRow {
          required property var modelData
          Layout.fillWidth: true
          bleed: true
          glyphBadge: true
          readonly property string lv: modelData.result === "ok" ? "ok" : modelData.result === "cancelled" ? "info" : "error"
          glyph: modelData.result === "ok" ? Model.Glyph.checkCircle : modelData.result === "cancelled" ? Model.Glyph.stop : Model.Glyph.error
          glyphColor: Theme.levelColor(lv)
          title: modelData.name + " · " + (Model.isWatchBuild(modelData) && modelData.kind === "compile" ? "Compile on save"
                                           : Model.isWatchBuild(modelData) && modelData.kind === "run" ? "Run on save"
                                           : ({ run: "Run", ipa: ".ipa", renew: "Re-sign", install: "Reinstall", compile: "Build" }[modelData.kind] || modelData.kind))
          subtitle: (page.sharedNames[modelData.name] === true ? Model.tildePath(modelData.path, page.app.home) + " · " : "")
                    + (modelData.result === "ok"
                       ? "Finished in " + Model.formatDuration(modelData.duration) + (modelData.warnings ? " · " + Model.plural(modelData.warnings, "warning") : "")
                       : (modelData.errorMessage || "Failed"))
          // Time and log button as one trailing group on the row's centre line, their inks 8 px apart (the Row's 4,
          // plus 4, minus the button's own inset around its glyph); the glyph ends on the card's inner edge (bleed).
          trailing: [
            Item {
              implicitWidth: timeText.implicitWidth + (logButton.visible ? Theme.buttonGap - Theme.gapXs - Theme.ghostBleed(logButton) : 0)
              implicitHeight: timeText.implicitHeight
              AppText { id: timeText; text: Model.relativeTime(modelData.time); size: "small"; tone: "faint" }
            },
            IconButton { id: logButton; glyph: Model.Glyph.file; compact: true; tooltip: "Open this build's log"; visible: !!modelData.logFile; onClicked: page.svc.openBuildLog(modelData.logFile) }
          ]
        }
      }
    }

    Item { Layout.preferredHeight: Theme.gapXxl }
  }

  // ---------------------------------------------------------------- build drawer
  BuildPanel {
    id: panel
    anchors.top: parent.top
    anchors.bottom: parent.bottom
    anchors.right: parent.right
    width: page.panelWidth
    app: page.app
    svc: page.svc
    opened: page.panelOpen
    onCloseRequested: page.panelOpen = false
    onFormatRequested: function(path) { var fp = page.svc.projectByPath(path); if (fp) formatSheet.openFor(fp) }
  }

  ProjectBuildSettingsSheet {
    id: buildSettingsSheet
    app: page.app
    svc: page.svc
  }

  ProjectFormatSheet {
    id: formatSheet
    app: page.app
    svc: page.svc
  }

  ProjectPackagesSheet {
    id: packagesSheet
    app: page.app
    svc: page.svc
    // Check build after adding: a compile-only build through the usual build flow, in the build panel.
    onCheckBuild: function(p) { page.startKind(p, "compile") }
  }

  ProjectTestsSheet {
    id: testsSheet
    app: page.app
    svc: page.svc
    onShowProblems: function(p) { page.showTestProblems() }
  }

  ProjectIconSheet {
    id: iconSheet
    app: page.app
    svc: page.svc
  }

  RunPresetsSheet {
    id: runPresetsSheet
    app: page.app
    svc: page.svc
  }

  ProjectNewSheet {
    id: newSheet
    app: page.app
    svc: page.svc
    onCreated: function(p) {
      page.query = ""
      page.cursor = 0
    }
  }
}
