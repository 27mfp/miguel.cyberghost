import QtQuick

Item {
  property string label: ""
  property string placeholderText: ""
  property string value: ""
  property bool showLabel: true
  property var options: []
  property bool popupOpen: false
  property int popupMinHeight: 0
  property int rowHeight: 32
  property color foreground: "white"
  property color accent: "#7aa2f7"
  property color popupBorder: "#555555"
  property string fontFamily: "sans-serif"
  function open() {
    popupOpen = true
  }
  function close() {
    popupOpen = false
  }
  signal changed(string value)
  implicitHeight: rowHeight
}
