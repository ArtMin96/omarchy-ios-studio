import QtQuick
import Quickshell
import Quickshell.Io

// CallService's line socket: Quickshell's Socket behind the few names the service uses, in its own file so the
// service itself loads without Quickshell (tests/qml gives it a stand-in with the same names).
Item {
  id: root
  visible: false
  property string path: {
    const demo = Quickshell.env("IOSSTUDIO_DEMO") || Quickshell.env("IOSSTUDIO_DEMO_CALLS")
    return (Quickshell.env("IOSSTUDIO_RUNTIME_DIR")
            || (Quickshell.env("XDG_RUNTIME_DIR") || "/nonexistent") + (demo ? "/ios-studio-demo" : "/ios-studio")) + "/calls.sock"
  }
  property bool wanted: false          // connect while true; set it false and true again to retry
  signal line(string text)
  signal closed()                      // the connection ended, or couldn't be made

  function send(text) { socket.write(text + "\n"); socket.flush() }

  Socket {
    id: socket
    property bool was: false
    path: root.path
    connected: root.wanted
    parser: SplitParser { onRead: function(data) { root.line(data) } }
    onConnectionStateChanged: {
      if (connected) was = true
      else if (was) { was = false; Qt.callLater(root.closed) }
    }
    onError: function(e) { if (!connected && !was) Qt.callLater(root.closed) }     // may come while `connected` is being set
  }
}
