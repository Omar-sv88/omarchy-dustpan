import QtQuick
import qs.Commons
import qs.Commons as Commons

// Everything shown can be a file name: plain text only.
Text {
  textFormat: Text.PlainText
  color: Commons.Color.popups.text
  font.family: Style.font.family
  font.pixelSize: Style.font.body
}
