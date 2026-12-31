import QtQuick
Rectangle {
    id: f
    // Typing would break a binding on `text`, so callers bind `value` and the
    // field copies it in whenever it is not being edited.
    property string value: ""
    readonly property alias text: input.text
    onValueChanged: if (!input.activeFocus) input.text = value
    property string placeholder: ""
    property alias input: input
    signal submitted(string t)     // Enter, or focus leaving after a change
    signal cancelled()
    property string before: ""
    implicitHeight: 32
    radius: 11
    color: Qt.rgba(0, 0, 0, 0.26)
    border.width: 1
    border.color: input.activeFocus ? Theme.accent : Theme.faint
    TextInput {
        id: input
        anchors { fill: parent; leftMargin: 11; rightMargin: 11 }
        verticalAlignment: TextInput.AlignVCenter
        clip: true; selectByMouse: true
        color: Theme.fg; selectionColor: Theme.accent; selectedTextColor: "#101218"
        font.family: Theme.font; font.pixelSize: 13
        onActiveFocusChanged: { if (activeFocus) f.before = text; else { if (text !== f.before) f.submitted(text); text = f.value; } }
        Keys.onReturnPressed: focus = false
        Keys.onEnterPressed: focus = false
        Keys.onEscapePressed: { text = f.before; focus = false; f.cancelled(); }
    }
    Label { anchors { fill: parent; leftMargin: 11; rightMargin: 11 } verticalAlignment: Text.AlignVCenter; visible: !input.text && !input.activeFocus; text: f.placeholder; color: Theme.dim }
}
