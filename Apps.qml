pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Find an app, see what would go, then ask the CLI.
Item {
  id: view
  required property var panel

  property var apps: []
  property var plan: null
  property var picked: ({})
  property bool confirming: false
  property string kind: ""
  readonly property bool busy: listProc.running || planProc.running || selectProc.running || applyProc.running
  readonly property var kinds: ["package", "webapp", "tui", "flatpak"].filter(function(k) {
    return view.apps.some(function(a) { return a.kind === k })
  })
  // By type, then by name: the section headers follow this order.
  readonly property var shown: {
    var words = search.text.trim().toLowerCase()
    return apps.filter(function(a) {
      return (view.kind === "" || a.kind === view.kind)
        && (words === "" || (a.name + " " + a.id).toLowerCase().indexOf(words) >= 0)
    }).sort(function(a, b) {
      return view.kinds.indexOf(a.kind) - view.kinds.indexOf(b.kind) || a.name.localeCompare(b.name)
    })
  }

  implicitHeight: Style.space(560)

  function load() {
    back()
    search.text = ""
    kind = ""
    if (!busy) listProc.running = true
    search.forceActiveFocus()
  }

  function reload() { if (!busy) listProc.running = true }

  function back() {
    plan = null
    picked = ({})
    confirming = false
  }

  // True when Escape had something of ours to undo first.
  function dismiss() {
    if (plan) { back(); search.forceActiveFocus(); return true }
    if (search.text !== "") { search.text = ""; return true }
    return false
  }

  function parse(text) {
    try {
      var value = JSON.parse(text)
      if (value.ok === false) { panel.error = value.error; return null }
      return value
    } catch (e) {
      panel.error = panel.t("error.uninstall")
      return null
    }
  }

  function inspect(id) {
    if (busy) return
    back()
    panel.error = ""
    planProc.command = [panel.cli, "uninstall-plan", id, "--json"]
    planProc.running = true
  }

  function uninstall() {
    if (!plan || busy) return
    if (!confirming) { confirming = true; return }
    confirming = false
    panel.result = null
    panel.error = ""
    var args = [panel.cli, "uninstall-select", plan.id, "--json"]
    var chosen = Object.keys(picked)
    for (var i = 0; i < chosen.length; i++) args.push("--leftover", chosen[i])
    selectProc.command = args
    selectProc.running = true
  }

  function run(text) {
    if (!parse(text)) return
    if (plan.app.kind === "package" || plan.app.kind === "flatpak") {
      var id = plan.id
      back()
      panel.runInTerminal("uninstall", id)
    } else {
      applyProc.command = [panel.cli, "uninstall", plan.id, "--yes", "--json"]
      applyProc.running = true
    }
  }

  Process {
    id: listProc
    command: [view.panel.cli, "apps", "--json"]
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
        view.panel.acceptResult(contents)
        view.panel.go("home")
      }
    }
  }

  Column {
    id: tools
    width: parent.width
    spacing: Style.space(6)
    visible: view.plan === null

    Rectangle {
      width: parent.width
      height: search.implicitHeight + Style.space(14)
      radius: Style.cornerRadius
      color: Style.normalFillFor(Commons.Color.popups.text, Commons.Color.accent)

      Txt { id: glass; x: Style.space(8); anchors.verticalCenter: parent.verticalCenter; opacity: 0.5; text: "󰍉" }
      TextInput {
        id: search
        anchors.left: glass.right
        anchors.leftMargin: Style.space(8)
        anchors.right: parent.right
        anchors.rightMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter
        clip: true
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        onAccepted: if (view.shown.length > 0) view.inspect(view.shown[0].id)
        Txt { visible: search.text === ""; opacity: 0.4; text: view.panel.t("apps.search") }
      }
    }
    Flow {
      width: parent.width
      spacing: Style.space(6)
      visible: view.kinds.length > 1
      Repeater {
        model: [""].concat(view.kinds)
        Action {
          required property string modelData
          fontSize: Style.font.caption
          selected: view.kind === modelData
          text: view.panel.t("kinds." + (modelData === "" ? "all" : modelData))
          onClicked: view.kind = modelData
        }
      }
    }
  }

  ListView {
    id: list
    anchors.top: tools.bottom
    anchors.topMargin: Style.space(8)
    anchors.bottom: parent.bottom
    width: parent.width
    visible: view.plan === null
    clip: true
    model: view.shown
    delegate: Column {
      id: appRow
      required property var modelData
      required property int index
      // ListView sections do not read a list of objects: each type's first row carries its header.
      readonly property bool first: index === 0 || view.shown[index - 1].kind !== modelData.kind
      width: list.width

      PanelSectionHeader {
        visible: appRow.first
        text: view.panel.t("kinds." + appRow.modelData.kind).toUpperCase()
        topPadding: Style.space(8)
        bottomPadding: Style.space(2)
      }
      ListRow {
        title: appRow.modelData.name
        onClicked: view.inspect(appRow.modelData.id)
      }
    }
    footer: Dim {
      width: list.width
      visible: view.shown.length === 0
      text: view.panel.t(listProc.running ? "status.working" : "apps.none")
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

      Txt {
        width: parent.width
        elide: Text.ElideRight
        font.pixelSize: Style.font.title
        font.bold: true
        text: view.plan ? view.plan.app.name : ""
      }
      Dim { text: view.plan ? view.panel.t("kind." + view.plan.app.kind) : "" }
      Txt {
        width: parent.width
        wrapMode: Text.Wrap
        visible: view.plan !== null && view.plan.problem !== ""
        text: view.plan ? view.panel.t("uninstall.cannot").arg(view.plan.problem) : ""
      }
      Txt {
        width: parent.width
        wrapMode: Text.Wrap
        visible: view.plan !== null && view.plan.running
        text: view.panel.t("uninstall.running")
      }
      Dim {
        visible: view.plan !== null && view.plan.removes.length > 0
        text: view.plan ? view.panel.t("uninstall.packages").arg(view.plan.removes.join(", ")) : ""
      }
      Repeater {
        model: view.plan ? view.plan.launcher : []
        Dim {
          required property var modelData
          text: view.panel.t("uninstall.launcher").arg(modelData.label)
        }
      }
      Dim {
        visible: view.plan !== null && view.plan.problem === ""
        text: view.plan && view.plan.leftovers.length > 0 ? view.panel.t("uninstall.leftovers")
                                                          : view.panel.t("uninstall.noLeftovers")
      }
      Repeater {
        model: view.plan ? view.plan.leftovers : []

        ListRow {
          required property var modelData
          readonly property bool on: view.picked[modelData.path] === true
          chevron: false
          icon: on ? "󰄲" : "󰄱"
          title: modelData.label
          value: view.panel.human(modelData.bytes)
          onClicked: {
            var next = Object.assign({}, view.picked)
            if (next[modelData.path]) delete next[modelData.path]
            else next[modelData.path] = true
            view.picked = next
            view.confirming = false
          }
        }
      }
      Txt {
        width: parent.width
        wrapMode: Text.Wrap
        visible: view.confirming
        font.bold: true
        font.pixelSize: Style.font.bodySmall
        text: view.plan && (view.plan.app.kind === "package" || view.plan.app.kind === "flatpak")
          ? view.panel.t("uninstall.confirmTerminal") : view.panel.t("uninstall.confirm")
      }
      Action {
        width: parent.width
        selected: true
        enabled: !view.busy && view.plan !== null && view.plan.problem === "" && !view.plan.running
        text: view.confirming ? view.panel.t("uninstall.yes") : view.panel.t("uninstall.action")
        onClicked: view.uninstall()
      }
    }
  }
}
