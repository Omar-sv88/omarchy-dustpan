pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Ui

// RAM per app, closing them, and processes that are stuck.
Item {
  id: view
  required property var panel

  property var found: null
  property var stuck: []
  property string openId: ""
  property bool confirming: false
  property string asked: ""
  readonly property bool busy: listProc.running || quitProc.running

  implicitHeight: list.contentHeight

  function load() {
    openId = ""
    confirming = false
    asked = ""
    refresh()
  }

  function refresh() {
    if (!listProc.running) listProc.running = true
    if (!healthProc.running) healthProc.running = true
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      if (value.ok === false) { panel.error = value.error; return null }
      return value
    } catch (e) {
      panel.error = panel.t("error.memory")
      return null
    }
  }

  function quit(id, force) {
    if (busy) return
    if (force && !confirming) { confirming = true; return }
    confirming = false
    openId = ""
    panel.error = ""
    quitProc.command = force ? [panel.cli, "quit", id, "--force", "--yes", "--json"]
                             : [panel.cli, "quit", id, "--json"]
    quitProc.running = true
  }

  Process {
    id: listProc
    command: [view.panel.cli, "memory", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.found = value }
    }
  }
  Process {
    id: healthProc
    command: [view.panel.cli, "health", "--json"]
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
        view.asked = value.app
        later.restart()
      }
    }
  }
  // An app takes a moment to go.
  Timer { id: later; interval: 1500; onTriggered: view.refresh() }

  ListView {
    id: list
    anchors.fill: parent
    clip: true
    spacing: Style.space(2)
    model: view.found ? view.found.apps : []

    header: Column {
      width: list.width
      bottomPadding: Style.space(8)
      Dim {
        text: view.found ? view.panel.t("memory.summary").arg(view.panel.human(view.found.availableBytes))
                                                         .arg(view.panel.human(view.found.totalBytes))
                         : view.panel.t("status.working")
      }
      Txt {
        visible: view.asked !== ""
        width: parent.width
        wrapMode: Text.Wrap
        text: view.panel.t("memory.asked").arg(view.asked)
      }
    }

    delegate: Column {
      id: entry
      required property var modelData
      readonly property bool isOpen: view.openId === modelData.id
      width: list.width

      ListRow {
        chevron: false
        title: entry.modelData.name
        note: entry.modelData.holds.length > 0
          ? view.panel.t("memory.holds").arg(entry.modelData.holds.join(", "))
          : entry.modelData.inside.join(", ")
        value: view.panel.human(entry.modelData.bytes)
        onClicked: { view.openId = entry.isOpen ? "" : entry.modelData.id; view.confirming = false }
      }
      Dim {
        visible: entry.isOpen && view.confirming
        opacity: 1
        font.bold: true
        text: view.panel.t("memory.confirm")
      }
      Row {
        visible: entry.isOpen
        spacing: Style.space(8)
        leftPadding: Style.space(6)
        bottomPadding: Style.space(6)

        Action {
          text: view.panel.t("memory.close")
          enabled: !view.busy
          onClicked: view.quit(entry.modelData.id, false)
        }
        Action {
          bordered: false
          text: view.confirming ? view.panel.t("memory.forceYes") : view.panel.t("memory.force")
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

      PanelSectionHeader { text: view.panel.t("memory.stuck") }
      Repeater {
        model: view.stuck
        Dim {
          required property var modelData
          text: modelData.name + " (" + modelData.pid + "): " + view.panel.t("stuck." + modelData.state)
        }
      }
    }
  }
}
