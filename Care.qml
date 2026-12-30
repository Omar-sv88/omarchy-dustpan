pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons

// Maintenance jobs and things worth knowing.
Column {
  id: view
  required property var panel
  spacing: Style.space(2)

  property var tasks: []
  property var health: null
  property string openId: ""
  property string running: ""
  property string done: ""
  readonly property bool busy: jobProc.running

  function load() {
    openId = ""
    done = ""
    if (!listProc.running) listProc.running = true
    if (!healthProc.running) healthProc.running = true
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      if (value.ok === false) { panel.error = value.error || panel.t("error.maintain"); return null }
      return value
    } catch (e) {
      panel.error = panel.t("error.maintain")
      return null
    }
  }

  function run(task) {
    if (busy) return
    openId = ""
    done = ""
    panel.error = ""
    if (task.sudo) { panel.runJob(task.id); return }
    running = task.id
    jobProc.command = [panel.cli, "maintain", task.id, "--yes", "--json"]
    jobProc.running = true
  }

  Process {
    id: listProc
    command: [view.panel.cli, "maintain", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.tasks = value }
    }
  }
  Process {
    id: healthProc
    command: [view.panel.cli, "health", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.health = value }
    }
  }
  Process {
    id: jobProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { if (view.parse(text)) view.done = view.running }
    }
  }

  Txt {
    visible: view.done !== ""
    width: parent.width
    wrapMode: Text.Wrap
    text: view.done !== "" ? view.panel.t("maintain.done").arg(view.panel.t("task." + view.done)) : ""
  }

  Repeater {
    model: view.tasks

    Column {
      id: row
      required property var modelData
      readonly property bool isOpen: view.openId === modelData.id
      width: view.width

      ListRow {
        chevron: false
        title: view.panel.t("task." + row.modelData.id)
        value: row.modelData.sudo ? "󰒃" : ""
        onClicked: view.openId = row.isOpen ? "" : row.modelData.id
      }
      Action {
        visible: row.isOpen
        x: Style.space(6)
        enabled: !view.busy
        text: view.panel.t("maintain.run")
        onClicked: view.run(row.modelData)
      }
    }
  }
  Dim {
    visible: view.health !== null
    topPadding: Style.space(8)
    text: view.health && view.health.orphans.length > 0
      ? view.panel.t("health.orphans").arg(view.health.orphans.join(", "))
      : view.panel.t("health.noOrphans")
  }
  Dim {
    visible: view.health !== null && !view.health.trimTimer
    text: view.panel.t("health.trimOff")
  }
}
