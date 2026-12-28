pragma ComponentBehavior: Bound
import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Settings & Routing sub-view (`⚙`): Named Profiles, Unprivileged Split-Tunnel,
// DNS Presets, Drop Guard & Auto-Connect, Appearance/Bar Style, and Account.
Column {
  id: root

  required property var service
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property string fontFamily: Style.font.family

  signal backRequested()

  width: parent ? parent.width : Style.space(400)
  spacing: Style.space(10)

  readonly property color dim: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.62)
  readonly property color hair: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.12)
  readonly property color cardFill: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.04)

  function clearPassword() {
    accountSection.clearPassword()
  }

  // Sub-view Header with Back button
  Item {
    width: parent.width
    height: Style.space(30)

    Button {
      id: backBtn
      objectName: "vpnBack"
      anchors.left: parent.left
      anchors.verticalCenter: parent.verticalCenter
      text: "← Back"
      foreground: root.foreground
      fontFamily: root.fontFamily
      fontSize: Style.font.bodySmall
      horizontalPadding: Style.space(8)
      verticalPadding: Style.space(4)
      focusable: true
      onClicked: root.backRequested()
    }

    Text {
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      text: "ROUTING & SETTINGS"
      textFormat: Text.PlainText
      color: root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.caption
      font.weight: Font.DemiBold
      font.letterSpacing: 0.8
    }
  }

  // ---- Named Profiles ------------------------------------------------------
  SectionLabel { text: "NAMED PROFILES"; color: root.dim; font.family: root.fontFamily }

  Row {
    width: parent.width
    spacing: Style.space(6)

    Repeater {
      model: [
        { id: "dev-tailscale", label: "Dev / Tailscale", hint: "LAN+TS" },
        { id: "cafe-strict", label: "Cafe Strict", hint: "Full · Q9" },
        { id: "fast-local", label: "Fast Local", hint: "Low RTT" }
      ]
      delegate: Rectangle {
        id: profileCard
        required property var modelData
        readonly property bool isCurrent: root.service && root.service.activeProfile === profileCard.modelData.id
        width: (root.width - Style.space(12)) / 3
        height: Style.space(42)
        radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(8)) : 0
        color: profileCard.isCurrent ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.16) : root.cardFill
        border.width: 1
        border.color: profileCard.isCurrent ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.50) : root.hair
        Accessible.role: Accessible.RadioButton
        Accessible.name: modelData.label
        Accessible.description: modelData.hint
        Accessible.checkable: true
        Accessible.checked: isCurrent
        Accessible.onPressAction: root.service.applyProfile(modelData.id, false)

        Column {
          anchors.centerIn: parent
          spacing: 1
          Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: profileCard.modelData.label
            textFormat: Text.PlainText
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            font.weight: Font.DemiBold
          }
          Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: profileCard.modelData.hint
            textFormat: Text.PlainText
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Math.max(9, Style.font.caption - 1)
          }
        }

        MouseArea {
          anchors.fill: parent
          cursorShape: Qt.PointingHandCursor
          onClicked: root.service.applyProfile(profileCard.modelData.id, false)
        }
      }
    }
  }

  // ---- Split-Tunnel Routing (Unprivileged NM ipv4.routing-rules) -----------
  SectionLabel { text: "SPLIT-TUNNEL ROUTING (IPv6 STAYS TRAPPED)"; color: root.dim; font.family: root.fontFamily }

  CompactToggleRow {
    width: parent.width
    label: "Bypass Local LAN (RFC1918)"
    detail: "Keeps CyberGhost DNS 10.0.0.242/243 inside tunnel (prio 5255)"
    checked: !!(root.service && root.service.splitLan)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setSplitLan(!root.service.splitLan)
  }

  CompactToggleRow {
    width: parent.width
    label: "Bypass Tailscale Mesh"
    detail: "Routes 100.64.0.0/10 through table 52 alongside WireGuard"
    checked: !!(root.service && root.service.splitTailscale)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setSplitTailscale(!root.service.splitTailscale)
  }

  CompactToggleRow {
    width: parent.width
    label: "Bypass Docker Bridge (172.17.0.0/16)"
    detail: "Direct local container bridge access"
    checked: !!(root.service && root.service.splitDocker)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setSplitDocker(!root.service.splitDocker)
  }

  // ---- DNS Presets ---------------------------------------------------------
  SectionLabel { text: "TUNNEL DNS PRESET"; color: root.dim; font.family: root.fontFamily }
  Text {
    objectName: "globalDnsNotice"
    width: parent.width
    visible: !!(root.service && root.service.connected && root.service.integrityAudit
      && root.service.integrityAudit.dns && root.service.integrityAudit.dns.mode === "global")
    text: "System DNS overrides this preset. Global resolvers are routed through the VPN."
    color: root.foreground
    font.family: root.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.WordWrap
  }

  Row {
    width: parent.width
    spacing: Style.space(6)
    Repeater {
      model: [
        { id: "cyberghost", label: "CyberGhost" },
        { id: "quad9", label: "Quad9" },
        { id: "cloudflare", label: "Cloudflare" }
      ]
      delegate: ChipOption {
        required property var modelData
        width: (root.width - Style.space(12)) / 3
        text: modelData.label
        selected: !!(root.service && root.service.dnsPreset === modelData.id)
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        onClicked: root.service.setDnsPreset(modelData.id)
      }
    }
  }

  // ---- Drop Guard & Automation --------------------------------------------
  SectionLabel { text: "PROTECTION & AUTOMATION"; color: root.dim; font.family: root.fontFamily }

  CompactToggleRow {
    width: parent.width
    label: "Drop Guard Overlay"
    detail: "Alert banner if the tunnel drops unexpectedly or fails audit"
    checked: !!(root.service && root.service.dropGuardEnabled)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setDropGuardEnabled(!root.service.dropGuardEnabled)
  }

  CompactToggleRow {
    width: parent.width
    label: "Auto-Connect on Boot (NetworkManager)"
    detail: "Persist NM profile across reboots (default: in-memory only)"
    checked: !!(root.service && root.service.persistConnection)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setPersistConnection(!root.service.persistConnection)
  }

  CompactToggleRow {
    width: parent.width
    label: "Auto-Connect on Untrusted Wi-Fi"
    detail: root.service && root.service.currentSsid ? ("Active Wi-Fi: " + root.service.currentSsid) : "Connects automatically outside trusted SSIDs"
    checked: !!(root.service && root.service.autoConnectUntrustedWifi)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setAutoConnectUntrustedWifi(!root.service.autoConnectUntrustedWifi)
  }

  // ---- Appearance & Bar Widget --------------------------------------------
  SectionLabel { text: "BAR WIDGET & APPEARANCE"; color: root.dim; font.family: root.fontFamily }

  Row {
    width: parent.width
    spacing: Style.space(6)
    Repeater {
      model: [
        { id: "icon", label: "Icon" },
        { id: "pill", label: "Pill" },
        { id: "throughput", label: "Speed" },
        { id: "ping", label: "Ping" }
      ]
      delegate: ChipOption {
        required property var modelData
        width: (root.width - Style.space(18)) / 4
        text: modelData.label
        selected: !!(root.service && root.service.barStyle === modelData.id)
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        onClicked: root.service.setBarStyle(modelData.id)
      }
    }
  }

  Row {
    width: parent.width
    spacing: Style.space(6)
    Repeater {
      model: [
        { id: "theme", label: "Theme Accent" },
        { id: "brand", label: "CyberGhost Gold" }
      ]
      delegate: ChipOption {
        required property var modelData
        width: (root.width - Style.space(6)) / 2
        text: modelData.label
        selected: !!(root.service && root.service.accentMode === modelData.id)
        foreground: root.foreground
        accent: root.accent
        fontFamily: root.fontFamily
        onClicked: root.service.setAccentMode(modelData.id)
      }
    }
  }

  CompactToggleRow {
    objectName: "vpnPrivacySetting"
    width: parent.width
    label: "Hide Connection Details"
    detail: "Mask exit IP, server, provider and account identity"
    checked: !!(root.service && root.service.hideDetails)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setHideDetails(!root.service.hideDetails)
  }

  CompactToggleRow {
    width: parent.width
    label: "Reduce Motion"
    detail: "Static beacon and transitions (also follows Omarchy reduceMotion)"
    checked: !!(root.service && root.service.reduceMotionSetting)
    foreground: root.foreground
    accent: root.accent
    fontFamily: root.fontFamily
    onToggled: root.service.setReduceMotion(!root.service.reduceMotionSetting)
  }

  // ---- Account Section -----------------------------------------------------
  AccountSection {
    id: accountSection
    width: parent.width
    service: root.service
    foreground: root.foreground
    fontFamily: root.fontFamily
    showHeading: true
  }

  component SectionLabel: Text {
    width: parent ? parent.width : 0
    textFormat: Text.PlainText
    font.pixelSize: Math.max(9, Style.font.caption - 1)
    font.weight: Font.DemiBold
    font.letterSpacing: 0.7
    topPadding: Style.space(2)
  }

  component ChipOption: Rectangle {
    id: chip
    property string text: ""
    property bool selected: false
    property color foreground: Commons.Color.foreground
    property color accent: Commons.Color.accent
    property string fontFamily: Style.font.family
    signal clicked()

    Accessible.role: Accessible.RadioButton
    Accessible.name: text
    Accessible.checkable: true
    Accessible.checked: selected
    Accessible.onPressAction: chip.clicked()

    height: Style.space(26)
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
    color: selected ? Qt.rgba(accent.r, accent.g, accent.b, 0.16) : Qt.rgba(foreground.r, foreground.g, foreground.b, 0.04)
    border.width: 1
    border.color: selected ? Qt.rgba(accent.r, accent.g, accent.b, 0.50) : Qt.rgba(foreground.r, foreground.g, foreground.b, 0.12)

    Text {
      anchors.centerIn: parent
      text: chip.text
      textFormat: Text.PlainText
      color: chip.selected ? chip.foreground : Qt.rgba(chip.foreground.r, chip.foreground.g, chip.foreground.b, 0.72)
      font.family: chip.fontFamily
      font.pixelSize: Style.font.caption
      font.weight: chip.selected ? Font.DemiBold : Font.Normal
    }

    MouseArea {
      anchors.fill: parent
      cursorShape: Qt.PointingHandCursor
      onClicked: chip.clicked()
    }
  }

  component CompactToggleRow: Rectangle {
    id: rowBox
    property string label: ""
    property string detail: ""
    property bool checked: false
    property color foreground: Commons.Color.foreground
    property color accent: Commons.Color.accent
    property string fontFamily: Style.font.family
    signal toggled()

    Accessible.role: Accessible.CheckBox
    Accessible.name: label
    Accessible.description: detail
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onPressAction: rowBox.toggled()

    height: Math.max(Style.space(38), innerCol.implicitHeight + Style.space(12))
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(8)) : 0
    color: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.035)
    border.width: 1
    border.color: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.09)

    Column {
      id: innerCol
      anchors.left: parent.left
      anchors.right: toggleSw.left
      anchors.leftMargin: Style.space(10)
      anchors.rightMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      spacing: 1

      Text {
        width: parent.width
        text: rowBox.label
        textFormat: Text.PlainText
        color: rowBox.foreground
        font.family: rowBox.fontFamily
        font.pixelSize: Style.font.bodySmall
        font.weight: Font.Medium
        elide: Text.ElideRight
      }
      Text {
        visible: rowBox.detail !== ""
        width: parent.width
        text: rowBox.detail
        textFormat: Text.PlainText
        color: Qt.rgba(rowBox.foreground.r, rowBox.foreground.g, rowBox.foreground.b, 0.58)
        font.family: rowBox.fontFamily
        font.pixelSize: Math.max(9, Style.font.caption - 1)
        elide: Text.ElideRight
      }
    }

    Rectangle {
      id: toggleSw
      anchors.right: parent.right
      anchors.rightMargin: Style.space(10)
      anchors.verticalCenter: parent.verticalCenter
      width: Style.space(34)
      height: Style.space(20)
      radius: height * 0.5
      color: rowBox.checked
        ? rowBox.accent
        : Qt.rgba(rowBox.foreground.r, rowBox.foreground.g, rowBox.foreground.b, 0.22)
      border.width: 1
      border.color: rowBox.checked
        ? rowBox.accent
        : Qt.rgba(rowBox.foreground.r, rowBox.foreground.g, rowBox.foreground.b, 0.34)

      Rectangle {
        width: Style.space(14)
        height: Style.space(14)
        radius: width * 0.5
        anchors.verticalCenter: parent.verticalCenter
        x: rowBox.checked ? (parent.width - width - Style.space(3)) : Style.space(3)
        color: rowBox.checked ? Commons.Color.popups.background : rowBox.foreground
      }
    }

    MouseArea {
      anchors.fill: parent
      cursorShape: Qt.PointingHandCursor
      onClicked: rowBox.toggled()
    }
  }
}
