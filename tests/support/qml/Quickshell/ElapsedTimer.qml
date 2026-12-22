import QtQuick

// Goes on by itself, whatever a test does to Date.now(); `Date.passed` (ms) makes more time go by at once.
QtObject {
  readonly property var _now: Date.real || (Date.real = Date.now)
  readonly property real _start: _now.call(Date) + (Date.passed || 0)
  function elapsedMs() { return Math.floor(_now.call(Date) + (Date.passed || 0) - _start) }
}
