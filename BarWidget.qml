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

  readonly property bool hasRegistry: !!(root.bar && root.bar.shell && typeof root.bar.shell.serviceFor === "function")
  readonly property var singletonService: hasRegistry ? root.bar.shell.serviceFor("miguel.cyberghost") : null
  readonly property var cyberghost: singletonService || fallbackServiceLoader.item
  readonly property var actionService: cyberghost
  readonly property bool reduceMotion: Style.reduceMotion || !!(cyberghost && cyberghost.reduceMotionSetting) || !!setting("reduceMotion", false)
  readonly property bool opened: panelLoader.item ? panelLoader.item.opened : false
  readonly property bool popoutSwitchClosing: panelLoader.item ? panelLoader.item.popoutSwitchClosing : false
  readonly property string barStyle: cyberghost ? cyberghost.barStyle : String(setting("barStyle", "pill"))
  readonly property color accentColor: cyberghost ? cyberghost.resolvedAccent : Commons.Color.accent
  readonly property var formatNumber: typeof Commons.I18n !== "undefined" ? Commons.I18n.formatNumber : null
  readonly property color fgColor: root.bar ? root.bar.barForeground : Commons.Color.foreground

  // The bar lays its own left-click area over the widget: it reads these and calls triggerPress.
  property int heldButtons: Qt.NoButton
  readonly property bool tooltipHovered: mouseArea.containsMouse
  readonly property string tooltipText: cyberghost ? Logic.barTooltip(cyberghost) : ""

  function triggerPress(button) {
    hideTooltip()
    if (button === Qt.LeftButton) togglePanel()
    else if (cyberghost) cyberghost.toggle()
  }
  readonly property var tooltipHost: root.bar
  function showTooltip() {
    if (tooltipHost && typeof tooltipHost.showTooltip === "function") tooltipHost.showTooltip(root, tooltipText)
  }
  function hideTooltip() {
    if (tooltipHost && typeof tooltipHost.hideTooltip === "function") tooltipHost.hideTooltip(root)
  }
  // The bar checks tooltipHovered itself, so ask only once it has changed.
  onTooltipHoveredChanged: tooltipHovered ? showTooltip() : hideTooltip()
  // Follow the state while the pointer rests here, but never reopen over an open panel.
  onTooltipTextChanged: if (tooltipHovered && !opened) showTooltip()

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
  function injectSettings() {
    if (cyberghost && root.settings) cyberghost.settings = root.settings
  }

  // Changes made in one go are written to shell.json once.
  property var unsavedSettings: ({})
  function saveSettings() {
    const next = Object.assign({}, root.settings, root.unsavedSettings)
    root.unsavedSettings = {}
    root.settings = next
    if (root.bar && root.bar.shell && typeof root.bar.shell.updateEntryInline === "function")
      root.bar.shell.updateEntryInline(root.moduleName, next)
  }
  Connections {
    target: root.cyberghost
    function onSettingChanged(key, value) {
      root.unsavedSettings[key] = value
      Qt.callLater(root.saveSettings)
    }
  }

  onBarChanged: injectPanel()
  onCyberghostChanged: injectSettings()
  onSettingsChanged: {
    injectPanel()
    injectSettings()
  }

  // Only for a bar without Omarchy's service registry. With one, the service is
  // merely late: a fallback would start a second daemon and then be torn down.
  Loader {
    id: fallbackServiceLoader
    objectName: "fallbackService"
    active: !!root.bar && !root.hasRegistry
    source: Qt.resolvedUrl("Service.qml")
  }

  // Loaded before the service exists, so an early click or summon is kept.
  Loader {
    id: panelLoader
    visible: false
    Component.onCompleted: setSource(Qt.resolvedUrl("Panel.qml"), {
      bar: root.bar,
      settings: root.settings,
      anchorItem: widgetBtn,
      hostWidget: root
    })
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
      return code + " ↓" + Logic.formatBytes(cyberghost.rxRate, formatNumber).replace(" ", "")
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

    property real pressScale: (mouseArea.pressedButtons | root.heldButtons) ? 0.9 : 1
    Behavior on pressScale {
      enabled: !root.reduceMotion
      NumberAnimation { duration: Style.duration(160); easing.type: Easing.OutCubic }
    }

    // Widest rate at these units, so the bar does not shift every second.
    TextMetrics {
      id: widestRate
      font: barLabel.font
      text: "MM ↓8888.8MB"
    }

    // Horizontal bar layout
    Row {
      id: hRow
      scale: widgetBtn.pressScale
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
        id: barLabel
        objectName: "barLabel"
        width: root.barStyle === "throughput" ? Math.max(implicitWidth, Math.ceil(widestRate.advanceWidth)) : implicitWidth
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
      scale: widgetBtn.pressScale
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
      onClicked: function(mouse) { root.triggerPress(mouse.button) }
    }
  }
}
