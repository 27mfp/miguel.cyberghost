import QtQuick
import QtTest
import "../.." as Plugin

// Regression for #9: Omarchy publishes the service after the bar widget exists.
// The panel used to keep a null service from its creation, so the bar icon and
// summon did nothing. Uses the real widget, panel and service together.
TestCase {
  id: testCase
  name: "PanelLateService"
  visible: true
  when: windowShown
  width: 480
  height: 700

  Component {
    id: serviceFactory
    Plugin.Service {}
  }

  Component {
    id: barFactory
    QtObject {
      id: host
      property color barForeground: "black"
      property string fontFamily: "sans"
      property bool vertical: false
      property var services: ({})
      property var saved: []
      property string tooltip: ""
      function showTooltip(target, text) { tooltip = target.tooltipHovered ? text : "" }
      function hideTooltip(target) { tooltip = "" }
      property QtObject shell: QtObject {
        function serviceFor(id) { return host.services[id] || null }
        // Like the host: replaces the whole entry, then hands it back to the widget.
        function updateEntryInline(id, settings) {
          host.saved = host.saved.concat([JSON.parse(JSON.stringify(settings))])
          testCase.widget.settings = host.saved[host.saved.length - 1]
          return true
        }
      }
    }
  }

  Component {
    id: bareBarFactory
    QtObject {
      property color barForeground: "black"
      property string fontFamily: "sans"
      property bool vertical: false
      property QtObject shell: null
    }
  }

  Component {
    id: widgetFactory
    Plugin.BarWidget {}
  }

  property var widget: null

  // The widget goes first, as in the shell: its bar and service outlive it.
  function cleanup() {
    widget.destroy()
    wait(0)
  }

  function init() {
    // Any "Cannot read property ... of null" while the service is late is a bug.
    failOnWarning(/TypeError/)
    failOnWarning(/ReferenceError/)
  }

  function publish(bar, service) {
    bar.services = service ? ({ "miguel.cyberghost": service }) : ({})
  }

  function test_openRequestedBeforeTheServiceIsHonoured() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar, settings: { country: "NL" } })
    compare(widget.cyberghost, null)

    widget.open()
    verify(widget.opened)
    const popup = findChild(widget, "keyboardPanel")
    verify(popup)
    verify(!popup.open)
    compare(popup.loadedContent, null)

    const service = createTemporaryObject(serviceFactory, testCase)
    publish(bar, service)
    compare(widget.cyberghost, service)
    verify(popup.open)
    verify(findChild(popup, "vpnPanelContent"))
    compare(findChild(popup, "vpnPanelContent").service, service)
    verify(service.panelOpen)
    compare(service.settings.country, "NL")

    widget.close()
    verify(!popup.open)
    verify(!service.panelOpen)
  }

  function test_barIconClicksAndTooltip() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar })
    widget.width = widget.implicitWidth
    widget.height = widget.implicitHeight
    const service = createTemporaryObject(serviceFactory, testCase)
    publish(bar, service)
    service.setupDone = true
    mouseMove(widget, 5, 5)
    tryCompare(bar, "tooltip", "CyberGhost VPN: Disconnected (Click to open)")
    // The host's left-click area calls this; right and middle reach the widget itself.
    widget.triggerPress(Qt.LeftButton)
    verify(widget.opened)
    compare(bar.tooltip, "")
    service.connecting = true
    compare(bar.tooltip, "")
    service.connecting = false
    mouseClick(widget, 5, 5)
    verify(!widget.opened)
    service.connected = true
    service.activeCountry = "ES"
    service.barStyle = "throughput"
    service.rxRate = 1024
    const label = findChild(widget, "barLabel")
    const width = label.width
    service.rxRate = 1023.9 * 1024 * 1024
    compare(label.width, width)
  }

  function test_openAndCloseBeforeTheServiceLeavesItClosed() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar })
    widget.togglePanel()
    widget.togglePanel()
    const service = createTemporaryObject(serviceFactory, testCase)
    publish(bar, service)
    verify(!findChild(widget, "keyboardPanel").open)
    verify(!service.panelOpen)
  }

  function test_openPanelFollowsAReplacedService() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar })
    const first = createTemporaryObject(serviceFactory, testCase)
    publish(bar, first)
    widget.open()
    const popup = findChild(widget, "keyboardPanel")
    const second = createTemporaryObject(serviceFactory, testCase)
    publish(bar, second)
    verify(popup.open)
    compare(findChild(popup, "vpnPanelContent").service, second)
    verify(second.panelOpen)
  }

  function test_registryNeverStartsASecondService() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar })
    // A late service must not be bridged by a fallback one: that is a second daemon.
    compare(widget.cyberghost, null)
    verify(!findChild(widget, "fallbackService").active)
  }

  function test_barWithoutARegistryUsesItsOwnService() {
    widget = widgetFactory.createObject(testCase, { settings: { country: "NL" } })
    compare(widget.cyberghost, null)
    widget.bar = createTemporaryObject(bareBarFactory, testCase)
    verify(widget.cyberghost)
    compare(widget.cyberghost.settings.country, "NL")
    widget.open()
    verify(findChild(widget, "keyboardPanel").open)
  }

  function test_changedSettingsAreSavedAndSurviveARestart() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar, settings: { defaultCountry: "NL", trustedSsids: "Home" } })
    const service = createTemporaryObject(serviceFactory, testCase)
    publish(bar, service)
    compare(service.country, "NL")
    service.setCountry("ES")

    service.toggleFavorite("GB")
    service.setHideDetails(true)
    tryCompare(bar, "saved", [{
      defaultCountry: "NL",
      trustedSsids: "Home",
      favoriteCountries: ["ES", "PT", "NL", "CH", "RO", "GB"],
      hideDetails: true
    }])
    compare(service.country, "ES") // Saving must not put the default destination back.

    const restarted = createTemporaryObject(serviceFactory, testCase)
    publish(bar, restarted)
    compare(restarted.favoriteCountries.indexOf("GB"), 5)
    verify(restarted.hideDetails)
  }

  function test_aSavedProfileKeepsItsRouting() {
    const bar = createTemporaryObject(barFactory, testCase)
    widget = widgetFactory.createObject(testCase, { bar: bar, settings: { splitLan: true, dnsPreset: "cloudflare" } })
    const service = createTemporaryObject(serviceFactory, testCase)
    publish(bar, service)

    service.applyProfile("cafe-strict", false)
    service.toggleFavorite("GB")
    tryVerify(function() { return bar.saved.length === 1 })
    // An older saved value must not quietly bypass the tunnel again.
    verify(!service.splitLan)
    verify(!service.splitTailscale)

    const restarted = createTemporaryObject(serviceFactory, testCase)
    publish(bar, restarted)
    compare(restarted.activeProfile, "cafe-strict")
    verify(!restarted.splitLan)
    verify(!restarted.splitTailscale)
    compare(restarted.dnsPreset, "quad9")
  }
}
