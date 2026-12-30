pragma ComponentBehavior: Bound

import QtQuick
import qs.Commons

// What is about to happen, before it does.
Column {
  id: view
  required property var panel
  spacing: Style.space(8)

  Repeater {
    model: view.panel.preview()

    Item {
      id: row
      required property var modelData
      width: view.width
      height: words.implicitHeight

      Column {
        id: words
        anchors.left: parent.left
        anchors.right: size.left
        anchors.rightMargin: Style.space(8)
        Txt { width: parent.width; wrapMode: Text.Wrap; text: row.modelData.name }
        Dim { text: row.modelData.detail; font.pixelSize: Style.font.caption }
      }
      Txt { id: size; anchors.right: parent.right; text: row.modelData.size }
    }
  }
  Txt {
    width: parent.width
    wrapMode: Text.Wrap
    font.bold: true
    font.pixelSize: Style.font.bodySmall
    text: [view.panel.hasPermanent ? view.panel.t("confirm.permanent") : "",
           view.panel.hasTrash ? view.panel.t("confirm.trash") : "",
           view.panel.needsSudo ? view.panel.t("confirm.sudo") : ""].filter(Boolean).join(" ")
  }
  Action {
    width: parent.width
    selected: true
    enabled: !view.panel.busy && view.panel.pickedTargets.length > 0
    text: view.panel.t("action.confirm").arg(view.panel.human(view.panel.pickedBytes))
    onClicked: view.panel.clean()
  }
  Action {
    width: parent.width
    text: view.panel.t("action.cancel")
    onClicked: view.panel.back()
  }
}
