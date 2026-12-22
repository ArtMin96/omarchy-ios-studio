import QtQuick
import QtTest
import "../../lib/Model.js" as Model

// Model.ddiProgressText / ddiWaitMs: the iPhone page's line and the request's time limit while the developer image
// is downloaded and installed (the device daemon's ddiProgress event). Run by tests/qml/test_qml_core.py.
TestCase {
  name: "ModelDdiProgress"

  function test_text() {
    compare(Model.ddiProgressText({ phase: "downloading", bytes: 8200000, total: 19700000 }, true), "Downloading 8.2 of 19.7 MB")
    compare(Model.ddiProgressText({ phase: "downloading", bytes: 900, total: 0 }, true), "Downloading the developer image…")
    compare(Model.ddiProgressText({ phase: "downloaded" }, true), "Installing on your iPhone…")
    compare(Model.ddiProgressText({ phase: "installing", udid: "U" }, false), "Installing on your iPhone…")
    compare(Model.ddiProgressText({ phase: "failed", error: { code: "ddi-download", message: "Offline." } }, false), "Offline.")
  }

  function test_nothingToSay() {
    compare(Model.ddiProgressText(null, true), "")
    compare(Model.ddiProgressText({ phase: "downloaded" }, false), "")     // a screenshot asked and gave up
    compare(Model.ddiProgressText({ phase: "installed" }, true), "")
  }

  function test_requestsWaitWhileItMoves() {
    verify(Model.ddiWaitMs({ phase: "downloading" }) > 30000)
    verify(Model.ddiWaitMs({ phase: "installing" }) > 240000)
    compare(Model.ddiWaitMs({ phase: "failed" }), 0)
  }
}
