import QtQuick

// The kit's filter for hover under a pointer that doesn't move (components/common/AppSelect.qml): here every move counts.
QtObject {
  property Item referenceItem: null
  function reset() {}
  function allowInitialSample() {}
  function moved(item, mouse) { return true }
}
