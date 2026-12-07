pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root

  property real iconSize: Style.font.icon
  property color color: Commons.Color.foreground
  property color innerColor: Commons.Color.background
  property color badgeColor: Commons.Color.urgent
  property bool active: false
  property bool connecting: false
  property bool warning: false
  property bool reducedMotion: false

  width: Math.round(iconSize * 0.95)
  height: Math.round(iconSize)
  implicitWidth: width
  implicitHeight: height

  opacity: connecting ? 0.65 : (active ? 1.0 : 0.72)

  // Pulse while connecting/disconnecting (respects reducedMotion)
  SequentialAnimation on opacity {
    running: root.connecting && !root.reducedMotion
    loops: Animation.Infinite
    NumberAnimation {
      to: 0.32
      duration: Style.duration(650)
      easing.type: Easing.InOutSine
    }
    NumberAnimation {
      to: 1.0
      duration: Style.duration(650)
      easing.type: Easing.InOutSine
    }
  }

  // GPU CurveRenderer with OddEvenFill: sunglasses and smirk are true
  // transparent negative-space cutouts (zero FBO MSAA, transparent-bar safe).
  Shape {
    id: ghostShape
    anchors.fill: parent
    Component.onCompleted: {
      if (typeof Shape.CurveRenderer === "number" && "preferredRendererType" in this)
        this.preferredRendererType = Shape.CurveRenderer
    }
    asynchronous: false
    transform: Scale {
      xScale: ghostShape.width / 100.0
      yScale: ghostShape.height / 100.0
    }

    ShapePath {
      fillColor: root.color
      strokeWidth: 0
      strokeColor: "transparent"
      fillRule: ShapePath.OddEvenFill

      PathSvg {
        // Outer ghost silhouette (100x100) + inner cutout subpaths (sunglasses visor + smirk)
        path: "M 12 45 C 12 5 30 0 50 0 C 70 0 88 5 88 45 L 88 80 Q 75 100 63 84 Q 50 100 37 84 Q 25 100 12 80 Z "
          + "M 20 33 C 20 29 23 28 28 28 L 41 29 C 45 29 47 32 46 37 L 45 44 C 44 49 40 51 34 51 L 26 50 C 21 49 19 46 19 41 Z "
          + "M 54 37 C 53 32 55 29 59 29 L 72 28 C 77 28 80 29 80 33 L 81 41 C 81 46 79 49 74 50 L 66 51 C 60 51 56 49 55 44 Z "
          + "M 45 33 L 55 33 L 55 38 L 45 38 Z "
          + "M 41 60 C 46 63 54 63 60 59 C 61 58 62 60 61 62 C 55 67 45 67 40 63 C 39 62 40 60 41 60 Z"
      }
    }
  }

  // Warning badge
  BorderSurface {
    visible: root.warning
    width: Math.max(8, parent.width * 0.42)
    height: width
    radius: width / 2
    color: root.badgeColor
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    borderSpec: Border.flat(Commons.Color.popups.background, 1)

    Text {
      anchors.centerIn: parent
      text: "!"
      textFormat: Text.PlainText
      color: Commons.Color.background
      font.family: Style.font.family
      font.pixelSize: Math.max(6, parent.height * 0.7)
      font.bold: true
    }
  }
}
