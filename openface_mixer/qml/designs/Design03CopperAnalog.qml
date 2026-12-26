import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Item {
    id: root

    // Main.qml overlay negotiation flags
    readonly property bool handlesMatrixView: false
    readonly property bool handlesAnalyzerView: false
    readonly property bool handlesRoomEqView: false

    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property var _ctrl: (typeof appController !== "undefined") ? appController : null

    // Copper Analog Hybrid palette (prototype 13: 13-cacao-copper-analog.html)
    readonly property color colChassis: "#17110e"
    readonly property color colChassisDeep: "#110c09"
    readonly property color colFaceplate: "#221915"
    readonly property color colFaceplateHi: "#2b201b"
    readonly property color colWell: "#33251e"
    readonly property color colWellDark: "#19120e"
    readonly property color colInk: "#faeee6"
    readonly property color colInkMuted: "#cdb4a4"
    readonly property color colInkDim: "#9e8475"
    readonly property color colCopper: "#f1bc96"
    readonly property color colCopperDeep: "#d98a5f"
    readonly property color colCopperDark: "#8c5132"
    readonly property color colGreen: "#c0d9ac"
    readonly property color colGreenDeep: "#6b9154"
    readonly property color colRed: "#ffb8ab"
    readonly property color colRedDeep: "#d95b48"
    readonly property color colAmber: "#f5cf8b"
    readonly property color colAmberLamp: "#f2be6b"
    readonly property color colBorder: ThemeTokens.alphaColor("#f1bc96", 0.18)
    readonly property color colBorderStrong: ThemeTokens.alphaColor("#f1bc96", 0.36)

    // Local view state
    property string activeBank: (_store && _store.bankFilter) ? _store.bankFilter : "in"
    property string rightDspTab: "eq" // "eq" | "dyn" | "room"
    property var slotMenuTarget: null

    readonly property string activeViewMode: (_store && _store.viewMode) ? _store.viewMode : "mixer"
    readonly property bool storeArmed: Boolean(_store && _store.storeArmed)
    readonly property string drawerKey: (_store && _store.drawerKey) ? String(_store.drawerKey) : ""
    readonly property string drawerTab: (_store && _store.drawerTab) ? String(_store.drawerTab) : "eq"
    readonly property var focusedStrip: (_store && _store.focusedStrip && _store.focusedStrip.key) ? _store.focusedStrip : null
    readonly property var drawerStrip: {
        if (!drawerKey || !_store)
            return null
        var list = _store.allStrips || []
        for (let i = 0; i < list.length; ++i) {
            if (list[i] && String(list[i].key) === drawerKey)
                return list[i]
        }
        return focusedStrip
    }
    readonly property string focusedKey: focusedStrip ? String(focusedStrip.key) : ""
    readonly property string focusedKind: focusedStrip ? String(focusedStrip.kind) : "in"
    readonly property bool focusedIsOut: focusedKind === "out"
    readonly property bool focusedIsPlay: focusedKind === "play"
    readonly property string focusedCustomName: focusedStrip ? String(focusedStrip.name || "").trim() : ""
    readonly property string focusedHwName: focusedStrip ? String(focusedStrip.standardName || "").trim() : ""
    readonly property string focusedPrimaryTitle: focusedStrip
                                                  ? (focusedCustomName.length > 0 ? focusedCustomName : (focusedHwName.length > 0 ? focusedHwName : stripTag(focusedStrip)))
                                                  : "No Channel Selected"
    readonly property bool showFocusedSubtitle: Boolean(
        focusedStrip
        && focusedCustomName.length > 0
        && focusedHwName.length > 0
        && focusedCustomName.toLowerCase() !== focusedHwName.toLowerCase()
    )
    readonly property var focusedHw: (focusedStrip && focusedStrip.hw) ? focusedStrip.hw : ({})
    readonly property var eqData: (_store && _store.focusedEq) ? _store.focusedEq : ({})
    readonly property var dynData: (_store && _store.focusedDyn) ? _store.focusedDyn : ({})
    readonly property var roomData: (_store && _store.focusedRoomEq) ? _store.focusedRoomEq : ({})
    readonly property var fxData: (_store && _store.globalFx) ? _store.globalFx : ({})

    readonly property var visibleStrips: {
        if (!_store)
            return []
        var list = []
        if (activeBank === "in")
            list = _store.inStrips || []
        else if (activeBank === "play")
            list = _store.playStrips || []
        else if (activeBank === "out")
            list = _store.outStrips || []
        else
            list = _store.allStrips || []
        var out = []
        for (let i = 0; i < list.length; ++i) {
            if (list[i] && !list[i].hidden)
                out.push(list[i])
        }
        return out
    }

    readonly property real dspPct: (_store && _store.dspLoadPct !== undefined)
                                   ? Math.max(0.0, Math.min(100.0, Number(_store.dspLoadPct)))
                                   : 0.0

    readonly property color statusDotColor: {
        if (!_store)
            return colInkDim
        if (_store.statusTone === "ok")
            return colGreen
        if (_store.statusTone === "warn")
            return colAmber
        if (_store.statusTone === "error")
            return colRed
        return colInkDim
    }

    function callStore(fn, args) {
        if (_store && typeof _store[fn] === "function")
            _store[fn].apply(_store, args || [])
    }

    function openSettings() {
        if (_ctrl && typeof _ctrl.toggleSettings === "function") {
            _ctrl.toggleSettings()
        } else if (_store && _store.settingsOpen !== undefined) {
            _store.settingsOpen = true
        }
    }

    function setBank(bank) {
        root.activeBank = bank
        callStore("setBankFilter", [bank])
    }

    function fmtPan(p) {
        var v = Number(p || 0)
        if (Math.abs(v) < 0.02)
            return "C"
        var pct = Math.round(Math.abs(v) * 100)
        return (v < 0 ? "L" : "R") + pct
    }

    function fmtFreq(hz) {
        var f = Number(hz || 0)
        if (f >= 1000)
            return (f / 1000).toFixed(f >= 10000 ? 0 : 1) + "k"
        return Math.round(f) + ""
    }

    function fmtBalance(b) {
        var v = Math.round(Number(b || 0))
        if (Math.abs(v) < 1)
            return "C"
        return (v < 0 ? "L" : "R") + Math.abs(v)
    }

    function fmtFxDb(v) {
        var n = Number(v)
        if (!isFinite(n) || n <= -64.5)
            return "-inf"
        if (Math.abs(n) < 0.05)
            return "0.0"
        return (n > 0 ? "+" : "") + n.toFixed(1)
    }

    function stripTag(s) {
        if (!s)
            return ""
        var chs = s.channels || []
        var prefix = s.kind === "out" ? "OUT" : (s.kind === "play" ? "PB" : "IN")
        if (chs.length >= 2)
            return prefix + " " + (chs[0] + 1) + "/" + (chs[1] + 1)
        if (chs.length === 1)
            return prefix + " " + (chs[0] + 1)
        return prefix + " " + ((s.index || 0) + 1)
    }

    onDrawerTabChanged: {
        if (dspDrawer.activeTab !== root.drawerTab)
            dspDrawer.activeTab = root.drawerTab
    }

    function closeDrawer() {
        if (slotMenu.visible) {
            slotMenu.close()
            return true
        }
        if (slotRenamePopup.visible) {
            slotRenamePopup.close()
            return true
        }
        if (stripMenu.visible) {
            stripMenu.close()
            return true
        }
        if (root.drawerKey !== "") {
            root.callStore("closeDrawer", [])
            return true
        }
        return false
    }

    // Inline beveled copper hardware rocker button
    component CopperRocker: Rectangle {
        id: rk
        property string label: ""
        property bool on: false
        property string tone: "copper" // "copper" | "green" | "red" | "amber"
        property bool showLed: false
        property bool enabledState: true
        property bool compact: false
        property int fontPx: compact ? ThemeTokens.dp(8) : ThemeTokens.dp(9)
        signal clicked()

        readonly property color activeBorder: {
            switch (tone) {
            case "green": return root.colGreen
            case "red":   return root.colRed
            case "amber": return root.colAmber
            default:      return root.colCopper
            }
        }
        readonly property color activeText: {
            switch (tone) {
            case "green": return "#eff7e9"
            case "red":   return "#ffece8"
            case "amber": return "#fff7e6"
            default:      return root.colInk
            }
        }
        readonly property color activeTop: {
            switch (tone) {
            case "green": return "#35452e"
            case "red":   return "#6b2b24"
            case "amber": return "#6a4d22"
            default:      return "#543726"
            }
        }
        readonly property color activeBot: {
            switch (tone) {
            case "green": return "#232f1e"
            case "red":   return "#491c17"
            case "amber": return "#483316"
            default:      return "#3b2418"
            }
        }

        implicitWidth: Math.max(compact ? ThemeTokens.dp(26) : ThemeTokens.dp(40), rkLabel.implicitWidth + ThemeTokens.dp(12))
        implicitHeight: compact ? ThemeTokens.dp(20) : ThemeTokens.dp(28)
        radius: ThemeTokens.dp(compact ? 3 : 5)
        opacity: enabledState ? 1.0 : 0.34
        border.width: 1
        border.color: on ? activeBorder : (rkMouse.containsMouse && enabledState ? root.colCopper : root.colBorder)

        gradient: Gradient {
            GradientStop { position: 0.0; color: rk.on ? rk.activeTop : (rkMouse.pressed ? "#261b16" : "#3b2c24") }
            GradientStop { position: 1.0; color: rk.on ? rk.activeBot : "#211713" }
        }

        // Top specular bevel hairline
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 1
            height: 1
            color: ThemeTokens.alphaColor("#faeee6", rk.on ? 0.24 : 0.12)
        }

        Column {
            anchors.centerIn: parent
            spacing: ThemeTokens.dp(2)

            Rectangle {
                visible: rk.showLed
                anchors.horizontalCenter: parent.horizontalCenter
                width: ThemeTokens.dp(14)
                height: ThemeTokens.dp(3)
                radius: ThemeTokens.dp(1)
                color: rk.on ? rk.activeBorder : "#140e0b"
                border.width: 1
                border.color: ThemeTokens.alphaColor("#000000", 0.5)
            }

            Text {
                id: rkLabel
                anchors.horizontalCenter: parent.horizontalCenter
                text: rk.label
                color: rk.on ? rk.activeText : (rkMouse.containsMouse && rk.enabledState ? root.colInk : root.colInkMuted)
                font.family: ThemeTokens.fontUi
                font.pixelSize: rk.fontPx
                font.weight: Font.Bold
                font.letterSpacing: 0.3
            }
        }

        MouseArea {
            id: rkMouse
            anchors.fill: parent
            enabled: rk.enabledState
            hoverEnabled: true
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: rk.clicked()
        }
    }

    // Inline vintage copper rotary dial with drag, shift-fine, wheel, and double-click reset
    component CopperDialCell: Column {
        id: cd
        property string label: ""
        property string valueText: ""
        property real value: 0.0
        property real minValue: 0.0
        property real maxValue: 1.0
        property real defaultValue: 0.0
        property bool bipolar: false
        property bool logScale: false
        property bool disabled: false
        property int dialSize: ThemeTokens.dp(34)
        property color accent: root.colCopper
        signal moved(real newVal)

        spacing: ThemeTokens.dp(1)

        function toNorm(v) {
            var c = Math.max(minValue, Math.min(maxValue, v))
            if (logScale && minValue > 0)
                return Math.log(c / minValue) / Math.log(maxValue / minValue)
            return (c - minValue) / Math.max(1e-6, maxValue - minValue)
        }

        function fromNorm(n) {
            var c = Math.max(0.0, Math.min(1.0, n))
            if (logScale && minValue > 0)
                return minValue * Math.pow(maxValue / minValue, c)
            return minValue + c * (maxValue - minValue)
        }

        Text {
            visible: cd.label.length > 0
            anchors.horizontalCenter: parent.horizontalCenter
            text: cd.label
            color: cd.disabled ? ThemeTokens.alphaColor(root.colInkDim, 0.5) : root.colInkDim
            font.family: ThemeTokens.fontUi
            font.pixelSize: ThemeTokens.dp(8)
            font.weight: Font.DemiBold
            font.letterSpacing: 0.4
        }

        GpuRotaryDial {
            width: cd.dialSize
            height: cd.dialSize
            anchors.horizontalCenter: parent.horizontalCenter
            styleName: "copper_vintage"
            value: cd.toNorm(cd.value)
            minValue: 0.0
            maxValue: 1.0
            defaultValue: cd.toNorm(cd.defaultValue)
            bipolar: cd.bipolar
            accentColor: cd.accent
            ringColor: root.colBorderStrong
            bodyTop: "#5a3d2f"
            bodyBot: "#170f0b"
            textColor: root.colInk
            disabled: cd.disabled

            MouseArea {
                anchors.fill: parent
                enabled: !cd.disabled
                hoverEnabled: true
                preventStealing: true
                cursorShape: Qt.SizeVerCursor
                property real startY: 0
                property real startNorm: 0
                property real lastNorm: 0
                property bool lastFine: false

                onPressed: (mouse) => {
                    startY = mouse.y
                    startNorm = cd.toNorm(cd.value)
                    lastNorm = startNorm
                    lastFine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                }
                onPositionChanged: (mouse) => {
                    if (!pressed)
                        return
                    var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                    if (fine !== lastFine) {
                        startY = mouse.y
                        startNorm = lastNorm
                        lastFine = fine
                    }
                    var sens = fine ? 0.0014 : 0.0065
                    var nextNorm = Math.max(0.0, Math.min(1.0, startNorm + (startY - mouse.y) * sens))
                    lastNorm = nextNorm
                    cd.moved(cd.fromNorm(nextNorm))
                }
                onDoubleClicked: cd.moved(cd.defaultValue)
                onWheel: (wheel) => {
                    if (wheel.angleDelta.y === 0)
                        return
                    var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                    var step = fine ? 0.008 : 0.032
                    var dir = wheel.angleDelta.y > 0 ? 1 : -1
                    var nextNorm = Math.max(0.0, Math.min(1.0, cd.toNorm(cd.value) + dir * step))
                    cd.moved(cd.fromNorm(nextNorm))
                    wheel.accepted = true
                }
            }
        }

        Text {
            visible: cd.valueText.length > 0
            anchors.horizontalCenter: parent.horizontalCenter
            text: cd.valueText
            color: cd.disabled ? ThemeTokens.alphaColor(root.colInkDim, 0.5) : root.colInkMuted
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(8)
        }
    }

    // Warm dark copper chassis background
    Rectangle {
        anchors.fill: parent
        color: root.colChassis

        // Subtle warm copper radial top wash
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: parent.height * 0.48
            gradient: Gradient {
                GradientStop { position: 0.0; color: ThemeTokens.alphaColor("#d98a5f", 0.14) }
                GradientStop { position: 0.45; color: ThemeTokens.alphaColor("#8c5132", 0.05) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ============================================================
        // 1. TOP ANALOG METER BRIDGE (height: 134 dp)
        // ============================================================
        Rectangle {
            id: meterBridge
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(134)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#1d1511" }
                GradientStop { position: 1.0; color: "#16100d" }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 2
                color: "#0d0907"
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(10)
                anchors.rightMargin: ThemeTokens.dp(10)
                anchors.topMargin: ThemeTokens.dp(8)
                anchors.bottomMargin: ThemeTokens.dp(7)
                spacing: ThemeTokens.dp(10)

                // Left Bronze Nameplate Bay (310 dp)
                Rectangle {
                    Layout.preferredWidth: ThemeTokens.dp(310)
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(8)
                    border.width: 1
                    border.color: root.colBorder
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: root.colFaceplateHi }
                        GradientStop { position: 1.0; color: root.colFaceplate }
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(9)
                        spacing: ThemeTokens.dp(6)

                        // Brand header + device subtitle + green status pill
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(9)

                            Rectangle {
                                Layout.preferredWidth: ThemeTokens.dp(32)
                                Layout.preferredHeight: ThemeTokens.dp(32)
                                radius: ThemeTokens.dp(7)
                                color: root.colWellDark
                                border.width: 1
                                border.color: root.colBorder

                                Image {
                                    anchors.fill: parent
                                    anchors.margins: ThemeTokens.dp(2)
                                    source: "../../linuxface-mixer.svg"
                                    sourceSize.width: ThemeTokens.dp(64)
                                    sourceSize.height: ThemeTokens.dp(64)
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0

                                Text {
                                    Layout.fillWidth: true
                                    text: "LINUXFACE MIXER"
                                    color: root.colCopper
                                    font.family: ThemeTokens.fontDisplay
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.letterSpacing: 0.6
                                    elide: Text.ElideRight
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: root._store ? root._store.deviceName : "RME Fireface UCX II"
                                    color: root.colInkMuted
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(10)
                                    elide: Text.ElideRight
                                }
                            }

                            Rectangle {
                                Layout.preferredHeight: ThemeTokens.dp(20)
                                Layout.preferredWidth: statusRow.implicitWidth + ThemeTokens.dp(12)
                                radius: ThemeTokens.dp(4)
                                color: root.colWellDark
                                border.width: 1
                                border.color: root.colBorder

                                Row {
                                    id: statusRow
                                    anchors.centerIn: parent
                                    spacing: ThemeTokens.dp(5)

                                    Rectangle {
                                        width: ThemeTokens.dp(6)
                                        height: ThemeTokens.dp(6)
                                        radius: width / 2
                                        color: root.statusDotColor
                                        anchors.verticalCenter: parent.verticalCenter
                                    }

                                    Text {
                                        text: (root._store && root._store.engineRunning) ? "LIVE" : "OFFLINE"
                                        color: root.statusDotColor
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                        font.weight: Font.DemiBold
                                    }
                                }
                            }
                        }

                        // View switcher (Mixer | Matrix | Analyzer) + Settings (NO theme dropdown, NO Panels button)
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(5)

                            Repeater {
                                model: [
                                    { key: "mixer", label: "Mixer" },
                                    { key: "matrix", label: "Matrix" },
                                    { key: "analyzer", label: "Analyzer" }
                                ]
                                delegate: CopperRocker {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    label: modelData.label
                                    on: root.activeViewMode === modelData.key
                                    tone: "copper"
                                    fontPx: ThemeTokens.dp(9)
                                    onClicked: root.callStore("setViewMode", [modelData.key])
                                }
                            }

                            CopperRocker {
                                Layout.preferredWidth: ThemeTokens.dp(64)
                                Layout.preferredHeight: ThemeTokens.dp(24)
                                label: "Settings"
                                tone: "copper"
                                fontPx: ThemeTokens.dp(9)
                                onClicked: root.openSettings()
                            }
                        }

                        // Compact rate / clock / inline DSP bar
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 1
                            color: ThemeTokens.alphaColor("#f1bc96", 0.12)
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(8)

                            Text {
                                text: root._store ? root._store.rateText : "48 kHz"
                                color: root.colCopper
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                            }

                            Text {
                                text: root._store ? String(root._store.clockSource || "internal").toUpperCase() : "INTERNAL"
                                color: root.colInkMuted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                elide: Text.ElideRight
                            }

                            Item { Layout.fillWidth: true }

                            Rectangle {
                                Layout.preferredWidth: ThemeTokens.dp(56)
                                Layout.preferredHeight: ThemeTokens.dp(5)
                                radius: ThemeTokens.dp(3)
                                color: root.colWellDark
                                border.width: 1
                                border.color: ThemeTokens.alphaColor("#f1bc96", 0.18)

                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    anchors.margins: 1
                                    width: Math.max(0, (parent.width - 2) * (root.dspPct / 100.0))
                                    radius: ThemeTokens.dp(2)
                                    gradient: Gradient {
                                        orientation: Gradient.Horizontal
                                        GradientStop { position: 0.0; color: root.colGreen }
                                        GradientStop { position: 1.0; color: root.colCopper }
                                    }
                                }
                            }

                            Text {
                                text: root._store ? root._store.dspText : "DSP 0%"
                                color: root.colInkMuted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                            }
                        }
                    }
                }

                // Center Backlit Analog VU Bridge Housing (4 GpuAnalogVuMeter units)
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(8)
                    border.width: 1
                    border.color: root.colBorderStrong
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#271c16" }
                        GradientStop { position: 1.0; color: "#1a120e" }
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(7)
                        spacing: ThemeTokens.dp(8)

                        Repeater {
                            model: [
                                { side: "main_l", label: "MAIN L" },
                                { side: "main_r", label: "MAIN R" },
                                { side: "phones_l", label: "PHONES L" },
                                { side: "phones_r", label: "PHONES R" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                radius: ThemeTokens.dp(6)
                                color: "#140e0b"
                                border.width: 1
                                border.color: ThemeTokens.alphaColor("#f1bc96", 0.22)

                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: ThemeTokens.dp(4)
                                    spacing: ThemeTokens.dp(2)

                                    GpuAnalogVuMeter {
                                        id: vuMeter
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        label: ""
                                        channelSide: modelData.side
                                        accentColor: root.colCopper
                                        lampColor: root.colAmber
                                        clipColor: root.colRedDeep
                                        onClicked: root.callStore("resetPeaks", [])
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(14)
                                        Layout.leftMargin: ThemeTokens.dp(3)
                                        Layout.rightMargin: ThemeTokens.dp(3)

                                        Text {
                                            text: modelData.label
                                            color: root.colCopper
                                            font.family: ThemeTokens.fontUi
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.Bold
                                            font.letterSpacing: 0.8
                                        }

                                        Item { Layout.fillWidth: true }

                                        Text {
                                            text: vuMeter.peakDb <= -79.0 ? "-inf dB" : ThemeTokens.formatDb(vuMeter.peakDb) + " dB"
                                            color: root.colInkMuted
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(8)
                                        }

                                        // Ruby clip jewel (click clears peaks)
                                        Rectangle {
                                            width: ThemeTokens.dp(9)
                                            height: ThemeTokens.dp(9)
                                            radius: width / 2
                                            border.width: 1
                                            border.color: vuMeter.clipped ? "#ffd5cc" : ThemeTokens.alphaColor("#faeee6", 0.3)
                                            gradient: Gradient {
                                                GradientStop { position: 0.0; color: vuMeter.clipped ? "#ffe6df" : "#59332d" }
                                                GradientStop { position: 0.55; color: vuMeter.clipped ? "#ff6b54" : "#3a1e1a" }
                                                GradientStop { position: 1.0; color: vuMeter.clipped ? "#b32619" : "#261210" }
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: root.callStore("resetPeaks", [])
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Right Submix Routing Bay (304 dp, displays all 10 UCX II outputs)
                Rectangle {
                    Layout.preferredWidth: ThemeTokens.dp(304)
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(8)
                    border.width: 1
                    border.color: root.colBorder
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: root.colFaceplateHi }
                        GradientStop { position: 1.0; color: root.colFaceplate }
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(6)

                        RowLayout {
                            Layout.fillWidth: true

                            Text {
                                text: "SUBMIX BUS"
                                color: root.colCopper
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.Bold
                                font.letterSpacing: 1.0
                            }

                            Item { Layout.fillWidth: true }

                            Rectangle {
                                Layout.preferredHeight: ThemeTokens.dp(20)
                                Layout.preferredWidth: Math.min(ThemeTokens.dp(150), activeBusLabel.implicitWidth + ThemeTokens.dp(12))
                                radius: ThemeTokens.dp(4)
                                color: root.colWellDark
                                border.width: 1
                                border.color: root.colBorder

                                Text {
                                    id: activeBusLabel
                                    anchors.centerIn: parent
                                    width: Math.min(implicitWidth, ThemeTokens.dp(136))
                                    text: root._store ? root._store.activeSubmixName : "Main Out"
                                    color: root.colInk
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(9)
                                    elide: Text.ElideRight
                                    horizontalAlignment: Text.AlignHCenter
                                }
                            }
                        }

                        Flickable {
                            id: submixFlick
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            contentWidth: width
                            contentHeight: Math.max(height, submixGrid.implicitHeight)
                            boundsBehavior: Flickable.StopAtBounds

                            ScrollBar.vertical: ScrollBar {
                                policy: ScrollBar.AsNeeded
                            }

                            GridLayout {
                                id: submixGrid
                                width: submixFlick.width
                                columns: 5
                                rowSpacing: ThemeTokens.dp(4)
                                columnSpacing: ThemeTokens.dp(4)

                                readonly property real btnHeight: Math.max(ThemeTokens.dp(28), (submixFlick.height - ThemeTokens.dp(4)) / 2)

                                Repeater {
                                    model: (root._store && root._store.submixList) ? root._store.submixList : []
                                    delegate: Rectangle {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: submixGrid.btnHeight
                                        radius: ThemeTokens.dp(4)
                                        border.width: 1
                                        border.color: modelData.selected
                                                      ? root.colCopper
                                                      : (subMouse.containsMouse ? root.colCopperDeep : ThemeTokens.alphaColor("#f1bc96", 0.16))
                                        gradient: Gradient {
                                            GradientStop { position: 0.0; color: modelData.selected ? "#543726" : root.colWellDark }
                                            GradientStop { position: 1.0; color: modelData.selected ? "#3b2418" : "#140e0b" }
                                        }

                                        Text {
                                            anchors.centerIn: parent
                                            width: parent.width - ThemeTokens.dp(4)
                                            text: modelData.name || ("Out " + (modelData.pair + 1))
                                            color: modelData.selected ? root.colInk : (subMouse.containsMouse ? root.colInk : root.colInkMuted)
                                            font.family: ThemeTokens.fontUi
                                            font.pixelSize: ThemeTokens.dp(8)
                                            font.weight: Font.DemiBold
                                            horizontalAlignment: Text.AlignHCenter
                                            elide: Text.ElideRight
                                        }

                                        MouseArea {
                                            id: subMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.callStore("selectSubmix", [modelData.pair])
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ============================================================
        // 2. MAIN CONSOLE DECK (RowLayout, fillHeight)
        // ============================================================
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: ThemeTokens.dp(10)
            Layout.rightMargin: ThemeTokens.dp(10)
            Layout.topMargin: ThemeTokens.dp(8)
            Layout.bottomMargin: ThemeTokens.dp(8)
            spacing: ThemeTokens.dp(10)

            // Left Console Bank (brushed warm copper frame + scrollable strips)
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: ThemeTokens.dp(8)
                border.width: 1
                border.color: root.colBorder
                clip: true
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#211814" }
                    GradientStop { position: 1.0; color: "#19120e" }
                }

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0

                    // Bank Toolbar
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(38)
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: "#2b201a" }
                            GradientStop { position: 1.0; color: "#221915" }
                        }

                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: root.colBorder
                        }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: ThemeTokens.dp(10)
                            anchors.rightMargin: ThemeTokens.dp(10)
                            spacing: ThemeTokens.dp(6)

                            Repeater {
                                model: [
                                    { key: "in", label: "Inputs" },
                                    { key: "play", label: "Playback" },
                                    { key: "out", label: "Outputs" },
                                    { key: "all", label: "All" }
                                ]
                                delegate: CopperRocker {
                                    required property var modelData
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    Layout.preferredWidth: ThemeTokens.dp(70)
                                    label: modelData.label
                                    on: root.activeBank === modelData.key
                                    tone: "copper"
                                    onClicked: root.setBank(modelData.key)
                                }
                            }

                            Item { Layout.fillWidth: true }

                            CopperRocker {
                                Layout.preferredHeight: ThemeTokens.dp(24)
                                Layout.preferredWidth: ThemeTokens.dp(56)
                                label: "TRIM"
                                on: Boolean(root._store && root._store.trimOn)
                                tone: "amber"
                                onClicked: root.callStore("setTrim", [!(root._store && root._store.trimOn)])
                            }

                            CopperRocker {
                                Layout.preferredHeight: ThemeTokens.dp(24)
                                Layout.preferredWidth: ThemeTokens.dp(72)
                                label: "CLR PEAKS"
                                tone: "copper"
                                onClicked: root.callStore("resetPeaks", [])
                            }
                        }
                    }

                    // Virtualized horizontal console strips
                    ListView {
                        id: stripList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.margins: ThemeTokens.dp(8)
                        orientation: ListView.Horizontal
                        spacing: ThemeTokens.dp(5)
                        clip: true
                        cacheBuffer: ThemeTokens.dp(240)
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.visibleStrips

                        ScrollBar.horizontal: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }

                        delegate: Rectangle {
                            id: chStrip
                            required property var modelData
                            readonly property bool isOut: modelData.kind === "out"
                            readonly property bool isSelected: root.focusedKey === modelData.key
                            readonly property bool isSubTarget: isOut && modelData.selected
                            readonly property bool hasMic48v: Boolean(modelData.hw && modelData.hw.hasP48)
                            readonly property bool mic48vOn: Boolean(modelData.hw && modelData.hw.p48)
                            readonly property bool hasOutBal: Boolean(isOut && modelData.hw && modelData.hw.hasBalance)
                            readonly property color userTint: (modelData.color && modelData.color.length > 0)
                                                              ? modelData.color
                                                              : (isOut ? root.colCopperDeep : root.colCopper)

                            width: ThemeTokens.dp(90)
                            height: Math.max(100, stripList.height - ThemeTokens.dp(12))
                            radius: ThemeTokens.dp(6)
                                    border.width: isSelected || isSubTarget ? 1.5 : 1
                                    border.color: isSelected
                                                  ? root.colCopper
                                                  : (isSubTarget ? root.colAmber : (stripMouse.containsMouse ? root.colBorderStrong : ThemeTokens.alphaColor("#f1bc96", 0.16)))

                                    gradient: Gradient {
                                        GradientStop { position: 0.0; color: chStrip.isSelected ? "#33251e" : "#281e19" }
                                        GradientStop { position: 0.55; color: chStrip.isSelected ? "#261c17" : "#211814" }
                                        GradientStop { position: 1.0; color: "#1d1511" }
                                    }

                                    // Copper top rule for output master strips
                                    Rectangle {
                                        visible: chStrip.isOut
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.top: parent.top
                                        height: 2
                                        radius: 1
                                        color: root.colCopperDeep
                                    }

                                    // Optional custom user color pip
                                    Rectangle {
                                        visible: Boolean(chStrip.modelData.color && chStrip.modelData.color.length > 0)
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.top: parent.top
                                        height: 2
                                        color: chStrip.userTint
                                    }

                                    MouseArea {
                                        id: stripMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                                        onClicked: (mouse) => {
                                            root.callStore("focusStrip", [chStrip.modelData.key])
                                            if (mouse.button === Qt.RightButton)
                                                stripMenu.openFor(chStrip.modelData)
                                        }
                                    }

                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: ThemeTokens.dp(5)
                                        spacing: ThemeTokens.dp(4)

                                        // 1. HW label + ST/CUE tag
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: ThemeTokens.dp(16)
                                            spacing: ThemeTokens.dp(2)

                                            Text {
                                                text: root.stripTag(chStrip.modelData)
                                                color: root.colInkDim
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(8)
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }

                                            CopperRocker {
                                                visible: !chStrip.isOut && chStrip.modelData.canStereo
                                                compact: true
                                                Layout.preferredWidth: ThemeTokens.dp(22)
                                                Layout.preferredHeight: ThemeTokens.dp(15)
                                                label: chStrip.modelData.stereo ? "ST" : "MO"
                                                fontPx: ThemeTokens.dp(7)
                                                on: Boolean(chStrip.modelData.stereo)
                                                tone: "copper"
                                                onClicked: root.callStore("setStripStereo", [chStrip.modelData.key, !chStrip.modelData.stereo])
                                            }

                                            CopperRocker {
                                                visible: chStrip.isOut
                                                compact: true
                                                Layout.preferredWidth: ThemeTokens.dp(26)
                                                Layout.preferredHeight: ThemeTokens.dp(15)
                                                label: "CUE"
                                                fontPx: ThemeTokens.dp(7)
                                                on: Boolean(chStrip.modelData.isCue)
                                                tone: "amber"
                                                onClicked: root.callStore("setStripCue", [chStrip.modelData.index, !chStrip.modelData.isCue])
                                            }
                                        }

                                        // 2. Pan (or Output Balance) copper dial + optional 48V mic preamp toggle
                                        Item {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: ThemeTokens.dp(54)

                                            CopperDialCell {
                                                anchors.horizontalCenter: parent.horizontalCenter
                                                anchors.horizontalCenterOffset: chStrip.hasMic48v ? -ThemeTokens.dp(15) : 0
                                                anchors.verticalCenter: parent.verticalCenter
                                                label: chStrip.isOut ? "BAL" : "PAN"
                                                valueText: chStrip.isOut
                                                           ? (chStrip.hasOutBal ? root.fmtBalance(chStrip.modelData.hw.balance) : "C")
                                                           : root.fmtPan(chStrip.modelData.pan)
                                                value: chStrip.isOut
                                                       ? (chStrip.hasOutBal ? Number(chStrip.modelData.hw.balance) : 0)
                                                       : Number(chStrip.modelData.pan || 0)
                                                minValue: chStrip.isOut ? -100 : -1.0
                                                maxValue: chStrip.isOut ? 100 : 1.0
                                                defaultValue: 0.0
                                                bipolar: true
                                                disabled: chStrip.isOut && !chStrip.hasOutBal
                                                dialSize: ThemeTokens.dp(30)
                                                onMoved: (v) => {
                                                    if (chStrip.isOut)
                                                        root.callStore("setHwBalance", [chStrip.modelData.key, Math.round(v)])
                                                    else
                                                        root.callStore("setStripPan", [chStrip.modelData.key, v])
                                                }
                                            }

                                            CopperRocker {
                                                visible: chStrip.hasMic48v
                                                anchors.right: parent.right
                                                anchors.rightMargin: ThemeTokens.dp(1)
                                                anchors.verticalCenter: parent.verticalCenter
                                                width: ThemeTokens.dp(30)
                                                height: ThemeTokens.dp(20)
                                                compact: true
                                                label: "48V"
                                                fontPx: ThemeTokens.dp(7)
                                                on: chStrip.mic48vOn
                                                tone: "red"
                                                onClicked: root.callStore("setHwFlag", [chStrip.modelData.key, "p48", !chStrip.mic48vOn])
                                            }
                                        }

                                        // 3. Recessed Fader Stage + Dual Copper GpuMeterBar
                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            Layout.minimumHeight: ThemeTokens.dp(132)
                                            radius: ThemeTokens.dp(5)
                                            color: root.colWellDark
                                            border.width: 1
                                            border.color: ThemeTokens.alphaColor("#f1bc96", 0.12)

                                            RowLayout {
                                                anchors.fill: parent
                                                anchors.margins: ThemeTokens.dp(3)
                                                spacing: ThemeTokens.dp(3)

                                                FaderControl {
                                                    Layout.fillWidth: true
                                                    Layout.fillHeight: true
                                                    orientation: "vertical"
                                                    db: Number(chStrip.modelData.db !== undefined ? chStrip.modelData.db : -120)
                                                    handleResetExternally: true
                                                    capStyle: chStrip.isOut ? "copper_out" : "copper"
                                                    accentColor: chStrip.isOut ? root.colCopperDeep : root.colCopper
                                                    showRuler: true
                                                    mutedEff: Boolean(chStrip.modelData.mute || chStrip.modelData.groupMuted)
                                                    onDbMoved: (newDb) => root.callStore("setStripDb", [chStrip.modelData.key, newDb])
                                                    onResetRequested: root.callStore("setStripDb", [chStrip.modelData.key, 0.0])
                                                }

                                                GpuMeterBar {
                                                    Layout.preferredWidth: ThemeTokens.dp(chStrip.modelData.stereo ? 18 : 12)
                                                    Layout.fillHeight: true
                                                    Layout.topMargin: ThemeTokens.dp(8)
                                                    Layout.bottomMargin: ThemeTokens.dp(8)
                                                    channels: chStrip.modelData.stereo ? 2 : 1
                                                    orientation: "vertical"
                                                    styleName: "copper"
                                                    busKind: chStrip.modelData.kind
                                                    chanIndex: chStrip.modelData.channels ? chStrip.modelData.channels[0] : chStrip.modelData.index
                                                    lowColor: root.colGreenDeep
                                                    midColor: root.colGreen
                                                    highColor: root.colCopper
                                                    clipColor: root.colRed
                                                    bgColor: "#0d0907"
                                                    holdColor: root.colInk
                                                    showRms: root._store ? Boolean(root._store.meterRms) : true
                                                    onClicked: root.callStore("resetPeaks", [])
                                                }
                                            }
                                        }

                                        // 4. Copper LCD dB readout
                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: ThemeTokens.dp(19)
                                            radius: ThemeTokens.dp(3)
                                            color: root.colWellDark
                                            border.width: 1
                                            border.color: ThemeTokens.alphaColor("#f1bc96", 0.14)

                                            Text {
                                                anchors.centerIn: parent
                                                text: String(chStrip.modelData.dbText || "-inf") + " dB"
                                                color: chStrip.modelData.mute ? root.colRed : root.colCopper
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(9)
                                            }
                                        }

                                        // 5. Sculpted S | M rockers + single DSP trigger
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: ThemeTokens.dp(3)

                                            CopperRocker {
                                                visible: !chStrip.isOut
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: ThemeTokens.dp(20)
                                                compact: true
                                                label: "S"
                                                on: Boolean(chStrip.modelData.solo)
                                                tone: "amber"
                                                onClicked: root.callStore("setStripSolo", [chStrip.modelData.key, !chStrip.modelData.solo])
                                            }

                                            CopperRocker {
                                                visible: chStrip.isOut
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: ThemeTokens.dp(20)
                                                compact: true
                                                label: "SUB"
                                                fontPx: ThemeTokens.dp(7)
                                                on: Boolean(chStrip.modelData.selected)
                                                tone: "amber"
                                                onClicked: root.callStore("selectSubmix", [chStrip.modelData.index])
                                            }

                                            CopperRocker {
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: ThemeTokens.dp(20)
                                                compact: true
                                                label: "M"
                                                on: Boolean(chStrip.modelData.mute)
                                                tone: "red"
                                                onClicked: root.callStore("setStripMute", [chStrip.modelData.key, !chStrip.modelData.mute])
                                            }

                                            CopperRocker {
                                                visible: !chStrip.modelData.kind || chStrip.modelData.kind !== "play"
                                                Layout.preferredWidth: ThemeTokens.dp(26)
                                                Layout.preferredHeight: ThemeTokens.dp(20)
                                                compact: true
                                                label: "DSP"
                                                fontPx: ThemeTokens.dp(7)
                                                on: Boolean(chStrip.modelData.eqOn || chStrip.modelData.dynOn || chStrip.modelData.roomOn || root.drawerKey === chStrip.modelData.key)
                                                tone: (chStrip.modelData.eqOn || chStrip.modelData.dynOn || chStrip.modelData.roomOn) ? "green" : "copper"
                                                onClicked: {
                                                    var targetTab = chStrip.isOut
                                                                    ? (Boolean(chStrip.modelData.roomOn) ? "room" : "eq")
                                                                    : (Boolean(chStrip.modelData.dynOn) && !Boolean(chStrip.modelData.eqOn) ? "dyn" : "eq")
                                                    if (root.drawerKey === chStrip.modelData.key)
                                                        root.callStore("closeDrawer", [])
                                                    else
                                                        root.callStore("toggleDrawer", [chStrip.modelData.key, targetTab])
                                                }
                                            }
                                        }

                                        // 6. Warm Ivory / Copper Scribble-Strip Plate
                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: ThemeTokens.dp(22)
                                            radius: ThemeTokens.dp(3)
                                            border.width: 1
                                            border.color: chStrip.isSelected ? root.colCopper : "#8a6c5a"
                                            gradient: Gradient {
                                                GradientStop { position: 0.0; color: chStrip.isSelected ? "#fae0c8" : "#e8d8cc" }
                                                GradientStop { position: 1.0; color: chStrip.isSelected ? "#f1bc96" : "#d4beae" }
                                            }

                                            Rectangle {
                                                anchors.left: parent.left
                                                anchors.right: parent.right
                                                anchors.top: parent.top
                                                anchors.margins: 1
                                                height: 1
                                                color: ThemeTokens.alphaColor("#ffffff", 0.52)
                                            }

                                            Text {
                                                anchors.centerIn: parent
                                                width: parent.width - ThemeTokens.dp(6)
                                                text: String(chStrip.modelData.name || chStrip.modelData.standardName || "")
                                                color: "#21150f"
                                                font.family: ThemeTokens.fontUi
                                                font.pixelSize: ThemeTokens.dp(9)
                                                font.weight: Font.Bold
                                                horizontalAlignment: Text.AlignHCenter
                                                elide: Text.ElideRight
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: (mouse) => {
                                                    root.callStore("focusStrip", [chStrip.modelData.key])
                                                    if (chStrip.isOut && mouse.button === Qt.LeftButton)
                                                        root.callStore("selectSubmix", [chStrip.modelData.index])
                                                    if (mouse.button === Qt.RightButton)
                                                        stripMenu.openFor(chStrip.modelData)
                                                }
                                            }
                                        }
                                    }
                                }
                    }
                }
            }

            // Full docked Channel / EQ / Dynamics / Room EQ / FX Inspector
            DspInspectorPane {
                id: dspDrawer
                visible: root.drawerKey !== "" && root.drawerStrip !== null
                Layout.preferredWidth: ThemeTokens.dp(372)
                Layout.minimumWidth: ThemeTokens.dp(336)
                Layout.fillHeight: true
                strip: root.drawerStrip
                activeTab: root.drawerTab
                onActiveTabChanged: {
                    if (root._store && root.drawerKey !== "" && root._store.drawerTab !== activeTab)
                        root._store.drawerTab = activeTab
                }
                onCloseRequested: root.callStore("closeDrawer", [])
            }

            // Right Analog Channel & Control Room Bay (332 dp)
            Rectangle {
                Layout.preferredWidth: ThemeTokens.dp(332)
                Layout.fillHeight: true
                radius: ThemeTokens.dp(8)
                border.width: 1
                border.color: root.colBorder
                clip: true
                gradient: Gradient {
                    GradientStop { position: 0.0; color: root.colFaceplateHi }
                    GradientStop { position: 1.0; color: root.colFaceplate }
                }

                Flickable {
                    anchors.fill: parent
                    anchors.margins: ThemeTokens.dp(8)
                    clip: true
                    contentWidth: width
                    contentHeight: rightCol.implicitHeight + ThemeTokens.dp(8)
                    boundsBehavior: Flickable.StopAtBounds

                    ScrollBar.vertical: ScrollBar {
                        policy: ScrollBar.AsNeeded
                    }

                    ColumnLayout {
                        id: rightCol
                        width: parent.width
                        spacing: ThemeTokens.dp(6)

                        // MODULE A: Control Room & Master
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: crInner.implicitHeight + ThemeTokens.dp(14)
                            radius: ThemeTokens.dp(7)
                            color: ThemeTokens.alphaColor("#140e0b", 0.56)
                            border.width: 1
                            border.color: root.colBorderStrong

                            ColumnLayout {
                                id: crInner
                                anchors.fill: parent
                                anchors.margins: ThemeTokens.dp(7)
                                spacing: ThemeTokens.dp(6)

                                RowLayout {
                                    Layout.fillWidth: true
                                    Text {
                                        text: "CONTROL ROOM"
                                        color: root.colCopper
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(9)
                                        font.weight: Font.Bold
                                        font.letterSpacing: 1.0
                                    }
                                    Item { Layout.fillWidth: true }
                                    Text {
                                        text: (root._store && root._store.speakerBOn) ? "SPEAKER B" : "MAIN MON"
                                        color: root.colInkMuted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(8)
                                    }
                                }

                                // Flagship Main knob + Phones compact column
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(10)

                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(92)
                                        radius: ThemeTokens.dp(7)
                                        color: root.colWellDark
                                        border.width: 1
                                        border.color: root.colBorderStrong

                                        ColumnLayout {
                                            anchors.centerIn: parent
                                            spacing: ThemeTokens.dp(1)

                                            CopperDialCell {
                                                Layout.alignment: Qt.AlignHCenter
                                                dialSize: ThemeTokens.dp(58)
                                                value: root._store ? Number(root._store.mainDb) : 0.0
                                                minValue: -80.0
                                                maxValue: 6.0
                                                defaultValue: -12.0
                                                accent: root.colCopper
                                                onMoved: (v) => root.callStore("setMainDb", [v <= -80.0 ? -120.0 : v])
                                            }

                                            Text {
                                                Layout.alignment: Qt.AlignHCenter
                                                text: (root._store ? root._store.mainDbText : "0.0") + " dB"
                                                color: (root._store && root._store.mainMuted) ? root.colRed : root.colCopper
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(12)
                                                font.weight: Font.Bold
                                            }
                                        }
                                    }

                                    Rectangle {
                                        Layout.preferredWidth: ThemeTokens.dp(94)
                                        Layout.preferredHeight: ThemeTokens.dp(92)
                                        radius: ThemeTokens.dp(7)
                                        color: root.colWellDark
                                        border.width: 1
                                        border.color: root.colBorder

                                        ColumnLayout {
                                            anchors.centerIn: parent
                                            spacing: ThemeTokens.dp(1)

                                            CopperDialCell {
                                                Layout.alignment: Qt.AlignHCenter
                                                label: "PHONES"
                                                dialSize: ThemeTokens.dp(42)
                                                value: root._store ? Number(root._store.phonesDb) : -8.0
                                                minValue: -80.0
                                                maxValue: 6.0
                                                defaultValue: -8.0
                                                accent: root.colAmber
                                                onMoved: (v) => root.callStore("setPhonesDb", [v <= -80.0 ? -120.0 : v])
                                            }

                                            Text {
                                                Layout.alignment: Qt.AlignHCenter
                                                text: (root._store ? root._store.phonesDbText : "-8.0") + " dB"
                                                color: root.colInkMuted
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(9)
                                            }
                                        }
                                    }
                                }

                                // Beveled Control Room rockers (DIM, MONO, SPK B, TB, MUTE, RECALL)
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 3
                                    rowSpacing: ThemeTokens.dp(5)
                                    columnSpacing: ThemeTokens.dp(5)

                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(28)
                                        label: "DIM"
                                        showLed: true
                                        tone: "amber"
                                        on: Boolean(root._store && root._store.dimOn)
                                        onClicked: root.callStore("toggleDim", [])
                                    }
                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(28)
                                        label: "MONO"
                                        showLed: true
                                        tone: "copper"
                                        on: Boolean(root._store && root._store.monoOn)
                                        onClicked: root.callStore("toggleMono", [])
                                    }
                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(28)
                                        label: "SPK B"
                                        showLed: true
                                        tone: "copper"
                                        enabledState: Boolean(root._store && root._store.speakerBAvailable)
                                        on: Boolean(root._store && root._store.speakerBOn)
                                        onClicked: root.callStore("toggleSpeakerB", [])
                                    }
                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(28)
                                        label: "TB"
                                        showLed: true
                                        tone: "red"
                                        on: Boolean(root._store && root._store.talkbackOn)
                                        onClicked: root.callStore("toggleTalkback", [])
                                    }
                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(28)
                                        label: "MUTE"
                                        showLed: true
                                        tone: "red"
                                        on: Boolean(root._store && root._store.mainMuted)
                                        onClicked: root.callStore("toggleMainMute", [])
                                    }
                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(28)
                                        label: "RECALL"
                                        showLed: false
                                        tone: "copper"
                                        onClicked: root.callStore("recallMain", [])
                                    }
                                }
                            }
                        }

                        // MODULE B: Focused Analog Channel Strip
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: chModCol.implicitHeight + ThemeTokens.dp(14)
                            radius: ThemeTokens.dp(7)
                            color: ThemeTokens.alphaColor("#140e0b", 0.56)
                            border.width: 1
                            border.color: root.colBorder

                            ColumnLayout {
                                id: chModCol
                                anchors.fill: parent
                                anchors.margins: ThemeTokens.dp(7)
                                spacing: ThemeTokens.dp(5)

                                // Channel Title Header
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(6)

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 0
                                        Text {
                                            Layout.fillWidth: true
                                            text: root.focusedPrimaryTitle
                                            color: root.colInk
                                            font.family: ThemeTokens.fontUi
                                            font.pixelSize: ThemeTokens.dp(12)
                                            font.weight: Font.Bold
                                            elide: Text.ElideRight
                                        }
                                        Text {
                                            visible: root.showFocusedSubtitle
                                            text: root.focusedHwName
                                            color: root.colCopper
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(9)
                                            elide: Text.ElideRight
                                            Layout.fillWidth: true
                                        }
                                    }

                                    CopperRocker {
                                        visible: Boolean(root.focusedStrip && root.focusedStrip.canStereo)
                                        compact: true
                                        Layout.preferredHeight: ThemeTokens.dp(20)
                                        label: "ST"
                                        showLed: true
                                        tone: "copper"
                                        on: Boolean(root.focusedStrip && root.focusedStrip.stereo)
                                        onClicked: root.callStore("setStripStereo", [root.focusedKey, !(root.focusedStrip && root.focusedStrip.stereo)])
                                    }

                                    CopperRocker {
                                        visible: Boolean(root.focusedHw && root.focusedHw.hasAutoset)
                                        compact: true
                                        Layout.preferredHeight: ThemeTokens.dp(20)
                                        label: "AUTO"
                                        showLed: true
                                        tone: "green"
                                        on: Boolean(root.focusedHw && root.focusedHw.autoset)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "autoset", !(root.focusedHw && root.focusedHw.autoset)])
                                    }

                                    CopperRocker {
                                        visible: Boolean(root.focusedHw && root.focusedHw.hasCrossfeed && root.focusedHw.crossfeedItems && root.focusedHw.crossfeedItems.length > 0)
                                        compact: true
                                        Layout.preferredHeight: ThemeTokens.dp(20)
                                        label: {
                                            if (!root.focusedHw || !root.focusedHw.crossfeedItems)
                                                return ""
                                            var idx = Number(root.focusedHw.crossfeed || 0)
                                            return "CF " + String(root.focusedHw.crossfeedItems[idx] || idx)
                                        }
                                        on: Number(root.focusedHw.crossfeed || 0) > 0
                                        tone: "copper"
                                        onClicked: {
                                            if (!root.focusedHw || !root.focusedHw.crossfeedItems)
                                                return
                                            var len = root.focusedHw.crossfeedItems.length
                                            var next = (Number(root.focusedHw.crossfeed || 0) + 1) % Math.max(1, len)
                                            root.callStore("setHwCombo", [root.focusedKey, "crossfeed", next])
                                        }
                                    }

                                    CopperRocker {
                                        visible: Boolean(root.focusedHw && root.focusedHw.hasLevel && root.focusedHw.levelItems && root.focusedHw.levelItems.length > 0)
                                        compact: true
                                        Layout.preferredHeight: ThemeTokens.dp(20)
                                        label: {
                                            if (!root.focusedHw || !root.focusedHw.levelItems)
                                                return ""
                                            var idx = Number(root.focusedHw.level || 0)
                                            return String(root.focusedHw.levelItems[idx] || root.focusedHw.levelItems[0] || "")
                                        }
                                        on: true
                                        tone: "copper"
                                        onClicked: {
                                            if (!root.focusedHw || !root.focusedHw.levelItems)
                                                return
                                            var len = root.focusedHw.levelItems.length
                                            var next = (Number(root.focusedHw.level || 0) + 1) % Math.max(1, len)
                                            root.callStore("setHwCombo", [root.focusedKey, "level", next])
                                        }
                                    }
                                }

                                // Hardware rocker switches
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(4)
                                    visible: !root.focusedIsPlay

                                    CopperRocker {
                                        visible: !root.focusedIsOut
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "48V"
                                        showLed: true
                                        tone: "red"
                                        enabledState: Boolean(root.focusedHw.hasP48)
                                        on: Boolean(root.focusedHw.p48)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "p48", !root.focusedHw.p48])
                                    }
                                    CopperRocker {
                                        visible: !root.focusedIsOut
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "HI-Z"
                                        showLed: true
                                        tone: "copper"
                                        enabledState: Boolean(root.focusedHw.hasHiz)
                                        on: Boolean(root.focusedHw.hiz)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "hiz", !root.focusedHw.hiz])
                                    }
                                    CopperRocker {
                                        visible: root.focusedIsOut
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "LOOP"
                                        showLed: true
                                        tone: "copper"
                                        enabledState: Boolean(root.focusedHw.hasLoopback)
                                        on: Boolean(root.focusedHw.loopback)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "loopback", !root.focusedHw.loopback])
                                    }
                                    CopperRocker {
                                        visible: root.focusedIsOut
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "MONO"
                                        showLed: true
                                        tone: "amber"
                                        enabledState: Boolean(root.focusedHw.hasMono)
                                        on: Boolean(root.focusedHw.mono)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "mono", !root.focusedHw.mono])
                                    }
                                    CopperRocker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "PHASE"
                                        showLed: true
                                        tone: "amber"
                                        enabledState: Boolean(root.focusedHw.hasPhase)
                                        on: Boolean(root.focusedHw.phase)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "phase", !root.focusedHw.phase])
                                    }
                                    CopperRocker {
                                        visible: !root.focusedIsOut
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "M/S"
                                        showLed: true
                                        tone: "green"
                                        enabledState: Boolean(root.focusedHw.hasMsProc)
                                        on: Boolean(root.focusedHw.msProc)
                                        onClicked: root.callStore("setHwFlag", [root.focusedKey, "ms_proc", !root.focusedHw.msProc])
                                    }
                                    CopperRocker {
                                        visible: root.focusedIsOut
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(26)
                                        label: "REQ"
                                        showLed: true
                                        tone: "green"
                                        enabledState: Boolean(root.roomData.available)
                                        on: Boolean(root.roomData.on)
                                        onClicked: root.callStore("setRoomEqParam", [root.focusedKey, "on", !root.roomData.on])
                                    }
                                }

                                // Preamp Gain / Balance, FX Send / Return, Low Cut Frequency
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.topMargin: ThemeTokens.dp(2)
                                    spacing: ThemeTokens.dp(6)

                                    CopperDialCell {
                                        Layout.fillWidth: true
                                        label: root.focusedIsOut ? "BALANCE" : "PRE GAIN"
                                        valueText: root.focusedIsOut
                                                   ? (root.focusedHw.hasBalance ? root.fmtBalance(root.focusedHw.balance) : "N/A")
                                                   : (root.focusedHw.hasGain ? ("+" + Number(root.focusedHw.gain || 0).toFixed(1) + " dB") : "DIG")
                                        value: root.focusedIsOut
                                               ? Number(root.focusedHw.balance || 0)
                                               : Number(root.focusedHw.gain || 0)
                                        minValue: root.focusedIsOut ? -100 : 0
                                        maxValue: root.focusedIsOut ? 100 : Math.max(1, Number(root.focusedHw.gainMax || 75))
                                        defaultValue: 0
                                        bipolar: root.focusedIsOut
                                        disabled: root.focusedIsOut ? !Boolean(root.focusedHw.hasBalance) : !Boolean(root.focusedHw.hasGain)
                                        dialSize: ThemeTokens.dp(34)
                                        onMoved: (v) => {
                                            if (root.focusedIsOut)
                                                root.callStore("setHwBalance", [root.focusedKey, Math.round(v)])
                                            else
                                                root.callStore("setHwGain", [root.focusedKey, Math.round(v * 2) / 2])
                                        }
                                    }

                                    CopperDialCell {
                                        Layout.fillWidth: true
                                        label: root.focusedIsOut ? "FX RET" : "FX SEND"
                                        valueText: root.focusedStrip ? (root.fmtFxDb(root.focusedStrip.fxSendDb) + " dB") : "-inf"
                                        value: root.focusedStrip ? Number(root.focusedStrip.fxSendDb) : -65
                                        minValue: -65
                                        maxValue: 6
                                        defaultValue: -65
                                        disabled: !Boolean(root._store && root._store.hasFx && root.focusedStrip)
                                        dialSize: ThemeTokens.dp(34)
                                        onMoved: (v) => root.callStore("setFxSend", [root.focusedKey, v])
                                    }

                                    CopperDialCell {
                                        Layout.fillWidth: true
                                        label: "LO CUT"
                                        valueText: root.eqData.available ? (Math.round(Number(root.eqData.lc_freq || 100)) + " Hz") : "N/A"
                                        value: Number(root.eqData.lc_freq || 100)
                                        minValue: 20
                                        maxValue: 500
                                        defaultValue: 100
                                        logScale: true
                                        disabled: !Boolean(root.eqData.available)
                                        dialSize: ThemeTokens.dp(34)
                                        onMoved: (v) => root.callStore("setEqParam", [root.focusedKey, "lc_freq", Math.round(v)])
                                    }
                                }

                                // Live EQ / Dynamics curve graph + quick toggles
                                ColumnLayout {
                                    visible: Boolean(root.eqData.available || root.dynData.available)
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(5)

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: ThemeTokens.dp(4)

                                        CopperRocker {
                                            compact: true
                                            Layout.preferredHeight: ThemeTokens.dp(18)
                                            label: "EQ"
                                            tone: "green"
                                            on: Boolean(root.eqData.eq)
                                            onClicked: root.callStore("setEqParam", [root.focusedKey, "eq", !root.eqData.eq])
                                        }

                                        CopperRocker {
                                            compact: true
                                            Layout.preferredHeight: ThemeTokens.dp(18)
                                            label: "LC"
                                            tone: "green"
                                            on: Boolean(root.eqData.lc)
                                            onClicked: root.callStore("setEqParam", [root.focusedKey, "lc", !root.eqData.lc])
                                        }

                                        CopperRocker {
                                            compact: true
                                            Layout.preferredHeight: ThemeTokens.dp(18)
                                            label: "DYN"
                                            tone: "copper"
                                            on: Boolean(root.dynData.dyn)
                                            onClicked: root.callStore("setDynParam", [root.focusedKey, "dyn", !root.dynData.dyn])
                                        }

                                        Item { Layout.fillWidth: true }

                                        CopperRocker {
                                            compact: true
                                            Layout.preferredHeight: ThemeTokens.dp(18)
                                            label: "RST"
                                            tone: "amber"
                                            on: false
                                            onClicked: {
                                                if (root.rightDspTab === "dyn")
                                                    root.callStore("resetDyn", [root.focusedKey])
                                                else
                                                    root.callStore("resetEq", [root.focusedKey])
                                            }
                                        }

                                        CopperRocker {
                                            compact: true
                                            Layout.preferredHeight: ThemeTokens.dp(18)
                                            label: root.rightDspTab === "dyn" ? "VIEW EQ" : "VIEW DYN"
                                            tone: "copper"
                                            on: false
                                            onClicked: root.rightDspTab = (root.rightDspTab === "dyn" ? "eq" : "dyn")
                                        }

                                        CopperRocker {
                                            compact: true
                                            Layout.preferredHeight: ThemeTokens.dp(18)
                                            label: "FULL"
                                            tone: "copper"
                                            on: root.drawerKey !== "" && root.drawerKey === root.focusedKey
                                            enabledState: root.focusedKey !== ""
                                            onClicked: {
                                                if (root.drawerKey === root.focusedKey)
                                                    root.callStore("closeDrawer", [])
                                                else
                                                    root.callStore("toggleDrawer", [root.focusedKey, root.rightDspTab])
                                            }
                                        }
                                    }

                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(70)
                                        radius: ThemeTokens.dp(5)
                                        color: root.colWellDark
                                        border.width: 1
                                        border.color: root.colBorder

                                        GpuCurveGraph {
                                            anchors.fill: parent
                                            anchors.margins: ThemeTokens.dp(3)
                                            graphKind: root.rightDspTab === "dyn" ? "dynamics" : "eq"
                                            params: root.rightDspTab === "dyn" ? root.dynData : root.eqData
                                            accentColor: (root.rightDspTab === "dyn" ? Boolean(root.dynData.dyn) : Boolean(root.eqData.eq || root.eqData.lc))
                                                         ? root.colCopper
                                                         : "#80685b"
                                            gridColor: ThemeTokens.alphaColor("#f1bc96", 0.14)
                                            textColor: root.colInkDim
                                            bgColor: root.colWellDark
                                            sampleRate: root._store ? Number(root._store.sampleRate || 48000) : 48000
                                        }
                                    }

                                    // 3-Band Analog EQ Rotary Matrix
                                    ColumnLayout {
                                        visible: root.rightDspTab !== "dyn" && Boolean(root.eqData.available && root.eqData.bands)
                                        Layout.fillWidth: true
                                        spacing: ThemeTokens.dp(4)

                                        Repeater {
                                            model: (root.eqData.bands && root.eqData.bands.length === 3) ? root.eqData.bands : []
                                            delegate: RowLayout {
                                                required property var modelData
                                                required property int index
                                                readonly property var bandRanges: [[20, 600], [180, 7000], [1500, 18000]]
                                                readonly property real fMin: bandRanges[index][0]
                                                readonly property real fMax: bandRanges[index][1]
                                                readonly property string bandLabel: index === 0 ? "LOW" : (index === 1 ? "MID" : "HIGH")

                                                Layout.fillWidth: true
                                                spacing: ThemeTokens.dp(4)

                                                Text {
                                                    Layout.preferredWidth: ThemeTokens.dp(34)
                                                    text: bandLabel
                                                    color: root.colInkMuted
                                                    font.family: ThemeTokens.fontUi
                                                    font.pixelSize: ThemeTokens.dp(8)
                                                    font.weight: Font.Bold
                                                }

                                                CopperDialCell {
                                                    Layout.fillWidth: true
                                                    label: "dB"
                                                    valueText: (Number(modelData.gain) >= 0 ? "+" : "") + Number(modelData.gain).toFixed(1)
                                                    value: Number(modelData.gain || 0)
                                                    minValue: -20
                                                    maxValue: 20
                                                    defaultValue: 0
                                                    bipolar: true
                                                    dialSize: ThemeTokens.dp(34)
                                                    onMoved: (v) => root.callStore("setEqBand", [root.focusedKey, index, "gain", Math.round(v * 5) / 5])
                                                }

                                                CopperDialCell {
                                                    Layout.fillWidth: true
                                                    label: "Hz"
                                                    valueText: root.fmtFreq(modelData.freq)
                                                    value: Number(modelData.freq || 1000)
                                                    minValue: fMin
                                                    maxValue: fMax
                                                    defaultValue: index === 0 ? 100 : (index === 1 ? 1000 : 8000)
                                                    logScale: true
                                                    dialSize: ThemeTokens.dp(34)
                                                    onMoved: (v) => root.callStore("setEqBand", [root.focusedKey, index, "freq", Math.round(v)])
                                                }

                                                CopperDialCell {
                                                    Layout.fillWidth: true
                                                    label: "Q"
                                                    valueText: Number(modelData.q || 1.0).toFixed(1)
                                                    value: Number(modelData.q || 1.0)
                                                    minValue: 0.4
                                                    maxValue: 9.9
                                                    defaultValue: 1.0
                                                    dialSize: ThemeTokens.dp(34)
                                                    onMoved: (v) => root.callStore("setEqBand", [root.focusedKey, index, "q", Math.round(v * 10) / 10])
                                                }
                                            }
                                        }
                                    }

                                    // Compact Dynamics rotary row
                                    RowLayout {
                                        visible: root.rightDspTab === "dyn" && Boolean(root.dynData.available)
                                        Layout.fillWidth: true
                                        spacing: ThemeTokens.dp(4)

                                        CopperDialCell {
                                            Layout.fillWidth: true
                                            label: "THR"
                                            valueText: Number(root.dynData.cthr || -20).toFixed(0)
                                            value: Number(root.dynData.cthr || -20)
                                            minValue: -60
                                            maxValue: 0
                                            defaultValue: -20
                                            dialSize: ThemeTokens.dp(32)
                                            onMoved: (v) => root.callStore("setDynParam", [root.focusedKey, "cthr", Math.round(v * 2) / 2])
                                        }
                                        CopperDialCell {
                                            Layout.fillWidth: true
                                            label: "RATIO"
                                            valueText: Number(root.dynData.cratio || 2).toFixed(1) + ":1"
                                            value: Number(root.dynData.cratio || 2)
                                            minValue: 1.0
                                            maxValue: 10.0
                                            defaultValue: 2.0
                                            dialSize: ThemeTokens.dp(32)
                                            onMoved: (v) => root.callStore("setDynParam", [root.focusedKey, "cratio", Math.round(v * 10) / 10])
                                        }
                                        CopperDialCell {
                                            Layout.fillWidth: true
                                            label: "ATK"
                                            valueText: Math.round(Number(root.dynData.attack || 10)) + "ms"
                                            value: Number(root.dynData.attack || 10)
                                            minValue: 0
                                            maxValue: 200
                                            defaultValue: 10
                                            dialSize: ThemeTokens.dp(32)
                                            onMoved: (v) => root.callStore("setDynParam", [root.focusedKey, "attack", Math.round(v)])
                                        }
                                        CopperDialCell {
                                            Layout.fillWidth: true
                                            label: "REL"
                                            valueText: Math.round(Number(root.dynData.release || 100)) + "ms"
                                            value: Number(root.dynData.release || 100)
                                            minValue: 10
                                            maxValue: 1000
                                            defaultValue: 100
                                            dialSize: ThemeTokens.dp(32)
                                            onMoved: (v) => root.callStore("setDynParam", [root.focusedKey, "release", Math.round(v)])
                                        }
                                    }
                                }
                            }
                        }

                        // MODULE C: Global Reverb / Echo (compact)
                        Rectangle {
                            visible: Boolean(root._store && root._store.hasFx && root.fxData.available)
                            Layout.fillWidth: true
                            implicitHeight: fxCol.implicitHeight + ThemeTokens.dp(14)
                            radius: ThemeTokens.dp(7)
                            color: ThemeTokens.alphaColor("#140e0b", 0.56)
                            border.width: 1
                            border.color: root.colBorder

                            RowLayout {
                                id: fxCol
                                anchors.fill: parent
                                anchors.margins: ThemeTokens.dp(7)
                                spacing: ThemeTokens.dp(8)

                                CopperRocker {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(26)
                                    showLed: true
                                    label: (root.fxData.reverb && root.fxData.reverb.on) ? "REVERB ON" : "REVERB"
                                    tone: "green"
                                    on: Boolean(root.fxData.reverb && root.fxData.reverb.on)
                                    onClicked: root.callStore("setFxUnit", ["reverb", "on", !(root.fxData.reverb && root.fxData.reverb.on)])
                                }

                                CopperRocker {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(26)
                                    showLed: true
                                    label: (root.fxData.echo && root.fxData.echo.on) ? "ECHO ON" : "ECHO"
                                    tone: "amber"
                                    on: Boolean(root.fxData.echo && root.fxData.echo.on)
                                    onClicked: root.callStore("setFxUnit", ["echo", "on", !(root.fxData.echo && root.fxData.echo.on)])
                                }

                                CopperRocker {
                                    Layout.preferredWidth: ThemeTokens.dp(50)
                                    Layout.preferredHeight: ThemeTokens.dp(26)
                                    label: "EDIT"
                                    tone: "copper"
                                    on: root.drawerKey !== "" && root.drawerTab === "fx"
                                    onClicked: {
                                        if (root.drawerKey !== "" && root.drawerTab === "fx")
                                            root.callStore("closeDrawer", [])
                                        else
                                            root.callStore("toggleDrawer", [root.focusedKey || "in:0", "fx"])
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ============================================================
        // 3. BOTTOM PADDED DARK-LEATHER ARMREST (height: 54 dp)
        // ============================================================
        Rectangle {
            id: leatherArmrest
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(54)

            gradient: Gradient {
                GradientStop { position: 0.0; color: "#271b16" }
                GradientStop { position: 0.22; color: "#1d1410" }
                GradientStop { position: 0.72; color: "#160f0c" }
                GradientStop { position: 1.0; color: "#100a08" }
            }

            // Beveled top leather lip
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: 2
                color: "#3c291f"
            }

            // Lightweight stitched copper seams (single Canvas node instead of hundreds of Rectangles)
            Canvas {
                id: stitchCanvas
                anchors.fill: parent
                antialiasing: false
                onWidthChanged: requestPaint()
                onHeightChanged: requestPaint()
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var margin = ThemeTokens.dp(10)
                    var dash = ThemeTokens.dp(7)
                    var gap = ThemeTokens.dp(5)
                    ctx.lineWidth = 1
                    ctx.setLineDash([dash, gap])

                    ctx.strokeStyle = Qt.rgba(0.851, 0.541, 0.373, 0.52)
                    ctx.beginPath()
                    var topY = Math.round(ThemeTokens.dp(5)) + 0.5
                    ctx.moveTo(margin, topY)
                    ctx.lineTo(width - margin, topY)
                    ctx.stroke()

                    ctx.strokeStyle = Qt.rgba(0.851, 0.541, 0.373, 0.28)
                    ctx.beginPath()
                    var botY = Math.round(height - ThemeTokens.dp(4)) + 0.5
                    ctx.moveTo(margin, botY)
                    ctx.lineTo(width - margin, botY)
                    ctx.stroke()
                }
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(14)
                anchors.rightMargin: ThemeTokens.dp(14)
                spacing: ThemeTokens.dp(12)

                // Engraved brushed copper Snapshot plate
                Rectangle {
                    Layout.preferredHeight: ThemeTokens.dp(34)
                    Layout.preferredWidth: snapPlateRow.implicitWidth + ThemeTokens.dp(16)
                    radius: ThemeTokens.dp(6)
                    border.width: 1
                    border.color: ThemeTokens.alphaColor("#f1bc96", 0.26)
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#211813" }
                        GradientStop { position: 1.0; color: "#17100d" }
                    }

                    RowLayout {
                        id: snapPlateRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(6)

                        Text {
                            text: "SNAPSHOTS"
                            color: root.colCopper
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(9)
                            font.weight: Font.Bold
                            font.letterSpacing: 1.0
                        }

                        Rectangle {
                            Layout.preferredWidth: 1
                            Layout.preferredHeight: ThemeTokens.dp(18)
                            color: ThemeTokens.alphaColor("#f1bc96", 0.18)
                        }

                        Repeater {
                            model: (root._store && root._store.slotsList) ? root._store.slotsList : []
                            delegate: Rectangle {
                                required property var modelData
                                readonly property bool isAct: Boolean(modelData.active)
                                readonly property bool isFilled: Boolean(modelData.filled)

                                Layout.preferredWidth: Math.max(ThemeTokens.dp(38), snapLbl.implicitWidth + ThemeTokens.dp(14))
                                Layout.preferredHeight: ThemeTokens.dp(24)
                                radius: ThemeTokens.dp(4)
                                border.width: 1
                                border.color: isAct
                                              ? root.colCopper
                                              : (root.storeArmed ? root.colRed : (snMouse.containsMouse ? root.colCopper : root.colBorder))
                                gradient: Gradient {
                                    GradientStop { position: 0.0; color: isAct ? "#623f2b" : (isFilled ? "#3d2c23" : "#2b201a") }
                                    GradientStop { position: 1.0; color: isAct ? "#442a1c" : (isFilled ? "#261b15" : "#1c1410") }
                                }

                                Row {
                                    id: snapLbl
                                    anchors.centerIn: parent
                                    spacing: ThemeTokens.dp(4)

                                    Text {
                                        text: String((modelData.index || 0) + 1)
                                        color: isAct ? root.colInk : root.colCopper
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                        font.weight: Font.Bold
                                    }

                                    Text {
                                        visible: isFilled
                                        text: String(modelData.name || "")
                                        color: isAct ? root.colInk : root.colInkMuted
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(9)
                                        font.weight: Font.Medium
                                    }
                                }

                                MouseArea {
                                    id: snMouse
                                    anchors.fill: parent
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: (mouse) => {
                                        if (mouse.button === Qt.RightButton) {
                                            root.slotMenuTarget = modelData
                                            slotMenu.popup()
                                        } else {
                                            root.callStore("slotClicked", [modelData.index])
                                        }
                                    }
                                }
                            }
                        }

                        CopperRocker {
                            Layout.preferredWidth: ThemeTokens.dp(54)
                            Layout.preferredHeight: ThemeTokens.dp(24)
                            label: "STORE"
                            compact: true
                            tone: "red"
                            on: root.storeArmed
                            onClicked: {
                                if (root._store && root._store.storeArmed !== undefined)
                                    root._store.storeArmed = !root._store.storeArmed
                            }
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                // Engraved brushed copper Control Room quick nameplate
                Rectangle {
                    Layout.preferredHeight: ThemeTokens.dp(34)
                    Layout.preferredWidth: rightPlateRow.implicitWidth + ThemeTokens.dp(18)
                    radius: ThemeTokens.dp(6)
                    border.width: 1
                    border.color: ThemeTokens.alphaColor("#f1bc96", 0.24)
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#211813" }
                        GradientStop { position: 1.0; color: "#17100d" }
                    }

                    RowLayout {
                        id: rightPlateRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(6)

                        Text {
                            text: "COPPER ANALOG"
                            color: root.colCopperDeep
                            font.family: ThemeTokens.fontDisplay
                            font.pixelSize: ThemeTokens.dp(9)
                            font.letterSpacing: 1.4
                        }

                        Rectangle {
                            Layout.preferredWidth: 1
                            Layout.preferredHeight: ThemeTokens.dp(16)
                            color: ThemeTokens.alphaColor("#f1bc96", 0.16)
                        }

                        Text {
                            text: root._store ? (root._store.hwRoutes + " ROUTES") : "0 ROUTES"
                            color: root.colInkDim
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                        }
                    }
                }
            }
        }
    }

    // Strip context menu (actions execute once internally via StripContextMenu.handleActionsInternally)
    StripContextMenu {
        id: stripMenu
    }

    // Snapshot right-click menu (Store / Rename / Clear)
    Menu {
        id: slotMenu
        padding: ThemeTokens.dp(4)

        MenuItem {
            text: "Store Current Mix"
            enabled: root.slotMenuTarget !== null
            onTriggered: {
                if (root.slotMenuTarget)
                    root.callStore("storeSlot", [root.slotMenuTarget.index])
            }
        }

        MenuItem {
            text: "Store & Rename..."
            enabled: root.slotMenuTarget !== null
            onTriggered: {
                if (root.slotMenuTarget)
                    slotRenamePopup.openFor(root.slotMenuTarget, "store")
            }
        }

        MenuItem {
            text: "Rename..."
            enabled: root.slotMenuTarget !== null && Boolean(root.slotMenuTarget.filled)
            onTriggered: {
                if (root.slotMenuTarget)
                    slotRenamePopup.openFor(root.slotMenuTarget, "rename")
            }
        }

        MenuSeparator {}

        MenuItem {
            text: "Clear Slot"
            enabled: root.slotMenuTarget !== null && Boolean(root.slotMenuTarget.filled)
            onTriggered: {
                if (root.slotMenuTarget)
                    root.callStore("clearSlot", [root.slotMenuTarget.index])
            }
        }
    }

    Popup {
        id: slotRenamePopup
        property var targetSlot: null
        property string mode: "store" // "store" | "rename"
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: ThemeTokens.dp(240)
        padding: ThemeTokens.dp(12)

        background: Rectangle {
            color: root.colFaceplateHi
            border.width: 1
            border.color: root.colCopper
            radius: ThemeTokens.dp(6)
        }

        function openFor(slot, opMode) {
            targetSlot = slot
            mode = opMode || "store"
            slotNameInput.text = slot && slot.filled ? String(slot.name || "") : ""
            slotRenamePopup.open()
            slotNameInput.forceActiveFocus()
            slotNameInput.selectAll()
        }

        function submit() {
            if (slotRenamePopup.targetSlot) {
                var trimmed = slotNameInput.text.trim()
                if (slotRenamePopup.mode === "rename") {
                    if (trimmed.length > 0)
                        root.callStore("renameSlot", [slotRenamePopup.targetSlot.index, trimmed])
                } else {
                    root.callStore("storeSlot", [slotRenamePopup.targetSlot.index, trimmed])
                }
            }
            slotRenamePopup.close()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: ThemeTokens.dp(8)

            Text {
                text: slotRenamePopup.mode === "rename" ? "RENAME SNAPSHOT" : "STORE SNAPSHOT"
                color: root.colCopper
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                font.letterSpacing: 1.0
            }

            TextField {
                id: slotNameInput
                Layout.fillWidth: true
                placeholderText: "Snapshot name"
                onAccepted: slotRenamePopup.submit()
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                CopperRocker {
                    compact: true
                    label: "Cancel"
                    onClicked: slotRenamePopup.close()
                }
                CopperRocker {
                    compact: true
                    label: "Save"
                    on: true
                    tone: "copper"
                    onClicked: slotRenamePopup.submit()
                }
            }
        }
    }
}
