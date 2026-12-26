import QtQuick
import "../style"

Item {
    id: root

    property string orientation: "vertical" // "vertical" | "horizontal"
    property real db: 0.0                   // -120 = -inf
    property real minDb: -80.0
    property real maxDb: 6.0
    property real defaultDb: 0.0
    property bool handleResetExternally: false
    property string capStyle: ThemeTokens.faderStyle
    property color accentColor: ThemeTokens.accent
    property bool showRuler: true
    property bool mutedEff: false
    property bool enabledState: true

    signal dbMoved(real newDb)
    signal resetRequested()

    readonly property bool isVert: orientation !== "horizontal"
    readonly property real negInfDb: -120.0

    // Exact piecewise RME taper from openface_mixer/model.py (0 dB at 0.80).
    readonly property var _taper: [
        [0.001, -80.0],
        [0.05, -60.0],
        [0.12, -45.0],
        [0.25, -30.0],
        [0.40, -20.0],
        [0.60, -10.0],
        [0.80, 0.0],
        [1.0, 6.0]
    ]

    function dbToNorm(val) {
        if (val === undefined || val === null || isNaN(val) || !isFinite(val) || val < minDb)
            return 0.0
        var v = Math.min(maxDb, val)
        if (v <= _taper[0][1])
            return 0.0
        for (var i = 0; i < _taper.length - 1; ++i) {
            var p0 = _taper[i][0]
            var d0 = _taper[i][1]
            var p1 = _taper[i + 1][0]
            var d1 = _taper[i + 1][1]
            if (v <= d1)
                return p0 + (v - d0) / (d1 - d0) * (p1 - p0)
        }
        return 1.0
    }

    function normToDb(pos) {
        var p = Math.max(0.0, Math.min(1.0, pos))
        if (p < _taper[0][0])
            return negInfDb
        for (var i = 0; i < _taper.length - 1; ++i) {
            var p0 = _taper[i][0]
            var d0 = _taper[i][1]
            var p1 = _taper[i + 1][0]
            var d1 = _taper[i + 1][1]
            if (p <= p1) {
                var raw = d0 + (p - p0) / (p1 - p0) * (d1 - d0)
                if (raw < minDb)
                    return negInfDb
                return Math.min(maxDb, raw)
            }
        }
        return maxDb
    }

    property bool _dragging: false
    property real _dragNorm: 0.0
    property real _grabOffset: 0.0
    property real _dragStartCoord: 0
    property real _dragStartNorm: 0
    property bool _fineActive: false

    readonly property real norm: _dragging ? _dragNorm : dbToNorm(db)
    readonly property real unityNorm: dbToNorm(0.0)
    readonly property var tickMarks: [6, 0, -6, -12, -20, -30, -45, -60]

    readonly property var capSpec: {
        switch (capStyle) {
        case "gold":
            return {
                top: "#f3d896", mid1: "#c89f4e", mid2: "#9a752e", mid3: "#dfb96a", bot: "#8f6b28",
                border: "#fff3cf", slot: "#17140d", glow: false, vW: 22, vH: 16, hW: 12, hH: 20
            }
        case "aluminum":
            return {
                top: "#dce5ef", mid1: "#aebbc9", mid2: "#7c8a9a", mid3: "#9cb0c2", bot: "#b7c4d2",
                border: "#0d1218", slot: "#141a22", glow: false, vW: 28, vH: 18, hW: 12, hH: 22
            }
        case "copper":
            return {
                top: "#594236", mid1: "#3f2d24", mid2: "#271b16", mid3: "#423027", bot: "#2f211b",
                border: "#b38364", slot: "#f1bc96", glow: true, vW: 26, vH: 28, hW: 14, hH: 22
            }
        case "copper_out":
            return {
                top: "#c98c66", mid1: "#9c6240", mid2: "#704229", mid3: "#ad704c", bot: "#7d4b2f",
                border: "#fad3b8", slot: "#17110e", glow: false, vW: 26, vH: 28, hW: 14, hH: 22
            }
        case "cacao":
            return {
                top: "#40372c", mid1: "#2e271f", mid2: "#191510", mid3: "#2d261e", bot: "#3d3429",
                border: "#7a6e5b", slot: "#f0ce8e", glow: true, vW: 26, vH: 34, hW: 16, hH: 22
            }
        case "ghost":
            return {
                top: "#f0ebe0", mid1: "#ded7c8", mid2: "#c8c0ae", mid3: "#d4ccb9", bot: "#bfb7a5",
                border: "#d9d2c4", slot: "#141617", glow: false, vW: 22, vH: 13, hW: 10, hH: 19
            }
        case "focus":
            return {
                top: "#434b5a", mid1: "#2c323d", mid2: "#222730", mid3: "#2a303a", bot: "#1c2028",
                border: "#5c6475", slot: root.accentColor, glow: true, vW: 22, vH: 14, hW: 10, hH: 20
            }
        case "blade":
            return {
                top: "#f3ede0", mid1: "#cfc8b6", mid2: "#9c9584", mid3: "#b9b19f", bot: "#948d7d",
                border: "#090b0d", slot: "#17181a", glow: false, vW: 22, vH: 14, hW: 11, hH: 20
            }
        default: // "obsidian"
            return {
                top: "#4b5260", mid1: "#2a303a", mid2: "#1d2129", mid3: "#343b47", bot: "#20242d",
                border: "#687080", slot: "#eceae2", glow: false, vW: 22, vH: 15, hW: 11, hH: 20
            }
        }
    }

    implicitWidth: isVert ? (showRuler ? ThemeTokens.dp(46) : ThemeTokens.dp(32)) : ThemeTokens.dp(150)
    implicitHeight: isVert ? ThemeTokens.dp(160) : ThemeTokens.dp(24)
    activeFocusOnTab: enabledState

    function _emitFromNorm(n) {
        var clamped = Math.max(0.0, Math.min(1.0, n))
        var nextDb = normToDb(clamped)
        if (Math.abs(nextDb) < 0.08)
            nextDb = 0.0
        root.dbMoved(nextDb)
    }

    function _triggerReset() {
        root._dragging = false
        if (root.handleResetExternally) {
            root.resetRequested()
        } else {
            root.dbMoved(root.defaultDb)
            root.resetRequested()
        }
    }

    function _stepDb(delta) {
        if (!root.enabledState)
            return
        if (delta < 0 && root.db <= root.minDb) {
            root.dbMoved(root.negInfDb)
            return
        }
        var cur = root.db <= root.minDb ? root.minDb : root.db
        var next = Math.max(root.minDb - 1, Math.min(root.maxDb, cur + delta))
        if (next < root.minDb)
            next = root.negInfDb
        root.dbMoved(next)
    }

    Keys.onUpPressed: (ev) => _stepDb((ev.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 0.1 : 1.0)
    Keys.onDownPressed: (ev) => _stepDb((ev.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? -0.1 : -1.0)
    Keys.onRightPressed: (ev) => { if (!isVert) _stepDb((ev.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 0.1 : 1.0) }
    Keys.onLeftPressed: (ev) => { if (!isVert) _stepDb((ev.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? -0.1 : -1.0) }
    Keys.onPressed: (ev) => {
        if (!root.enabledState)
            return
        if (ev.key === Qt.Key_PageUp) {
            _stepDb(3.0)
            ev.accepted = true
        } else if (ev.key === Qt.Key_PageDown) {
            _stepDb(-3.0)
            ev.accepted = true
        } else if (ev.key === Qt.Key_Home) {
            root._triggerReset()
            ev.accepted = true
        } else if (ev.key === Qt.Key_End) {
            root.dbMoved(root.negInfDb)
            ev.accepted = true
        }
    }

    // Optional dB ruler ticks (vertical mode).
    Item {
        id: ruler
        visible: root.isVert && root.showRuler
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        width: ThemeTokens.dp(18)

        Repeater {
            model: root.tickMarks
            delegate: Item {
                required property int modelData
                readonly property real tNorm: root.dbToNorm(modelData)
                readonly property real usableH: Math.max(1, root.height - cap.height)
                y: cap.height * 0.5 + (1.0 - tNorm) * usableH
                width: ruler.width
                height: 1

                Text {
                    anchors.right: tickLine.left
                    anchors.rightMargin: ThemeTokens.dp(2)
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData === 0 ? "0" : String(modelData)
                    color: modelData === 0 ? root.accentColor : ThemeTokens.muted
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(7)
                    font.weight: modelData === 0 ? Font.DemiBold : Font.Normal
                    opacity: root.mutedEff ? 0.55 : 0.9
                }

                Rectangle {
                    id: tickLine
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: modelData === 0 ? ThemeTokens.dp(5) : ThemeTokens.dp(3)
                    height: 1
                    color: modelData === 0 ? ThemeTokens.alphaColor(root.accentColor, 0.72) : ThemeTokens.hairStrong
                }
            }
        }
    }

    // Recessed fader track area.
    Item {
        id: trackArea
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: (root.isVert && root.showRuler) ? ruler.right : parent.left
        anchors.right: parent.right

        // Horizontal ruler ticks (subtle vertical notches).
        Repeater {
            model: (!root.isVert && root.showRuler) ? root.tickMarks : []
            delegate: Rectangle {
                required property int modelData
                readonly property real tNorm: root.dbToNorm(modelData)
                readonly property real usableW: Math.max(1, trackArea.width - cap.width)
                x: cap.width * 0.5 + tNorm * usableW
                y: ThemeTokens.dp(2)
                width: 1
                height: trackArea.height - ThemeTokens.dp(4)
                color: modelData === 0
                       ? ThemeTokens.alphaColor(root.accentColor, 0.5)
                       : ThemeTokens.alphaColor(ThemeTokens.text, 0.08)
            }
        }

        // Recessed groove well.
        Rectangle {
            id: groove
            width: root.isVert ? ThemeTokens.dp(6) : Math.max(8, trackArea.width - cap.width)
            height: root.isVert ? Math.max(8, trackArea.height - cap.height) : ThemeTokens.dp(10)
            anchors.centerIn: parent
            radius: root.isVert ? width / 2 : ThemeTokens.dp(3)
            color: ThemeTokens.well
            border.width: 1
            border.color: root.activeFocus ? root.accentColor : ThemeTokens.alphaColor("#000000", 0.7)

            // Inner subtle edge highlight.
            Rectangle {
                anchors.fill: parent
                anchors.margins: 1
                radius: Math.max(0, groove.radius - 1)
                color: "transparent"
                border.width: 1
                border.color: ThemeTokens.alphaColor("#ffffff", 0.04)
            }

            // Unity 0 dB hairline inside groove.
            Rectangle {
                visible: root.isVert
                x: -ThemeTokens.dp(5)
                width: groove.width + ThemeTokens.dp(10)
                height: 1
                y: Math.round((1.0 - root.unityNorm) * Math.max(1, groove.height - 2)) + 1
                color: ThemeTokens.alphaColor(root.accentColor, 0.45)
            }

            // Glowing level fill.
            Rectangle {
                id: fillBar
                visible: root.norm > 0.002
                x: 1
                width: root.isVert
                       ? Math.max(2, groove.width - 2)
                       : Math.max(0, Math.round(root.norm * (groove.width - 2)))
                height: root.isVert
                        ? Math.max(0, Math.round(root.norm * (groove.height - 2)))
                        : Math.max(2, groove.height - 2)
                y: root.isVert ? (groove.height - height - 1) : 1
                radius: Math.max(1, (root.isVert ? width : height) / 2)
                opacity: root.mutedEff ? 0.35 : 0.85

                gradient: Gradient {
                    orientation: root.isVert ? Gradient.Vertical : Gradient.Horizontal
                    GradientStop { position: 0.0; color: root.isVert ? root.accentColor : ThemeTokens.alphaColor(ThemeTokens.ok, 0.45) }
                    GradientStop { position: 1.0; color: root.isVert ? ThemeTokens.alphaColor(root.accentColor, 0.35) : root.accentColor }
                }
            }
        }

        // Sculpted gradient fader cap.
        Item {
            id: cap
            width: ThemeTokens.dp(root.isVert ? root.capSpec.vW : root.capSpec.hW)
            height: ThemeTokens.dp(root.isVert ? root.capSpec.vH : root.capSpec.hH)
            x: root.isVert
               ? Math.round((trackArea.width - width) * 0.5)
               : Math.round(root.norm * Math.max(0, trackArea.width - width))
            y: root.isVert
               ? Math.round((1.0 - root.norm) * Math.max(0, trackArea.height - height))
               : Math.round((trackArea.height - height) * 0.5)
            opacity: root.mutedEff ? 0.62 : 1.0

            // Drop shadow under cap.
            Rectangle {
                anchors.fill: parent
                anchors.topMargin: ThemeTokens.dp(2)
                anchors.bottomMargin: -ThemeTokens.dp(2)
                radius: ThemeTokens.dp(3)
                color: ThemeTokens.alphaColor("#000000", 0.55)
            }

            Rectangle {
                id: capBody
                anchors.fill: parent
                radius: ThemeTokens.dp(3)
                border.width: 1
                border.color: dragArea.containsMouse || dragArea.pressed
                              ? Qt.lighter(root.capSpec.border, 1.18)
                              : root.capSpec.border

                gradient: Gradient {
                    GradientStop { position: 0.0; color: root.capSpec.top }
                    GradientStop { position: 0.25; color: root.capSpec.mid1 }
                    GradientStop { position: 0.5; color: root.capSpec.mid2 }
                    GradientStop { position: 0.78; color: root.capSpec.mid3 }
                    GradientStop { position: 1.0; color: root.capSpec.bot }
                }

                // Top crisp specular rim.
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 1
                    height: 1
                    color: ThemeTokens.alphaColor("#ffffff", 0.3)
                }

                // Center indicator slot (glowing or dark etched).
                Rectangle {
                    anchors.centerIn: parent
                    width: root.isVert ? Math.max(6, parent.width - ThemeTokens.dp(6)) : 2
                    height: root.isVert ? 2 : Math.max(6, parent.height - ThemeTokens.dp(6))
                    radius: 1
                    color: root.capSpec.slot
                }

                // Subtle glow halo for illuminated slot caps.
                Rectangle {
                    visible: root.capSpec.glow && !root.mutedEff
                    anchors.centerIn: parent
                    width: root.isVert ? Math.max(8, parent.width - ThemeTokens.dp(4)) : 4
                    height: root.isVert ? 4 : Math.max(8, parent.height - ThemeTokens.dp(4))
                    radius: 2
                    color: ThemeTokens.alphaColor(root.capSpec.slot, 0.32)
                }
            }
        }

        MouseArea {
            id: dragArea
            anchors.fill: parent
            enabled: root.enabledState
            hoverEnabled: true
            preventStealing: true
            cursorShape: root.isVert ? Qt.SizeVerCursor : Qt.SizeHorCursor

            onPressed: (mouse) => {
                mouse.accepted = true
                root.forceActiveFocus()
                if (mouse.modifiers & Qt.AltModifier) {
                    root._triggerReset()
                    return
                }
                var curNorm = root.dbToNorm(root.db)
                var usable = Math.max(1, root.isVert ? (trackArea.height - cap.height) : (trackArea.width - cap.width))
                var coord = root.isVert ? mouse.y : mouse.x
                var capCenter = root.isVert ? (cap.y + cap.height * 0.5) : (cap.x + cap.width * 0.5)
                var capHalf = (root.isVert ? cap.height : cap.width) * 0.5
                var isOnCap = Math.abs(coord - capCenter) <= capHalf + ThemeTokens.dp(4)

                root._fineActive = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                root._dragging = true
                root._dragStartCoord = coord

                if (root._fineActive || isOnCap) {
                    root._grabOffset = coord - capCenter
                    root._dragNorm = curNorm
                    root._dragStartNorm = curNorm
                } else {
                    root._grabOffset = 0.0
                    var target = root.isVert
                                 ? (1.0 - (coord - cap.height * 0.5) / usable)
                                 : ((coord - cap.width * 0.5) / usable)
                    var clamped = Math.max(0.0, Math.min(1.0, target))
                    root._dragNorm = clamped
                    root._dragStartNorm = clamped
                    root._emitFromNorm(clamped)
                }
            }

            onPositionChanged: (mouse) => {
                if (!pressed)
                    return
                var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                var usable = Math.max(1, root.isVert ? (trackArea.height - cap.height) : (trackArea.width - cap.width))
                var curCoord = root.isVert ? mouse.y : mouse.x
                if (fine !== root._fineActive) {
                    root._fineActive = fine
                    root._dragStartCoord = curCoord
                    root._dragStartNorm = root._dragNorm
                    var capCenterNow = root.isVert ? (cap.y + cap.height * 0.5) : (cap.x + cap.width * 0.5)
                    root._grabOffset = curCoord - capCenterNow
                    return
                }
                var nextNorm = root._dragNorm
                if (fine) {
                    var delta = root.isVert
                                ? ((root._dragStartCoord - curCoord) / usable)
                                : ((curCoord - root._dragStartCoord) / usable)
                    nextNorm = Math.max(0.0, Math.min(1.0, root._dragStartNorm + delta * 0.15))
                } else {
                    var adj = curCoord - root._grabOffset
                    var target = root.isVert
                                 ? (1.0 - (adj - cap.height * 0.5) / usable)
                                 : ((adj - cap.width * 0.5) / usable)
                    nextNorm = Math.max(0.0, Math.min(1.0, target))
                    root._dragStartNorm = nextNorm
                    root._dragStartCoord = curCoord
                }
                root._dragNorm = nextNorm
                root._emitFromNorm(nextNorm)
            }

            onReleased: {
                root._dragging = false
            }

            onCanceled: {
                root._dragging = false
            }

            onDoubleClicked: {
                root._triggerReset()
            }

            onWheel: (wheel) => {
                if (wheel.angleDelta.y === 0)
                    return
                var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                var step = fine ? 0.1 : 0.5
                var dir = wheel.angleDelta.y > 0 ? 1 : -1
                root._stepDb(dir * step)
                wheel.accepted = true
            }
        }
    }
}
