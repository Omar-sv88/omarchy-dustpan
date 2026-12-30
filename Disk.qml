pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// What takes up space, one folder at a time. Looking only.
Item {
  id: view

  required property string cli
  required property var strings
  required property color fg
  required property color dim
  required property var human
  signal failed(string message)
  signal noticed(string text)

  property var found: null
  readonly property bool busy: lookProc.running
  readonly property string home: Quickshell.env("HOME")
  readonly property real biggest: found && found.entries.length > 0 ? Math.max(1, found.entries[0].bytes) : 1

  implicitHeight: Style.space(520)

  function load() {
    if (!found) look(home, false)
  }

  function look(path, refresh) {
    if (busy) return
    noticed("")
    var args = ["nice", "-n", "19", cli, "explore", path, "--json"]
    if (refresh) args.push("--refresh")
    lookProc.command = args
    lookProc.running = true
  }

  function short(path) {
    return path === home || path.indexOf(home + "/") === 0 ? "~" + path.slice(home.length) : path
  }

  Process {
    id: lookProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var value = JSON.parse(text)
          if (value.ok === false) { view.failed(value.error); return }
          view.found = value
          list.positionViewAtBeginning()
        } catch (e) { view.failed(view.strings.t("error.disk")) }
      }
    }
  }

  component Label: Text {
    textFormat: Text.PlainText
    color: view.fg
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }
  component Note: Label {
    width: parent ? parent.width : 0
    wrapMode: Text.Wrap
    color: view.dim
    font.pixelSize: Style.font.bodySmall
  }
  component Act: Button {
    foreground: view.fg
    bordered: true
    enabled: !view.busy
  }

  Column {
    id: top
    width: parent.width
    spacing: Style.space(6)

    Row {
      spacing: Style.space(6)
      Act {
        text: view.strings.t("disk.up")
        enabled: !view.busy && view.found !== null && view.found.parent !== null
        onClicked: view.look(view.found.parent, false)
      }
      Act { text: view.strings.t("disk.home"); onClicked: view.look(view.home, false) }
      Act { text: view.strings.t("disk.root"); onClicked: view.look("/", false) }
      // Opens folders only: opening a file could run it.
      Act {
        text: view.strings.t("disk.open")
        enabled: view.found !== null
        onClicked: Quickshell.execDetached(["xdg-open", view.found.path])
      }
      Act {
        text: view.strings.t("disk.refresh")
        enabled: !view.busy && view.found !== null
        onClicked: view.look(view.found.path, true)
      }
    }
    Label {
      width: parent.width
      elide: Text.ElideMiddle
      font.bold: true
      text: view.found ? view.short(view.found.path) : ""
    }
    Note {
      text: {
        if (view.busy) return view.strings.t("disk.measuring")
        if (!view.found) return ""
        var size = view.human(view.found.bytes)
        if (view.found.partial) size = view.strings.t("disk.atLeast").arg(size)
        return view.strings.t("disk.summary").arg(size).arg(view.human(view.found.freeBytes))
                                             .arg(view.human(view.found.totalBytes))
      }
    }
  }

  ListView {
    id: list
    anchors.top: top.bottom
    anchors.topMargin: Style.space(8)
    anchors.bottom: parent.bottom
    width: parent.width
    clip: true
    spacing: Style.space(4)
    opacity: view.busy ? 0.4 : 1
    model: view.found ? view.found.entries : []

    delegate: Item {
      id: row
      required property var modelData
      readonly property bool opens: modelData.kind === "dir" || modelData.kind === "volume"
      width: list.width
      height: name.implicitHeight + bar.height + Style.space(3)

      Label {
        id: name
        anchors.left: parent.left
        anchors.right: size.left
        anchors.rightMargin: Style.space(8)
        elide: Text.ElideMiddle
        font.pixelSize: Style.font.bodySmall
        text: (row.opens ? "󰉋  " : "󰈔  ") + row.modelData.name
      }
      Label {
        id: size
        anchors.right: parent.right
        color: view.dim
        font.pixelSize: Style.font.bodySmall
        text: row.modelData.bytes < 0 ? view.strings.t("disk.volume")
          : (row.modelData.partial ? "≥ " : "") + view.human(row.modelData.bytes)
      }
      Rectangle {
        id: bar
        anchors.top: name.bottom
        anchors.topMargin: Style.space(2)
        width: parent.width * Math.max(0, row.modelData.bytes) / view.biggest
        height: Style.space(2)
        color: Commons.Color.accent
      }
      MouseArea {
        anchors.fill: parent
        enabled: row.opens
        onClicked: view.look(row.modelData.path, false)
      }
    }

    footer: Column {
      width: list.width
      topPadding: Style.space(8)
      spacing: Style.space(4)
      Note {
        visible: view.found !== null && view.found.more.count > 0
        text: view.found ? view.strings.t("disk.more").arg(view.found.more.count)
                                                       .arg(view.human(view.found.more.bytes)) : ""
      }
      Note { text: view.strings.t("disk.note") }
    }
  }
}
