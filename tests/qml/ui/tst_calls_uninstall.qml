import QtQuick
import QtTest
import Quickshell
import "../pages"
import "../services"

// Settings › Uninstall and phone calls (pages/SettingsPage.qml): the dialog says that they are turned off, and they are
// turned off before anything is removed, so that the helper's error can be shown here with its button. install.sh turns
// them off first too; when it stops, for that or anything else, the card says the script's own reason (the last line it
// wrote to stderr), never "run it in a terminal to see why".
TestCase {
  id: test
  name: "CallsUninstall"
  when: windowShown
  width: 900
  height: 700
  visible: true

  Component {
    id: appComponent
    QtObject {
      id: app
      property string page: "home"
      property string demo: ""
      property string home: "/home/me"
      property string repoPath: "/x"
      property string helperPath: "/x/bin/iosstudio-helper"
      property string configDir: "/home/me/.config/ios-studio"
      property string stateDir: "/home/me/.local/state/ios-studio"
      property string version: "0"
      property bool shortcutsOpen: false
      property var toasts: []
      property var opened: []
      property var went: []
      function toast(text) { toasts = toasts.concat([text]) }
      function toastError(e) { toast(e.message) }
      function openPath(path) { opened = opened.concat([path]) }
      // To Settings as shell.qml does it: the page that is there gets the params.
      function nav(page, params) {
        went = went.concat([page + " " + (params && (params.section || params.action) || "")])
        if (page !== "settings" || !test.view || typeof test.view.activated !== "function") return
        app.page = page
        test.view.activated(params || {})
      }
      property var asked: null                                    // the dialog that is open
      function confirm(o) { asked = o }
      function copyText(t) {}
      property var settings: ({})
      function setting(key, fallback) { return settings[key] === undefined ? fallback : settings[key] }
      function setSetting(key, value) { settings = Object.assign({}, settings, { [key]: value }) }
      property var projects: QtObject {
        property var defaultRoots: []
        property var editorInfo: ({ editors: [] })
        property bool editorInfoLoading: false
        function loadEditors() {}
        function refresh() {}
        function pickFolder(start, done, fail) {}
      }
      property var device: QtObject { property var devices: [] }
      property var toolchain: QtObject { property string channel: "tested"; property bool applying: false; function setChannel(v) {} }

      // ---- the helper: the `calls` commands answer when the test says so (slow), or with `refuses`
      property var status: ({ enabled: false, running: false, sound: "computer", contacts: false, requirements: [] })
      property var broken: null                                   // `calls status` can't be read
      property var refuses: null                                  // a switch that the helper refuses
      property var ran: []
      property int checked: 0
      property bool slow: false
      property var waiting: null
      property var cli: QtObject {
        function call(args, input, done, fail) {
          if (args[0] !== "calls") return
          app.ran = app.ran.concat([args.join(" ")])
          const a = args.slice(1).join(" ")
          const now = () => {
            if (app.refuses) return fail(app.refuses)
            const s = Object.assign({}, app.status)
            if (a === "enable" || a === "disable") { s.enabled = s.running = a === "enable"; app.calls.connected = s.enabled }
            if (a === "contacts --on" || a === "contacts --off") { s.contacts = a === "contacts --on"; app.calls.contacts = s.contacts ? "loading" : "off" }
            app.status = s
            done(s)
          }
          if (app.slow) app.waiting = now
          else now()
        }
        function fetcher(args) {
          if (args[0] === "calls") return (done, fail) => { app.checked++; app.broken ? fail(app.broken) : done(app.status) }
          if (args.join(" ") === "app status") return (done, fail) => done({ keybinding: { bound: false, key: "", conflicts: [] }, windowRule: { mode: "tile" }, opaque: true })
          if (args.join(" ") === "app about") return (done, fail) => done({ commit: "abc", omarchy: "4", quickshell: "0.2" })
          return (done, fail) => done({ agents: [], clients: [], editors: [] })
        }
      }

      // ---- the listener
      property var calls: QtObject {
        property bool connected: false
        property string serviceState: "ready"
        property string computer: "omarchy"
        property string iphone: "none"
        property string iphoneName: ""
        property var phones: []
        property var calls: []
        property string contacts: "off"
        property string sound: "computer"
        property var sounds: []                                   // what was asked for
        property var soundError: null
        property int book: 0
        property string folder: ""
        function request(cmd, cb) {}
        function connectPhone(cb) {}
        function watchContacts(on) {}
        function setSound(where, cb) { sounds = sounds.concat([where]); if (soundError) cb(false, soundError); else { sound = where; cb(true, null) } }
      }
      property var callSetup: CallSetupService { app: app }
      property var phoneBook: PhoneBook { svc: app.calls; active: false }
    }
  }
  Component { id: pageComponent; SettingsPage { width: 900; height: 700 } }
  Component { id: narrowComponent; SettingsPage { width: 440; height: 700 } }

  property var app
  property var view
  readonly property Item win: Window.window ? Window.window.contentItem : null

  function init() {
    Quickshell.started = []
    app = createTemporaryObject(appComponent, test)
    app.page = "settings"
    view = pageComponent.createObject(test, { app: app })
    view.flickable.contentY = view.flickable.contentHeight - view.flickable.height      // the Uninstall card is the last one
    frame()
  }
  function cleanup() { if (view) view.destroy(); view = null; wait(0) }
  function frame() { win.Window.window.update(); waitForRendering(view) }
  function find(ok, from) {
    const kids = (from || win).children
    for (let i = kids.length - 1; i >= 0; i--) {
      if (!kids[i].visible || kids[i].opacity === 0) continue
      const hit = ok(kids[i]) ? kids[i] : find(ok, kids[i])
      if (hit) return hit
    }
    return null
  }
  function sees(text, from) { return find(i => typeof i.text === "string" && i.text.includes(text), from) !== null }
  function button(text, from) { return find(i => i.text === text && i.kind !== undefined, from) }
  function click(item) {
    verify(item, "something to click")
    const p = item.mapToItem(null, item.width / 2, item.height / 2)
    mouseMove(win, p.x, p.y)
    mouseClick(win, p.x, p.y)
    frame()
  }
  function card(title) { return find(i => i.title === title && i.contentSpacing !== undefined) }
  function uninstallCard() { return card("Uninstall iOS Studio") }
  // The script that was started, as one line.
  function started() { return Quickshell.started.map(p => p.command.join(" ")).join(" | ") }
  readonly property string script: "timeout 300 /x/install.sh --uninstall"      // with a limit, as every program the app starts
  // The script ends with `code` after writing `said` to stderr. Its end and the end of its output come in either order.
  function scriptEnds(code, said, outputFirst) {
    const p = Quickshell.started[Quickshell.started.length - 1]
    const output = () => { p.stderr.text = said; p.stderr.streamFinished() }
    if (outputFirst) output()
    p.end(code)
    if (!outputFirst) output()
    frame()
  }
  function strip() { return find(i => i.banner === true && i.runFix !== undefined, uninstallCard()) }
  // Uninstall, and Uninstall again in the dialog.
  function uninstall() {
    app.asked = null
    click(button("Uninstall", uninstallCard()))
    verify(app.asked, "the dialog")
    app.asked.onConfirm()
    frame()
  }

  // What install.sh --uninstall turns off (its `calls disable` and `projects autorenew --disable`, and `agents
  // disconnect` for every tool) is said before the user agrees to it.
  function test_the_dialog_says_what_is_turned_off() {
    click(button("Uninstall", uninstallCard()))
    compare(app.asked.title, "Uninstall iOS Studio?")
    verify(app.asked.message.includes("Phone calls and automatic re-signing are turned off, and AI tools are disconnected."), app.asked.message)
    compare(app.asked.destructive, true)
    verify(sees("turns off phone calls and automatic re-signing", uninstallCard()))
    compare(app.ran.length, 0)                                    // nothing before the user agrees
    compare(started(), "")
  }

  // In a narrow window too: what is turned off is never the part that is cut off.
  function test_the_card_says_all_of_it_in_a_narrow_window() {
    view.destroy()
    view = narrowComponent.createObject(test, { app: app })
    frame()
    const said = find(i => typeof i.text === "string" && i.text.includes("turns off phone calls and automatic re-signing") && i.lineCount !== undefined, view)
    verify(said, "the card's own words")
    compare(said.truncated, false)
    verify(said.lineCount > 2, "a window narrow enough for more than two lines")
    verify(said.text.endsWith("Your projects, settings and the iOS toolchain stay."))
  }

  // Phone calls first, through the helper; the script only after its answer.
  function test_phone_calls_are_turned_off_before_anything_is_removed() {
    app.slow = true
    uninstall()
    compare(app.ran.join(), "calls disable")
    compare(started(), "")
    compare(button("Uninstall", uninstallCard()).busy, true)
    app.waiting()
    compare(started(), script)
    compare(button("Uninstall", uninstallCard()).busy, true)      // until the script has ended
  }

  // They can't be turned off: nothing is removed, the reason is said in the card, and its button leads to the switch.
  function test_phone_calls_that_cant_be_turned_off_stop_the_uninstall() {
    app.refuses = { code: "systemd", message: "Couldn't turn off phone calls.", fix: { label: "Open Settings", page: "settings", section: "calls" } }
    uninstall()
    compare(app.ran.join(), "calls disable")
    compare(started(), "")
    verify(sees("iOS Studio wasn't uninstalled. Couldn't turn off phone calls.", uninstallCard()))
    compare(app.toasts.length, 0)
    compare(button("Uninstall", uninstallCard()).busy, false)
    const phoneCalls = card("Phone calls")
    verify(phoneCalls.mapToItem(view.flickable, 0, 0).y < 0, "the switch is far up")
    click(button("Open Settings", uninstallCard()))
    compare(app.went.join(), "settings calls")
    tryVerify(() => Math.abs(phoneCalls.mapToItem(view.flickable, 0, 0).y - view.spacing) < 1, 5000, "the section is at the top")
  }

  // The next try starts clean, and goes through when the helper does.
  function test_uninstall_again_after_it_failed() {
    app.refuses = { code: "systemd-timeout", message: "The system didn't answer in time." }
    uninstall()
    verify(sees("iOS Studio wasn't uninstalled. The system didn't answer in time.", uninstallCard()))
    compare(button("Try again", uninstallCard()), null)           // "Uninstall" is the way to try again
    app.refuses = null
    app.slow = true
    uninstall()
    verify(!sees("wasn't uninstalled"))
    app.waiting()
    compare(started(), script)
  }

  // The script itself fails: phone calls are off by then, and the section says so.
  function test_a_script_that_fails_leaves_the_switch_right() {
    app.status = Object.assign({}, app.status, { enabled: true, running: true })
    app.callSetup.load(true)
    uninstall()
    compare(app.callSetup.enabled_, true)                         // read before; nothing has told it yet
    const before = app.checked
    scriptEnds(1, "It didn't work.\n", true)
    compare(app.checked, before + 1)
    compare(app.callSetup.enabled_, false)
    compare(button("Uninstall", uninstallCard()).busy, false)
  }

  // Why it stopped is the script's own last line, in the card. Nothing sends the user to a terminal.
  readonly property string stillOn: "iOS Studio wasn't uninstalled, and nothing was removed. Couldn't turn off phone calls. Turn them off in Settings › Phone calls, then uninstall again."
  function test_the_scripts_reason_is_said_in_the_card_data() {
    return [{ tag: "output, then the end", first: true }, { tag: "the end, then output", first: false }]
  }
  function test_the_scripts_reason_is_said_in_the_card(d) {
    uninstall()
    scriptEnds(1, "  rm: a line of some tool\n" + stillOn + "\n", d.first)
    const said = strip()
    verify(said, "the strip")
    compare(said.message, stillOn)
    verify(sees(stillOn, said))
    compare(app.toasts.length, 0)
    verify(!find(i => typeof i.text === "string" && /terminal|--uninstall/.test(i.text), view), "no terminal command anywhere")
    compare(button("Try again", uninstallCard()), null)           // "Uninstall" is the way to try again
    compare(button("Uninstall", uninstallCard()).busy, false)
    // and the next try starts clean
    uninstall()
    compare(strip(), null)
    compare(Quickshell.started.length, 2)
  }
  // Busy until both are there: the reason is never missed because the end came first.
  function test_it_waits_for_the_reason() {
    uninstall()
    Quickshell.started[0].end(1)
    frame()
    compare(button("Uninstall", uninstallCard()).busy, true)
    compare(strip(), null)
    Quickshell.started[0].stderr.text = stillOn
    Quickshell.started[0].stderr.streamFinished()
    frame()
    compare(strip().message, stillOn)
  }
  function test_a_script_that_says_nothing_or_takes_too_long_data() {
    return [{ tag: "nothing", code: 1, said: "", says: "iOS Studio wasn't uninstalled. Something went wrong." },
            { tag: "only blank lines", code: 2, said: "\n \n", says: "iOS Studio wasn't uninstalled. Something went wrong." },
            { tag: "stopped at the limit", code: 124, said: "", says: "iOS Studio wasn't uninstalled completely: it took too long and was stopped. Uninstall again to finish." },
            { tag: "a very long line", code: 1, said: "x".repeat(5000), says: "x".repeat(299) + "…" }]
  }
  function test_a_script_that_says_nothing_or_takes_too_long(d) {
    uninstall()
    scriptEnds(d.code, d.said, true)
    compare(strip().message, d.says)
    compare(app.toasts.length, 0)
  }
  // Done: the app quits, whatever was written.
  function test_a_script_that_ends_well_shows_nothing() {
    uninstall()
    Quickshell.started[0].end(0)
    frame()
    compare(strip(), null)
    compare(app.toasts.length, 0)
  }
}
