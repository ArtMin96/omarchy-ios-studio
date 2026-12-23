import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import qs.Commons
import "../common"
import "../../lib/CallSetup.js" as CallSetup
import "../../lib/Model.js" as Model

// Settings › Phone calls: the switch, what is missing with one button each, and where a call's sound goes
// (app.callSetup, app.calls; docs/features/calls.md).
//   CallsSection { Layout.fillWidth: true; app: page.app }
Card {
  id: root
  required property var app
  readonly property var setup: app.callSetup
  readonly property var svc: app.calls
  readonly property var guide: setup.current
  Binding { target: root.setup; property: "sectionShown"; value: root.visible && root.Window.visibility !== Window.Hidden && root.Window.visibility !== Window.Minimized }

  title: "Phone calls"
  subtitle: "Answer your iPhone's calls in a popup, even while iOS Studio is closed. Call from the Calls page."
  glyph: Model.Glyph.call
  contentSpacing: 0
  actions: [
    IconButton { glyph: Model.Glyph.help; tooltip: "How it works, and what is sent where"; onClicked: root.app.openPath(root.app.repoPath + "/docs/features/calls.md") },
    IconButton { glyph: Model.Glyph.refresh; tooltip: "Check again"; onClicked: root.setup.load(true) }
  ]

  ErrorState {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapLg
    visible: !!root.setup.error
    banner: true
    app: root.app
    error: CallSetup.errorAt(root.setup.error, "settings", root.guide)       // never a button that leads to this section
    onRetry: root.setup.load(true)
  }
  // What a switch, or the button of the step under it, failed with (setup.failure): under them, with the error's button.
  // An error whose fix leads to this section has none: the switch above the message is the way to try again
  // (CallSetup.errorAt).
  component Failure: ErrorState {
    property var setup: null                     // the section's
    property string group: ""                    // "calls" or "contacts": the switch it stands under
    property bool last: false                    // nothing follows it in the card
    Layout.fillWidth: true
    Layout.bottomMargin: last ? 0 : Theme.gapLg
    visible: !!error
    banner: true
    showRetry: false
    error: setup ? setup.failureAt(group) : null
    onFixed: function(fix) { setup.fixed(fix) }
  }

  SettingRow {
    title: "Show iPhone calls on this computer"
    description: "The iPhone connects over Bluetooth, as it would to a headset. It has to be in range, and while it's connected it may play its other sound here too. Nothing about your calls is stored."
    note: root.setup.ready ? root.setup.connectedText : ""
    noteLevel: "ok"
    // A switch moves only when what it says is true, and that can take a while: about 10 s here when the listener
    // fails at its start (systemd tries it again before it answers). Meanwhile this turns beside it. Its room is
    // always there, so the row's text and the switch stay where they are.
    Item {
      anchors.verticalCenter: parent.verticalCenter
      implicitWidth: switching.size
      implicitHeight: switching.size
      Spinner { id: switching; size: Style.font.body; running: root.setup.busy === "switch" }
    }
    AppSwitch {
      checked: root.setup.enabled_
      busy: root.setup.busy === "switch" || !root.setup.info
      interactive: !!root.setup.info && root.setup.busy === ""
      onToggled: root.setup.setEnabled(!checked)
    }
  }

  // The step that is next, as on the Calls page (CallSetup.guide). The switches here are themselves the first button of
  // their step, so that one isn't said twice.
  component StepRow: SettingRow {
    id: row
    property var guide: null
    property var setup: root.setup
    readonly property bool narrow: width > 0 && width < Style.space(560)
    visible: guide !== null
    title: guide ? guide.title : ""
    description: guide ? guide.text.replace("\n", " ") : ""
    note: guide ? guide.hint || guide.wait : ""
    // The step's button on the right edge and its second one before it; under it where two side by side would leave
    // the text a narrow strip.
    Item {
      id: buttons
      readonly property bool two: main.text !== "" && other.text !== ""
      readonly property bool stacked: two && row.narrow
      visible: main.text !== ""
      implicitWidth: !two ? main.width : stacked ? Math.max(main.width, other.width) : other.width + Theme.buttonGap + main.width
      implicitHeight: stacked ? main.height + Theme.buttonGap + other.height : main.height
      ActionButton {
        id: main
        anchors.right: parent.right
        text: row.guide ? row.guide.label : ""
        busy: row.setup.acting
        target: row.guide ? row.guide.id : null
        onClicked: row.setup.run(row.guide)
      }
      ActionButton {
        id: other
        visible: buttons.two
        x: buttons.stacked ? buttons.width - width : 0
        y: buttons.stacked ? main.height + Theme.buttonGap : 0
        text: (row.guide && row.guide.otherLabel) || ""
        kind: "ghost"
        target: row.guide ? row.guide.id : null
        onClicked: row.setup.runOther(row.guide)
      }
    }
  }
  StepRow { guide: root.guide && root.guide.step < 3 && root.guide.id !== "off" ? root.guide : null }
  Failure { app: root.app; setup: root.setup; group: "calls"; last: !root.setup.enabled_ }

  SettingRow {
    visible: root.setup.enabled_
    title: "Contacts and recent calls"
    description: "Reads names, numbers, pictures and recent calls from your iPhone, for the popup and the Calls page. They stay in this computer's memory only, and are erased when you switch this off."
                 + (!root.setup.contactsOn && CallSetup.asksPassword(root.setup.info) ? CallSetup.PASSWORD : "")
    Item {                                        // as beside the switch above: a package and a password can take long
      anchors.verticalCenter: parent.verticalCenter
      implicitWidth: installing.size
      implicitHeight: installing.size
      Spinner { id: installing; size: Style.font.body; running: root.setup.busy === "contacts" || root.setup.busy === "contacts-install" }
    }
    AppSwitch {
      checked: root.setup.contactsOn
      busy: root.setup.busy === "contacts" || root.setup.busy === "contacts-install"
      interactive: root.setup.busy === ""
      onToggled: root.setup.setContacts(!checked)
    }
  }
  StepRow { guide: root.guide && root.guide.step === 3 && root.guide.id !== "contacts-off" ? root.guide : null }
  SyncContactsPicture {
    Layout.topMargin: Theme.gapXs
    Layout.bottomMargin: Theme.gapLg
    visible: !!root.guide && root.guide.id === "sync-contacts"
    computer: root.svc.computer || "This computer"
  }
  Failure { app: root.app; setup: root.setup; group: "contacts"; visible: !!error && root.setup.enabled_ }

  SettingRow {
    visible: root.setup.enabled_
    title: "Sound of a call"
    description: "This computer: talk with its microphone and speakers. iPhone: the sound stays on the iPhone, and you still answer and end calls here."
    ButtonGroupLite {
      enabled: root.svc.connected
      options: [{ value: "computer", label: "This computer" }, { value: "iphone", label: "iPhone" }]
      value: (root.svc.connected ? root.svc.sound : root.setup.info && root.setup.info.sound) || "computer"
      onPicked: function(v) { if (v !== value) root.svc.setSound(v, function(ok, e) { if (!ok) root.app.toastError(e) }) }
    }
  }
}
