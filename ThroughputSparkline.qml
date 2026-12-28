pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons
import "ServiceUtils.js" as Logic

// 1 Hz dual-channel GPU CurveRenderer throughput sparkline (RX accent + TX urgent/rose).
// Collapses cleanly to 0 height when disconnected.
Item {
  id: root

  property bool active: false
  property var rxHistory: []
  property var txHistory: []
  property real rxRate: -1
  property real txRate: -1
  property real rxBytes: -1
  property real txBytes: -1
  property color foreground: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property color uploadColor: Commons.Color.urgent
  property string fontFamily: Style.font.family

  visible: active
  implicitHeight: active ? Style.space(58) : 0
  height: implicitHeight

  readonly property var formatNumber: typeof Commons.I18n !== "undefined" ? Commons.I18n.formatNumber : null
  readonly property color dim: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.62)

  function maxPeak() {
    let peak = 64 * 1024 // 64 KB/s floor so idle noise stays calm near the bottom
    const rx = rxHistory || []
    const tx = txHistory || []
    for (let i = 0; i < rx.length; i++) {
      if (rx[i] > peak) peak = rx[i]
    }
    for (let j = 0; j < tx.length; j++) {
      if (tx[j] > peak) peak = tx[j]
    }
    return peak * 1.12
  }

  function buildLinePath(series, w, h, closeArea, isUpload) {
    const data = series || []
    if (w <= 4 || h <= 4) return ""
    const n = Math.max(2, data.length)
    let peak = maxPeak()
    if (isUpload) {
      let txPeak = 64 * 1024
      for (let k = 0; k < data.length; k++) {
        if (data[k] > txPeak) txPeak = data[k]
      }
      // Keep upload line gently scaled (max 42% of chart height) so typical
      // asymmetric upload traffic stays readable instead of flat on the floor.
      peak = Math.max(txPeak * 2.4, 128 * 1024)
    }
    const step = w / (n - 1)
    const parts = []
    for (let i = 0; i < n; i++) {
      const val = i < data.length ? Math.max(0, Number(data[i]) || 0) : 0
      const x = (i * step).toFixed(1)
      const y = (h - 2 - (Math.min(1, val / peak) * (h - 5))).toFixed(1)
      parts.push((i === 0 ? "M" : "L") + x + " " + y)
    }
    if (closeArea) {
      parts.push("L" + w.toFixed(1) + " " + h.toFixed(1))
      parts.push("L0 " + h.toFixed(1) + " Z")
    }
    return parts.join(" ")
  }

  Column {
    anchors.fill: parent
    spacing: Style.space(4)

    // Tabular live rates + session totals row
    Item {
      width: parent.width
      height: Style.space(16)

      Row {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(4)

        Text {
          text: "↓"
          textFormat: Text.PlainText
          color: root.accent
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.bold: true
        }
        Text {
          objectName: "sparkRxRate"
          text: Logic.formatRate(root.rxRate, root.formatNumber)
          textFormat: Text.PlainText
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.weight: Font.DemiBold
          Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
        }
        Text {
          visible: root.rxBytes >= 0
          text: "(" + Logic.formatBytes(root.rxBytes, root.formatNumber) + ")"
          textFormat: Text.PlainText
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
        }
      }

      Row {
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(4)

        Text {
          text: "↑"
          textFormat: Text.PlainText
          color: root.uploadColor
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.bold: true
        }
        Text {
          objectName: "sparkTxRate"
          text: Logic.formatRate(root.txRate, root.formatNumber)
          textFormat: Text.PlainText
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.weight: Font.DemiBold
          Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
        }
        Text {
          visible: root.txBytes >= 0
          text: "(" + Logic.formatBytes(root.txBytes, root.formatNumber) + ")"
          textFormat: Text.PlainText
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          Component.onCompleted: { if ("features" in font) font.features = ({ "tnum": 1 }) }
        }
      }
    }

    // Dual-channel CurveRenderer waveform surface
    Rectangle {
      id: chartBox
      width: parent.width
      height: Math.max(24, parent.height - Style.space(20))
      radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(6)) : 0
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.04)
      border.width: 1
      border.color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.09)
      clip: true

      // Midline reference hairline
      Rectangle {
        x: 0
        y: Math.round(parent.height * 0.5)
        width: parent.width
        height: 1
        color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.05)
      }

      Shape {
        id: sparkShape
        anchors.fill: parent
        Component.onCompleted: {
          if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
            this.preferredRendererType = Shape.CurveRenderer
        }

        // RX translucent area fill
        ShapePath {
          fillColor: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.16)
          strokeWidth: 0
          strokeColor: "transparent"
          PathSvg {
            path: root.buildLinePath(root.rxHistory, sparkShape.width, sparkShape.height, true, false)
          }
        }

        // RX stroke
        ShapePath {
          fillColor: "transparent"
          strokeColor: root.accent
          strokeWidth: 1.6
          joinStyle: ShapePath.RoundJoin
          capStyle: ShapePath.RoundCap
          PathSvg {
            path: root.buildLinePath(root.rxHistory, sparkShape.width, sparkShape.height, false, false)
          }
        }

        // TX stroke
        ShapePath {
          fillColor: "transparent"
          strokeColor: Qt.rgba(root.uploadColor.r, root.uploadColor.g, root.uploadColor.b, 0.88)
          strokeWidth: 1.3
          joinStyle: ShapePath.RoundJoin
          capStyle: ShapePath.RoundCap
          PathSvg {
            path: root.buildLinePath(root.txHistory, sparkShape.width, sparkShape.height, false, true)
          }
        }
      }
    }
  }
}
