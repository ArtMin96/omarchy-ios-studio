import QtQuick
import QtTest
import "../../lib/Model.js" as Model

// Model.themeNamedColors / pickNamedHue: the category hues Theme.qml takes from colors.toml.
// Run by tests/qml/test_qml_core.py.
TestCase {
  name: "ThemeHues"

  readonly property string jade: [
    '# Year of the Horse: jade palette',
    'mode = "dark"',
    'accent = "#8bcbb1"',
    'selection = "#2b5147"',
    'muted = "#64887b"',
    'background = "#142620"',
    'foreground = "#dfede5"',
    'red = "#D88D91"',
    'blue = "#96b7d0"',
    'cyan = "#86c7c5"',
    'bright_magenta = "#c9b4da"',
    'brown = "#7e8970"',
    'grey = "#808080"',
    'black = "#152620"',
    'red = "#000000"',
  ].join("\n")

  function test_parsesNamedColours() {
    var n = Model.themeNamedColors(jade)
    compare(n.red, "#d88d91")            // lower-cased, first one wins
    compare(n.blue, "#96b7d0")
    compare(n.accent, "#8bcbb1")
    compare(n.background, undefined)     // not hues
    compare(n.selection, undefined)
    compare(n.muted, undefined)
    compare(n.mode, undefined)
  }

  function test_emptyInput() {
    compare(Object.keys(Model.themeNamedColors("")).length, 0)
    compare(Object.keys(Model.themeNamedColors(null)).length, 0)
  }

  function test_picksFirstReadable() {
    var n = Model.themeNamedColors(jade)
    compare(Model.pickNamedHue(n, ["blue", "cyan"], "#142620"), "#96b7d0")
    compare(Model.pickNamedHue(n, ["teal", "cyan"], "#142620"), "#86c7c5")   // missing name: next one
    compare(Model.pickNamedHue(n, "magenta", "#142620"), "#c9b4da")          // bright_ variant
  }

  function test_skipsGreyAndBackgroundLike() {
    var n = Model.themeNamedColors(jade)
    compare(Model.pickNamedHue(n, ["grey"], "#142620"), "")    // no saturation
    compare(Model.pickNamedHue(n, ["black"], "#142620"), "")   // the background's luminance
    compare(Model.pickNamedHue(n, ["nothing"], "#142620"), "")
    compare(Model.pickNamedHue({}, ["blue"], "#142620"), "")
  }

  function test_lightBackground() {
    var n = { yellow: "#f0f0a0", orange: "#d08020" }
    // pale yellow is too close to a white background; orange reads
    compare(Model.pickNamedHue(n, ["yellow", "orange"], "#ffffff"), "#d08020")
  }
}
