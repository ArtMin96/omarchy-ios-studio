import QtQuick
import QtTest
import "../../lib/Model.js" as Model

// Model.appearanceText / TEXT_SIZES: the values of iPhone › Appearance in words. Run by tests/qml/test_qml_core.py.
TestCase {
  name: "ModelAppearance"

  function test_values() {
    compare(Model.appearanceText("style", "dark"), "Dark")
    compare(Model.appearanceText("reduceMotion", false), "Off")
    compare(Model.appearanceText("increaseContrast", true), "On")
    compare(Model.appearanceText("liquidGlass", 0.5), "50%")
    compare(Model.appearanceText("liquidGlass", 0), "0%")
    compare(Model.appearanceText("colorFilter", "off"), "Off")
    compare(Model.appearanceText("textSize", "large"), "Large (iOS default)")
    compare(Model.appearanceText("textSize", "somethingNew"), "SomethingNew")
  }

  // what the iPhone can't report is never shown as a value
  function test_unknown() {
    compare(Model.appearanceText("increaseContrast", null), "")
    compare(Model.appearanceText("liquidGlass", undefined), "")
  }

  function test_everyTextSizeOnce() {
    compare(Model.TEXT_SIZES.length, 12)
    compare(new Set(Model.TEXT_SIZES.map(function(t) { return t.value })).size, 12)
  }
}
