import QtQuick
import qs.Commons
import qs.Commons as Commons

// One thing to pick: icon, name, a line under it, a value and a chevron.
Rectangle {
  id: root
  property string icon: ""
  property string title: ""
  property string note: ""
  property string value: ""
  property bool chevron: true
  property bool interactive: true
  signal clicked()

  width: parent ? parent.width : 0
  implicitHeight: Math.max(Style.space(34), words.implicitHeight + Style.space(12))
  radius: Style.cornerRadius
  color: area.containsMouse ? Style.hoverFillFor(Commons.Color.popups.text, Commons.Color.accent) : "transparent"

  Txt {
    id: glyph
    anchors.left: parent.left
    anchors.leftMargin: Style.space(6)
    anchors.verticalCenter: parent.verticalCenter
    visible: root.icon !== ""
    width: visible ? Style.space(24) : 0
    text: root.icon
    font.pixelSize: Style.font.icon
  }
  Column {
    id: words
    anchors.left: glyph.right
    anchors.leftMargin: root.icon !== "" ? Style.space(6) : 0
    anchors.right: amount.left
    anchors.rightMargin: Style.space(8)
    anchors.verticalCenter: parent.verticalCenter

    Txt { width: parent.width; elide: Text.ElideRight; text: root.title }
    Dim { visible: root.note !== ""; text: root.note; font.pixelSize: Style.font.caption }
  }
  Txt {
    id: amount
    anchors.right: more.visible ? more.left : parent.right
    anchors.rightMargin: Style.space(6)
    anchors.verticalCenter: parent.verticalCenter
    opacity: 0.6
    font.pixelSize: Style.font.bodySmall
    text: root.value
  }
  Txt {
    id: more
    anchors.right: parent.right
    anchors.rightMargin: Style.space(6)
    anchors.verticalCenter: parent.verticalCenter
    visible: root.chevron
    opacity: 0.5
    text: Commons.I18n.rightToLeft ? "󰅁" : "󰅂"
  }
  MouseArea {
    id: area
    anchors.fill: parent
    enabled: root.interactive
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    onClicked: root.clicked()
  }
}
