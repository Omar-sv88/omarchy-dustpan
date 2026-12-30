pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

// The weekly scan, history with undo, exclusions and what is kept.
Item {
  id: view
  required property var panel

  property var records: []
  property var settings: null
  property var health: null
  readonly property bool busy: writeProc.running
  readonly property string home: Quickshell.env("HOME")

  implicitHeight: Math.min(column.implicitHeight, Style.space(560))

  function load() {
    if (!historyProc.running) historyProc.running = true
    if (!settingsProc.running) settingsProc.running = true
    if (!healthProc.running) healthProc.running = true
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      // undo answers with what it could not restore instead of an error.
      if (value.ok === false) { panel.error = value.error; return null }
      return value
    } catch (e) {
      panel.error = panel.t("error.more")
      return null
    }
  }

  function write(args) {
    if (busy) return
    panel.error = ""
    writeProc.command = [panel.cli].concat(args, ["--json"])
    writeProc.running = true
  }

  function toggleProject(name) {
    var dirs = settings.projectDirs.slice()
    var at = dirs.indexOf(name)
    if (at < 0) dirs.push(name)
    else dirs.splice(at, 1)
    write(["settings", "project_dirs", dirs.join(",")])
  }

  function describe(record) {
    return record.targets.map(function(t) {
      return t.label.indexOf("Uninstall ") === 0 ? panel.t("more.uninstalled").arg(t.label.slice(10))
                                                 : panel.label({ id: t.id, label: t.label })
    }).join(", ")
  }

  function sizes(record) {
    var parts = [record.at.replace("T", " ").slice(0, 16)]
    if (record.estimatedBytes > 0) parts.push(panel.t("more.freed").arg(panel.human(record.estimatedBytes)))
    if (record.trashedBytes > 0) parts.push(panel.t("more.trashed").arg(panel.human(record.trashedBytes)))
    return parts.join(" · ")
  }

  Process {
    id: historyProc
    command: [view.panel.cli, "history", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.records = value }
    }
  }
  Process {
    id: settingsProc
    command: [view.panel.cli, "settings", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.settings = value }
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
    id: writeProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var value = view.parse(text)
        if (value && value.failed !== undefined && value.failed.length > 0) view.panel.error = value.failed.join("\n")
        view.panel.refresh()
        view.load()
      }
    }
  }

  component Heading: PanelSectionHeader { topPadding: Style.space(12) }

  Flickable {
    anchors.fill: parent
    clip: true
    contentHeight: column.implicitHeight

    Column {
      id: column
      width: parent.width
      spacing: Style.space(4)

      Item {
        width: parent.width
        height: Math.max(weekly.implicitHeight, flip.implicitHeight)

        Column {
          id: weekly
          anchors.left: parent.left
          anchors.right: flip.left
          anchors.rightMargin: Style.space(8)
          Txt { width: parent.width; wrapMode: Text.Wrap; text: view.panel.t("schedule.title") }
          Dim { text: view.panel.t("schedule.note"); font.pixelSize: Style.font.caption }
        }
        ToggleSwitch {
          id: flip
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          checked: view.health !== null && view.health.schedule
          busy: view.busy
          onToggled: view.write(["schedule", checked ? "off" : "on"])
        }
      }

      Heading { text: view.panel.t("more.history") }
      Dim { visible: view.records.length === 0; text: view.panel.t("more.noHistory") }
      Repeater {
        model: view.records
        Item {
          id: record
          required property var modelData
          width: column.width
          height: Math.max(words.implicitHeight, undo.implicitHeight) + Style.space(4)

          Column {
            id: words
            anchors.left: parent.left
            anchors.right: undo.left
            anchors.rightMargin: Style.space(8)
            Txt {
              width: parent.width
              wrapMode: Text.Wrap
              elide: Text.ElideRight
              maximumLineCount: 2
              font.pixelSize: Style.font.bodySmall
              text: view.describe(record.modelData)
            }
            Dim { text: view.sizes(record.modelData); font.pixelSize: Style.font.caption }
          }
          Icon {
            id: undo
            anchors.right: parent.right
            visible: record.modelData.restorable > 0
            width: visible ? implicitWidth : 0
            enabled: !view.busy
            iconText: "󰕌"
            tooltipText: view.panel.t("action.undo")
            onClicked: view.write(["undo", record.modelData.id])
          }
        }
      }

      Heading { text: view.panel.t("more.excluded") }
      Dim { visible: view.settings !== null && view.settings.exclude.length === 0
            text: view.panel.t("more.noExcluded") }
      Repeater {
        model: view.settings ? view.settings.exclude : []
        ListRow {
          required property string modelData
          chevron: false
          value: "󰅖"
          title: modelData.indexOf(view.home + "/") === 0 ? "~" + modelData.slice(view.home.length)
                                                          : view.panel.label({ id: modelData, label: modelData })
          onClicked: view.write(["exclude", "remove", modelData])
        }
      }

      Heading { visible: view.settings !== null && view.settings.savedSelection
                text: view.panel.t("more.selection") }
      Action {
        visible: view.settings !== null && view.settings.savedSelection
        enabled: !view.busy
        text: view.panel.t("more.reset")
        onClicked: view.write(["remember", "--reset"])
      }

      Heading { text: view.panel.t("more.retention") }
      Repeater {
        model: view.settings ? view.settings.numbers : []
        Item {
          id: number
          required property var modelData
          width: column.width
          height: Math.max(plus.implicitHeight, words2.implicitHeight) + Style.space(4)

          Txt {
            id: words2
            anchors.left: parent.left
            anchors.right: minus.left
            anchors.rightMargin: Style.space(8)
            anchors.verticalCenter: parent.verticalCenter
            wrapMode: Text.Wrap
            font.pixelSize: Style.font.bodySmall
            text: view.panel.t("setting." + number.modelData.key)
          }
          Icon {
            id: minus
            anchors.right: value.left
            anchors.verticalCenter: parent.verticalCenter
            iconText: "󰍴"
            enabled: !view.busy && number.modelData.value > number.modelData.min
            onClicked: view.write(["settings", number.modelData.key,
              String(Math.max(number.modelData.min, number.modelData.value - number.modelData.step))])
          }
          Txt {
            id: value
            anchors.right: plus.left
            anchors.verticalCenter: parent.verticalCenter
            horizontalAlignment: Text.AlignHCenter
            width: Style.space(44)
            text: number.modelData.value
          }
          Icon {
            id: plus
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            iconText: "󰐕"
            enabled: !view.busy && number.modelData.value < number.modelData.max
            onClicked: view.write(["settings", number.modelData.key,
              String(Math.min(number.modelData.max, number.modelData.value + number.modelData.step))])
          }
        }
      }

      Heading { text: view.panel.t("more.projects") }
      Flow {
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: view.settings ? view.settings.projectCandidates : []
          Action {
            required property string modelData
            text: modelData
            fontSize: Style.font.caption
            selected: view.settings !== null && view.settings.projectDirs.indexOf(modelData) >= 0
            enabled: !view.busy
            onClicked: view.toggleProject(modelData)
          }
        }
      }
    }
  }
}
