// Host-boundary double for qs.Ui.PanelKeyCatcher: the panel key dispatcher.
import QtQuick

Item {
  property bool blocked: false
  property bool reorderable: false
  property bool reorderableSideways: false
  property bool shiftHeld: false
  default property alias contentItem: holder.data

  signal moveRequested(int dx, int dy)
  signal reorderRequested(int dy)
  signal reorderSidewaysRequested(int dx)
  signal activateRequested(int modifiers)
  signal returnRequested()
  signal closeRequested()
  signal deleteRequested()
  signal tabRequested(int direction)
  signal textKey(string text, int modifiers)

  Item { id: holder }
}
