import QtQuick
import QtQuick.Shapes

// The Dustpan mark, drawn so it takes whatever colour it is given.
// The paths are the ones in assets/; a test keeps them equal.
Shape {
  id: root
  property color color: "white"
  // Fewer, bolder details for bar sizes.
  property bool small: false

  implicitWidth: 24
  implicitHeight: 24
  preferredRendererType: Shape.CurveRenderer

  ShapePath {
    strokeColor: "transparent"
    strokeWidth: 0
    fillColor: root.color
    fillRule: ShapePath.OddEvenFill
    scale: Qt.size(root.width / 24, root.height / 24)
    PathSvg {
      path: root.small
        ? "M2.2 21.6 a1.1 1.1 0 0 1 -.4 -2.1 L11.8 14.6 C12.2 13 13.3 12 14.8 12 L17 4 a2 2 0 0 1 3.9 1 L18.6 13.2 C20.6 14.7 21.8 17 21.8 19.6 a2 2 0 0 1 -2 2 Z M2 10.8 h5 v5 h-5 Z M8.4 5.6 h4.2 v4.2 h-4.2 Z"
        : "M2.2 21.6 a1 1 0 0 1 -.4 -1.9 L12.6 14.6 C13 12.9 14.1 12.2 15.4 12.5 L18.3 4.6 a2.4 2.4 0 1 1 2 .7 L17.4 13.2 C19.7 14.6 21.2 17 21.2 19.8 a1.8 1.8 0 0 1 -1.8 1.8 Z M20 2 a1 1 0 1 0 .01 0 Z M2.4 12.4 h4 v4 h-4 Z M8.2 8.6 h3 v3 h-3 Z M3 5.6 h2.2 v2.2 h-2.2 Z"
    }
  }
}
