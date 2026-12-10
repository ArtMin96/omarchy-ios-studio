import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../core"
import "../../lib/Model.js" as Model

// One app project on the Projects page (projects slice).
//   ProjectCard { project: modelData; svc: app.projects; hasCursor: …; onRun: … }
// Layout: the app icon; the name with the last-build pill (dot style); one quiet line with the bundle ID,
// the folder (~/…, elided in the middle) and the branch; then a chip row. On the right only ⋮ and Run.
// When another listed app has the same name (sameName, set by the page: e.g. a copy of the app in another
// folder) the folder reads a step brighter, as the part that tells the two apart.
// Chip row (a Flow, it wraps on narrow cards): the signing pill ("5 days left", dot in the level colour),
// the hot reload chip, the settings-warnings pill, the selected run preset and, quietly at the end, the
// editor hint when completion can't work here yet ("Build once to enable completion").
// Run is a split button (RunSplitButton, solid only on the highlighted card): its chevron picks the run
// preset Run uses and "Edit presets…" emits editPresets() (the page opens RunPresetsSheet); the preset chip
// opens that menu too.
// ⋮ (or `m` on the highlighted card: openMenu()) opens ProjectActionsMenu: every other action in four
// labelled groups, Build (Check build, Build .ipa, Run tests, Debug in editor), Code (Format, Lint,
// Packages, Open in editor, Open folder), Signing (Re-sign & reinstall, Auto-renew switch) and Project
// (Set icon, Run presets, Build settings, Check settings, Remove from list), each with its page shortcut.
// Settings check (`projects check`, ProjectCheckView): a warn pill "4 warnings" on the chip row toggles the
// issues open under the details (closed by default). The card asks for a check when it appears and when it
// gets the cursor (skipped while fresh); Project › Check settings runs one and shows the result, clean too.
// Watch mode (compile on save, `watch`): turned on in the Run menu (▾), with "Run after each clean
// compile". While this project is watched, the title row's last-build pill becomes the watch state
// (WatchStateLabel: "Watching · compiled 12 s ago" / "Compiling…" / "Watching · 2 errors"); clicking
// it emits showProblems().
// Format and lint (`format`, `format-lint`): Code › Format project… opens ProjectFormatSheet (formatProject());
// Lint shows the style warnings in the build panel's Problems (lintProject()); its row spins while a lint runs
// and its tooltip has the last count.
// Swift packages (`packages`): Code › Packages… opens ProjectPackagesSheet (managePackages()).
// App icon (`projects icon`): Project › Set icon… opens ProjectIconSheet (setIcon()). The icon tile reads
// its file uncached, so a new icon at the same path shows after the list refresh.
// Debug in editor (`debug editor`, EditorDebugService): Build › Debug in editor starts a bridge that
// VS Code / Zed's debugger attaches to (F5). While it runs, and briefly after it ends, EditorDebugBar shows
// its state under the details; its Stop ends it.
// Hot reload (`hotreload`, HotReloadService): the "Hot reload" chip (one click, `H` for the highlighted card).
// On adds iOS Studio's block to Package.swift and starts a session; off stops it and takes the block out.
// While it's on, HotReloadBar shows the session under the details; off with views still importing HotReload,
// HotReloadStubNote says so.
// Unit tests (`test`, TestService): Build › Run tests emits runTests() (the page opens ProjectTestsSheet and
// starts a run; `T` for the highlighted card). Disabled, with the reason, while this project builds.
Rectangle {
  id: root

  property var project: ({})
  property var svc: null
  property var watchSvc: null           // app.watch (WatchService)
  property var debugSvc: svc && svc.app ? svc.app.editorDebug : null   // app.editorDebug (EditorDebugService)
  property bool hasCursor: false
  property bool checkOpen: false         // the settings check's issues are shown (the warnings pill toggles it)
  property bool sameName: false         // another listed project has this name: the folder line stands out
  readonly property bool isBuilding: !!(svc && svc.building && svc.build.path === project.path)
  readonly property bool otherBuilding: !!(svc && svc.building && !isBuilding)
  readonly property var last: project.lastBuild || null
  readonly property var signing: project.signing || null
  readonly property bool hot: hasCursor || hover.hovered
  // Narrow cards put ⋮ and Run on their own row under the details.
  readonly property bool narrow: width < Style.space(520)
  // A generated xtool.yml is only built once the project's build settings allow it.
  readonly property bool blocked: !!project.generated && !(project.buildSettings && project.buildSettings.allowGenerated)
  readonly property string runPreset: svc ? svc.selectedPreset(project) : (project.runPreset || "")
  readonly property var watchState: watchSvc ? watchSvc.forProject(project) : null
  readonly property var watchInfo: watchState && watchSvc ? watchSvc.label(watchState) : null
  readonly property var debugEntry: debugSvc ? debugSvc.forProject(project) : null
  readonly property bool debugLive: !!(debugEntry && debugSvc.label(debugEntry).live)
  readonly property string debugBlocker: !project.bundleId ? "It needs a bundle ID in xtool.yml first."
                                         : (svc && !svc.canRun ? "Connect your iPhone first." : "")
  readonly property string debugTip: debugLive ? "Debugging in the editor already runs for this app. Stop it on the card."
    : debugBlocker !== "" ? debugBlocker
    : "Attach VS Code's or Zed's debugger to the app on your iPhone: breakpoints, stepping and variables "
      + "in your editor. Then press F5 in the editor. (D)"
  readonly property var lintEntry: svc ? svc.lintFor(project) : null
  readonly property string lintTip: {
    var base = "Check the code style with swift-format (and SwiftLint when it's installed). Results show in Problems. (L)"
    var e = root.lintEntry
    if (!e || !e.result || e.state === "error") return base
    var r = e.result
    var n = r.total !== undefined ? r.total : (r.diagnostics || []).length
    return base + "\nLast check: " + (n ? Model.plural(n, "style warning") : "no style warnings") + ", " + Model.relativeTime(e.at) + "."
  }
  property var hrSvc: svc && svc.app ? svc.app.hotReload : null      // app.hotReload (HotReloadService)
  readonly property var hrSetting: hrSvc ? hrSvc.setting(project) : null
  readonly property var hrEntry: hrSvc ? hrSvc.forProject(project) : null
  readonly property bool hrSwitching: !!hrEntry && (hrEntry.action === "enabling" || hrEntry.action === "disabling")
  readonly property bool hrOn: hrSwitching ? hrEntry.action === "enabling" : !!(hrSetting && hrSetting.enabled)
  readonly property string hrBlocker: hrSvc ? hrSvc.startBlocker(project) : ""
  readonly property string hrTip: hrSwitching ? (hrEntry.action === "enabling" ? "Turning hot reload on…" : "Turning hot reload off…")
    : hrOn ? "Hot reload is on: each save of a Swift file reloads in the running app. Turn it off to stop it and take its "
             + "lines out of Package.swift. (H)"
    : "Turn on hot reload: save a Swift file and see the change on your iPhone in a few seconds, without a rebuild. "
      + "iOS Studio adds a few lines to Package.swift and builds the app once. (H)"
  readonly property var testsSvc: svc && svc.app ? svc.app.tests : null   // app.tests (TestService)
  readonly property bool testsRunning: !!(testsSvc && testsSvc.isRunning(project))
  readonly property string testsTip: isBuilding ? "Wait for this build to finish: the tests build the same code."
    : testsRunning ? "The tests are running. Open them to follow along. (T)"
    : "Run the unit tests on this computer with swift test: no iPhone needed. (T)"
  readonly property string blockedTip: "Its xtool.yml is generated by its own scripts. Allow it in Build settings (⋮ › Project)."

  signal run()
  signal buildIpa()
  signal checkBuild()
  signal runTests()
  signal renew()
  signal openEditor()
  signal openFolder()
  signal removeFromList()
  signal toggleAutoRenew()
  signal openBuildSettings()
  signal editPresets()
  signal showBuild()
  signal showProblems()
  signal formatProject()
  signal lintProject()
  signal managePackages()
  signal setIcon()
  signal hovered(bool h)

  radius: Theme.radius
  color: hot ? Theme.surfaceHover : Theme.surface
  border.width: Style.normalBorderWidth
  border.color: isBuilding ? Theme.tintBorder(Commons.Color.accent, true)
              : hasCursor ? Theme.hotBorder(Commons.Color.accent)
              : hover.hovered ? Theme.hairlineHot : Theme.hairline
  implicitHeight: col.implicitHeight + Theme.cardPadding * 2
  Behavior on color { ColorAnimation { duration: Theme.durHover } }
  Behavior on border.color { ColorAnimation { duration: Theme.durBase } }

  HoverHandler { id: hover; onHoveredChanged: root.hovered(hovered) }
  Component.onCompleted: if (svc && project.path) { svc.checkSoon(project); svc.editorStatusSoon(project) }
  onHasCursorChanged: if (hasCursor && svc && project.path) svc.checkSoon(project)

  function openMenu() { if (svc && project.path) svc.checkSoon(project); actionsMenu.open() }
  function toggleMenu() { if (actionsMenu.opened) actionsMenu.close(); else openMenu() }

  // ⋮ menu: the card's actions in labelled groups (ProjectActionsMenu). Keys are the page's shortcuts.
  readonly property var menuSections: {
    var building = !!(svc && svc.building)
    var cantBuild = building ? "Another build is running. Wait for it or cancel it first." : root.blocked ? root.blockedTip : ""
    var lintBusy = !!(lintEntry && lintEntry.state === "loading")
    return [
      { title: "Build", column: 0, items: [
        { id: "check", label: "Check build", glyph: Model.Glyph.hammer, key: "Shift+B", disabled: cantBuild !== "",
          tip: cantBuild || "Compile for iPhone without signing or installing" },
        { id: "ipa", label: "Build .ipa", glyph: Model.Glyph.package, disabled: cantBuild !== "",
          tip: cantBuild || "Build and sign an installable .ipa file" },
        { id: "tests", label: "Run tests", glyph: Model.Glyph.testTube, key: "T", disabled: isBuilding, tip: testsTip.replace(/ \(T\)$/, "") },
        { id: "debug", label: "Debug in editor", glyph: Model.Glyph.bug, key: "D", hidden: debugSvc === null,
          disabled: debugLive || debugBlocker !== "", busy: !!(debugEntry && debugEntry.state === "starting"),
          tip: debugTip.replace(/ \(D\)$/, "") } ] },
      { title: "Code", column: 0, items: [
        { id: "format", label: "Format project…", glyph: Model.Glyph.format, key: "F", tip: "See what swift-format would change, then apply it" },
        { id: "lint", label: "Lint project", glyph: Model.Glyph.lint, key: "L", busy: lintBusy, tip: lintTip.replace(" (L)", "") },
        { id: "packages", label: "Packages…", glyph: Model.Glyph.packages, key: "P", tip: "Add, update or remove the Swift packages it depends on" },
        { id: "editor", label: "Open in editor", glyph: Model.Glyph.code, key: "e", tip: "Open the project folder in your code editor" },
        { id: "folder", label: "Open folder", glyph: Model.Glyph.folderOpen, key: "o", tip: "Show the project folder in the file manager" } ] },
      { title: "Signing", column: 1, items: [
        { id: "renew", label: "Re-sign & reinstall", glyph: Model.Glyph.sync, disabled: cantBuild !== "",
          tip: cantBuild || "Free Apple IDs sign apps for 7 days. This renews it for another week." },
        { id: "autorenew", label: "Auto-renew", glyph: Model.Glyph.timer, toggle: !!project.autoRenew,
          tip: "Re-sign this app automatically before it expires" } ] },
      { title: "Project", column: 1, items: [
        { id: "icon", label: "Set icon…", glyph: Model.Glyph.image, tip: "Make the app icon from any image: a 1024×1024 PNG without transparency" },
        { id: "presets", label: "Run presets…", glyph: Model.Glyph.tune, tip: "Edit the launch arguments, environment variables and language Run can use" },
        { id: "settings", label: "Build settings…", glyph: Model.Glyph.wrench, tip: "Prebuild command, environment variables, open-file limit" },
        { id: "checkSettings", label: "Check settings", glyph: Model.Glyph.shieldCheck,
          disabled: isBuilding, busy: checkView.loading,
          tip: isBuilding ? "The build is checking this project already" : "Check xtool.yml, Info.plist, icon and entitlements, and show the result" },
        { id: "remove", label: "Remove from list", glyph: Model.Glyph.trash, danger: true,
          tip: "Take it off this list. The folder and its files stay." } ] }
    ]
  }

  function menuPicked(id) {
    if (id === "check") root.checkBuild()
    else if (id === "ipa") root.buildIpa()
    else if (id === "tests") root.runTests()
    else if (id === "debug") debugSvc.start(project)
    else if (id === "format") root.formatProject()
    else if (id === "lint") root.lintProject()
    else if (id === "packages") root.managePackages()
    else if (id === "editor") root.openEditor()
    else if (id === "folder") root.openFolder()
    else if (id === "renew") root.renew()
    else if (id === "autorenew") root.toggleAutoRenew()
    else if (id === "icon") root.setIcon()
    else if (id === "presets") root.editPresets()
    else if (id === "settings") root.openBuildSettings()
    else if (id === "checkSettings") { if (svc) svc.check(project); root.checkOpen = true }
    else if (id === "remove") root.removeFromList()
  }

  function lastBuildPill() {
    if (!last) return null
    var kind = { run: "Ran", renew: "Re-signed", ipa: "Built .ipa", install: "Reinstalled", compile: "Built" }[last.kind] || "Built"
    if (Model.isWatchBuild(last) && last.kind === "compile") kind = "Compiled on save"
    if (last.result === "ok") return { level: "ok", text: kind + " " + Model.relativeTime(last.time) }
    if (last.result === "cancelled") return { level: "info", text: "Cancelled " + Model.relativeTime(last.time) }
    var e = last.errors > 0 ? " · " + Model.plural(last.errors, "error") : ""
    return { level: "error", text: "Failed " + Model.relativeTime(last.time) + e }
  }

  // The path line's editor hint (`editor status --project`): text when completion isn't ready yet, else "".
  readonly property string editorHint: {
    var e = svc ? svc.editorFor(project) : null
    var r = e && e.state === "ready" ? e.result : null
    return r && r.ready === false && r.hint ? String(r.hint) : ""
  }

  function signingPill() {
    if (!signing || signing.daysLeft === null || signing.daysLeft === undefined) return null
    var d = signing.daysLeft
    if (d <= 0) return { level: "error", text: "Signing expired" }
    if (d < 1) return { level: "warn", text: "Expires in " + Math.max(1, Math.round(d * 24)) + " h" }
    if (d < 2) return { level: "warn", text: "Expires tomorrow" }
    return { level: "ok", text: Math.floor(d) + " days left" }
  }

  ColumnLayout {
    id: col
    anchors.fill: parent
    anchors.margins: Theme.cardPadding
    spacing: Theme.gapLg

    GridLayout {
      Layout.fillWidth: true
      columns: root.narrow ? 2 : 3
      columnSpacing: Theme.gapLg
      rowSpacing: Theme.gapLg

      // App icon, or a monogram tile
      Rectangle {
        Layout.preferredWidth: Theme.heroBadgeSize + Style.space(8)
        Layout.preferredHeight: Layout.preferredWidth
        Layout.alignment: Qt.AlignTop
        radius: Theme.radius + Style.space(2)
        color: Theme.tintFill(Commons.Color.accent, true)
        border.width: iconImg.visible ? 0 : Style.normalBorderWidth
        border.color: Theme.tintBorder(Commons.Color.accent)
        clip: true
        Image {
          id: iconImg
          anchors.fill: parent
          visible: status === Image.Ready
          source: Util.fileUrl(root.project.icon)
          sourceSize.width: Style.space(96)
          sourceSize.height: Style.space(96)
          fillMode: Image.PreserveAspectCrop
          asynchronous: true
          cache: false
          smooth: true
        }
        AppText {
          anchors.centerIn: parent
          visible: !iconImg.visible
          text: String(root.project.name || "?").replace(/[^A-Za-z0-9]/g, "").substring(0, 2).toUpperCase() || "?"
          size: "title"
          strong: true
          tone: "accent"
        }
      }

      ColumnLayout {
        Layout.fillWidth: true
        Layout.preferredWidth: 0          // never widens the card: the texts elide instead
        Layout.alignment: Qt.AlignTop
        spacing: Theme.gapXs

        // Name, then the last-build pill (or the watch state)
        RowLayout {
          Layout.fillWidth: true
          spacing: Theme.gapMd
          AppText {
            text: root.project.name || ""
            size: "title"
            strong: true
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth + 1
            Layout.minimumWidth: Math.min(implicitWidth + 1, Style.space(120))
          }
          StatusPill {
            readonly property var pill: root.isBuilding ? { level: "busy", text: "Building…" } : root.lastBuildPill()
            visible: pill !== null && (root.isBuilding || root.watchInfo === null)
            level: pill ? pill.level : "info"
            text: pill ? pill.text : ""
            dot: !root.isBuilding
            compact: true
          }
          // Watch mode: replaces the last-build pill while this project is watched; gives way (elides) first.
          WatchStateLabel {
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth + 1
            Layout.minimumWidth: Style.space(60)
            Layout.horizontalStretchFactor: 100
            visible: root.watchInfo !== null && !root.isBuilding
            info: root.watchInfo
            onClicked: root.showProblems()
          }
          Item { Layout.fillWidth: true }
        }

        // Bundle ID · folder · branch, one quiet line. The folder elides (in the middle) first.
        RowLayout {
          Layout.fillWidth: true
          spacing: Theme.gapSm
          AppText {
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth + 1
            Layout.minimumWidth: Math.min(implicitWidth + 1, Style.space(120))
            text: root.project.bundleId || "No bundle ID in xtool.yml"
            tone: root.project.bundleId ? "dim" : "warn"
            size: "small"
            elide: Text.ElideRight
          }
          AppText { text: "·"; tone: "faint"; size: "small"; visible: !!root.project.displayPath }
          AppText {
            text: root.project.displayPath || ""
            tone: root.sameName ? "dim" : "faint"
            size: "small"
            elide: Text.ElideMiddle
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth + 1
            Layout.minimumWidth: Math.min(implicitWidth + 1, Style.space(60))
            Layout.horizontalStretchFactor: 100
          }
          AppText { text: "·"; tone: "faint"; size: "small"; visible: !!root.project.branch }
          Icon { visible: !!root.project.branch; glyph: Model.Glyph.link; size: Style.font.caption; color: Theme.faint }
          AppText {
            visible: !!root.project.branch
            text: root.project.branch || ""
            tone: "faint"; size: "small"; elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.maximumWidth: Math.min(implicitWidth + 1, Style.space(160))
            Layout.minimumWidth: Math.min(implicitWidth + 1, Style.space(40))
            Layout.horizontalStretchFactor: 50
          }
          Item { Layout.fillWidth: true }
        }

        // Chips: signing, hot reload, settings warnings, run preset; the editor hint quietly at the end.
        Flow {
          Layout.fillWidth: true
          Layout.topMargin: Theme.gapXs
          spacing: Theme.gapSm
          // Not from the chips' own `visible` (that is false while this Flow is hidden: a binding loop).
          visible: (root.signingPill() !== null && !root.isBuilding) || root.hrSvc !== null || checkView.pillText !== ""
                   || root.runPreset !== "" || root.editorHint !== ""

          StatusPill {
            id: signingChip
            readonly property var pill: root.signingPill()
            visible: pill !== null && !root.isBuilding
            level: pill ? pill.level : "info"
            text: pill ? pill.text : ""
            dot: true
          }
          ProjectChip {
            id: hrChip
            visible: root.hrSvc !== null
            glyph: Model.Glyph.hotReload
            text: "Hot reload"
            on: root.hrOn
            busy: root.hrSwitching
            tooltip: root.hrTip
            onClicked: root.hrSvc.toggle(root.project)
          }
          ProjectChip {
            id: checkChip
            visible: checkView.pillText !== ""
            glyph: checkView.failed ? Model.Glyph.error : Model.Glyph.warn
            text: checkView.pillText
            level: checkView.pillLevel
            chevron: root.checkOpen ? "up" : "down"
            tooltip: checkView.pillTip
            onClicked: root.checkOpen = !root.checkOpen
          }
          ProjectChip {
            id: presetChip
            visible: root.runPreset !== ""
            glyph: Model.Glyph.tune
            text: root.runPreset
            tooltip: "Run uses the preset “" + root.runPreset + "”. Click to pick another."
            onClicked: runSplit.openMenu()
          }
          Row {
            id: hintRow
            visible: root.editorHint !== ""
            height: signingChip.implicitHeight
            spacing: Theme.iconGap
            Item { width: Theme.gapXs; height: 1 }
            Icon { anchors.verticalCenter: parent.verticalCenter; glyph: Model.Glyph.fileCode; size: Style.font.bodySmall; color: Theme.faint }
            AppText {
              anchors.verticalCenter: parent.verticalCenter
              width: Math.min(implicitWidth, Math.max(Style.space(80), col.width - Style.space(140)))
              text: root.editorHint
              tone: "faint"; size: "small"; elide: Text.ElideRight
            }
          }
        }
      }

      // Right: ⋮ and Run, centred on the header (on narrow cards, their own row at the right).
      RowLayout {
        Layout.columnSpan: root.narrow ? 2 : 1
        Layout.alignment: Qt.AlignRight | (root.narrow ? Qt.AlignVCenter : Qt.AlignTop)
        spacing: Theme.buttonGap

        IconButton {
          id: moreButton
          Layout.alignment: Qt.AlignVCenter
          glyph: Model.Glyph.dots
          checked: actionsMenu.opened
          tooltip: actionsMenu.opened ? "" : "More actions: build, code, signing and project (m)"
          onClicked: root.toggleMenu()
          ProjectActionsMenu {
            id: actionsMenu
            sections: root.menuSections
            x: moreButton.width - width
            y: moreButton.height + Theme.gapXs
            onPicked: function(id) { root.menuPicked(id) }
          }
        }

        RunSplitButton {
          id: runSplit
          Layout.alignment: Qt.AlignVCenter
          visible: !root.isBuilding
          primary: root.hasCursor
          project: root.project
          svc: root.svc
          watchSvc: root.watchSvc
          watchBlocker: root.blocked ? "allow it in Build settings" : ""
          disabled: root.otherBuilding || root.blocked
          tooltip: root.blocked ? root.blockedTip
                   : root.otherBuilding ? "Another build is running. Wait for it or cancel it first."
                   : (root.svc && !root.svc.canRun ? "Connect your iPhone first"
                   : "Build, install and open on your iPhone" + (root.runPreset ? " with “" + root.runPreset + "”" : "") + " (Enter)")
          onRun: root.run()
          onEditRequested: root.editPresets()
        }
        ActionButton {
          Layout.alignment: Qt.AlignVCenter
          visible: root.isBuilding
          text: "View build"
          glyph: Model.Glyph.chevronRight
          onClicked: root.showBuild()
        }
      }
    }

    // Live progress while this project builds
    ProgressTrack {
      Layout.fillWidth: true
      visible: root.isBuilding
      value: root.svc ? root.svc.build.fraction || 0 : 0
      indeterminate: root.svc ? !(root.svc.build.fraction > 0) : true
      label: root.svc ? root.svc.build.detail || "" : ""
      trailing: root.svc && root.svc.build.eta ? "about " + Model.formatDuration(root.svc.build.eta) + " left" : ""
    }

    // Debug in editor: state while a bridge runs
    EditorDebugBar {
      Layout.fillWidth: true
      app: root.debugSvc ? root.debugSvc.app : null
      entry: root.debugEntry
      onStop: root.debugSvc.stop(root.project)
      onDismiss: root.debugSvc.dismiss(root.project)
      onRetry: root.debugSvc.start(root.project)
    }

    // Hot reload: the session while it's on
    HotReloadBar {
      Layout.fillWidth: true
      app: root.hrSvc ? root.hrSvc.app : null
      project: root.project
      svc: root.hrSvc
      startBlocker: root.hrBlocker
    }
    HotReloadStubNote {
      Layout.fillWidth: true
      visible: !root.hrOn && !root.hrSwitching && !!root.hrSetting && root.hrSetting.mode === "stub"
      files: root.hrSvc ? root.hrSvc.importedBy(root.project) : []
      busy: !!root.hrEntry && root.hrEntry.action === "cleaning"
      onCleanUp: root.hrSvc.cleanUp(root.project)
    }

    AppText {
      Layout.fillWidth: true
      visible: !!root.project.note
      text: root.project.note || ""
      tone: "warn"
      size: "small"
      wrapMode: Text.Wrap
    }

    // Settings check: the issues, while the warnings pill (or Project › Check settings) has it open
    ProjectCheckView {
      id: checkView
      Layout.fillWidth: true
      project: root.project
      svc: root.svc
      open: root.checkOpen
      onCloseRequested: root.checkOpen = false
    }
  }
}
