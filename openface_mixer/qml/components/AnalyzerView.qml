import QtQuick
import LinuxFace.Gpu 1.0
import "../style"

Item {
    id: root

    readonly property var _store: (typeof store !== "undefined") ? store : null
    property bool showHeader: true
    readonly property string rateText: (_store && _store.rateText) ? _store.rateText : "48 kHz"
    readonly property string clockText: (_store && _store.clockText) ? _store.clockText : "Internal"
    readonly property string dspText: (_store && _store.dspText) ? _store.dspText : "DSP 4%"
    readonly property int dynamicOutCount: (_store && _store.outCount > 0) ? Number(_store.outCount) : 20

    signal closeRequested()

    function _syncAnalyzerChannels() {
        if (analyzerCanvas && "nOut" in analyzerCanvas) {
            analyzerCanvas.nOut = root.dynamicOutCount
        }
    }

    Component.onCompleted: _syncAnalyzerChannels()
    onDynamicOutCountChanged: _syncAnalyzerChannels()

    Connections {
        target: root._store
        ignoreUnknownSignals: true
        function onOutCountChanged() {
            root._syncAnalyzerChannels()
        }
    }

    Rectangle {
        anchors.fill: parent
        color: ThemeTokens.bg
    }

    // Header telemetry bar.
    Rectangle {
        id: header
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: ThemeTokens.dp(36)
        color: ThemeTokens.panel

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: ThemeTokens.hair
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: ThemeTokens.dp(14)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(10)

            Text {
                text: "DIGICHECK ANALYZER"
                color: ThemeTokens.text
                font.family: ThemeTokens.fontDisplay
                font.pixelSize: ThemeTokens.dp(10)
                font.letterSpacing: 1.5
                anchors.verticalCenter: parent.verticalCenter
            }

            Rectangle {
                width: 1
                height: ThemeTokens.dp(14)
                color: ThemeTokens.hairStrong
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                visible: root.rateText.length > 0 && root.clockText.indexOf(root.rateText) < 0
                text: root.rateText
                color: ThemeTokens.accent
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(10)
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: root.clockText
                color: ThemeTokens.ok
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(10)
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: root.dspText
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(10)
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: ThemeTokens.dp(12)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(8)

            ChipButton {
                text: "Reset Peaks"
                compact: true
                tone: "danger"
                onClicked: {
                    if (analyzerCanvas && typeof analyzerCanvas.resetPeak === "function")
                        analyzerCanvas.resetPeak()
                    if (root._store && typeof root._store.resetPeaks === "function")
                        root._store.resetPeaks()
                }
            }

            ChipButton {
                text: "Close"
                compact: true
                visible: root.showHeader
                onClicked: root.closeRequested()
            }
        }
    }

    // Full GPU DigiCheck analyzer canvas (level bridge, Lissajous goniometer, correlation).
    Rectangle {
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: footer.top
        anchors.margins: ThemeTokens.dp(10)
        color: ThemeTokens.well
        border.width: 1
        border.color: ThemeTokens.hairStrong
        radius: ThemeTokens.radiusMd

        GpuDigiCheckAnalyzer {
            id: analyzerCanvas
            anchors.fill: parent
            anchors.margins: ThemeTokens.dp(6)
            accentColor: ThemeTokens.accent
            okColor: ThemeTokens.ok
            warnColor: ThemeTokens.warn
            clipColor: ThemeTokens.meterClip
            bgColor: ThemeTokens.well
            textColor: ThemeTokens.text
            dimColor: ThemeTokens.dim
            rateText: root.rateText
            dspText: root.dspText
        }
    }

    // Compact footer status bar.
    Rectangle {
        id: footer
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: ThemeTokens.dp(28)
        color: ThemeTokens.panel

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 1
            color: ThemeTokens.hair
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: ThemeTokens.dp(14)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(16)

            Text {
                text: "BRIDGE  Multi-Channel Peak + RMS"
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
            }

            Text {
                text: "STEREO SCOPE  L/R Balance & Spread"
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
            }

            Text {
                text: "L/R SPREAD  -1 .. 0 .. +1"
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
            }
        }

        Text {
            anchors.right: parent.right
            anchors.rightMargin: ThemeTokens.dp(14)
            anchors.verticalCenter: parent.verticalCenter
            text: "GPU RHI RENDER"
            color: ThemeTokens.accent
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(9)
            font.letterSpacing: 0.9
        }
    }
}
