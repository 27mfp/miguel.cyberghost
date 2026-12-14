// Host-boundary double for qs.Ui.KeyboardPanel: the layer-shell popup card.
import QtQuick

Item {
  property Item anchorItem: null
  property var owner: null
  property var bar: null
  property bool open: false
  property var focusTarget: null
  property real contentWidth: 0
  property real contentHeight: 0
  property real drawnHeight: contentHeight
  property var loadedContent: null
  property real loadedContentHeight: contentHeight
  visible: open
  property var content: null

  function fittedContentWidth(value) { return value }
  function fittedContentHeight(value) { return value }
  function ensureContent() {}

}
