pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import QtQuick.Controls as QQC
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Responsive KeyboardPanel (420px preferred, adapts cleanly down to 320px).
// Notifies Service.qml on open/close so sysfs telemetry runs at 1Hz ONLY while open!
Panel {
  id: root
  moduleName: "miguel.cyberghost"
  ipcTarget: "miguel.cyberghost"
  manageIpc: false

  // The service is injected by the bar as `cyberghost`, but the popup is built
  // with Loader.setSource(), whose properties are a one-off snapshot: when the
  // panel loads before the singleton service exists, its cyberghost stays null
  // and KeyboardPanel's `open` never becomes true, leaving the bar icon inert.
  // Derive it from the host bar instead, so it appears whenever bar/shell do.
  property var cyberghost: null
  Binding {
    target: root
    property: "cyberghost"
    // Strictly boolean: a bar without a service registry must not leave `when`
    // holding undefined, which Qt would keep as the previous value.
    when: !!root.bar && !!root.bar.shell && typeof root.bar.shell.serviceFor === "function"
    value: root.bar && root.bar.shell && typeof root.bar.shell.serviceFor === "function"
      ? root.bar.shell.serviceFor("miguel.cyberghost")
      : null
  }
  property var anchorItem: null
  property var hostWidget: null
  property real preferredContentWidth: 420
  property real maximumContentHeight: 620
  readonly property var barIdentity: hostWidget || root
  readonly property color foreground: bar ? bar.barForeground : Commons.Color.foreground
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property bool reduceMotion: Style.reduceMotion || !!(cyberghost && cyberghost.reduceMotionSetting) || !!setting("reduceMotion", false)
  readonly property var visualContent: panel.loadedContent

  function switchPanel(direction) {
    return bar && typeof bar.switchPanelFrom === "function" ? bar.switchPanelFrom(barIdentity, direction) : false
  }

  function handleShortcut(event) {
    if (!cyberghost || !cyberghost.setupDone)
      return false
    const key = (event.text || "").toLowerCase()
    if (key === "t" && (cyberghost.connecting || (!cyberghost.busy && !cyberghost.statusUnknown))) {
      cyberghost.toggle()
      return true
    }
    if (key === "/" && visualContent && visualContent.dashboard) {
      visualContent.dashboard.openCountrySearch()
      return true
    }
    if (key === "n" && cyberghost.connected && !cyberghost.busy) {
      cyberghost.hopIp()
      return true
    }
    if (key === "c" && visualContent && visualContent.dashboard) {
      visualContent.dashboard.copyIp()
      return true
    }
    if (key === "h") {
      cyberghost.setHideDetails(!cyberghost.hideDetails)
      return true
    }
    if (key === "r") {
      cyberghost.recheck()
      return true
    }
    return false
  }

  function cleanupTransientState() {
    const dashboard = visualContent && visualContent.dashboard
    if (!dashboard) return
    dashboard.closePopups()
    dashboard.clearPassword()
  }

  onOpenedChanged: {
    if (cyberghost && typeof cyberghost.setPanelOpen === "function") {
      cyberghost.setPanelOpen(root.opened)
    }
    if (root.opened && cyberghost) {
      panel.ensureContent()
      cyberghost.recheck()
    } else if (!root.opened) {
      cleanupTransientState()
    }
  }
  Component.onDestruction: {
    if (cyberghost && typeof cyberghost.setPanelOpen === "function") {
      cyberghost.setPanelOpen(false)
    }
    cleanupTransientState()
  }

  function close() {
    cleanupTransientState()
    root.controller.hide()
  }

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened && root.cyberghost !== null
    focusTarget: root.visualContent ? (!root.cyberghost || !root.cyberghost.setupDone ? root.visualContent.dashboard.setupFocusTarget : root.visualContent.scroll) : null
    contentWidth: panel.fittedContentWidth(Style.space(root.preferredContentWidth))
    contentHeight: panel.fittedContentHeight(Math.min(panel.loadedContentHeight, Style.space(root.maximumContentHeight)))

    content: PanelKeyCatcher {
      property alias dashboard: dash
      property alias scroll: viewport
      implicitHeight: dash.implicitHeight
      anchors.fill: parent
      focus: false
      blocked: true
      onCloseRequested: root.close()

      Flickable {
        id: viewport
        objectName: "vpnPanelViewport"
        anchors.fill: parent
        contentWidth: width
        contentHeight: dash.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height
        clip: true
        QQC.ScrollBar.vertical: QQC.ScrollBar { policy: QQC.ScrollBar.AsNeeded }

        Connections {
          target: viewport.Window.window
          function onActiveFocusItemChanged() {
            const item = viewport.Window.window.activeFocusItem
            if (!item || !viewport.interactive) return
            let ancestor = item
            while (ancestor && ancestor !== dash) ancestor = ancestor.parent
            if (!ancestor) return
            const top = item.mapToItem(dash, 0, 0).y
            const bottom = top + item.height
            if (top < viewport.contentY) viewport.contentY = Math.max(0, top - Style.space(8))
            else if (bottom > viewport.contentY + viewport.height)
              viewport.contentY = Math.min(viewport.contentHeight - viewport.height, bottom - viewport.height + Style.space(8))
          }
        }

        Keys.priority: Keys.BeforeItem
        Keys.onPressed: function(event) {
          if (dash.popupOpen) return
          if (viewport.activeFocus && (event.modifiers & Qt.ControlModifier)
              && (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab)) {
            const direction = (event.modifiers & Qt.ShiftModifier) || event.key === Qt.Key_Backtab ? -1 : 1
            if (root.switchPanel(direction)) {
              event.accepted = true
              return
            }
          }
          if (event.key === Qt.Key_Escape) {
            if (!dash.goBack()) root.close()
            event.accepted = true
          } else if (viewport.activeFocus && root.handleShortcut(event)) {
            event.accepted = true
          }
        }

        VpnDashboard {
          id: dash
          objectName: "vpnPanelContent"
          width: viewport.width
          service: root.cyberghost
          foreground: root.foreground
          fontFamily: root.fontFamily
          reduceMotion: root.reduceMotion
          onToggleRequested: root.cyberghost.toggle()
        }
      }
    }
  }
}
