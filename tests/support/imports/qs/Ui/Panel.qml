// Host-boundary double for qs.Ui.Panel: the shell's base popup item.
import QtQuick

Item {
  id: root
  property QtObject bar: null
  property var settings: ({})
  property string moduleName: ""
  property string ipcTarget: ""
  property bool manageIpc: true
  property alias controller: controller
  property bool popoutSwitching: false
  property bool popoutSwitchClosing: false
  readonly property bool opened: controller.open
  readonly property color barForeground: "black"

  function open() { controller.show() }
  function close() { controller.hide() }
  function toggle() { opened ? close() : open() }
  function switchPanel(direction) { return false }
  function setting(name, fallback) {
    var value = settings ? settings[name] : undefined
    return value === undefined || value === null ? fallback : value
  }

  QtObject {
    id: controller
    property bool open: false
    function show() { open = true }
    function hide() { open = false }
  }
}
