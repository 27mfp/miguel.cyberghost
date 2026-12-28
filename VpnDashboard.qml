pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Countries.js" as Countries
import "ServiceUtils.js" as Logic
import "Translations.js" as Translations
import "assets/WorldMapPaths.js" as WorldMap

// CyberGhost VPN v2.0 — "The Theme-Adaptive Tunnel Instrument"
// 420px x ~510px zero-scroll main view:
//   Header (36px) · Hero World Map (142px) · 4-Pill Leak Strip (24px) ·
//   1Hz Throughput Sparkline (58px, collapses when disconnected) ·
//   3-Row Telemetry (64px) · Destination Picker + ≤5 Quick Chips (68px) ·
//   Pinned Keyboard Footer (24px)
Item {
  id: root

  required property var service
  property color foreground: Commons.Color.foreground
  property string fontFamily: Style.font.family
  property bool reduceMotion: false

  signal toggleRequested()

  property string activeSection: "" // "" = main instrument, "settings" = Routing & Settings sub-view
  property bool ipCopied: false
  property bool confirmOffTunnelIp: false
  readonly property bool _ipConsentRequired: !!(service && service.ipConsentRequired)
  readonly property bool _connectedRouteFailed: !!(
    service
    && service.connected
    && service.integrityAudit
    && (
      (service.integrityAudit.route && service.integrityAudit.route.ok === false)
      || (service.integrityAudit.ipv6 && service.integrityAudit.ipv6.ok === false)
      || (service.integrityAudit.dns && service.integrityAudit.dns.ok === false)
    )
  )
  on_IpConsentRequiredChanged: {
    if (_ipConsentRequired) confirmOffTunnelIp = true
  }
  readonly property bool popupOpen: countryPicker.popupOpen
  readonly property var setupFocusTarget: setupCard.focusTarget
  readonly property color accent: service && service.resolvedAccent ? service.resolvedAccent : Commons.Color.accent
  readonly property color dim: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.62)
  readonly property color hair: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.11)
  readonly property string uiLanguage: typeof Commons.I18n !== "undefined" ? Commons.I18n.language : "en"

  implicitHeight: mainColumn.implicitHeight + Style.space(20)
  height: implicitHeight

  function goTo(section) {
    activeSection = String(section || "")
  }
  function goBack() {
    if (activeSection !== "") {
      activeSection = ""
      return true
    }
    return false
  }
  function closePopups() {
    if (countryPicker.popupOpen) countryPicker.close()
  }
  function openCountrySearch() {
    if (activeSection !== "") activeSection = ""
    countryPicker.open()
  }
  function clearPassword() {
    setupCard.clearPassword()
    settingsView.clearPassword()
    recovery.clearPassword()
  }
  function copyIp() {
    if (!service || !service.publicIp || service.hideDetails) return
    copyProc.ipToCopy = service.publicIp
    copyProc.running = true
    ipCopied = true
    copiedTimer.restart()
  }

  Connections {
    target: root.service
    function onConnectedChanged() { root.confirmOffTunnelIp = false }
    function onPublicIpChanged() {
      if (root.service && root.service.publicIp !== "") root.confirmOffTunnelIp = false
    }
    function onHideDetailsChanged() {
      if (root.service && root.service.hideDetails) root.confirmOffTunnelIp = false
    }
  }

  function formatUptime(sec) {
    var s = Math.max(0, Math.floor(Number(sec) || 0))
    var h = Math.floor(s / 3600)
    var m = Math.floor((s % 3600) / 60)
    if (h > 0) return h + "h " + (m < 10 ? "0" : "") + m + "m"
    if (m > 0) return m + "m " + ((s % 60) < 10 ? "0" : "") + (s % 60) + "s"
    return s + "s"
  }

  readonly property string profileBadge: {
    if (!service) return "Standard"
    if (service.activeProfile === "dev-tailscale") return "Dev / TS"
    if (service.activeProfile === "cafe-strict") return "Cafe Strict"
    if (service.activeProfile === "fast-local") return "Fast Local"
    return (service.splitLan || service.splitTailscale || service.splitDocker) ? "Split" : "Full"
  }

  readonly property string headerPillText: {
    if (!service) return "WG"
    if (service.statusUnknown) return Translations.t("switch.unknown", uiLanguage)
    if (service.cancelling) return Translations.t("switch.cancelling", uiLanguage)
    if (service.connecting) return "WG · " + Translations.t("switch.connecting", uiLanguage)
    if (service.disconnecting) return "WG · " + Translations.t("status.disconnecting", uiLanguage)
    if (service.connected) return "WG · " + formatUptime(service.uptimeSec)
    return Translations.t("status.off", uiLanguage)
  }

  readonly property var quickChips: {
    var favs = (service && Array.isArray(service.favoriteCountries) && service.favoriteCountries.length > 0)
      ? service.favoriteCountries
      : ["ES", "PT", "NL", "CH", "RO"]
    return favs.slice(0, 5)
  }

  Process {
    id: copyProc
    property string ipToCopy: ""
    command: ["/usr/bin/wl-copy", "--", ipToCopy]
    running: false
  }
  Timer {
    id: copiedTimer
    interval: 1600
    onTriggered: root.ipCopied = false
  }

  Column {
    id: mainColumn
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    anchors.margins: Style.space(10)
    spacing: Style.space(8)

    // ---- 1. Header Bar (36px) ----------------------------------------------
    Item {
      id: headerBar
      width: parent.width
      height: Style.space(34)

      Row {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(8)

        GhostIcon {
          id: headerGhost
          anchors.verticalCenter: parent.verticalCenter
          iconSize: Style.space(20)
          color: root.service.connected ? root.accent : root.foreground
          active: root.service.connected
          connecting: root.service.connecting || root.service.disconnecting
          reducedMotion: root.reduceMotion
          warning: root.service.statusUnknown || root.service.legacyTunnel || !root.service.setupDone
        }

        Text {
          anchors.verticalCenter: parent.verticalCenter
          visible: headerGhost.width + implicitWidth + headerStatus.width + Style.space(24) <= headerActions.x
          text: "CyberGhost VPN"
          textFormat: Text.PlainText
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.subtitle
          font.weight: Font.DemiBold
        }

        Rectangle {
          anchors.verticalCenter: parent.verticalCenter
          height: Style.space(18)
          id: headerStatus
          objectName: "vpnHeaderStatus"
          width: pillLabel.implicitWidth + Style.space(10)
          radius: height * 0.5
          color: root.service.connected
            ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.14)
            : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.07)
          border.width: 1
          border.color: root.service.connected
            ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.35)
            : root.hair

          Text {
            id: pillLabel
            anchors.centerIn: parent
            text: root.headerPillText
            textFormat: Text.PlainText
            color: root.service.connected ? root.accent : root.dim
            font.family: root.fontFamily
            font.pixelSize: Math.max(9, Style.font.caption - 1)
            font.weight: Font.DemiBold
            Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
          }
        }
      }

      Row {
        id: headerActions
        objectName: "vpnHeaderActions"
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(4)

        // Quick-Hop IP rotation button (visible when connected)
        HeaderIconBtn {
          objectName: "vpnHopButton"
          visible: root.service.setupDone && root.service.connected && root.activeSection === ""
          glyph: ""
          active: false
          enabled: !root.service.busy
          tooltip: "Hop to another server (n)"
          foreground: root.foreground
          accent: root.accent
          fontFamily: root.fontFamily
          onClicked: root.service.hopIp()
        }

        // Privacy Eye toggle
        HeaderIconBtn {
          objectName: "summaryCompactPrivacy"
          visible: root.service.setupDone
          glyph: root.service.hideDetails ? "" : ""
          active: root.service.hideDetails
          tooltip: root.service.hideDetails ? "Show details (h)" : "Mask details (h)"
          foreground: root.foreground
          accent: root.accent
          fontFamily: root.fontFamily
          onClicked: root.service.setHideDetails(!root.service.hideDetails)
        }

        // Settings & Routing gear
        HeaderIconBtn {
          objectName: "vpnSettingsShortcut"
          visible: root.service.setupDone
          glyph: ""
          active: root.activeSection === "settings"
          tooltip: "Routing, Profiles & Settings"
          foreground: root.foreground
          accent: root.accent
          fontFamily: root.fontFamily
          onClicked: root.activeSection = root.activeSection === "settings" ? "" : "settings"
        }

        // Theme-adaptive Master Toggle Switch (high contrast in both dark & light themes!)
        Rectangle {
          id: masterToggle
          objectName: "vpnPrimaryAction"
          visible: root.service.setupDone
          anchors.verticalCenter: parent.verticalCenter
          readonly property bool checked: !root.service.statusUnknown && (root.service.connected || root.service.connecting)
          width: Style.space(38)
          height: Style.space(22)
          radius: height * 0.5
          color: checked
            ? root.accent
            : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.22)
          border.width: 1
          border.color: checked
            ? root.accent
            : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.34)

          Behavior on color {
            enabled: !root.reduceMotion
            ColorAnimation { duration: Style.duration(140) }
          }

          Rectangle {
            width: Style.space(16)
            height: Style.space(16)
            radius: width * 0.5
            anchors.verticalCenter: parent.verticalCenter
            x: masterToggle.checked ? (parent.width - width - Style.space(3)) : Style.space(3)
            color: masterToggle.checked ? Commons.Color.popups.background : root.foreground

            Behavior on x {
              enabled: !root.reduceMotion
              NumberAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic }
            }
          }

          Accessible.role: Accessible.CheckBox
          Accessible.name: "VPN"
          Accessible.checkable: true
          Accessible.checked: checked
          Accessible.onPressAction: if (toggleMouse.enabled) root.toggleRequested()

          MouseArea {
            id: toggleMouse
            anchors.fill: parent
            enabled: (!root.service.busy && !root.service.statusUnknown) || (root.service.connecting && !root.service.cancelling && !root.service.committing)
            hoverEnabled: true
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: root.toggleRequested()
          }
          PanelToolTip {
            objectName: "vpnPrimaryActionTip"
            visible: toggleMouse.containsMouse
            text: root.service.connecting ? "Cancel connection (t)" : (root.service.connected ? "Disconnect (t)" : "Connect (t)")
            fontFamily: root.fontFamily
          }
        }
      }
    }

    // ---- Onboarding Card (when setup incomplete) ---------------------------
    SetupCard {
      id: setupCard
      width: parent.width
      service: root.service
      foreground: root.foreground
      accent: root.accent
      fontFamily: root.fontFamily
    }

    Column {
      id: switchNotice
      objectName: "switchNotice"
      visible: !!(root.service && root.service.pendingSwitch && root.service.connected && !root.service.busy && !root.service.statusUnknown)
      width: parent.width
      spacing: Style.space(6)
      Text {
        width: parent.width
        objectName: "switchWarning"
        text: {
          const offer = root.service && root.service.pendingSwitch
          if (!offer) return ""
          return Translations.t(offer.rejected ? "switch.rejected" : "switch.warning", root.uiLanguage, offer.country)
        }
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        color: root.foreground
        font.family: root.fontFamily
        font.pixelSize: Style.font.body
      }
      Flow {
        width: parent.width
        spacing: Style.space(6)
        Button {
          objectName: "keepVpn"
          focusable: true
          text: Translations.t("switch.keep", root.uiLanguage)
          fontFamily: root.fontFamily
          foreground: root.foreground
          onClicked: root.service.pendingSwitch = null
        }
        Button {
          objectName: "retrySwitch"
          focusable: true
          text: Translations.t("switch.retry", root.uiLanguage)
          fontFamily: root.fontFamily
          foreground: root.foreground
          onClicked: root.service.confirmSwitch()
        }
      }
    }

    // ---- Status / Error Notice (only when needed) --------------------------
    StatusNotice {
      visible: root.service.setupDone && message !== "" && !recovery.visible
      onRelinkRequested: {
        root.goTo("relink")
        recovery.relinking = true
      }
      width: parent.width
      service: root.service
      foreground: root.foreground
      fontFamily: root.fontFamily
    }

    // Mount directly for older Qt versions. AccountSection loads the form on demand.
    AccountSection {
      id: recovery
      objectName: "sessionRecovery"
      width: parent.width
      visible: root.activeSection === "relink"
      readonly property bool recovered: !root.service.sessionRevoked
      onRecoveredChanged: if (visible && recovered) root.goBack()
      service: root.service
      foreground: root.foreground
      fontFamily: root.fontFamily
      onRelinkingChanged: if (!relinking && root.activeSection === "relink") root.goBack()
    }

    // ---- Settings & Routing Sub-View (`⚙`) ---------------------------------
    SettingsRoutingView {
      id: settingsView
      width: parent.width
      visible: root.service.setupDone && root.activeSection === "settings"
      service: root.service
      foreground: root.foreground
      accent: root.accent
      fontFamily: root.fontFamily
      onBackRequested: root.activeSection = ""
    }

    // ---- Main Instrument Screen (zero scroll on 420x510!) ------------------
    Column {
      id: mainInstrument
      visible: root.service.setupDone && root.activeSection === ""
      width: parent.width
      spacing: Style.space(8)

      // 2. Hero Interactive World Map (142px)
      WorldMapHero {
        id: worldMap
        objectName: "worldMap"
        uiLanguage: root.uiLanguage
        width: parent.width
        service: root.service
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        reduceMotion: root.reduceMotion
        onCountryClicked: function(code) {
          root.service.connectTo(code)
        }

        // Over the map, so starting a connection does not move the panel.
        Button {
          objectName: "cancelConnection"
          anchors.right: parent.right
          anchors.top: parent.top
          anchors.margins: Style.space(8)
          focusable: true
          bordered: true
          visible: !!(root.service && root.service.connecting && !root.service.cancelling && !root.service.committing)
          text: Translations.t("switch.cancel", root.uiLanguage)
          fontFamily: root.fontFamily
          fontSize: Style.font.caption
          foreground: root.foreground
          background: Commons.Color.popups.background
          onClicked: root.service.cancelConnect()
        }
      }

      // 3. 4-Pill Leak Integrity Strip (24px)
      LeakVerifierBar {
        id: leakBar
        width: parent.width
        audit: root.service.integrityAudit
        connected: root.service.connected && !root.service.statusUnknown
        activeCountry: root.service.activeCountry
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        onRecheckRequested: root.service.runIntegrityAudit(true)
      }

      // 4. 1Hz Dual-Channel Throughput Sparkline (58px, collapses when disconnected)
      ThroughputSparkline {
        id: sparkline
        width: parent.width
        active: root.service.connected
        rxHistory: root.service.rxHistory
        txHistory: root.service.txHistory
        rxRate: root.service.rxRate
        txRate: root.service.txRate
        rxBytes: root.service.rxBytes
        txBytes: root.service.txBytes
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
      }

      // 5. 3-Row Observed Telemetry Card (64px, always visible on Screen 1!)
      Rectangle {
        width: parent.width
        height: telemetryCol.implicitHeight + Style.space(12)
        radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(8)) : 0
        color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.035)
        border.width: 1
        border.color: root.hair

        Column {
          id: telemetryCol
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          anchors.margins: Style.space(8)
          spacing: Style.space(4)

          // Row 1: Exit IP (click to copy) or explicit off-tunnel Public IP check + Profile badge
          Item {
            width: parent.width
            height: Style.space(17)

            Row {
              id: ipRow
              anchors.left: parent.left
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(6)

              Text {
                width: Style.space(58)
                text: root.service.connected ? "Exit IP" : "Public IP"
                textFormat: Text.PlainText
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
              }
              Text {
                id: ipValueText
                objectName: "summaryCompactIp"
                text: root.service.hideDetails
                  ? "Hidden"
                  : (root.service.publicIp
                    ? root.service.publicIp
                    : (root.service.fetchingIp
                      ? "Checking…"
                      : (root.confirmOffTunnelIp
                        ? "Check off-VPN?"
                        : (root.service.connected ? "Not checked" : "Off-tunnel"))))
                textFormat: Text.PlainText
                color: root.service.publicIp && !root.service.hideDetails ? root.foreground : root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                font.weight: root.service.publicIp && !root.service.hideDetails ? Font.DemiBold : Font.Normal
                Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
              }
              Text {
                objectName: "summaryCompactCopy"
                visible: !root.service.hideDetails && root.service.publicIp !== ""
                text: root.ipCopied ? "✓" : ""
                textFormat: Text.PlainText
                color: root.ipCopied ? root.accent : root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
              }
              Rectangle {
                id: checkOffTunnelBtn
                objectName: "checkOffTunnelIpBtn"
                visible: !root.service.hideDetails && root.service.publicIp === "" && !root.service.fetchingIp && !root.confirmOffTunnelIp
                height: Style.space(16)
                width: checkOffTunnelLabel.implicitWidth + Style.space(10)
                radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(4)) : 0
                color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.08)
                border.width: 1
                border.color: root.hair
                Text {
                  id: checkOffTunnelLabel
                  anchors.centerIn: parent
                  text: "Check"
                  textFormat: Text.PlainText
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Math.max(9, Style.font.caption - 1)
                }
                MouseArea {
                  anchors.fill: parent
                  cursorShape: Qt.PointingHandCursor
                  Accessible.role: Accessible.Button
                  Accessible.name: "Check public IP"
                  Accessible.onPressAction: clicked(null)
                  onClicked: {
                    if (!root.service.connected || root._connectedRouteFailed || root._ipConsentRequired) {
                      root.confirmOffTunnelIp = true
                    } else {
                      root.service.refreshIpInfo(true, false)
                    }
                  }
                }
              }
              Rectangle {
                id: confirmOffTunnelBtn
                objectName: "confirmOffTunnelIpBtn"
                visible: !root.service.hideDetails && root.service.publicIp === "" && !root.service.fetchingIp && root.confirmOffTunnelIp
                height: Style.space(16)
                width: confirmOffTunnelLabel.implicitWidth + Style.space(10)
                radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(4)) : 0
                color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.18)
                border.width: 1
                border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.55)
                Text {
                  id: confirmOffTunnelLabel
                  anchors.centerIn: parent
                  text: "Confirm"
                  textFormat: Text.PlainText
                  color: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Math.max(9, Style.font.caption - 1)
                  font.weight: Font.DemiBold
                }
                MouseArea {
                  anchors.fill: parent
                  cursorShape: Qt.PointingHandCursor
                  Accessible.role: Accessible.Button
                  Accessible.name: "Confirm the check outside the tunnel"
                  Accessible.onPressAction: clicked(null)
                  onClicked: {
                    root.confirmOffTunnelIp = false
                    root.service.refreshIpInfo(true, true)
                  }
                }
              }
              Rectangle {
                id: cancelOffTunnelBtn
                objectName: "cancelOffTunnelIpBtn"
                visible: !root.service.hideDetails && root.service.publicIp === "" && !root.service.fetchingIp && root.confirmOffTunnelIp
                height: Style.space(16)
                width: cancelOffTunnelLabel.implicitWidth + Style.space(10)
                radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(4)) : 0
                color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.06)
                border.width: 1
                border.color: root.hair
                Text {
                  id: cancelOffTunnelLabel
                  anchors.centerIn: parent
                  text: "Cancel"
                  textFormat: Text.PlainText
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Math.max(9, Style.font.caption - 1)
                }
                MouseArea {
                  anchors.fill: parent
                  cursorShape: Qt.PointingHandCursor
                  Accessible.role: Accessible.Button
                  Accessible.name: "Cancel the check"
                  Accessible.onPressAction: clicked(null)
                  onClicked: root.confirmOffTunnelIp = false
                }
              }
            }

            MouseArea {
              anchors.left: parent.left
              anchors.top: parent.top
              anchors.bottom: parent.bottom
              width: Style.space(220)
              visible: !root.service.hideDetails && root.service.publicIp !== ""
              cursorShape: Qt.PointingHandCursor
              Accessible.role: Accessible.Button
              Accessible.name: "Copy IP"
              Accessible.onPressAction: clicked(null)
              onClicked: root.copyIp()
            }

            Text {
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              visible: ipRow.implicitWidth + implicitWidth + Style.space(8) <= parent.width
              text: "Profile: " + root.profileBadge
              textFormat: Text.PlainText
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
            }
          }

          // Row 2: Server + NoSpy tag + Load/RTT
          Item {
            width: parent.width
            height: Style.space(17)

            Row {
              anchors.left: parent.left
              anchors.right: loadRightText.left
              anchors.rightMargin: Style.space(8)
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(6)

              Text {
                width: Style.space(58)
                text: root.service.connected ? "Server" : "Target"
                textFormat: Text.PlainText
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
              }
              Text {
                width: Math.max(0, parent.width - Style.space(64) - (noSpyTag.visible ? noSpyTag.width + parent.spacing : 0))
                text: root.service.hideDetails
                  ? "Hidden"
                  : (root.service.connected && root.service.activeServer
                    ? root.service.activeServer
                    : (WorldMap.nodeFor(root.service.country).city + " (Auto)"))
                textFormat: Text.PlainText
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                font.weight: Font.Medium
                Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
                elide: Text.ElideRight
              }
              Rectangle {
                id: noSpyTag
                visible: root.service.nospyOnly || (root.service.activeServer && root.service.activeServer.indexOf("nospy") === 0)
                height: Style.space(14)
                width: nospyLbl.implicitWidth + Style.space(8)
                radius: 3
                color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.16)
                anchors.verticalCenter: parent.verticalCenter
                Text {
                  id: nospyLbl
                  anchors.centerIn: parent
                  text: "NoSpy"
                  textFormat: Text.PlainText
                  color: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Math.max(8, Style.font.caption - 2)
                  font.weight: Font.DemiBold
                }
              }
            }

            Text {
              id: loadRightText
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              readonly property string targetCode: root.service.connected && root.service.activeCountry
                ? root.service.activeCountry : root.service.country
              readonly property int rttVal: root.service.countryRtts && root.service.countryRtts[targetCode]
                ? root.service.countryRtts[targetCode].rtt_ms : 0
              text: {
                if (parent.width < Style.space(300)) return rttVal > 0 ? rttVal + "ms" : ""
                if (root.service.activeServerLoad >= 0) {
                  return "Load " + root.service.activeServerLoad + "%" + (rttVal > 0 ? " · " + rttVal + "ms" : "")
                }
                if (root.service.serverList === "probe") {
                  return rttVal > 0 ? (rttVal + "ms · Cached") : "Relink for live load"
                }
                return rttVal > 0 ? (rttVal + "ms") : "Auto-select"
              }
              textFormat: Text.PlainText
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
            }
          }

          // Row 3: Provider (1-line elide)
          Item {
            width: parent.width
            height: Style.space(17)

            Row {
              anchors.fill: parent
              spacing: Style.space(6)

              Text {
                width: Style.space(58)
                anchors.verticalCenter: parent.verticalCenter
                text: "Provider"
                textFormat: Text.PlainText
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
              }
              Text {
                width: parent.width - Style.space(64)
                anchors.verticalCenter: parent.verticalCenter
                text: root.service.hideDetails
                  ? "Hidden"
                  : (root.service.publicOrg || (root.service.connected ? "CyberGhost WireGuard" : "Direct ISP"))
                textFormat: Text.PlainText
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                elide: Text.ElideRight
              }
            }
          }
        }
      }

      // 6. Destination Picker + Pin Star + Single-Row Quick Chips (≤5)
      Column {
        width: parent.width
        spacing: Style.space(6)

        Item {
          width: parent.width
          height: countryPicker.implicitHeight

          // The control assigns its own value on selection, which would drop a plain binding.
          Binding {
            target: countryPicker
            property: "value"
            value: root.service.country
          }

          SearchableDropdown {
            id: countryPicker
            objectName: "dashboardCountryPicker"
            anchors.left: parent.left
            anchors.right: pinButton.left
            anchors.rightMargin: Style.space(6)
            anchors.verticalCenter: parent.verticalCenter
            rowHeight: Style.space(32)
            showLabel: false
            enabled: !root.service.busy
            options: Countries.dropdownOptions()
            placeholderText: "Search country or city…"
            foreground: root.foreground
            accent: root.accent
            popupBorder: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.26)
            fontFamily: root.fontFamily
            onChanged: function(code) {
              root.service.setCountry(code)
              if (root.service.connected) root.service.connectTo(code)
            }
          }

          // Crisp hairline border so the picker trigger stays legible on light themes
          Rectangle {
            anchors.fill: countryPicker
            radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.20)
            z: 2
          }

          HeaderIconBtn {
            id: pinButton
            objectName: "dashboardFavoriteToggle"
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: countryPicker.implicitHeight
            height: countryPicker.implicitHeight
            readonly property bool pinned: root.service.favoriteCountries.indexOf(root.service.country) >= 0
            glyph: pinned ? "★" : "☆"
            active: pinned
            tooltip: pinned ? "Unpin country" : "Pin country to quick bar"
            foreground: root.foreground
            accent: root.accent
            fontFamily: root.fontFamily
            onClicked: root.service.toggleFavorite(root.service.country)
          }
        }

        // Single-row Quick Pills (≤5, vector FlagBadge + code + RTT ms, right-click to unpin)
        Row {
          width: parent.width
          spacing: Style.space(5)

          Repeater {
            model: root.quickChips
            delegate: Rectangle {
              id: quickChip
              objectName: "quickChip" + modelData
              required property string modelData
              readonly property bool available: !root.service.busy && !root.service.statusUnknown
              opacity: available ? 1 : 0.5
              Accessible.role: Accessible.Button
              Accessible.name: Countries.countryName(modelData)
              Accessible.onPressAction: root.service.connectTo(modelData)
              readonly property bool isSelected: quickChip.modelData === (root.service.connected && root.service.activeCountry ? root.service.activeCountry : root.service.country)
              readonly property int rttMs: root.service.countryRtts && root.service.countryRtts[quickChip.modelData]
                ? root.service.countryRtts[quickChip.modelData].rtt_ms : 0
              width: (root.width - Style.space(20) - Style.space(5) * (root.quickChips.length - 1)) / Math.max(1, root.quickChips.length)
              height: Style.space(26)
              radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
              color: quickChip.isSelected
                ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.16)
                : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, chipMouse.containsMouse && quickChip.available ? 0.10 : 0.045)
              border.width: 1
              border.color: quickChip.isSelected
                ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.48)
                : root.hair

              Row {
                anchors.centerIn: parent
                spacing: Style.space(4)

                FlagBadge {
                  countryCode: quickChip.modelData
                  flagHeight: 10
                  anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                  text: quickChip.modelData
                  textFormat: Text.PlainText
                  color: quickChip.isSelected ? root.foreground : root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Math.max(9, Style.font.caption - 1)
                  font.weight: quickChip.isSelected ? Font.DemiBold : Font.Normal
                  anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                  visible: quickChip.rttMs > 0 && implicitWidth + Style.space(42) <= quickChip.width
                  text: quickChip.rttMs + "ms"
                  textFormat: Text.PlainText
                  color: quickChip.isSelected ? root.foreground : root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Math.max(9, Style.font.caption - 1)
                  font.weight: quickChip.isSelected ? Font.DemiBold : Font.Normal
                  Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
                  anchors.verticalCenter: parent.verticalCenter
                }
              }

              PanelToolTip {
                visible: chipMouse.containsMouse
                text: Countries.countryName(quickChip.modelData)
                  + (root.service.favoriteCountries.indexOf(quickChip.modelData) >= 0 ? " · right-click to unpin" : " · right-click to pin")
                fontFamily: root.fontFamily
              }

              MouseArea {
                id: chipMouse
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                hoverEnabled: true
                cursorShape: quickChip.available ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: function(mouse) {
                  if (mouse.button === Qt.RightButton) {
                    root.service.toggleFavorite(quickChip.modelData)
                  } else {
                    root.service.connectTo(quickChip.modelData)
                  }
                }
              }
            }
          }
        }
      }

      // 7. Pinned Keyboard Footer (24px)
      Rectangle {
        width: parent.width
        height: Style.space(22)
        color: "transparent"

        Rectangle {
          anchors.top: parent.top
          anchors.left: parent.left
          anchors.right: parent.right
          height: 1
          color: root.hair
        }

        Text {
          anchors.horizontalCenter: parent.horizontalCenter
          anchors.bottom: parent.bottom
          width: parent.width
          horizontalAlignment: Text.AlignHCenter
          text: width < Style.space(340) ? "t toggle · / country · h mask · esc" : "t toggle · / country · n hop · c ip · h mask · r check · esc"
          elide: Text.ElideRight
          textFormat: Text.PlainText
          color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.60)
          font.family: root.fontFamily
          font.pixelSize: Math.max(9, Style.font.caption - 1)
        }
      }
    }
  }

  component HeaderIconBtn: Rectangle {
    id: hbtn
    property string glyph: ""
    property bool active: false
    property string tooltip: ""
    property color foreground: Commons.Color.foreground
    property color accent: Commons.Color.accent
    property string fontFamily: Style.font.family
    signal clicked()

    width: Style.space(28)
    height: Style.space(28)
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
    color: active
      ? Qt.rgba(accent.r, accent.g, accent.b, 0.16)
      : (hmouse.containsMouse ? Qt.rgba(foreground.r, foreground.g, foreground.b, 0.10) : "transparent")
    border.width: active ? 1 : 0
    border.color: Qt.rgba(accent.r, accent.g, accent.b, 0.35)
    opacity: enabled ? 1 : 0.45
    Accessible.role: Accessible.Button
    Accessible.name: tooltip
    Accessible.onPressAction: hbtn.clicked()

    PanelToolTip {
      visible: hmouse.containsMouse && hbtn.tooltip !== ""
      text: hbtn.tooltip
      fontFamily: hbtn.fontFamily
    }

    Text {
      anchors.centerIn: parent
      text: hbtn.glyph
      textFormat: Text.PlainText
      color: hbtn.active ? hbtn.accent : hbtn.foreground
      font.family: hbtn.fontFamily
      font.pixelSize: Style.font.bodySmall
    }

    MouseArea {
      id: hmouse
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: hbtn.clicked()
    }
  }
}
