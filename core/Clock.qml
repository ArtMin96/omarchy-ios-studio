pragma Singleton
import QtQuick
import Quickshell

// Milliseconds that only go forward, for ages, limits and durations. Date.now() jumps when the clock is set, by hand or
// by the network, so it is only for what is a date (a recent call "5 minutes ago").
Singleton {
  id: root
  function now() { return timer.elapsedMs() }
  ElapsedTimer { id: timer }
}
