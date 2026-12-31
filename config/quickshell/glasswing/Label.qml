import QtQuick
Text {
    color: Theme.fg
    font.family: Theme.font
    font.pixelSize: 13
    elide: Text.ElideRight
    // a soft edge keeps light text readable on light glass
    style: color.hslLightness > 0.5 ? Text.Raised : Text.Normal
    styleColor: Qt.rgba(0, 0, 0, 0.38)
    textFormat: Text.PlainText
}
