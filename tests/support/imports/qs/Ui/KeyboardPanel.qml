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
  property Item loadedContent: null
  readonly property real loadedContentHeight: loadedContent ? loadedContent.implicitHeight : 0
  visible: open

  function fittedContentWidth(value) { return value }
  function fittedContentHeight(value) { return value }
  function ensureContent() {
    if (content) contentRequested = true
    return loadedContent
  }

  // Qt 6.4 refuses to build a bound component in another file's Loader; createObject works everywhere.
  readonly property bool contentActive: !!content && (open || contentRequested)
  onContentActiveChanged: if (contentActive && !loadedContent) loadedContent = content.createObject(contentHost)

  Item {
    id: contentHost
    width: root.contentWidth
    height: root.contentHeight
  }
}
