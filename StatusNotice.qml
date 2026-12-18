pragma ComponentBehavior: Bound
import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Translations.js" as Translations

// Compact inline notice shown ONLY when an error, unknown status, stale tunnel,
// or unmanaged tunnel occurs.
Rectangle {
  id: root

  required property var service
  signal relinkRequested()
  readonly property bool offerRelink: !!(service && service.sessionRevoked && service.accountSource === "native"
    && (!service.lastError || service.endpointUnavailable)
    && !service.statusUnknown && !service.legacyTunnel && !service.tunnelStale)
  property color foreground: Commons.Color.foreground
  property string fontFamily: Style.font.family

  readonly property string uiLanguage: typeof Commons.I18n !== "undefined" ? Commons.I18n.language : "en"
  readonly property string message: {
    if (!service) return ""
    if (service.statusUnknown) return service.statusProbeError || Translations.t("notice.unknown", uiLanguage)
    if (service.legacyTunnel) return Translations.t("notice.legacy", uiLanguage)
    if (offerRelink) return Translations.t("notice.revoked", uiLanguage)
    if (service.lastError !== "") return Translations.message(service.lastError, uiLanguage)
    if (service.tunnelStale) return Translations.t("notice.noTraffic", uiLanguage, Math.max(1, Math.floor((service.rxIdleSec || 60) / 60)))
    return ""
  }
  readonly property bool isRecoverable: !!(service && (service.statusUnknown || service.legacyTunnel || service.tunnelStale))
  readonly property bool isDismissable: !offerRelink && !!(service && !service.statusUnknown && !service.legacyTunnel && service.lastError !== "")

  objectName: "statusBanner"
  visible: message !== ""
  implicitHeight: visible ? row.implicitHeight + Style.space(12) : 0
  height: implicitHeight
  radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
  color: Qt.rgba(Commons.Color.urgent.r, Commons.Color.urgent.g, Commons.Color.urgent.b, 0.14)
  border.width: visible ? 1 : 0
  border.color: Qt.rgba(Commons.Color.urgent.r, Commons.Color.urgent.g, Commons.Color.urgent.b, 0.45)

  Row {
    id: row
    visible: root.visible
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.verticalCenter: parent.verticalCenter
    anchors.margins: Style.space(8)
    spacing: Style.space(8)

    Text {
      objectName: "statusNoticeText"
      width: Math.max(40, parent.width - (recheckBtn.visible ? recheckBtn.width + parent.spacing : 0) - (dismissBtn.visible ? dismissBtn.width + parent.spacing : 0))
      anchors.verticalCenter: parent.verticalCenter
      text: root.message
      textFormat: Text.PlainText
      color: root.foreground
      font.family: root.fontFamily
      font.pixelSize: Style.font.caption
      wrapMode: Text.WordWrap
    }

    Button {
      id: recheckBtn
      objectName: "statusRecheck"
      focusable: true
      visible: root.offerRelink || (root.isRecoverable && !root.isDismissable)
      enabled: !(root.service && root.service.busy)
      anchors.verticalCenter: parent.verticalCenter
      text: root.offerRelink ? Translations.t("notice.relink", root.uiLanguage) : "Recheck"
      fontSize: Style.font.caption
      horizontalPadding: Style.space(6)
      verticalPadding: Style.space(3)
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: root.offerRelink ? root.relinkRequested() : root.service.recheck()
    }

    Button {
      id: dismissBtn
      objectName: "dismissNotice"
      focusable: true
      visible: root.isDismissable
      anchors.verticalCenter: parent.verticalCenter
      text: "Dismiss"
      fontSize: Style.font.caption
      horizontalPadding: Style.space(6)
      verticalPadding: Style.space(3)
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: root.service.lastError = ""
    }
  }
}
