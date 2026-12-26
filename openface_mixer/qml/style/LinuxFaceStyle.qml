import QtQuick
import Qt.labs.StyleKit

Style {
    id: linuxFaceStyle

    fonts {
        system: Qt.font({ family: ThemeTokens.fontUi, pixelSize: ThemeTokens.dp(11) })
        button: Qt.font({ family: ThemeTokens.fontUi, pixelSize: ThemeTokens.dp(11), weight: Font.Medium })
        checkBox: Qt.font({ family: ThemeTokens.fontUi, pixelSize: ThemeTokens.dp(11) })
        comboBox: Qt.font({ family: ThemeTokens.fontMono, pixelSize: ThemeTokens.dp(10) })
        textField: Qt.font({ family: ThemeTokens.fontUi, pixelSize: ThemeTokens.dp(11) })
        itemDelegate: Qt.font({ family: ThemeTokens.fontUi, pixelSize: ThemeTokens.dp(11) })
        label: Qt.font({ family: ThemeTokens.fontUi, pixelSize: ThemeTokens.dp(11) })
    }

    control {
        spacing: ThemeTokens.dp(6)
        padding: ThemeTokens.dp(6)

        text {
            color: ThemeTokens.text
        }

        background {
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hair
        }

        hovered {
            background.border.color: ThemeTokens.hairStrong
        }

        focused {
            background.border.color: ThemeTokens.accent
        }

        disabled {
            background.color: ThemeTokens.alphaColor(ThemeTokens.well, 0.55)
            background.border.color: ThemeTokens.alphaColor(ThemeTokens.hair, 0.5)
            text.color: ThemeTokens.muted
        }
    }

    button {
        padding: ThemeTokens.dp(6)
        background {
            height: ThemeTokens.dp(28)
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.card
            border.width: 1
            border.color: ThemeTokens.hairStrong
        }
        text {
            color: ThemeTokens.soft
            alignment: Qt.AlignCenter
        }
        hovered {
            background.color: ThemeTokens.bgElev
            background.border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.45)
            text.color: ThemeTokens.text
        }
        pressed {
            background.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.18)
            background.border.color: ThemeTokens.accent
            text.color: ThemeTokens.accent
        }
        checked {
            background.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.18)
            background.border.color: ThemeTokens.accent
            text.color: ThemeTokens.accent
        }
    }

    comboBox {
        padding: ThemeTokens.dp(6)
        background {
            width: ThemeTokens.dp(120)
            height: ThemeTokens.dp(26)
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hairStrong
        }
        text {
            color: ThemeTokens.text
            alignment: Qt.AlignVCenter | Qt.AlignLeft
        }
        indicator {
            color: "transparent"
            border.width: 0
            alignment: Qt.AlignRight | Qt.AlignVCenter
            foreground {
                width: ThemeTokens.dp(9)
                height: ThemeTokens.dp(9)
                alignment: Qt.AlignCenter
                color: "transparent"
                image.color: ThemeTokens.dim
                image.fillMode: Image.PreserveAspectFit
                image.source: "qrc:/qt-project.org/imports/QtQuick/Controls/Basic/images/drop-indicator.png"
            }
        }
        hovered {
            background.color: ThemeTokens.bgElev
            background.border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.5)
        }
        pressed {
            background.border.color: ThemeTokens.accent
        }
        focused {
            background.border.color: ThemeTokens.accent
        }
    }

    popup {
        padding: ThemeTokens.dp(4)
        background {
            radius: ThemeTokens.radiusMd
            color: ThemeTokens.panel
            border.width: 1
            border.color: ThemeTokens.hairStrong
        }
    }

    itemDelegate {
        padding: ThemeTokens.dp(6)
        text {
            color: ThemeTokens.text
            alignment: Qt.AlignLeft | Qt.AlignVCenter
        }
        background {
            height: ThemeTokens.dp(26)
            radius: ThemeTokens.radiusSm
            color: "transparent"
            border.width: 0
        }
        hovered {
            background.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.16)
            text.color: ThemeTokens.text
        }
        highlighted {
            background.color: ThemeTokens.accent
            text.color: ThemeTokens.accentInk
        }
        disabled {
            text.color: ThemeTokens.muted
        }
    }

    slider {
        padding: ThemeTokens.dp(4)
        background {
            visible: false
        }
        indicator {
            width: ThemeTokens.dp(120)
            height: ThemeTokens.dp(6)
            radius: ThemeTokens.dp(3)
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hairStrong
            foreground {
                height: ThemeTokens.dp(6)
                radius: ThemeTokens.dp(3)
                color: ThemeTokens.accent
            }
        }
        handle {
            width: ThemeTokens.dp(14)
            height: ThemeTokens.dp(14)
            radius: ThemeTokens.dp(7)
            color: ThemeTokens.accent
            border.width: 1
            border.color: ThemeTokens.accentInk
        }
        hovered {
            indicator.border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.65)
            handle.border.color: ThemeTokens.text
        }
        pressed {
            handle.color: Qt.lighter(ThemeTokens.accent, 1.12)
            handle.border.color: ThemeTokens.text
        }
        focused {
            indicator.border.color: ThemeTokens.accent
        }
        disabled {
            indicator.color: ThemeTokens.alphaColor(ThemeTokens.well, 0.55)
            indicator.border.color: ThemeTokens.alphaColor(ThemeTokens.hair, 0.5)
            indicator.foreground.color: ThemeTokens.muted
            handle.color: ThemeTokens.muted
        }
    }

    checkBox {
        spacing: ThemeTokens.dp(6)
        background.visible: false
        indicator {
            width: ThemeTokens.dp(15)
            height: ThemeTokens.dp(15)
            radius: Math.max(2, ThemeTokens.radiusSm - 1)
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hairStrong
            foreground {
                fillWidth: true
                fillHeight: true
                color: "transparent"
                visible: false
                image.color: ThemeTokens.accentInk
                image.source: "qrc:/qt-project.org/imports/QtQuick/Controls/Basic/images/check.png"
            }
        }
        text {
            color: ThemeTokens.soft
            alignment: Qt.AlignVCenter | Qt.AlignLeft
        }
        hovered {
            indicator.border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.65)
            text.color: ThemeTokens.text
        }
        checked {
            indicator.color: ThemeTokens.accent
            indicator.border.color: ThemeTokens.accent
            indicator.foreground.visible: true
            text.color: ThemeTokens.text
        }
    }

    scrollBar {
        padding: 0
        background {
            width: ThemeTokens.dp(8)
            height: ThemeTokens.dp(8)
            radius: ThemeTokens.dp(4)
            color: ThemeTokens.alphaColor(ThemeTokens.bg, 0.45)
            border.width: 0
        }
        indicator {
            width: ThemeTokens.dp(8)
            height: ThemeTokens.dp(8)
            fillWidth: true
            radius: ThemeTokens.dp(4)
            color: "transparent"
            border.width: 0
            foreground {
                fillWidth: true
                fillHeight: true
                margins: 1
                radius: ThemeTokens.dp(3)
                color: ThemeTokens.hairStrong
            }
        }
        vertical {
            indicator {
                fillWidth: false
                fillHeight: true
            }
        }
        hovered {
            indicator.foreground.color: ThemeTokens.dim
        }
        pressed {
            indicator.foreground.color: ThemeTokens.accent
        }
    }

    toolTip {
        text {
            padding: ThemeTokens.dp(6)
            color: ThemeTokens.text
        }
        background {
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.panel
            border.width: 1
            border.color: ThemeTokens.hairStrong
        }
    }

    textField {
        padding: ThemeTokens.dp(6)
        text {
            color: ThemeTokens.text
            alignment: Qt.AlignVCenter
        }
        background {
            width: ThemeTokens.dp(140)
            height: ThemeTokens.dp(26)
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hairStrong
            gradient: null
        }
        focused {
            background.border.color: ThemeTokens.accent
        }
    }

    menu {
        padding: ThemeTokens.dp(4)
        background {
            width: ThemeTokens.dp(188)
            radius: ThemeTokens.radiusMd
            color: ThemeTokens.panel
            border.width: 1
            border.color: ThemeTokens.hairStrong
        }
    }

    menuItem {
        padding: ThemeTokens.dp(6)
        text {
            color: ThemeTokens.text
            alignment: Qt.AlignLeft | Qt.AlignVCenter
        }
        background {
            height: ThemeTokens.dp(26)
            radius: ThemeTokens.radiusSm
            color: "transparent"
            border.width: 0
        }
        indicator {
            color: "transparent"
            border.width: 0
            foreground {
                color: "transparent"
                image.color: ThemeTokens.accent
                image.fillMode: Image.PreserveAspectFit
                alignment: Qt.AlignCenter
            }
        }
        hovered {
            background.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.16)
            text.color: ThemeTokens.text
        }
        disabled {
            text.color: ThemeTokens.muted
        }
    }
}
