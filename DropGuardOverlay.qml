pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Dormant 99.9% of the time (lazy-loaded by Service.qml only on unexpected drop
// or leak audit failure). Never steals keyboard focus.
OverlayWindow {
  id: root

  required property var service
  property var shell: null

  shown: true
  shownLayer: WlrLayer.Overlay
  shownKeyboardFocus: WlrKeyboardFocus.None

  readonly property real topClearance: {
    const sname = root.targetScreen ? root.targetScreen.name : ""
    if (shell && shell.bar && typeof shell.bar.barSizeFor === "function" && sname) {
      return shell.bar.barSizeFor(sname) + Style.space(8)
    }
    return Style.space(40)
  }

  readonly property color fg: Commons.Color.popups.text
  readonly property color amber: "#D97706"

  BorderSurface {
    id: card
    anchors.top: parent.top
    anchors.right: parent.right
    anchors.topMargin: root.topClearance
    anchors.rightMargin: Style.space(14)
    implicitWidth: Math.min(Style.space(360), contentRow.implicitWidth + Style.space(22))
    implicitHeight: contentRow.implicitHeight + Style.space(16)
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(10)) : 0
    color: Commons.Color.popups.background
    borderSpec: Border.flat(root.amber, 1.5)

    Row {
      id: contentRow
      anchors.centerIn: parent
      spacing: Style.space(10)

      Rectangle {
        width: 8
        height: 8
        radius: 4
        anchors.verticalCenter: parent.verticalCenter
        color: root.amber
      }

      Column {
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(2)

        Text {
          text: root.service && root.service.dropGuardTitle ? root.service.dropGuardTitle : "VPN Tunnel Dropped"
          textFormat: Text.PlainText
          color: root.fg
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          font.weight: Font.DemiBold
        }
        Text {
          text: root.service && root.service.dropGuardDetail ? root.service.dropGuardDetail : "Traffic is no longer routed through CyberGhost."
          textFormat: Text.PlainText
          color: Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.70)
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
        }
      }

      Button {
        anchors.verticalCenter: parent.verticalCenter
        text: "Reconnect"
        bordered: true
        foreground: root.amber
        fontSize: Style.font.caption
        horizontalPadding: Style.space(8)
        verticalPadding: Style.space(4)
        onClicked: {
          if (root.service) {
            root.service.dismissDropGuard()
            root.service.connectTo(root.service.country)
          }
        }
      }

      Button {
        anchors.verticalCenter: parent.verticalCenter
        text: "Dismiss"
        foreground: root.fg
        fontSize: Style.font.caption
        horizontalPadding: Style.space(6)
        verticalPadding: Style.space(4)
        onClicked: {
          if (root.service) root.service.dismissDropGuard()
        }
      }
    }
  }
}
