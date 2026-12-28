// Host-boundary double for qs.Ui.KeyboardPanel: the layer-shell popup card.
import QtQuick

Item {
  id: root
  objectName: "keyboardPanel"
  property Item anchorItem: null
  property var owner: null
  property var bar: null
  property bool open: false
  property var focusTarget: null
  property real contentWidth: 0
  property real contentHeight: 0
  property real drawnHeight: contentHeight
  // Built on first open and then kept, as the host does.
  property Component content: null
  property bool contentRequested: false
  readonly property Item loadedContent: contentLoader.item
  readonly property real loadedContentHeight: contentLoader.item ? contentLoader.item.implicitHeight : 0
  visible: open

  function fittedContentWidth(value) { return value }
  function fittedContentHeight(value) { return value }
  function ensureContent() {
    if (content) contentRequested = true
    return contentLoader.item
  }

  Loader {
    id: contentLoader
    width: root.contentWidth
    height: root.contentHeight
    active: !!root.content && (root.open || root.contentRequested)
    sourceComponent: root.content
  }
}
