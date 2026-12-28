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
    property bool cancelling: false
    property bool committing: false
    property var pendingSwitch: null
    function confirmSwitch() { lastConnectCountry = pendingSwitch.country; pendingSwitch = null }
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
    property bool sessionRevoked: false
    property bool endpointUnavailable: false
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
    property string publicIp: connected ? "185.220.101.42" : ""
    property bool fetchingIp: false
    property bool ipConsentRequired: false
    property string publicCity: connected ? "Madrid" : ""
    property string publicCountry: connected ? "ES" : ""
    property string publicOrg: connected ? "M247 Europe SRL" : ""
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
      exit: { ok: true, checked: true, country: "ES", ip: "185.220.101.42" }
    }) : null

    property int toggleCalls: 0
    property int hopCalls: 0
    property int auditCalls: 0
    property int ipInfoCalls: 0
    property bool lastIpAllowOffTunnel: false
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
    function refreshIpInfo(force, allowOffTunnel) {
      ipInfoCalls++
      lastIpAllowOffTunnel = !!allowOffTunnel
    }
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
    vpn.sessionRevoked = false
    vpn.statusUnknown = false
    vpn.connecting = false
    vpn.busy = false
    vpn.committing = false
    vpn.connected = false
    vpn.hideDetails = false
    vpn.ipConsentRequired = false
    vpn.publicIp = Qt.binding(function() { return vpn.connected ? "185.220.101.42" : "" })
    vpn.integrityAudit = Qt.binding(function() {
      return vpn.connected ? ({
        ok: true,
        route: { ok: true },
        ipv6: { ok: true },
        dns: { ok: true },
        exit: { ok: true, checked: true, country: "ES", ip: "185.220.101.42" }
      }) : null
    })
    vpn.toggleCalls = 0
    vpn.hopCalls = 0
    vpn.auditCalls = 0
    vpn.ipInfoCalls = 0
    vpn.lastIpAllowOffTunnel = false
    vpn.lastConnectCountry = ""
  }

  function test_disconnectedRequiresExplicitOffTunnelConfirmationAndCollapsesSparkline() {
    var dash = createTemporaryObject(factory, this)
    verify(dash !== null)
    compare(findChild(dash, "summaryCompactIp").text, "Off-tunnel")
    verify(findChild(dash, "checkOffTunnelIpBtn").visible)
    verify(!findChild(dash, "confirmOffTunnelIpBtn").visible)
    verify(!findChild(dash, "vpnHopButton").visible)
    // Main screen fits compactly with zero vertical scroll
    verify(dash.implicitHeight < 460)
    waitForRendering(dash)

    // Step 1: clicking Check opens inline confirmation without querying the daemon
    mouseClick(findChild(dash, "checkOffTunnelIpBtn"))
    compare(vpn.ipInfoCalls, 0)
    compare(findChild(dash, "summaryCompactIp").text, "Check off-VPN?")
    verify(findChild(dash, "confirmOffTunnelIpBtn").visible)
    verify(findChild(dash, "cancelOffTunnelIpBtn").visible)
    verify(dash.implicitHeight < 460)
    waitForRendering(dash)

    // Cancelling resets without querying
    mouseClick(findChild(dash, "cancelOffTunnelIpBtn"))
    compare(vpn.ipInfoCalls, 0)
    compare(findChild(dash, "summaryCompactIp").text, "Off-tunnel")
    waitForRendering(dash)

    // Step 2: Confirm triggers explicit off-tunnel ip_info lookup
    mouseClick(findChild(dash, "checkOffTunnelIpBtn"))
    waitForRendering(dash)
    mouseClick(findChild(dash, "confirmOffTunnelIpBtn"))
    compare(vpn.ipInfoCalls, 1)
    compare(vpn.lastIpAllowOffTunnel, true)
  }

  function test_countryPickerKeepsFollowingTheDestinationAfterASelection() {
    const dash = createTemporaryObject(factory, this)
    const picker = findChild(dash, "dashboardCountryPicker")
    picker.select("NL")
    compare(vpn.country, "NL")
    vpn.setCountry("PT") // a favourite, the palette or IPC
    compare(picker.value, "PT")
    vpn.setCountry("ES")
    compare(picker.value, "ES")
  }

  function test_globalDnsDoesNotClaimExclusiveRoutingDomain() {
    vpn.connected = true
    var dash = createTemporaryObject(factory, this, {width: 320})
    const dns = findChild(dash, "auditPillDns")
    compare(dns.label, "DNS ~.")
    vpn.integrityAudit = {dns: {ok: true, mode: "global"}}
    compare(dns.label, "DNS global")
    dash.goTo("settings")
    verify(findChild(dash, "globalDnsNotice").visible)
    dash.goBack()
    verify(dns.verified)
    vpn.integrityAudit = {dns: {ok: false, mode: "unknown"}}
    verify(!dns.verified && dns.failed)
  }

  function test_connectedShowsSparklineAuditNeutralExitAndPrivacyMask() {
    vpn.connected = true
    var dash = createTemporaryObject(factory, this)
    verify(dash !== null)
    compare(findChild(dash, "summaryCompactIp").text, "185.220.101.42")
    verify(findChild(dash, "vpnHopButton").visible)
    verify(findChild(dash, "sparkRxRate").visible)
    verify(dash.implicitHeight <= 520)

    // Verified Exit pill
    var exitPill = findChild(dash, "auditPillExit")
    verify(exitPill !== null)
    compare(exitPill.label, "Exit ES")
    compare(exitPill.verified, true)
    compare(exitPill.failed, false)

    // Unchecked Exit pill (e.g. empty cache or ipify without country) stays neutral, not failed
    vpn.integrityAudit = {
      ok: true,
      route: { ok: true },
      ipv6: { ok: true },
      dns: { ok: true },
      exit: { ok: false, checked: false, country: "", ip: "185.220.101.42" }
    }
    compare(exitPill.label, "Exit --")
    compare(exitPill.verified, false)
    compare(exitPill.failed, false)

    // Checked Exit country mismatch shows failure
    vpn.integrityAudit = {
      ok: false,
      route: { ok: true },
      ipv6: { ok: true },
      dns: { ok: true },
      exit: { ok: false, checked: true, country: "PT", ip: "185.220.101.42" }
    }
    compare(exitPill.label, "Exit PT")
    compare(exitPill.verified, false)
    compare(exitPill.failed, true)

    vpn.hideDetails = true
    compare(findChild(dash, "summaryCompactIp").text, "Hidden")
  }

  function test_connectedFailingRouteRequiresOffTunnelConfirmation() {
    vpn.connected = true
    vpn.publicIp = ""
    vpn.integrityAudit = {
      ok: false,
      route: { ok: false, dev: "wlan0" },
      ipv6: { ok: true, dev: "blocked" },
      dns: { ok: true, server: "194.187.251.67" },
      exit: { ok: false, checked: false, country: "", ip: "" }
    }
    var dash = createTemporaryObject(factory, this)
    verify(dash !== null)
    compare(findChild(dash, "summaryCompactIp").text, "Not checked")
    verify(findChild(dash, "checkOffTunnelIpBtn").visible)
    waitForRendering(dash)

    // Failing route check requires explicit off-tunnel confirmation before calling daemon
    mouseClick(findChild(dash, "checkOffTunnelIpBtn"))
    compare(vpn.ipInfoCalls, 0)
    compare(findChild(dash, "summaryCompactIp").text, "Check off-VPN?")
    verify(findChild(dash, "confirmOffTunnelIpBtn").visible)
    waitForRendering(dash)

    mouseClick(findChild(dash, "confirmOffTunnelIpBtn"))
    compare(vpn.ipInfoCalls, 1)
    compare(vpn.lastIpAllowOffTunnel, true)
  }

  function test_connectedConsentRequiredResponseOpensConfirmation() {
    vpn.connected = true
    vpn.publicIp = ""
    vpn.integrityAudit = {
      ok: true,
      route: { ok: true, dev: "cyberghost" },
      ipv6: { ok: true, dev: "cyberghost" },
      dns: { ok: true, server: "194.187.251.67" },
      exit: { ok: false, checked: false, country: "", ip: "" }
    }
    var dash = createTemporaryObject(factory, this)
    verify(dash !== null)
    waitForRendering(dash)

    // Passing route sends bound lookup first (allowOffTunnel = false)
    mouseClick(findChild(dash, "checkOffTunnelIpBtn"))
    compare(vpn.ipInfoCalls, 1)
    compare(vpn.lastIpAllowOffTunnel, false)

    // If daemon reports route/interface binding could not be enforced, inline prompt appears
    vpn.ipConsentRequired = true
    compare(findChild(dash, "summaryCompactIp").text, "Check off-VPN?")
    verify(findChild(dash, "confirmOffTunnelIpBtn").visible)
  }

  function test_switchNeedsExplicitConfirmation() {
    vpn.connected = true
    vpn.pendingSwitch = {country: "PT", request: 12}
    var dash = createTemporaryObject(factory, this)
    verify(findChild(dash, "switchNotice").visible)
    verify(findChild(dash, "keepVpn").activeFocusOnTab)
    verify(findChild(dash, "retrySwitch").activeFocusOnTab)
    findChild(dash, "keepVpn").clicked()
    verify(!findChild(dash, "switchNotice").visible)
    compare(vpn.lastConnectCountry, "")
    vpn.pendingSwitch = {country: "NL", request: 13, rejected: true}
    const warning = findChild(dash, "switchWarning").text
    verify(warning.indexOf("refused") >= 0 && warning.indexOf("outside the VPN") >= 0)
    findChild(dash, "retrySwitch").clicked()
    compare(vpn.lastConnectCountry, "NL")
  }

  function test_compactHeaderAndUncertainStatus() {
    vpn.connected = true
    const dash = createTemporaryObject(factory, this, {width: 288})
    const status = findChild(dash, "vpnHeaderStatus")
    const actions = findChild(dash, "vpnHeaderActions")
    tryVerify(function() { return status.mapToItem(actions, status.width, 0).x <= 0 })
    vpn.hideDetails = true
    verify(findChild(dash, "mapStatusText").text.indexOf("#") === -1)
    vpn.statusUnknown = true
    compare(dash.headerPillText, "Status unknown")
    compare(findChild(dash, "mapStatusText").text, "Status unknown")
    verify(!findChild(dash, "auditPillDns").verified)
  }

  function test_switchShowsDestinationInsteadOfCurrentExit() {
    vpn.connected = true
    vpn.connecting = true
    vpn.country = "DE"
    const dash = createTemporaryObject(factory, this)
    compare(findChild(dash, "mapStatusText").text, "Connecting to Germany…")
    vpn.country = "ES"
  }

  function test_cancelIsKeyboardAccessibleDuringPreparation() {
    vpn.connecting = true
    const dash = createTemporaryObject(factory, this)
    const cancel = findChild(dash, "cancelConnection")
    verify(cancel.visible && cancel.activeFocusOnTab)
    vpn.committing = true
    verify(!cancel.visible)
  }

  function test_startingAConnectionDoesNotMoveThePanel() {
    const dash = createTemporaryObject(factory, this)
    waitForRendering(dash)
    const before = dash.implicitHeight
    vpn.connecting = true
    verify(findChild(dash, "cancelConnection").visible)
    waitForRendering(dash)
    compare(dash.implicitHeight, before)
  }

  function test_hoveringExplainsTheControls() {
    const dash = createTemporaryObject(factory, this)
    const action = findChild(dash, "vpnPrimaryAction")
    waitForRendering(dash)
    // Qt 6.4 needs a second move before it reports hover.
    mouseMove(action, 4, 4)
    mouseMove(action, 5, 5)
    const tip = findChild(dash, "vpnPrimaryActionTip")
    tryVerify(function() { return tip.visible })
    compare(tip.text, "Connect (t)")
    compare(dash.headerPillText, "Not protected")
  }

  function test_destinationsLookUnavailableWhileBusy() {
    const dash = createTemporaryObject(factory, this)
    const chip = findChild(dash, "quickChipPT")
    compare(chip.opacity, 1)
    vpn.busy = true
    verify(chip.opacity < 1)
    verify(!findChild(dash, "worldMap").interactive)
  }

  function test_revokedSessionOpensRelinkAndClearsAfterRecovery() {
    var dash = createTemporaryObject(factory, this)
    var banner = findChild(dash, "statusBanner")
    vpn.lastError = "No reachable servers"
    vpn.endpointUnavailable = true
    verify(!banner.offerRelink)
    vpn.sessionRevoked = true
    verify(banner.visible && banner.message.indexOf("2101") >= 0)
    findChild(banner, "statusRecheck").clicked()
    compare(dash.activeSection, "relink")
    var recovery = findChild(dash, "sessionRecovery")
    verify(findChild(recovery, "accountUsername").visible)
    var cancel = findChild(recovery, "accountRelinkCancel")
    verify(cancel.visible)
    cancel.clicked()
    compare(dash.activeSection, "")
    verify(banner.visible)
    findChild(banner, "statusRecheck").clicked()
    vpn.endpointUnavailable = false
    vpn.lastError = "Disconnect failed"
    vpn.sessionRevoked = false
    compare(banner.message, "Disconnect failed")
    vpn.lastError = ""
    compare(dash.activeSection, "")
    verify(!banner.visible)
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
