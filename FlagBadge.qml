pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import qs.Commons as Commons
import "assets/FlagPaths.js" as FlagPaths

// Crisp 4:3 geometric vector flag badge using Shape.CurveRenderer — zero emoji!
Item {
  id: root

  property string countryCode: "PT"
  property real flagHeight: 14
  property color borderColor: Qt.rgba(Commons.Color.foreground.r, Commons.Color.foreground.g, Commons.Color.foreground.b, 0.20)
  readonly property var spec: FlagPaths.flagFor(countryCode)

  width: Math.round(flagHeight * 4 / 3)
  height: Math.round(flagHeight)
  implicitWidth: width
  implicitHeight: height

  Rectangle {
    id: clipBox
    anchors.fill: parent
    radius: Math.max(2, Math.round(root.height * 0.16))
    color: root.spec.bg || (root.spec.c && root.spec.c.length > 0 ? root.spec.c[0] : "#3B82F6")
    clip: true

    // Horizontal bands
    Column {
      anchors.fill: parent
      visible: root.spec.t === "h" || root.spec.t === "tri"
      Repeater {
        model: (root.spec.t === "h" || root.spec.t === "tri") && root.spec.c ? root.spec.c.length : 0
        delegate: Rectangle {
          required property int index
          readonly property var weights: root.spec.w || null
          width: clipBox.width
          height: weights && weights[index] !== undefined
            ? clipBox.height * weights[index]
            : clipBox.height / Math.max(1, root.spec.c.length)
          color: root.spec.c[index]
        }
      }
    }

    // Vertical bands
    Row {
      anchors.fill: parent
      visible: root.spec.t === "v"
      Repeater {
        model: root.spec.t === "v" && root.spec.c ? root.spec.c.length : 0
        delegate: Rectangle {
          required property int index
          readonly property var weights: root.spec.w || null
          height: clipBox.height
          width: weights && weights[index] !== undefined
            ? clipBox.width * weights[index]
            : clipBox.width / Math.max(1, root.spec.c.length)
          color: root.spec.c[index]
        }
      }
    }

    // Left hoist bar (AE, BY)
    Rectangle {
      visible: !!root.spec.bar
      anchors.left: parent.left
      anchors.top: parent.top
      anchors.bottom: parent.bottom
      width: Math.max(2, Math.round(parent.width * 0.24))
      color: root.spec.bar || "transparent"
    }

    // Canton / stripes (US, GR, MY, AU, NZ, CL, UY, TW, CN)
    Item {
      anchors.fill: parent
      visible: root.spec.t === "canton"

      Column {
        anchors.fill: parent
        visible: !root.spec.split
        Repeater {
          model: 7
          delegate: Rectangle {
            required property int index
            width: clipBox.width
            height: clipBox.height / 7
            color: index % 2 === 0 ? (root.spec.bg || "#B22234") : (root.spec.s || "#FFFFFF")
          }
        }
      }

      Column {
        anchors.fill: parent
        visible: !!root.spec.split
        Rectangle { width: clipBox.width; height: clipBox.height * 0.5; color: root.spec.bg || "#FFFFFF" }
        Rectangle { width: clipBox.width; height: clipBox.height * 0.5; color: root.spec.s || "#D52B1E" }
      }

      Rectangle {
        width: clipBox.width * 0.45
        height: clipBox.height * 0.54
        color: typeof root.spec.c === "string" ? root.spec.c : "#3C3B6E"

        Rectangle {
          visible: !!root.spec.dot
          anchors.centerIn: parent
          width: Math.max(2, Math.round(parent.height * 0.42))
          height: width
          radius: width / 2
          color: root.spec.dot || "#FFFFFF"
        }
      }
    }

    // Nordic / full cross (SE, NO, DK, FI, IS, GE, DO, PA)
    Item {
      anchors.fill: parent
      visible: root.spec.t === "cross"
      readonly property real cx: (root.spec.x !== undefined ? root.spec.x : 0.36) * width
      readonly property real cy: (root.spec.y !== undefined ? root.spec.y : 0.5) * height
      readonly property real thick: Math.max(2, Math.round(height * 0.22))

      Rectangle {
        visible: !!root.spec.altBg
        x: clipBox.width * 0.5
        y: 0
        width: clipBox.width * 0.5
        height: clipBox.height * 0.5
        color: root.spec.altBg || "transparent"
      }
      Rectangle {
        visible: !!root.spec.altBg
        x: 0
        y: clipBox.height * 0.5
        width: clipBox.width * 0.5
        height: clipBox.height * 0.5
        color: root.spec.altBg || "transparent"
      }

      Rectangle {
        x: parent.cx - parent.thick * 0.5
        y: 0
        width: parent.thick
        height: parent.height
        color: root.spec.fg || "#FFFFFF"
      }
      Rectangle {
        x: 0
        y: parent.cy - parent.thick * 0.5
        width: parent.width
        height: parent.thick
        color: root.spec.fg || "#FFFFFF"
      }
      Rectangle {
        visible: !!root.spec.fg2
        x: parent.cx - parent.thick * 0.26
        y: 0
        width: Math.max(1, parent.thick * 0.52)
        height: parent.height
        color: root.spec.fg2 || "transparent"
      }
      Rectangle {
        visible: !!root.spec.fg2
        x: 0
        y: parent.cy - parent.thick * 0.26
        width: parent.width
        height: Math.max(1, parent.thick * 0.52)
        color: root.spec.fg2 || "transparent"
      }
    }

    // Swiss centered plus
    Item {
      anchors.fill: parent
      visible: root.spec.t === "plus"
      Rectangle {
        anchors.centerIn: parent
        width: Math.max(2, Math.round(parent.height * 0.22))
        height: Math.round(parent.height * 0.62)
        color: root.spec.fg || "#FFFFFF"
      }
      Rectangle {
        anchors.centerIn: parent
        width: Math.round(parent.height * 0.62)
        height: Math.max(2, Math.round(parent.height * 0.22))
        color: root.spec.fg || "#FFFFFF"
      }
    }

    // Union Jack (GB) via Shape.CurveRenderer
    Shape {
      anchors.fill: parent
      visible: root.spec.t === "uk"
      Component.onCompleted: {
        if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
          this.preferredRendererType = Shape.CurveRenderer
      }
      transform: Scale { xScale: clipBox.width / 24.0; yScale: clipBox.height / 18.0 }

      ShapePath {
        fillColor: "#012169"
        strokeWidth: 0
        PathSvg { path: "M0 0 H24 V18 H0 Z" }
      }
      ShapePath {
        strokeColor: "#FFFFFF"
        strokeWidth: 3.4
        fillColor: "transparent"
        PathSvg { path: "M0 0 L24 18 M24 0 L0 18" }
      }
      ShapePath {
        strokeColor: "#C8102E"
        strokeWidth: 1.6
        fillColor: "transparent"
        PathSvg { path: "M0 0 L24 18 M24 0 L0 18" }
      }
      ShapePath {
        strokeColor: "#FFFFFF"
        strokeWidth: 5.0
        fillColor: "transparent"
        PathSvg { path: "M12 0 V18 M0 9 H24" }
      }
      ShapePath {
        strokeColor: "#C8102E"
        strokeWidth: 2.8
        fillColor: "transparent"
        PathSvg { path: "M12 0 V18 M0 9 H24" }
      }
    }

    // Hoist triangle (CZ, PH, BS, ZA)
    Shape {
      anchors.fill: parent
      visible: root.spec.t === "tri"
      Component.onCompleted: {
        if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
          this.preferredRendererType = Shape.CurveRenderer
      }
      transform: Scale { xScale: clipBox.width / 24.0; yScale: clipBox.height / 18.0 }

      ShapePath {
        fillColor: root.spec.tri || "#11457E"
        strokeWidth: 0
        PathSvg { path: "M0 0 L11 9 L0 18 Z" }
      }
    }

    // Diamond (BR)
    Shape {
      anchors.fill: parent
      visible: root.spec.t === "diamond"
      Component.onCompleted: {
        if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
          this.preferredRendererType = Shape.CurveRenderer
      }
      transform: Scale { xScale: clipBox.width / 24.0; yScale: clipBox.height / 18.0 }

      ShapePath {
        fillColor: root.spec.fg || "#FFDF00"
        strokeWidth: 0
        PathSvg { path: "M12 2.2 L21.4 9 L12 15.8 L2.6 9 Z" }
      }
    }

    // Diagonal triangle (BA)
    Shape {
      anchors.fill: parent
      visible: root.spec.t === "diag"
      Component.onCompleted: {
        if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
          this.preferredRendererType = Shape.CurveRenderer
      }
      transform: Scale { xScale: clipBox.width / 24.0; yScale: clipBox.height / 18.0 }

      ShapePath {
        fillColor: root.spec.fg || "#FECB00"
        strokeWidth: 0
        PathSvg { path: "M6 0 H19 L19 18 Z" }
      }
    }

    // Center / offset disc (JP, BD, KR, TR, VN, AL, CY, HK, KZ, MK, SA, etc.)
    Rectangle {
      visible: root.spec.t === "disc"
      readonly property real rFrac: root.spec.r !== undefined ? root.spec.r : 0.25
      width: Math.max(3, Math.round(clipBox.height * rFrac * 2))
      height: width
      radius: width / 2
      x: Math.round(clipBox.width * (0.5 + (root.spec.ox || 0)) - width * 0.5)
      y: Math.round((clipBox.height - height) * 0.5)
      color: root.spec.fg || "#BC002D"
    }

    // Emblem / crest dot (PT, ES, BR, CA, AR, IN, MX, etc.)
    Rectangle {
      visible: root.spec.t !== "canton" && root.spec.t !== "disc" && !!root.spec.dot
      width: Math.max(3, Math.round(clipBox.height * 0.30))
      height: width
      radius: width / 2
      x: Math.round(clipBox.width * (root.spec.dotX !== undefined ? root.spec.dotX : 0.5) - width * 0.5)
      y: Math.round((clipBox.height - height) * 0.5)
      color: root.spec.dot || "transparent"
    }
  }

  // Subtle theme-adaptive hairline frame so light flags never dissolve on light themes
  Rectangle {
    anchors.fill: parent
    radius: clipBox.radius
    color: "transparent"
    border.width: 1
    border.color: root.borderColor
  }
}
