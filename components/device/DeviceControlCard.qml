import QtQuick
import QtQuick.Layouts
import Quickshell.Io
import "../common"
import "../../lib/Model.js" as Model

// Screen tab: turn the iPhone, and copied text between it and this computer. Both clipboards are read only by
// a click here, over pipes, and the text is never shown, kept or logged. The phone's text is marked as sensitive on
// this computer's clipboard, so that clipboard histories skip it.
Card {
  id: root
  required property var app
  readonly property var svc: app.device
  property string running: ""             // the button that is waiting: "left" | "right" | "send" | "get"
  readonly property bool idle: svc.connected && running === ""

  title: "Rotate and clipboard"
  subtitle: "Turn the iPhone, or move copied text between it and this computer"
  glyph: Model.Glyph.phoneLink
  glyphBadge: true
  glyphColor: Theme.hueDevice

  function rotate(way) {
    root.running = way
    root.svc.request("orientation.rotate", { direction: way }, function(ok, d) {
      root.running = ""
      if (!ok) root.app.toastError(d)
      else if (d.locked) root.app.toast("Orientation lock is on. Turn it off in Control Centre so the screen can follow.", "warn")
    })
  }

  function send(text) {
    if (text === "") { root.running = ""; root.app.toast("There is no text on this computer's clipboard.", "info"); return }
    root.svc.request("clipboard.set", { text: text }, function(ok, d) {
      root.running = ""
      if (ok) root.app.toast("Copied to your iPhone. Paste it there.", "ok")
      else root.app.toastError(d)
    })
  }

  function get() {
    root.running = "get"
    slowHint.restart()
    root.svc.request("clipboard.get", { full: true }, function(ok, d) {
      slowHint.stop()
      if (!ok) { root.running = ""; root.app.toastError(d); return }
      if (d.kind !== "text") {
        root.running = ""
        root.app.toast(d.kind === "empty" ? "Your iPhone's clipboard is empty." : "Your iPhone's clipboard has no text on it.", "info")
        return
      }
      root.app.logs.copyPrivateText(d.text, function(done, marked) {
        root.running = ""
        if (!done) { root.app.toast("The text couldn't be copied on this computer.", "error"); return }
        const copied = d.truncated ? "Copied the first " + Model.formatBytes(1 << 20) + " from your iPhone." : "Copied from your iPhone. Paste it here."
        root.app.toast(marked ? copied : copied + " It may stay in this computer's clipboard history.", marked ? "ok" : "warn")
      })
    }, 130000)
  }
  Timer {
    id: slowHint
    interval: 12000
    onTriggered: root.app.toast("Your iPhone is still loading the copied text. This can take a minute.", "info")
  }

  Process {
    id: paste
    property int code: -1
    property bool read: false
    command: ["bash", "-c", Model.PASTE_TEXT]
    onStarted: { code = -1; read = false }
    stdout: StdioCollector { id: pasted; onStreamFinished: { paste.read = true; paste.finish() } }
    onExited: function(exitCode) { paste.code = exitCode; paste.finish() }
    // Its end and the end of its output come in either order.
    function finish() {
      if (code < 0 || !read) return
      if (!Model.clipboardHung(code)) { root.send(pasted.text); return }
      root.running = ""
      root.app.toast("This computer's clipboard didn't answer. Copy the text again, then try once more.", "error")
    }
  }

  Flow {
    Layout.fillWidth: true
    spacing: Theme.buttonGap
    ActionButton { text: "Rotate left"; glyph: Model.Glyph.rotateLeft; busy: root.running === "left"; enabled: root.idle || busy; onClicked: root.rotate("left") }
    ActionButton { text: "Rotate right"; glyph: Model.Glyph.rotateRight; busy: root.running === "right"; enabled: root.idle || busy; onClicked: root.rotate("right") }
    ActionButton {
      text: "Send clipboard"; glyph: Model.Glyph.upload; tooltip: "Put the text copied on this computer on the iPhone's clipboard"; busy: root.running === "send"; enabled: root.idle || busy
      onClicked: { root.running = "send"; paste.running = true }
    }
    ActionButton {
      text: "Get clipboard"; glyph: Model.Glyph.download; busy: root.running === "get"; enabled: root.idle || busy
      tooltip: "Copy the text on the iPhone's clipboard to this computer"
      onClicked: root.get()
    }
  }
}
