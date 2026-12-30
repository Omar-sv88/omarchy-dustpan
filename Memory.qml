pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// RAM per app, closing them, and processes that are stuck.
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
  property var stuck: []
  property string openId: ""
  property bool confirming: false
  readonly property bool busy: listProc.running || quitProc.running

  implicitHeight: list.contentHeight

  function load() {
    openId = ""
    confirming = false
    refresh()
  }

  function refresh() {
    if (!listProc.running) listProc.running = true
    if (!healthProc.running) healthProc.running = true
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      if (value.ok === false) { failed(value.error); return null }
      return value
    } catch (e) {
      failed(strings.t("error.memory"))
      return null
    }
  }

  function quit(id, force) {
    if (busy) return
    if (force && !confirming) { confirming = true; return }
    confirming = false
    openId = ""
    quitProc.command = force ? [cli, "quit", id, "--force", "--yes", "--json"] : [cli, "quit", id, "--json"]
    quitProc.running = true
  }

  Process {
    id: listProc
    command: [view.cli, "memory", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.found = value }
    }
  }
  Process {
    id: healthProc
    command: [view.cli, "health", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.stuck = value.stuck }
    }
  }
  Process {
    id: quitProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var value = view.parse(text)
        if (!value) return
        view.noticed(view.strings.t("memory.asked").arg(value.app))
        later.restart()
      }
    }
  }
  // An app takes a moment to go.
  Timer { id: later; interval: 1500; onTriggered: view.refresh() }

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

  ListView {
    id: list
    anchors.fill: parent
    clip: true
    spacing: Style.space(6)
    model: view.found ? view.found.apps : []

    header: Note {
      width: list.width
      bottomPadding: Style.space(8)
      text: view.found ? view.strings.t("memory.summary").arg(view.human(view.found.availableBytes))
                                                         .arg(view.human(view.found.totalBytes)) : ""
    }

    delegate: Column {
      id: entry
      required property var modelData
      readonly property bool isOpen: view.openId === modelData.id
      width: list.width
      spacing: Style.space(4)

      Item {
        width: parent.width
        height: names.implicitHeight

        Column {
          id: names
          anchors.left: parent.left
          anchors.right: size.left
          anchors.rightMargin: Style.space(8)

          Label { width: parent.width; elide: Text.ElideRight; text: entry.modelData.name }
          Note {
            visible: text !== ""
            font.pixelSize: Style.font.caption
            text: entry.modelData.holds.length > 0
              ? view.strings.t("memory.holds").arg(entry.modelData.holds.join(", "))
              : entry.modelData.inside.join(", ")
          }
        }
        Label {
          id: size
          anchors.right: parent.right
          text: view.human(entry.modelData.bytes)
        }
        MouseArea {
          anchors.fill: parent
          onClicked: { view.openId = entry.isOpen ? "" : entry.modelData.id; view.confirming = false }
        }
      }
      Note {
        visible: entry.isOpen && view.confirming
        color: view.fg
        font.bold: true
        text: view.strings.t("memory.confirm")
      }
      Row {
        visible: entry.isOpen
        spacing: Style.space(8)

        Button {
          text: view.strings.t("memory.close")
          foreground: view.fg
          bordered: true
          enabled: !view.busy
          onClicked: view.quit(entry.modelData.id, false)
        }
        Button {
          text: view.confirming ? view.strings.t("memory.forceYes") : view.strings.t("memory.force")
          foreground: view.fg
          bordered: true
          enabled: !view.busy
          onClicked: view.quit(entry.modelData.id, true)
        }
      }
    }

    footer: Column {
      width: list.width
      topPadding: Style.space(12)
      spacing: Style.space(4)
      visible: view.stuck.length > 0

      Label { text: view.strings.t("memory.stuck"); font.bold: true; font.pixelSize: Style.font.bodySmall }
      Repeater {
        model: view.stuck
        Note {
          required property var modelData
          text: modelData.name + " (" + modelData.pid + "): " + view.strings.t("stuck." + modelData.state)
        }
      }
    }
  }
}
