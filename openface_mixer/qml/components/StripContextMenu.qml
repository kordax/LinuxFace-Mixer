import QtQuick
import QtQuick.Controls
import "../style"

Menu {
    id: root

    property var strip: null
    property bool handleActionsInternally: true
    property bool _hasFxClipboard: false
    property bool _hasMixClipboard: false
    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property bool _supportsFx: Boolean(root.strip !== null && root._store && root._store.hasFx && (root._kind === "in" || root._kind === "out"))
    readonly property bool _canPasteFx: Boolean(root._supportsFx && ((root._store && root._store.hasFxClipboard !== undefined) ? root._store.hasFxClipboard : root._hasFxClipboard))
    readonly property bool _canPasteMix: Boolean(root.strip !== null && root._mixPair >= 0 && ((root._store && root._store.hasMixClipboard !== undefined) ? root._store.hasMixClipboard : root._hasMixClipboard))

    signal renameRequested(var stripObj)
    signal colorSelected(var stripObj, string hexColor)
    signal faderResetRequested(var stripObj)
    signal faderInfRequested(var stripObj)
    signal copyEffectsRequested(var stripObj)
    signal pasteEffectsRequested(var stripObj)
    signal copyMixRequested(var stripObj)
    signal pasteMixRequested(var stripObj)
    signal clearSendsRequested(var stripObj)
    signal hideRequested(var stripObj)

    modal: false
    padding: ThemeTokens.dp(4)

    function openFor(targetStrip) {
        root.strip = targetStrip
        root.popup()
    }

    readonly property string _key: (root.strip && root.strip.key !== undefined) ? String(root.strip.key) : ""
    readonly property string _kind: (root.strip && root.strip.kind !== undefined) ? String(root.strip.kind) : ""
    readonly property int _mixPair: {
        if (!root.strip) return -1
        if (root._kind === "out" && root.strip.index !== undefined) return Number(root.strip.index)
        if (root.strip.submixPair !== undefined) return Number(root.strip.submixPair)
        return -1
    }

    function _callStore(methodName, args) {
        if (!_store || typeof _store[methodName] !== "function")
            return false
        _store[methodName].apply(_store, args)
        return true
    }

    MenuItem {
        text: "Rename..."
        enabled: root.strip !== null
        onTriggered: {
            root.renameRequested(root.strip)
            renamePopup.openFor(root.strip)
        }
    }

    Menu {
        title: "Color"
        enabled: root.strip !== null
        padding: ThemeTokens.dp(4)

        Repeater {
            model: ThemeTokens.colorPresets
            delegate: MenuItem {
                required property var modelData
                text: modelData.name
                onTriggered: {
                    if (root.handleActionsInternally && root.strip)
                        root._callStore("setStripColor", [root._key, modelData.hex])
                    root.colorSelected(root.strip, modelData.hex)
                }
                contentItem: Row {
                    spacing: ThemeTokens.dp(8)
                    Rectangle {
                        width: ThemeTokens.dp(10)
                        height: ThemeTokens.dp(10)
                        radius: width / 2
                        color: modelData.hex
                        anchors.verticalCenter: parent.verticalCenter
                        border.width: 1
                        border.color: ThemeTokens.alphaColor("#000000", 0.5)
                    }
                    Text {
                        text: modelData.name
                        color: ThemeTokens.text
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }

        MenuSeparator {}

        MenuItem {
            text: "Reset Color"
            onTriggered: {
                if (root.handleActionsInternally && root.strip)
                    root._callStore("setStripColor", [root._key, ""])
                root.colorSelected(root.strip, "")
            }
        }
    }

    MenuSeparator {}

    MenuItem {
        text: "Fader to 0 dB"
        enabled: root.strip !== null
        onTriggered: {
            if (root.handleActionsInternally && root.strip)
                root._callStore("setStripDb", [root._key, 0.0])
            root.faderResetRequested(root.strip)
        }
    }

    MenuItem {
        text: "Fader to -inf"
        enabled: root.strip !== null
        onTriggered: {
            if (root.handleActionsInternally && root.strip)
                root._callStore("setStripDb", [root._key, -120.0])
            root.faderInfRequested(root.strip)
        }
    }

    MenuSeparator {}

    MenuItem {
        text: "Copy Effects"
        enabled: root._supportsFx
        onTriggered: {
            root._hasFxClipboard = true
            if (root.handleActionsInternally && root.strip)
                root._callStore("copyFx", [root._key])
            root.copyEffectsRequested(root.strip)
        }
    }

    MenuItem {
        text: "Paste Effects"
        enabled: root._canPasteFx
        onTriggered: {
            if (root.handleActionsInternally && root.strip)
                root._callStore("pasteFx", [root._key])
            root.pasteEffectsRequested(root.strip)
        }
    }

    MenuSeparator {}

    MenuItem {
        id: stereoLinkItem
        text: "Stereo Link"
        visible: Boolean(root.strip && root.strip.canStereo)
        height: visible ? implicitHeight : 0
        topPadding: visible ? ThemeTokens.dp(4) : 0
        bottomPadding: visible ? ThemeTokens.dp(4) : 0
        checkable: false
        onTriggered: {
            if (root.strip)
                root._callStore("setStripStereo", [root._key, !Boolean(root.strip.stereo)])
        }
        contentItem: Row {
            spacing: ThemeTokens.dp(8)
            Rectangle {
                width: ThemeTokens.dp(10)
                height: ThemeTokens.dp(10)
                radius: ThemeTokens.dp(2)
                anchors.verticalCenter: parent.verticalCenter
                color: Boolean(root.strip && root.strip.stereo) ? ThemeTokens.accent : "transparent"
                border.width: 1
                border.color: Boolean(root.strip && root.strip.stereo) ? ThemeTokens.accent : ThemeTokens.hairStrong
            }
            Text {
                text: stereoLinkItem.text
                color: ThemeTokens.text
                font.family: ThemeTokens.fontUi
                font.pixelSize: ThemeTokens.dp(11)
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    Menu {
        title: "Fader Group"
        enabled: root.strip !== null
        padding: ThemeTokens.dp(4)
        Repeater {
            model: [0, 1, 2, 3, 4]
            delegate: MenuItem {
                required property int modelData
                readonly property bool isActive: Number(root.strip && root.strip.faderGroup !== undefined ? root.strip.faderGroup : 0) === modelData
                text: modelData === 0 ? "None" : ("Group " + modelData)
                checkable: false
                onTriggered: root._callStore("setStripGroup", ["fader", root._key, modelData])
                contentItem: Row {
                    spacing: ThemeTokens.dp(8)
                    Rectangle {
                        width: ThemeTokens.dp(6)
                        height: ThemeTokens.dp(6)
                        radius: width / 2
                        anchors.verticalCenter: parent.verticalCenter
                        color: isActive ? ThemeTokens.accent : "transparent"
                        border.width: 1
                        border.color: isActive ? ThemeTokens.accent : ThemeTokens.hairStrong
                    }
                    Text {
                        text: modelData === 0 ? "None" : ("Group " + modelData)
                        color: isActive ? ThemeTokens.accent : ThemeTokens.text
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: isActive ? Font.DemiBold : Font.Normal
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    Menu {
        title: "Mute Group"
        enabled: root.strip !== null && root._kind !== "out"
        padding: ThemeTokens.dp(4)
        Repeater {
            model: [0, 1, 2, 3, 4]
            delegate: MenuItem {
                required property int modelData
                readonly property bool isActive: Number(root.strip && root.strip.muteGroup !== undefined ? root.strip.muteGroup : 0) === modelData
                text: modelData === 0 ? "None" : ("Group " + modelData)
                checkable: false
                onTriggered: root._callStore("setStripGroup", ["mute", root._key, modelData])
                contentItem: Row {
                    spacing: ThemeTokens.dp(8)
                    Rectangle {
                        width: ThemeTokens.dp(6)
                        height: ThemeTokens.dp(6)
                        radius: width / 2
                        anchors.verticalCenter: parent.verticalCenter
                        color: isActive ? ThemeTokens.muteCol : "transparent"
                        border.width: 1
                        border.color: isActive ? ThemeTokens.muteCol : ThemeTokens.hairStrong
                    }
                    Text {
                        text: modelData === 0 ? "None" : ("Group " + modelData)
                        color: isActive ? ThemeTokens.muteCol : ThemeTokens.text
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: isActive ? Font.DemiBold : Font.Normal
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    Menu {
        title: "Solo Group"
        enabled: root.strip !== null && root._kind !== "out"
        padding: ThemeTokens.dp(4)
        Repeater {
            model: [0, 1, 2, 3, 4]
            delegate: MenuItem {
                required property int modelData
                readonly property bool isActive: Number(root.strip && root.strip.soloGroup !== undefined ? root.strip.soloGroup : 0) === modelData
                text: modelData === 0 ? "None" : ("Group " + modelData)
                checkable: false
                onTriggered: root._callStore("setStripGroup", ["solo", root._key, modelData])
                contentItem: Row {
                    spacing: ThemeTokens.dp(8)
                    Rectangle {
                        width: ThemeTokens.dp(6)
                        height: ThemeTokens.dp(6)
                        radius: width / 2
                        anchors.verticalCenter: parent.verticalCenter
                        color: isActive ? ThemeTokens.soloCol : "transparent"
                        border.width: 1
                        border.color: isActive ? ThemeTokens.soloCol : ThemeTokens.hairStrong
                    }
                    Text {
                        text: modelData === 0 ? "None" : ("Group " + modelData)
                        color: isActive ? ThemeTokens.soloCol : ThemeTokens.text
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: isActive ? Font.DemiBold : Font.Normal
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    Menu {
        title: "Mirror Submix"
        enabled: root.strip !== null && root._kind === "out"
        padding: ThemeTokens.dp(4)
        MenuItem {
            readonly property bool isActive: !(root.strip && root.strip.mirror)
            text: "Off"
            checkable: false
            onTriggered: {
                if (root.strip)
                    root._callStore("removeMirror", [Number(root.strip.index)])
            }
            contentItem: Row {
                spacing: ThemeTokens.dp(8)
                Rectangle {
                    width: ThemeTokens.dp(6)
                    height: ThemeTokens.dp(6)
                    radius: width / 2
                    anchors.verticalCenter: parent.verticalCenter
                    color: parent.parent.isActive ? ThemeTokens.accent : "transparent"
                    border.width: 1
                    border.color: parent.parent.isActive ? ThemeTokens.accent : ThemeTokens.hairStrong
                }
                Text {
                    text: "Off"
                    color: parent.parent.isActive ? ThemeTokens.accent : ThemeTokens.text
                    font.family: ThemeTokens.fontUi
                    font.pixelSize: ThemeTokens.dp(11)
                    font.weight: parent.parent.isActive ? Font.DemiBold : Font.Normal
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
        MenuSeparator {}
        Repeater {
            model: (root._store && root._store.outputPairs) ? root._store.outputPairs : []
            delegate: MenuItem {
                required property var modelData
                readonly property bool isActive: Boolean(root.strip && root.strip.mirror && Number(root.strip.mirrorSrc) === Number(modelData.value))
                text: String(modelData.label || ("Pair " + modelData.value))
                enabled: root.strip !== null && Number(modelData.value) !== Number(root.strip.index)
                checkable: false
                onTriggered: {
                    if (root.strip)
                        root._callStore("setMirror", [Number(root.strip.index), Number(modelData.value)])
                }
                contentItem: Row {
                    spacing: ThemeTokens.dp(8)
                    Rectangle {
                        width: ThemeTokens.dp(6)
                        height: ThemeTokens.dp(6)
                        radius: width / 2
                        anchors.verticalCenter: parent.verticalCenter
                        color: isActive ? ThemeTokens.accent : "transparent"
                        border.width: 1
                        border.color: isActive ? ThemeTokens.accent : ThemeTokens.hairStrong
                    }
                    Text {
                        text: String(modelData.label || ("Pair " + modelData.value))
                        color: isActive ? ThemeTokens.accent : ThemeTokens.text
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: isActive ? Font.DemiBold : Font.Normal
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    MenuSeparator {}

    MenuItem {
        text: "Copy Mix / Sends"
        enabled: root.strip !== null && root._mixPair >= 0
        onTriggered: {
            root._hasMixClipboard = true
            if (root.handleActionsInternally && root._mixPair >= 0)
                root._callStore("copyMixFrom", [root._mixPair])
            root.copyMixRequested(root.strip)
        }
    }

    MenuItem {
        text: "Paste Mix / Sends"
        enabled: root._canPasteMix
        onTriggered: {
            if (root.handleActionsInternally && root._mixPair >= 0)
                root._callStore("pasteMixTo", [root._mixPair])
            root.pasteMixRequested(root.strip)
        }
    }

    MenuItem {
        text: "Clear Sends"
        enabled: root.strip !== null && (root._kind === "in" || root._kind === "play")
        onTriggered: {
            if (root.handleActionsInternally && root.strip)
                root._callStore("clearSends", [root._key])
            root.clearSendsRequested(root.strip)
        }
    }

    MenuSeparator {}

    MenuItem {
        text: "Hide Channel"
        enabled: root.strip !== null
        onTriggered: {
            if (root.handleActionsInternally && root.strip)
                root._callStore("setStripHidden", [root._key, true])
            root.hideRequested(root.strip)
        }
    }

    Popup {
        id: renamePopup
        property var targetStrip: null
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        anchors.centerIn: Overlay.overlay
        width: ThemeTokens.dp(240)
        padding: ThemeTokens.dp(12)

        background: Rectangle {
            color: ThemeTokens.panel
            border.width: 1
            border.color: ThemeTokens.hairStrong
            radius: ThemeTokens.radiusMd
        }

        function openFor(s) {
            if (!s)
                return
            targetStrip = s
            renameInput.text = s.name || s.label || ""
            renamePopup.open()
            renameInput.forceActiveFocus()
            renameInput.selectAll()
        }

        Column {
            width: parent.width
            spacing: ThemeTokens.dp(8)

            Text {
                text: "RENAME CHANNEL"
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                font.letterSpacing: 1.0
            }

            TextField {
                id: renameInput
                width: parent.width
                placeholderText: "Channel name"
                Keys.onEscapePressed: (ev) => {
                    renamePopup.close()
                    ev.accepted = true
                }
                onAccepted: {
                    if (renamePopup.targetStrip) {
                        root._callStore("setStripName", [String(renamePopup.targetStrip.key || ""), text.trim()])
                    }
                    renamePopup.close()
                }
            }

            Row {
                anchors.right: parent.right
                spacing: ThemeTokens.dp(6)

                ChipButton {
                    text: "Cancel"
                    compact: true
                    onClicked: renamePopup.close()
                }

                ChipButton {
                    text: "Save"
                    compact: true
                    checked: true
                    tone: "accent"
                    onClicked: {
                        if (renamePopup.targetStrip) {
                            root._callStore("setStripName", [String(renamePopup.targetStrip.key || ""), renameInput.text.trim()])
                        }
                        renamePopup.close()
                    }
                }
            }
        }
    }
}
