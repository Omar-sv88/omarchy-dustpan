pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Ui

// Maintenance jobs, things worth knowing and the opt-in weekly scan.
Item {
  id: view

  required property string cli
  required property var strings
  required property color fg
  required property color dim
  signal failed(string message)
  signal noticed(string text)
  signal terminalWanted(string task)

  property var tasks: []
  property var health: null
  property string asking: "" // task awaiting a second click
  property string running: ""
  readonly property bool busy: jobProc.running || scheduleProc.running

  implicitHeight: column.implicitHeight

  function load() {
    asking = ""
    if (!listProc.running) listProc.running = true
    if (!healthProc.running) healthProc.running = true
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      if (value.ok === false) { failed(value.error || strings.t("error.maintain")); return null }
      return value
    } catch (e) {
      failed(strings.t("error.maintain"))
      return null
    }
  }

  function run(task) {
    if (busy) return
    if (asking !== task.id) { asking = task.id; return }
    asking = ""
    if (task.sudo) { terminalWanted(task.id); return }
    running = task.id
    jobProc.command = [cli, "maintain", task.id, "--yes", "--json"]
    jobProc.running = true
  }

  function toggleSchedule() {
    if (busy || !health) return
    scheduleProc.command = [cli, "schedule", health.schedule ? "off" : "on", "--json"]
    scheduleProc.running = true
  }

  Process {
    id: listProc
    command: [view.cli, "maintain", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.tasks = value }
    }
  }
  Process {
    id: healthProc
    command: [view.cli, "health", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.health = value }
    }
  }
  Process {
    id: jobProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        if (view.parse(text)) view.noticed(view.strings.t("maintain.done").arg(view.strings.t("task." + view.running)))
      }
    }
  }
  Process {
    id: scheduleProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { view.parse(text); healthProc.running = true }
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

  Flickable {
    anchors.fill: parent
    clip: true
    contentHeight: column.implicitHeight

    Column {
      id: column
      width: parent.width
      spacing: Style.space(8)

      Repeater {
        model: view.tasks

        Item {
          id: row
          required property var modelData
          width: column.width
          height: button.implicitHeight

          Label {
            anchors.left: parent.left
            anchors.right: button.left
            anchors.rightMargin: Style.space(8)
            anchors.verticalCenter: parent.verticalCenter
            wrapMode: Text.Wrap
            font.pixelSize: Style.font.bodySmall
            text: view.strings.t("task." + row.modelData.id) + (row.modelData.sudo ? "  󰒃" : "")
          }
          Button {
            id: button
            anchors.right: parent.right
            text: view.asking === row.modelData.id ? view.strings.t("maintain.confirm") : view.strings.t("maintain.run")
            foreground: view.fg
            bordered: true
            selected: view.asking === row.modelData.id
            enabled: !view.busy
            onClicked: view.run(row.modelData)
          }
        }
      }
      Note {
        visible: view.health !== null
        topPadding: Style.space(8)
        text: view.health && view.health.orphans.length > 0
          ? view.strings.t("health.orphans").arg(view.health.orphans.join(", "))
          : view.strings.t("health.noOrphans")
      }
      Note {
        visible: view.health !== null && !view.health.trimTimer
        text: view.strings.t("health.trimOff")
      }
      Label { topPadding: Style.space(8); text: view.strings.t("schedule.title"); font.bold: true }
      Note { text: view.strings.t("schedule.note") }
      Button {
        text: view.health && view.health.schedule ? view.strings.t("schedule.off") : view.strings.t("schedule.on")
        foreground: view.fg
        bordered: true
        enabled: !view.busy && view.health !== null
        onClicked: view.toggleSchedule()
      }
    }
  }
}
