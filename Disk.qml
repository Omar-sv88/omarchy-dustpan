pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons

// What takes up space, one folder at a time. Looking only.
Item {
  id: view
  required property var panel

  property var found: null
  readonly property bool busy: lookProc.running
  readonly property string home: Quickshell.env("HOME")
  readonly property real biggest: found && found.entries.length > 0 ? Math.max(1, found.entries[0].bytes) : 1

  implicitHeight: Style.space(560)

  function load() {
    if (!found) look(home, false)
  }

  function look(path, refresh) {
    if (busy) return
    panel.error = ""
    var args = ["nice", "-n", "19", panel.cli, "explore", path, "--json"]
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
          if (value.ok === false) { view.panel.error = value.error; return }
          view.found = value
          list.positionViewAtBeginning()
        } catch (e) { view.panel.error = view.panel.t("error.disk") }
      }
    }
  }

  Column {
    id: tools
    width: parent.width
    spacing: Style.space(4)

    Item {
      width: parent.width
      height: buttons.implicitHeight

      Txt {
        anchors.left: parent.left
        anchors.right: buttons.left
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideMiddle
        font.bold: true
        text: view.found ? view.short(view.found.path) : ""
      }
      Row {
        id: buttons
        anchors.right: parent.right
        spacing: Style.space(2)
        Icon {
          iconText: "󰁝"
          tooltipText: view.panel.t("disk.up")
          enabled: !view.busy && view.found !== null && view.found.parent !== null
          onClicked: view.look(view.found.parent, false)
        }
        Icon { iconText: "󰋜"; tooltipText: view.panel.t("disk.home"); enabled: !view.busy; onClicked: view.look(view.home, false) }
        Icon { iconText: "󰌢"; tooltipText: view.panel.t("disk.root"); enabled: !view.busy; onClicked: view.look("/", false) }
        // Opens folders only: opening a file could run it.
        Icon {
          iconText: "󰝰"
          tooltipText: view.panel.t("disk.open")
          enabled: view.found !== null
          onClicked: Quickshell.execDetached(["xdg-open", view.found.path])
        }
        Icon {
          iconText: "󰑐"
          tooltipText: view.panel.t("disk.refresh")
          enabled: !view.busy && view.found !== null
          onClicked: view.look(view.found.path, true)
        }
      }
    }
    Dim {
      text: {
        if (view.busy) return view.panel.t("disk.measuring")
        if (!view.found) return ""
        var size = view.panel.human(view.found.bytes)
        if (view.found.partial) size = view.panel.t("disk.atLeast").arg(size)
        return view.panel.t("disk.summary").arg(size)
      }
    }
  }

  ListView {
    id: list
    anchors.top: tools.bottom
    anchors.topMargin: Style.space(8)
    anchors.bottom: parent.bottom
    width: parent.width
    clip: true
    spacing: Style.space(2)
    opacity: view.busy ? 0.4 : 1
    model: view.found ? view.found.entries : []

    delegate: Column {
      id: row
      required property var modelData
      readonly property bool opens: modelData.kind === "dir" || modelData.kind === "volume"
      width: list.width

      ListRow {
        icon: row.opens ? "󰉋" : "󰈔"
        title: row.modelData.name
        chevron: row.opens
        interactive: row.opens
        value: row.modelData.bytes < 0 ? view.panel.t("disk.volume")
          : (row.modelData.partial ? "≥ " : "") + view.panel.human(row.modelData.bytes)
        onClicked: view.look(row.modelData.path, false)
      }
      Rectangle {
        x: Style.space(36)
        width: (parent.width - x) * Math.max(0, row.modelData.bytes) / view.biggest
        height: Style.space(2)
        radius: height / 2
        color: Commons.Color.accent
      }
    }

    footer: Column {
      width: list.width
      topPadding: Style.space(8)
      spacing: Style.space(4)
      Dim {
        visible: view.found !== null && view.found.more.count > 0
        text: view.found ? view.panel.t("disk.more").arg(view.found.more.count)
                                                    .arg(view.panel.human(view.found.more.bytes)) : ""
      }
      Dim { text: view.panel.t("disk.note") }
    }
  }
}
