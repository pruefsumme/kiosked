import QtQuick 2.12

Rectangle {
    id: panel
    anchors.fill: parent
    gradient: Gradient {
        GradientStop { position: 0.0; color: "#191c22" }
        GradientStop { position: 1.0; color: "#0b0d10" }
    }

    property string hours: "00"
    property string minutes: "00"
    property string dateLabel: ""
    property string sysLine: ""

    function tick() {
        var now = new Date()
        var h = ("0" + now.getHours()).slice(-2)
        var m = ("0" + now.getMinutes()).slice(-2)
        hours = h
        minutes = m
        dateLabel = Qt.formatDate(now, "dddd, d MMMM")
    }

    Timer {
        interval: 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: panel.tick()
    }

    Timer {
        interval: 10000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            if (typeof Sh !== "undefined")
                panel.sysLine = Sh.run("awk '{printf \"up %.0fm\", $1/60}' /proc/uptime")
        }
    }

    Row {
        id: cards
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -28
        spacing: 28

        Repeater {
            model: [panel.hours, panel.minutes]

            Rectangle {
                width: 340
                height: 280
                radius: 22
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#f6f7f9" }
                    GradientStop { position: 0.49; color: "#dcdFe4" }
                    GradientStop { position: 0.51; color: "#c8ccd2" }
                    GradientStop { position: 1.0; color: "#eff1f4" }
                }
                border.color: "#ffffff"
                border.width: 2

                Text {
                    anchors.centerIn: parent
                    text: modelData
                    color: "#15171a"
                    font.pixelSize: 210
                    font.bold: true
                }

                // Split-flap hinge seam
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    height: 4
                    color: "#22000000"
                }
            }
        }
    }

    Row {
        anchors.top: cards.bottom
        anchors.topMargin: 24
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 40

        Text {
            text: panel.dateLabel
            color: "#e6edf3"
            font.pixelSize: 26
        }

        Text {
            text: panel.sysLine
            color: "#8b949e"
            font.pixelSize: 24
        }
    }
}
