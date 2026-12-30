pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

// History with undo, exclusions, the saved selection and what is kept.
Item {
  id: view

  required property string cli
  required property var strings
  required property color fg
  required property color dim
  required property var human
  required property var targetName
  signal failed(string message)
  signal noticed(string text)
  signal changed()

  property var records: []
  property var settings: null
  readonly property bool busy: writeProc.running
  readonly property string home: Quickshell.env("HOME")

  implicitHeight: Math.min(column.implicitHeight, Style.space(520))

  function load() {
    if (!historyProc.running) historyProc.running = true
    if (!settingsProc.running) settingsProc.running = true
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      // undo answers with what it could not restore instead of an error.
      if (value.ok === false) { failed(value.error); return null }
      return value
    } catch (e) {
      failed(strings.t("error.more"))
      return null
    }
  }

  function write(args) {
    if (busy) return
    writeProc.command = [cli].concat(args, ["--json"])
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
      return t.label.indexOf("Uninstall ") === 0 ? strings.t("more.uninstalled").arg(t.label.slice(10))
                                                 : targetName(t.id, t.label)
    }).join(", ")
  }

  function sizes(record) {
    var parts = [record.at.replace("T", " ").slice(0, 16)]
    if (record.estimatedBytes > 0) parts.push(strings.t("more.freed").arg(human(record.estimatedBytes)))
    if (record.trashedBytes > 0) parts.push(strings.t("more.trashed").arg(human(record.trashedBytes)))
    return parts.join(" · ")
  }

  Process {
    id: historyProc
    command: [view.cli, "history", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.records = value }
    }
  }
  Process {
    id: settingsProc
    command: [view.cli, "settings", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var value = view.parse(text); if (value) view.settings = value }
    }
  }
  Process {
    id: writeProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var value = view.parse(text)
        if (value && value.restored !== undefined) {
          view.noticed(view.strings.t("more.restored").arg(value.restored.length))
          if (value.failed.length > 0) view.failed(value.failed.join("\n"))
        }
        view.changed()
        view.load()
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
  component Heading: Label { font.bold: true; topPadding: Style.space(8) }
  component Line: Item {
    id: line
    property alias text: words.text
    property alias action: button.text
    signal clicked()
    width: parent ? parent.width : 0
    height: Math.max(words.implicitHeight, button.visible ? button.implicitHeight : 0)
    Label {
      id: words
      anchors.left: parent.left
      anchors.right: button.visible ? button.left : parent.right
      anchors.rightMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      wrapMode: Text.Wrap
      font.pixelSize: Style.font.bodySmall
    }
    Button {
      id: button
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      visible: text !== ""
      foreground: view.fg
      bordered: true
      enabled: !view.busy
      onClicked: line.clicked()
    }
  }

  Flickable {
    anchors.fill: parent
    clip: true
    contentHeight: column.implicitHeight

    Column {
      id: column
      width: parent.width
      spacing: Style.space(6)

      Heading { text: view.strings.t("more.history") }
      Note { visible: view.records.length === 0; text: view.strings.t("more.noHistory") }
      Repeater {
        model: view.records
        Column {
          id: record
          required property var modelData
          width: column.width
          Line {
            text: view.describe(record.modelData)
            action: record.modelData.restorable > 0 ? view.strings.t("action.undo") : ""
            onClicked: view.write(["undo", record.modelData.id])
          }
          Note { text: view.sizes(record.modelData); font.pixelSize: Style.font.caption }
        }
      }

      Heading { text: view.strings.t("more.excluded") }
      Note { visible: view.settings !== null && view.settings.exclude.length === 0
             text: view.strings.t("more.noExcluded") }
      Repeater {
        model: view.settings ? view.settings.exclude : []
        Line {
          required property string modelData
          text: modelData.indexOf(view.home + "/") === 0 ? "~" + modelData.slice(view.home.length)
                                                        : view.targetName(modelData, modelData)
          action: "󰅖"
          onClicked: view.write(["exclude", "remove", modelData])
        }
      }

      Line {
        visible: view.settings !== null
        text: view.settings && view.settings.savedSelection ? view.strings.t("more.selection")
                                                           : view.strings.t("more.noSelection")
        action: view.settings && view.settings.savedSelection ? view.strings.t("more.reset") : ""
        onClicked: view.write(["remember", "--reset"])
      }

      Heading { text: view.strings.t("more.retention") }
      Repeater {
        model: view.settings ? view.settings.numbers : []
        Item {
          id: number
          required property var modelData
          width: column.width
          height: plus.implicitHeight

          Label {
            anchors.left: parent.left
            anchors.right: minus.left
            anchors.rightMargin: Style.space(8)
            anchors.verticalCenter: parent.verticalCenter
            wrapMode: Text.Wrap
            font.pixelSize: Style.font.bodySmall
            text: view.strings.t("setting." + number.modelData.key)
          }
          Button {
            id: minus
            anchors.right: value.left
            anchors.rightMargin: Style.space(8)
            text: "−"
            foreground: view.fg
            bordered: true
            enabled: !view.busy && number.modelData.value > number.modelData.min
            onClicked: view.write(["settings", number.modelData.key,
              String(Math.max(number.modelData.min, number.modelData.value - number.modelData.step))])
          }
          Label {
            id: value
            anchors.right: plus.left
            anchors.rightMargin: Style.space(8)
            anchors.verticalCenter: parent.verticalCenter
            horizontalAlignment: Text.AlignHCenter
            width: Style.space(44)
            text: number.modelData.value
          }
          Button {
            id: plus
            anchors.right: parent.right
            text: "+"
            foreground: view.fg
            bordered: true
            enabled: !view.busy && number.modelData.value < number.modelData.max
            onClicked: view.write(["settings", number.modelData.key,
              String(Math.min(number.modelData.max, number.modelData.value + number.modelData.step))])
          }
        }
      }

      Heading { text: view.strings.t("more.projects") }
      Flow {
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: view.settings ? view.settings.projectCandidates : []
          Button {
            required property string modelData
            text: modelData
            foreground: view.fg
            bordered: true
            selected: view.settings !== null && view.settings.projectDirs.indexOf(modelData) >= 0
            enabled: !view.busy
            onClicked: view.toggleProject(modelData)
          }
        }
      }
    }
  }
}
