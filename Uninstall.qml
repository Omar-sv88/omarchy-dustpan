pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The uninstall tab: pick an app, review what would go, then ask the CLI.
Item {
  id: view

  required property string cli
  required property var strings
  required property color fg
  required property color dim
  required property var human
  // Hands a plan that needs sudo to a terminal, owned by the widget.
  signal terminalWanted(string planId)
  signal finished(string text)
  signal failed(string message)
  signal started()

  property var apps: []
  property var plan: null
  property var picked: ({})
  property bool confirming: false
  readonly property bool busy: listProc.running || planProc.running || selectProc.running || applyProc.running

  implicitHeight: plan ? detail.implicitHeight : list.contentHeight

  function load() {
    if (!busy) listProc.running = true
  }

  function back() {
    plan = null
    picked = ({})
    confirming = false
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      if (value.ok === false) { failed(value.error); return null }
      return value
    } catch (e) {
      failed(strings.t("error.uninstall"))
      return null
    }
  }

  function inspect(id) {
    if (busy) return
    back()
    planProc.command = [cli, "uninstall-plan", id, "--json"]
    planProc.running = true
  }

  function uninstall() {
    if (!plan || busy) return
    if (!confirming) { confirming = true; return }
    confirming = false
    started()
    var args = [cli, "uninstall-select", plan.id, "--json"]
    var chosen = Object.keys(picked)
    for (var i = 0; i < chosen.length; i++) args.push("--leftover", chosen[i])
    selectProc.command = args
    selectProc.running = true
  }

  function run(text) {
    if (!parse(text)) return
    if (plan.app.kind === "package" || plan.app.kind === "flatpak") {
      terminalWanted(plan.id)
      back()
    } else {
      applyProc.command = [cli, "uninstall", plan.id, "--yes", "--json"]
      applyProc.running = true
    }
  }

  Process {
    id: listProc
    command: [view.cli, "apps", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var found = view.parse(text); if (found) view.apps = found }
    }
  }
  Process {
    id: planProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { var found = view.parse(text); if (found) view.plan = found }
    }
  }
  Process {
    id: selectProc
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: view.run(text) }
  }
  Process {
    id: applyProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var contents = text
        if (!view.parse(contents)) return
        view.back()
        view.finished(contents)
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

  ListView {
    id: list
    anchors.fill: parent
    visible: view.plan === null
    clip: true
    spacing: Style.space(6)
    model: view.apps

    delegate: Item {
      id: appRow
      required property var modelData
      width: list.width
      height: appName.implicitHeight + Style.space(4)

      Label {
        id: appName
        anchors.left: parent.left
        anchors.right: kind.left
        anchors.rightMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight
        text: appRow.modelData.name
      }
      Label {
        id: kind
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        color: view.dim
        font.pixelSize: Style.font.caption
        text: view.strings.t("kind." + appRow.modelData.kind)
      }
      MouseArea { anchors.fill: parent; onClicked: view.inspect(appRow.modelData.id) }
    }
  }

  Flickable {
    anchors.fill: parent
    visible: view.plan !== null
    clip: true
    contentHeight: detail.implicitHeight

    Column {
      id: detail
      width: parent.width
      spacing: Style.space(8)

      Label {
        width: parent.width
        elide: Text.ElideRight
        font.bold: true
        text: view.plan ? view.plan.app.name : ""
      }
      Note {
        visible: view.plan !== null && view.plan.problem !== ""
        color: view.fg
        text: view.plan ? view.strings.t("uninstall.cannot").arg(view.plan.problem) : ""
      }
      Note {
        visible: view.plan !== null && view.plan.running
        color: view.fg
        text: view.strings.t("uninstall.running")
      }
      Note {
        visible: view.plan !== null && view.plan.removes.length > 0
        text: view.plan ? view.strings.t("uninstall.packages").arg(view.plan.removes.join(", ")) : ""
      }
      Repeater {
        model: view.plan ? view.plan.launcher : []
        Note {
          required property var modelData
          text: view.strings.t("uninstall.launcher").arg(modelData.label)
        }
      }
      Note {
        visible: view.plan !== null && view.plan.problem === ""
        text: view.plan && view.plan.leftovers.length > 0 ? view.strings.t("uninstall.leftovers")
                                                          : view.strings.t("uninstall.noLeftovers")
      }
      Repeater {
        model: view.plan ? view.plan.leftovers : []

        Item {
          id: row
          required property var modelData
          readonly property bool on: view.picked[modelData.path] === true
          width: detail.width
          height: path.implicitHeight + Style.space(2)

          Label {
            id: box
            text: row.on ? "󰄲" : "󰄱"
            color: row.on ? Commons.Color.accent : view.dim
            font.pixelSize: Style.font.icon
          }
          Label {
            id: path
            anchors.left: box.right
            anchors.leftMargin: Style.space(8)
            anchors.right: size.left
            anchors.rightMargin: Style.space(8)
            wrapMode: Text.WrapAnywhere
            font.pixelSize: Style.font.bodySmall
            text: row.modelData.label
          }
          Label {
            id: size
            anchors.right: parent.right
            color: view.dim
            font.pixelSize: Style.font.bodySmall
            text: view.human(row.modelData.bytes)
          }
          MouseArea {
            anchors.fill: parent
            onClicked: {
              var next = Object.assign({}, view.picked)
              if (next[row.modelData.path]) delete next[row.modelData.path]
              else next[row.modelData.path] = true
              view.picked = next
              view.confirming = false
            }
          }
        }
      }
      Note {
        visible: view.confirming
        color: view.fg
        font.bold: true
        text: view.plan && (view.plan.app.kind === "package" || view.plan.app.kind === "flatpak")
          ? view.strings.t("uninstall.confirmTerminal") : view.strings.t("uninstall.confirm")
      }
      Row {
        width: parent.width
        spacing: Style.space(8)

        Button {
          width: (parent.width - parent.spacing) * 0.68
          text: view.confirming ? view.strings.t("uninstall.yes") : view.strings.t("uninstall.action")
          foreground: view.fg
          bordered: true
          selected: true
          enabled: !view.busy && view.plan !== null && view.plan.problem === "" && !view.plan.running
          onClicked: view.uninstall()
        }
        Button {
          width: (parent.width - parent.spacing) * 0.32
          text: view.strings.t("uninstall.back")
          foreground: view.fg
          bordered: true
          enabled: !view.busy
          onClicked: view.back()
        }
      }
    }
  }
}
