import QtQuick
import "../style"

Item {
    id: root

    property string text: ""
    property bool checked: false
    property string tone: "accent" // "accent" | "danger" | "solo" | "ok" | "mute"
    property bool pill: false
    property bool compact: false
    property bool led: false
    property bool enabledState: true
    property color customColor: "transparent"
    property int fontPixelSize: compact ? ThemeTokens.dp(9) : ThemeTokens.dp(10)
    property bool mono: true

    signal clicked()
    signal toggled(bool value)

    readonly property color toneColor: {
        if (customColor.a > 0)
            return customColor
        switch (tone) {
        case "danger": return ThemeTokens.danger
        case "mute":   return ThemeTokens.muteCol
        case "solo":   return ThemeTokens.soloCol
        case "ok":     return ThemeTokens.ok
        default:       return ThemeTokens.accent
        }
    }

    readonly property bool isSolidActive: checked && (tone === "mute" || tone === "solo" || tone === "danger")
    readonly property color bgColor: {
        if (!enabledState)
            return ThemeTokens.alphaColor(ThemeTokens.well, 0.5)
        if (isSolidActive)
            return toneColor
        if (checked)
            return ThemeTokens.alphaColor(toneColor, 0.18)
        if (mouse.pressed)
            return ThemeTokens.alphaColor(ThemeTokens.text, 0.11)
        if (mouse.containsMouse)
            return ThemeTokens.bgElev
        return ThemeTokens.card
    }

    readonly property color borderCol: {
        if (!enabledState)
            return ThemeTokens.alphaColor(ThemeTokens.hair, 0.55)
        if (checked)
            return isSolidActive ? Qt.lighter(toneColor, 1.18) : ThemeTokens.alphaColor(toneColor, 0.65)
        if (root.activeFocus)
            return ThemeTokens.accent
        if (mouse.containsMouse)
            return ThemeTokens.hairStrong
        return ThemeTokens.hair
    }

    readonly property color fgColor: {
        if (!enabledState)
            return ThemeTokens.muted
        if (isSolidActive)
            return (tone === "solo") ? "#18140b" : "#160908"
        if (checked)
            return toneColor
        if (mouse.containsMouse)
            return ThemeTokens.text
        return ThemeTokens.dim
    }

    implicitWidth: Math.max(
        compact ? ThemeTokens.dp(24) : ThemeTokens.dp(34),
        row.implicitWidth + (compact ? ThemeTokens.dp(10) : ThemeTokens.dp(14))
    )
    implicitHeight: compact ? ThemeTokens.dp(20) : ThemeTokens.dp(24)
    activeFocusOnTab: enabledState

    Keys.onReturnPressed: if (enabledState) { root.clicked(); root.toggled(!root.checked) }
    Keys.onSpacePressed: if (enabledState) { root.clicked(); root.toggled(!root.checked) }

    Rectangle {
        id: plate
        anchors.fill: parent
        radius: root.pill ? height / 2 : ThemeTokens.radiusSm
        color: root.bgColor
        border.width: 1
        border.color: root.borderCol

        Behavior on color { ColorAnimation { duration: 90 } }
        Behavior on border.color { ColorAnimation { duration: 90 } }

        // Subtle top bevel sheen for tactile hardware feel.
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 1
            height: Math.max(1, parent.height * 0.42)
            radius: Math.max(0, plate.radius - 1)
            gradient: Gradient {
                GradientStop { position: 0.0; color: ThemeTokens.alphaColor("#ffffff", root.isSolidActive ? 0.16 : 0.05) }
                GradientStop { position: 1.0; color: "transparent" }
            }
            visible: root.enabledState
        }

        Row {
            id: row
            anchors.centerIn: parent
            spacing: ThemeTokens.dp(4)

            Item {
                visible: root.led
                width: compact ? ThemeTokens.dp(5) : ThemeTokens.dp(6)
                height: width
                anchors.verticalCenter: parent.verticalCenter

                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width + ThemeTokens.dp(4)
                    height: width
                    radius: width / 2
                    visible: root.checked && root.enabledState
                    color: ThemeTokens.alphaColor(root.isSolidActive ? "#ffffff" : root.toneColor, 0.28)
                }

                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: root.checked
                           ? (root.isSolidActive ? "#18120c" : root.toneColor)
                           : ThemeTokens.alphaColor(ThemeTokens.text, 0.2)
                    border.width: 1
                    border.color: ThemeTokens.alphaColor("#000000", 0.45)
                }
            }

            Text {
                text: root.text
                color: root.fgColor
                font.family: root.mono ? ThemeTokens.fontMono : ThemeTokens.fontUi
                font.pixelSize: root.fontPixelSize
                font.weight: root.checked ? Font.DemiBold : Font.Medium
                font.letterSpacing: root.compact ? 0.3 : 0.4
                anchors.verticalCenter: parent.verticalCenter
                verticalAlignment: Text.AlignVCenter
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
            }
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        enabled: root.enabledState
        hoverEnabled: true
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            root.forceActiveFocus()
            root.clicked()
            root.toggled(!root.checked)
        }
    }
}
