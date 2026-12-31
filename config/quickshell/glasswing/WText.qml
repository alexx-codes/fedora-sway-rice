// Widget text. Four sizes only: 13 label, 16 body, 22 title, 60 number.
// Sentence case, normal spacing, no shadow: the frosted pane carries the contrast.
import QtQuick
Text {
    property int size: 16
    property int level: 0            // 0 main, 1 supporting, 2 quiet
    color: ["#ffffff", "#d3d5da", "#a9acb3"][level]
    font.family: size > 19 ? Theme.display : Theme.font
    font.pixelSize: size
    font.hintingPreference: Font.PreferNoHinting
    renderType: Text.NativeRendering
    textFormat: Text.PlainText
    elide: Text.ElideRight
}
