import QtQuick 2.12

Rectangle {
    id: root
    width: 540
    height: 960
    color: "#0d0f12"

    property string activeModule: "flipclock"
    property int reloadSeq: 0

    Connections {
        target: Sh
        onModulesChanged: root.reloadSeq++
    }

    Item {
        id: viewport
        anchors.centerIn: parent
        width: ScreenRotation % 180 !== 0 ? parent.height : parent.width
        height: ScreenRotation % 180 !== 0 ? parent.width : parent.height
        rotation: ScreenRotation

        Loader {
            id: tileLoader
            anchors.fill: parent
            source: ModulesDir + "/" + root.activeModule + "/Main.qml?r=" + root.reloadSeq
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: 24
            radius: 8
            color: "#2a1215"
            border.color: "#f85149"
            visible: tileLoader.status === Loader.Error

            Text {
                anchors.fill: parent
                anchors.margins: 16
                color: "#ffdcd7"
                font.family: "monospace"
                font.pixelSize: 15
                wrapMode: Text.Wrap
                text: Sh.lastError || ("Failed to load " + root.activeModule)
            }
        }
    }
}
