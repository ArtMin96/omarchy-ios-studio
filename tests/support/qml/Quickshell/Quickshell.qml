pragma Singleton
import QtQuick

QtObject {
  property var started: []               // every Process that was started, the last one last
  function env(name) { return "" }
}
