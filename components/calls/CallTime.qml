import QtQuick
import qs.Commons
import "../common"

// A call's time in digits of one width: its box only grows when a digit is added.
AppText {
  id: root
  tone: "inherit"
  font.features: ({ "tnum": 1 })
  width: Math.ceil(widest.advanceWidth)
  TextMetrics { id: widest; font: root.font; text: root.text.replace(/\d/g, "0") }
}
