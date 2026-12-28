import QtQuick
import QtTest
import "../.." as Plugin

// Tests the v2.0 singleton Service.qml NDJSON daemon orchestration without
// launching any real subprocess or NetworkManager profile.
TestCase {
  name: "ServiceDaemonOrchestration"

  Component {
    id: factory
    Plugin.Service {}
  }

  function findDaemonProc(svc) {
    for (var i = 0; i < svc.children.length; i++) {
      var child = svc.children[i]
      if (child && Array.isArray(child.writtenLines)) {
        return child
      }
    }
    return null
  }

  function parsedWrites(proc) {
    var out = []
    for (var i = 0; i < proc.writtenLines.length; i++) {
      out.push(JSON.parse(proc.writtenLines[i]))
    }
    return out
  }

  function test_daemonEventsUpdateStateAndRingBuffer() {
    var svc = createTemporaryObject(factory, this)
    verify(svc !== null)
    var proc = findDaemonProc(svc)
    verify(proc !== null)

    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "onboarding",
      onboarding: { nm: true, nm_permission: "yes", credentials: true, account: "miguel@omarchy.org", account_source: "native", server_list: "live" }
    }))
    verify(svc.setupDone)
    compare(svc.setupCardState, "ready")
    compare(svc.accountName, "miguel@omarchy.org")

    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "status",
      connected: true,
      backend: "networkmanager",
      active_country: "ES",
      active_server: "madrid-s402-i14",
      uptime_sec: 120
    }))
    verify(svc.connected)
    compare(svc.activeCountry, "ES")
    compare(svc.activeServer, "madrid-s402-i14")

    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "telemetry",
      rx_bytes: 1000000,
      tx_bytes: 200000,
      rx_rate: 512000,
      tx_rate: 64000,
      uptime_sec: 121
    }))
    compare(svc.rxHistory.length, 1)
    compare(svc.rxHistory[0], 512000)
    compare(svc.txHistory[0], 64000)
  }

  function test_unexpectedDropTriggersDropGuardOverlay() {
    var svc = createTemporaryObject(factory, this)
    svc.dropGuardEnabled = true
    svc._handleDaemonLine(JSON.stringify({ type: "event", event: "status", connected: true, active_country: "ES" }))
    verify(!svc.dropGuardVisible)

    svc._handleDaemonLine(JSON.stringify({ type: "event", event: "status", connected: false, unexpected_drop: true }))
    verify(!svc.connected)
    verify(svc.dropGuardVisible)
    svc.dismissDropGuard()
    verify(!svc.dropGuardVisible)
  }

  function test_panelOpenAndConnectEmitStructuredNdjson() {
    var svc = createTemporaryObject(factory, this)
    var proc = findDaemonProc(svc)
    svc.readyNm = true
    svc.nmPermission = "yes"
    svc.readyCreds = true
    svc.setupDone = true

    svc.setPanelOpen(true)
    var writes = parsedWrites(proc)
    verify(writes.some(function(m) { return m.op === "set_ui_state" && m.panelOpen === true }))
    verify(writes.some(function(m) { return m.op === "probe_favorites" }))

    svc.splitLan = true
    svc.splitTailscale = true
    svc.dnsPreset = "quad9"
    svc.connectTo("ES")
    writes = parsedWrites(proc)
    var conn = writes.filter(function(m) { return m.op === "connect" })[0]
    verify(conn !== undefined)
    compare(conn.country, "ES")
    compare(conn.splitLan, true)
    compare(conn.splitTailscale, true)
    compare(conn.dnsPreset, "quad9")

    // Complete connect response and verify Quick-Hop sends rotate: true
    svc._handleDaemonLine(JSON.stringify({ type: "response", id: conn.id, ok: true, country: "ES", server: "madrid-s402-i14" }))
    svc.connected = true
    svc.hopIp()
    writes = parsedWrites(proc)
    var hop = writes.filter(function(m) { return m.op === "connect" && m.rotate === true })[0]
    verify(hop !== undefined)
  }

  function test_switchRequiresConsentAndCanBeCancelled() {
    var svc = createTemporaryObject(factory, this)
    var proc = findDaemonProc(svc)
    svc.setupDone = true
    svc.connected = true
    svc.activeCountry = "GB"
    svc.connectTo("NL")
    const request = parsedWrites(proc).pop()
    compare(request.op, "connect")
    svc.toggle()
    const cancel = parsedWrites(proc).pop()
    compare(cancel.op, "cancel_connect")
    compare(cancel.request, request.id)
    svc._handleDaemonLine(JSON.stringify({type: "response", id: request.id, ok: false, code: "cancelled"}))
    verify(!svc.busy && svc.connected && !svc.pendingSwitch)
    compare(svc.activeCountry, "GB")
    svc.connectTo("NL")
    const retry = parsedWrites(proc).pop()
    svc._handleDaemonLine(JSON.stringify({type: "response", id: retry.id, ok: false, code: "switch_confirmation"}))
    compare(svc.pendingSwitch.country, "NL")
    compare(parsedWrites(proc).pop().id, retry.id)
    svc.confirmSwitch()
    const confirmed = parsedWrites(proc).pop()
    compare(confirmed.op, "retry_switch")
    compare(confirmed.request, retry.id)
    verify(!svc.pendingSwitch && svc.busy)
    svc.integrityAudit = {ok: true}
    svc._handleDaemonLine(JSON.stringify({type: "event", event: "committing", request: confirmed.id}))
    compare(svc.integrityAudit, null)
    svc.cancelConnect()
    compare(parsedWrites(proc).pop().id, confirmed.id)
    svc._handleDaemonLine(JSON.stringify({type: "response", id: confirmed.id, ok: false, statusUnknown: true}))
    verify(svc.statusUnknown && !svc.pendingSwitch && !svc.busy && !svc.committing)
    svc.connectTo("PT")
    svc.hopIp()
    compare(parsedWrites(proc).pop().id, confirmed.id)
  }

  function test_lateOfferAfterCancellationIsIgnored() {
    const svc = createTemporaryObject(factory, this)
    svc.setupDone = true
    svc.connected = true
    svc.connectTo("NL")
    const id = svc._connectId
    svc.cancelConnect()
    svc._handleDaemonLine(JSON.stringify({type: "response", id: id, ok: false, code: "switch_confirmation"}))
    verify(!svc.pendingSwitch && !svc.busy && !svc.cancelling)
  }

  function test_savedMullvadPresetFallsBackToCyberGhost() {
    var svc = createTemporaryObject(factory, this)
    svc.applySettings({ dnsPreset: "quad9" })
    compare(svc.dnsPreset, "quad9")
    svc.applySettings({ dnsPreset: "mullvad" })
    compare(svc.dnsPreset, "cyberghost")
  }

  function test_namedProfilesConfigureRoutingAndDns() {
    var svc = createTemporaryObject(factory, this)
    svc.applyProfile("cafe-strict", false)
    compare(svc.activeProfile, "cafe-strict")
    compare(svc.splitLan, false)
    compare(svc.splitTailscale, false)
    compare(svc.dnsPreset, "quad9")
    compare(svc.dropGuardEnabled, true)

    svc.applyProfile("dev-tailscale", false)
    compare(svc.activeProfile, "dev-tailscale")
    compare(svc.splitLan, true)
    compare(svc.splitTailscale, true)
    compare(svc.splitDocker, true)
    compare(svc.dnsPreset, "cyberghost")
  }

  function test_auditStaysLocalOffTunnelIpRequiresConsentAndStaleEventsAreDiscarded() {
    var svc = createTemporaryObject(factory, this)
    var proc = findDaemonProc(svc)

    // 1. runIntegrityAudit(true) still forces fetchIp: false (local-only audit)
    svc.runIntegrityAudit(true)
    var writes = parsedWrites(proc)
    var auditReq = writes.filter(function(m) { return m.op === "integrity_audit" })[0]
    verify(auditReq !== undefined)
    compare(auditReq.fetchIp, false)

    // 2. Disconnected refreshIpInfo without explicit consent sends nothing
    svc.connected = false
    svc.refreshIpInfo(true)
    writes = parsedWrites(proc)
    compare(writes.filter(function(m) { return m.op === "ip_info" }).length, 0)

    // 3. Disconnected refreshIpInfo WITH explicit consent sends allowOffTunnel: true
    svc.refreshIpInfo(true, true)
    writes = parsedWrites(proc)
    var ipReqs = writes.filter(function(m) { return m.op === "ip_info" })
    compare(ipReqs.length, 1)
    compare(ipReqs[0].allowOffTunnel, true)

    // 4. Stale ip_info from a previous session generation is discarded after disconnect
    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "status",
      connected: true,
      active_country: "ES",
      generation: 3
    }))
    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "ip_info",
      ip: "185.220.101.42",
      country: "ES",
      generation: 3
    }))
    compare(svc.publicIp, "185.220.101.42")

    // Tunnel drops at generation 4 -> UI clears IP immediately
    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "status",
      connected: false,
      unexpected_drop: true,
      generation: 4
    }))
    compare(svc.publicIp, "")

    // Delayed ip_info from generation 3 arrives after drop -> must be ignored!
    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "ip_info",
      ip: "185.220.101.42",
      country: "ES",
      generation: 3
    }))
    compare(svc.publicIp, "")

    // 5. Connected ip_info rejected with off_tunnel_consent_required surfaces ipConsentRequired
    svc._handleDaemonLine(JSON.stringify({
      type: "event",
      event: "status",
      connected: true,
      active_country: "ES",
      generation: 5
    }))
    svc.refreshIpInfo(true, false)
    writes = parsedWrites(proc)
    var connIpReq = writes.filter(function(m) { return m.op === "ip_info" && m.allowOffTunnel === false })[0]
    verify(connIpReq !== undefined)
    verify(svc.fetchingIp)
    svc._handleDaemonLine(JSON.stringify({
      type: "response",
      id: connIpReq.id,
      ok: false,
      code: "off_tunnel_consent_required",
      error: "VPN route check is not passing"
    }))
    verify(!svc.fetchingIp)
    verify(svc.ipConsentRequired)
  }

  function test_onlyConfirmedRevocationPromptsRelink() {
    var svc = createTemporaryObject(factory, this)
    var proc = findDaemonProc(svc)
    function reply(fields) {
      var writes = parsedWrites(proc)
      fields.id = writes[writes.length - 1].id
      fields.type = "response"
      fields.ok = true
      svc._handleDaemonLine(JSON.stringify(fields))
    }
    svc.refreshServers()
    reply({ inventory: { relink_required: true } })
    verify(!svc.sessionRevoked)
    svc.refreshServers()
    reply({ inventory: { relink_required: true, session_revoked: true } })
    verify(svc.sessionRevoked)
    svc.refreshServers()
    var delayedId = parsedWrites(proc).pop().id
    svc.registerAccount("test", "dummy")
    reply({ onboarding: { credentials: true, server_list: "live" } })
    verify(!svc.sessionRevoked)
    svc._handleDaemonLine(JSON.stringify({ type: "response", id: delayedId, ok: true,
      inventory: { session_revoked: true } }))
    verify(!svc.sessionRevoked)
  }

  function test_restoringFavouritesWaitsForPanelOpen() {
    var svc = createTemporaryObject(factory, this)
    var proc = findDaemonProc(svc)
    verify(proc !== null && proc.running)
    svc.settings = { favoriteCountries: ["GB"] }
    svc.settings = { favoriteCountries: ["GB"], hideDetails: true }
    compare(svc.favoriteCountries.length, 1)
    compare(svc.favoriteCountries[0], "GB")
    verify(!parsedWrites(proc).some(function(m) { return m.op === "probe_favorites" }))

    svc.setPanelOpen(true)
    var probes = parsedWrites(proc).filter(function(m) { return m.op === "probe_favorites" })
    compare(probes.length, 1)
    compare(probes[0].countries[0], "GB")
  }

  function test_favouriteCountriesRoundTrip() {
    var svc = createTemporaryObject(factory, this)
    verify(svc !== null)

    var changed = []
    svc.settingChanged.connect(function(key, value) {
      changed.push([key, value])
    })

    // The shipped defaults are in place before any star is touched.
    compare(svc.favoriteCountries.length, 5)
    compare(svc.favoriteCountries.indexOf("ES") >= 0, true)
    compare(svc.favoriteCountries.indexOf("RO") >= 0, true)

    // Starring persists through settings.
    verify(svc.toggleFavorite("GB"))
    compare(svc.favoriteCountries.indexOf("GB") >= 0, true)
    var last = changed[changed.length - 1]
    compare(last[0], "favoriteCountries")
    compare(last[1].indexOf("GB") >= 0, true)

    // Removing every star persists an explicitly empty list.
    for (var i = 0; i < ["ES", "PT", "NL", "CH", "RO", "GB"].length; i++) {
      svc.toggleFavorite(["ES", "PT", "NL", "CH", "RO", "GB"][i])
    }
    compare(svc.favoriteCountries.length, 0)
    last = changed[changed.length - 1]
    compare(last[0], "favoriteCountries")
    compare(last[1].length, 0)

    // Restart simulation: an explicitly saved empty list stays empty.
    var restarted = createTemporaryObject(factory, this)
    restarted.settings = { favoriteCountries: last[1] }
    compare(restarted.favoriteCountries.length, 0)

    // A missing setting keeps the shipped defaults.
    svc.applySettings({})
    compare(svc.favoriteCountries.length, 5)
    compare(svc.favoriteCountries.indexOf("ES") >= 0, true)
  }
}
