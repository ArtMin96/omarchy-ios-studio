pragma Singleton
import QtQuick

// The screen's pixels, for a popup that stays sharp at 125 % and 150 %: sizes and places of everything with an edge
// go through snap(), which gives the nearest logical length that is a whole number of screen pixels.
// calls.qml sets `ratio` from its window.
QtObject {
  property real ratio: 1
  readonly property real line: snap(1)            // a hairline: 1 px at 100 and 125 %, 2 px at 150 and 200 %
  function snap(v) { return Math.round(v * ratio) / ratio }
  // The next whole logical length that is also a whole number of screen pixels (a surface's size: both must hold).
  function whole(v) {
    const n = Math.ceil(v)
    for (let i = 0; i < 20; i++) if (Math.abs((n + i) * ratio - Math.round((n + i) * ratio)) < 0.001) return n + i
    return n
  }
}
