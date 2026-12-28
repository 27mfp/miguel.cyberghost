pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Countries.js" as Countries
import "assets/WorldMapPaths.js" as WorldMap

// Lazy-loaded fuzzy command palette invoked via `omarchy-shell miguel.cyberghost palette`.
OverlayWindow {
  id: root

  required property var service
  property var shell: null
  property string query: ""
  property int selectedIndex: 0

  signal closeRequested()

  shown: true
  shownLayer: WlrLayer.Overlay
  shownKeyboardFocus: WlrKeyboardFocus.Exclusive

  readonly property color fg: Commons.Color.popups.text
  readonly property color accent: Commons.Color.accent
  readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.62)

  readonly property var filteredEntries: {
    const q = String(query || "").trim().toLowerCase()
    const list = [
      { kind: "action", id: "hop", label: "Hop IP", sub: "Another server in the current country", code: service ? service.country : "PT" },
      { kind: "action", id: "audit", label: "Run 4-Pill Leak Integrity Audit", sub: "Verify Route, IPv6, DNS ~. and Exit IP", code: service ? service.country : "PT" },
      { kind: "action", id: "lan", label: "Toggle Local LAN Split-Tunnel Bypass", sub: "RFC1918 bypass keeping 10.0.0.242/243 in tunnel", code: "" },
      { kind: "action", id: "off", label: "Disconnect CyberGhost VPN", sub: "Tear down WireGuard tunnel cleanly", code: "" },
      { kind: "profile", id: "dev-tailscale", label: "Profile: Dev / Tailscale", sub: "LAN + Tailscale bypass · CyberGhost DNS", code: "PT" },
      { kind: "profile", id: "cafe-strict", label: "Profile: Cafe Strict", sub: "Full tunnel · Quad9 DNS · Drop Guard on", code: "CH" },
      { kind: "profile", id: "fast-local", label: "Profile: Fast Local", sub: "Lowest RTT nearby node · CyberGhost DNS", code: "ES" }
    ]
    for (let i = 0; i < Countries.allCountries.length; i++) {
      const c = Countries.allCountries[i]
      const node = WorldMap.nodeFor(c.code)
      list.push({
        kind: "country",
        id: c.code,
        label: c.name + " · " + node.city,
        sub: "Connect WireGuard · " + c.code,
        code: c.code
      })
    }
    if (!q) return list.slice(0, 12)
    const matched = []
    for (let j = 0; j < list.length && matched.length < 14; j++) {
      const item = list[j]
      const hay = (item.label + " " + item.sub + " " + item.id).toLowerCase()
      if (hay.indexOf(q) >= 0) matched.push(item)
    }
    return matched
  }

  function runEntry(entry) {
    if (!entry || !service) return
    if (entry.kind === "country") {
      service.connectTo(entry.id)
    } else if (entry.kind === "profile") {
      service.applyProfile(entry.id, true)
    } else if (entry.id === "hop") {
      service.hopIp()
    } else if (entry.id === "audit") {
      service.runIntegrityAudit(true)
    } else if (entry.id === "lan") {
      service.setSplitLan(!service.splitLan)
    } else if (entry.id === "off") {
      service.disconnect()
    }
    closeRequested()
  }

  Rectangle {
    anchors.fill: parent
    color: Qt.rgba(0, 0, 0, 0.35)

    MouseArea {
      anchors.fill: parent
      onClicked: root.closeRequested()
    }

    BorderSurface {
      anchors.horizontalCenter: parent.horizontalCenter
      y: Style.space(84)
      width: Math.min(Style.space(440), parent.width - Style.space(32))
      implicitHeight: col.implicitHeight + Style.space(20)
      radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(12)) : 0
      color: Commons.Color.popups.background
      borderSpec: Border.flat(root.accent, 1)

      MouseArea { anchors.fill: parent }

      Column {
        id: col
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Style.space(10)
        spacing: Style.space(8)

        TextField {
          id: searchInput
          width: parent.width
          placeholderText: "Jump to country, city, profile, hop, audit, lan, off…"
          foreground: root.fg
          font.family: Style.font.family
          font.pixelSize: Style.font.body
          onTextChanged: {
            root.query = text
            root.selectedIndex = 0
          }
          Component.onCompleted: forceActiveFocus()
          Keys.onEscapePressed: root.closeRequested()
          Keys.onUpPressed: root.selectedIndex = Math.max(0, root.selectedIndex - 1)
          Keys.onDownPressed: root.selectedIndex = Math.min(Math.max(0, root.filteredEntries.length - 1), root.selectedIndex + 1)
          Keys.onReturnPressed: {
            if (root.filteredEntries.length > 0) root.runEntry(root.filteredEntries[root.selectedIndex])
          }
        }

        Text {
          visible: root.filteredEntries.length === 0
          width: parent.width
          text: "No matches"
          textFormat: Text.PlainText
          horizontalAlignment: Text.AlignHCenter
          topPadding: Style.space(10)
          bottomPadding: Style.space(10)
          color: root.dim
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
        }

        ListView {
          width: parent.width
          height: Math.min(Style.space(280), contentHeight)
          clip: true
          model: root.filteredEntries
          currentIndex: root.selectedIndex

          delegate: Rectangle {
            id: palRow
            required property var modelData
            required property int index
            Accessible.role: Accessible.Button
            Accessible.name: modelData.label
            Accessible.onPressAction: root.runEntry(modelData)
            width: ListView.view ? ListView.view.width : 0
            height: Style.space(38)
            radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
            color: palRow.index === root.selectedIndex
              ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.16)
              : "transparent"

            Row {
              anchors.fill: parent
              anchors.leftMargin: Style.space(8)
              anchors.rightMargin: Style.space(8)
              spacing: Style.space(8)

              FlagBadge {
                visible: !!palRow.modelData.code
                countryCode: palRow.modelData.code || "PT"
                flagHeight: 12
                anchors.verticalCenter: parent.verticalCenter
              }

              Column {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - (palRow.modelData.code ? Style.space(26) : 0)
                Text {
                  width: parent.width
                  text: palRow.modelData.label
                  textFormat: Text.PlainText
                  color: root.fg
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                  font.weight: Font.DemiBold
                  elide: Text.ElideRight
                }
                Text {
                  width: parent.width
                  text: palRow.modelData.sub
                  textFormat: Text.PlainText
                  color: root.dim
                  font.family: Style.font.family
                  font.pixelSize: Style.font.caption
                  elide: Text.ElideRight
                }
              }
            }

            MouseArea {
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              onEntered: root.selectedIndex = palRow.index
              onClicked: root.runEntry(palRow.modelData)
            }
          }
        }
      }
    }
  }
}
