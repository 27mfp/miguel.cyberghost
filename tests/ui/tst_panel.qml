import QtQuick
import QtTest
import "../.." as Plugin

// Regression: the popup used to be created with Loader.setSource(), whose
// properties are a one-off snapshot. A panel that loaded before the service
// existed kept cyberghost == null, so KeyboardPanel.open never became true and
// the bar icon did nothing. cyberghost must follow the bar instead.
TestCase {
  name: "PanelServiceInjection"
  when: windowShown

  QtObject {
    id: service
    property string kind: "service"
  }

  QtObject {
    id: bareBar
    property color barForeground: "black"
  }

  QtObject {
    id: shellDouble
    function serviceFor(pluginId) { return service }
  }

  QtObject {
    id: host
    property color barForeground: "black"
    property string fontFamily: "sans"
    property QtObject shell: shellDouble
  }

  Component {
    id: factory
    Plugin.Panel {}
  }

  function test_serviceFollowsTheBar() {
    const panel = createTemporaryObject(factory, null)
    verify(panel)
    compare(panel.cyberghost, null)

    panel.bar = host
    compare(panel.cyberghost, service)

    // A bar without a service registry must leave it empty, not throw.
    panel.bar = bareBar
    compare(panel.cyberghost, null)
  }
}
