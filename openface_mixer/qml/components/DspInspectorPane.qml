import QtQuick
import QtQuick.Controls
import LinuxFace.Gpu 1.0
import "../style"

Rectangle {
    id: root

    property var strip: null
    property string activeTab: "channel" // "channel" | "eq" | "dyn" | "room" | "fx"
    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property var _strip: strip !== null ? strip : ((_store && _store.focusedStrip) ? _store.focusedStrip : null)
    readonly property string _key: (_strip && _strip.key !== undefined) ? String(_strip.key) : ((_store && _store.focusedKey) ? String(_store.focusedKey) : "in:0")
    readonly property string _kind: (_strip && _strip.kind) ? _strip.kind : (_key.split(":")[0] || "in")
    readonly property int _idx: (_strip && _strip.index !== undefined) ? _strip.index : parseInt(_key.split(":")[1] || "0", 10)
    readonly property var _eq: (_store && _store.focusedEq) ? _store.focusedEq : ({})
    readonly property var _dyn: (_store && _store.focusedDyn) ? _store.focusedDyn : ({})
    readonly property var _room: (_store && _store.focusedRoomEq) ? _store.focusedRoomEq : ({})
    readonly property var _fx: root.activeTab === "dyn" ? root._dyn : (root.activeTab === "room" ? root._room : root._eq)
    readonly property var _hw: (_strip && _strip.hw) ? _strip.hw : ({})
    readonly property color accentColor: ThemeTokens.categoryTint(_strip)
    property int selectedRoomBand: 0

    readonly property var reverbTypes: [
        "Small Room", "Medium Room", "Large Room", "Walls", "Shorty",
        "Attack", "Swagger", "Old School", "Echoistic", "8plus9",
        "Grand Wide", "Thicker", "Envelope", "Gated", "Space"
    ]
    readonly property var echoTypes: ["Stereo Echo", "Stereo Cross", "Pong Echo"]
    readonly property var echoHighcuts: ["Off", "16 kHz", "12 kHz", "8 kHz", "4 kHz", "2 kHz"]
    readonly property var eqSlopes: ["6 dB/oct", "12 dB/oct", "18 dB/oct", "24 dB/oct"]
    readonly property var band1Types: (root._eq && root._eq.types1 && root._eq.types1.length > 0) ? root._eq.types1 : ["Peak", "Low Shelf", "High Pass"]
    readonly property var band3Types: (root._eq && root._eq.types3 && root._eq.types3.length > 0) ? root._eq.types3 : ["Peak", "High Shelf", "Low Pass"]
    readonly property var roomDefaultFreqs: [60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000]

    signal closeRequested()

    color: ThemeTokens.panel
    border.width: 1
    border.color: ThemeTokens.hair
    radius: ThemeTokens.radiusMd

    function _callStore(name, args) {
        if (_store && typeof _store[name] === "function")
            _store[name].apply(_store, args)
    }

    function _fxVal(key, def) {
        if (_fx && _fx[key] !== undefined && _fx[key] !== null)
            return _fx[key]
        return def
    }

    function _hwFlag(key) {
        if (_hw && _hw[key] !== undefined)
            return Boolean(_hw[key])
        if (_strip && _strip[key] !== undefined)
            return Boolean(_strip[key])
        return false
    }

    function _fxUnitVal(unit, key, def) {
        if (_store && _store.globalFx && _store.globalFx[unit] && _store.globalFx[unit][key] !== undefined)
            return _store.globalFx[unit][key]
        return def
    }

    function _reverbUses(paramKey) {
        var rtype = Math.round(Number(root._fxUnitVal("reverb", "type", 1)))
        if (_store && _store.reverbUses !== undefined && _store.reverbUses !== null) {
            var ru = _store.reverbUses
            if (typeof ru === "function")
                return Boolean(ru(rtype, paramKey))
            if (Array.isArray(ru))
                return ru.indexOf(paramKey) >= 0
            if (ru[paramKey] !== undefined)
                return Boolean(ru[paramKey])
        }
        if (paramKey === "roomscale") return rtype >= 0 && rtype <= 11
        if (paramKey === "attack") return rtype === 12
        if (paramKey === "hold" || paramKey === "release") return rtype === 12 || rtype === 13
        if (paramKey === "time" || paramKey === "damp") return rtype === 14
        return true
    }

    readonly property real _livePeakDb: {
        if (root._strip && root._strip.peakDb !== undefined && root._strip.peakDb !== null)
            return Number(root._strip.peakDb)
        if (root._store && root._store.focusedPeakDb !== undefined && root._store.focusedPeakDb !== null)
            return Number(root._store.focusedPeakDb)
        return -80.0
    }

    function _ensureValidTab() {
        var k = root._kind
        var hasRoom = (k === "out") && (!root._store || Boolean(root._store.hasRoomEq))
        var hasFxTab = Boolean(root._store && root._store.hasFx)
        if (k === "play" && (root.activeTab === "eq" || root.activeTab === "dyn" || root.activeTab === "room")) {
            root.activeTab = "channel"
        } else if (root.activeTab === "room" && !hasRoom) {
            root.activeTab = (k === "play") ? "channel" : "eq"
        } else if (root.activeTab === "fx" && !hasFxTab) {
            root.activeTab = "channel"
        }
    }

    Component.onCompleted: _ensureValidTab()
    on_KindChanged: _ensureValidTab()
    on_KeyChanged: _ensureValidTab()

    // Explicit dark studio ComboBox so zero stark-white controls appear on any theme.
    component DarkComboBox: ComboBox {
        id: dcb
        implicitHeight: ThemeTokens.dp(24)
        leftPadding: ThemeTokens.dp(8)
        rightPadding: ThemeTokens.dp(22)
        hoverEnabled: true

        contentItem: Text {
            text: dcb.displayText
            color: dcb.enabled ? ThemeTokens.text : ThemeTokens.muted
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(9)
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        indicator: Canvas {
            x: dcb.width - width - ThemeTokens.dp(6)
            y: Math.round((dcb.height - height) / 2)
            width: ThemeTokens.dp(8)
            height: ThemeTokens.dp(5)
            property color chevCol: dcb.hovered ? ThemeTokens.text : ThemeTokens.dim
            onChevColChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                ctx.strokeStyle = chevCol
                ctx.lineWidth = 1.4
                ctx.lineCap = "round"
                ctx.lineJoin = "round"
                ctx.beginPath()
                ctx.moveTo(1, 1)
                ctx.lineTo(width / 2, height - 1)
                ctx.lineTo(width - 1, 1)
                ctx.stroke()
            }
        }

        background: Rectangle {
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.well
            border.width: dcb.activeFocus || dcb.popup.visible ? 1.5 : 1
            border.color: dcb.activeFocus || dcb.popup.visible ? ThemeTokens.accent
                        : dcb.hovered ? ThemeTokens.hairStrong
                        : ThemeTokens.hairStrong
        }

        delegate: ItemDelegate {
            width: dcb.popup.width
            height: ThemeTokens.dp(24)
            highlighted: dcb.highlightedIndex === index
            contentItem: Text {
                text: String(modelData)
                color: highlighted ? ThemeTokens.accentInk : ThemeTokens.text
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            background: Rectangle {
                color: highlighted ? ThemeTokens.accent : "transparent"
                radius: ThemeTokens.radiusSm
            }
        }

        popup: Popup {
            y: dcb.height + ThemeTokens.dp(2)
            width: Math.max(dcb.width, ThemeTokens.dp(108))
            implicitHeight: Math.min(contentItem.implicitHeight + ThemeTokens.dp(8), ThemeTokens.dp(240))
            padding: ThemeTokens.dp(4)

            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: dcb.popup.visible ? dcb.delegateModel : null
                currentIndex: dcb.highlightedIndex
                ScrollIndicator.vertical: ScrollIndicator {}
            }

            background: Rectangle {
                color: ThemeTokens.panel
                border.width: 1
                border.color: ThemeTokens.hairStrong
                radius: ThemeTokens.radiusMd
            }
        }
    }

    // Explicit dark studio Slider so zero OS-blue controls appear on any theme.
    component DarkSlider: Slider {
        id: dsl
        property color fillColor: root.accentColor
        property real handleSize: ThemeTokens.dp(12)
        implicitHeight: ThemeTokens.dp(20)
        hoverEnabled: true

        background: Rectangle {
            x: dsl.leftPadding
            y: dsl.topPadding + (dsl.availableHeight - height) / 2
            width: dsl.availableWidth
            height: Math.max(ThemeTokens.dp(4), 4)
            radius: height / 2
            color: ThemeTokens.well
            border.width: 1
            border.color: ThemeTokens.hairStrong

            Rectangle {
                width: Math.max(0, Math.min(parent.width, dsl.visualPosition * parent.width))
                height: parent.height
                radius: parent.radius
                color: dsl.enabled ? dsl.fillColor : ThemeTokens.muted
            }
        }

        handle: Rectangle {
            x: dsl.leftPadding + dsl.visualPosition * (dsl.availableWidth - width)
            y: dsl.topPadding + (dsl.availableHeight - height) / 2
            width: dsl.handleSize
            height: dsl.handleSize
            radius: width / 2
            color: dsl.pressed ? Qt.lighter(dsl.fillColor, 1.12) : (dsl.enabled ? dsl.fillColor : ThemeTokens.muted)
            border.width: 1
            border.color: (dsl.hovered || dsl.pressed) ? ThemeTokens.text : ThemeTokens.accentInk
        }
    }

    // Inline reusable rotary dial control with drag, log mapping, fine shift, double-click reset.
    component DialCell: Column {
        id: dc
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
        property color tint: root.accentColor
        signal moved(real v)

        function _normFromVal(v) {
            if (dc.logarithmic && dc.minValue > 0 && dc.maxValue > dc.minValue) {
                var clamped = Math.max(dc.minValue, Math.min(dc.maxValue, v))
                return Math.log(clamped / dc.minValue) / Math.log(dc.maxValue / dc.minValue)
            }
            return (Math.max(dc.minValue, Math.min(dc.maxValue, v)) - dc.minValue) / Math.max(1e-9, dc.maxValue - dc.minValue)
        }

        function _valFromNorm(n) {
            var c = Math.max(0.0, Math.min(1.0, n))
            if (dc.logarithmic && dc.minValue > 0 && dc.maxValue > dc.minValue) {
                return dc.minValue * Math.pow(dc.maxValue / dc.minValue, c)
            }
            return dc.minValue + c * (dc.maxValue - dc.minValue)
        }

        spacing: ThemeTokens.dp(3)
        width: ThemeTokens.dp(56)

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: dc.label
            color: dc.disabled ? ThemeTokens.muted : ThemeTokens.dim
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(8)
            elide: Text.ElideRight
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
        }

        GpuRotaryDial {
            id: dialItem
            width: ThemeTokens.dp(44)
            height: ThemeTokens.dp(44)
            anchors.horizontalCenter: parent.horizontalCenter
            styleName: ThemeTokens.dialStyle
            value: dc.value
            minValue: dc.minValue
            maxValue: dc.maxValue
            defaultValue: dc.defaultValue
            bipolar: dc.bipolar
            accentColor: dc.tint
            ringColor: ThemeTokens.hairStrong
            bodyTop: ThemeTokens.bgElev
            bodyBot: ThemeTokens.card
            textColor: ThemeTokens.text
            disabled: dc.disabled

            function _syncLog() {
                if ("logarithmic" in dialItem) {
                    dialItem.logarithmic = dc.logarithmic
                }
            }
            Component.onCompleted: _syncLog()
            Connections {
                target: dc
                function onLogarithmicChanged() { dialItem._syncLog() }
            }

            MouseArea {
                anchors.fill: parent
                enabled: !dc.disabled
                hoverEnabled: true
                preventStealing: true
                cursorShape: dc.disabled ? Qt.ArrowCursor : Qt.SizeVerCursor
                property real startY: 0
                property real startNorm: 0
                property real lastNorm: 0
                property bool lastShift: false
                onPressed: (mouse) => {
                    if (mouse.modifiers & Qt.AltModifier) {
                        dc.moved(dc.defaultValue)
                        return
                    }
                    startY = mouse.y
                    startNorm = dc._normFromVal(dc.value)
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
                    var sens = fine ? 0.0012 : 0.0055
                    var nextNorm = Math.max(0.0, Math.min(1.0, startNorm + (startY - mouse.y) * sens))
                    lastNorm = nextNorm
                    dc.moved(dc._valFromNorm(nextNorm))
                }
                onDoubleClicked: dc.moved(dc.defaultValue)
                onWheel: (wheel) => {
                    if (wheel.angleDelta.y === 0) return
                    var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                    var step = fine ? 0.005 : 0.025
                    var dir = wheel.angleDelta.y > 0 ? 1 : -1
                    var curNorm = dc._normFromVal(dc.value)
                    var nextNorm = Math.max(0.0, Math.min(1.0, curNorm + dir * step))
                    dc.moved(dc._valFromNorm(nextNorm))
                    wheel.accepted = true
                }
            }
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: dc.value.toFixed(dc.decimals) + (dc.unit.length > 0 ? (" " + dc.unit) : "")
            color: dc.disabled ? ThemeTokens.muted : ThemeTokens.soft
            font.family: ThemeTokens.fontMono
            font.pixelSize: ThemeTokens.dp(8)
        }
    }

    // Header: channel identity and close button.
    Rectangle {
        id: header
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: ThemeTokens.dp(40)
        color: ThemeTokens.card
        radius: ThemeTokens.radiusMd

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: ThemeTokens.radiusMd
            color: ThemeTokens.card
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: ThemeTokens.hair
        }
        Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: ThemeTokens.dp(3)
            color: root.accentColor
        }

        Column {
            anchors.left: parent.left
            anchors.leftMargin: ThemeTokens.dp(12)
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1

            Text {
                text: (_strip && (_strip.name || _strip.label)) ? (_strip.name || _strip.label) : "No Channel Selected"
                color: ThemeTokens.text
                font.family: ThemeTokens.fontUi
                font.pixelSize: ThemeTokens.dp(12)
                font.weight: Font.DemiBold
            }

            Text {
                text: (_kind.toUpperCase() + " " + (_idx + 1)) + (_strip && _strip.sub ? ("  |  " + _strip.sub) : "")
                color: root.accentColor
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(8)
                font.letterSpacing: 0.7
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: ThemeTokens.dp(10)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(6)

            Text {
                text: ThemeTokens.formatDb(_strip && _strip.db !== undefined ? _strip.db : 0.0) + " dB"
                color: ThemeTokens.soft
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(10)
                anchors.verticalCenter: parent.verticalCenter
            }

            ChipButton {
                text: "X"
                compact: true
                onClicked: root.closeRequested()
            }
        }
    }

    // Tab bar (capability-filtered and compact so it never overflows at 340dp width).
    Flow {
        id: tabBar
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: ThemeTokens.dp(8)
        spacing: ThemeTokens.dp(4)

        ChipButton {
            text: "Channel"
            compact: true
            checked: root.activeTab === "channel"
            customColor: root.accentColor
            onClicked: root.activeTab = "channel"
        }

        ChipButton {
            visible: root._kind !== "play"
            text: "EQ"
            compact: true
            checked: root.activeTab === "eq"
            customColor: root.accentColor
            onClicked: root.activeTab = "eq"
        }

        ChipButton {
            visible: root._kind !== "play"
            text: "Dyn"
            compact: true
            checked: root.activeTab === "dyn"
            customColor: root.accentColor
            onClicked: root.activeTab = "dyn"
        }

        ChipButton {
            visible: root._kind === "out" && (!root._store || Boolean(root._store.hasRoomEq))
            text: "Room EQ"
            compact: true
            checked: root.activeTab === "room"
            customColor: root.accentColor
            onClicked: root.activeTab = "room"
        }

        ChipButton {
            visible: Boolean(root._store && root._store.hasFx)
            text: "FX"
            compact: true
            checked: root.activeTab === "fx"
            customColor: root.accentColor
            onClicked: root.activeTab = "fx"
        }
    }

    Rectangle {
        id: tabHair
        anchors.top: tabBar.bottom
        anchors.topMargin: ThemeTokens.dp(6)
        anchors.left: parent.left
        anchors.right: parent.right
        height: 1
        color: ThemeTokens.hair
    }

    // Scrollable tab content body.
    Flickable {
        anchors.top: tabHair.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: ThemeTokens.dp(10)
        clip: true
        contentWidth: width
        contentHeight: Math.max(height, bodyCol.implicitHeight + ThemeTokens.dp(12))
        boundsBehavior: Flickable.StopAtBounds

        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: bodyCol
            width: parent.width
            spacing: ThemeTokens.dp(10)

            // ================= CHANNEL TAB =================
            Column {
                visible: root.activeTab === "channel"
                width: parent.width
                spacing: ThemeTokens.dp(10)

                // Capability-filtered channel mode & hardware flags.
                Rectangle {
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: hwFlagsCol.implicitHeight + ThemeTokens.dp(16)

                    Column {
                        id: hwFlagsCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(7)

                        Text {
                            text: "INPUT / OUTPUT FLAGS"
                            color: ThemeTokens.dim
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(8)
                            font.letterSpacing: 0.9
                        }

                        Flow {
                            width: parent.width
                            spacing: ThemeTokens.dp(5)

                            ChipButton {
                                visible: Boolean(root._strip && root._strip.canStereo)
                                text: "Stereo"
                                led: true
                                pill: true
                                tone: "accent"
                                checked: Boolean(root._strip && root._strip.stereo)
                                onClicked: root._callStore("setStripStereo", [root._key, !(root._strip && root._strip.stereo)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasP48)
                                text: "48V"
                                led: true
                                pill: true
                                tone: "danger"
                                checked: Boolean(root._hw.p48)
                                onClicked: root._callStore("setHwFlag", [root._key, "p48", !Boolean(root._hw.p48)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasHiz)
                                text: "Hi-Z"
                                led: true
                                pill: true
                                tone: "accent"
                                checked: Boolean(root._hw.hiz)
                                onClicked: root._callStore("setHwFlag", [root._key, "hiz", !Boolean(root._hw.hiz)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasAutoset)
                                text: "AutoSet"
                                led: true
                                pill: true
                                tone: "ok"
                                checked: Boolean(root._hw.autoset)
                                onClicked: root._callStore("setHwFlag", [root._key, "autoset", !Boolean(root._hw.autoset)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasPhase)
                                text: "Phase"
                                led: true
                                pill: true
                                tone: "accent"
                                checked: Boolean(root._hw.phase)
                                onClicked: root._callStore("setHwFlag", [root._key, "phase", !Boolean(root._hw.phase)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasMsProc)
                                text: "M/S"
                                led: true
                                pill: true
                                tone: "accent"
                                checked: Boolean(root._hw.msProc)
                                onClicked: root._callStore("setHwFlag", [root._key, "ms_proc", !Boolean(root._hw.msProc)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasMono)
                                text: "Mono"
                                led: true
                                pill: true
                                tone: "solo"
                                checked: Boolean(root._hw.mono)
                                onClicked: root._callStore("setHwFlag", [root._key, "mono", !Boolean(root._hw.mono)])
                            }

                            ChipButton {
                                visible: Boolean(root._hw.hasLoopback)
                                text: "Loopback"
                                led: true
                                pill: true
                                tone: "ok"
                                checked: Boolean(root._hw.loopback)
                                onClicked: root._callStore("setHwFlag", [root._key, "loopback", !Boolean(root._hw.loopback)])
                            }
                        }
                    }
                }

                // Preamp Gain & Reference Level card (real UCX II limits and options).
                Rectangle {
                    visible: Boolean(root._hw.hasGain || (root._hw.hasLevel && root._hw.levelItems && root._hw.levelItems.length > 0))
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: preampCol.implicitHeight + ThemeTokens.dp(16)

                    Column {
                        id: preampCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(9)

                        Text {
                            text: "PREAMP GAIN & REFERENCE LEVEL"
                            color: ThemeTokens.dim
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(8)
                            font.letterSpacing: 0.9
                        }

                        Column {
                            visible: Boolean(root._hw.hasGain)
                            width: parent.width
                            spacing: ThemeTokens.dp(4)

                            Row {
                                width: parent.width
                                Text {
                                    text: "Gain"
                                    color: ThemeTokens.soft
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(11)
                                    font.weight: Font.Medium
                                    width: parent.width * 0.55
                                }
                                Text {
                                    text: "+" + Number(root._hw.gain !== undefined ? root._hw.gain : 0).toFixed(1) + " dB"
                                    color: root.accentColor
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(11)
                                    font.weight: Font.DemiBold
                                    width: parent.width * 0.45
                                    horizontalAlignment: Text.AlignRight
                                }
                            }

                            DarkSlider {
                                id: gainSlider
                                width: parent.width
                                height: ThemeTokens.dp(24)
                                from: 0.0
                                to: Number(root._hw.gainMax !== undefined && root._hw.gainMax > 0 ? root._hw.gainMax : 12.0)
                                stepSize: 0.5
                                value: Number(root._hw.gain !== undefined ? root._hw.gain : 0.0)
                                onMoved: root._callStore("setHwGain", [root._key, value])
                                onPressedChanged: {
                                    if (!pressed) {
                                        gainSlider.value = Number(root._hw.gain !== undefined ? root._hw.gain : 0.0)
                                    }
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    acceptedButtons: Qt.NoButton
                                    onWheel: (wheel) => {
                                        if (wheel.angleDelta.y === 0) return
                                        var dir = wheel.angleDelta.y > 0 ? 1 : -1
                                        var step = (wheel.modifiers & Qt.ShiftModifier) ? 0.5 : 1.0
                                        var next = Math.max(gainSlider.from, Math.min(gainSlider.to, gainSlider.value + dir * step))
                                        root._callStore("setHwGain", [root._key, next])
                                        wheel.accepted = true
                                    }
                                }
                            }

                            Row {
                                width: parent.width
                                Text {
                                    text: "0.0 dB"
                                    color: ThemeTokens.muted
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    width: parent.width * 0.5
                                }
                                Text {
                                    text: "+" + Number(gainSlider.to).toFixed(0) + " dB max"
                                    color: ThemeTokens.muted
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    width: parent.width * 0.5
                                    horizontalAlignment: Text.AlignRight
                                }
                            }
                        }

                        Column {
                            visible: Boolean(root._hw.hasLevel && root._hw.levelItems && root._hw.levelItems.length > 0)
                            width: parent.width
                            spacing: ThemeTokens.dp(5)

                            Text {
                                text: "Reference Level"
                                color: ThemeTokens.soft
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(11)
                                font.weight: Font.Medium
                            }

                            Flow {
                                width: parent.width
                                spacing: ThemeTokens.dp(5)

                                Repeater {
                                    model: (root._hw.levelItems) ? root._hw.levelItems : []
                                    delegate: ChipButton {
                                        required property int index
                                        required property string modelData
                                        text: modelData
                                        pill: true
                                        customColor: root.accentColor
                                        checked: Number(root._hw.level || 0) === index
                                        onClicked: root._callStore("setHwCombo", [root._key, "level", index])
                                    }
                                }
                            }
                        }
                    }
                }

                // Pan / Balance, FX Send & Crossfeed card.
                Rectangle {
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: chDialCol.implicitHeight + ThemeTokens.dp(16)

                    Column {
                        id: chDialCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(8)

                        Text {
                            text: "PAN, FX SEND & MONITOR"
                            color: ThemeTokens.dim
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(8)
                            font.letterSpacing: 0.9
                        }

                        Flow {
                            width: parent.width
                            spacing: ThemeTokens.dp(10)

                            DialCell {
                                visible: root._kind !== "out"
                                label: "Pan"
                                value: Number(root._strip && root._strip.pan !== undefined ? root._strip.pan : 0)
                                minValue: -1
                                maxValue: 1
                                defaultValue: 0
                                bipolar: true
                                decimals: 2
                                onMoved: (v) => root._callStore("setStripPan", [root._key, v])
                            }

                            DialCell {
                                visible: Boolean(root._hw.hasBalance)
                                label: "Balance"
                                value: Number(root._hw.balance !== undefined ? root._hw.balance : 0)
                                minValue: -100
                                maxValue: 100
                                defaultValue: 0
                                bipolar: true
                                decimals: 0
                                onMoved: (v) => root._callStore("setHwBalance", [root._key, Math.round(v)])
                            }

                            DialCell {
                                visible: Boolean(root._store && root._store.hasFx)
                                label: root._kind === "out" ? "FX Return" : "FX Send"
                                value: Math.min(0, Number(root._strip && root._strip.fxSendDb !== undefined ? root._strip.fxSendDb : -65))
                                minValue: -65
                                maxValue: 0
                                defaultValue: -65
                                unit: "dB"
                                decimals: 1
                                onMoved: (v) => root._callStore("setFxSend", [root._key, Math.min(0, v)])
                            }
                        }

                        Column {
                            visible: Boolean(root._hw.hasCrossfeed && root._hw.crossfeedItems && root._hw.crossfeedItems.length > 0)
                            width: parent.width
                            spacing: ThemeTokens.dp(4)

                            Text {
                                text: "Crossfeed"
                                color: ThemeTokens.soft
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(11)
                                font.weight: Font.Medium
                            }

                            Flow {
                                width: parent.width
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
            }

            // ================= EQ TAB =================
            Column {
                visible: root.activeTab === "eq"
                width: parent.width
                spacing: ThemeTokens.dp(10)

                Flow {
                    width: parent.width
                    spacing: ThemeTokens.dp(6)

                    ChipButton {
                        text: "EQ On"
                        led: true
                        tone: "ok"
                        checked: Boolean(root._fxVal("eq", false))
                        onClicked: root._callStore("setEqParam", [root._key, "eq", !checked])
                    }

                    ChipButton {
                        text: "Low Cut"
                        led: true
                        tone: "accent"
                        checked: Boolean(root._fxVal("lc", false))
                        onClicked: root._callStore("setEqParam", [root._key, "lc", !checked])
                    }

                    DarkComboBox {
                        width: ThemeTokens.dp(92)
                        model: root.eqSlopes
                        currentIndex: Math.max(0, Math.min(3, Number(root._fxVal("lc_slope", 1))))
                        onActivated: (idx) => root._callStore("setEqParam", [root._key, "lc_slope", idx])
                    }

                    ChipButton {
                        text: "Reset"
                        compact: true
                        onClicked: root._callStore("resetEq", [root._key])
                    }
                }

                Rectangle {
                    width: parent.width
                    height: ThemeTokens.dp(136)
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm

                    GpuCurveGraph {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(4)
                        graphKind: "eq"
                        params: root._fx
                        accentColor: root.accentColor
                        gridColor: ThemeTokens.hair
                        textColor: ThemeTokens.dim
                        bgColor: ThemeTokens.well
                        sampleRate: (root._store && root._store.sampleRate) ? root._store.sampleRate : 48000
                        liveLevelDb: root._livePeakDb
                    }
                }

                Rectangle {
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: lcRow.implicitHeight + ThemeTokens.dp(12)

                    Row {
                        id: lcRow
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(6)
                        spacing: ThemeTokens.dp(10)

                        DialCell {
                            label: "LC Freq"
                            value: Number(root._fxVal("lc_freq", 100))
                            minValue: 20
                            maxValue: 500
                            defaultValue: 100
                            logarithmic: true
                            unit: "Hz"
                            decimals: 0
                            onMoved: (v) => root._callStore("setEqParam", [root._key, "lc_freq", Math.round(v)])
                        }

                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: ThemeTokens.dp(3)
                            Text {
                                text: "LOW CUT FILTER"
                                color: ThemeTokens.dim
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(8)
                                font.letterSpacing: 0.7
                            }
                            Text {
                                text: Math.round(Number(root._fxVal("lc_freq", 100))) + " Hz  |  " + root.eqSlopes[Math.max(0, Math.min(3, Number(root._fxVal("lc_slope", 1))))]
                                color: ThemeTokens.soft
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(10)
                            }
                        }
                    }
                }

                Repeater {
                    model: [
                        { band: 1, title: "BAND 1  LOW", fDef: 100, hasType: true },
                        { band: 2, title: "BAND 2  MID", fDef: 1000, hasType: false },
                        { band: 3, title: "BAND 3  HIGH", fDef: 10000, hasType: true }
                    ]
                    delegate: Rectangle {
                        required property var modelData
                        width: bodyCol.width
                        color: ThemeTokens.card
                        border.width: 1
                        border.color: ThemeTokens.hair
                        radius: ThemeTokens.radiusSm
                        implicitHeight: eqBandCol.implicitHeight + ThemeTokens.dp(14)

                        Column {
                            id: eqBandCol
                            anchors.fill: parent
                            anchors.margins: ThemeTokens.dp(7)
                            spacing: ThemeTokens.dp(6)

                            Flow {
                                width: parent.width
                                spacing: ThemeTokens.dp(4)

                                Text {
                                    text: modelData.title
                                    color: root.accentColor
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    font.letterSpacing: 0.8
                                    height: ThemeTokens.dp(20)
                                    verticalAlignment: Text.AlignVCenter
                                }

                                Repeater {
                                    model: modelData.hasType ? (modelData.band === 1 ? root.band1Types : root.band3Types) : []
                                    delegate: ChipButton {
                                        required property int index
                                        required property string modelData
                                        readonly property int bandIdx: eqBandCol.parent.modelData.band
                                        text: modelData
                                        compact: true
                                        pill: true
                                        customColor: root.accentColor
                                        checked: Number(root._fxVal("eq_t" + bandIdx, 0)) === index
                                        onClicked: root._callStore("setEqBand", [root._key, bandIdx - 1, "type", index])
                                    }
                                }
                            }

                            Row {
                                spacing: ThemeTokens.dp(8)

                                DialCell {
                                    label: "Gain"
                                    value: Number(root._fxVal("eq_g" + modelData.band, 0))
                                    minValue: -20
                                    maxValue: 20
                                    defaultValue: 0
                                    bipolar: true
                                    unit: "dB"
                                    onMoved: (v) => root._callStore("setEqBand", [root._key, modelData.band - 1, "gain", v])
                                }
                                DialCell {
                                    label: "Freq"
                                    value: Number(root._fxVal("eq_f" + modelData.band, modelData.fDef))
                                    minValue: 20
                                    maxValue: 20000
                                    defaultValue: modelData.fDef
                                    logarithmic: true
                                    unit: "Hz"
                                    decimals: 0
                                    onMoved: (v) => root._callStore("setEqBand", [root._key, modelData.band - 1, "freq", Math.round(v)])
                                }
                                DialCell {
                                    label: "Q"
                                    value: Number(root._fxVal("eq_q" + modelData.band, 1.0))
                                    minValue: 0.4
                                    maxValue: 9.9
                                    defaultValue: 1.0
                                    decimals: 2
                                    onMoved: (v) => root._callStore("setEqBand", [root._key, modelData.band - 1, "q", v])
                                }
                            }
                        }
                    }
                }
            }

            // ================= DYNAMICS TAB =================
            Column {
                visible: root.activeTab === "dyn"
                width: parent.width
                spacing: ThemeTokens.dp(10)

                Row {
                    spacing: ThemeTokens.dp(6)

                    ChipButton {
                        text: "Dynamics"
                        led: true
                        tone: "ok"
                        checked: Boolean(root._fxVal("dyn", false))
                        onClicked: root._callStore("setDynParam", [root._key, "dyn", !checked])
                    }

                    ChipButton {
                        text: "Auto Level"
                        led: true
                        tone: "accent"
                        checked: Boolean(root._fxVal("al", false))
                        onClicked: root._callStore("setDynParam", [root._key, "al", !checked])
                    }

                    ChipButton {
                        text: "Reset"
                        compact: true
                        onClicked: root._callStore("resetDyn", [root._key])
                    }
                }

                Rectangle {
                    width: parent.width
                    height: ThemeTokens.dp(140)
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm

                    GpuCurveGraph {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(4)
                        graphKind: "dynamics"
                        params: root._fx
                        accentColor: root.accentColor
                        gridColor: ThemeTokens.hair
                        textColor: ThemeTokens.dim
                        bgColor: ThemeTokens.well
                        sampleRate: (root._store && root._store.sampleRate) ? root._store.sampleRate : 48000
                        liveLevelDb: root._livePeakDb
                    }
                }

                Rectangle {
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: dynGrid.implicitHeight + ThemeTokens.dp(16)

                    Flow {
                        id: dynGrid
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(8)

                        DialCell { label: "Gain"; value: Number(root._fxVal("dyn_gain", 0)); minValue: -30; maxValue: 30; defaultValue: 0; bipolar: true; unit: "dB"; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_gain", v]) }
                        DialCell { label: "Attack"; value: Number(root._fxVal("dyn_attack", 10)); minValue: 0; maxValue: 200; defaultValue: 10; unit: "ms"; decimals: 0; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_attack", v]) }
                        DialCell { label: "Release"; value: Number(root._fxVal("dyn_release", 100)); minValue: 100; maxValue: 999; defaultValue: 100; unit: "ms"; decimals: 0; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_release", v]) }
                        DialCell { label: "Comp Thr"; value: Number(root._fxVal("dyn_cthr", -20)); minValue: -60; maxValue: 0; defaultValue: -20; unit: "dB"; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_cthr", v]) }
                        DialCell { label: "C Ratio"; value: Number(root._fxVal("dyn_cratio", 2)); minValue: 1; maxValue: 10; defaultValue: 2; unit: ":1"; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_cratio", v]) }
                        DialCell { label: "Exp Thr"; value: Number(root._fxVal("dyn_ethr", -60)); minValue: -99.9; maxValue: -20; defaultValue: -60; unit: "dB"; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_ethr", v]) }
                        DialCell { label: "E Ratio"; value: Number(root._fxVal("dyn_eratio", 1)); minValue: 1; maxValue: 10; defaultValue: 1; unit: ":1"; onMoved: (v) => root._callStore("setDynParam", [root._key, "dyn_eratio", v]) }
                        DialCell { label: "AL Max"; value: Number(root._fxVal("al_maxgain", 6)); minValue: 0; maxValue: 18; defaultValue: 6; unit: "dB"; onMoved: (v) => root._callStore("setDynParam", [root._key, "al_maxgain", v]) }
                        DialCell { label: "Headroom"; value: Number(root._fxVal("al_headroom", 6)); minValue: 3; maxValue: 12; defaultValue: 6; unit: "dB"; onMoved: (v) => root._callStore("setDynParam", [root._key, "al_headroom", v]) }
                        DialCell { label: "Rise"; value: Number(root._fxVal("al_rise", 3)); minValue: 0.1; maxValue: 9.9; defaultValue: 3; unit: "s"; onMoved: (v) => root._callStore("setDynParam", [root._key, "al_rise", v]) }
                    }
                }
            }

            // ================= ROOM EQ TAB =================
            Column {
                visible: root.activeTab === "room"
                width: parent.width
                spacing: ThemeTokens.dp(10)

                Flow {
                    width: parent.width
                    spacing: ThemeTokens.dp(8)

                    ChipButton {
                        text: "Room EQ On"
                        led: true
                        tone: "ok"
                        checked: Boolean(root._fxVal("on", false))
                        onClicked: root._callStore("setRoomEqParam", [root._key, "on", !checked])
                    }

                    ChipButton {
                        text: "Reset"
                        compact: true
                        onClicked: root._callStore("resetRoomEq", [root._key])
                    }

                    DialCell {
                        label: "Delay"
                        value: Number(root._fxVal("delay", 0))
                        minValue: 0
                        maxValue: 42.5
                        defaultValue: 0
                        unit: "ms"
                        decimals: 2
                        onMoved: (v) => root._callStore("setRoomEqParam", [root._key, "delay", v])
                    }

                    DialCell {
                        label: "Vol Cal"
                        value: Number(root._fxVal("volcal", 0))
                        minValue: -24
                        maxValue: 3
                        defaultValue: 0
                        unit: "dB"
                        decimals: 1
                        onMoved: (v) => root._callStore("setRoomEqParam", [root._key, "volcal", v])
                    }
                }

                Rectangle {
                    width: parent.width
                    height: ThemeTokens.dp(135)
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm

                    GpuCurveGraph {
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(4)
                        graphKind: "room_eq"
                        params: root._fx
                        accentColor: root.accentColor
                        gridColor: ThemeTokens.hair
                        textColor: ThemeTokens.dim
                        bgColor: ThemeTokens.well
                        sampleRate: (root._store && root._store.sampleRate) ? root._store.sampleRate : 48000
                        liveLevelDb: root._livePeakDb
                    }
                }

                // 9-band compact Room EQ grid.
                Grid {
                    width: parent.width
                    columns: 3
                    columnSpacing: ThemeTokens.dp(6)
                    rowSpacing: ThemeTokens.dp(6)

                    Repeater {
                        model: 9
                        delegate: Rectangle {
                            id: roomBandCard
                            required property int index
                            readonly property int bandNum: index + 1
                            readonly property int fDef: root.roomDefaultFreqs[index]
                            readonly property bool isSelected: root.selectedRoomBand === index
                            width: Math.floor((bodyCol.width - ThemeTokens.dp(12)) / 3)
                            height: ThemeTokens.dp(66)
                            color: isSelected ? ThemeTokens.bgElev : ThemeTokens.card
                            border.width: 1
                            border.color: isSelected ? root.accentColor : ThemeTokens.hair
                            radius: ThemeTokens.radiusSm

                            MouseArea {
                                anchors.fill: parent
                                onClicked: root.selectedRoomBand = roomBandCard.index
                            }

                            Column {
                                anchors.fill: parent
                                anchors.margins: ThemeTokens.dp(5)
                                spacing: ThemeTokens.dp(2)

                                Text {
                                    text: "B" + roomBandCard.bandNum + " " + (roomBandCard.fDef >= 1000 ? (roomBandCard.fDef / 1000) + "k" : roomBandCard.fDef)
                                    color: root.accentColor
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    font.weight: Font.DemiBold
                                }

                                Row {
                                    spacing: ThemeTokens.dp(4)
                                    width: parent.width
                                    Text {
                                        text: "G:"
                                        color: ThemeTokens.muted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(8)
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    DarkSlider {
                                        width: parent.width - ThemeTokens.dp(18)
                                        height: ThemeTokens.dp(16)
                                        handleSize: ThemeTokens.dp(10)
                                        from: -20
                                        to: 20
                                        value: Number(root._fxVal("g" + roomBandCard.bandNum, 0))
                                        onMoved: {
                                            root.selectedRoomBand = roomBandCard.index
                                            root._callStore("setRoomEqBand", [root._key, roomBandCard.bandNum - 1, "gain", value])
                                        }
                                        onPressedChanged: {
                                            if (!pressed) {
                                                value = Number(root._fxVal("g" + roomBandCard.bandNum, 0))
                                            }
                                        }
                                    }
                                }

                                Text {
                                    text: Number(root._fxVal("g" + roomBandCard.bandNum, 0)).toFixed(1) + " dB"
                                    color: ThemeTokens.soft
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                }
                            }
                        }
                    }
                }

                // Selected Room EQ band detail editor (Freq, Q, and Type on B1 / B8 / B9).
                Rectangle {
                    readonly property int selBand: root.selectedRoomBand + 1
                    readonly property int selFDef: root.roomDefaultFreqs[Math.max(0, Math.min(8, root.selectedRoomBand))]
                    readonly property bool selHasType: selBand === 1 || selBand === 8 || selBand === 9
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: roomSelCol.implicitHeight + ThemeTokens.dp(14)

                    Column {
                        id: roomSelCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(7)
                        spacing: ThemeTokens.dp(6)

                        Flow {
                            width: parent.width
                            spacing: ThemeTokens.dp(4)

                            Text {
                                text: "BAND " + (root.selectedRoomBand + 1) + " DETAIL"
                                color: root.accentColor
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(8)
                                font.letterSpacing: 0.8
                                height: ThemeTokens.dp(20)
                                verticalAlignment: Text.AlignVCenter
                            }

                            Repeater {
                                model: (roomSelCol.parent.selHasType)
                                    ? ((roomSelCol.parent.selBand === 1) ? root.band1Types : root.band3Types)
                                    : []
                                delegate: ChipButton {
                                    required property int index
                                    required property string modelData
                                    text: modelData
                                    compact: true
                                    pill: true
                                    customColor: root.accentColor
                                    checked: Number(root._fxVal("t" + roomSelCol.parent.selBand, 0)) === index
                                    onClicked: root._callStore("setRoomEqBand", [root._key, root.selectedRoomBand, "type", index])
                                }
                            }
                        }

                        Row {
                            spacing: ThemeTokens.dp(8)

                            DialCell {
                                label: "Gain"
                                value: Number(root._fxVal("g" + roomSelCol.parent.selBand, 0))
                                minValue: -20
                                maxValue: 20
                                defaultValue: 0
                                bipolar: true
                                unit: "dB"
                                onMoved: (v) => root._callStore("setRoomEqBand", [root._key, root.selectedRoomBand, "gain", v])
                            }

                            DialCell {
                                label: "Freq"
                                value: Number(root._fxVal("f" + roomSelCol.parent.selBand, roomSelCol.parent.selFDef))
                                minValue: 20
                                maxValue: 20000
                                defaultValue: roomSelCol.parent.selFDef
                                logarithmic: true
                                unit: "Hz"
                                decimals: 0
                                onMoved: (v) => root._callStore("setRoomEqBand", [root._key, root.selectedRoomBand, "freq", Math.round(v)])
                            }

                            DialCell {
                                label: "Q"
                                value: Number(root._fxVal("q" + roomSelCol.parent.selBand, 1.0))
                                minValue: 0.4
                                maxValue: 9.9
                                defaultValue: 1.0
                                decimals: 2
                                onMoved: (v) => root._callStore("setRoomEqBand", [root._key, root.selectedRoomBand, "q", v])
                            }
                        }
                    }
                }
            }

            // ================= REVERB / ECHO TAB =================
            Column {
                visible: root.activeTab === "fx"
                width: parent.width
                spacing: ThemeTokens.dp(10)

                // Reverb Unit Card.
                Rectangle {
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: revCol.implicitHeight + ThemeTokens.dp(16)

                    Column {
                        id: revCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(8)

                        Row {
                            spacing: ThemeTokens.dp(8)
                            ChipButton {
                                text: "Reverb"
                                led: true
                                tone: "ok"
                                checked: Boolean(root._fxUnitVal("reverb", "on", false))
                                onClicked: root._callStore("setFxUnit", ["reverb", "on", !checked])
                            }
                            DarkComboBox {
                                width: ThemeTokens.dp(136)
                                model: root.reverbTypes
                                currentIndex: Math.max(0, Math.min(root.reverbTypes.length - 1, Number(root._fxUnitVal("reverb", "type", 1))))
                                onActivated: (idx) => root._callStore("setFxUnit", ["reverb", "type", idx])
                            }
                        }

                        Flow {
                            width: parent.width
                            spacing: ThemeTokens.dp(8)

                            DialCell { label: "PreDelay"; value: Number(root._fxUnitVal("reverb", "predelay", 0)); minValue: 0; maxValue: 999; defaultValue: 0; unit: "ms"; decimals: 0; onMoved: (v) => root._callStore("setFxUnit", ["reverb", "predelay", Math.round(v)]) }
                            DialCell { label: "LowCut"; value: Number(root._fxUnitVal("reverb", "lowcut", 100)); minValue: 20; maxValue: 500; defaultValue: 100; logarithmic: true; unit: "Hz"; decimals: 0; onMoved: (v) => root._callStore("setFxUnit", ["reverb", "lowcut", Math.round(v)]) }
                            DialCell { label: "HighCut"; value: Number(root._fxUnitVal("reverb", "highcut", 15000)); minValue: 2000; maxValue: 20000; defaultValue: 15000; logarithmic: true; unit: "Hz"; decimals: 0; onMoved: (v) => root._callStore("setFxUnit", ["reverb", "highcut", Math.round(v)]) }
                            DialCell { label: "Scale"; value: Number(root._fxUnitVal("reverb", "roomscale", 1.0)); minValue: 0.5; maxValue: 3.0; defaultValue: 1.0; decimals: 2; disabled: !root._reverbUses("roomscale"); onMoved: (v) => root._callStore("setFxUnit", ["reverb", "roomscale", v]) }
                            DialCell { label: "Attack"; value: Number(root._fxUnitVal("reverb", "attack", 5)); minValue: 5; maxValue: 400; defaultValue: 5; unit: "ms"; decimals: 0; disabled: !root._reverbUses("attack"); onMoved: (v) => root._callStore("setFxUnit", ["reverb", "attack", Math.round(v)]) }
                            DialCell { label: "Hold"; value: Number(root._fxUnitVal("reverb", "hold", 100)); minValue: 5; maxValue: 400; defaultValue: 100; unit: "ms"; decimals: 0; disabled: !root._reverbUses("hold"); onMoved: (v) => root._callStore("setFxUnit", ["reverb", "hold", Math.round(v)]) }
                            DialCell { label: "Release"; value: Number(root._fxUnitVal("reverb", "release", 300)); minValue: 5; maxValue: 500; defaultValue: 300; unit: "ms"; decimals: 0; disabled: !root._reverbUses("release"); onMoved: (v) => root._callStore("setFxUnit", ["reverb", "release", Math.round(v)]) }
                            DialCell { label: "Time"; value: Number(root._fxUnitVal("reverb", "time", 1.5)); minValue: 0.1; maxValue: 4.9; defaultValue: 1.5; unit: "s"; decimals: 1; disabled: !root._reverbUses("time"); onMoved: (v) => root._callStore("setFxUnit", ["reverb", "time", v]) }
                            DialCell { label: "Damp"; value: Number(root._fxUnitVal("reverb", "damp", 15000)); minValue: 2000; maxValue: 20000; defaultValue: 15000; logarithmic: true; unit: "Hz"; decimals: 0; disabled: !root._reverbUses("damp"); onMoved: (v) => root._callStore("setFxUnit", ["reverb", "damp", Math.round(v)]) }
                            DialCell { label: "Smooth"; value: Number(root._fxUnitVal("reverb", "smooth", 50)); minValue: 0; maxValue: 100; defaultValue: 50; unit: "%"; decimals: 0; onMoved: (v) => root._callStore("setFxUnit", ["reverb", "smooth", Math.round(v)]) }
                            DialCell { label: "Width"; value: Number(root._fxUnitVal("reverb", "width", 1.0)); minValue: 0; maxValue: 1; defaultValue: 1; decimals: 2; onMoved: (v) => root._callStore("setFxUnit", ["reverb", "width", v]) }
                            DialCell { label: "Volume"; value: Number(root._fxUnitVal("reverb", "volume", -6)); minValue: -65; maxValue: (root._store && root._store.isUcx2 === false) ? 0 : 6; defaultValue: -6; unit: "dB"; onMoved: (v) => root._callStore("setFxUnit", ["reverb", "volume", v]) }
                        }
                    }
                }

                // Echo Unit Card.
                Rectangle {
                    width: parent.width
                    color: ThemeTokens.card
                    border.width: 1
                    border.color: ThemeTokens.hair
                    radius: ThemeTokens.radiusSm
                    implicitHeight: echCol.implicitHeight + ThemeTokens.dp(16)

                    Column {
                        id: echCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(8)

                        Row {
                            spacing: ThemeTokens.dp(8)
                            ChipButton {
                                text: "Echo"
                                led: true
                                tone: "ok"
                                checked: Boolean(root._fxUnitVal("echo", "on", false))
                                onClicked: root._callStore("setFxUnit", ["echo", "on", !checked])
                            }
                            DarkComboBox {
                                width: ThemeTokens.dp(120)
                                model: root.echoTypes
                                currentIndex: Math.max(0, Math.min(root.echoTypes.length - 1, Number(root._fxUnitVal("echo", "type", 0))))
                                onActivated: (idx) => root._callStore("setFxUnit", ["echo", "type", idx])
                            }
                            DarkComboBox {
                                width: ThemeTokens.dp(84)
                                model: root.echoHighcuts
                                currentIndex: Math.max(0, Math.min(root.echoHighcuts.length - 1, Number(root._fxUnitVal("echo", "highcut", 0))))
                                onActivated: (idx) => root._callStore("setFxUnit", ["echo", "highcut", idx])
                            }
                        }

                        Flow {
                            width: parent.width
                            spacing: ThemeTokens.dp(8)

                            DialCell { label: "Delay"; value: Number(root._fxUnitVal("echo", "delay", 0.3)); minValue: 0; maxValue: 2.0; defaultValue: 0.3; unit: "s"; decimals: 2; onMoved: (v) => root._callStore("setFxUnit", ["echo", "delay", v]) }
                            DialCell { label: "Feedback"; value: Number(root._fxUnitVal("echo", "feedback", 30)); minValue: 0; maxValue: 100; defaultValue: 30; unit: "%"; decimals: 0; onMoved: (v) => root._callStore("setFxUnit", ["echo", "feedback", v]) }
                            DialCell { label: "Width"; value: Number(root._fxUnitVal("echo", "width", 1.0)); minValue: 0; maxValue: 1; defaultValue: 1; decimals: 2; onMoved: (v) => root._callStore("setFxUnit", ["echo", "width", v]) }
                            DialCell { label: "Volume"; value: Number(root._fxUnitVal("echo", "volume", -6)); minValue: -65; maxValue: (root._store && root._store.isUcx2 === false) ? 0 : 6; defaultValue: -6; unit: "dB"; onMoved: (v) => root._callStore("setFxUnit", ["echo", "volume", v]) }
                        }
                    }
                }
            }
        }
    }
}
