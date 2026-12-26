import QtQuick
import "../style"

Item {
    id: root

    property real pan: 0.0 // -1.0 (L) .. 0.0 (C) .. +1.0 (R)
    property color accentColor: ThemeTokens.accent
    property bool showLabel: true
    property bool enabledState: true

    signal panMoved(real newPan)
    signal resetRequested()

    implicitWidth: ThemeTokens.dp(68)
    implicitHeight: ThemeTokens.dp(18)
    activeFocusOnTab: enabledState

    property bool _dragging: false
    property real _dragPan: 0.0
    property real _dragStartX: 0
    property real _dragStartPan: 0
    property bool _lastShiftState: false
    readonly property real _effPan: _dragging ? _dragPan : pan

    function clampPan(v) {
        return Math.max(-1.0, Math.min(1.0, v))
    }

    function formatPan(v) {
        if (Math.abs(v) < 0.005)
            return "C"
        var pct = Math.round(Math.abs(v) * 100)
        return (v < 0 ? "L" : "R") + pct
    }

    function setPanFromX(xPos) {
        var usable = Math.max(1, track.width - thumb.width)
        var n = Math.max(0.0, Math.min(1.0, (xPos - thumb.width * 0.5) / usable))
        var next = n * 2.0 - 1.0
        if (Math.abs(next) < 0.03)
            next = 0.0
        root.panMoved(clampPan(next))
    }

    Keys.onLeftPressed: (ev) => {
        var step = (ev.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 0.01 : 0.05
        root.panMoved(clampPan(root.pan - step))
    }
    Keys.onRightPressed: (ev) => {
        var step = (ev.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 0.01 : 0.05
        root.panMoved(clampPan(root.pan + step))
    }
    Keys.onPressed: (ev) => {
        if (ev.key === Qt.Key_Home) {
            root.resetRequested()
            root.panMoved(0.0)
            ev.accepted = true
        }
    }

    Rectangle {
        id: track
        anchors.left: parent.left
        anchors.right: showLabel ? valueText.left : parent.right
        anchors.rightMargin: showLabel ? ThemeTokens.dp(4) : 0
        anchors.verticalCenter: parent.verticalCenter
        height: ThemeTokens.dp(8)
        radius: height / 2
        color: ThemeTokens.well
        border.width: 1
        border.color: root.activeFocus ? root.accentColor : ThemeTokens.hairStrong

        // Center unity hairline tick.
        Rectangle {
            x: Math.round(parent.width * 0.5) - 0.5
            y: 1
            width: 1
            height: parent.height - 2
            color: ThemeTokens.alphaColor(ThemeTokens.text, 0.35)
        }

        // Accent fill from center toward thumb position.
        Rectangle {
            readonly property real midX: track.width * 0.5
            readonly property real thumbCenter: thumb.x + thumb.width * 0.5
            x: Math.min(midX, thumbCenter)
            y: 2
            width: Math.abs(thumbCenter - midX)
            height: parent.height - 4
            radius: Math.max(1, height / 2)
            color: ThemeTokens.alphaColor(root.accentColor, root.enabledState ? 0.72 : 0.3)
        }

        // Thumb indicator.
        Rectangle {
            id: thumb
            width: ThemeTokens.dp(6)
            height: ThemeTokens.dp(12)
            radius: ThemeTokens.dp(2)
            y: (track.height - height) * 0.5
            x: {
                var usable = Math.max(0, track.width - width)
                var norm = (Math.max(-1.0, Math.min(1.0, root._effPan)) + 1.0) * 0.5
                return norm * usable
            }
            color: Math.abs(root._effPan) < 0.015 ? ThemeTokens.soft : root.accentColor
            border.width: 1
            border.color: ThemeTokens.alphaColor("#000000", 0.65)
        }
    }

    Text {
        id: valueText
        visible: root.showLabel
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: ThemeTokens.dp(24)
        horizontalAlignment: Text.AlignRight
        text: root.formatPan(root._effPan)
        color: Math.abs(root._effPan) < 0.015 ? ThemeTokens.muted : ThemeTokens.soft
        font.family: ThemeTokens.fontMono
        font.pixelSize: ThemeTokens.dp(8)
        font.weight: Font.Medium
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.enabledState
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.SizeHorCursor
        onPressed: (mouse) => {
            mouse.accepted = true
            root.forceActiveFocus()
            if (mouse.modifiers & Qt.AltModifier) {
                root._dragging = false
                root.resetRequested()
                root.panMoved(0.0)
                return
            }
            var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
            root._dragging = true
            root._lastShiftState = fine
            root._dragStartX = mouse.x
            root._dragStartPan = root.pan
            root._dragPan = root.pan
            if (!fine) {
                var usable = Math.max(1, track.width - thumb.width)
                var n = Math.max(0.0, Math.min(1.0, (mouse.x - track.x - thumb.width * 0.5) / usable))
                var next = n * 2.0 - 1.0
                if (Math.abs(next) < 0.03)
                    next = 0.0
                root._dragPan = clampPan(next)
                root._dragStartPan = root._dragPan
                root.panMoved(root._dragPan)
            }
        }
        onPositionChanged: (mouse) => {
            if (!pressed)
                return
            var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
            if (fine !== root._lastShiftState) {
                root._lastShiftState = fine
                root._dragStartX = mouse.x
                root._dragStartPan = root._dragPan
                return
            }
            if (fine) {
                var span = Math.max(1, track.width - thumb.width)
                var delta = ((mouse.x - root._dragStartX) / span) * 2.0 * 0.15
                var next = Math.round((root._dragStartPan + delta) * 1000) / 1000
                if (Math.abs(next) < 0.001)
                    next = 0.0
                root._dragPan = clampPan(next)
                root.panMoved(root._dragPan)
            } else {
                var usable = Math.max(1, track.width - thumb.width)
                var n = Math.max(0.0, Math.min(1.0, (mouse.x - track.x - thumb.width * 0.5) / usable))
                var nextVal = n * 2.0 - 1.0
                if (Math.abs(nextVal) < 0.03)
                    nextVal = 0.0
                root._dragPan = clampPan(nextVal)
                root._dragStartX = mouse.x
                root._dragStartPan = root._dragPan
                root.panMoved(root._dragPan)
            }
        }
        onReleased: {
            root._dragging = false
        }
        onCanceled: {
            root._dragging = false
        }
        onDoubleClicked: {
            root._dragging = false
            root.resetRequested()
            root.panMoved(0.0)
        }
        onWheel: (wheel) => {
            if (wheel.angleDelta.y === 0)
                return
            var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
            var step = fine ? 0.01 : 0.05
            var dir = wheel.angleDelta.y > 0 ? 1 : -1
            var next = Math.round(clampPan(root.pan + dir * step) * 1000) / 1000
            if (!fine && Math.abs(next) < 0.015)
                next = 0.0
            else if (Math.abs(next) < 0.001)
                next = 0.0
            root.panMoved(next)
            wheel.accepted = true
        }
    }
}
