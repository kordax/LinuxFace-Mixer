import QtQuick
import LinuxFace.Gpu 1.0
import "../style"

Rectangle {
    id: root

    property var strip: null
    property string activeTab: "channel" // "channel" | "eq" | "dyn" | "room"
    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property var _strip: strip !== null ? strip : ((_store && _store.focusedStrip) ? _store.focusedStrip : null)
    readonly property string _key: (_strip && _strip.key !== undefined) ? String(_strip.key) : ((_store && _store.drawerKey) ? String(_store.drawerKey) : ((_store && _store.focusedKey) ? String(_store.focusedKey) : "in:0"))
    readonly property string _kind: (_strip && _strip.kind) ? _strip.kind : (_key.split(":")[0] || "in")
    readonly property int _idx: (_strip && _strip.index !== undefined) ? _strip.index : parseInt(_key.split(":")[1] || "0", 10)
    readonly property var _hw: (_strip && _strip.hw) ? _strip.hw : ({})
    readonly property color accentColor: ThemeTokens.categoryTint(_strip)

    readonly property var _eq: {
        var raw = (_store && _store.focusedEq) ? _store.focusedEq : ({})
        return (!raw.key || String(raw.key) === root._key) ? raw : ({})
    }
    readonly property var _dyn: {
        var raw = (_store && _store.focusedDyn) ? _store.focusedDyn : ({})
        return (!raw.key || String(raw.key) === root._key) ? raw : ({})
    }
    readonly property var _room: {
        var raw = (_store && _store.focusedRoomEq) ? _store.focusedRoomEq : ({})
        return (!raw.key || String(raw.key) === root._key) ? raw : ({})
    }
    readonly property var _fx: root.activeTab === "dyn" ? root._dyn : (root.activeTab === "room" ? root._room : root._eq)
    readonly property bool eqOn: Boolean(root._eq.eq)
    readonly property bool lcOn: Boolean(root._eq.lc)
    readonly property bool dynOn: Boolean(root._dyn.dyn)
    readonly property bool roomOn: Boolean(root._room.on !== undefined ? root._room.on : root._room.room)
    readonly property real _livePeakDb: {
        if (root._strip && root._strip.peakDb !== undefined && root._strip.peakDb !== null)
            return Number(root._strip.peakDb)
        if (root._store && root._store.focusedPeakDb !== undefined && root._store.focusedPeakDb !== null)
            return Number(root._store.focusedPeakDb)
        return -80.0
    }

    signal closeRequested()

    function _syncStripFocus() {
        if (root.strip !== null && root.strip.key !== undefined && root._store) {
            var sk = String(root.strip.key)
            if (String(root._store.focusedKey || "") !== sk && typeof root._store.focusStrip === "function") {
                root._store.focusStrip(sk)
            }
        }
    }

    function _ensureValidTab() {
        if (root._kind === "play" && (root.activeTab === "eq" || root.activeTab === "dyn" || root.activeTab === "room")) {
            root.activeTab = "channel"
        } else if (root.activeTab === "room" && root._kind !== "out") {
            root.activeTab = "eq"
        }
    }

    Component.onCompleted: {
        _syncStripFocus()
        _ensureValidTab()
    }
    onStripChanged: _syncStripFocus()
    onVisibleChanged: {
        if (visible) _syncStripFocus()
    }
    on_KindChanged: _ensureValidTab()

    // Reusable inline rotary dial with log mapping, Shift anchor reset, wheel, and bypass gating.
    component DrawerDial: Column {
        id: dd
        property string label: ""
        property real value: 0
        property real minValue: 0
        property real maxValue: 100
        property real defaultValue: 0
        property bool bipolar: false
        property bool logarithmic: false
        property string unit: ""
        property int decimals: 1
        property bool disabled: false
        property real dialSize: ThemeTokens.dp(48)
        property string valuePrefix: ""
        signal moved(real v)

        function _normFromVal(v) {
            if (dd.logarithmic && dd.minValue > 0 && dd.maxValue > dd.minValue) {
                var clamped = Math.max(dd.minValue, Math.min(dd.maxValue, v))
                return Math.log(clamped / dd.minValue) / Math.log(dd.maxValue / dd.minValue)
            }
            return (Math.max(dd.minValue, Math.min(dd.maxValue, v)) - dd.minValue) / Math.max(1e-9, dd.maxValue - dd.minValue)
        }

        function _valFromNorm(n) {
            var c = Math.max(0.0, Math.min(1.0, n))
            if (dd.logarithmic && dd.minValue > 0 && dd.maxValue > dd.minValue) {
                return dd.minValue * Math.pow(dd.maxValue / dd.minValue, c)
            }
            return dd.minValue + c * (dd.maxValue - dd.minValue)
        }

        spacing: ThemeTokens.dp(4)

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: dd.label
            color: dd.disabled ? ThemeTokens.muted : ThemeTokens.dim
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(9)
        }

        GpuRotaryDial {
            id: dDial
            width: dd.dialSize
            height: dd.dialSize
            anchors.horizontalCenter: parent.horizontalCenter
            styleName: ThemeTokens.dialStyle
            value: dd.value
            minValue: dd.minValue
            maxValue: dd.maxValue
            defaultValue: dd.defaultValue
            bipolar: dd.bipolar
            accentColor: root.accentColor
            ringColor: ThemeTokens.hairStrong
            bodyTop: ThemeTokens.bgElev
            bodyBot: ThemeTokens.card
            textColor: ThemeTokens.text
            disabled: dd.disabled

            function _syncLog() {
                if ("logarithmic" in dDial) {
                    dDial.logarithmic = dd.logarithmic
                }
            }
            Component.onCompleted: _syncLog()
            Connections {
                target: dd
                function onLogarithmicChanged() { dDial._syncLog() }
            }

            MouseArea {
                anchors.fill: parent
                enabled: !dd.disabled
                hoverEnabled: true
                preventStealing: true
                cursorShape: dd.disabled ? Qt.ArrowCursor : Qt.SizeVerCursor
                property real startY: 0
                property real startNorm: 0
                property real lastNorm: 0
                property bool lastShift: false
                onPressed: (mouse) => {
                    if (mouse.modifiers & Qt.AltModifier) {
                        dd.moved(dd.defaultValue)
                        return
                    }
                    startY = mouse.y
                    startNorm = dd._normFromVal(dd.value)
                    lastNorm = startNorm
                    lastShift = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                }
                onPositionChanged: (mouse) => {
                    if (!pressed) return
                    var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                    if (fine !== lastShift) {
                        lastShift = fine
                        startY = mouse.y
                        startNorm = lastNorm
                        return
                    }
                    var sens = fine ? 0.0012 : 0.005
                    var nextNorm = Math.max(0.0, Math.min(1.0, startNorm + (startY - mouse.y) * sens))
                    lastNorm = nextNorm
                    dd.moved(dd._valFromNorm(nextNorm))
                }
                onDoubleClicked: dd.moved(dd.defaultValue)
                onWheel: (wheel) => {
                    if (wheel.angleDelta.y === 0) return
                    var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                    var step = fine ? 0.005 : 0.025
                    var dir = wheel.angleDelta.y > 0 ? 1 : -1
                    var curNorm = dd._normFromVal(dd.value)
                    var nextNorm = Math.max(0.0, Math.min(1.0, curNorm + dir * step))
                    dd.moved(dd._valFromNorm(nextNorm))
                    wheel.accepted = true
                }
            }
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: dd.valuePrefix + dd.value.toFixed(dd.decimals) + dd.unit
            color: dd.disabled ? ThemeTokens.muted : ThemeTokens.soft
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(9)
        }
    }

    implicitHeight: ThemeTokens.dp(196)
    color: ThemeTokens.panel
    border.width: 1
    border.color: ThemeTokens.hairStrong
    radius: ThemeTokens.radiusMd

    function _callStore(name, args) {
        if (_store && typeof _store[name] === "function")
            _store[name].apply(_store, args)
    }

    // Header strip with tabs, bypass, and close.
    Item {
        id: header
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: ThemeTokens.dp(30)

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: ThemeTokens.hair
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: ThemeTokens.dp(10)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(6)

            Rectangle {
                width: ThemeTokens.dp(6)
                height: ThemeTokens.dp(6)
                radius: 3
                color: root.accentColor
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: (_strip && (_strip.name || _strip.label)) ? (_strip.name || _strip.label) : "Channel DSP"
                color: ThemeTokens.text
                font.family: ThemeTokens.fontUi
                font.pixelSize: ThemeTokens.dp(11)
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
            }

            Item { width: ThemeTokens.dp(8); height: 1 }

            ChipButton {
                text: "Channel"
                compact: true
                checked: root.activeTab === "channel"
                customColor: root.accentColor
                onClicked: root.activeTab = "channel"
            }

            ChipButton {
                text: "EQ"
                compact: true
                visible: root._kind !== "play"
                checked: root.activeTab === "eq"
                customColor: root.accentColor
                onClicked: root.activeTab = "eq"
            }

            ChipButton {
                text: "Dyn"
                compact: true
                visible: root._kind !== "play"
                checked: root.activeTab === "dyn"
                customColor: root.accentColor
                onClicked: root.activeTab = "dyn"
            }

            ChipButton {
                text: "Room"
                compact: true
                checked: root.activeTab === "room"
                customColor: root.accentColor
                visible: root._kind === "out"
                onClicked: root.activeTab = "room"
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: ThemeTokens.dp(8)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(6)

            ChipButton {
                visible: root.activeTab !== "channel"
                text: root.activeTab === "eq" ? (root.eqOn ? "EQ On" : "Bypass")
                      : (root.activeTab === "dyn" ? (root.dynOn ? "Dyn On" : "Bypass")
                      : (root.roomOn ? "Room On" : "Bypass"))
                compact: true
                led: true
                tone: "ok"
                checked: root.activeTab === "eq" ? root.eqOn : (root.activeTab === "dyn" ? root.dynOn : root.roomOn)
                onClicked: {
                    if (root.activeTab === "eq")
                        root._callStore("setEqParam", [root._key, "eq", !root.eqOn])
                    else if (root.activeTab === "dyn")
                        root._callStore("setDynParam", [root._key, "dyn", !root.dynOn])
                    else
                        root._callStore("setRoomEqParam", [root._key, "on", !root.roomOn])
                }
            }

            ChipButton {
                visible: root.activeTab !== "channel"
                text: "Reset"
                compact: true
                onClicked: {
                    if (root.activeTab === "eq")
                        root._callStore("resetEq", [root._key])
                    else if (root.activeTab === "dyn")
                        root._callStore("resetDyn", [root._key])
                    else
                        root._callStore("resetRoomEq", [root._key])
                }
            }

            ChipButton {
                text: "X"
                compact: true
                onClicked: root.closeRequested()
            }
        }
    }

    // Body: Channel settings view (full width) OR curve graph + scrollable dials.
    Flickable {
        visible: root.activeTab === "channel"
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: ThemeTokens.dp(10)
        clip: true
        contentWidth: Math.max(width, chInlineRow.implicitWidth)
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds

        Row {
            id: chInlineRow
            height: parent.height
            spacing: ThemeTokens.dp(14)

            // Flags column
            Column {
                spacing: ThemeTokens.dp(6)
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    text: "HARDWARE FLAGS"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(8)
                    font.letterSpacing: 0.8
                }

                Flow {
                    width: ThemeTokens.dp(190)
                    spacing: ThemeTokens.dp(4)

                    ChipButton {
                        visible: Boolean(root._strip && root._strip.canStereo)
                        text: "Stereo"
                        compact: true
                        led: true
                        pill: true
                        tone: "accent"
                        checked: Boolean(root._strip && root._strip.stereo)
                        onClicked: root._callStore("setStripStereo", [root._key, !(root._strip && root._strip.stereo)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasP48)
                        text: "48V"
                        compact: true
                        led: true
                        pill: true
                        tone: "danger"
                        checked: Boolean(root._hw.p48)
                        onClicked: root._callStore("setHwFlag", [root._key, "p48", !Boolean(root._hw.p48)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasHiz)
                        text: "Hi-Z"
                        compact: true
                        led: true
                        pill: true
                        tone: "accent"
                        checked: Boolean(root._hw.hiz)
                        onClicked: root._callStore("setHwFlag", [root._key, "hiz", !Boolean(root._hw.hiz)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasAutoset)
                        text: "AutoSet"
                        compact: true
                        led: true
                        pill: true
                        tone: "ok"
                        checked: Boolean(root._hw.autoset)
                        onClicked: root._callStore("setHwFlag", [root._key, "autoset", !Boolean(root._hw.autoset)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasPhase)
                        text: "Phase"
                        compact: true
                        led: true
                        pill: true
                        tone: "accent"
                        checked: Boolean(root._hw.phase)
                        onClicked: root._callStore("setHwFlag", [root._key, "phase", !Boolean(root._hw.phase)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasMsProc)
                        text: "M/S"
                        compact: true
                        led: true
                        pill: true
                        tone: "accent"
                        checked: Boolean(root._hw.msProc)
                        onClicked: root._callStore("setHwFlag", [root._key, "ms_proc", !Boolean(root._hw.msProc)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasMono)
                        text: "Mono"
                        compact: true
                        led: true
                        pill: true
                        tone: "solo"
                        checked: Boolean(root._hw.mono)
                        onClicked: root._callStore("setHwFlag", [root._key, "mono", !Boolean(root._hw.mono)])
                    }
                    ChipButton {
                        visible: Boolean(root._hw.hasLoopback)
                        text: "Loopback"
                        compact: true
                        led: true
                        pill: true
                        tone: "ok"
                        checked: Boolean(root._hw.loopback)
                        onClicked: root._callStore("setHwFlag", [root._key, "loopback", !Boolean(root._hw.loopback)])
                    }
                }
            }

            // Gain dial
            DrawerDial {
                visible: Boolean(root._hw.hasGain)
                anchors.verticalCenter: parent.verticalCenter
                label: "Pre Gain"
                dialSize: ThemeTokens.dp(50)
                value: Number(root._hw.gain !== undefined ? root._hw.gain : 0)
                minValue: 0
                maxValue: Number(root._hw.gainMax !== undefined && root._hw.gainMax > 0 ? root._hw.gainMax : 12)
                defaultValue: 0
                valuePrefix: "+"
                unit: " dB"
                decimals: 1
                onMoved: (v) => root._callStore("setHwGain", [root._key, v])
            }

            // Compact Pan / Balance / FX Send controls
            Row {
                anchors.verticalCenter: parent.verticalCenter
                spacing: ThemeTokens.dp(12)

                DrawerDial {
                    visible: root._kind !== "out"
                    label: "Pan"
                    dialSize: ThemeTokens.dp(46)
                    value: Number(root._strip && root._strip.pan !== undefined ? root._strip.pan : 0)
                    minValue: -1
                    maxValue: 1
                    defaultValue: 0
                    bipolar: true
                    decimals: 2
                    onMoved: (v) => root._callStore("setStripPan", [root._key, v])
                }

                DrawerDial {
                    visible: Boolean(root._hw.hasBalance)
                    label: "Balance"
                    dialSize: ThemeTokens.dp(46)
                    value: Number(root._hw.balance !== undefined ? root._hw.balance : 0)
                    minValue: -100
                    maxValue: 100
                    defaultValue: 0
                    bipolar: true
                    decimals: 0
                    onMoved: (v) => root._callStore("setHwBalance", [root._key, Math.round(v)])
                }

                DrawerDial {
                    visible: Boolean(root._store && root._store.hasFx)
                    label: root._kind === "out" ? "FX Return" : "FX Send"
                    dialSize: ThemeTokens.dp(46)
                    value: Math.min(0, Number(root._strip && root._strip.fxSendDb !== undefined ? root._strip.fxSendDb : -65))
                    minValue: -65
                    maxValue: 0
                    defaultValue: -65
                    unit: " dB"
                    decimals: 1
                    onMoved: (v) => root._callStore("setFxSend", [root._key, Math.min(0, v)])
                }
            }

            // Reference level pills
            Column {
                visible: Boolean(root._hw.hasLevel && root._hw.levelItems && root._hw.levelItems.length > 0)
                spacing: ThemeTokens.dp(6)
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    text: "REF LEVEL"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(8)
                    font.letterSpacing: 0.8
                }

                Row {
                    spacing: ThemeTokens.dp(4)
                    Repeater {
                        model: (root._hw.levelItems) ? root._hw.levelItems : []
                        delegate: ChipButton {
                            required property int index
                            required property string modelData
                            text: modelData
                            compact: true
                            pill: true
                            customColor: root.accentColor
                            checked: Number(root._hw.level || 0) === index
                            onClicked: root._callStore("setHwCombo", [root._key, "level", index])
                        }
                    }
                }
            }

            // Crossfeed pills (phones/outputs)
            Column {
                visible: Boolean(root._hw.hasCrossfeed && root._hw.crossfeedItems && root._hw.crossfeedItems.length > 0)
                spacing: ThemeTokens.dp(6)
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    text: "CROSSFEED"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(8)
                    font.letterSpacing: 0.8
                }

                Row {
                    spacing: ThemeTokens.dp(4)
                    Repeater {
                        model: (root._hw.crossfeedItems) ? root._hw.crossfeedItems : []
                        delegate: ChipButton {
                            required property int index
                            required property string modelData
                            text: modelData
                            compact: true
                            pill: true
                            customColor: root.accentColor
                            checked: Number(root._hw.crossfeed || 0) === index
                            onClicked: root._callStore("setHwCombo", [root._key, "crossfeed", index])
                        }
                    }
                }
            }
        }
    }

    // Body: live curve graph on left, key rotary dials on right.
    Row {
        visible: root.activeTab !== "channel"
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: ThemeTokens.dp(10)
        spacing: ThemeTokens.dp(12)

        Rectangle {
            width: Math.max(ThemeTokens.dp(200), parent.width * 0.48)
            height: parent.height
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hair

            GpuCurveGraph {
                anchors.fill: parent
                anchors.margins: ThemeTokens.dp(4)
                graphKind: root.activeTab === "dyn" ? "dynamics" : (root.activeTab === "room" ? "room_eq" : "eq")
                params: root._fx
                accentColor: root.accentColor
                gridColor: ThemeTokens.hair
                textColor: ThemeTokens.dim
                bgColor: ThemeTokens.well
                sampleRate: (root._store && root._store.sampleRate) ? root._store.sampleRate : 48000
                liveLevelDb: root._livePeakDb
            }
        }

        // EQ dials
        Row {
            visible: root.activeTab === "eq"
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(12)

            Repeater {
                model: [
                    { label: "LC Freq", key: "lc_freq", field: "lc_freq", def: 100, min: 20, max: 500, bipolar: false, log: true, unit: "Hz", isEq: false },
                    { label: "Low", key: "eq_g1", band: 0, field: "gain", def: 0, min: -20, max: 20, bipolar: true, log: false, unit: "dB", isEq: true },
                    { label: "Mid", key: "eq_g2", band: 1, field: "gain", def: 0, min: -20, max: 20, bipolar: true, log: false, unit: "dB", isEq: true },
                    { label: "High", key: "eq_g3", band: 2, field: "gain", def: 0, min: -20, max: 20, bipolar: true, log: false, unit: "dB", isEq: true },
                    { label: "Mid Freq", key: "eq_f2", band: 1, field: "freq", def: 1000, min: 20, max: 20000, bipolar: false, log: true, unit: "Hz", isEq: true }
                ]
                delegate: DrawerDial {
                    required property var modelData
                    label: modelData.label
                    value: (root._fx && root._fx[modelData.key] !== undefined) ? Number(root._fx[modelData.key]) : modelData.def
                    minValue: modelData.min
                    maxValue: modelData.max
                    defaultValue: modelData.def
                    bipolar: modelData.bipolar
                    logarithmic: modelData.log
                    unit: modelData.unit
                    decimals: modelData.unit === "dB" ? 1 : 0
                    disabled: modelData.key === "lc_freq" ? !root.lcOn : !root.eqOn
                    onMoved: (v) => {
                        var outVal = modelData.unit === "Hz" ? Math.round(v) : v
                        if (modelData.isEq)
                            root._callStore("setEqBand", [root._key, modelData.band, modelData.field, outVal])
                        else
                            root._callStore("setEqParam", [root._key, modelData.field, outVal])
                    }
                }
            }
        }

        // Dynamics dials
        Row {
            visible: root.activeTab === "dyn"
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(12)

            Repeater {
                model: [
                    { label: "Gain", key: "gain", def: 0, min: -30, max: 30, bipolar: true, unit: "dB" },
                    { label: "Comp Thr", key: "cthr", def: -20, min: -60, max: 0, bipolar: false, unit: "dB" },
                    { label: "Ratio", key: "cratio", def: 2, min: 1, max: 10, bipolar: false, unit: ":1" },
                    { label: "Attack", key: "attack", def: 10, min: 0, max: 200, bipolar: false, unit: "ms" },
                    { label: "Release", key: "release", def: 100, min: 100, max: 999, bipolar: false, unit: "ms" }
                ]
                delegate: DrawerDial {
                    required property var modelData
                    label: modelData.label
                    value: (root._fx && root._fx[modelData.key] !== undefined) ? Number(root._fx[modelData.key]) : modelData.def
                    minValue: modelData.min
                    maxValue: modelData.max
                    defaultValue: modelData.def
                    bipolar: modelData.bipolar
                    unit: modelData.unit
                    decimals: modelData.unit === "ms" ? 0 : 1
                    disabled: !root.dynOn
                    onMoved: (v) => root._callStore("setDynParam", [root._key, modelData.key, modelData.unit === "ms" ? Math.round(v) : v])
                }
            }
        }

        // Room EQ quick dials
        Row {
            visible: root.activeTab === "room"
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(12)

            Repeater {
                model: [
                    { label: "Delay", key: "delay", field: "delay", def: 0, min: 0, max: 42.5, unit: "ms" },
                    { label: "Vol Cal", key: "volcal", field: "volcal", def: 0, min: -24, max: 3, unit: "dB" },
                    { label: "B1 60Hz", key: "g1", field: "gain", def: 0, min: -20, max: 20, unit: "dB", band: 0 },
                    { label: "B5 1kHz", key: "g5", field: "gain", def: 0, min: -20, max: 20, unit: "dB", band: 4 },
                    { label: "B9 16kHz", key: "g9", field: "gain", def: 0, min: -20, max: 20, unit: "dB", band: 8 }
                ]
                delegate: DrawerDial {
                    required property var modelData
                    label: modelData.label
                    value: (root._fx && root._fx[modelData.key] !== undefined) ? Number(root._fx[modelData.key]) : modelData.def
                    minValue: modelData.min
                    maxValue: modelData.max
                    defaultValue: modelData.def
                    bipolar: modelData.min < 0 && modelData.max > 0
                    unit: modelData.unit
                    decimals: 1
                    disabled: !root.roomOn
                    onMoved: (v) => {
                        if (modelData.band !== undefined)
                            root._callStore("setRoomEqBand", [root._key, modelData.band, modelData.field, v])
                        else
                            root._callStore("setRoomEqParam", [root._key, modelData.field, v])
                    }
                }
            }
        }
    }
}
