import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// How things stand, one thing to do about it, and where else to go.
Column {
  id: view
  required property var panel
  spacing: Style.space(8)

  readonly property var info: panel.status
  readonly property real used: info && info.totalBytes > 0 ? 1 - info.freeBytes / info.totalBytes : 0
  readonly property bool low: info !== null && info.freeBytes < info.floorBytes

  Txt {
    font.pixelSize: Style.font.title
    font.bold: true
    text: view.info ? view.panel.t("home.free").arg(view.panel.human(view.info.freeBytes))
                                               .arg(view.panel.human(view.info.totalBytes)) : ""
  }
  Rectangle {
    width: parent.width
    height: Style.space(6)
    radius: height / 2
    color: Style.normalFillFor(Commons.Color.popups.text, Commons.Color.accent)
    Rectangle {
      width: parent.width * view.used
      height: parent.height
      radius: parent.radius
      color: view.low && view.panel.bar ? view.panel.bar.urgent : Commons.Color.accent
    }
  }
  Dim { visible: view.low; text: view.panel.t("lowSpace") }

  Item {
    width: parent.width
    height: Math.max(summary.implicitHeight, again.implicitHeight)

    Column {
      id: summary
      anchors.left: parent.left
      anchors.right: again.left
      anchors.verticalCenter: parent.verticalCenter
      Txt {
        width: parent.width
        wrapMode: Text.Wrap
        text: {
          if (view.panel.scanning) return view.panel.t("status.scanning")
          if (view.panel.waitingFor !== "") return view.panel.t("status.terminal")
          if (view.panel.result) return view.panel.resultText()
          if (!view.panel.plan) return view.panel.t("home.never")
          return view.panel.t("home.ticked").arg(view.panel.human(view.panel.pickedBytes))
        }
      }
      Dim {
        visible: view.panel.plan !== null && !view.panel.scanning
        text: {
          if (!view.panel.plan) return ""
          var parts = [view.panel.age()]
          var others = view.panel.plan.totalBytes - view.panel.pickedBytes
          if (others > 1024 * 1024) parts.push(view.panel.t("home.others").arg(view.panel.human(others)))
          return parts.join(" · ")
        }
      }
    }
    Icon {
      id: again
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      visible: view.panel.plan !== null
      enabled: !view.panel.busy
      iconText: "󰑐"
      tooltipText: view.panel.t("action.scan")
      onClicked: view.panel.scan()
    }
  }

  Action {
    visible: view.panel.waitingFor === ""
    width: parent.width
    selected: true
    enabled: !view.panel.busy && (!view.panel.fresh || view.panel.pickedTargets.length > 0)
    text: !view.panel.fresh ? view.panel.t("home.check")
      : view.panel.pickedTargets.length > 0
        ? view.panel.t("action.clean").arg(view.panel.human(view.panel.pickedBytes))
        : view.panel.t("home.nothing")
    onClicked: view.panel.fresh ? view.panel.go("confirm") : view.panel.scan()
  }
  Action {
    visible: view.panel.waitingFor !== ""
    width: parent.width
    text: view.panel.t("home.stopWaiting")
    onClicked: view.panel.waitingFor = ""
  }
  Action {
    visible: view.panel.result !== null && view.panel.result.trashed.length > 0
    width: parent.width
    enabled: !view.panel.busy
    text: view.panel.t("action.undo")
    onClicked: view.panel.undo(view.panel.result.id)
  }
  ListRow {
    visible: view.panel.plan !== null
    title: view.panel.t("home.pick")
    onClicked: view.panel.go("pick")
  }

  PanelSeparator { foreground: Commons.Color.popups.text }

  Column {
    width: parent.width
    ListRow { icon: "󰏗"; title: view.panel.t("nav.apps"); onClicked: view.panel.go("apps") }
    ListRow { icon: "󰋊"; title: view.panel.t("nav.disk"); onClicked: view.panel.go("disk") }
    ListRow {
      icon: "󰍛"
      title: view.panel.t("nav.memory")
      value: view.info ? view.panel.t("home.memory")
        .arg(view.panel.human(view.info.memory.totalBytes - view.info.memory.availableBytes))
        .arg(view.panel.human(view.info.memory.totalBytes)) : ""
      onClicked: view.panel.go("memory")
    }
    ListRow { icon: "󰖷"; title: view.panel.t("nav.care"); onClicked: view.panel.go("care") }
  }
}
