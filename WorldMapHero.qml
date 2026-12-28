pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Countries.js" as Countries
import "Translations.js" as Translations
import "assets/WorldMapPaths.js" as WorldMap

// Interactive vector world map hero rendered via Shape.CurveRenderer in 3 ShapePaths:
//   1. Merged Natural Earth 110m world landmasses
//   2. Curved Bezier tunnel arc (origin -> active exit)
//   3. Hover & active highlight pin halos
Item {
  id: root

  property var service: null
  property string uiLanguage: "en"
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property string fontFamily: Style.font.family
  property bool reduceMotion: false

  signal countryClicked(string code)

  implicitHeight: Style.space(142)
  height: implicitHeight

  readonly property bool connected: !!(service && service.connected && !service.statusUnknown)
  readonly property bool connecting: !!(service && (service.connecting || service.disconnecting))
  readonly property string activeCode: connected && service.activeCountry ? service.activeCountry : (service ? service.country : "PT")
  readonly property string originCode: (service && service.homeCountry) ? service.homeCountry : "PT"
  readonly property var destNode: WorldMap.nodeFor(activeCode)
  readonly property var origNode: WorldMap.nodeFor(originCode)

  // Clicks are ignored while an operation runs, so the map must not look clickable.
  readonly property bool interactive: !!service && !service.busy && !service.statusUnknown
  onInteractiveChanged: if (!interactive) hoveredCode = ""

  property string hoveredCode: ""
  readonly property var hoverNode: hoveredCode ? WorldMap.nodeFor(hoveredCode) : null

  // Scale factors preserving 1000:420 aspect inside the hero surface
  readonly property real padX: Style.space(8)
  readonly property real padY: Style.space(6)
  readonly property real availW: Math.max(10, width - padX * 2)
  readonly property real availH: Math.max(10, height - padY * 2)
  readonly property real mapScale: Math.min(availW / WorldMap.mapWidth, availH / WorldMap.mapHeight)
  readonly property real offsetX: (width - WorldMap.mapWidth * mapScale) * 0.5
  readonly property real offsetY: (height - WorldMap.mapHeight * mapScale) * 0.5

  function mapToViewX(nx) { return offsetX + nx * mapScale }
  function mapToViewY(ny) { return offsetY + ny * mapScale }

  readonly property real destViewX: mapToViewX(destNode.x)
  readonly property real destViewY: mapToViewY(destNode.y)
  readonly property real origViewX: mapToViewX(origNode.x)
  readonly property real origViewY: mapToViewY(origNode.y)

  readonly property string activeServerShort: {
    if (!service || service.hideDetails || !service.activeServer) return ""
    var m = String(service.activeServer).match(/-s\d+-i(\d+)$/)
    var rack = m ? "#" + Number(m[1]) : ""
    return activeCode + rack
  }

  readonly property string destNodeName: service ? Countries.countryName(service.country) : ""

  readonly property string statusPillText: {
    if (service && service.statusUnknown) return Translations.t("switch.unknown", uiLanguage)
    if (service && service.cancelling) return Translations.t("switch.cancelling", uiLanguage)
    if (connecting) {
      if (service.disconnecting) return Translations.t("status.disconnecting", uiLanguage)
      return Translations.t("status.connectingTo", uiLanguage, destNodeName)
    }
    var city = (connected && service && service.publicCity && !service.hideDetails)
      ? service.publicCity
      : destNode.city
    if (!connected) {
      return city + " · " + Translations.t("status.off", uiLanguage)
    }
    var parts = [city]
    if (activeServerShort) parts.push(activeServerShort)
    var rtt = service && service.countryRtts && service.countryRtts[activeCode]
      ? service.countryRtts[activeCode].rtt_ms : 0
    if (rtt > 0) parts.push(rtt + "ms")
    return parts.join(" · ")
  }

  // Subtle recessed instrument canvas
  Rectangle {
    id: frame
    anchors.fill: parent
    radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(10)) : 0
    color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.045)
    border.width: 1
    border.color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.11)
    clip: true

    // Subtle equirectangular graticule hairlines (equator + prime meridian)
    Rectangle {
      x: 0
      y: Math.round(root.mapToViewY(240.5))
      width: parent.width
      height: 1
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.045)
    }
    Rectangle {
      x: Math.round(root.mapToViewX(485.5))
      y: 0
      width: 1
      height: parent.height
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.045)
    }

    // GPU Shape.CurveRenderer — 3 ShapePaths total (land + route arc + hover/active halo)
    Shape {
      id: mapShape
      x: root.offsetX
      y: root.offsetY
      width: WorldMap.mapWidth
      height: WorldMap.mapHeight
      Component.onCompleted: {
        if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
          this.preferredRendererType = Shape.CurveRenderer
      }
      transformOrigin: Item.TopLeft
      scale: root.mapScale

      // ShapePath 1: Merged world landmass outlines
      ShapePath {
        fillColor: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.17)
        strokeColor: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.28)
        strokeWidth: 1.2
        joinStyle: ShapePath.RoundJoin
        PathSvg {
          path: WorldMap.worldLandPath
        }
      }

      // ShapePath 2: Curved Bezier tunnel arc (origin -> exit) when connected
      ShapePath {
        fillColor: "transparent"
        strokeColor: root.connected
          ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.85)
          : "transparent"
        strokeWidth: root.connected ? 3.2 : 0
        capStyle: ShapePath.RoundCap
        PathSvg {
          path: root.connected && root.originCode !== root.activeCode
            ? WorldMap.arcPath(root.origNode.x, root.origNode.y, root.destNode.x, root.destNode.y)
            : ""
        }
      }

      // ShapePath 3: Hover halo + active destination beacon ring
      ShapePath {
        fillColor: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, root.connected ? 0.28 : 0.16)
        strokeColor: root.hoveredCode ? Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.45) : "transparent"
        strokeWidth: 1.5
        PathSvg {
          path: WorldMap.circlePath(root.destNode.x, root.destNode.y, root.connected ? 18 : 13)
            + (root.hoverNode && root.hoveredCode !== root.activeCode
              ? " " + WorldMap.circlePath(root.hoverNode.x, root.hoverNode.y, 13)
              : "")
        }
      }
    }

    // Subtle hub dots for quick visual landmarks (featured countries)
    Repeater {
      model: WorldMap.featuredCodes
      delegate: Rectangle {
        required property string modelData
        readonly property var n: WorldMap.nodeFor(modelData)
        readonly property bool isDest: modelData === root.activeCode
        readonly property bool isHover: modelData === root.hoveredCode
        x: Math.round(root.mapToViewX(n.x) - width * 0.5)
        y: Math.round(root.mapToViewY(n.y) - height * 0.5)
        width: isDest ? 6 : (isHover ? 5 : 3)
        height: width
        radius: width * 0.5
        color: isDest
          ? root.accent
          : (isHover ? root.foreground : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.36))
      }
    }

    // Origin dot when connected to a different country
    Rectangle {
      visible: root.connected && root.originCode !== root.activeCode
      x: Math.round(root.origViewX - width * 0.5)
      y: Math.round(root.origViewY - height * 0.5)
      width: 5
      height: 5
      radius: 2.5
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.72)
    }

    // Animated sonar pulse ring around active exit node (static when reduceMotion)
    Rectangle {
      id: pulseRing
      visible: root.connected || root.connecting
      x: Math.round(root.destViewX - width * 0.5)
      y: Math.round(root.destViewY - height * 0.5)
      width: 16
      height: 16
      radius: 8
      color: "transparent"
      border.width: 1.5
      border.color: root.accent
      opacity: root.reduceMotion ? 0.55 : 0.8

      SequentialAnimation {
        running: (root.connected || root.connecting) && !root.reduceMotion
        loops: Animation.Infinite
        ParallelAnimation {
          NumberAnimation { target: pulseRing; property: "scale"; from: 0.7; to: 1.8; duration: Style.duration(1600); easing.type: Easing.OutCubic }
          NumberAnimation { target: pulseRing; property: "opacity"; from: 0.85; to: 0.0; duration: Style.duration(1600); easing.type: Easing.OutCubic }
        }
        PauseAnimation { duration: Style.duration(400) }
      }
    }

    // Core exit beacon dot
    Rectangle {
      x: Math.round(root.destViewX - width * 0.5)
      y: Math.round(root.destViewY - height * 0.5)
      width: 7
      height: 7
      radius: 3.5
      color: root.connected ? root.accent : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.65)
      border.width: 1
      border.color: Commons.Color.popups.background
    }

    // Hover preview tooltip pill
    Rectangle {
      visible: root.hoveredCode !== "" && root.hoverNode !== null
      readonly property real rawX: root.hoverNode ? root.mapToViewX(root.hoverNode.x) - width * 0.5 : 0
      readonly property real rawY: root.hoverNode ? root.mapToViewY(root.hoverNode.y) - height - 8 : 0
      x: Math.max(Style.space(6), Math.min(frame.width - width - Style.space(6), rawX))
      y: Math.max(Style.space(6), rawY)
      width: hoverRow.implicitWidth + Style.space(12)
      height: hoverRow.implicitHeight + Style.space(6)
      radius: height * 0.5
      color: Commons.Color.popups.background
      border.width: 1
      border.color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.22)

      Row {
        id: hoverRow
        anchors.centerIn: parent
        spacing: Style.space(5)
        FlagBadge {
          countryCode: root.hoveredCode || "PT"
          flagHeight: 10
          anchors.verticalCenter: parent.verticalCenter
        }
        Text {
          readonly property string cname: root.hoveredCode ? Countries.countryName(root.hoveredCode) : ""
          readonly property int rtt: root.service && root.service.countryRtts && root.service.countryRtts[root.hoveredCode]
            ? root.service.countryRtts[root.hoveredCode].rtt_ms : 0
          text: (root.hoverNode ? root.hoverNode.city + " · " : "") + cname + (rtt > 0 ? " · " + rtt + "ms" : "")
          textFormat: Text.PlainText
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
          anchors.verticalCenter: parent.verticalCenter
        }
      }
    }

    // Floating bottom-left status pill (saves 32px of vertical height!)
    Rectangle {
      id: statusPill
      objectName: "mapStatusPill"
      anchors.left: parent.left
      anchors.bottom: parent.bottom
      anchors.margins: Style.space(8)
      width: Math.min(frame.width - Style.space(16), pillRow.implicitWidth + Style.space(14))
      height: Style.space(24)
      radius: height * 0.5
      color: Qt.rgba(Commons.Color.popups.background.r, Commons.Color.popups.background.g, Commons.Color.popups.background.b, 0.88)
      border.width: 1
      border.color: root.connected
        ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.42)
        : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.16)

      Row {
        id: pillRow
        anchors.centerIn: parent
        spacing: Style.space(6)

        Rectangle {
          width: 6
          height: 6
          radius: 3
          anchors.verticalCenter: parent.verticalCenter
          color: root.connected ? root.accent : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.42)
        }

        FlagBadge {
          countryCode: root.activeCode
          flagHeight: 11
          anchors.verticalCenter: parent.verticalCenter
        }

        Text {
          objectName: "mapStatusText"
          text: root.statusPillText
          textFormat: Text.PlainText
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.weight: Font.DemiBold
          Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
          elide: Text.ElideRight
          anchors.verticalCenter: parent.verticalCenter
        }
      }
    }

    // Interactive click-to-connect + hover country detector
    MouseArea {
      anchors.fill: parent
      enabled: root.interactive
      hoverEnabled: true
      cursorShape: root.hoveredCode ? Qt.PointingHandCursor : Qt.ArrowCursor

      onPositionChanged: function(mouse) {
        var nx = (mouse.x - root.offsetX) / root.mapScale
        var ny = (mouse.y - root.offsetY) / root.mapScale
        root.hoveredCode = WorldMap.nearestCountry(nx, ny, 48)
      }
      onExited: root.hoveredCode = ""
      onClicked: function(mouse) {
        var nx = (mouse.x - root.offsetX) / root.mapScale
        var ny = (mouse.y - root.offsetY) / root.mapScale
        var picked = WorldMap.nearestCountry(nx, ny, 48)
        if (picked) {
          root.countryClicked(picked)
        }
      }
    }
  }
}
