pragma ComponentBehavior: Bound
import QtQuick
import qs.Commons
import qs.Commons as Commons

// 4-Pill unprivileged leak integrity strip: Route · IPv6 · DNS ~. · Exit
Item {
  id: root

  property var audit: null
  property bool connected: false
  property string activeCountry: ""
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property string fontFamily: Style.font.family

  signal recheckRequested()

  implicitHeight: Style.space(24)
  height: implicitHeight

  readonly property color dim: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.58)
  readonly property bool hasAudit: connected && audit !== null && audit !== undefined
  readonly property bool routeOk: hasAudit && audit.route ? !!audit.route.ok : false
  readonly property bool ipv6Ok: hasAudit && audit.ipv6 ? !!audit.ipv6.ok : false
  readonly property bool dnsOk: hasAudit && audit.dns ? !!audit.dns.ok : false
  readonly property bool exitChecked: hasAudit && audit.exit
    ? (audit.exit.checked !== undefined ? !!audit.exit.checked : !!audit.exit.country)
    : false
  readonly property bool exitOk: exitChecked && !!audit.exit.ok
  readonly property string exitCode: (exitChecked && audit.exit.country)
    ? audit.exit.country
    : "--"

  Row {
    id: pillRow
    anchors.fill: parent
    spacing: Style.space(6)

    AuditPill {
      width: (pillRow.width - pillRow.spacing * 3) / 4
      label: "Route"
      verified: root.connected && root.routeOk
      failed: root.hasAudit && !root.routeOk
      active: root.connected
      foreground: root.foreground
      accent: root.accent
      fontFamily: root.fontFamily
      onClicked: root.recheckRequested()
    }
    AuditPill {
      width: (pillRow.width - pillRow.spacing * 3) / 4
      label: "IPv6"
      verified: root.connected && root.ipv6Ok
      failed: root.hasAudit && !root.ipv6Ok
      active: root.connected
      foreground: root.foreground
      accent: root.accent
      fontFamily: root.fontFamily
      onClicked: root.recheckRequested()
    }
    AuditPill {
      width: (pillRow.width - pillRow.spacing * 3) / 4
      objectName: "auditPillDns"
      label: root.hasAudit && root.audit.dns && root.audit.dns.mode === "global" ? "DNS global" : "DNS ~."
      verified: root.connected && root.dnsOk
      failed: root.hasAudit && !root.dnsOk
      active: root.connected
      foreground: root.foreground
      accent: root.accent
      fontFamily: root.fontFamily
      onClicked: root.recheckRequested()
    }
    AuditPill {
      objectName: "auditPillExit"
      width: (pillRow.width - pillRow.spacing * 3) / 4
      label: "Exit " + root.exitCode
      verified: root.connected && root.exitChecked && root.exitOk
      failed: root.hasAudit && root.exitChecked && !root.exitOk
      active: root.connected
      foreground: root.foreground
      accent: root.accent
      fontFamily: root.fontFamily
      onClicked: root.recheckRequested()
    }
  }

  component AuditPill: Rectangle {
    id: pill
    property string label: ""
    property bool verified: false
    property bool failed: false
    property bool active: false
    property color foreground: Commons.Color.foreground
    property color accent: Commons.Color.accent
    property string fontFamily: Style.font.family

    signal clicked()

    Accessible.role: Accessible.Button
    Accessible.name: label + (failed ? ": failed" : (verified ? ": verified" : ": not checked"))
    Accessible.onPressAction: pill.clicked()

    height: Style.space(22)
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
    color: failed
      ? Qt.rgba(Commons.Color.urgent.r, Commons.Color.urgent.g, Commons.Color.urgent.b, 0.16)
      : (verified
        ? Qt.rgba(accent.r, accent.g, accent.b, 0.11)
        : Qt.rgba(foreground.r, foreground.g, foreground.b, 0.04))
    border.width: 1
    border.color: failed
      ? Qt.rgba(Commons.Color.urgent.r, Commons.Color.urgent.g, Commons.Color.urgent.b, 0.55)
      : (verified
        ? Qt.rgba(accent.r, accent.g, accent.b, 0.32)
        : Qt.rgba(foreground.r, foreground.g, foreground.b, 0.10))

    Row {
      anchors.centerIn: parent
      spacing: Style.space(4)

      Text {
        text: pill.label
        width: Math.min(implicitWidth, pill.width - Style.space(18))
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 8
        textFormat: Text.PlainText
        color: pill.failed
          ? Commons.Color.urgent
          : (pill.active ? pill.foreground : Qt.rgba(pill.foreground.r, pill.foreground.g, pill.foreground.b, 0.55))
        font.family: pill.fontFamily
        font.pixelSize: Math.max(10, Style.font.caption - 1)
        font.weight: pill.verified || pill.failed ? Font.DemiBold : Font.Normal
        Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
      }
      Text {
        visible: pill.verified || pill.failed
        text: pill.failed ? "!" : "✓"
        textFormat: Text.PlainText
        color: pill.failed
          ? Commons.Color.urgent
          : pill.accent
        font.family: pill.fontFamily
        font.pixelSize: Math.max(10, Style.font.caption - 1)
        font.bold: true
      }
    }

    MouseArea {
      anchors.fill: parent
      cursorShape: Qt.PointingHandCursor
      onClicked: pill.clicked()
    }
  }
}
