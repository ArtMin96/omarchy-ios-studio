import QtQuick
import Quickshell

// Starts nothing. A test finds it in Quickshell.started and says itself what it did: stdout.read("line"), exited(0).
QtObject {
  id: root
  property var command: []
  property var environment: ({})
  property bool running: false
  property bool stdinEnabled: false
  property var stdout: null
  property var stderr: null
  signal exited(int code)
  onRunningChanged: if (running) Quickshell.started = Quickshell.started.concat([root])
  function write(text) {}
  function end(code) { running = false; exited(code) }
}
