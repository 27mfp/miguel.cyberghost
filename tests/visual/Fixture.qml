import QtQuick
import Quickshell.Io
import "." as Plugin
import "Countries.js" as Countries
import "ServiceUtils.js" as Logic

// Runs inside the existing shell with REAL Omarchy controls, never test stubs.
// Only this synthetic service replaces the network/account boundary.
Plugin.Panel {
  id: preview
  moduleName: "test.cyberghost-release-180"
  ipcTarget: moduleName
  cyberghost: sample
  settings: ({
      reduceMotion: true
    })

  function descendants(object, output, seen) {
    if (!object || seen.indexOf(object) >= 0 || seen.length > 5000)
      return
    seen.push(object)
    if (object.objectName)
      output.push(object)
    if (object.contentItem)
      descendants(object.contentItem, output, seen)
    var children = object.data || object.children || []
    for (var i = 0; i < children.length; i++)
      descendants(children[i], output, seen)
  }
  function controls() {
    var found = []
    descendants(preview, found, [])
    return found
  }
  function find(name) {
    var found = controls()
    for (var i = 0; i < found.length; i++)
      if (found[i].objectName === name)
        return found[i]
    return null
  }
  function focusControl(object) {
    if (!object)
      return false
    if (object.activeFocusOnTab || object.objectName === "vpnPanelViewport") {
      object.forceActiveFocus()
      return true
    }
    var children = object.children || []
    for (var i = 0; i < children.length; i++)
      if (focusControl(children[i]))
        return true
    return false
  }
  function snapshot() {
    var data = {
      opened: preview.opened,
      setupMsg: sample.setupMsg,
      country: sample.country,
      connected: sample.connected,
      activeCountry: sample.activeCountry,
      recheckCalls: sample.recheckCalls,
      hideDetails: sample.hideDetails,
      mode: sample.serverType,
      protocol: sample.protocol,
      controls: {}
    }
    var items = controls()
    for (var i = 0; i < items.length; i++) {
      var item = items[i]
      if (item.width === undefined)
        continue
      var point = typeof item.mapToGlobal === "function" ? item.mapToGlobal(0, 0) : {
        x: 0,
        y: 0
      }
      data.controls[item.objectName] = {
        visible: item.visible,
        width: item.width,
        height: item.height,
        x: point.x,
        y: point.y,
        text: item.text && (item.objectName === "accountPassword" || item.objectName === "accountUsername") ? "<redacted>" : (item.text || ""),
        value: item.objectName === "dashboardCountryPicker" ? item.value : "",
        activeFocus: item.activeFocus === true,
        selected: item.selected === true,
        checked: item.checked === true,
        tooltipText: item.tooltipText || "",
        popupOpen: item.popupOpen === true,
        enabled: item.enabled !== false,
        busy: item.busy === true,
        contentHeight: item.contentHeight || 0,
        contentY: item.contentY || 0
      }
    }
    return JSON.stringify(data)
  }

  IpcHandler {
    target: "test.cyberghost-release-180"
    function snapshot(): string {
      return preview.snapshot()
    }
    function focus(name: string): bool {
      return preview.focusControl(preview.find(name))
    }
    function scenario(name: string): void {
      if (preview.visualContent) {
        preview.visualContent.dashboard.goTo(name === "settings" ? "settings" : "")
        preview.visualContent.scroll.contentY = 0
      }
      sample.pendingSwitch = null
      sample.globalDns = ["global", "narrow-global", "settings"].indexOf(name) >= 0
      sample.cancelling = name === "cancelling"
      sample.committing = name === "committing"
      sample.connecting = name === "connecting" || sample.cancelling || sample.committing
      sample.disconnecting = false
      sample.busy = sample.connecting
      sample.statusUnknown = name === "unknown"
      sample.statusProbeError = ""
      sample.actionStatus = ""
      sample.lastError = name === "error" ? "Could not reach the VPN server. Your connection was not changed." : ""
      sample.serverList = name === "relink" ? "probe" : "live"
      sample.sessionRevoked = name === "revoked"
      if (sample.sessionRevoked) sample.serverList = "probe"
      sample.hideDetails = name === "private"
      sample.setCountry("PT")
      sample.rxRate = name === "sampling" ? -1 : 505036.8
      sample.txRate = name === "sampling" ? -1 : 18124.8
      if (name === "disconnected") {
        sample.setCountry("PT")
        sample.hideDetails = false
        sample.protocol = "wireguard"
        sample.serverType = "traffic"
        sample.setupMsg = ""
        sample.lastError = ""
      }
      sample.readyCli = name !== "missing-cli"
      sample.cliConfigured = sample.readyCli
      sample.tunnelStale = name === "stale"
      sample.connected = sample.globalDns || ["connected", "stale", "sampling", "private", "settings", "cancelling", "committing"].indexOf(name) >= 0
      preview.preferredContentWidth = name.indexOf("narrow") === 0 ? 320 : 420
      preview.maximumContentHeight = name === "short-setup" ? 260 : 620
      var setup = name === "setup" || name === "short-setup"
      sample.setupCardState = setup ? "first-run" : "ready"
      sample.setupDone = !setup
      sample.readyCreds = !setup
      // "switch": connected to Portugal while Spain is selected.
      sample.activeCountry = sample.connected || name === "switch" ? "PT" : ""
      if (["switch", "retry", "rejected", "narrow-rejected"].indexOf(name) >= 0) {
        sample.connected = true
        sample.activeCountry = "PT"
        sample.setCountry(name === "switch" ? "ES" : "NL")
        if (name !== "switch") sample.pendingSwitch = {country: "NL", rejected: name !== "retry"}
      }
    }
  }

  QtObject {
    id: sample
    property bool statusUnknown: false
    property string rawStatusText: "{\"connected\":false}"
    property real statusObservedAt: Date.now()
    property var favoriteCountries: []
    property var recentCountries: []
    property int recheckCalls: 0
    property bool connected: false
    property bool connecting: false
    property bool cancelling: false
    property bool committing: false
    property bool globalDns: false
    property var pendingSwitch: null
    property bool ipConsentRequired: false
    function cancelConnect() {
      connecting = false
      cancelling = false
      busy = false
    }
    function confirmSwitch() {
      if (!pendingSwitch) return
      connectTo(pendingSwitch.country)
      pendingSwitch = null
    }
    property bool disconnecting: false
    readonly property bool active: connected || connecting
    property bool busy: false
    property bool setupDone: true
    property string setupCardState: "ready"
    property bool readyNm: true
    property bool readyNetwork: true
    property string nmPermission: "yes"
    property bool readyRequests: true
    property bool readyCreds: true
    property string accountName: "user@example.com"
    property string accountSource: "native"
    property string serverList: "live"
    property bool sessionRevoked: false
    property bool syncingServers: false
    property string syncProgress: ""
    property bool depsBusy: false
    property string actionKind: ""
    property bool resolvingAutomaticServer: false
    property string activeCountry: ""
    readonly property string activeCountryName: activeCountry ? Countries.countryName(activeCountry) : ""
    readonly property bool switchAvailable: connected && activeCountry !== "" && activeCountry !== country
    property real rxRate: 505036.8
    property real txRate: 18124.8
    property real rxBytes: 8804682956.8
    property real txBytes: 296122777.6
    property bool readyCli: true
    property bool cliConfigured: true
    property bool legacyTunnel: false
    property bool legacyCleanupAvailable: false
    property string legacyStatus: ""
    property bool regBusy: false
    property string setupMsg: ""
    property string lastError: ""
    property string statusProbeError: ""
    property string actionStatus: ""
    property string applyHint: ""
    property bool tunnelStale: false
    property string lastBackend: "networkmanager"
    property int rxIdleSec: 240
    property string country: "PT"
    property string countryName: "Portugal"
    property string countryFlag: "🇵🇹"
    property string protocol: "wireguard"
    property string serverType: "traffic"
    property string serverSelection: "fastest"
    property var serverOptions: Logic.serverOptions([
      {
        server: "lisbon-s405-i19",
        city: "Lisbon",
        load: 18
      }
    ], countryName)
    property bool loadingServers: false
    property string serverError: ""
    property bool streamingBusy: false
    property var streamingOptions: [
      {
        value: "Netflix",
        label: "Netflix"
      },
      {
        value: "Prime",
        label: "Prime"
      }
    ]
    property string streamingService: "Netflix"
    property string streamingError: ""
    property bool hideDetails: false
    property string publicIp: connected ? "192.0.2.42" : ""
    property bool fetchingIp: false
    property string publicCity: activeCountry === "ES" ? "Madrid" : activeCountry === "NL" ? "Amsterdam" : "Lisbon"
    property string publicCountry: activeCountry || "PT"
    property string publicOrg: connected ? "Example Network" : ""
    property string transferText: "↓ 12 MiB · ↑ 3 MiB"
    property string endpoint: "192.0.2.42:1337"
    property string activeServer: activeCountry === "ES" ? "madrid-s402-i14" : activeCountry === "NL" ? "amsterdam-s401-i12" : "lisbon-s405-i19"
    property string homeCountry: "US"
    property int activeServerLoad: 24
    property int uptimeSec: 8040
    property bool nospyOnly: false
    property string activeProfile: "dev-tailscale"
    property bool splitLan: true
    property bool splitTailscale: true
    property bool splitDocker: false
    property string dnsPreset: "cyberghost"
    property bool dropGuardEnabled: true
    property bool persistConnection: false
    property bool autoConnectUntrustedWifi: false
    property string currentSsid: "Home-5G"
    property string barStyle: "pill"
    property string accentMode: "theme"
    property bool reduceMotionSetting: true
    property var rxHistory: [1200000, 2600000, 4820000, 3650000, 5054136]
    property var txHistory: [90000, 180000, 220000, 155000, 188416]
    property var countryRtts: ({ "ES": { rtt_ms: 18 }, "PT": { rtt_ms: 12 }, "NL": { rtt_ms: 34 }, "CH": { rtt_ms: 29 }, "RO": { rtt_ms: 46 } })
    property var integrityAudit: connected ? ({ ok: true, route: { ok: true }, ipv6: { ok: true }, dns: { ok: true, mode: globalDns ? "global" : "link" }, exit: { ok: true, country: activeCountry } }) : null
    function setCountry(code) {
      var c = Countries.countryByCode(code)
      country = c.code
      countryName = c.name
      countryFlag = c.flag
      return true
    }
    function toggleFavorite(code) {
      if (favoriteCountries.indexOf(code) >= 0)
        favoriteCountries = favoriteCountries.filter(function(value) { return value !== code })
      else if (favoriteCountries.length < 8)
        favoriteCountries = favoriteCountries.concat([code])
      else return false
      return true
    }
    function setProtocol(value) {
      protocol = value
    }
    function setServerType(value) {
      serverType = value
    }
    function setServerSelection(value) {
      serverSelection = value
    }
    function setStreamingService(value) {
      streamingService = value
    }
    function setHideDetails(value) {
      hideDetails = value
    }
    function toggle() {
      if (connecting) { cancelConnect(); return }
      if (busy || statusUnknown)
        return
      lastBackend = "networkmanager"
      connected = !connected
      activeCountry = connected ? country : ""
    }
    function connectTo(code) {
      setCountry(code)
      activeCountry = country
      connected = true
    }
    function refreshServers() {
    }
    function refreshIpInfo(force) {
    }
    function recheck() {
      recheckCalls++
    }
    function installDeps() {
      setupMsg = "Preview: package installation is not executed."
    }
    function openLegacyCleanup() {
      legacyStatus = "Preview: legacy helper removal is not executed."
    }
    function logout() {
      lastError = "Preview: logout is not executed."
    }
    function registerAccount(user, password) {
      setupMsg = "Preview: account credentials are not sent or stored."
    }
  }
}
