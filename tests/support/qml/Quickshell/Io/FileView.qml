import QtQuick

QtObject {
  property string path: ""
  property bool printErrors: true
  signal loaded()
  function text() { return "" }
  function reload() {}
}
