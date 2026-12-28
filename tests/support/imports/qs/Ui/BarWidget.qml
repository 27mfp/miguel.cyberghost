// Host-boundary double for qs.Ui.BarWidget: the base of every bar widget.
import QtQuick

Item {
  property QtObject bar: null
  property string moduleName: ""
  property var settings: ({})
  readonly property bool vertical: bar && bar.vertical ? true : false

  function setting(name, fallback) {
    var value = settings ? settings[name] : undefined
    return value === undefined || value === null ? fallback : value
  }
}
