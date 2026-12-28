import QtQuick

// Process boundary double: tests deliver output and exit signals explicitly
// and can inspect every NDJSON line written to stdin.
Item {
  property var command: []
  property bool running: false
  property QtObject stdout: null
  property QtObject stderr: null
  property var environment: ({})
  property bool stdinEnabled: false
  property var writtenLines: []
  signal started
  signal exited(int exitCode)
  function write(value) {
    // Quickshell documents that write() does nothing while stdin is disabled.
    if (!stdinEnabled) return
    var next = writtenLines.slice()
    next.push(String(value))
    writtenLines = next
  }
  function startDetached() {
  }
  function closeWriteChannel() {
  }
}
