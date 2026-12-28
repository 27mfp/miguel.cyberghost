pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import "Countries.js" as Countries
import "ServiceUtils.js" as Logic

// True Omarchy 4.5 singleton service for miguel.cyberghost v2.0.
// Owns the persistent 100% stdlib NDJSON daemon (cyberghost_daemon.py),
// 60-sample RX/TX ring buffer, Named Profiles, DropGuardOverlay, CommandPalette,
// and the single IpcHandler. Zero polling subprocesses!
Item {
  id: root
  visible: false
  width: 0
  height: 0

  // Injected by Omarchy 4.5 shell for kind="service" plugins
  property string omarchyPath: ""
  property var shell: null
  property var manifest: null
  property var barWidgetRegistry: null
  property var pluginRegistry: null

  // Optional settings mirror injected from BarWidget / shell.json
  property var settings: ({})
  signal settingChanged(string key, var value)

  // Plugin paths
  readonly property string pluginDir: {
    var raw = Qt.resolvedUrl(".").toString()
    return raw.indexOf("file://") === 0 ? decodeURIComponent(raw.slice(7)).replace(/\/$/, "") : raw
  }
  readonly property string daemonPath: pluginDir + "/cyberghost_daemon.py"

  // Connection & Daemon state
  property bool daemonReady: false
  property bool statusUnknown: false
  property bool connected: false
  property bool connecting: false
  property bool cancelling: false
  property bool committing: false
  property var pendingSwitch: null
  property int _connectId: -1
  property bool disconnecting: false
  readonly property bool active: connected || connecting
  property bool busy: false
  property bool regBusy: false
  property bool syncingServers: false
  property string syncProgress: ""

  // Setup & account readiness (100% stdlib: readyRequests is always true)
  property bool readyNm: true
  property string nmPermission: "yes"
  readonly property bool readyNetwork: readyNm && nmPermission === "yes"
  readonly property bool readyRequests: true
  property bool readyCreds: false
  property bool setupDone: false
  property string setupCardState: "ready"
  property string accountName: ""
  property string accountSource: "native"
  property bool sessionRevoked: false
  property int _inventoryGeneration: 0
  property string serverList: "live"
  property bool readyCli: false
  property bool cliConfigured: false
  property bool legacyTunnel: false
  property string setupMsg: ""
  property string lastError: ""
  property bool endpointUnavailable: false
  onLastErrorChanged: endpointUnavailable = false
  property string statusProbeError: ""
  property string actionStatus: ""

  // Selected destination & active session metadata
  property string country: "PT"
  property string countryName: "Portugal"
  property string countryFlag: ""
  property string cityFilter: ""
  property bool nospyOnly: false
  property string serverSelection: "fastest"
  property string activeCountry: ""
  readonly property string activeCountryName: activeCountry ? Countries.countryName(activeCountry) : ""
  property string homeCountry: "PT"
  property string activeServer: ""
  property string endpoint: ""
  property string transferText: ""
  property int uptimeSec: 0
  property real rxBytes: -1
  property real txBytes: -1
  property real rxRate: -1
  property real txRate: -1
  property int rxIdleSec: 0
  property bool tunnelStale: false
  property string lastBackend: "networkmanager"
  property string currentSsid: ""
  readonly property bool switchAvailable: connected && activeCountry !== "" && activeCountry !== country

  // 60-sample RX/TX ring buffer (bytes/sec)
  property var rxHistory: []
  property var txHistory: []

  // Public IP & 4-Pill Integrity Audit
  property string publicIp: ""
  property string publicCity: ""
  property string publicCountry: ""
  property string publicOrg: ""
  property bool fetchingIp: false
  property bool ipConsentRequired: false
  property var integrityAudit: null
  property bool auditing: false

  // Cached country inventory + lazy favorite RTT map ({ "ES": { rtt_ms: 18, host: "..." } })
  property var countryInventory: ({})
  property var countryRtts: ({})
  property int activeServerLoad: -1

  // Favorites (≤5 shown in single-row quick pills)
  readonly property var defaultFavoriteCountries: ["ES", "PT", "NL", "CH", "RO"]
  property var favoriteCountries: defaultFavoriteCountries
  property var recentCountries: []

  // Routing, Profiles & Preferences
  // The defaults below are the "fast-local" routing; the label must say so.
  property string activeProfile: "fast-local"
  property bool hideDetails: false
  property bool reduceMotionSetting: false
  property string barStyle: "pill"
  property string accentMode: "theme"
  property bool dropGuardEnabled: true
  property bool splitLan: false
  property bool splitTailscale: true
  property bool splitDocker: false
  property string customCidrs: ""
  property string dnsPreset: "cyberghost"
  property string customDns: ""
  property bool persistConnection: false
  property bool autoConnectUntrustedWifi: false
  property string trustedSsids: ""
  property string hyprlandRules: ""

  // Overlays (lazy-loaded!)
  property bool panelOpen: false
  property bool dropGuardVisible: false
  property string dropGuardTitle: ""
  property string dropGuardDetail: ""
  property bool paletteVisible: false

  // Internal request tracking
  property int _nextReqId: 1
  property var _pendingReqs: ({})
  property bool _autoConnectTriggeredForSsid: false
  property int _sessionGen: 0

  // Theme-adaptive accent: respects Omarchy theme accent or light-theme-safe CyberGhost Gold (#B47B00 on light)
  readonly property bool isLightTheme: {
    var bg = Commons.Color.popups.background
    var lum = 0.2126 * bg.r + 0.7152 * bg.g + 0.0722 * bg.b
    return lum > 0.5
  }
  readonly property color resolvedAccent: {
    if (accentMode === "brand") {
      return isLightTheme ? "#B47B00" : "#F5C400"
    }
    return Commons.Color.accent
  }

  function applySettings(s) {
    if (!s) return
    if (s.defaultCountry && !activeCountry) setCountry(s.defaultCountry)
    if (s.hideDetails !== undefined) hideDetails = !!s.hideDetails
    if (s.reduceMotion !== undefined) reduceMotionSetting = !!s.reduceMotion
    if (s.barStyle) barStyle = String(s.barStyle)
    if (s.accentMode) accentMode = String(s.accentMode)
    if (s.dropGuardEnabled !== undefined) dropGuardEnabled = !!s.dropGuardEnabled
    if (s.splitLan !== undefined) splitLan = !!s.splitLan
    if (s.splitTailscale !== undefined) splitTailscale = !!s.splitTailscale
    if (s.splitDocker !== undefined) splitDocker = !!s.splitDocker
    // Mullvad closed its public DNS in November 2026; a saved choice would leave the tunnel without DNS.
    if (s.dnsPreset) dnsPreset = s.dnsPreset === "mullvad" ? "cyberghost" : String(s.dnsPreset)
    if (s.activeProfile) activeProfile = String(s.activeProfile)
    if (s.persistConnection !== undefined) persistConnection = !!s.persistConnection
    if (s.autoConnectUntrustedWifi !== undefined) autoConnectUntrustedWifi = !!s.autoConnectUntrustedWifi
    if (s.trustedSsids !== undefined) trustedSsids = String(s.trustedSsids)
    if (s.hyprlandRules !== undefined) hyprlandRules = String(s.hyprlandRules)
    // An explicitly saved empty list is honoured; a missing setting puts the
    // shipped defaults back, because a restart would start from them.
    if (Array.isArray(s.favoriteCountries)) {
      favoriteCountries = s.favoriteCountries
    } else {
      favoriteCountries = defaultFavoriteCountries
    }
  }
  // Every save comes back through here. Only what changed is applied, so saving one
  // option cannot undo another choice, such as the destination.
  property var _appliedSettings: ({})
  onSettingsChanged: {
    const next = settings || {}
    const same = key => JSON.stringify(next[key]) === JSON.stringify(_appliedSettings[key])
    const changed = {}
    for (const key in next) if (!same(key)) changed[key] = next[key]
    if (same("favoriteCountries")) changed.favoriteCountries = favoriteCountries
    _appliedSettings = next
    applySettings(changed)
  }

  function _sendDaemon(op, params, callback) {
    if (!daemonProc.running) return -1
    const reqId = _nextReqId++
    const payload = { id: reqId, op: op }
    if (params) {
      for (const k in params) payload[k] = params[k]
    }
    if (callback) {
      const map = _pendingReqs
      map[reqId] = callback
      _pendingReqs = map
    }
    daemonProc.write(JSON.stringify(payload) + "\n")
    return reqId
  }

  function setPanelOpen(open) {
    var next = !!open
    if (panelOpen === next) return
    panelOpen = next
    if (!next) pendingSwitch = null
    _sendDaemon("set_ui_state", { panelOpen: next })
    if (next) {
      probeFavorites()
      refreshServers()
    }
  }

  function setCountry(code) {
    var c = Countries.countryByCode(code)
    pendingSwitch = null
    country = c.code
    countryName = c.name
    countryFlag = c.flag
    cityFilter = ""
    serverSelection = "fastest"
    return true
  }

  function setCityFilter(city) {
    cityFilter = String(city || "")
  }

  function setNospyOnly(value) {
    nospyOnly = !!value
  }

  function toggleFavorite(code) {
    var norm = Countries.normalizeCountryCode(code)
    var idx = favoriteCountries.indexOf(norm)
    if (idx >= 0) {
      favoriteCountries = favoriteCountries.filter(function(item) { return item !== norm })
      settingChanged("favoriteCountries", favoriteCountries)
      return true
    }
    if (favoriteCountries.length >= 6) return false
    favoriteCountries = favoriteCountries.concat([norm])
    settingChanged("favoriteCountries", favoriteCountries)
    probeFavorites()
    return true
  }

  function setHideDetails(v) { hideDetails = !!v; settingChanged("hideDetails", hideDetails) }
  function setReduceMotion(v) { reduceMotionSetting = !!v; settingChanged("reduceMotion", reduceMotionSetting) }
  function setBarStyle(v) { barStyle = String(v || "pill"); settingChanged("barStyle", barStyle) }
  function setAccentMode(v) { accentMode = String(v || "theme"); settingChanged("accentMode", accentMode) }
  function setDropGuardEnabled(v) { dropGuardEnabled = !!v; settingChanged("dropGuardEnabled", dropGuardEnabled) }
  function setSplitLan(v) { splitLan = !!v; settingChanged("splitLan", splitLan); _setProfile("custom") }
  function setSplitTailscale(v) { splitTailscale = !!v; settingChanged("splitTailscale", splitTailscale); _setProfile("custom") }
  function setSplitDocker(v) { splitDocker = !!v; settingChanged("splitDocker", splitDocker); _setProfile("custom") }
  function setDnsPreset(v) { dnsPreset = String(v || "cyberghost"); settingChanged("dnsPreset", dnsPreset); _setProfile("custom") }
  function setPersistConnection(v) { persistConnection = !!v; settingChanged("persistConnection", persistConnection) }
  function setAutoConnectUntrustedWifi(v) { autoConnectUntrustedWifi = !!v; settingChanged("autoConnectUntrustedWifi", autoConnectUntrustedWifi) }

  function _setProfile(id) { activeProfile = id; settingChanged("activeProfile", id) }

  function applyProfile(profileId, reconnectNow) {
    _setProfile(profileId)
    if (profileId === "dev-tailscale") {
      splitLan = true
      splitTailscale = true
      splitDocker = true
      dnsPreset = "cyberghost"
      nospyOnly = false
      dropGuardEnabled = true
    } else if (profileId === "cafe-strict") {
      splitLan = false
      splitTailscale = false
      splitDocker = false
      dnsPreset = "quad9"
      nospyOnly = false
      dropGuardEnabled = true
    } else if (profileId === "fast-local") {
      splitLan = false
      splitTailscale = true
      splitDocker = false
      dnsPreset = "cyberghost"
      nospyOnly = false
    }
    for (const key of ["splitLan", "splitTailscale", "splitDocker", "dnsPreset", "dropGuardEnabled"]) settingChanged(key, root[key])
    if (reconnectNow || connected) {
      connectTo(country)
    }
  }

  function dismissDropGuard() {
    dropGuardVisible = false
  }

  function togglePalette() {
    paletteVisible = !paletteVisible
  }

  function _pushSample(rx, tx) {
    var r = rx >= 0 ? rx : 0
    var t = tx >= 0 ? tx : 0
    var nextRx = rxHistory.slice(-59)
    nextRx.push(r)
    rxHistory = nextRx
    var nextTx = txHistory.slice(-59)
    nextTx.push(t)
    txHistory = nextTx
  }

  function _applyOnboarding(info) {
    if (!info) return
    readyNm = !!info.nm
    nmPermission = String(info.nm_permission || "")
    readyCreds = !!info.credentials
    if (!readyCreds) {
      _inventoryGeneration++
      sessionRevoked = false
    }
    accountName = String(info.account || "")
    accountSource = String(info.account_source || "native")
    serverList = String(info.server_list || "probe")
    readyCli = !!info.cli
    cliConfigured = !!info.cli_configured
    setupDone = readyNetwork && readyCreds
    setupCardState = setupDone ? "ready" : "first-run"
  }

  function _applyStatus(st) {
    if (!st) return
    statusUnknown = false
    var wasConnected = connected
    if (!st.connected || st.backend === "legacy" || (st.generation !== undefined && st.generation !== _sessionGen)) pendingSwitch = null
    connected = !!st.connected
    legacyTunnel = st.backend === "legacy"
    lastBackend = st.backend || "networkmanager"
    if (st.active_country) activeCountry = st.active_country
    if (st.generation !== undefined) {
      const stGen = Number(st.generation)
      if (!isNaN(stGen) && stGen > _sessionGen) _sessionGen = stGen
    }
    if (!connected) {
      activeCountry = ""
      activeServer = ""
      rxRate = -1
      txRate = -1
      rxHistory = []
      txHistory = []
      uptimeSec = 0
      integrityAudit = null
      if (wasConnected) {
        fetchingIp = false
        ipConsentRequired = false
        publicIp = ""
        publicCity = ""
        publicCountry = ""
        publicOrg = ""
      }
    } else {
      if (!wasConnected) {
        fetchingIp = false
        ipConsentRequired = false
        publicIp = ""
        publicCity = ""
        publicCountry = ""
        publicOrg = ""
      }
      if (st.active_server) activeServer = st.active_server
      if (st.endpoint) endpoint = st.endpoint
      if (st.transfer) transferText = st.transfer
      if (st.uptime_sec !== undefined) uptimeSec = Number(st.uptime_sec) || 0
    }
    if (st.ssid !== undefined) {
      const prevSsid = currentSsid
      currentSsid = String(st.ssid || "")
      if (currentSsid !== prevSsid) {
        _autoConnectTriggeredForSsid = false
        wifiDebounce.restart()
      }
    }
    if (st.unexpected_drop && dropGuardEnabled) {
      dropGuardTitle = "VPN Tunnel Dropped"
      dropGuardDetail = "WireGuard disconnected unexpectedly. Reconnect to protect traffic."
      dropGuardVisible = true
    }
    if (wasConnected && !connected && !st.unexpected_drop) {
      dropGuardVisible = false
    }
  }

  function _handleDaemonLine(line) {
    var msg = null
    try { msg = JSON.parse(line) } catch (e) { return }
    if (!msg) return

    if (msg.type === "event") {
      if (msg.event === "ready") {
        daemonReady = true
        _sendDaemon("set_ui_state", { panelOpen: panelOpen })
      } else if (msg.event === "committing" && msg.request === _connectId) {
        committing = true
        cancelling = false
        integrityAudit = null
      } else if (msg.event === "onboarding") {
        _applyOnboarding(msg.onboarding)
      } else if (msg.event === "status") {
        _applyStatus(msg)
      } else if (msg.event === "telemetry") {
        if (msg.rx_bytes !== undefined) rxBytes = Number(msg.rx_bytes)
        if (msg.tx_bytes !== undefined) txBytes = Number(msg.tx_bytes)
        if (msg.rx_rate !== undefined) rxRate = Number(msg.rx_rate)
        if (msg.tx_rate !== undefined) txRate = Number(msg.tx_rate)
        if (msg.transfer) transferText = String(msg.transfer)
        if (msg.uptime_sec !== undefined) uptimeSec = Number(msg.uptime_sec)
        _pushSample(rxRate, txRate)
      } else if (msg.event === "ip_info") {
        if (msg.generation !== undefined) {
          const ipGen = Number(msg.generation)
          if (!isNaN(ipGen)) {
            if (ipGen < _sessionGen) return
            if (ipGen > _sessionGen) _sessionGen = ipGen
          }
        }
        fetchingIp = false
        ipConsentRequired = false
        publicIp = String(msg.ip || "")
        publicCity = String(msg.city || "")
        publicCountry = String(msg.country || "")
        publicOrg = String(msg.org || "")
        if (!connected && publicCountry) homeCountry = publicCountry
      } else if (msg.event === "integrity_audit") {
        if (msg.generation !== undefined) {
          const auditGen = Number(msg.generation)
          if (!isNaN(auditGen)) {
            if (auditGen < _sessionGen) return
            if (auditGen > _sessionGen) _sessionGen = auditGen
          }
        }
        auditing = false
        integrityAudit = msg
        if (connected && dropGuardEnabled && msg.ok === false) {
          dropGuardTitle = "Leak Integrity Alert"
          dropGuardDetail = "Route, IPv6, or DNS check failed. Inspect the 4-pill audit strip."
          dropGuardVisible = true
        }
      } else if (msg.event === "rtt_update" && msg.rtts) {
        const merged = ({})
        for (const k in countryRtts) merged[k] = countryRtts[k]
        for (const nk in msg.rtts) merged[nk] = msg.rtts[nk]
        countryRtts = merged
      }
      return
    }

    if (msg.type === "response" && msg.id !== undefined) {
      const cb = _pendingReqs[msg.id]
      if (cb) {
        delete _pendingReqs[msg.id]
        cb(msg)
      }
    }
  }

  function connectTo(code, opts) {
    if (!setupDone) {
      lastError = "Complete first-run setup before connecting."
      return
    }
    if (busy || statusUnknown) return
    var targetCode = code ? Countries.normalizeCountryCode(code) : country
    setCountry(targetCode)
    var options = opts || {}
    _startConnect(targetCode, "connect", {
      country: targetCode,
      city: options.city || cityFilter || "",
      server: options.server || (serverSelection !== "fastest" ? serverSelection : ""),
      nospy: options.nospy !== undefined ? !!options.nospy : nospyOnly,
      rotate: !!options.rotate,
      splitLan: splitLan,
      splitTailscale: splitTailscale,
      splitDocker: splitDocker,
      customCidrs: customCidrs,
      dnsPreset: dnsPreset,
      customDns: customDns,
      persist: persistConnection
    })
  }

  function confirmSwitch() {
    const offer = pendingSwitch
    if (!offer || !connected || statusUnknown || legacyTunnel || busy) return
    _startConnect(offer.country, "retry_switch", { request: offer.request })
  }

  function _startConnect(targetCode, op, params) {
    pendingSwitch = null
    busy = true
    connecting = true
    disconnecting = false
    lastError = ""
    dropGuardVisible = false
    _connectId = _sendDaemon(op, params, function(res) {
      if (res.id !== _connectId) return
      const wasCancelling = cancelling
      _connectId = -1
      committing = false
      cancelling = false
      busy = false
      connecting = false
      if (panelOpen && res.code !== "cancelled") refreshServers()
      if (!res.ok) {
        if (res.statusUnknown) statusUnknown = true
        if (res.code === "cancelled") {
          if (op === "retry_switch" && !connected) lastError = "Switch cancelled. The VPN is disconnected."
          return
        }
        const rejected = res.code === "switch_rejected"
        if (wasCancelling && (rejected || res.code === "switch_confirmation")) return
        if ((res.code === "switch_confirmation" || rejected) && connected && !statusUnknown && !legacyTunnel && country === targetCode) {
          pendingSwitch = { request: res.id, country: targetCode, rejected: rejected }
          return
        }
        lastError = res.error || "Connection failed"
        endpointUnavailable = !!res.endpoint_unavailable
      } else {
        activeCountry = res.country || targetCode
        activeServer = String(res.server || "").replace(/\.cg-dialup\.net$/, "")
        lastError = ""
      }
    })
    if (_connectId < 0) _connectLost()
  }

  function _connectLost() {
    delete _pendingReqs[_connectId]
    _connectId = -1
    busy = false
    connecting = false
    cancelling = false
    committing = false
    statusUnknown = true
    lastError = "VPN service unavailable. Recheck the connection."
  }

  function cancelConnect() {
    if (!connecting || committing || cancelling || _connectId < 0) return
    cancelling = true
    const id = _connectId
    if (_sendDaemon("cancel_connect", { request: id }, function(res) {
      if (id === _connectId && !res.ok) cancelling = false
    }) < 0) _connectLost()
  }

  function disconnect() {
    if (connecting) { cancelConnect(); return }
    if (busy) return
    pendingSwitch = null
    busy = true
    disconnecting = true
    connecting = false
    lastError = ""
    dropGuardVisible = false
    _sendDaemon("disconnect", {}, function(res) {
      busy = false
      disconnecting = false
      if (!res.ok) lastError = res.error || "Disconnect failed"
    })
  }

  function toggle() {
    if (connecting) { cancelConnect(); return }
    if (busy || statusUnknown) return
    if (connected) disconnect()
    else connectTo(country)
  }

  function hopIp() {
    if (!connected || busy) return
    connectTo(activeCountry || country, { rotate: true })
  }

  function recheck() {
    _sendDaemon("onboarding_check", {}, function(res) {
      if (res.ok && res.onboarding) _applyOnboarding(res.onboarding)
    })
    _sendDaemon("status", {}, function(res) {
      if (res.ok && res.status) _applyStatus(res.status)
    })
    if (connected) runIntegrityAudit(false)
  }

  function runIntegrityAudit(fetchIp) {
    auditing = true
    // Keep audit strictly local; external IP lookup is reserved for explicit ip_info.
    _sendDaemon("integrity_audit", { expectedCountry: activeCountry || country, fetchIp: false })
  }

  function refreshIpInfo(force, allowOffTunnel) {
    if (fetchingIp && !force) return
    if (!connected && allowOffTunnel !== true) return
    ipConsentRequired = false
    fetchingIp = true
    _sendDaemon("ip_info", { allowOffTunnel: allowOffTunnel === true }, function(res) {
      if (!res || !res.ok) {
        fetchingIp = false
        if (res && res.code === "off_tunnel_consent_required") {
          ipConsentRequired = true
        }
      }
    })
  }

  function refreshServers(forceRefresh) {
    const generation = ++_inventoryGeneration
    _sendDaemon("servers", { country: country, refresh: !!forceRefresh }, function(res) {
      if (generation === _inventoryGeneration && res.ok && res.inventory) {
        sessionRevoked = !!res.inventory.session_revoked
        countryInventory = res.inventory
        if (res.inventory.relink_required) serverList = "probe"
      }
    })
  }

  function probeFavorites() {
    var list = favoriteCountries.slice(0, 6)
    if (list.indexOf(country) < 0) list.push(country)
    if (activeCountry && list.indexOf(activeCountry) < 0) list.push(activeCountry)
    _sendDaemon("probe_favorites", { countries: list.slice(0, 7) })
  }

  function registerAccount(user, pass) {
    if (regBusy || busy) return
    regBusy = true
    busy = true
    setupMsg = "Linking account…"
    _sendDaemon("register", { username: user, password: pass }, function(res) {
      regBusy = false
      busy = false
      if (res.ok) {
        setupMsg = ""
        _inventoryGeneration++
        if (sessionRevoked && endpointUnavailable) lastError = ""
        sessionRevoked = false
        if (res.onboarding) _applyOnboarding(res.onboarding)
      } else {
        setupMsg = res.error || "Could not link CyberGhost account."
      }
    })
  }

  function logout() {
    if (busy) return
    busy = true
    _sendDaemon("logout", {}, function(res) {
      busy = false
      if (res.ok && res.onboarding) _applyOnboarding(res.onboarding)
      else if (!res.ok) lastError = res.error || "Logout failed"
    })
  }

  // Opt-in debounced Untrusted Wi-Fi auto-connect (2s debounce, off by default)
  Timer {
    id: wifiDebounce
    interval: 2000
    onTriggered: {
      if (!root.autoConnectUntrustedWifi || !root.setupDone || root.connected || root.busy) return
      if (!root.currentSsid || root._autoConnectTriggeredForSsid) return
      var trusted = root.trustedSsids.split(",").map(function(s) { return s.trim().toLowerCase() }).filter(function(s) { return s.length > 0 })
      if (trusted.indexOf(root.currentSsid.toLowerCase()) >= 0) return
      root._autoConnectTriggeredForSsid = true
      root.connectTo(root.country)
    }
  }

  // Single persistent 100% stdlib NDJSON daemon (zero polling spawns!)
  Process {
    id: daemonProc
    command: ["/usr/bin/python3", "-I", root.daemonPath]
    stdinEnabled: true
    running: true
    stdout: SplitParser {
      onRead: function(line) { root._handleDaemonLine(line) }
    }
    onExited: function() {
      root.daemonReady = false
      root.pendingSwitch = null
      if (root.connecting) root._connectLost()
      if (!root._shuttingDown) restartTimer.restart()
    }
  }

  property bool _shuttingDown: false
  Timer {
    id: restartTimer
    interval: 2500
    onTriggered: {
      if (!root._shuttingDown && !daemonProc.running) daemonProc.running = true
    }
  }

  Component.onDestruction: {
    _shuttingDown = true
    if (daemonProc.running) {
      try { daemonProc.write('{"id":0,"op":"shutdown"}\n') } catch (e) {}
    }
  }

  // Lazy-loaded Drop Guard overlay (dormant 99.9% of the time)
  Loader {
    id: dropGuardLoader
    active: root.dropGuardEnabled && root.dropGuardVisible
    sourceComponent: Component {
      DropGuardOverlay {
        service: root
        shell: root.shell
      }
    }
  }

  // Lazy-loaded Command Palette
  Loader {
    id: paletteLoader
    active: root.paletteVisible
    sourceComponent: Component {
      CommandPalette {
        service: root
        shell: root.shell
        onCloseRequested: root.paletteVisible = false
      }
    }
  }

  // Singleton IPC surface (`omarchy-shell miguel.cyberghost <cmd>`)
  IpcHandler {
    target: "miguel.cyberghost"
    function connect(countryCode: string): void {
      root.connectTo(countryCode || root.country)
    }
    function disconnect(): void {
      root.disconnect()
    }
    function toggle(): void {
      root.toggle()
    }
    function hop(): void {
      root.hopIp()
    }
    function audit(): void {
      root.runIntegrityAudit(true)
    }
    function palette(): void {
      root.togglePalette()
    }
    function refresh(): void {
      root.recheck()
    }
  }
}
