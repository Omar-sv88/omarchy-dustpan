pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import qs.Commons
import qs.Ui

// Choosing what to clean, grouped by what happens to it.
Item {
  id: view
  required property var panel
  property var expanded: ({})
  readonly property string home: Quickshell.env("HOME") + "/"
  readonly property var groups: [
    { key: "safe", tiers: ["regen"] },
    { key: "review", tiers: ["opt", "personal", "unknown"] },
    { key: "final", tiers: ["final", "system"] }
  ]

  implicitHeight: column.implicitHeight + footer.implicitHeight + Style.space(8)

  function toggle(id) {
    var next = Object.assign({}, expanded)
    next[id] = !next[id]
    expanded = next
  }

  Flickable {
    anchors.top: parent.top
    anchors.bottom: footer.top
    anchors.bottomMargin: Style.space(8)
    width: parent.width
    clip: true
    contentHeight: column.implicitHeight

    Column {
      id: column
      width: parent.width
      spacing: Style.space(2)

      Repeater {
        model: view.groups

        Column {
          id: group
          required property var modelData
          readonly property var entries: view.panel.targets.filter(function(t) {
            return modelData.tiers.indexOf(t.tier) >= 0
          })
          width: column.width
          visible: entries.length > 0
          spacing: Style.space(2)

          PanelSectionHeader { text: view.panel.t("group." + group.modelData.key); topPadding: Style.space(8) }

          Repeater {
            model: group.entries

            Column {
              id: entry
              required property var modelData
              readonly property bool isOpen: view.expanded[modelData.id] === true
              readonly property int ticked: view.panel.count(modelData)
              width: group.width

              Item {
                width: parent.width
                height: line.implicitHeight

                ListRow {
                  id: line
                  anchors.left: parent.left
                  anchors.right: flip.left
                  width: parent.width - flip.width
                  chevron: false
                  title: view.panel.label(entry.modelData) + (entry.modelData.sudo ? "  󰒃" : "")
                  note: {
                    var parts = []
                    if (entry.modelData.tier === "personal") parts.push(view.panel.t("tier.personal"))
                    if (entry.modelData.perItem && entry.ticked > 0)
                      parts.push(view.panel.t("pick.ticked").arg(entry.ticked))
                    if (entry.modelData.busy.length > 0)
                      parts.push(view.panel.t("inUse").arg(entry.modelData.busy.join(", ")))
                    return parts.join(" · ")
                  }
                  value: entry.modelData.unknownSize && entry.modelData.bytes === 0
                    ? "?" : view.panel.human(entry.modelData.bytes)
                  onClicked: view.toggle(entry.modelData.id)
                }
                // Chosen one by one: the switch gives way to the list.
                Item {
                  id: flip
                  anchors.right: parent.right
                  anchors.verticalCenter: parent.verticalCenter
                  width: Style.space(54)
                  height: parent.height

                  ToggleSwitch {
                    anchors.centerIn: parent
                    visible: !entry.modelData.perItem && entry.modelData.items.length > 0
                    checked: entry.ticked > 0
                    onToggled: view.panel.toggleTarget(entry.modelData)
                  }
                  Txt {
                    anchors.centerIn: parent
                    visible: entry.modelData.perItem
                    opacity: 0.5
                    text: entry.isOpen ? "󰅀" : "󰅂"
                  }
                  MouseArea {
                    anchors.fill: parent
                    enabled: entry.modelData.perItem
                    onClicked: view.toggle(entry.modelData.id)
                  }
                }
              }

              Repeater {
                model: entry.isOpen ? entry.modelData.items : []

                Item {
                  id: row
                  required property var modelData
                  readonly property bool on: view.panel.isPicked(entry.modelData.id, modelData.key)
                  width: entry.width
                  height: Math.max(name.implicitHeight + Style.space(6), never.implicitHeight)

                  Txt {
                    id: box
                    x: Style.space(14)
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.on ? "󰄲" : "󰄱"
                    opacity: row.on ? 1 : 0.5
                    font.pixelSize: Style.font.icon
                  }
                  Txt {
                    id: name
                    anchors.left: box.right
                    anchors.leftMargin: Style.space(8)
                    anchors.right: size.left
                    anchors.rightMargin: Style.space(8)
                    anchors.verticalCenter: parent.verticalCenter
                    wrapMode: Text.WrapAnywhere
                    font.pixelSize: Style.font.bodySmall
                    text: row.modelData.label + (row.modelData.note ? " — " + row.modelData.note : "")
                  }
                  Txt {
                    id: size
                    anchors.right: never.left
                    anchors.rightMargin: Style.space(6)
                    anchors.verticalCenter: parent.verticalCenter
                    opacity: 0.6
                    font.pixelSize: Style.font.bodySmall
                    text: view.panel.human(row.modelData.bytes)
                  }
                  MouseArea {
                    anchors.fill: parent
                    onClicked: view.panel.setItems(entry.modelData, [row.modelData.key], !row.on)
                  }
                  // Declared after the row's area so it gets its own clicks.
                  Icon {
                    id: never
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    visible: entry.modelData.id !== "trash" && row.modelData.path !== null
                      && row.modelData.path.indexOf(view.home) === 0
                    iconText: "󰈉"
                    fontSize: Style.font.bodySmall
                    tooltipText: view.panel.t("exclude.item")
                    onClicked: view.panel.exclude(row.modelData.path)
                  }
                }
              }
              Action {
                visible: entry.isOpen
                x: Style.space(14)
                bordered: false
                iconText: "󰈉"
                fontSize: Style.font.caption
                text: view.panel.t("exclude.category")
                onClicked: view.panel.exclude(entry.modelData.id)
              }
            }
          }
        }
      }
    }
  }

  Column {
    id: footer
    anchors.bottom: parent.bottom
    width: parent.width
    spacing: Style.space(4)

    PanelSeparator {}
    Action {
      width: parent.width
      selected: true
      enabled: !view.panel.busy && view.panel.fresh && view.panel.pickedTargets.length > 0
      text: view.panel.t("action.clean").arg(view.panel.human(view.panel.pickedBytes))
      onClicked: view.panel.go("confirm")
    }
    Action {
      anchors.horizontalCenter: parent.horizontalCenter
      bordered: false
      fontSize: Style.font.caption
      text: view.panel.t("remember.action")
      onClicked: view.panel.remember()
    }
  }
}
