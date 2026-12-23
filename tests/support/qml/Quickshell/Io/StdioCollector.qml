import QtQuick

// A test says what was written and that it ended: collector.text = "…"; collector.streamFinished().
QtObject {
  property string text: ""
  signal streamFinished()
}
