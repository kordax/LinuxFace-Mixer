import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Item {
    id: root

    // Integration contract with Main.qml
    readonly property bool handlesMatrixView: true
    readonly property bool handlesAnalyzerView: true
    readonly property bool handlesRoomEqView: false

    readonly property var _store: (typeof store !== "undefined" && store !== null) ? store : null
    readonly property var _app: (typeof appController !== "undefined" && appController !== null) ? appController : null

    // Local UI state
    property string sideTab: "outputs" // "outputs" | "dsp"
    property int contextSlotIndex: -1

    // Cacao Espresso & Honey Gold palette (Prototype 11 1-to-1)
    readonly property color colBgVoid: "#12100d"
    readonly property color colBgGlow: "#1e1913"
    readonly property color colBgSurface: "#1a1713"
    readonly property color colBgElevated: "#26211a"
    readonly property color colBgElevatedHi: "#302920"
    readonly property color colBgRecess: "#0e0c09"
    readonly property color colTextPrimary: "#f7f1e4"
    readonly property color colTextSecondary: "#bfb29b"
    readonly property color colTextMuted: "#9b8e78"
    readonly property color colGold: "#e5c279"
    readonly property color colGoldBright: "#f0ce8e"
    readonly property color colGoldDeep: "#a58240"
    readonly property color colGoldSoft: Qt.rgba(229 / 255, 194 / 255, 121 / 255, 0.14)
    readonly property color colGoldBorder: Qt.rgba(229 / 255, 194 / 255, 121 / 255, 0.28)
    readonly property color colDivider: "#443a2b"
    readonly property color colDividerSoft: Qt.rgba(68 / 255, 58 / 255, 43 / 255, 0.55)
    readonly property color colSage: "#bddba7"
    readonly property color colSageSoft: Qt.rgba(189 / 255, 219 / 255, 167 / 255, 0.16)
    readonly property color colClip: "#ffb6ad"
    readonly property color colRecRed: "#ef6a5b"
    readonly property color colDarkInk: "#16120c"

    // Reactive store snapshots with safe null fallbacks
    readonly property string activeViewMode: (_store && _store.viewMode) ? String(_store.viewMode) : "mixer"
    readonly property string activeBankFilter: (_store && _store.bankFilter) ? String(_store.bankFilter) : "all"
    readonly property string deviceLabel: (_store && _store.deviceShortName) ? String(_store.deviceShortName)
                                        : ((_store && _store.deviceName) ? String(_store.deviceName) : "Fireface UCX II")
    readonly property string rateLabel: (_store && _store.rateText) ? String(_store.rateText) : "48 kHz"
    readonly property string clockLabel: {
        if (!_store || !_store.clockSource)
            return "Internal"
        var raw = String(_store.clockSource)
        if (raw.length === 0)
            return "Internal"
        return raw.charAt(0).toUpperCase() + raw.slice(1)
    }
    readonly property string dspLabel: (_store && _store.dspText) ? String(_store.dspText) : "DSP 0%"
    readonly property string statusTone: (_store && _store.statusTone) ? String(_store.statusTone) : "muted"
    readonly property string submixName: (_store && _store.activeSubmixName) ? String(_store.activeSubmixName) : "Main Out"
    readonly property int selectedSubmix: (_store && _store.selectedSubmix !== undefined) ? Number(_store.selectedSubmix) : 0
    readonly property string focusedKey: (_store && _store.focusedKey) ? String(_store.focusedKey) : ""
    readonly property var focusedStrip: (_store && _store.focusedStrip) ? _store.focusedStrip : null
    readonly property var slotsModel: (_store && _store.slotsList) ? _store.slotsList : []
    readonly property var outStripsModel: {
        if (!_store || !_store.outStrips)
            return []
        var out = []
        for (let i = 0; i < _store.outStrips.length; ++i) {
            if (!_store.outStrips[i].hidden)
                out.push(_store.outStrips[i])
        }
        return out
    }
    readonly property var filteredStrips: {
        if (!_store)
            return []
        var src = []
        if (activeBankFilter === "in")
            src = _store.inStrips || []
        else if (activeBankFilter === "play")
            src = _store.playStrips || []
        else if (activeBankFilter === "out")
            src = _store.outStrips || []
        else
            src = (_store.inStrips || []).concat(_store.playStrips || []).concat(_store.outStrips || [])
        var visible = []
        for (let i = 0; i < src.length; ++i) {
            let item = src[i]
            if (item && !item.hidden)
                visible.push(item)
        }
        return visible
    }

    readonly property int mainPair: (_store && _store.mainPair !== undefined) ? Number(_store.mainPair) : 0
    readonly property int activeMainPair: (_store && _store.activeMainPair !== undefined) ? Number(_store.activeMainPair) : mainPair
    readonly property int phonesPair: (_store && _store.phonesPair !== undefined) ? Number(_store.phonesPair) : 1
    readonly property int activePhonesPair: (_store && _store.activePhonesPair !== undefined) ? Number(_store.activePhonesPair) : phonesPair
    readonly property real mainDbVal: (_store && _store.mainDb !== undefined) ? Number(_store.mainDb) : -12.0
    readonly property string mainDbLabel: (_store && _store.mainDbText) ? String(_store.mainDbText) : "-12.0 dB"
    readonly property bool mainMuted: _store ? Boolean(_store.mainMuted) : false
    readonly property real phonesDbVal: (_store && _store.phonesDb !== undefined) ? Number(_store.phonesDb) : -18.0
    readonly property string phonesDbLabel: (_store && _store.phonesDbText) ? String(_store.phonesDbText) : "-18.0 dB"
    readonly property bool storeArmed: _store ? Boolean(_store.storeArmed) : false
    readonly property bool trimOn: _store ? Boolean(_store.trimOn) : false
    readonly property bool dimOn: _store ? Boolean(_store.dimOn) : false
    readonly property bool monoOn: _store ? Boolean(_store.monoOn) : false
    readonly property bool speakerBOn: _store ? Boolean(_store.speakerBOn) : false
    readonly property bool speakerBAvailable: _store ? Boolean(_store.speakerBAvailable) : false
    readonly property bool talkbackOn: _store ? Boolean(_store.talkbackOn) : false
    readonly property bool extInOn: _store ? Boolean(_store.extInOn) : false
    readonly property int cuePair: (_store && _store.cuePair !== undefined) ? Number(_store.cuePair) : -1

    function closeDrawer() {
        if (sideTab === "dsp") {
            sideTab = "outputs"
            return true
        }
        return false
    }

    function callStore(methodName, args) {
        if (!_store || typeof _store[methodName] !== "function")
            return
        _store[methodName].apply(_store, args || [])
    }

    function openSettings() {
        if (_app && typeof _app.toggleSettings === "function")
            _app.toggleSettings()
    }

    function formatPanLabel(p) {
        var v = Number(p || 0)
        if (Math.abs(v) < 0.015)
            return "C"
        return (v < 0 ? "L" : "R") + Math.round(Math.abs(v) * 100)
    }

    function stripKindDot(kind) {
        if (kind === "play")
            return colSage
        if (kind === "out")
            return colGoldBright
        return colGold
    }

    function stripHwTag(strip) {
        if (!strip)
            return ""
        var k = String(strip.kind || "in")
        var idx = Number(strip.index || 0)
        if (k === "play")
            return strip.stereo ? ("PB " + (idx + 1) + "/" + (idx + 2)) : ("PB " + (idx + 1))
        if (k === "out")
            return "OUT " + (idx + 1)
        return strip.stereo ? ("IN " + (idx + 1) + "/" + (idx + 2)) : ("IN " + (idx + 1))
    }

    function stripRoleBadge(strip) {
        if (!strip)
            return ""
        if (strip.isMain)
            return "MAIN"
        if (strip.isSpeakerB)
            return "SPK B"
        if (strip.isPhones)
            return "PH"
        if (strip.isCue)
            return "CUE"
        if (strip.kind === "out")
            return "BUS"
        return ""
    }

    // ==================== ROOT WARM ESPRESSO CANVAS ====================
    Rectangle {
        id: rootCanvas
        anchors.fill: parent
        color: root.colBgVoid

        // Lightweight warm espresso glow anchored near top center (no full-window blur pass)
        Item {
            id: glowLayer
            anchors.fill: parent
            clip: true

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: Math.max(ThemeTokens.dp(320), parent.height * 0.62)
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.rgba(34 / 255, 28 / 255, 21 / 255, 0.88) }
                    GradientStop { position: 0.45; color: Qt.rgba(26 / 255, 21 / 255, 16 / 255, 0.42) }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }

            Rectangle {
                width: Math.max(ThemeTokens.dp(640), parent.width * 0.72)
                height: Math.max(ThemeTokens.dp(220), parent.height * 0.34)
                anchors.horizontalCenter: parent.horizontalCenter
                y: -height * 0.56
                radius: height * 0.5
                color: Qt.rgba(229 / 255, 194 / 255, 121 / 255, 0.045)
            }
        }
    }

    // ==================== TOPBAR (56dp) ====================
    Rectangle {
        id: topbar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: ThemeTokens.dp(56)
        z: 20

        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(26 / 255, 23 / 255, 19 / 255, 0.96) }
            GradientStop { position: 1.0; color: Qt.rgba(20 / 255, 17 / 255, 14 / 255, 0.90) }
        }

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: root.colDividerSoft
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: ThemeTokens.dp(18)
            anchors.rightMargin: ThemeTokens.dp(18)
            spacing: ThemeTokens.dp(12)

            // Left: Brand + Device
            Row {
                id: brandCluster
                Layout.alignment: Qt.AlignVCenter
                spacing: ThemeTokens.dp(10)

                Rectangle {
                    width: ThemeTokens.dp(30)
                    height: ThemeTokens.dp(30)
                    radius: ThemeTokens.dp(8)
                    color: root.colBgElevated
                    border.width: 1
                    border.color: root.colDividerSoft
                    anchors.verticalCenter: parent.verticalCenter

                    Image {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(2)
                        source: "../../linuxface-mixer.svg"
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        mipmap: true
                    }
                }

                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: ThemeTokens.dp(8)

                    Text {
                        text: "LINUXFACE MIXER"
                        color: root.colTextPrimary
                        font.family: ThemeTokens.fontDisplay
                        font.pixelSize: ThemeTokens.dp(11)
                        font.letterSpacing: 0.6
                        anchors.baseline: hwNameText.baseline
                    }

                    Text {
                        id: hwNameText
                        text: root.deviceLabel
                        color: root.colTextMuted
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: Font.Normal
                        elide: Text.ElideRight
                        maximumLineCount: 1
                    }
                }
            }

            Item { Layout.fillWidth: true }

            // Center: Pill Workspace Nav (Mixer | Matrix | Analyzer)
            Rectangle {
                id: workspaceNav
                Layout.alignment: Qt.AlignVCenter
                height: ThemeTokens.dp(36)
                radius: height / 2
                color: root.colBgRecess
                border.width: 1
                border.color: root.colDividerSoft
                implicitWidth: navRow.implicitWidth + ThemeTokens.dp(6)

                Row {
                    id: navRow
                    anchors.centerIn: parent
                    spacing: ThemeTokens.dp(2)

                    Repeater {
                        model: [
                            { key: "mixer", label: "Mixer" },
                            { key: "matrix", label: "Matrix" },
                            { key: "analyzer", label: "Analyzer" }
                        ]
                        delegate: Item {
                            id: navTabItem
                            required property var modelData
                            readonly property bool isActive: root.activeViewMode === modelData.key
                            implicitWidth: navBtnText.implicitWidth + ThemeTokens.dp(24)
                            implicitHeight: ThemeTokens.dp(30)

                            Rectangle {
                                id: navPillGlow
                                anchors.fill: parent
                                radius: height / 2
                                visible: navTabItem.isActive
                                color: Qt.rgba(229 / 255, 194 / 255, 121 / 255, 0.24)
                            }

                            Rectangle {
                                anchors.fill: parent
                                radius: height / 2
                                color: navTabItem.isActive
                                       ? "transparent"
                                       : (navMouse.containsMouse ? Qt.rgba(48 / 255, 41 / 255, 32 / 255, 0.65) : "transparent")
                                gradient: navTabItem.isActive ? goldPillGrad : null

                                Gradient {
                                    id: goldPillGrad
                                    GradientStop { position: 0.0; color: root.colGoldBright }
                                    GradientStop { position: 1.0; color: root.colGold }
                                }

                                Text {
                                    id: navBtnText
                                    anchors.centerIn: parent
                                    text: navTabItem.modelData.label
                                    color: navTabItem.isActive
                                           ? root.colDarkInk
                                           : (navMouse.containsMouse ? root.colTextPrimary : root.colTextSecondary)
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(12)
                                    font.weight: navTabItem.isActive ? Font.DemiBold : Font.Medium
                                }

                                MouseArea {
                                    id: navMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.callStore("setViewMode", [navTabItem.modelData.key])
                                }
                            }
                        }
                    }
                }
            }

            Item { Layout.fillWidth: true }

            // Right: Circular Snapshot Dots 1..8 + Store Arm + Telemetry Pill + Settings Button
            Row {
                id: topRightCluster
                Layout.alignment: Qt.AlignVCenter
                spacing: ThemeTokens.dp(8)

                // Snapshot Dots 1..8 (left-click recall or store when armed, right-click options)
                Rectangle {
                    height: ThemeTokens.dp(34)
                    radius: height / 2
                    color: Qt.rgba(14 / 255, 12 / 255, 9 / 255, 0.6)
                    border.width: 1
                    border.color: root.storeArmed ? root.colClip : root.colDividerSoft
                    implicitWidth: snapRow.implicitWidth + ThemeTokens.dp(10)
                    anchors.verticalCenter: parent.verticalCenter

                    Row {
                        id: snapRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(3)

                        Repeater {
                            model: 8
                            delegate: Item {
                                id: snapDotItem
                                required property int index
                                readonly property var slotObj: (root.slotsModel && index < root.slotsModel.length)
                                                               ? root.slotsModel[index]
                                                               : null
                                readonly property bool isFilled: slotObj ? Boolean(slotObj.filled) : false
                                readonly property bool isActive: slotObj ? Boolean(slotObj.active) : false
                                readonly property string slotName: slotObj && slotObj.name ? String(slotObj.name) : ("Slot " + (index + 1))

                                width: ThemeTokens.dp(26)
                                height: ThemeTokens.dp(26)

                                Rectangle {
                                    anchors.fill: parent
                                    radius: width / 2
                                    color: snapDotItem.isActive
                                           ? root.colGold
                                           : (snapDotItem.isFilled ? root.colBgElevatedHi : root.colBgElevated)
                                    border.width: 1
                                    border.color: root.storeArmed
                                                  ? (snapDotMouse.containsMouse ? root.colClip : Qt.rgba(255 / 255, 182 / 255, 173 / 255, 0.55))
                                                  : (snapDotItem.isActive
                                                     ? root.colGoldBright
                                                     : (snapDotMouse.containsMouse ? root.colGold
                                                     : (snapDotItem.isFilled ? root.colGoldBorder : root.colDivider)))

                                    Text {
                                        anchors.centerIn: parent
                                        text: String(snapDotItem.index + 1)
                                        color: snapDotItem.isActive
                                               ? root.colDarkInk
                                               : (snapDotItem.isFilled ? root.colTextPrimary : root.colTextMuted)
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(10)
                                        font.weight: snapDotItem.isActive ? Font.Bold : Font.Medium
                                    }

                                    ToolTip.visible: snapDotMouse.containsMouse
                                    ToolTip.delay: 350
                                    ToolTip.text: root.storeArmed
                                                  ? ("Click to store current mix into Slot " + (snapDotItem.index + 1))
                                                  : (snapDotItem.isFilled
                                                     ? (snapDotItem.slotName + " (Left-click recall, Right-click options)")
                                                     : ("Empty Slot " + (snapDotItem.index + 1) + " (Click or Right-click to store)"))

                                    MouseArea {
                                        id: snapDotMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: (mouse) => {
                                            if (mouse.button === Qt.RightButton) {
                                                root.contextSlotIndex = snapDotItem.index
                                                slotContextMenu.popup()
                                            } else if (root.storeArmed) {
                                                root.callStore("slotClicked", [snapDotItem.index])
                                            } else if (snapDotItem.isFilled) {
                                                root.callStore("recallSlot", [snapDotItem.index])
                                            } else {
                                                root.callStore("storeSlot", [snapDotItem.index, ""])
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Store arm pill button
                        Rectangle {
                            height: ThemeTokens.dp(26)
                            radius: height / 2
                            anchors.verticalCenter: parent.verticalCenter
                            implicitWidth: storeArmTxt.implicitWidth + ThemeTokens.dp(14)
                            color: root.storeArmed
                                   ? Qt.rgba(239 / 255, 106 / 255, 91 / 255, 0.24)
                                   : (storeArmMouse.containsMouse ? root.colBgElevatedHi : root.colBgElevated)
                            border.width: 1
                            border.color: root.storeArmed
                                          ? root.colClip
                                          : (storeArmMouse.containsMouse ? root.colGoldBorder : root.colDivider)

                            Text {
                                id: storeArmTxt
                                anchors.centerIn: parent
                                text: root.storeArmed ? "ARMED" : "Store"
                                color: root.storeArmed
                                       ? root.colClip
                                       : (storeArmMouse.containsMouse ? root.colGoldBright : root.colTextSecondary)
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(10)
                                font.weight: root.storeArmed ? Font.DemiBold : Font.Medium
                            }

                            ToolTip.visible: storeArmMouse.containsMouse
                            ToolTip.delay: 350
                            ToolTip.text: root.storeArmed
                                          ? "Click a slot 1-8 to overwrite, or click again to cancel"
                                          : "Arm Store mode to save current mix into any slot 1-8"

                            MouseArea {
                                id: storeArmMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (root._store && root._store.storeArmed !== undefined)
                                        root._store.storeArmed = !Boolean(root._store.storeArmed)
                                }
                            }
                        }
                    }
                }

                // Warm gold Quality / Clock / DSP telemetry pill
                Rectangle {
                    height: ThemeTokens.dp(32)
                    radius: height / 2
                    border.width: 1
                    border.color: root.colGoldBorder
                    implicitWidth: telemetryRow.implicitWidth + ThemeTokens.dp(18)
                    anchors.verticalCenter: parent.verticalCenter

                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Qt.rgba(46 / 255, 38 / 255, 28 / 255, 0.96) }
                        GradientStop { position: 1.0; color: Qt.rgba(32 / 255, 27 / 255, 20 / 255, 0.96) }
                    }

                    Row {
                        id: telemetryRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(6)

                        Rectangle {
                            width: ThemeTokens.dp(7)
                            height: ThemeTokens.dp(7)
                            radius: width / 2
                            anchors.verticalCenter: parent.verticalCenter
                            color: root.statusTone === "ok"
                                   ? root.colSage
                                   : (root.statusTone === "warn" ? root.colGold : (root.statusTone === "error" ? root.colRecRed : root.colTextMuted))
                        }

                        Text {
                            text: root.rateLabel
                            color: root.colGoldBright
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(11)
                            font.weight: Font.Medium
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Rectangle {
                            width: 1
                            height: ThemeTokens.dp(12)
                            color: root.colDivider
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: root.clockLabel
                            color: root.colTextSecondary
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Rectangle {
                            width: 1
                            height: ThemeTokens.dp(12)
                            color: root.colDivider
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: root.dspLabel
                            color: root.colTextSecondary
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }

                // Settings button
                Rectangle {
                    height: ThemeTokens.dp(32)
                    radius: height / 2
                    color: settingsMouse.containsMouse ? root.colBgElevatedHi : root.colBgElevated
                    border.width: 1
                    border.color: settingsMouse.containsMouse ? root.colGoldBorder : root.colDivider
                    implicitWidth: settingsLabel.implicitWidth + ThemeTokens.dp(18)
                    anchors.verticalCenter: parent.verticalCenter

                    Text {
                        id: settingsLabel
                        anchors.centerIn: parent
                        text: "Settings"
                        color: settingsMouse.containsMouse ? root.colGoldBright : root.colTextSecondary
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: Font.Medium
                    }

                    MouseArea {
                        id: settingsMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.openSettings()
                    }
                }
            }
        }
    }

    // ==================== WORKSPACE STAGE ====================
    Item {
        id: workspaceStage
        anchors.top: topbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.topMargin: ThemeTokens.dp(14)
        anchors.leftMargin: ThemeTokens.dp(22)
        anchors.rightMargin: ThemeTokens.dp(22)
        anchors.bottomMargin: ThemeTokens.dp(110)

        // Matrix View
        Rectangle {
            anchors.fill: parent
            visible: root.activeViewMode === "matrix"
            radius: ThemeTokens.dp(16)
            color: Qt.rgba(26 / 255, 23 / 255, 19 / 255, 0.85)
            border.width: 1
            border.color: root.colDividerSoft
            clip: true

            MatrixView {
                anchors.fill: parent
                anchors.margins: ThemeTokens.dp(10)
                onCloseRequested: root.callStore("setViewMode", ["mixer"])
            }
        }

        // Analyzer View
        Rectangle {
            anchors.fill: parent
            visible: root.activeViewMode === "analyzer"
            radius: ThemeTokens.dp(16)
            color: Qt.rgba(26 / 255, 23 / 255, 19 / 255, 0.85)
            border.width: 1
            border.color: root.colDividerSoft
            clip: true

            Loader {
                anchors.fill: parent
                anchors.margins: ThemeTokens.dp(10)
                active: root.activeViewMode === "analyzer"
                sourceComponent: Component {
                    AnalyzerView {
                        onCloseRequested: root.callStore("setViewMode", ["mixer"])
                    }
                }
            }
        }

        // Mixer View
        ColumnLayout {
            anchors.fill: parent
            visible: root.activeViewMode === "mixer" || root.activeViewMode === "roomeq"
            spacing: ThemeTokens.dp(12)

            // Context Ribbon
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(44)
                radius: ThemeTokens.dp(12)
                color: Qt.rgba(26 / 255, 23 / 255, 19 / 255, 0.80)
                border.width: 1
                border.color: root.colDividerSoft

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: ThemeTokens.dp(14)
                    anchors.rightMargin: ThemeTokens.dp(14)
                    spacing: ThemeTokens.dp(10)

                    // Active Submix gold pill
                    Rectangle {
                        height: ThemeTokens.dp(28)
                        radius: height / 2
                        color: root.colGoldSoft
                        border.width: 1
                        border.color: root.colGoldBorder
                        implicitWidth: submixBadgeRow.implicitWidth + ThemeTokens.dp(22)

                        Row {
                            id: submixBadgeRow
                            anchors.centerIn: parent
                            spacing: ThemeTokens.dp(8)

                            Text {
                                text: root.submixName
                                color: root.colGoldBright
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(12)
                                font.weight: Font.DemiBold
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Text {
                                text: "SUBMIX"
                                color: root.colTextSecondary
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(10)
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                    }

                    // Bank filter pills (All | Inputs | Playback | Outputs)
                    Rectangle {
                        height: ThemeTokens.dp(28)
                        radius: height / 2
                        color: root.colBgRecess
                        border.width: 1
                        border.color: root.colDividerSoft
                        implicitWidth: filterRow.implicitWidth + ThemeTokens.dp(4)

                        Row {
                            id: filterRow
                            anchors.centerIn: parent
                            spacing: ThemeTokens.dp(2)

                            Repeater {
                                model: [
                                    { key: "all", label: "All" },
                                    { key: "in", label: "Inputs" },
                                    { key: "play", label: "Playback" },
                                    { key: "out", label: "Outputs" }
                                ]
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property bool isActive: root.activeBankFilter === modelData.key
                                    height: ThemeTokens.dp(24)
                                    radius: height / 2
                                    implicitWidth: filterText.implicitWidth + ThemeTokens.dp(22)
                                    color: isActive ? root.colBgElevatedHi : "transparent"

                                    Text {
                                        id: filterText
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: parent.isActive
                                               ? root.colGoldBright
                                               : (filterMouse.containsMouse ? root.colTextPrimary : root.colTextSecondary)
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(11)
                                        font.weight: parent.isActive ? Font.DemiBold : Font.Normal
                                    }

                                    MouseArea {
                                        id: filterMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.callStore("setBankFilter", [modelData.key])
                                    }
                                }
                            }
                        }
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: root.filteredStrips.length + " strips"
                        color: root.colTextMuted
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(10)
                    }

                    Rectangle {
                        height: ThemeTokens.dp(27)
                        radius: height / 2
                        color: root.trimOn
                               ? root.colGoldSoft
                               : (trimMouse.containsMouse ? root.colBgElevatedHi : root.colBgElevated)
                        border.width: 1
                        border.color: root.trimOn
                                      ? root.colGold
                                      : (trimMouse.containsMouse ? root.colGoldBorder : root.colDivider)
                        implicitWidth: trimText.implicitWidth + ThemeTokens.dp(20)

                        Text {
                            id: trimText
                            anchors.centerIn: parent
                            text: "Trim"
                            color: root.trimOn
                                   ? root.colGoldBright
                                   : (trimMouse.containsMouse ? root.colTextPrimary : root.colTextSecondary)
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(11)
                            font.weight: root.trimOn ? Font.DemiBold : Font.Medium
                        }

                        MouseArea {
                            id: trimMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.callStore("setTrim", [!root.trimOn])
                        }
                    }

                    Rectangle {
                        height: ThemeTokens.dp(27)
                        radius: height / 2
                        color: resetPeaksMouse.containsMouse ? root.colBgElevatedHi : root.colBgElevated
                        border.width: 1
                        border.color: resetPeaksMouse.containsMouse ? root.colGoldBorder : root.colDivider
                        implicitWidth: resetPeaksText.implicitWidth + ThemeTokens.dp(20)

                        Text {
                            id: resetPeaksText
                            anchors.centerIn: parent
                            text: "Reset Peaks"
                            color: resetPeaksMouse.containsMouse ? root.colTextPrimary : root.colTextSecondary
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(11)
                            font.weight: Font.Medium
                        }

                        MouseArea {
                            id: resetPeaksMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.callStore("resetPeaks", [])
                        }
                    }
                }
            }

            // 2-Column Body: Left Strips Bay + Right Side-Deck
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: ThemeTokens.dp(14)

                // Left Rounded Strips Bay
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(16)
                    color: Qt.rgba(26 / 255, 23 / 255, 19 / 255, 0.68)
                    border.width: 1
                    border.color: root.colDividerSoft
                    clip: true

                    ListView {
                        id: stripsList
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(12)
                        orientation: ListView.Horizontal
                        spacing: ThemeTokens.dp(10)
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.filteredStrips

                        ScrollBar.horizontal: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }

                        delegate: Rectangle {
                            id: stripCard
                            required property var modelData
                            readonly property bool isFocused: root.focusedKey === modelData.key
                            readonly property bool isOut: modelData.kind === "out"
                            readonly property bool isMutedEff: Boolean(modelData.mute) || Boolean(modelData.groupMuted)
                            readonly property bool hasP48: Boolean(modelData.hw && modelData.hw.hasP48)
                            readonly property bool p48On: Boolean(modelData.hw && modelData.hw.p48)
                            readonly property bool hasHiz: Boolean(modelData.hw && modelData.hw.hasHiz)
                            readonly property bool hizOn: Boolean(modelData.hw && modelData.hw.hiz)
                            readonly property bool dspActive: Boolean(modelData.eqOn) || Boolean(modelData.dynOn) || Boolean(modelData.roomOn)
                            readonly property int meterBase: modelData.kind === "play"
                                                             ? ((modelData.channels && modelData.channels.length > 0)
                                                                ? Number(modelData.channels[0])
                                                                : Number(modelData.index || 0))
                                                             : ((modelData.meterIndices && modelData.meterIndices.length > 0)
                                                                ? Number(modelData.meterIndices[0])
                                                                : Number(modelData.index || 0))
                            readonly property int meterChannels: (modelData.meterIndices && modelData.meterIndices.length > 1) ? 2 : 1

                            width: ThemeTokens.dp(86)
                            height: stripsList.height - ThemeTokens.dp(10)
                            radius: ThemeTokens.dp(13)
                            opacity: isMutedEff ? 0.72 : 1.0
                            border.width: 1
                            border.color: isFocused
                                          ? root.colGold
                                          : (stripCardHover.containsMouse ? Qt.rgba(229 / 255, 194 / 255, 121 / 255, 0.34) : root.colDivider)

                            gradient: Gradient {
                                GradientStop { position: 0.0; color: stripCard.isFocused ? "#322a1f" : "#2a241c" }
                                GradientStop { position: 0.45; color: stripCard.isFocused ? "#29231a" : "#26211a" }
                                GradientStop { position: 1.0; color: stripCard.isFocused ? "#211c15" : "#201c16" }
                            }

                            MouseArea {
                                id: stripCardHover
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: (mouse) => {
                                    root.callStore("focusStrip", [stripCard.modelData.key])
                                    if (mouse.button === Qt.RightButton) {
                                        stripCtxMenu.openFor(stripCard.modelData)
                                    }
                                }
                            }

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.leftMargin: ThemeTokens.dp(7)
                                anchors.rightMargin: ThemeTokens.dp(7)
                                anchors.topMargin: ThemeTokens.dp(9)
                                anchors.bottomMargin: ThemeTokens.dp(8)
                                spacing: ThemeTokens.dp(6)

                                // Category dot + HW tag
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(4)

                                    Text {
                                        Layout.fillWidth: true
                                        text: root.stripHwTag(stripCard.modelData)
                                        color: root.colTextMuted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                        elide: Text.ElideRight
                                    }

                                    Rectangle {
                                        width: ThemeTokens.dp(6)
                                        height: ThemeTokens.dp(6)
                                        radius: width / 2
                                        color: root.stripKindDot(stripCard.modelData.kind)
                                    }
                                }

                                // Channel Name
                                Text {
                                    Layout.fillWidth: true
                                    text: String(stripCard.modelData.name || "")
                                    color: root.colTextPrimary
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(11)
                                    font.weight: Font.DemiBold
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                }

                                // Minimal chips: single DSP trigger + 48V only on mic preamps
                                Row {
                                    Layout.alignment: Qt.AlignHCenter
                                    spacing: ThemeTokens.dp(4)

                                    Rectangle {
                                        visible: stripCard.hasP48
                                        height: ThemeTokens.dp(17)
                                        radius: ThemeTokens.dp(5)
                                        implicitWidth: p48Text.implicitWidth + ThemeTokens.dp(8)
                                        color: stripCard.p48On ? Qt.rgba(255 / 255, 182 / 255, 173 / 255, 0.20) : Qt.rgba(14 / 255, 12 / 255, 9 / 255, 0.58)
                                        border.width: 1
                                        border.color: stripCard.p48On ? Qt.rgba(255 / 255, 182 / 255, 173 / 255, 0.60) : root.colDividerSoft

                                        Text {
                                            id: p48Text
                                            anchors.centerIn: parent
                                            text: "48V"
                                            color: stripCard.p48On ? root.colClip : root.colTextMuted
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.Bold
                                        }

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.callStore("setHwFlag", [stripCard.modelData.key, "p48", !stripCard.p48On])
                                        }
                                    }

                                    Rectangle {
                                        visible: stripCard.hasHiz
                                        height: ThemeTokens.dp(17)
                                        radius: ThemeTokens.dp(5)
                                        implicitWidth: hzText.implicitWidth + ThemeTokens.dp(8)
                                        color: stripCard.hizOn ? root.colGoldSoft : Qt.rgba(14 / 255, 12 / 255, 9 / 255, 0.58)
                                        border.width: 1
                                        border.color: stripCard.hizOn ? root.colGold : root.colDividerSoft

                                        Text {
                                            id: hzText
                                            anchors.centerIn: parent
                                            text: "HZ"
                                            color: stripCard.hizOn ? root.colGoldBright : root.colTextMuted
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.Bold
                                        }

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.callStore("setHwFlag", [stripCard.modelData.key, "hiz", !stripCard.hizOn])
                                        }
                                    }

                                    Rectangle {
                                        height: ThemeTokens.dp(17)
                                        radius: ThemeTokens.dp(5)
                                        implicitWidth: dspChipText.implicitWidth + ThemeTokens.dp(10)
                                        color: (stripCard.isFocused && root.sideTab === "dsp")
                                               ? root.colGoldSoft
                                               : (stripCard.dspActive ? root.colSageSoft : Qt.rgba(14 / 255, 12 / 255, 9 / 255, 0.58))
                                        border.width: 1
                                        border.color: (stripCard.isFocused && root.sideTab === "dsp")
                                                      ? root.colGold
                                                      : (stripCard.dspActive ? Qt.rgba(189 / 255, 219 / 255, 167 / 255, 0.50) : root.colDividerSoft)

                                        Text {
                                            id: dspChipText
                                            anchors.centerIn: parent
                                            text: "DSP"
                                            color: (stripCard.isFocused && root.sideTab === "dsp")
                                                   ? root.colGoldBright
                                                   : (stripCard.dspActive ? root.colSage : root.colTextMuted)
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.DemiBold
                                        }

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                root.callStore("focusStrip", [stripCard.modelData.key])
                                                root.sideTab = "dsp"
                                            }
                                        }
                                    }
                                }

                                // Pan Rotary Dial (Inputs/Playback) or Role Badge (Outputs)
                                Item {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(46)

                                    Column {
                                        visible: !stripCard.isOut
                                        anchors.centerIn: parent
                                        spacing: ThemeTokens.dp(1)

                                        GpuRotaryDial {
                                            id: panDial
                                            width: ThemeTokens.dp(34)
                                            height: ThemeTokens.dp(34)
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            styleName: "cacao"
                                            value: Number(stripCard.modelData.pan || 0)
                                            minValue: -1.0
                                            maxValue: 1.0
                                            defaultValue: 0.0
                                            bipolar: true
                                            accentColor: root.colGold
                                            ringColor: root.colDivider
                                            bodyTop: "#362e24"
                                            bodyBot: "#1b1610"
                                            textColor: root.colTextPrimary

                                            MouseArea {
                                                anchors.fill: parent
                                                preventStealing: true
                                                cursorShape: Qt.SizeVerCursor
                                                property real startY: 0
                                                property real startPan: 0
                                                onPressed: (mouse) => {
                                                    startY = mouse.y
                                                    startPan = Number(stripCard.modelData.pan || 0)
                                                }
                                                onPositionChanged: (mouse) => {
                                                    if (!pressed)
                                                        return
                                                    var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                    var next = startPan + (startY - mouse.y) * (fine ? 0.0025 : 0.011)
                                                    next = Math.max(-1.0, Math.min(1.0, next))
                                                    if (Math.abs(next) < 0.025)
                                                        next = 0.0
                                                    root.callStore("setStripPan", [stripCard.modelData.key, next])
                                                }
                                                onDoubleClicked: root.callStore("setStripPan", [stripCard.modelData.key, 0.0])
                                                onWheel: (wheel) => {
                                                    var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                    var step = fine ? 0.01 : 0.05
                                                    var dir = wheel.angleDelta.y > 0 ? 1 : -1
                                                    var next = Math.max(-1.0, Math.min(1.0, Number(stripCard.modelData.pan || 0) + dir * step))
                                                    if (Math.abs(next) < 0.025)
                                                        next = 0.0
                                                    root.callStore("setStripPan", [stripCard.modelData.key, next])
                                                    wheel.accepted = true
                                                }
                                            }
                                        }

                                        Text {
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            text: root.formatPanLabel(stripCard.modelData.pan)
                                            color: Math.abs(Number(stripCard.modelData.pan || 0)) < 0.015 ? root.colTextMuted : root.colTextSecondary
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(9)
                                        }
                                    }

                                    Rectangle {
                                        visible: stripCard.isOut
                                        anchors.centerIn: parent
                                        height: ThemeTokens.dp(20)
                                        radius: height / 2
                                        implicitWidth: roleBadgeTxt.implicitWidth + ThemeTokens.dp(14)
                                        color: stripCard.modelData.selected ? root.colGoldSoft : root.colBgRecess
                                        border.width: 1
                                        border.color: stripCard.modelData.selected ? root.colGoldBorder : root.colDividerSoft

                                        Text {
                                            id: roleBadgeTxt
                                            anchors.centerIn: parent
                                            text: root.stripRoleBadge(stripCard.modelData)
                                            color: stripCard.modelData.selected ? root.colGoldBright : root.colTextMuted
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.DemiBold
                                        }
                                    }
                                }

                                // Fader + Smooth Pill Stereo Meter
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.minimumHeight: ThemeTokens.dp(140)
                                    spacing: ThemeTokens.dp(4)

                                    FaderControl {
                                        Layout.fillHeight: true
                                        Layout.preferredWidth: ThemeTokens.dp(46)
                                        orientation: "vertical"
                                        capStyle: "cacao"
                                        accentColor: root.colGold
                                        showRuler: true
                                        db: Number(stripCard.modelData.db !== undefined ? stripCard.modelData.db : -120.0)
                                        mutedEff: stripCard.isMutedEff
                                        onDbMoved: (newDb) => root.callStore("setStripDb", [stripCard.modelData.key, newDb])
                                        onResetRequested: root.callStore("setStripDb", [stripCard.modelData.key, 0.0])
                                    }

                                    GpuMeterBar {
                                        Layout.fillHeight: true
                                        Layout.preferredWidth: ThemeTokens.dp(14)
                                        Layout.topMargin: ThemeTokens.dp(4)
                                        Layout.bottomMargin: ThemeTokens.dp(4)
                                        orientation: "vertical"
                                        styleName: "cacao"
                                        busKind: String(stripCard.modelData.kind || "in")
                                        chanIndex: stripCard.meterBase
                                        channels: stripCard.meterChannels
                                        lowColor: "#7ea96a"
                                        midColor: root.colSage
                                        highColor: root.colGold
                                        clipColor: root.colClip
                                        bgColor: root.colBgRecess
                                        holdColor: root.colTextPrimary
                                        showRms: root._store ? Boolean(root._store.meterRms) : true
                                    }
                                }

                                // Honey-gold dB readout
                                Text {
                                    Layout.fillWidth: true
                                    text: String(stripCard.modelData.dbText || "-inf")
                                    color: stripCard.isMutedEff ? root.colTextMuted : root.colGoldBright
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: Font.Medium
                                    horizontalAlignment: Text.AlignHCenter
                                }

                                // Rounded M | S buttons
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(4)

                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: ThemeTokens.dp(22)
                                        radius: ThemeTokens.dp(6)
                                        color: stripCard.modelData.mute
                                               ? Qt.rgba(255 / 255, 182 / 255, 173 / 255, 0.22)
                                               : root.colBgRecess
                                        border.width: 1
                                        border.color: stripCard.modelData.mute
                                                      ? root.colClip
                                                      : (muteMouse.containsMouse ? root.colGoldBorder : root.colDivider)

                                        Text {
                                            anchors.centerIn: parent
                                            text: "M"
                                            color: stripCard.modelData.mute
                                                   ? root.colClip
                                                   : (muteMouse.containsMouse ? root.colTextPrimary : root.colTextMuted)
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(10)
                                            font.weight: Font.Bold
                                        }

                                        MouseArea {
                                            id: muteMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.callStore("setStripMute", [stripCard.modelData.key, !stripCard.modelData.mute])
                                        }
                                    }

                                    Rectangle {
                                        visible: !stripCard.isOut
                                        Layout.fillWidth: true
                                        height: ThemeTokens.dp(22)
                                        radius: ThemeTokens.dp(6)
                                        color: stripCard.modelData.solo ? root.colGold : root.colBgRecess
                                        border.width: 1
                                        border.color: stripCard.modelData.solo
                                                      ? root.colGoldBright
                                                      : (soloMouse.containsMouse ? root.colGoldBorder : root.colDivider)

                                        Text {
                                            anchors.centerIn: parent
                                            text: "S"
                                            color: stripCard.modelData.solo
                                                   ? root.colDarkInk
                                                   : (soloMouse.containsMouse ? root.colTextPrimary : root.colTextMuted)
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(10)
                                            font.weight: Font.Bold
                                        }

                                        MouseArea {
                                            id: soloMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.callStore("setStripSolo", [stripCard.modelData.key, !stripCard.modelData.solo])
                                        }
                                    }

                                    Rectangle {
                                        visible: stripCard.isOut
                                        Layout.fillWidth: true
                                        height: ThemeTokens.dp(22)
                                        radius: ThemeTokens.dp(6)
                                        color: stripCard.modelData.isCue ? root.colSageSoft : root.colBgRecess
                                        border.width: 1
                                        border.color: stripCard.modelData.isCue
                                                      ? root.colSage
                                                      : (stripCueMouse.containsMouse ? root.colGoldBorder : root.colDivider)

                                        Text {
                                            anchors.centerIn: parent
                                            text: "CUE"
                                            color: stripCard.modelData.isCue
                                                   ? root.colSage
                                                   : (stripCueMouse.containsMouse ? root.colTextPrimary : root.colTextMuted)
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.Bold
                                        }

                                        MouseArea {
                                            id: stripCueMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.callStore("setStripCue", [stripCard.modelData.index, !Boolean(stripCard.modelData.isCue)])
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Right Rounded Side-Deck (352dp)
                Rectangle {
                    Layout.preferredWidth: ThemeTokens.dp(352)
                    Layout.minimumWidth: ThemeTokens.dp(320)
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(16)
                    color: Qt.rgba(26 / 255, 23 / 255, 19 / 255, 0.80)
                    border.width: 1
                    border.color: root.colDividerSoft
                    clip: true

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(12)
                        spacing: ThemeTokens.dp(10)

                        // Side deck header + pill tabs (Outputs | DSP)
                        RowLayout {
                            Layout.fillWidth: true

                            Text {
                                text: root.sideTab === "dsp" ? "Strip DSP" : "Hardware Outputs"
                                color: root.colTextPrimary
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(13)
                                font.weight: Font.DemiBold
                                Layout.fillWidth: true
                            }

                            Rectangle {
                                height: ThemeTokens.dp(26)
                                radius: height / 2
                                color: root.colBgRecess
                                border.width: 1
                                border.color: root.colDividerSoft
                                implicitWidth: sideTabsRow.implicitWidth + ThemeTokens.dp(4)

                                Row {
                                    id: sideTabsRow
                                    anchors.centerIn: parent
                                    spacing: ThemeTokens.dp(2)

                                    Repeater {
                                        model: [
                                            { key: "outputs", label: "Outputs" },
                                            { key: "dsp", label: "DSP" }
                                        ]
                                        delegate: Rectangle {
                                            required property var modelData
                                            readonly property bool isActive: root.sideTab === modelData.key
                                            height: ThemeTokens.dp(22)
                                            radius: height / 2
                                            implicitWidth: sideTabTxt.implicitWidth + ThemeTokens.dp(20)
                                            color: isActive ? root.colGold : "transparent"

                                            Text {
                                                id: sideTabTxt
                                                anchors.centerIn: parent
                                                text: modelData.label
                                                color: parent.isActive ? root.colDarkInk : root.colTextSecondary
                                                font.family: ThemeTokens.fontUi
                                                font.pixelSize: ThemeTokens.dp(11)
                                                font.weight: parent.isActive ? Font.DemiBold : Font.Normal
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: root.sideTab = modelData.key
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Outputs tab: scrollable rounded output cards
                        ListView {
                            visible: root.sideTab === "outputs"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: ThemeTokens.dp(8)
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            model: root.outStripsModel

                            ScrollBar.vertical: ScrollBar {
                                policy: ScrollBar.AsNeeded
                            }

                            delegate: Rectangle {
                                id: outCard
                                required property var modelData
                                readonly property bool isActiveSubmix: Number(modelData.index) === root.selectedSubmix
                                readonly property int meterBase: (modelData.meterIndices && modelData.meterIndices.length > 0)
                                                                 ? Number(modelData.meterIndices[0])
                                                                 : (Number(modelData.index) * 2)

                                width: ListView.view.width
                                height: ThemeTokens.dp(82)
                                radius: ThemeTokens.dp(12)
                                border.width: 1
                                border.color: isActiveSubmix
                                              ? root.colGold
                                              : (outCardMouse.containsMouse ? root.colGoldBorder : root.colDivider)

                                gradient: Gradient {
                                    GradientStop {
                                        position: 0.0
                                        color: outCard.isActiveSubmix
                                               ? Qt.rgba(56 / 255, 46 / 255, 31 / 255, 0.96)
                                               : root.colBgElevated
                                    }
                                    GradientStop {
                                        position: 1.0
                                        color: root.colBgElevated
                                    }
                                }

                                MouseArea {
                                    id: outCardMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: (mouse) => {
                                        root.callStore("focusStrip", [outCard.modelData.key])
                                        if (mouse.button === Qt.RightButton) {
                                            stripCtxMenu.openFor(outCard.modelData)
                                        } else {
                                            root.callStore("selectSubmix", [outCard.modelData.index])
                                        }
                                    }
                                }

                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: ThemeTokens.dp(11)
                                    anchors.rightMargin: ThemeTokens.dp(11)
                                    anchors.topMargin: ThemeTokens.dp(8)
                                    anchors.bottomMargin: ThemeTokens.dp(8)
                                    spacing: ThemeTokens.dp(5)

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: ThemeTokens.dp(6)

                                        Rectangle {
                                            width: ThemeTokens.dp(6)
                                            height: ThemeTokens.dp(6)
                                            radius: width / 2
                                            color: outCard.isActiveSubmix ? root.colGold : root.colDivider
                                        }

                                        Text {
                                            text: String(outCard.modelData.name || "")
                                            color: root.colTextPrimary
                                            font.family: ThemeTokens.fontUi
                                            font.pixelSize: ThemeTokens.dp(12)
                                            font.weight: Font.DemiBold
                                            elide: Text.ElideRight
                                            Layout.fillWidth: true
                                        }

                                        Rectangle {
                                            visible: root.stripRoleBadge(outCard.modelData).length > 0 && root.stripRoleBadge(outCard.modelData) !== "BUS"
                                            height: ThemeTokens.dp(16)
                                            radius: height / 2
                                            color: root.colGoldSoft
                                            border.width: 1
                                            border.color: root.colGoldBorder
                                            implicitWidth: outBadgeTxt.implicitWidth + ThemeTokens.dp(10)

                                            Text {
                                                id: outBadgeTxt
                                                anchors.centerIn: parent
                                                text: root.stripRoleBadge(outCard.modelData)
                                                color: root.colGoldBright
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(8)
                                                font.weight: Font.DemiBold
                                            }
                                        }

                                        Rectangle {
                                            height: ThemeTokens.dp(17)
                                            radius: height / 2
                                            color: outCard.modelData.isCue ? root.colSageSoft : root.colBgRecess
                                            border.width: 1
                                            border.color: outCard.modelData.isCue
                                                          ? root.colSage
                                                          : (outCueMouse.containsMouse ? root.colGoldBorder : root.colDivider)
                                            implicitWidth: outCueTxt.implicitWidth + ThemeTokens.dp(10)

                                            Text {
                                                id: outCueTxt
                                                anchors.centerIn: parent
                                                text: "CUE"
                                                color: outCard.modelData.isCue
                                                       ? root.colSage
                                                       : (outCueMouse.containsMouse ? root.colTextPrimary : root.colTextMuted)
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(8)
                                                font.weight: Font.Bold
                                            }

                                            MouseArea {
                                                id: outCueMouse
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: root.callStore("setStripCue", [outCard.modelData.index, !Boolean(outCard.modelData.isCue)])
                                            }
                                        }

                                        Text {
                                            text: String(outCard.modelData.dbText || "-inf")
                                            color: root.colGoldBright
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(11)
                                            font.weight: Font.DemiBold
                                        }
                                    }

                                    // Horizontal gold fader
                                    FaderControl {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(22)
                                        orientation: "horizontal"
                                        capStyle: "cacao"
                                        accentColor: root.colGold
                                        showRuler: false
                                        db: Number(outCard.modelData.db !== undefined ? outCard.modelData.db : -120.0)
                                        mutedEff: Boolean(outCard.modelData.mute)
                                        onDbMoved: (newDb) => root.callStore("setStripDb", [outCard.modelData.key, newDb])
                                        onResetRequested: root.callStore("setStripDb", [outCard.modelData.key, 0.0])
                                    }

                                    // Live horizontal stereo GpuMeterBar
                                    GpuMeterBar {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(10)
                                        orientation: "horizontal"
                                        styleName: "cacao"
                                        busKind: "out"
                                        chanIndex: outCard.meterBase
                                        channels: 2
                                        lowColor: "#7ea96a"
                                        midColor: root.colSage
                                        highColor: root.colGold
                                        clipColor: root.colClip
                                        bgColor: root.colBgRecess
                                        holdColor: root.colTextPrimary
                                        showRms: root._store ? Boolean(root._store.meterRms) : true
                                    }
                                }
                            }
                        }

                        // DSP tab: embeds DspInspectorPane cleanly
                        DspInspectorPane {
                            visible: root.sideTab === "dsp"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            strip: root.focusedStrip
                            onCloseRequested: root.sideTab = "outputs"
                        }
                    }
                }
            }
        }
    }

    // ==================== FLOATING CACAO PILL MONITOR DOCK ====================
    Item {
        id: dockContainer
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: ThemeTokens.dp(14)
        width: Math.min(ThemeTokens.dp(1420), parent.width - ThemeTokens.dp(36))
        height: ThemeTokens.dp(82)
        z: 50

        // Soft GPU drop shadow behind the floating pill
        Rectangle {
            id: dockShadowSrc
            anchors.fill: parent
            radius: ThemeTokens.dp(20)
            color: root.colBgSurface
            visible: false
        }

        MultiEffect {
            anchors.fill: dockShadowSrc
            source: dockShadowSrc
            shadowEnabled: true
            shadowColor: "#000000"
            shadowOpacity: 0.68
            shadowBlur: 0.65
            blurMax: 24
            shadowVerticalOffset: ThemeTokens.dp(8)
            shadowHorizontalOffset: 0
        }

        Rectangle {
            id: floatingDock
            anchors.fill: parent
            radius: ThemeTokens.dp(20)
            border.width: 1
            border.color: Qt.rgba(229 / 255, 194 / 255, 121 / 255, 0.24)

            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(36 / 255, 31 / 255, 24 / 255, 0.94) }
                GradientStop { position: 1.0; color: Qt.rgba(22 / 255, 19 / 255, 15 / 255, 0.97) }
            }

            // Delicate top specular lip
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.leftMargin: ThemeTokens.dp(18)
                anchors.rightMargin: ThemeTokens.dp(18)
                anchors.topMargin: 1
                height: 1
                color: Qt.rgba(247 / 255, 241 / 255, 228 / 255, 0.09)
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(18)
                anchors.rightMargin: ThemeTokens.dp(18)
                spacing: ThemeTokens.dp(12)

                // Big Master Volume Rotary Dial (cacao_master)
                Row {
                    spacing: ThemeTokens.dp(12)
                    Layout.alignment: Qt.AlignVCenter

                    GpuRotaryDial {
                        id: masterDial
                        width: ThemeTokens.dp(48)
                        height: ThemeTokens.dp(48)
                        anchors.verticalCenter: parent.verticalCenter
                        styleName: "cacao_master"
                        value: Math.max(-65.0, Math.min(6.0, root.mainDbVal))
                        minValue: -65.0
                        maxValue: 6.0
                        defaultValue: 0.0
                        bipolar: false
                        accentColor: root.colGold
                        ringColor: "#3b3226"
                        bodyTop: "#3a3228"
                        bodyBot: "#14110d"
                        textColor: root.colTextPrimary

                        MouseArea {
                            anchors.fill: parent
                            preventStealing: true
                            cursorShape: Qt.SizeVerCursor
                            property real lastY: 0
                            property real accumPx: 0
                            onPressed: (mouse) => {
                                lastY = mouse.y
                                accumPx = 0
                            }
                            onPositionChanged: (mouse) => {
                                if (!pressed)
                                    return
                                var dy = lastY - mouse.y
                                lastY = mouse.y
                                accumPx += dy
                                var stepPx = (mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 10 : 4
                                if (Math.abs(accumPx) >= stepPx) {
                                    let clicks = Math.trunc(accumPx / stepPx)
                                    accumPx -= clicks * stepPx
                                    root.callStore("stepMainDb", [clicks])
                                }
                            }
                            onDoubleClicked: root.callStore("recallMain", [])
                            onWheel: (wheel) => {
                                var dir = wheel.angleDelta.y > 0 ? 1 : -1
                                var mult = (wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 1 : 2
                                root.callStore("stepMainDb", [dir * mult])
                                wheel.accepted = true
                            }
                        }
                    }

                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: ThemeTokens.dp(1)

                        Text {
                            text: "Main Out"
                            color: root.colTextSecondary
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(11)
                            font.weight: Font.DemiBold
                        }

                        Text {
                            text: root.mainDbLabel
                            color: root.mainMuted ? root.colTextMuted : root.colGoldBright
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(17)
                            font.weight: Font.DemiBold
                        }

                        Text {
                            text: root.mainMuted ? "MUTED" : ("OUT " + (root.activeMainPair >= 0 ? (root.activeMainPair + 1) : 1))
                            color: root.mainMuted ? root.colClip : root.colTextMuted
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                        }
                    }
                }

                // Main Stereo Meter + Scale + Single MUTE pill
                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: ThemeTokens.dp(200)
                    Layout.maximumWidth: ThemeTokens.dp(360)
                    spacing: ThemeTokens.dp(10)

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(4)

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "Master Stereo Output"
                                color: root.colTextMuted
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(10)
                                Layout.fillWidth: true
                            }
                        }

                        GpuMeterBar {
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(16)
                            orientation: "horizontal"
                            styleName: "cacao"
                            busKind: "main"
                            chanIndex: root.activeMainPair >= 0 ? (root.activeMainPair * 2) : 0
                            channels: 2
                            lowColor: "#7ea96a"
                            midColor: root.colSage
                            highColor: root.colGold
                            clipColor: root.colClip
                            bgColor: root.colBgRecess
                            holdColor: root.colTextPrimary
                            showRms: root._store ? Boolean(root._store.meterRms) : true
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Repeater {
                                model: ["-60", "-30", "-18", "-12", "-6", "0 dB"]
                                delegate: Text {
                                    required property string modelData
                                    required property int index
                                    text: modelData
                                    color: root.colTextMuted
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    Layout.fillWidth: index < 5
                                    horizontalAlignment: index === 5 ? Text.AlignRight : Text.AlignLeft
                                }
                            }
                        }
                    }

                    // Single Main Mute pill
                    Rectangle {
                        height: ThemeTokens.dp(36)
                        radius: ThemeTokens.dp(11)
                        implicitWidth: ThemeTokens.dp(62)
                        color: root.mainMuted
                               ? Qt.rgba(239 / 255, 106 / 255, 91 / 255, 0.26)
                               : (mainMuteMouse.containsMouse ? root.colBgElevatedHi : root.colBgElevated)
                        border.width: 1
                        border.color: root.mainMuted
                                      ? root.colClip
                                      : (mainMuteMouse.containsMouse ? root.colGoldBorder : root.colDivider)

                        Text {
                            anchors.centerIn: parent
                            text: "MUTE"
                            color: root.mainMuted ? root.colClip : root.colTextSecondary
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(11)
                            font.weight: Font.Bold
                        }

                        MouseArea {
                            id: mainMuteMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.callStore("toggleMainMute", [])
                        }
                    }
                }

                // Divider
                Rectangle {
                    width: 1
                    height: ThemeTokens.dp(42)
                    color: root.colDividerSoft
                }

                // Control Room Pills (DIM, MONO, SPK B, TB, EXT, RECALL)
                Row {
                    spacing: ThemeTokens.dp(5)
                    Layout.alignment: Qt.AlignVCenter

                    Repeater {
                        model: [
                            { label: "DIM", on: root.dimOn, warn: false, enabled: true, act: "toggleDim" },
                            { label: "MONO", on: root.monoOn, warn: false, enabled: true, act: "toggleMono" },
                            { label: "SPK B", on: root.speakerBOn, warn: false, enabled: root.speakerBAvailable, act: "toggleSpeakerB" },
                            { label: "TB", on: root.talkbackOn, warn: true, enabled: true, act: "toggleTalkback" },
                            { label: "EXT", on: root.extInOn, warn: false, enabled: true, act: "toggleExtIn" },
                            { label: "RECALL", on: false, warn: false, enabled: true, act: "recallMain" }
                        ]
                        delegate: Rectangle {
                            required property var modelData
                            height: ThemeTokens.dp(36)
                            radius: ThemeTokens.dp(11)
                            implicitWidth: crPillTxt.implicitWidth + ThemeTokens.dp(18)
                            opacity: modelData.enabled ? 1.0 : 0.42
                            color: modelData.on
                                   ? (modelData.warn ? Qt.rgba(255 / 255, 182 / 255, 173 / 255, 0.22) : root.colGoldSoft)
                                   : (crMouse.containsMouse && modelData.enabled ? root.colBgElevatedHi : root.colBgElevated)
                            border.width: 1
                            border.color: modelData.on
                                          ? (modelData.warn ? root.colClip : root.colGold)
                                          : (crMouse.containsMouse && modelData.enabled ? root.colGoldBorder : root.colDivider)

                            Text {
                                id: crPillTxt
                                anchors.centerIn: parent
                                text: modelData.label
                                color: parent.modelData.on
                                       ? (parent.modelData.warn ? root.colClip : root.colGoldBright)
                                       : (crMouse.containsMouse && parent.modelData.enabled ? root.colTextPrimary : root.colTextSecondary)
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(11)
                                font.weight: parent.modelData.on ? Font.DemiBold : Font.Medium
                            }

                            MouseArea {
                                id: crMouse
                                anchors.fill: parent
                                enabled: parent.modelData.enabled
                                hoverEnabled: true
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: root.callStore(parent.modelData.act, [])
                            }
                        }
                    }
                }

                // Divider
                Rectangle {
                    width: 1
                    height: ThemeTokens.dp(42)
                    color: root.colDividerSoft
                }

                // Phones Quick Slider + Horizontal Meter
                ColumnLayout {
                    Layout.preferredWidth: ThemeTokens.dp(186)
                    Layout.minimumWidth: ThemeTokens.dp(150)
                    spacing: ThemeTokens.dp(4)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(6)

                        Text {
                            text: "Phones"
                            color: root.colTextSecondary
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.DemiBold
                            Layout.fillWidth: true
                        }

                        Rectangle {
                            height: ThemeTokens.dp(15)
                            radius: height / 2
                            implicitWidth: phonesCueTxt.implicitWidth + ThemeTokens.dp(10)
                            opacity: root.cuePair >= 0 ? 1.0 : 0.45
                            color: root.cuePair >= 0 ? root.colSageSoft : root.colBgRecess
                            border.width: 1
                            border.color: root.cuePair >= 0 ? root.colSage : root.colDivider

                            Text {
                                id: phonesCueTxt
                                anchors.centerIn: parent
                                text: "CUE"
                                color: root.cuePair >= 0 ? root.colSage : root.colTextMuted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(8)
                                font.weight: Font.Bold
                            }

                            MouseArea {
                                anchors.fill: parent
                                enabled: root.cuePair >= 0
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: {
                                    if (root.cuePair >= 0)
                                        root.callStore("setStripCue", [root.cuePair, false])
                                }
                            }
                        }

                        Text {
                            text: root.phonesDbLabel
                            color: root.colGoldBright
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.Medium
                        }
                    }

                    FaderControl {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(18)
                        orientation: "horizontal"
                        capStyle: "cacao"
                        accentColor: root.colGold
                        showRuler: false
                        defaultDb: -12.0
                        handleResetExternally: true
                        db: root.phonesDbVal
                        onDbMoved: (newDb) => root.callStore("setPhonesDb", [newDb])
                        onResetRequested: root.callStore("setPhonesDb", [-12.0])
                    }

                    GpuMeterBar {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(9)
                        orientation: "horizontal"
                        styleName: "cacao"
                        busKind: "phones"
                        chanIndex: 0
                        channels: 2
                        lowColor: "#7ea96a"
                        midColor: root.colSage
                        highColor: root.colGold
                        clipColor: root.colClip
                        bgColor: root.colBgRecess
                        holdColor: root.colTextPrimary
                        showRms: root._store ? Boolean(root._store.meterRms) : true
                    }
                }
            }
        }
    }

    // ==================== CONTEXT MENUS & POPUPS ====================
    Menu {
        id: slotContextMenu
        padding: ThemeTokens.dp(4)

        background: Rectangle {
            implicitWidth: ThemeTokens.dp(156)
            radius: ThemeTokens.dp(10)
            color: root.colBgSurface
            border.width: 1
            border.color: root.colGoldBorder
        }

        MenuItem {
            text: "Recall Slot"
            enabled: root.contextSlotIndex >= 0 && root.contextSlotIndex < root.slotsModel.length && Boolean(root.slotsModel[root.contextSlotIndex].filled)
            onTriggered: root.callStore("recallSlot", [root.contextSlotIndex])
        }
        MenuItem {
            text: "Store Current Mix"
            onTriggered: root.callStore("storeSlot", [root.contextSlotIndex, ""])
        }
        MenuItem {
            text: "Rename..."
            enabled: root.contextSlotIndex >= 0 && root.contextSlotIndex < root.slotsModel.length && Boolean(root.slotsModel[root.contextSlotIndex].filled)
            onTriggered: {
                if (root.contextSlotIndex >= 0 && root.contextSlotIndex < root.slotsModel.length) {
                    slotRenameInput.text = String(root.slotsModel[root.contextSlotIndex].name || "")
                    slotRenamePopup.open()
                    slotRenameInput.forceActiveFocus()
                    slotRenameInput.selectAll()
                }
            }
        }
        MenuSeparator {}
        MenuItem {
            text: "Clear Slot"
            enabled: root.contextSlotIndex >= 0 && root.contextSlotIndex < root.slotsModel.length && Boolean(root.slotsModel[root.contextSlotIndex].filled)
            onTriggered: root.callStore("clearSlot", [root.contextSlotIndex])
        }
    }

    Popup {
        id: slotRenamePopup
        anchors.centerIn: Overlay.overlay
        width: ThemeTokens.dp(250)
        padding: ThemeTokens.dp(14)
        modal: true
        focus: true

        background: Rectangle {
            color: root.colBgSurface
            border.width: 1
            border.color: root.colGoldBorder
            radius: ThemeTokens.dp(14)
        }

        ColumnLayout {
            width: parent.width
            spacing: ThemeTokens.dp(10)

            Text {
                text: "Rename Snapshot " + (root.contextSlotIndex + 1)
                color: root.colTextPrimary
                font.family: ThemeTokens.fontUi
                font.pixelSize: ThemeTokens.dp(12)
                font.weight: Font.DemiBold
            }

            TextField {
                id: slotRenameInput
                Layout.fillWidth: true
                color: root.colTextPrimary
                placeholderText: "Snapshot name"
                background: Rectangle {
                    color: root.colBgRecess
                    border.width: 1
                    border.color: root.colDivider
                    radius: ThemeTokens.dp(8)
                }
                onAccepted: {
                    root.callStore("renameSlot", [root.contextSlotIndex, slotRenameInput.text.trim()])
                    slotRenamePopup.close()
                }
            }

            Row {
                Layout.alignment: Qt.AlignRight
                spacing: ThemeTokens.dp(6)

                ChipButton {
                    text: "Cancel"
                    compact: true
                    pill: true
                    onClicked: slotRenamePopup.close()
                }
                ChipButton {
                    text: "Save"
                    compact: true
                    pill: true
                    checked: true
                    tone: "accent"
                    onClicked: {
                        root.callStore("renameSlot", [root.contextSlotIndex, slotRenameInput.text.trim()])
                        slotRenamePopup.close()
                    }
                }
            }
        }
    }

    StripContextMenu {
        id: stripCtxMenu
    }
}
