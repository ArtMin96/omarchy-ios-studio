import QtQuick
import QtQuick.Layouts
import qs.Commons
import "../common"
import "../../lib/CallSetup.js" as CallSetup
import "../../lib/Model.js" as Model

// The Calls page until everything is there: the one step that is next, large, under the marks of the three. It says what to
// do and ticks the step off by itself. What the steps are and say is in CallSetup.guide, for Settings too.
//   CallGuide { guide: setup.guide; busy: setup.acting; onAction: setup.run(guide); onOther: setup.runOther(guide); onLater: setup.notNow() }
// What the step's button failed with stands under it, as everywhere in the app (ErrorState):
//   CallGuide { …; app: page.app; error: setup.failureAt("page"); onFixed: function(fix) { setup.fixed(fix) } }
ColumnLayout {
  id: root
  property var guide: null
  property bool busy: false
  property var app: null                         // where an error's button leads from
  property var error: null                       // the helper's error for this step, null when there is none
  property string computer: ""
  property string arrived: ""                    // step 4: what came, "" while it is read
  readonly property int step: guide ? guide.step : 0
  readonly property bool hasButton: !!guide && guide.label !== ""      // the step's own, solid one
  signal action()
  signal other()                                 // the step's second, quieter button (guide.other)
  signal later()
  signal fixed(var fix)                          // the error's button was pressed
  spacing: 0

  Row {
    Layout.alignment: Qt.AlignHCenter
    visible: root.step > 0
    spacing: Theme.gapMd
    Repeater {
      model: CallSetup.STEPS
      delegate: Row {
        id: mark
        required property string modelData
        required property int index
        readonly property bool done: index + 1 < root.step
        readonly property bool next: index + 1 === root.step
        spacing: Theme.gapMd
        Rectangle {
          visible: mark.index > 0
          anchors.verticalCenter: parent.verticalCenter
          width: Style.space(20)
          height: Style.spacing.hairline
          color: Theme.hairlineHot
        }
        IconBadge {
          anchors.verticalCenter: parent.verticalCenter
          size: Style.space(20)
          glyph: mark.done ? Model.Glyph.check : ""
          text: mark.done ? "" : String(mark.index + 1)
          tint: mark.done ? Theme.success : mark.next ? Theme.accent : Theme.fg
          fillAlpha: mark.done || mark.next ? 0.16 : 0.06
          glyphColor: mark.done ? Theme.success : mark.next ? Theme.accent : Theme.dim
        }
        AppText {
          anchors.verticalCenter: parent.verticalCenter
          text: mark.modelData
          size: "small"
          tone: mark.next ? "primary" : "dim"
          strong: mark.next
        }
      }
    }
  }

  AppText {
    Layout.fillWidth: true
    Layout.topMargin: Style.space(48)
    horizontalAlignment: Text.AlignHCenter
    text: !root.guide ? "" : root.step === 4 ? (root.arrived === "" ? "Reading your contacts and recent calls" : "All set") : root.guide.title
    size: "display"
    strong: true
    wrapMode: Text.Wrap
  }
  AppText {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapLg
    visible: text !== ""
    horizontalAlignment: Text.AlignHCenter
    text: !root.guide ? "" : root.step === 4 ? root.arrived : root.guide.text
    tone: "dim"
    wrapMode: Text.Wrap
    lineHeight: 1.3
  }
  SyncContactsPicture {
    Layout.alignment: Qt.AlignHCenter
    Layout.topMargin: Theme.gapXxl
    visible: !!root.guide && root.guide.id === "sync-contacts"
    computer: root.computer || "This computer"
  }
  Row {
    Layout.alignment: Qt.AlignHCenter
    Layout.topMargin: Theme.gapXxl
    visible: root.hasButton
    spacing: Theme.buttonGap
    ActionButton {
      text: root.guide ? root.guide.label : ""
      kind: "primary"
      busy: root.busy
      target: root.guide ? root.guide.id : null      // a click on one step's button never does the next one's
      onClicked: root.action()
    }
    ActionButton {
      visible: text !== ""
      text: (root.guide && root.guide.otherLabel) || ""
      target: root.guide ? root.guide.id : null
      onClicked: root.other()
    }
  }
  ErrorState {
    Layout.fillWidth: true
    Layout.topMargin: Theme.gapXxl
    visible: !!root.error
    banner: true
    showRetry: false                             // the step's own button is the way to try again
    fixKind: root.hasButton ? "secondary" : "primary"       // one solid button: the step's own, when it has one
    app: root.app
    error: root.error
    onFixed: function(fix) { root.fixed(fix) }
  }
  Row {
    id: waiting
    Layout.alignment: Qt.AlignHCenter
    Layout.topMargin: Theme.gapXxl
    visible: !!root.guide && root.guide.wait !== ""
    spacing: Theme.gapMd
    Spinner { anchors.verticalCenter: parent.verticalCenter; size: Style.font.body; running: root.visible && !!root.guide && root.guide.wait !== "" }
    AppText { anchors.verticalCenter: parent.verticalCenter; text: root.guide ? root.guide.wait : ""; size: "small"; tone: "dim" }
  }
  AppText {
    Layout.fillWidth: true
    Layout.topMargin: waiting.visible ? Theme.gapMd : Theme.gapXl      // under the line that waits, or under the buttons
    visible: text !== ""
    horizontalAlignment: Text.AlignHCenter
    text: root.guide ? root.guide.hint : ""
    size: "small"
    wrapMode: Text.Wrap
    lineHeight: 1.2
  }
  ActionButton {
    Layout.alignment: Qt.AlignHCenter
    Layout.topMargin: Theme.gapLg
    visible: root.step === 3
    text: "Not now"
    kind: "ghost"
    onClicked: root.later()
  }
}
