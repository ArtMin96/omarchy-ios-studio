import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import qs.Commons
import qs.Commons as Commons
import "../components/common"
import "../lib/Model.js" as Model

// Home: one glance at readiness, the next best action, the iPhone, the Apple ID
// signing countdown, recent apps (one-click Run), builds and new crashes.
// On a fresh machine it centres on Setup; once everything is ready it centres
// on running your app.
PageFrame {
  id: page
  required property var app

  readonly property var setup: app.setup
  readonly property var acct: app.account
  readonly property var dev: app.device
  readonly property var proj: app.projects
  readonly property var sharedNames: Model.sharedNames(proj.items)   // names two listed apps share
  readonly property var logs: app.logs

  readonly property bool wide: width >= Style.space(820)

  // ---------------------------------------------------------------- readiness
  readonly property bool setupLoaded: setup.loaded === true
  // Essential steps still missing in the System/Toolchain/Apple-SDK part (the
  // part Setup installs by itself; Apple ID and iPhone have their own cards).
  // An update (Model.isSetupUpdate) isn't missing: the old version works until it's installed.
  readonly property var toolsMissing: {
    var out = []
    var m = setup.blocking || []
    for (var i = 0; i < m.length; i++) if (m[i] !== "apple-id" && m[i] !== "iphone") out.push(m[i])
    return out
  }
  // Updates Setup has ready (steps), offered calmly once nothing more urgent is left.
  readonly property var updates: setupLoaded ? (setup.updates || []).map(function(id) { return setup.step(id) }).filter(Model.isSetupUpdate) : []
  readonly property bool fresh: setupLoaded && toolsMissing.length > 0
  readonly property var sdkStep: setupLoaded ? setup.step("sdk") : null

  readonly property var checks: [
    { key: "tools", label: "Toolchain", ok: setupLoaded && toolsMissing.filter(function(id) { return id !== "sdk" }).length === 0,
      update: updates.length > 0, busy: !setupLoaded,
      go: function() { page.app.openSetupStep(page.toolsMissing[0] || (page.updates.length ? page.updates[0].id : "")) } },
    { key: "sdk", label: "iOS SDK", ok: !!sdkStep && sdkStep.state === "done", busy: !setupLoaded,
      go: function() { page.app.openSetupStep("sdk") } },
    { key: "account", label: "Apple ID", ok: acct.signedIn, busy: !acct.auth && acct.status !== "needs-setup" && acct.status !== "error",
      go: function() { page.app.nav("account", acct.signedIn ? {} : { action: "signin" }) } },
    { key: "device", label: "iPhone", ok: dev.connected, busy: dev.status === "loading" && !dev.current,
      go: function() { page.app.nav("device", dev.hasDevice ? {} : { action: "pair" }) } }
  ]
  readonly property int readyCount: checks.filter(function(c) { return c.ok }).length

  // The first recent app that can actually be run from here.
  readonly property var runnable: {
    var r = proj.recent || []
    for (var i = 0; i < r.length; i++) if (!proj.blocked(r[i])) return r[i]
    return null
  }

  // ---------------------------------------------------------------- next best action
  // { level, glyph, title, text, cta, ctaGlyph, go }
  readonly property var next: {
    if (proj.building) {
      var b = proj.build
      return { level: "busy", glyph: Model.Glyph.hammer, title: "Building " + (b.name || "your app"),
               text: (b.detail || proj.stepTitle(b.current) || "Working…") + (b.fraction > 0 ? " · " + Math.round(b.fraction * 100) + "%" : ""),
               cta: "Show build", ctaGlyph: Model.Glyph.arrowRight, go: function() { page.app.nav("projects", { action: "build" }) } }
    }
    if (!setupLoaded) {
      if (setup.status === "error")
        return { level: "error", glyph: Model.Glyph.error, title: "Couldn't check your setup", text: Model.errorMessage(setup.error),
                 cta: "Try again", ctaGlyph: Model.Glyph.refresh, go: function() { page.setup.refresh() } }
      return { level: "busy", glyph: Model.Glyph.sync, title: "Checking your setup…", text: "Looking at the toolchain, your Apple ID and your iPhone.", cta: "" }
    }
    if (toolsMissing.length > 0) {
      var s = setup.step(toolsMissing[0])
      var all = setup.summary.total || 0
      return { level: "warn", glyph: Model.Glyph.rocket, title: readyCount === 0 && (setup.summary.done || 0) < 3 ? "Let's set up iOS development" : "Finish installing the tools",
               text: Model.plural(toolsMissing.length, "step") + " left" + (s ? ", next: " + s.title : "") + ". iOS Studio installs everything for you, no terminal needed.",
               cta: "Continue setup", ctaGlyph: Model.Glyph.arrowRight, go: function() { page.app.openSetupStep(page.toolsMissing[0]) } }
    }
    if (acct.status === "needs-setup")
      return { level: "warn", glyph: Model.Glyph.apple, title: "Install xtool to sign in", text: "Setup installs it, then you can sign in with your Apple ID.",
               cta: "Open Setup", ctaGlyph: Model.Glyph.arrowRight, go: function() { page.app.openSetupStep("xtool") } }
    if (acct.auth && !acct.signedIn)
      return { level: "warn", glyph: Model.Glyph.apple, title: "Sign in to your Apple ID", text: "Apple signs the apps you build with your Apple ID. A free account works.",
               cta: "Sign in", ctaGlyph: Model.Glyph.key, go: function() { page.app.nav("account", { action: "signin" }) } }
    var e = acct.signingExpiry
    if (acct.signedIn && e && (e.level === "warn" || e.level === "error"))
      return { level: e.level, glyph: Model.Glyph.timer,
               title: e.hours <= 0 ? "Your app signing has expired" : "Your app signing " + e.text,
               text: e.hours <= 0 ? "Apps you installed won't open until you re-sign them. It takes about a minute." : "Renew now so your apps keep opening. It takes about a minute.",
               cta: "Renew", ctaGlyph: Model.Glyph.sync, go: function() { page.app.nav("projects", { action: "renew" }) } }
    if (dev.status === "needs-setup")
      return { level: "warn", glyph: Model.Glyph.phone, title: "Install the iPhone tools", text: "They let iOS Studio talk to your iPhone over a cable or Wi-Fi.",
               cta: "Install", ctaGlyph: Model.Glyph.download, go: function() { page.app.openSetupStep("pymobiledevice3") } }
    if (!dev.hasDevice && dev.status !== "loading")
      return { level: "info", glyph: Model.Glyph.phone, title: "Connect your iPhone", text: "Plug it in with a cable, or pair it over Wi-Fi once and it connects by itself.",
               cta: "Connect iPhone", ctaGlyph: Model.Glyph.link, go: function() { page.app.nav("device", { action: "pair" }) } }
    if (dev.connState === "locked")
      return { level: "warn", glyph: Model.Glyph.lock, title: "Unlock your iPhone", text: "It's connected but locked. Unlock it to continue.", cta: "" }
    if (dev.connState === "untrusted" || dev.connState === "not-paired")
      return { level: "warn", glyph: Model.Glyph.phone, title: "Trust this computer on your iPhone", text: "Tap Trust on the phone and enter its passcode.",
               cta: "Pairing help", ctaGlyph: Model.Glyph.help, go: function() { page.app.nav("device", { action: "pair" }) } }
    if (dev.connected && dev.info && dev.info.developerMode === false)
      return { level: "warn", glyph: Model.Glyph.developer, title: "Turn on Developer Mode", text: "Your iPhone needs it to open apps you build. iOS Studio shows you where it is.",
               cta: "Show me how", ctaGlyph: Model.Glyph.arrowRight, go: function() { page.app.nav("device", { action: "devmode" }) } }
    // Everything works; an update is waiting in Setup. Calm, and before the "all set" cards so it's seen.
    var upd = Model.setupUpdateCard(updates)
    if (upd)
      return { level: "info", glyph: Model.Glyph.download, title: upd.title, text: upd.text,
               cta: "Update", ctaGlyph: Model.Glyph.arrowRight, go: function() { page.app.openSetupStep(page.updates[0].id) } }
    if (proj.loadedOnce && (proj.items || []).length === 0)
      return { level: "ok", glyph: Model.Glyph.sparkles, title: "Create your first app", text: "Start from a template. It builds and runs on your iPhone in a few minutes.",
               cta: "New app", ctaGlyph: Model.Glyph.plus, go: function() { page.app.nav("projects", { action: "new" }) } }
    if (runnable)
      return { level: "ok", glyph: Model.Glyph.checkCircle, title: "All set: run " + runnable.name,
               text: dev.connected ? "Builds it, installs it on " + (dev.current && dev.current.name ? dev.current.name : "your iPhone") + " and opens it."
                                   : "Everything's ready. Connect your iPhone, then press Run.",
               cta: "Run", ctaGlyph: Model.Glyph.play, go: function() { page.runProject(page.runnable) } }
    return { level: "ok", glyph: Model.Glyph.checkCircle, title: "All set", text: "Everything iOS Studio needs is ready. Open Projects to build an app.",
             cta: "Open Projects", ctaGlyph: Model.Glyph.arrowRight, go: function() { page.app.nav("projects") } }
  }

  function runProject(p) {
    if (!p) return
    if (!proj.canRun) { page.app.toast("Connect your iPhone first", "warn"); page.app.nav("device"); return }
    proj.run(p)
    page.app.nav("projects", { action: "build" })
  }

  // ---------------------------------------------------------------- header
  title: Model.greeting()
  subtitle: !setupLoaded ? "Checking what's ready…"
          : fresh ? "Let's get your computer ready to build iPhone apps."
          : readyCount === checks.length ? "Everything's ready. Here's what's happening."
          : readyCount + " of " + checks.length + " things are ready."
  actions: [
    IconButton { glyph: Model.Glyph.refresh; tooltip: "Refresh everything (r)"; onClicked: page.app.refreshAll() }
  ]

  function refresh() { page.app.refreshAll() }

  // keyboard: j/k move over recent apps, Enter runs
  property int cursor: -1
  function handleKey(event) {
    var a = Model.keyAction(event)
    var n = recentRepeater.count
    if (n === 0) return false
    if (a === "down") { page.cursor = Math.min(n - 1, page.cursor + 1); return true }
    if (a === "up") { page.cursor = Math.max(0, page.cursor - 1); return true }
    if (a === "activate" && page.cursor >= 0) { var p = proj.recent[page.cursor]; if (p && !proj.blocked(p)) page.runProject(p); return true }
    return false
  }
  function goBack() { page.cursor = -1 }

  // ================================================================ hero: the next best action
  Card {
    id: hero
    Layout.fillWidth: true
    readonly property string lv: page.next.level
    readonly property color tint: lv === "ok" ? Theme.success : (lv === "warn" ? Theme.warn : (lv === "error" ? Theme.error : Commons.Color.accent))
    // text, chips and the narrow-width CTA start after the badge
    readonly property int textInset: Theme.heroBadgeSize + Theme.gapLg
    readonly property bool hasCta: !!page.next.cta
    prominent: true
    accent: tint
    contentSpacing: Theme.gapLg

    RowLayout {
      Layout.fillWidth: true
      spacing: Theme.gapLg

      IconBadge {
        Layout.alignment: page.wide ? Qt.AlignVCenter : Qt.AlignTop
        size: Theme.heroBadgeSize
        bordered: true
        tint: hero.tint
        fillAlpha: 0.16
        glyph: page.next.level === "busy" ? "" : page.next.glyph
        Spinner { anchors.centerIn: parent; running: page.next.level === "busy"; visible: running; size: parent.width * 0.45; color: hero.tint }
      }
      ColumnLayout {
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.alignment: Qt.AlignVCenter
        spacing: Theme.gapXs
        AppText { Layout.fillWidth: true; text: page.next.title; size: "heading"; strong: true; wrapMode: Text.Wrap }
        AppText { Layout.fillWidth: true; text: page.next.text; tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.2 }
      }
      ActionButton {
        Layout.alignment: Qt.AlignVCenter
        visible: page.wide && hero.hasCta
        text: page.next.cta || ""
        glyph: page.next.ctaGlyph || ""
        kind: "primary"
        enabled: page.next.cta !== "Run" || !proj.building
        onClicked: if (page.next.go) page.next.go()
      }
    }
    ActionButton {
      Layout.leftMargin: hero.textInset
      visible: !page.wide && hero.hasCta
      text: page.next.cta || ""
      glyph: page.next.ctaGlyph || ""
      kind: "primary"
      enabled: page.next.cta !== "Run" || !proj.building
      onClicked: if (page.next.go) page.next.go()
    }

    // readiness: one pill chip per check, each opens what fixes it
    Flow {
      Layout.fillWidth: true
      Layout.leftMargin: hero.textInset
      spacing: Theme.gapSm
      Repeater {
        model: page.checks
        delegate: Rectangle {
          id: chk
          required property var modelData
          readonly property bool hot: chkHover.hovered
          readonly property color mark: modelData.ok ? (modelData.update ? Commons.Color.accent : Theme.success) : Theme.faint
          implicitHeight: Theme.controlHeightCompact
          implicitWidth: chkRow.implicitWidth + Theme.controlPadXCompact * 2
          radius: height / 2
          color: hot ? Util.alpha(Commons.Color.foreground, 0.11) : Util.alpha(Commons.Color.foreground, 0.06)
          border.width: Style.normalBorderWidth
          border.color: hot ? Theme.hairlineHot : "transparent"
          scale: chkTap.pressed ? Theme.pressScale : 1
          Behavior on color { ColorAnimation { duration: Theme.durHover } }
          Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }

          Row {
            id: chkRow
            anchors.centerIn: parent
            spacing: Theme.iconGap
            Spinner { anchors.verticalCenter: parent.verticalCenter; visible: chk.modelData.busy; running: visible; size: Style.font.bodySmall }
            // ready with an update waiting: the accent download glyph Setup's update row uses
            Icon {
              anchors.verticalCenter: parent.verticalCenter
              visible: !chk.modelData.busy
              glyph: chk.modelData.ok ? (chk.modelData.update ? Model.Glyph.download : Model.Glyph.checkCircle) : Model.Glyph.circle
              size: Style.font.bodySmall
              color: chk.mark
            }
            AppText {
              anchors.verticalCenter: parent.verticalCenter
              text: chk.modelData.label
              size: "small"
              tone: chk.hot || !chk.modelData.ok ? "primary" : "dim"
            }
          }
          HoverHandler { id: chkHover; cursorShape: Qt.PointingHandCursor }
          TapHandler { id: chkTap; onTapped: chk.modelData.go() }
        }
      }
    }
  }

  // ================================================================ quick actions
  Flow {
    Layout.fillWidth: true
    spacing: Theme.buttonGap
    ActionButton { text: "New app"; glyph: Model.Glyph.plus; tooltip: "Create an app from a template"; onClicked: page.app.nav("projects", { action: "new" }) }
    ActionButton { text: "Open Setup"; glyph: Model.Glyph.rocket; onClicked: page.app.nav("setup") }
    ActionButton { text: "Mirror screen"; glyph: Model.Glyph.camera; disabled: !page.dev.connected; tooltip: page.dev.connected ? "See your iPhone's screen" : "Connect your iPhone first"; onClicked: page.app.nav("device", { tab: "screen", action: "mirror" }) }
    ActionButton { text: "Connect AI agents"; glyph: Model.Glyph.robot; tooltip: "Let tools like Claude Code build and run your apps"; onClicked: page.app.nav("settings", { section: "agents" }) }
  }

  // ================================================================ iPhone + Apple ID
  // Same anatomy in both cards: badge header, name + one dim line, then tiles at the bottom, so the
  // two cards stay the same height side by side. The whole card opens its page.
  GridLayout {
    Layout.fillWidth: true
    columns: page.wide ? 2 : 1
    columnSpacing: Theme.pageGap
    rowSpacing: Theme.pageGap

    // ------------------------------------------------ iPhone
    Card {
      id: phoneCard
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.preferredWidth: 1
      readonly property var c: page.dev.current
      readonly property var info: page.dev.info || ({})
      readonly property string st: page.dev.connState
      readonly property var battery: page.dev.connected && phoneCard.info.battery && phoneCard.info.battery.level !== undefined && phoneCard.info.battery.level !== null ? phoneCard.info.battery : null
      readonly property string connLevel: st === "connected" ? "ok" : (st === "locked" || st === "untrusted" || st === "not-paired" ? "warn" : "info")
      title: "iPhone"
      glyph: Model.Glyph.phone
      glyphBadge: true
      glyphColor: Theme.hueDevice
      edgeColor: Theme.hueDevice
      clickable: true
      hoverChevron: true   // Card hides it while a header button shows
      onClicked: page.app.nav("device")
      actions: [
        ActionButton {
          id: devModeBtn
          visible: !!phoneCard.c && page.dev.connected && phoneCard.info.developerMode === false
          text: "Turn on Developer Mode"; glyph: Model.Glyph.arrowRight; compact: true
          onClicked: page.app.nav("device", { action: "devmode" })
        },
        ActionButton {
          id: reconnectBtn
          visible: !!phoneCard.c && !page.dev.connected && (phoneCard.st === "unreachable" || phoneCard.st === "idle")
          text: "Reconnect"; glyph: Model.Glyph.sync; compact: true; kind: "ghost"
          onClicked: page.dev.reconnect()
        }
      ]

      Skeleton { Layout.fillWidth: true; visible: page.dev.status === "loading" && !phoneCard.c; lines: 2 }
      EmptyState {
        Layout.fillWidth: true
        visible: page.dev.status === "needs-setup"
        compact: true
        glyph: Model.Glyph.toolbox
        title: "iPhone tools aren't installed"
        text: "Setup installs them so iOS Studio can talk to your iPhone."
        actionText: "Install"; actionGlyph: Model.Glyph.download; actionKind: "secondary"
        onAction: page.app.openSetupStep("pymobiledevice3")
      }
      ErrorState {
        Layout.fillWidth: true
        visible: page.dev.status === "error" && !phoneCard.c
        compact: true
        app: page.app
        error: page.dev.error
        onRetry: page.dev.refresh()
      }
      EmptyState {
        Layout.fillWidth: true
        visible: !phoneCard.c && page.dev.status !== "loading" && page.dev.status !== "needs-setup" && page.dev.status !== "error"
        compact: true
        glyph: Model.Glyph.phone
        title: "No iPhone connected"
        text: "Plug it in with a cable, or pair it over Wi-Fi."
        actionText: "Connect iPhone"; actionGlyph: Model.Glyph.link; actionKind: "secondary"
        onAction: page.app.nav("device", { action: "pair" })
      }

      // connected / known device
      ColumnLayout {
        Layout.fillWidth: true
        visible: !!phoneCard.c
        spacing: Theme.gapXxs
        AppText { Layout.fillWidth: true; text: phoneCard.c ? (phoneCard.c.name || "iPhone") : ""; size: "heading"; strong: true; elide: Text.ElideRight }
        AppText {
          Layout.fillWidth: true
          text: {
            var c = phoneCard.c || {}
            var parts = []
            if (c.model) parts.push(c.model)
            if (c.ios) parts.push("iOS " + c.ios)
            return parts.join(" · ")
          }
          visible: text !== ""
          tone: "dim"; elide: Text.ElideRight
        }
      }
      Item { Layout.fillHeight: true }
      RowLayout {
        Layout.fillWidth: true
        visible: !!phoneCard.c
        spacing: Theme.gridGap
        StatTile {
          Layout.fillWidth: true
          Layout.fillHeight: true
          Layout.preferredWidth: 1
          compact: true
          label: "Connection"
          glyph: phoneCard.st === "connected" ? (phoneCard.c && phoneCard.c.transport === "usb" ? Model.Glyph.usb : Model.Glyph.wifi) : Model.Glyph.link
          tint: phoneCard.connLevel === "info" ? Theme.dim : Theme.levelColor(phoneCard.connLevel)
          valueColor: phoneCard.connLevel === "warn" ? Theme.warn : Commons.Color.foreground
          value: {
            switch (phoneCard.st) {
            case "connected": return phoneCard.c && phoneCard.c.transport === "usb" ? "USB" : "Wi-Fi"
            case "locked": return "Locked"
            case "untrusted": return "Not trusted"
            case "not-paired": return "Not paired"
            case "unreachable": return "Not nearby"
            default: return "Connecting…"
            }
          }
          sub: page.dev.connected && phoneCard.info.developerMode !== undefined && phoneCard.info.developerMode !== null
               ? (phoneCard.info.developerMode ? "Developer Mode on" : "Developer Mode off")
               : (page.dev.connected ? "" : "Last seen on this computer")
        }
        StatTile {
          Layout.fillWidth: true
          Layout.fillHeight: true
          Layout.preferredWidth: 1
          visible: !!phoneCard.battery
          readonly property bool low: !!phoneCard.battery && phoneCard.battery.level < 20 && !phoneCard.battery.charging
          compact: true
          label: "Battery"
          glyph: phoneCard.battery && phoneCard.battery.charging ? Model.Glyph.batteryCharging : Model.Glyph.battery
          tint: low ? Theme.warn : Theme.success
          valueColor: low ? Theme.warn : Commons.Color.foreground
          value: phoneCard.battery ? phoneCard.battery.level + "%" : ""
          sub: phoneCard.battery && phoneCard.battery.charging ? "Charging" : "On battery"
          meter: phoneCard.battery ? Model.clamp(phoneCard.battery.level / 100, 0, 1) : -1
        }
      }
    }

    // ------------------------------------------------ Apple ID
    Card {
      id: idCard
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.preferredWidth: 1
      readonly property var e: page.acct.signingExpiry
      readonly property color tint: e ? Theme.levelColor(e.level) : Theme.dim
      title: "Apple ID"
      glyph: Model.Glyph.apple
      glyphBadge: true
      glyphColor: Theme.hueAccount
      edgeColor: Theme.hueAccount
      clickable: true
      hoverChevron: true
      onClicked: page.app.nav("account")
      actions: [
        ActionButton {
          id: renewBtn
          visible: page.acct.signedIn && !!idCard.e
          text: "Renew"; glyph: Model.Glyph.sync; compact: true
          kind: idCard.e && idCard.e.level !== "ok" ? "secondary" : "ghost"
          enabled: !page.proj.building
          tooltip: "Re-sign and reinstall your app for another week"
          onClicked: page.app.nav("projects", { action: "renew" })
        }
      ]

      Skeleton { Layout.fillWidth: true; visible: !page.acct.auth && (page.acct.status === "loading" || page.acct.status === "unknown"); lines: 2 }
      EmptyState {
        Layout.fillWidth: true
        visible: page.acct.status === "needs-setup"
        compact: true
        glyph: Model.Glyph.toolbox
        title: "Install xtool first"
        text: "xtool signs your apps. Setup installs it, then you can sign in."
        actionText: "Open Setup"; actionGlyph: Model.Glyph.rocket; actionKind: "secondary"
        onAction: page.app.openSetupStep("xtool")
      }
      ErrorState {
        Layout.fillWidth: true
        visible: page.acct.status === "error" && !page.acct.auth
        compact: true
        app: page.app
        error: page.acct.error
        onRetry: page.acct.refresh()
      }
      EmptyState {
        Layout.fillWidth: true
        visible: !!page.acct.auth && !page.acct.signedIn && page.acct.status !== "needs-setup"
        compact: true
        glyph: Model.Glyph.apple
        title: "Not signed in"
        text: "Sign in with your Apple ID to put apps on your iPhone. A free account works."
        actionText: "Sign in"; actionGlyph: Model.Glyph.key; actionKind: "secondary"
        onAction: page.app.nav("account", { action: "signin" })
      }

      // signed in
      ColumnLayout {
        Layout.fillWidth: true
        visible: page.acct.signedIn
        spacing: Theme.gapXxs
        AppText {
          Layout.fillWidth: true
          text: page.acct.team && page.acct.team.name ? page.acct.team.name : (page.acct.auth && page.acct.auth.appleId ? page.acct.auth.appleId : "Signed in")
          size: "heading"; strong: true; elide: Text.ElideRight
        }
        AppText {
          Layout.fillWidth: true
          text: (page.acct.auth && page.acct.auth.appleId ? page.acct.auth.appleId : "API key") + (page.acct.details ? (page.acct.free ? " · Free account" : " · Developer Program") : "")
          tone: "dim"; elide: Text.ElideRight
        }
      }
      Item { Layout.fillHeight: true }
      // signing countdown
      StatTile {
        Layout.fillWidth: true
        visible: page.acct.signedIn
        compact: true
        label: "Signing"
        glyph: Model.Glyph.timer
        tint: idCard.tint
        valueColor: idCard.e ? idCard.tint : Theme.dim
        value: idCard.e ? (idCard.e.hours <= 0 ? "Expired" : (idCard.e.hours < 48 ? Math.max(1, Math.round(idCard.e.hours)) + " h" : idCard.e.days + " days"))
                        : (page.acct.detailsLoading ? "Checking…" : "Not started")
        sub: idCard.e ? (idCard.e.hours > 0 ? "until your apps need re-signing" : "apps won't open until re-signed")
                      : (page.acct.detailsLoading ? "" : "Starts the first time you run an app")
        meter: idCard.e ? Model.clamp(idCard.e.hours / (page.acct.free ? 168 : 8760), 0, 1) : -1
      }
    }
  }

  // ================================================================ recent apps
  // List cards: rows `bleed`, so their glyphs and trailing items sit on the card's content edges and the hover
  // wash reaches out evenly towards the border.
  Card {
    Layout.fillWidth: true
    visible: !page.fresh
    title: "Your apps"
    glyph: Model.Glyph.apps
    badge: page.proj.items && page.proj.items.length ? page.proj.items.length : ""
    contentSpacing: Theme.gapXs
    actions: [ ActionButton { text: "All projects"; kind: "ghost"; compact: true; glyph: Model.Glyph.arrowRight; onClicked: page.app.nav("projects") } ]

    Skeleton { Layout.fillWidth: true; visible: !page.proj.loadedOnce && page.proj.status !== "error" && page.proj.status !== "needs-setup"; lines: 2; rowHeight: Theme.rowHeight }
    ErrorState { Layout.fillWidth: true; visible: page.proj.status === "error"; banner: true; bleed: true; app: page.app; error: page.proj.error; onRetry: page.proj.refresh() }
    EmptyState {
      Layout.fillWidth: true
      visible: page.proj.loadedOnce && page.proj.status !== "error" && (page.proj.items || []).length === 0
      compact: true
      glyph: Model.Glyph.sparkles
      title: "No apps yet"
      text: "Create one from a template, or add a folder with an xtool project."
      actionText: "New app"; actionGlyph: Model.Glyph.plus; actionKind: "secondary"
      onAction: page.app.nav("projects", { action: "new" })
      secondaryText: "Add folder"; secondaryGlyph: Model.Glyph.folderPlus
      onSecondary: page.app.nav("projects", { action: "add" })
    }
    Repeater {
      id: recentRepeater
      model: page.proj.loadedOnce ? page.proj.recent : []
      delegate: ListRow {
        id: prow
        required property var modelData
        required property int index
        readonly property var sg: modelData.signing || null
        readonly property bool hasDays: !!sg && sg.daysLeft !== null && sg.daysLeft !== undefined
        readonly property bool mine: page.proj.building && page.proj.build.path === modelData.path
        readonly property bool failed: !!modelData.lastBuild && modelData.lastBuild.result === "failed"
        readonly property bool expiring: hasDays && sg.daysLeft < 2
        // One status per row, most urgent first: building, signing running out, last build failed, days
        // left, last build. Warn/error ones go in a pill; calm ones are a faint caption.
        readonly property string level: mine ? "" : (expiring ? (sg.daysLeft <= 0 ? "error" : "warn") : (failed ? "error" : ""))
        readonly property string status: {
          if (mine) return "Building…"
          if (expiring) return sg.daysLeft <= 0 ? "Signing expired" : "Expires soon"
          var lb = modelData.lastBuild
          if (failed) return "Failed " + Model.relativeTime(lb.time)
          if (hasDays) return Math.floor(sg.daysLeft) + " days left"
          return lb ? "Built " + Model.relativeTime(lb.time) : ""
        }
        Layout.fillWidth: true
        bleed: true
        leading: [
          // The real icon with rounded corners: a MultiEffect mask (as in ProjectIconSheet), drawn as a plain
          // clipped square where the scene graph has no shaders (the software renderer, offscreen shots).
          // The monogram shows until the icon loads, or when there is none.
          Rectangle {
            id: appIcon
            width: Theme.badgeSize; height: width
            radius: Theme.radiusSmall
            color: Util.alpha(Commons.Color.accent, 0.14)
            clip: true
            readonly property bool shaders: GraphicsInfo.api !== GraphicsInfo.Software && GraphicsInfo.api !== GraphicsInfo.Unknown
            Image {
              id: rowIcon
              anchors.fill: parent
              visible: status === Image.Ready
              source: Util.fileUrl(prow.modelData.icon)
              cache: false      // Set icon… rewrites the same path
              sourceSize.width: Style.space(64); sourceSize.height: Style.space(64)
              fillMode: Image.PreserveAspectCrop
              asynchronous: true
              smooth: true
              layer.enabled: visible && appIcon.shaders
              layer.effect: MultiEffect { maskEnabled: true; maskSource: iconMask; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
            }
            Rectangle { id: iconMask; anchors.fill: parent; radius: parent.radius; visible: false; layer.enabled: true; layer.smooth: true }
            AppText {
              anchors.centerIn: parent
              visible: !rowIcon.visible
              text: String(prow.modelData.name || "?").replace(/[^A-Za-z0-9]/g, "").substring(0, 2).toUpperCase() || "?"
              size: "caption"; strong: true; tone: "accent"
            }
          }
        ]
        title: modelData.name || "App"
        // Two apps with one name (a copy in another folder) show their folder instead of the shared bundle ID.
        subtitle: page.sharedNames[modelData.name] === true ? (modelData.displayPath || "")
                  : (modelData.bundleId || modelData.displayPath || "")
        hasCursor: page.cursor === index
        onHovered: function(h) { if (h) page.cursor = index }
        onClicked: page.app.nav("projects")
        trailing: [
          // The status ends on the content edge beside an always-there round Run (quiet until the row is
          // hovered or has the cursor; busy while this app builds); the hero has the main Run.
          Row {
            height: runBtn.height
            width: implicitWidth - Theme.ghostBleed(runBtn)   // the play glyph's ink meets the content edge
            spacing: Theme.buttonGap
            AppText {
              anchors.verticalCenter: parent.verticalCenter
              visible: prow.level === "" && prow.status !== ""
              text: prow.status; size: "small"; tone: "faint"
            }
            StatusPill {
              anchors.verticalCenter: parent.verticalCenter
              visible: prow.level !== ""
              level: prow.level; text: prow.status; dot: true; compact: true
            }
            IconButton {
              id: runBtn
              anchors.verticalCenter: parent.verticalCenter
              glyph: Model.Glyph.play
              foreground: prow.hot || prow.mine ? Commons.Color.accent : Theme.faint
              busy: prow.mine
              disabled: page.proj.blocked(prow.modelData) || page.proj.building
              tooltip: page.proj.blocked(prow.modelData) ? "Built by its own scripts; allow it in its Build settings (Projects)" : (page.proj.canRun ? "Run: build, install and open on your iPhone" : "Connect your iPhone first")
              onClicked: page.runProject(prow.modelData)
            }
          }
        ]
      }
    }
  }

  // ================================================================ builds + crashes
  GridLayout {
    Layout.fillWidth: true
    visible: !page.fresh
    columns: page.wide ? 2 : 1
    columnSpacing: Theme.pageGap
    rowSpacing: Theme.pageGap

    // ------------------------------------------------ recent builds
    Card {
      id: buildsCard
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.preferredWidth: 1
      readonly property var builds: (page.proj.history || []).slice(0, 4)
      title: "Recent builds"
      glyph: Model.Glyph.hammer
      contentSpacing: Theme.gapXs
      actions: [ ActionButton { text: "Build logs"; kind: "ghost"; compact: true; glyph: Model.Glyph.arrowRight; onClicked: page.app.nav("logs", { tab: "builds" }) } ]

      QuietNote {
        Layout.fillWidth: true
        bleed: true
        visible: buildsCard.builds.length === 0
        glyph: Model.Glyph.hammer
        title: "No builds yet"
        text: "Builds you run show up here, with their logs."
      }
      Repeater {
        model: buildsCard.builds
        delegate: ListRow {
          required property var modelData
          Layout.fillWidth: true
          bleed: true
          glyphBadge: true
          glyph: modelData.result === "ok" ? Model.Glyph.checkCircle : (modelData.result === "cancelled" ? Model.Glyph.stop : Model.Glyph.error)
          glyphColor: modelData.result === "ok" ? Theme.success : (modelData.result === "cancelled" ? Theme.dim : Theme.error)
          title: (modelData.name || "App") + " · " + (page.logs.buildKindLabel ? page.logs.buildKindLabel(modelData.kind, modelData) : modelData.kind)
          subtitle: Model.relativeTime(modelData.time) + (modelData.duration ? " · " + Model.formatDuration(modelData.duration) : "")
                    + (modelData.errors > 0 ? " · " + Model.plural(modelData.errors, "error") : "")
          onClicked: page.app.nav("logs", { tab: "builds" })
        }
      }
      Item { Layout.fillHeight: true }
    }

    // ------------------------------------------------ crashes
    Card {
      id: crashCard
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.preferredWidth: 1
      // one row per app (newest report), with how many reports it has
      readonly property var own: {
        var seen = {}, out = []
        var list = (page.logs.crashes || []).filter(function(c) { return page.logs.isOwn(c) })
        for (var i = 0; i < list.length; i++) {
          var k = list[i].process || list[i].name
          if (seen[k]) { seen[k].count++; if (page.logs.isNew(list[i])) seen[k].newCount++; continue }
          seen[k] = { item: list[i], count: 1, newCount: page.logs.isNew(list[i]) ? 1 : 0 }
          out.push(seen[k])
        }
        return out.slice(0, 3)
      }
      readonly property int fresh: page.logs.newCrashCount || 0
      title: "Crashes"
      glyph: Model.Glyph.crash
      badge: fresh > 0 ? fresh + " new" : ""
      badgeLevel: "warn"
      contentSpacing: Theme.gapXs
      actions: [ ActionButton { text: "All crashes"; kind: "ghost"; compact: true; glyph: Model.Glyph.arrowRight; tooltip: "All crash reports"; onClicked: page.app.nav("logs", { tab: "crashes" }) } ]

      Skeleton { Layout.fillWidth: true; visible: page.logs.crashStatus === "loading" && crashCard.own.length === 0; lines: 2 }
      ErrorState {
        Layout.fillWidth: true
        visible: page.logs.crashStatus === "error" && crashCard.own.length === 0
        banner: true; bleed: true; app: page.app; error: page.logs.crashError
        onRetry: page.logs.refreshCrashes()
      }
      QuietNote {
        Layout.fillWidth: true
        bleed: true
        visible: page.logs.crashStatus !== "loading" && page.logs.crashStatus !== "error" && crashCard.own.length === 0
        glyph: page.dev.connected ? Model.Glyph.checkCircle : Model.Glyph.crash
        level: page.dev.connected && page.logs.crashStatus === "ready" ? "ok" : ""
        title: page.dev.connected && page.logs.crashStatus === "ready" ? "No crashes from your apps" : "No crash reports yet"
        text: page.dev.connected ? "If one of your apps crashes on the iPhone, it shows up here with a plain-language summary."
                                 : "Crash reports are read from your iPhone when it's connected."
      }
      Repeater {
        model: crashCard.own
        delegate: ListRow {
          id: crow
          required property var modelData
          readonly property var c: modelData.item
          readonly property bool isNew: modelData.newCount > 0
          Layout.fillWidth: true
          bleed: true
          glyphBadge: true
          glyph: Model.Glyph.crash
          glyphColor: isNew ? Theme.warn : Theme.dim
          title: c.process || c.name || "Crash"
          subtitle: page.logs.exceptionText(c) + " · " + Model.relativeTime(c.ts)
          // the count is a trailing pill/caption (not meta), so narrow cards keep every row one height
          trailing: [
            StatusPill {
              visible: crow.isNew
              level: "warn"; text: crow.modelData.newCount + " new"; dot: true; compact: true
            },
            AppText {
              visible: !crow.isNew && crow.modelData.count > 1
              text: Model.plural(crow.modelData.count, "report"); size: "small"; tone: "faint"
            }
          ]
          onClicked: page.app.nav("logs", { tab: "crashes", crash: c.name })
        }
      }
      Item { Layout.fillHeight: true }
    }
  }

  // ================================================================ fresh machine: Setup at a glance
  Card {
    Layout.fillWidth: true
    visible: page.fresh
    title: "What Setup does for you"
    glyph: Model.Glyph.rocket
    contentSpacing: Theme.gapXs
    Repeater {
      model: page.setup.groups || []
      delegate: ListRow {
        id: grow
        required property var modelData
        readonly property var items: (page.setup.steps || []).filter(function(s) { return s.group === modelData && s.id !== "platform" && !s.optional && s.state !== "optional" })
        readonly property int doneN: items.filter(function(s) { return s.state === "done" }).length
        readonly property var firstOpen: { for (var i = 0; i < items.length; i++) if (items[i].state !== "done") return items[i]; return null }
        Layout.fillWidth: true
        bleed: true
        visible: items.length > 0
        glyphBadge: true
        glyph: modelData === "System" ? Model.Glyph.gear : modelData === "Toolchain" ? Model.Glyph.toolbox : modelData === "Apple" ? Model.Glyph.apple : Model.Glyph.phone
        glyphColor: doneN === items.length ? Theme.success : Theme.dim
        title: modelData === "System" ? "System packages" : modelData === "Toolchain" ? "Swift, xtool and iPhone tools" : modelData === "Apple" ? "iOS SDK and your Apple ID" : "Your iPhone"
        subtitle: doneN === items.length ? "Done" : (firstOpen ? "Next: " + firstOpen.title : "")
        // a trailing caption (not meta), so it sits on the card's right edge like the other lists' counts
        trailing: [ AppText { text: grow.doneN + " of " + grow.items.length; size: "small"; tone: "faint" } ]
        onClicked: page.app.openSetupStep(firstOpen ? firstOpen.id : "")
      }
    }
  }
}
