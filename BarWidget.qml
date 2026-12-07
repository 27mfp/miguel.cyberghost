pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "ServiceUtils.js" as Logic

// Stateless per-monitor BarWidget binding to singleton Service.qml.
// Supports 4 barStyle modes (icon, pill, throughput, ping) + stacked vertical bar.
Ui.BarWidget {
  id: root
  moduleName: "miguel.cyberghost"

  readonly property var singletonService: root.bar && root.bar.shell && typeof root.bar.shell.serviceFor === "function"
    ? root.bar.shell.serviceFor("miguel.cyberghost")
    : null
  readonly property var cyberghost: singletonService || fallbackServiceLoader.item
  readonly property var actionService: cyberghost
  readonly property bool reduceMotion: Style.reduceMotion || !!(cyberghost && cyberghost.reduceMotionSetting) || !!setting("reduceMotion", false)
  readonly property bool opened: panelLoader.item ? panelLoader.item.opened : false
  readonly property bool popoutSwitchClosing: panelLoader.item ? panelLoader.item.popoutSwitchClosing : false
  readonly property string barStyle: cyberghost ? cyberghost.barStyle : String(setting("barStyle", "pill"))
  readonly property color accentColor: cyberghost ? cyberghost.resolvedAccent : Commons.Color.accent
  readonly property color fgColor: root.bar ? root.bar.barForeground : Commons.Color.foreground

  implicitWidth: widgetBtn.implicitWidth
  implicitHeight: widgetBtn.implicitHeight

  function open() {
    if (panelLoader.item) panelLoader.item.open()
  }
  function close() {
    if (panelLoader.item) panelLoader.item.close()
  }
  function toggle() {
    togglePanel()
  }
  function togglePanel() {
    if (opened) close()
    else open()
  }
  function closeForPopoutSwitch() {
    if (panelLoader.item) panelLoader.item.closeForPopoutSwitch()
  }
  function refresh() {
    if (cyberghost) cyberghost.recheck()
  }

  function injectPanel() {
    var panel = panelLoader.item as Ui.Panel
    if (!panel) return
    panel.bar = root.bar
    panel.settings = root.settings
  }
  onBarChanged: injectPanel()
  onSettingsChanged: {
    injectPanel()
    if (cyberghost && root.settings) cyberghost.settings = root.settings
  }

  // Standalone fallback only when not running under Omarchy's service registry
  Loader {
    id: fallbackServiceLoader
    active: root.singletonService === null
    source: Qt.resolvedUrl("Service.qml")
    onLoaded: {
      const svc = item as Service
      if (svc && root.settings) svc.settings = root.settings
    }
  }

  Loader {
    id: panelLoader
    active: root.cyberghost !== null
    visible: false
    onActiveChanged: {
      if (active) {
        setSource(Qt.resolvedUrl("Panel.qml"), {
          cyberghost: root.cyberghost,
          bar: root.bar,
          settings: root.settings,
          anchorItem: widgetBtn,
          hostWidget: root
        })
      }
    }
    Component.onCompleted: {
      if (active) {
        setSource(Qt.resolvedUrl("Panel.qml"), {
          cyberghost: root.cyberghost,
          bar: root.bar,
          settings: root.settings,
          anchorItem: widgetBtn,
          hostWidget: root
        })
      }
    }
    onLoaded: {
      root.injectPanel()
      Qt.callLater(root.injectPanel)
    }
  }

  readonly property string barLabelText: {
    if (!cyberghost || !cyberghost.connected) return ""
    var code = cyberghost.activeCountry || cyberghost.country || ""
    if (barStyle === "icon") return ""
    if (barStyle === "throughput" && cyberghost.rxRate >= 0) {
      return code + " ↓" + Logic.formatBytes(cyberghost.rxRate).replace(" ", "")
    }
    if (barStyle === "ping") {
      const rtt = cyberghost.countryRtts && cyberghost.countryRtts[code] ? cyberghost.countryRtts[code].rtt_ms : 0
      return rtt > 0 ? (code + " " + rtt + "ms") : code
    }
    return code
  }

  // Click target adapting smoothly to horizontal & vertical Omarchy bars
  Rectangle {
    id: widgetBtn
    anchors.centerIn: parent
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
    color: root.opened || mouseArea.containsMouse
      ? Qt.rgba(root.fgColor.r, root.fgColor.g, root.fgColor.b, 0.12)
      : "transparent"

    implicitWidth: root.vertical
      ? Math.max(Style.space(26), vStack.implicitWidth + Style.space(6))
      : Math.max(Style.space(28), hRow.implicitWidth + Style.space(12))
    implicitHeight: root.vertical
      ? Math.max(Style.space(28), vStack.implicitHeight + Style.space(8))
      : Math.max(Style.space(24), hRow.implicitHeight + Style.space(4))

    // Horizontal bar layout
    Row {
      id: hRow
      visible: !root.vertical
      anchors.centerIn: parent
      spacing: Style.space(5)

      GhostIcon {
        anchors.verticalCenter: parent.verticalCenter
        iconSize: Style.font.icon
        color: (root.cyberghost && root.cyberghost.active) ? root.accentColor : root.fgColor
        active: !!(root.cyberghost && root.cyberghost.active)
        connecting: !!(root.cyberghost && (root.cyberghost.connecting || root.cyberghost.disconnecting))
        reducedMotion: root.reduceMotion
        warning: !!(root.cyberghost && (root.cyberghost.tunnelStale || root.cyberghost.statusUnknown || root.cyberghost.legacyTunnel || !root.cyberghost.setupDone))
      }

      Text {
        visible: root.barLabelText !== ""
        anchors.verticalCenter: parent.verticalCenter
        text: root.barLabelText
        textFormat: Text.PlainText
        color: root.fgColor
        font.family: root.bar ? root.bar.fontFamily : Style.font.family
        font.pixelSize: Style.font.caption
        font.weight: Font.DemiBold
        Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
      }
    }

    // Vertical bar stacked layout ([Ghost] / ES)
    Column {
      id: vStack
      visible: root.vertical
      anchors.centerIn: parent
      spacing: Style.space(2)

      GhostIcon {
        anchors.horizontalCenter: parent.horizontalCenter
        iconSize: Math.max(12, Style.font.icon - 2)
        color: (root.cyberghost && root.cyberghost.active) ? root.accentColor : root.fgColor
        active: !!(root.cyberghost && root.cyberghost.active)
        connecting: !!(root.cyberghost && (root.cyberghost.connecting || root.cyberghost.disconnecting))
        reducedMotion: root.reduceMotion
        warning: !!(root.cyberghost && (root.cyberghost.tunnelStale || root.cyberghost.statusUnknown || root.cyberghost.legacyTunnel || !root.cyberghost.setupDone))
      }

      Text {
        visible: !!(root.cyberghost && root.cyberghost.connected)
        anchors.horizontalCenter: parent.horizontalCenter
        text: root.cyberghost ? (root.cyberghost.activeCountry || root.cyberghost.country) : ""
        textFormat: Text.PlainText
        color: root.fgColor
        font.family: root.bar ? root.bar.fontFamily : Style.font.family
        font.pixelSize: Math.max(9, Style.font.caption - 2)
        font.weight: Font.DemiBold
      }
    }

    MouseArea {
      id: mouseArea
      anchors.fill: parent
      hoverEnabled: true
      acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
      cursorShape: Qt.PointingHandCursor
      onClicked: function(mouse) {
        if (mouse.button === Qt.LeftButton) {
          root.togglePanel()
        } else if (root.cyberghost) {
          root.cyberghost.toggle()
        }
      }
    }
  }
}
