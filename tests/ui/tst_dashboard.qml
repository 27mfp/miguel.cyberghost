import QtQuick
import QtTest
import "../.." as Plugin

// v2.0 VpnDashboard + WorldMapHero + LeakVerifierBar + ThroughputSparkline + SettingsRoutingView tests.
TestCase {
  id: testCase
  name: "VpnDashboardV2"
  visible: true
  when: windowShown
  width: 440
  height: 760

  QtObject {
    id: vpn
    property bool setupDone: true
    property string setupCardState: "ready"
    property bool readyNm: true
    property bool readyNetwork: true
    property bool readyRequests: true
    property bool readyCreds: true
    property string nmPermission: "yes"
    property bool connected: false
    property bool connecting: false
    property bool disconnecting: false
    property bool busy: false
    property bool regBusy: false
    property bool statusUnknown: false
    property bool legacyTunnel: false
    property bool tunnelStale: false
    property bool syncingServers: false
    property string syncProgress: ""
    property string accountName: "miguel@omarchy.org"
    property string accountSource: "native"
    property string serverList: "live"
    property string lastError: ""
    property string setupMsg: ""
    property string country: "ES"
    property string countryName: "Spain"
    property string activeCountry: connected ? "ES" : ""
    property string homeCountry: "US"
    property string activeServer: connected ? "madrid-s402-i14" : ""
    property int activeServerLoad: connected ? 24 : -1
    property int uptimeSec: connected ? 8040 : 0
    property bool nospyOnly: false
    property bool hideDetails: false
    property bool reduceMotionSetting: true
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
    property color resolvedAccent: "#7aa2f7"
    property string publicIp: connected ? "185.220.101.42" : "198.51.100.42"
    property bool fetchingIp: false
    property string publicCity: connected ? "Madrid" : "New York"
    property string publicCountry: connected ? "ES" : "US"
    property string publicOrg: connected ? "M247 Europe SRL" : "Verizon Business"
    property real rxRate: connected ? 5054136 : -1
    property real txRate: connected ? 188416 : -1
    property real rxBytes: connected ? 8804682956 : -1
    property real txBytes: connected ? 296122777 : -1
    property var rxHistory: connected ? [1200000, 3400000, 5054136] : []
    property var txHistory: connected ? [90000, 180000, 188416] : []
    property var favoriteCountries: ["ES", "PT", "NL", "CH", "RO"]
    property var countryRtts: ({ "ES": { rtt_ms: 18 }, "PT": { rtt_ms: 12 } })
    property var integrityAudit: connected ? ({
      ok: true,
      route: { ok: true },
      ipv6: { ok: true },
      dns: { ok: true },
      exit: { ok: true, country: "ES" }
    }) : null

    property int toggleCalls: 0
    property int hopCalls: 0
    property int auditCalls: 0
    property string lastConnectCountry: ""

    function setCountry(c) { country = c }
    function toggleFavorite(c) {}
    function setHideDetails(v) { hideDetails = v }
    function setReduceMotion(v) { reduceMotionSetting = v }
    function setBarStyle(v) { barStyle = v }
    function setAccentMode(v) { accentMode = v }
    function setDropGuardEnabled(v) { dropGuardEnabled = v }
    function setSplitLan(v) { splitLan = v }
    function setSplitTailscale(v) { splitTailscale = v }
    function setSplitDocker(v) { splitDocker = v }
    function setDnsPreset(v) { dnsPreset = v }
    function setPersistConnection(v) { persistConnection = v }
    function setAutoConnectUntrustedWifi(v) { autoConnectUntrustedWifi = v }
    function applyProfile(id, now) { activeProfile = id }
    function connectTo(c) { lastConnectCountry = c }
    function disconnect() {}
    function toggle() { toggleCalls++ }
    function hopIp() { hopCalls++ }
    function runIntegrityAudit(f) { auditCalls++ }
    function recheck() {}
    function logout() {}
    function registerAccount(u, p) {}
  }

  Component {
    id: factory
    Plugin.VpnDashboard {
      width: 420
      service: vpn
      reduceMotion: true
    }
  }

  function init() {
    vpn.connected = false
    vpn.hideDetails = false
    vpn.toggleCalls = 0
    vpn.hopCalls = 0
    vpn.auditCalls = 0
    vpn.lastConnectCountry = ""
  }

  function test_disconnectedShowsPublicIpAndCollapsesSparkline() {
    var dash = createTemporaryObject(factory, this)
    verify(dash !== null)
    compare(findChild(dash, "summaryCompactIp").text, "198.51.100.42")
    verify(!findChild(dash, "vpnHopButton").visible)
    // Main screen fits compactly with zero vertical scroll
    verify(dash.implicitHeight < 460)
  }

  function test_connectedShowsSparklineAuditAndPrivacyMask() {
    vpn.connected = true
    var dash = createTemporaryObject(factory, this)
    verify(dash !== null)
    compare(findChild(dash, "summaryCompactIp").text, "185.220.101.42")
    verify(findChild(dash, "vpnHopButton").visible)
    verify(findChild(dash, "sparkRxRate").visible)
    verify(dash.implicitHeight <= 520)

    vpn.hideDetails = true
    compare(findChild(dash, "summaryCompactIp").text, "Hidden")
  }

  function test_settingsSubViewNavigation() {
    var dash = createTemporaryObject(factory, this)
    dash.goTo("settings")
    compare(dash.activeSection, "settings")
    tryVerify(function() { return findChild(dash, "vpnBack") !== null })
    verify(dash.goBack())
    compare(dash.activeSection, "")
    verify(!dash.goBack())
  }
}
