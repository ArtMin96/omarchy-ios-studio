import QtQuick
import QtTest
import "../../lib/CallSetup.js" as CallSetup

// What a switch or a step's button failed with (lib/CallSetup.js): where it is shown, with which button, and when it is
// over. The errors are the helper's (helper/iosstudio/features/calls/unit.py, contacts.py). Run by tests/qml/test_qml_core.py.
TestCase {
  name: "CallSetupErrors"

  readonly property var here: ({ label: "Open Settings", page: "settings", section: "calls" })          // unit.SETTINGS
  readonly property var again: ({ label: "Try again", page: "settings", action: "contacts-install" })    // contacts.install
  readonly property var setup: ({ label: "Open Setup", page: "setup", action: "tools" })
  readonly property var site: ({ label: "Read more", url: "https://example.org/help" })
  function error(fix) { return Object.assign({ code: "systemd", message: "The background service for calls didn't start." }, fix ? { fix: fix } : {}) }
  function step(n, action) { return { step: n, id: "x", action: action || "" } }
  function fixOf(e) { return e && e.fix ? e.fix.label + ">" + (e.fix.url || e.fix.page || "here:" + e.fix.action) : "none" }

  // ------------------------------------------------------------ the place a fix leads to

  function test_the_section_data() {
    return [{ tag: "section", p: { section: "calls" }, is: true }, { tag: "tab", p: { tab: "calls" }, is: true },
            { tag: "step", p: { step: "calls" }, is: true }, { tag: "action", p: { action: "calls" }, is: true },
            { tag: "a longer action", p: { action: "calls-contacts" }, is: true },
            { tag: "another section", p: { section: "editor" }, is: false }, { tag: "another action", p: { action: "recalls" }, is: false },
            { tag: "what is done in that section", p: { action: "contacts-install" }, is: true },
            { tag: "an action that isn't a place", p: { action: "update" }, is: false },
            { tag: "nothing", p: {}, is: false }, { tag: "no params", p: null, is: false }]
  }
  function test_the_section(d) { compare(CallSetup.isSection(d.p), d.is) }

  // ------------------------------------------------------------ the button an error gets

  function test_the_button_data() {
    return [
      // A fix that leads to where the user is would be a button that does nothing.
      { tag: "Open Settings, in Settings", fix: here, where: "settings", step: step(1, "enable"), want: "none" },
      { tag: "Open Settings, on the Calls page", fix: here, where: "page", step: step(1, "enable"), want: "Open Settings>settings" },
      { tag: "Open Settings, without a step", fix: here, where: "page", step: null, want: "Open Settings>settings" },
      // What the step's own button does isn't offered a second time.
      { tag: "Try again is the step's Install", fix: again, where: "page", step: step(3, "contacts-install"), want: "none" },
      { tag: "the same in Settings", fix: again, where: "settings", step: step(3, "contacts-install"), want: "none" },
      // Another action is done where the user is: it has no page to go to.
      { tag: "Try again at another step", fix: again, where: "page", step: step(3, "contacts-on"), want: "Try again>here:contacts-install" },
      { tag: "the same in Settings", fix: again, where: "settings", step: step(3, "contacts-on"), want: "Try again>here:contacts-install" },
      { tag: "Try again without a step", fix: again, where: "settings", step: null, want: "Try again>here:contacts-install" },
      // Everything else is as the helper sent it.
      { tag: "another page", fix: setup, where: "settings", step: step(1, "enable"), want: "Open Setup>setup" },
      { tag: "a link", fix: site, where: "settings", step: null, want: "Read more>https://example.org/help" },
      { tag: "Settings, another section", fix: { label: "Open Settings", page: "settings", section: "editor" }, where: "settings", step: null, want: "Open Settings>settings" },
      { tag: "no fix", fix: null, where: "page", step: step(1, "enable"), want: "none" }
    ]
  }
  function test_the_button(d) {
    const e = error(d.fix), shown = CallSetup.errorAt(e, d.where, d.step)
    compare(fixOf(shown), d.want)
    compare(shown.message, e.message)
    compare(shown.code, e.code)
    compare(fixOf(e), d.fix ? fixOf({ fix: d.fix }) : "none")      // the helper's error itself isn't changed
  }
  function test_an_error_that_stays_as_it_is_is_the_same_object() {
    const e = error(setup)
    verify(CallSetup.errorAt(e, "page", null) === e)
    compare(CallSetup.errorAt(null, "page", null), null)
  }
  // Every action a fix can name is one the service has a branch for (tests/qml/ui/tst_calls_failures.qml runs each).
  function test_the_actions() {
    for (const a of ["enable", "restart", "contacts-on", "contacts-watch", "contacts-install", "recheck", "connect"]) verify(CallSetup.ACTIONS.includes(a), a)
    verify(!CallSetup.ACTIONS.includes("calls"))
    verify(!CallSetup.ACTIONS.includes("contacts-retry"))         // no fix and no step names it any more
  }

  // ------------------------------------------------------------ where a failure is shown

  function test_where_data() {
    const at = (what, where, n) => ({ tag: what + " at " + where + (n ? " step " + n : ""), what: what, where: where, step: n ? step(n, "x") : null })
    return [
      // Settings › Phone calls: under the switch it belongs to.
      Object.assign(at("on", "calls"), { shown: true }), Object.assign(at("on", "contacts"), { shown: false }),
      Object.assign(at("off", "calls"), { shown: true }), Object.assign(at("restart", "calls", 1), { shown: true }),
      Object.assign(at("contacts-on", "contacts", 3), { shown: true }), Object.assign(at("contacts-on", "calls", 3), { shown: false }),
      Object.assign(at("contacts-off", "contacts"), { shown: true }), Object.assign(at("install", "contacts", 3), { shown: true }),
      Object.assign(at("install", "calls", 3), { shown: false }),
      // `calls status` has its own place there, at the top of the section.
      Object.assign(at("check", "calls", 1), { shown: false }), Object.assign(at("check", "contacts", 3), { shown: false }),
      // The Calls page: at the step whose button it was. It has no button that turns anything off.
      Object.assign(at("on", "page", 1), { shown: true }), Object.assign(at("restart", "page", 1), { shown: true }),
      Object.assign(at("on", "page", 2), { shown: true }), Object.assign(at("on", "page", 3), { shown: false }),
      Object.assign(at("contacts-on", "page", 3), { shown: true }), Object.assign(at("install", "page", 3), { shown: true }),
      Object.assign(at("contacts-on", "page", 2), { shown: false }),
      Object.assign(at("off", "page", 1), { shown: false }), Object.assign(at("contacts-off", "page", 3), { shown: false }),
      Object.assign(at("check", "page", 1), { shown: true }), Object.assign(at("check", "page", 3), { shown: true }),
      Object.assign(at("on", "page"), { shown: false }), Object.assign(at("check", "page"), { shown: false })
    ]
  }
  function test_where(d) {
    const e = error()
    compare(CallSetup.failureAt({ what: d.what, error: e }, d.where, d.step), d.shown ? e : null)
  }
  function test_where_it_is_shown_it_has_its_button() {
    const f = { what: "on", error: error(here) }
    compare(fixOf(CallSetup.failureAt(f, "calls", step(1, "enable"))), "none")
    compare(fixOf(CallSetup.failureAt(f, "page", step(1, "enable"))), "Open Settings>settings")
    compare(CallSetup.failureAt(null, "page", step(1, "enable")), null)
  }

  // ------------------------------------------------------------ when it is over

  function test_over_data() {
    const st = o => Object.assign({ enabled: true, running: true, contacts: false, requirements: [] }, o || {})
    const obex = { id: "obex", ok: false, message: "x", fix: { label: "Install", action: "contacts-install" } }
    const live = (connected, contacts) => ({ connected: connected, contacts: contacts || "" })
    return [
      { tag: "on: the listener doesn't answer", what: "on", st: st(), live: live(false), over: false },
      { tag: "on: it is switched on, and nothing runs", what: "on", st: st({ running: false }), live: live(false), over: false },
      { tag: "on: the listener answers", what: "on", st: st(), live: live(true), over: true },
      { tag: "restart: the listener answers", what: "restart", st: st(), live: live(true), over: true },
      { tag: "restart: not yet", what: "restart", st: st(), live: live(false), over: false },
      { tag: "off: still on", what: "off", st: st(), live: live(true), over: false },
      { tag: "off: it is off", what: "off", st: st({ enabled: false }), live: live(false), over: true },
      { tag: "off: nothing is known", what: "off", st: null, live: live(false), over: false },
      { tag: "contacts on: the listener has them off", what: "contacts-on", st: st({ contacts: true }), live: live(true, "off"), over: false },
      { tag: "contacts on: the listener says nothing", what: "contacts-on", st: st({ contacts: true }), live: live(false, ""), over: false },
      { tag: "contacts on: it reads them", what: "contacts-on", st: st({ contacts: true }), live: live(true, "loading"), over: true },
      { tag: "contacts on: the iPhone has to allow it", what: "contacts-on", st: st({ contacts: true }), live: live(true, "not-allowed"), over: true },
      { tag: "contacts on: it has them", what: "contacts-on", st: st({ contacts: true }), live: live(true, "ready"), over: true },
      { tag: "contacts on: it still can't read them", what: "contacts-on", st: st({ contacts: true }), live: live(true, "unavailable"), over: false },
      { tag: "contacts on: nobody answers any more", what: "contacts-on", st: st({ contacts: true }), live: live(false, "loading"), over: false },
      { tag: "contacts off: still on", what: "contacts-off", st: st({ contacts: true }), live: live(true, "ready"), over: false },
      { tag: "contacts off: off", what: "contacts-off", st: st(), live: live(true, "off"), over: true },
      { tag: "install: the package is missing", what: "install", st: st({ requirements: [obex] }), live: live(true, "unavailable"), over: false },
      { tag: "install: it is there", what: "install", st: st(), live: live(true, "unavailable"), over: true },
      { tag: "check: it can't be read", what: "check", st: st(), live: live(true), read: false, over: false },
      { tag: "check: it was read", what: "check", st: st(), live: live(true), read: true, over: true },
      { tag: "something else", what: "", st: st(), live: live(true), read: true, over: false }
    ]
  }
  function test_over(d) { compare(CallSetup.over(d.what, d.st, d.live, d.read === true), d.over) }
}
