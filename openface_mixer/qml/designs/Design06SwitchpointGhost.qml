import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Item {
    id: root

    // Main.qml view delegation flags
    readonly property bool handlesMatrixView: true
    readonly property bool handlesAnalyzerView: true
    readonly property bool handlesRoomEqView: false

    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property string viewMode: (_store && _store.viewMode) ? _store.viewMode : "mixer"
    readonly property int selectedSubmix: (_store && _store.selectedSubmix !== undefined) ? _store.selectedSubmix : 0
    readonly property string focusedKey: (_store && _store.focusedKey) ? _store.focusedKey : ""
    readonly property string drawerKey: (_store && _store.drawerKey) ? _store.drawerKey : ""
    readonly property string drawerTab: (_store && _store.drawerTab) ? _store.drawerTab : "eq"
    readonly property var inStrips: (_store && _store.inStrips) ? _store.inStrips : []
    readonly property var playStrips: (_store && _store.playStrips) ? _store.playStrips : []
    readonly property var outStrips: (_store && _store.outStrips) ? _store.outStrips : []
    readonly property var allStrips: (_store && _store.allStrips) ? _store.allStrips : []
    readonly property var submixList: (_store && _store.submixList) ? _store.submixList : []
    readonly property var slotsList: (_store && _store.slotsList) ? _store.slotsList : []
    readonly property var matrixRows: (_store && _store.matrixRows) ? _store.matrixRows : []
    readonly property var matrixCols: (_store && _store.matrixCols) ? _store.matrixCols : []
    readonly property bool meterRms: (_store && _store.meterRms !== undefined) ? Boolean(_store.meterRms) : true
    readonly property bool trimOn: (_store && _store.trimOn !== undefined) ? Boolean(_store.trimOn) : false
    readonly property bool storeArmed: (_store && _store.storeArmed !== undefined) ? Boolean(_store.storeArmed) : false
    readonly property int activeSlot: (_store && _store.activeSlot !== undefined) ? _store.activeSlot : -1

    // Switchpoint Ghost palette tokens
    readonly property color colVoid: "#0e1011"
    readonly property color colGlass: Qt.rgba(14 / 255, 16 / 255, 17 / 255, 0.78)
    readonly property color colGlassDeck: Qt.rgba(14 / 255, 16 / 255, 17 / 255, 0.74)
    readonly property color colGlassStrip: Qt.rgba(20 / 255, 23 / 255, 25 / 255, 0.64)
    readonly property color colGlassStripHover: Qt.rgba(28 / 255, 32 / 255, 35 / 255, 0.76)
    readonly property color colGlassInset: Qt.rgba(9 / 255, 11 / 255, 12 / 255, 0.74)
    readonly property color colHair: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.10)
    readonly property color colHairStrong: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.20)
    readonly property color colHairAmber: Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.44)
    readonly property color colBone: "#e8e2d2"
    readonly property color colBone70: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.72)
    readonly property color colBone45: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.58)
    readonly property color colBone25: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.24)
    readonly property color colAmber: "#d9a74a"
    readonly property color colAmberDim: Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.16)
    readonly property color colOk: "#78c88c"
    readonly property color colOkDim: Qt.rgba(120 / 255, 200 / 255, 140 / 255, 0.16)
    readonly property color colDanger: "#f07860"
    readonly property color colDangerDim: Qt.rgba(240 / 255, 120 / 255, 96 / 255, 0.18)

    readonly property int totalChannelCount: {
        var n = 0
        for (var i = 0; i < visibleInStrips.length; ++i)
            n += (visibleInStrips[i].channels ? visibleInStrips[i].channels.length : 1)
        return n
    }

    readonly property var visibleInStrips: visibleOnly(inStrips)
    readonly property var visiblePlayStrips: visibleOnly(playStrips)
    readonly property var visibleOutStrips: visibleOnly(outStrips)

    readonly property int activeMainPair: (_store && _store.activeMainPair !== undefined)
                                          ? Number(_store.activeMainPair)
                                          : ((_store && _store.mainPair !== undefined) ? Number(_store.mainPair) : -1)
    readonly property int activePhonesPair: (_store && _store.activePhonesPair !== undefined)
                                            ? Number(_store.activePhonesPair)
                                            : ((_store && _store.phonesPair !== undefined) ? Number(_store.phonesPair) : -1)
    readonly property bool phonesAvailable: activePhonesPair >= 0
    readonly property real phonesDbVal: (_store && _store.phonesDb !== undefined) ? Number(_store.phonesDb) : -12.0
    readonly property string phonesDbLabel: (_store && _store.phonesDbText) ? String(_store.phonesDbText) : "-inf"

    readonly property int routedCrosspoints: {
        if (matrixRows && matrixRows.length > 0) {
            var cnt = 0
            for (var r = 0; r < matrixRows.length; ++r) {
                var cells = matrixRows[r] ? matrixRows[r].cells : null
                if (!cells)
                    continue
                for (var c = 0; c < cells.length; ++c) {
                    if (cells[c] && !cells[c].off)
                        cnt += 1
                }
            }
            return cnt
        }
        // Fallback while matrixRows is lazily unpopulated in mixer view:
        // count active non-off sends on visible strips of the active submix.
        var active = 0
        for (var i = 0; i < visibleInStrips.length; ++i) {
            if (visibleInStrips[i] && !visibleInStrips[i].off)
                active += 1
        }
        for (var j = 0; j < visiblePlayStrips.length; ++j) {
            if (visiblePlayStrips[j] && !visiblePlayStrips[j].off)
                active += 1
        }
        return active
    }

    readonly property bool anyInSoloActive: hasFlag(inStrips, "solo")
    readonly property bool anyInMuteActive: hasFlag(inStrips, "mute")
    readonly property bool anyPlaySoloActive: hasFlag(playStrips, "solo")
    readonly property bool anyPlayMuteActive: hasFlag(playStrips, "mute")

    readonly property var drawerStripObj: {
        if (!drawerKey || drawerKey === "")
            return null
        for (var i = 0; i < allStrips.length; ++i) {
            var s = allStrips[i]
            if (s && s.key === drawerKey)
                return s
        }
        return null
    }

    function dp(v) {
        return ThemeTokens.dp(v)
    }

    function visibleOnly(list) {
        var out = []
        if (!list)
            return out
        for (var i = 0; i < list.length; ++i) {
            if (list[i] && !list[i].hidden)
                out.push(list[i])
        }
        return out
    }

    function hasFlag(list, field) {
        if (!list)
            return false
        for (var i = 0; i < list.length; ++i) {
            if (list[i] && list[i][field])
                return true
        }
        return false
    }

    function closeDrawer() {
        if (drawerKey !== "" && _store && typeof _store.closeDrawer === "function") {
            _store.closeDrawer()
            return true
        }
        return false
    }

    function callStore(name, args) {
        if (_store && typeof _store[name] === "function")
            _store[name].apply(_store, args || [])
    }

    function formatPanShort(val) {
        if (Math.abs(val) < 0.02)
            return "C"
        var pct = Math.round(Math.abs(val) * 100)
        return (val < 0 ? "L" : "R") + pct
    }

    function clearBankSolos(list) {
        if (!list)
            return
        for (var i = 0; i < list.length; ++i) {
            if (list[i] && list[i].solo)
                callStore("setStripSolo", [list[i].key, false])
        }
    }

    function clearBankMutes(list) {
        if (!list)
            return
        for (var i = 0; i < list.length; ++i) {
            if (list[i] && list[i].mute)
                callStore("setStripMute", [list[i].key, false])
        }
    }

    function statusDotColor() {
        var tone = (_store && _store.statusTone) ? _store.statusTone : "muted"
        if (tone === "ok") return colOk
        if (tone === "warn") return colAmber
        if (tone === "error") return colDanger
        return colBone45
    }

    // Root void background with subtle top-right amber and bottom-left bone glows
    Rectangle {
        id: bgLayer
        anchors.fill: parent
        color: root.colVoid

        // Low-res fixed offscreen source prevents double-render and full-window resize blur thrash.
        Item {
            id: ambientGlows
            width: 320
            height: 200
            visible: false

            Rectangle {
                width: 180
                height: 96
                x: parent.width - width * 0.72
                y: -height * 0.46
                radius: height * 0.5
                color: Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.16)
            }

            Rectangle {
                width: 156
                height: 92
                x: -width * 0.28
                y: parent.height - height * 0.58
                radius: height * 0.5
                color: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.08)
            }
        }

        MultiEffect {
            anchors.fill: parent
            source: ambientGlows
            blurEnabled: true
            blur: 0.9
            blurMax: 32
            autoPaddingEnabled: false
        }

        // Subtle edge vignette
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(8 / 255, 9 / 255, 10 / 255, 0.18) }
                GradientStop { position: 0.5; color: "transparent" }
                GradientStop { position: 1.0; color: Qt.rgba(4 / 255, 5 / 255, 6 / 255, 0.48) }
            }
        }
    }

    // Main horizontal shell: 224px left rail + fluid right column
    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ============================================================
        // SWITCHPOINT LEFT NAVIGATION RAIL (224px)
        // ============================================================
        Rectangle {
            id: rail
            Layout.preferredWidth: root.dp(224)
            Layout.minimumWidth: root.dp(200)
            Layout.maximumWidth: root.dp(224)
            Layout.fillHeight: true
            color: root.colGlass
            z: 5

            // Right hairline separator
            Rectangle {
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.right: parent.right
                width: 1
                color: root.colHair
            }

            // Subtle frosted top specular sheen
            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: root.dp(120)
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04) }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: root.dp(12)
                anchors.rightMargin: root.dp(12)
                anchors.topMargin: root.dp(14)
                anchors.bottomMargin: root.dp(12)
                spacing: root.dp(14)

                // Brand header with 3px vertical amber-to-bone gradient spine
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.dp(46)

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: root.dp(4)
                        anchors.rightMargin: root.dp(4)
                        anchors.bottomMargin: root.dp(8)
                        spacing: root.dp(8)

                        Rectangle {
                            width: root.dp(3)
                            height: root.dp(30)
                            radius: root.dp(2)
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: root.colAmber }
                                GradientStop { position: 1.0; color: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.45) }
                            }
                        }

                        Image {
                            source: "../../linuxface-mixer.svg"
                            width: root.dp(24)
                            height: root.dp(24)
                            Layout.preferredWidth: root.dp(24)
                            Layout.preferredHeight: root.dp(24)
                            fillMode: Image.PreserveAspectFit
                            smooth: true
                            mipmap: true
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1

                            Text {
                                text: "LINUXFACE MIXER"
                                color: root.colBone
                                font.family: ThemeTokens.fontDisplay
                                font.pixelSize: root.dp(9)
                                font.letterSpacing: 0.3
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }

                            Text {
                                text: root._store ? root._store.deviceShortName : "Fireface UCX II"
                                color: root.colBone45
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(9)
                                font.letterSpacing: 0.5
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: root.colHair
                    }
                }

                // Clean Primary View Navigation (Mixer, Matrix, Analyzer)
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: root.dp(4)

                    Repeater {
                        model: [
                            { mode: "mixer", label: "Mixer", badge: root.totalChannelCount > 0 ? (root.totalChannelCount + "ch") : String(root.visibleInStrips.length) },
                            { mode: "matrix", label: "Matrix", badge: String(root.routedCrosspoints) },
                            { mode: "analyzer", label: "Analyzer", badge: (root._store && root._store.rateText) ? root._store.rateText.replace(" kHz", "k") : "48k" }
                        ]
                        delegate: Rectangle {
                            id: navItem
                            required property var modelData
                            readonly property bool isActive: root.viewMode === modelData.mode
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.dp(38)
                            radius: root.dp(9)
                            color: isActive
                                   ? Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.12)
                                   : (navMouse.containsMouse ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.06) : "transparent")
                            border.width: 1
                            border.color: isActive ? root.colHairAmber : "transparent"

                            Behavior on color { ColorAnimation { duration: 110 } }
                            Behavior on border.color { ColorAnimation { duration: 110 } }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: root.dp(10)
                                anchors.rightMargin: root.dp(10)
                                spacing: root.dp(9)

                                // Minimal geometric icon matched to view mode
                                Item {
                                    id: navIcon
                                    Layout.preferredWidth: root.dp(16)
                                    Layout.preferredHeight: root.dp(16)
                                    readonly property color icColor: navItem.isActive ? root.colAmber : (navMouse.containsMouse ? root.colBone : root.colBone70)

                                    // Mixer sliders icon
                                    Item {
                                        anchors.fill: parent
                                        visible: navItem.modelData.mode === "mixer"
                                        Rectangle { x: root.dp(2); y: root.dp(2); width: root.dp(2); height: root.dp(12); radius: 1; color: navIcon.icColor; opacity: 0.65 }
                                        Rectangle { x: root.dp(7); y: root.dp(2); width: root.dp(2); height: root.dp(12); radius: 1; color: navIcon.icColor; opacity: 0.65 }
                                        Rectangle { x: root.dp(12); y: root.dp(2); width: root.dp(2); height: root.dp(12); radius: 1; color: navIcon.icColor; opacity: 0.65 }
                                        Rectangle { x: root.dp(1); y: root.dp(8); width: root.dp(4); height: root.dp(3); radius: 1.5; color: navIcon.icColor }
                                        Rectangle { x: root.dp(6); y: root.dp(4); width: root.dp(4); height: root.dp(3); radius: 1.5; color: navIcon.icColor }
                                        Rectangle { x: root.dp(11); y: root.dp(10); width: root.dp(4); height: root.dp(3); radius: 1.5; color: navIcon.icColor }
                                    }

                                    // Matrix 2x2 grid icon
                                    Grid {
                                        anchors.centerIn: parent
                                        visible: navItem.modelData.mode === "matrix"
                                        columns: 2
                                        spacing: root.dp(2)
                                        Repeater {
                                            model: 4
                                            delegate: Rectangle {
                                                width: root.dp(5)
                                                height: root.dp(5)
                                                radius: 1.5
                                                color: "transparent"
                                                border.width: 1.4
                                                border.color: navItem.isActive ? root.colAmber : (navMouse.containsMouse ? root.colBone : root.colBone70)
                                            }
                                        }
                                    }

                                    // Analyzer bars icon
                                    Row {
                                        anchors.bottom: parent.bottom
                                        anchors.bottomMargin: root.dp(2)
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        visible: navItem.modelData.mode === "analyzer"
                                        spacing: root.dp(2)
                                        Rectangle { width: root.dp(2.5); height: root.dp(6); radius: 1; anchors.bottom: parent.bottom; color: navItem.isActive ? root.colAmber : root.colBone70 }
                                        Rectangle { width: root.dp(2.5); height: root.dp(12); radius: 1; anchors.bottom: parent.bottom; color: navItem.isActive ? root.colAmber : root.colBone70 }
                                        Rectangle { width: root.dp(2.5); height: root.dp(9); radius: 1; anchors.bottom: parent.bottom; color: navItem.isActive ? root.colAmber : root.colBone70 }
                                    }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: navItem.modelData.label
                                    color: navItem.isActive ? root.colBone : (navMouse.containsMouse ? root.colBone : root.colBone70)
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: root.dp(12)
                                    font.weight: navItem.isActive ? Font.DemiBold : Font.Medium
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    implicitWidth: badgeText.implicitWidth + root.dp(12)
                                    implicitHeight: root.dp(18)
                                    radius: height * 0.5
                                    color: navItem.isActive
                                           ? Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.18)
                                           : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.07)
                                    border.width: 1
                                    border.color: navItem.isActive ? Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.42) : root.colHair

                                    Text {
                                        id: badgeText
                                        anchors.centerIn: parent
                                        text: navItem.modelData.badge
                                        color: navItem.isActive ? root.colAmber : root.colBone70
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: root.dp(9)
                                    }
                                }
                            }

                            MouseArea {
                                id: navMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.callStore("setViewMode", [navItem.modelData.mode])
                            }
                        }
                    }
                }

                // Flexible spacer pushing telemetry dock and Settings to bottom
                Item {
                    Layout.fillHeight: true
                    Layout.fillWidth: true
                }

                // Recessed Bottom Hardware Telemetry Dock
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: dockCol.implicitHeight + root.dp(20)
                    radius: root.dp(11)
                    color: root.colGlassInset
                    border.width: 1
                    border.color: root.colHair

                    ColumnLayout {
                        id: dockCol
                        anchors.fill: parent
                        anchors.margins: root.dp(11)
                        spacing: root.dp(6)

                        // HW Active status row
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "Hardware"
                                color: root.colBone45
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: root.dp(10)
                                Layout.fillWidth: true
                            }
                            Item {
                                width: root.dp(8)
                                height: root.dp(8)
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: root.dp(10)
                                    height: root.dp(10)
                                    radius: width * 0.5
                                    color: root.statusDotColor()
                                    opacity: 0.28
                                }
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: root.dp(6)
                                    height: root.dp(6)
                                    radius: width * 0.5
                                    color: root.statusDotColor()
                                }
                            }
                            Text {
                                text: (root._store && root._store.hwState === "active")
                                      ? "HW Active"
                                      : ((root._store && root._store.hwText) ? root._store.hwText : "Offline")
                                color: root.colBone
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(10)
                                elide: Text.ElideRight
                            }
                        }

                        // Clock source row
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "Clock"
                                color: root.colBone45
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: root.dp(10)
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (root._store && root._store.clockSource) ? root._store.clockSource : "internal"
                                color: root.colBone
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(10)
                                font.capitalization: Font.Capitalize
                            }
                        }

                        // Sample Rate row
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "Rate"
                                color: root.colBone45
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: root.dp(10)
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (root._store && root._store.rateText) ? root._store.rateText : "48 kHz"
                                color: root.colBone
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(10)
                            }
                        }

                        // Live DSP Load row + bar
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "DSP Load"
                                color: root.colBone45
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: root.dp(10)
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (root._store && root._store.dspText) ? root._store.dspText : "Offline"
                                color: root.colBone
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(10)
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.dp(3)
                            radius: root.dp(2)
                            color: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.08)
                            clip: true

                            Rectangle {
                                readonly property real pct: (root._store && root._store.dspLoadPct !== undefined)
                                                            ? Math.max(0.0, Math.min(100.0, Number(root._store.dspLoadPct)))
                                                            : 0.0
                                height: parent.height
                                width: Math.round(parent.width * (pct / 100.0))
                                radius: parent.radius
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: root.colOk }
                                    GradientStop { position: 1.0; color: root.colAmber }
                                }
                                Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 1
                            Layout.topMargin: root.dp(2)
                            color: root.colHair
                        }

                        RowLayout {
                            Layout.fillWidth: true

                            Rectangle {
                                implicitWidth: usbTag.implicitWidth + root.dp(14)
                                implicitHeight: root.dp(18)
                                radius: root.dp(4)
                                color: root.colAmberDim
                                border.width: 1
                                border.color: root.colHairAmber

                                Text {
                                    id: usbTag
                                    anchors.centerIn: parent
                                    text: "USB CC"
                                    color: root.colAmber
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: root.dp(9)
                                    font.weight: Font.Bold
                                    font.letterSpacing: 0.7
                                }
                            }

                            Item { Layout.fillWidth: true }

                            Text {
                                text: (root._store && root._store.busLabel) ? root._store.busLabel : "CC"
                                color: root.colBone45
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(9)
                            }
                        }
                    }
                }

                // Settings button at bottom of rail (single canonical trigger)
                Rectangle {
                    id: settingsBtn
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.dp(34)
                    radius: root.dp(8)
                    color: settingsMouse.containsMouse
                           ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.10)
                           : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04)
                    border.width: 1
                    border.color: settingsMouse.containsMouse ? root.colHairStrong : root.colHair

                    RowLayout {
                        anchors.centerIn: parent
                        spacing: root.dp(7)

                        Image {
                            source: "../../icons/settings.svg"
                            width: root.dp(14)
                            height: root.dp(14)
                            Layout.preferredWidth: root.dp(14)
                            Layout.preferredHeight: root.dp(14)
                            fillMode: Image.PreserveAspectFit
                            opacity: settingsMouse.containsMouse ? 0.95 : 0.72
                        }

                        Text {
                            text: "Settings"
                            color: settingsMouse.containsMouse ? root.colBone : root.colBone70
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: root.dp(11)
                            font.weight: Font.Medium
                        }
                    }

                    MouseArea {
                        id: settingsMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (root._store)
                                root._store.settingsOpen = true
                        }
                    }
                }
            }
        }

        // ============================================================
        // RIGHT MAIN COLUMN (Topbar + Viewport + Control Room Strip)
        // ============================================================
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // 54px Frosted Ghost Topbar (ZERO duplicate brand, nav, or Settings button)
            Rectangle {
                id: topbar
                Layout.fillWidth: true
                Layout.preferredHeight: root.dp(54)
                color: root.colGlass
                z: 4

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: root.colHair
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: root.dp(18)
                    anchors.rightMargin: root.dp(16)
                    spacing: root.dp(14)

                    // Current section title
                    Text {
                        Layout.preferredWidth: root.dp(118)
                        text: root.viewMode === "matrix"
                              ? "MATRIX"
                              : (root.viewMode === "analyzer"
                                 ? "ANALYZER"
                                 : (root.viewMode === "roomeq" ? "ROOM EQ" : "MIXER"))
                        color: root.colBone
                        font.family: ThemeTokens.fontDisplay
                        font.pixelSize: root.dp(13)
                        font.letterSpacing: 1.0
                        elide: Text.ElideRight
                    }

                    // Scrollable Horizontal Submix Pill Strip
                    Flickable {
                        id: submixFlick
                        Layout.fillWidth: true
                        Layout.preferredHeight: root.dp(30)
                        clip: true
                        contentWidth: submixRow.implicitWidth
                        contentHeight: height
                        flickableDirection: Flickable.HorizontalFlick
                        boundsBehavior: Flickable.StopAtBounds

                        Row {
                            id: submixRow
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: root.dp(5)

                            Repeater {
                                model: root.submixList
                                delegate: Rectangle {
                                    id: smPill
                                    required property var modelData
                                    readonly property bool isSel: Boolean(modelData.selected) || (modelData.pair === root.selectedSubmix)
                                    height: root.dp(28)
                                    width: Math.max(root.dp(52), smTxt.implicitWidth + root.dp(20))
                                    radius: height * 0.5
                                    color: isSel
                                           ? root.colAmberDim
                                           : (smMouse.containsMouse ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.09) : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04))
                                    border.width: 1
                                    border.color: isSel ? root.colHairAmber : (smMouse.containsMouse ? root.colHairStrong : root.colHair)

                                    Behavior on color { ColorAnimation { duration: 110 } }
                                    Behavior on border.color { ColorAnimation { duration: 110 } }

                                    Text {
                                        id: smTxt
                                        anchors.centerIn: parent
                                        text: smPill.modelData.name || ("Out " + (smPill.modelData.pair + 1))
                                        color: smPill.isSel ? root.colAmber : (smMouse.containsMouse ? root.colBone : root.colBone70)
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: root.dp(11)
                                        font.weight: smPill.isSel ? Font.DemiBold : Font.Normal
                                    }

                                    MouseArea {
                                        id: smMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.callStore("selectSubmix", [smPill.modelData.pair])
                                    }
                                }
                            }
                        }

                        WheelHandler {
                            onWheel: (event) => {
                                var delta = event.angleDelta.y !== 0 ? event.angleDelta.y : event.angleDelta.x
                                var maxX = Math.max(0, submixFlick.contentWidth - submixFlick.width)
                                submixFlick.contentX = Math.max(0, Math.min(maxX, submixFlick.contentX - delta * 0.6))
                            }
                        }
                    }

                    // Compact Snapshot Strip 1..8 + Store
                    RowLayout {
                        spacing: root.dp(6)

                        Rectangle {
                            implicitWidth: snapRow.implicitWidth + root.dp(6)
                            implicitHeight: root.dp(30)
                            radius: root.dp(8)
                            color: root.colGlassInset
                            border.width: 1
                            border.color: root.colHair

                            Row {
                                id: snapRow
                                anchors.centerIn: parent
                                spacing: root.dp(3)

                                Repeater {
                                    model: 8
                                    delegate: Rectangle {
                                        id: snapBtn
                                        required property int index
                                        readonly property var slotObj: (index < root.slotsList.length) ? root.slotsList[index] : null
                                        readonly property bool isActive: slotObj ? Boolean(slotObj.active) : (root.activeSlot === index)
                                        readonly property bool isFilled: slotObj ? Boolean(slotObj.filled) : false
                                        width: root.dp(24)
                                        height: root.dp(24)
                                        radius: root.dp(5)
                                        color: isActive
                                               ? root.colAmber
                                               : (snapMouse.containsMouse ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.10) : "transparent")
                                        border.width: (!isActive && root.storeArmed) ? 1 : 0
                                        border.color: root.colHairAmber

                                        Text {
                                            anchors.centerIn: parent
                                            text: String(snapBtn.index + 1)
                                            color: snapBtn.isActive
                                                   ? root.colVoid
                                                   : (snapBtn.isFilled ? root.colBone : root.colBone45)
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: root.dp(10)
                                            font.weight: snapBtn.isActive ? Font.Bold : (snapBtn.isFilled ? Font.DemiBold : Font.Normal)
                                        }

                                        Rectangle {
                                            visible: snapBtn.isFilled && !snapBtn.isActive
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            anchors.bottom: parent.bottom
                                            anchors.bottomMargin: root.dp(2)
                                            width: root.dp(3)
                                            height: root.dp(3)
                                            radius: width * 0.5
                                            color: root.colAmber
                                            opacity: 0.72
                                        }

                                        ToolTip.visible: snapMouse.containsMouse
                                        ToolTip.delay: 450
                                        ToolTip.text: (snapBtn.slotObj && snapBtn.slotObj.name ? snapBtn.slotObj.name : ("Slot " + (snapBtn.index + 1)))
                                                      + (root.storeArmed ? " (Click to store)" : " (Click recall, Right-click options)")

                                        MouseArea {
                                            id: snapMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: (mouse) => {
                                                if (mouse.button === Qt.RightButton) {
                                                    slotCtxMenu.openFor(snapBtn.index, snapBtn.slotObj)
                                                } else if (mouse.modifiers & Qt.ShiftModifier) {
                                                    root.callStore("storeSlot", [snapBtn.index, ""])
                                                } else {
                                                    root.callStore("slotClicked", [snapBtn.index])
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Store arm button
                        Rectangle {
                            implicitWidth: storeLbl.implicitWidth + root.dp(16)
                            implicitHeight: root.dp(28)
                            radius: root.dp(7)
                            color: root.storeArmed
                                   ? root.colAmberDim
                                   : (storeMouse.containsMouse ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.09) : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04))
                            border.width: 1
                            border.color: root.storeArmed ? root.colHairAmber : (storeMouse.containsMouse ? root.colHairStrong : root.colHair)

                            Text {
                                id: storeLbl
                                anchors.centerIn: parent
                                text: root.storeArmed ? "ARMED" : "Store"
                                color: root.storeArmed ? root.colAmber : (storeMouse.containsMouse ? root.colBone : root.colBone70)
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(10)
                                font.weight: root.storeArmed ? Font.DemiBold : Font.Medium
                            }

                            MouseArea {
                                id: storeMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (root._store)
                                        root._store.storeArmed = !root._store.storeArmed
                                }
                            }
                        }

                        // Peak hold reset button
                        Rectangle {
                            implicitWidth: pkLbl.implicitWidth + root.dp(14)
                            implicitHeight: root.dp(28)
                            radius: root.dp(7)
                            color: pkMouse.containsMouse
                                   ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.09)
                                   : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04)
                            border.width: 1
                            border.color: pkMouse.containsMouse ? root.colHairStrong : root.colHair

                            Text {
                                id: pkLbl
                                anchors.centerIn: parent
                                text: "PK"
                                color: pkMouse.containsMouse ? root.colBone : root.colBone70
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: root.dp(10)
                            }

                            ToolTip.visible: pkMouse.containsMouse
                            ToolTip.delay: 450
                            ToolTip.text: "Reset peak holds"

                            MouseArea {
                                id: pkMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.callStore("resetPeaks", [])
                            }
                        }
                    }
                }
            }

            // ============================================================
            // VIEWPORT
            // ============================================================
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                // VIEW 1: MIXER (3 Translucent Hairline Ghost Decks)
                ColumnLayout {
                    anchors.fill: parent
                    anchors.leftMargin: root.dp(14)
                    anchors.rightMargin: root.dp(14)
                    anchors.topMargin: root.dp(12)
                    anchors.bottomMargin: root.dp(10)
                    spacing: root.dp(10)
                    visible: root.viewMode === "mixer"

                    // Scrollable deck area so opening the inline DSP drawer never clips outputs or readouts.
                    Flickable {
                        id: decksFlick
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: width
                        contentHeight: Math.max(height, ghostDecksCol.implicitHeight)
                        boundsBehavior: Flickable.StopAtBounds

                        ScrollBar.vertical: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }

                        ColumnLayout {
                            id: ghostDecksCol
                            width: decksFlick.width
                            height: root.drawerStripObj !== null ? implicitHeight : Math.max(decksFlick.height, implicitHeight)
                            spacing: root.dp(10)

                            // INPUTS Deck
                            GhostDeckCard {
                                Layout.fillWidth: true
                                Layout.fillHeight: root.drawerStripObj === null
                                Layout.minimumHeight: root.dp(276)
                                Layout.preferredHeight: root.dp(276)
                                deckTitle: "INPUTS"
                                deckKind: "in"
                                stripsModel: root.visibleInStrips
                            }

                            // PLAYBACK Deck
                            GhostDeckCard {
                                Layout.fillWidth: true
                                Layout.fillHeight: root.drawerStripObj === null
                                Layout.minimumHeight: root.dp(228)
                                Layout.preferredHeight: root.dp(228)
                                deckTitle: "PLAYBACK"
                                deckKind: "play"
                                stripsModel: root.visiblePlayStrips
                            }

                            // OUTPUTS Deck
                            GhostDeckCard {
                                Layout.fillWidth: true
                                Layout.fillHeight: root.drawerStripObj === null
                                Layout.minimumHeight: root.dp(228)
                                Layout.preferredHeight: root.dp(228)
                                deckTitle: "OUTPUTS"
                                deckKind: "out"
                                stripsModel: root.visibleOutStrips
                            }
                        }
                    }

                    // Inline DSP Drawer (slides open when strip DSP button is toggled)
                    InlineDspDrawer {
                        Layout.fillWidth: true
                        Layout.preferredHeight: root.drawerStripObj !== null ? root.dp(196) : 0
                        visible: root.drawerStripObj !== null
                        strip: root.drawerStripObj
                        activeTab: root.drawerTab
                        onActiveTabChanged: {
                            if (root._store && root.drawerKey !== "" && root._store.drawerTab !== activeTab)
                                root._store.drawerTab = activeTab
                        }
                        color: root.colGlassDeck
                        border.color: root.colHairStrong
                        radius: root.dp(12)
                        onCloseRequested: root.closeDrawer()
                    }
                }

                // VIEW 2: MATRIX (Shared MatrixView lazy-loaded inside Ghost Glass Card)
                Rectangle {
                    anchors.fill: parent
                    anchors.leftMargin: root.dp(14)
                    anchors.rightMargin: root.dp(14)
                    anchors.topMargin: root.dp(12)
                    anchors.bottomMargin: root.dp(12)
                    radius: root.dp(12)
                    color: root.colGlassDeck
                    border.width: 1
                    border.color: root.colHair
                    visible: root.viewMode === "matrix"
                    clip: true

                    Loader {
                        id: matrixLoader
                        anchors.fill: parent
                        anchors.margins: 1
                        active: root.viewMode === "matrix"
                        source: "../components/MatrixView.qml"
                    }

                    Connections {
                        target: matrixLoader.item
                        ignoreUnknownSignals: true
                        function onCloseRequested() {
                            root.callStore("setViewMode", ["mixer"])
                        }
                    }
                }

                // VIEW 3: ANALYZER (Embedded inside Ghost Glass Card)
                Rectangle {
                    anchors.fill: parent
                    anchors.leftMargin: root.dp(14)
                    anchors.rightMargin: root.dp(14)
                    anchors.topMargin: root.dp(12)
                    anchors.bottomMargin: root.dp(12)
                    radius: root.dp(12)
                    color: root.colGlassDeck
                    border.width: 1
                    border.color: root.colHair
                    visible: root.viewMode === "analyzer"
                    clip: true

                    Loader {
                        id: analyzerLoader
                        anchors.fill: parent
                        anchors.margins: 1
                        active: root.viewMode === "analyzer"
                        source: "../components/AnalyzerView.qml"
                    }

                    Connections {
                        target: analyzerLoader.item
                        ignoreUnknownSignals: true
                        function onCloseRequested() {
                            root.callStore("setViewMode", ["mixer"])
                        }
                    }
                }
            }

            // ============================================================
            // COMPACT BOTTOM CONTROL ROOM STRIP (no duplicate nav buttons)
            // ============================================================
            Rectangle {
                id: crStrip
                Layout.fillWidth: true
                Layout.preferredHeight: root.dp(42)
                color: root.colGlass
                z: 4

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 1
                    color: root.colHair
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: root.dp(16)
                    anchors.rightMargin: root.dp(16)
                    spacing: root.dp(7)

                    // DIM
                    GhostCrPill {
                        text: "DIM"
                        active: root._store ? Boolean(root._store.dimOn) : false
                        tone: "amber"
                        onClicked: root.callStore("toggleDim", [])
                    }

                    // MONO
                    GhostCrPill {
                        text: "MONO"
                        active: root._store ? Boolean(root._store.monoOn) : false
                        tone: "amber"
                        onClicked: root.callStore("toggleMono", [])
                    }

                    // SPK B
                    GhostCrPill {
                        text: "SPK B"
                        active: root._store ? Boolean(root._store.speakerBOn) : false
                        enabledState: root._store ? Boolean(root._store.speakerBAvailable) : false
                        tone: "amber"
                        onClicked: root.callStore("toggleSpeakerB", [])
                    }

                    // TALKBACK
                    GhostCrPill {
                        text: "TB"
                        active: root._store ? Boolean(root._store.talkbackOn) : false
                        tone: "ok"
                        onClicked: root.callStore("toggleTalkback", [])
                    }

                    // EXT IN
                    GhostCrPill {
                        text: "EXT"
                        active: root._store ? Boolean(root._store.extInOn) : false
                        tone: "amber"
                        onClicked: root.callStore("toggleExtIn", [])
                    }

                    Item { Layout.fillWidth: true }

                    // RECALL
                    GhostCrPill {
                        text: "RECALL"
                        active: false
                        tone: "amber"
                        onClicked: root.callStore("recallMain", [])
                    }

                    Rectangle {
                        Layout.preferredWidth: 1
                        Layout.preferredHeight: root.dp(18)
                        color: root.colHair
                    }

                    // PHONES control
                    Text {
                        text: "PHONES"
                        color: root.colBone45
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: root.dp(9)
                        font.letterSpacing: 0.4
                        opacity: root.phonesAvailable ? 1.0 : 0.4
                    }

                    FaderControl {
                        Layout.preferredWidth: root.dp(92)
                        Layout.preferredHeight: root.dp(22)
                        orientation: "horizontal"
                        capStyle: "ghost"
                        showRuler: false
                        accentColor: root.colOk
                        defaultDb: -12.0
                        handleResetExternally: true
                        enabledState: root.phonesAvailable
                        db: root.phonesDbVal
                        onDbMoved: (newDb) => root.callStore("setPhonesDb", [newDb])
                        onResetRequested: root.callStore("setPhonesDb", [-12.0])
                    }

                    Rectangle {
                        Layout.preferredWidth: root.dp(48)
                        Layout.preferredHeight: root.dp(24)
                        radius: root.dp(5)
                        color: root.colGlassInset
                        border.width: 1
                        border.color: root.colHair
                        opacity: root.phonesAvailable ? 1.0 : 0.4

                        Text {
                            anchors.centerIn: parent
                            text: root.phonesDbLabel
                            color: root.colBone70
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: root.dp(10)
                        }

                        MouseArea {
                            anchors.fill: parent
                            enabled: root.phonesAvailable
                            cursorShape: Qt.PointingHandCursor
                            onDoubleClicked: root.callStore("setPhonesDb", [-12.0])
                        }
                    }

                    Rectangle {
                        Layout.preferredWidth: 1
                        Layout.preferredHeight: root.dp(18)
                        color: root.colHair
                    }

                    // MAIN MUTE
                    GhostCrPill {
                        text: "MAIN MUTE"
                        active: root._store ? Boolean(root._store.mainMuted) : false
                        tone: "danger"
                        onClicked: root.callStore("toggleMainMute", [])
                    }

                    // Slim Main horizontal fader
                    FaderControl {
                        Layout.preferredWidth: root.dp(108)
                        Layout.preferredHeight: root.dp(22)
                        orientation: "horizontal"
                        capStyle: "ghost"
                        showRuler: false
                        accentColor: (root._store && root._store.mainMuted) ? root.colDanger : root.colAmber
                        db: (root._store && root._store.mainDb !== undefined) ? root._store.mainDb : 0.0
                        mutedEff: root._store ? Boolean(root._store.mainMuted) : false
                        onDbMoved: (newDb) => root.callStore("setMainDb", [newDb])
                        onResetRequested: root.callStore("setMainDb", [0.0])
                    }

                    // Main stereo GPU meter
                    Item {
                        Layout.preferredWidth: root.dp(84)
                        Layout.preferredHeight: root.dp(14)

                        GpuMeterBar {
                            anchors.fill: parent
                            styleName: "ghost"
                            orientation: "horizontal"
                            channels: 2
                            busKind: "main"
                            chanIndex: 0
                            lowColor: "#78c88c"
                            midColor: "#78c88c"
                            highColor: "#d9a74a"
                            clipColor: "#f07860"
                            bgColor: "#090b0c"
                            holdColor: "#e8e2d2"
                            showRms: root.meterRms
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.callStore("resetPeaks", [])
                        }
                    }

                    // Recessed LCD Main dB readout
                    Rectangle {
                        Layout.preferredWidth: root.dp(52)
                        Layout.preferredHeight: root.dp(24)
                        radius: root.dp(5)
                        color: root.colGlassInset
                        border.width: 1
                        border.color: (root._store && root._store.mainMuted) ? root.colDanger : root.colHair

                        Text {
                            anchors.centerIn: parent
                            text: (root._store && root._store.mainDbText) ? root._store.mainDbText : "0.0"
                            color: (root._store && root._store.mainMuted) ? root.colDanger : root.colBone
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: root.dp(10)
                            font.weight: Font.DemiBold
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onDoubleClicked: root.callStore("setMainDb", [0.0])
                        }
                    }
                }
            }
        }
    }

    // Shared strip context menu (actions handled internally by StripContextMenu).
    StripContextMenu {
        id: stripCtxMenu
    }

    // Snapshot right-click menu (Recall / Store / Rename / Clear)
    Menu {
        id: slotCtxMenu
        property int slotIdx: 0
        property string slotName: ""
        property bool slotFilled: false
        modal: false
        padding: root.dp(4)

        function openFor(idx, slotObj) {
            slotIdx = idx
            slotFilled = Boolean(slotObj && slotObj.filled)
            slotName = (slotObj && slotObj.name) ? slotObj.name : ("Slot " + (idx + 1))
            popup()
        }

        MenuItem {
            text: "Recall Slot " + (slotCtxMenu.slotIdx + 1)
            onTriggered: root.callStore("recallSlot", [slotCtxMenu.slotIdx])
        }
        MenuItem {
            text: "Store Current Mix"
            onTriggered: root.callStore("storeSlot", [slotCtxMenu.slotIdx, ""])
        }
        MenuItem {
            text: "Rename..."
            enabled: slotCtxMenu.slotFilled
            onTriggered: slotRenamePopup.openFor(slotCtxMenu.slotIdx, slotCtxMenu.slotName)
        }
        MenuSeparator {}
        MenuItem {
            text: "Clear Slot"
            onTriggered: root.callStore("clearSlot", [slotCtxMenu.slotIdx])
        }
    }

    Popup {
        id: slotRenamePopup
        property int targetIdx: 0
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: root.dp(240)
        padding: root.dp(12)

        background: Rectangle {
            color: "#14171a"
            border.width: 1
            border.color: root.colHairStrong
            radius: root.dp(10)
        }

        function openFor(idx, curName) {
            targetIdx = idx
            slotNameInput.text = curName
            open()
            slotNameInput.forceActiveFocus()
            slotNameInput.selectAll()
        }

        Column {
            width: parent.width
            spacing: root.dp(8)

            Text {
                text: "RENAME SNAPSHOT " + (slotRenamePopup.targetIdx + 1)
                color: root.colBone45
                font.family: ThemeTokens.fontMono
                font.pixelSize: root.dp(9)
                font.letterSpacing: 0.9
            }

            TextField {
                id: slotNameInput
                width: parent.width
                placeholderText: "Snapshot name"
                onAccepted: {
                    root.callStore("renameSlot", [slotRenamePopup.targetIdx, text.trim()])
                    slotRenamePopup.close()
                }
            }

            Row {
                anchors.right: parent.right
                spacing: root.dp(6)

                ChipButton {
                    text: "Cancel"
                    compact: true
                    onClicked: slotRenamePopup.close()
                }

                ChipButton {
                    text: "Save"
                    compact: true
                    checked: true
                    tone: "accent"
                    onClicked: {
                        root.callStore("renameSlot", [slotRenamePopup.targetIdx, slotNameInput.text.trim()])
                        slotRenamePopup.close()
                    }
                }
            }
        }
    }

    // ============================================================
    // INLINE REUSABLE COMPONENTS (Switchpoint Ghost style)
    // ============================================================

    component GhostCrPill: Rectangle {
        id: crPill
        property string text: ""
        property bool active: false
        property bool enabledState: true
        property string tone: "amber" // "amber" | "ok" | "danger"
        signal clicked()

        readonly property color activeBg: tone === "danger" ? root.colDangerDim : (tone === "ok" ? root.colOkDim : root.colAmberDim)
        readonly property color activeBd: tone === "danger" ? root.colDanger : (tone === "ok" ? Qt.rgba(120 / 255, 200 / 255, 140 / 255, 0.5) : root.colHairAmber)
        readonly property color activeFg: tone === "danger" ? root.colDanger : (tone === "ok" ? root.colOk : root.colAmber)

        implicitWidth: Math.max(root.dp(40), crTxt.implicitWidth + root.dp(16))
        implicitHeight: root.dp(24)
        radius: root.dp(6)
        opacity: enabledState ? 1.0 : 0.35
        color: active
               ? activeBg
               : (crMouse.containsMouse && enabledState ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.10) : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04))
        border.width: 1
        border.color: active ? activeBd : (crMouse.containsMouse && enabledState ? root.colHairStrong : root.colHair)

        Text {
            id: crTxt
            anchors.centerIn: parent
            text: crPill.text
            color: crPill.active ? crPill.activeFg : (crMouse.containsMouse && crPill.enabledState ? root.colBone : root.colBone70)
            font.family: ThemeTokens.fontMono
            font.pixelSize: root.dp(9)
            font.weight: crPill.active ? Font.DemiBold : Font.Medium
            font.letterSpacing: 0.4
        }

        MouseArea {
            id: crMouse
            anchors.fill: parent
            enabled: crPill.enabledState
            hoverEnabled: true
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: crPill.clicked()
        }
    }

    component GhostDeckCard: Rectangle {
        id: deck
        property string deckTitle: "INPUTS"
        property string deckKind: "in"
        property var stripsModel: []

        radius: root.dp(12)
        color: root.colGlassDeck
        border.width: 1
        border.color: root.colHair
        clip: true

        // Top subtle glass edge glint
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: root.dp(12)
            anchors.rightMargin: root.dp(12)
            height: 1
            color: Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.09)
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // 34px Deck Header
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: root.dp(34)
                color: "transparent"

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: root.colHair
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: root.dp(12)
                    anchors.rightMargin: root.dp(12)
                    spacing: root.dp(8)

                    Text {
                        text: deck.deckTitle
                        color: root.colBone
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: root.dp(11)
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.9
                    }

                    Text {
                        text: deck.stripsModel.length + " strips"
                        color: root.colBone45
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: root.dp(9)
                    }

                    Item { Layout.fillWidth: true }

                    // INPUTS quick pills (scoped to INPUTS bank only)
                    Row {
                        visible: deck.deckKind === "in"
                        spacing: root.dp(5)

                        GhostDeckChip {
                            text: "Trim"
                            tooltipText: "Toggle trim mode"
                            active: root.trimOn
                            onClicked: root.callStore("setTrim", [!root.trimOn])
                        }

                        GhostDeckChip {
                            text: "Solo"
                            tooltipText: "Clear input solos"
                            tone: "amber"
                            active: root.anyInSoloActive
                            enabledState: root.anyInSoloActive
                            onClicked: root.clearBankSolos(root.inStrips)
                        }

                        GhostDeckChip {
                            text: "Mute"
                            tooltipText: "Clear input mutes"
                            tone: "danger"
                            active: root.anyInMuteActive
                            enabledState: root.anyInMuteActive
                            onClicked: root.clearBankMutes(root.inStrips)
                        }
                    }

                    // PLAYBACK quick pills (scoped to PLAYBACK bank only)
                    Row {
                        visible: deck.deckKind === "play"
                        spacing: root.dp(5)

                        GhostDeckChip {
                            text: "Solo"
                            tooltipText: "Clear playback solos"
                            tone: "amber"
                            active: root.anyPlaySoloActive
                            enabledState: root.anyPlaySoloActive
                            onClicked: root.clearBankSolos(root.playStrips)
                        }

                        GhostDeckChip {
                            text: "Mute"
                            tooltipText: "Clear playback mutes"
                            tone: "danger"
                            active: root.anyPlayMuteActive
                            enabledState: root.anyPlayMuteActive
                            onClicked: root.clearBankMutes(root.playStrips)
                        }
                    }

                    // OUTPUTS active submix label
                    Text {
                        visible: deck.deckKind === "out"
                        text: "Submix: " + ((root._store && root._store.activeSubmixName) ? root._store.activeSubmixName : "")
                        color: root.colAmber
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: root.dp(9)
                    }
                }
            }

            // Virtualized horizontal list of 90px Ghost Channel Strips
            ListView {
                id: deckList
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: root.dp(10)
                Layout.rightMargin: root.dp(10)
                Layout.topMargin: root.dp(7)
                Layout.bottomMargin: root.dp(7)
                orientation: ListView.Horizontal
                spacing: root.dp(7)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: root.dp(240)
                model: deck.stripsModel

                ScrollBar.horizontal: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                delegate: GhostChannelStrip {
                    required property var modelData
                    height: deckList.height
                    strip: modelData
                }

                WheelHandler {
                    onWheel: (event) => {
                        if (Math.abs(event.angleDelta.x) > 0 || event.modifiers & Qt.ShiftModifier) {
                            var d = event.angleDelta.x !== 0 ? event.angleDelta.x : event.angleDelta.y
                            var maxX = Math.max(0, deckList.contentWidth - deckList.width)
                            deckList.contentX = Math.max(0, Math.min(maxX, deckList.contentX - d * 0.6))
                            event.accepted = true
                        }
                    }
                }
            }
        }
    }

    component GhostDeckChip: Rectangle {
        id: dChip
        property string text: ""
        property string tooltipText: ""
        property bool active: false
        property bool enabledState: true
        property string tone: "amber"
        signal clicked()

        implicitWidth: dChipTxt.implicitWidth + root.dp(16)
        implicitHeight: root.dp(21)
        radius: height * 0.5
        opacity: enabledState ? 1.0 : 0.42
        color: active
               ? (tone === "danger" ? root.colDangerDim : root.colAmberDim)
               : (dcMouse.containsMouse && enabledState ? Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.09) : Qt.rgba(232 / 255, 226 / 255, 210 / 255, 0.04))
        border.width: 1
        border.color: active
                      ? (tone === "danger" ? root.colDanger : root.colHairAmber)
                      : (dcMouse.containsMouse && enabledState ? root.colHairStrong : root.colHair)

        Text {
            id: dChipTxt
            anchors.centerIn: parent
            text: dChip.text
            color: dChip.active
                   ? (dChip.tone === "danger" ? root.colDanger : root.colAmber)
                   : (dcMouse.containsMouse && dChip.enabledState ? root.colBone : root.colBone70)
            font.family: ThemeTokens.fontMono
            font.pixelSize: root.dp(9)
        }

        ToolTip.visible: dcMouse.containsMouse && dChip.tooltipText !== ""
        ToolTip.delay: 450
        ToolTip.text: dChip.tooltipText

        MouseArea {
            id: dcMouse
            anchors.fill: parent
            enabled: dChip.enabledState
            hoverEnabled: true
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: dChip.clicked()
        }
    }

    component GhostChannelStrip: Rectangle {
        id: gs
        property var strip: ({})

        readonly property string sKind: strip.kind || "in"
        readonly property int sIdx: (strip.index !== undefined) ? strip.index : 0
        readonly property string sKey: strip.key || ""
        readonly property bool isOut: sKind === "out"
        readonly property bool isSubmix: isOut && (Boolean(strip.selected) || sIdx === root.selectedSubmix)
        readonly property bool isFocused: sKey === root.focusedKey
        readonly property bool isMuted: Boolean(strip.mute)
        readonly property bool isGroupMuted: Boolean(strip.groupMuted)
        readonly property bool isSolo: Boolean(strip.solo)
        readonly property bool isCue: Boolean(strip.isCue)
        readonly property bool hasP48: Boolean(strip.hw && strip.hw.hasP48)
        readonly property bool isP48On: Boolean(strip.hw && strip.hw.p48)
        readonly property bool hasHiz: Boolean(strip.hw && strip.hw.hasHiz)
        readonly property bool isHizOn: Boolean(strip.hw && strip.hw.hiz)
        readonly property string stripLabel: String(strip.name || sKey)
        readonly property string stripSubLabel: {
            var std = String(strip.standardName || "").trim()
            var lbl = String(strip.name || "").trim()
            if (std === "" || std === lbl)
                return ""
            return std
        }
        readonly property bool hasBalance: isOut && Boolean(strip.hw && strip.hw.hasBalance)
        readonly property bool hasDspActive: Boolean(strip.eqOn || strip.dynOn || strip.roomOn)
        readonly property bool isDrawerOpen: root.drawerKey === sKey
        readonly property real panVal: isOut
                                       ? ((strip.hw && strip.hw.balance !== undefined) ? Number(strip.hw.balance) / 100.0 : 0.0)
                                       : ((strip.pan !== undefined) ? Number(strip.pan) : 0.0)
        readonly property int meterChanIdx: (strip.channels && strip.channels.length > 0)
                                            ? Number(strip.channels[0])
                                            : (isOut ? sIdx * 2 : sIdx)
        readonly property color stripAccent: isSubmix ? root.colAmber : root.colBone

        width: root.dp(90)
        radius: root.dp(10)
        color: isFocused && !isOut
               ? Qt.rgba(217 / 255, 167 / 255, 74 / 255, 0.07)
               : (stripHover.containsMouse ? root.colGlassStripHover : root.colGlassStrip)
        border.width: 1
        border.color: isSubmix
                      ? root.colAmber
                      : (isFocused ? root.colHairAmber : (stripHover.containsMouse ? root.colHairStrong : root.colHair))

        Behavior on border.color { ColorAnimation { duration: 100 } }
        Behavior on color { ColorAnimation { duration: 100 } }

        // Background click to focus / select submix, right-click for StripContextMenu
        MouseArea {
            id: stripHover
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: (mouse) => {
                if (mouse.button === Qt.RightButton) {
                    stripCtxMenu.openFor(gs.strip)
                    return
                }
                root.callStore("focusStrip", [gs.sKey])
                if (gs.isOut)
                    root.callStore("selectSubmix", [gs.sIdx])
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: root.dp(6)
            anchors.rightMargin: root.dp(6)
            anchors.topMargin: root.dp(6)
            anchors.bottomMargin: root.dp(5)
            spacing: root.dp(3)

            // Strip Name + optional HW subtitle (hidden when identical to name)
            Column {
                Layout.fillWidth: true
                spacing: 0

                Text {
                    width: parent.width
                    text: gs.stripLabel
                    color: gs.isSubmix ? root.colAmber : root.colBone
                    font.family: ThemeTokens.fontUi
                    font.pixelSize: root.dp(10)
                    font.weight: Font.DemiBold
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                }

                Text {
                    width: parent.width
                    visible: gs.stripSubLabel !== ""
                    text: gs.stripSubLabel
                    color: root.colBone45
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: root.dp(8)
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                }
            }

            // Circular bone-arc Pan Dial (GpuRotaryDial ghost_pan)
            Row {
                Layout.alignment: Qt.AlignHCenter
                spacing: root.dp(4)
                opacity: (!gs.isOut || gs.hasBalance) ? 1.0 : 0.35

                Item {
                    width: root.dp(28)
                    height: root.dp(28)

                    GpuRotaryDial {
                        id: panDial
                        anchors.fill: parent
                        styleName: "ghost_pan"
                        value: gs.panVal
                        minValue: -1.0
                        maxValue: 1.0
                        defaultValue: 0.0
                        bipolar: true
                        accentColor: gs.isSubmix ? "#d9a74a" : "#e8e2d2"
                        ringColor: "#2e3132"
                        bodyTop: "#1a1e20"
                        bodyBot: "#0e1011"
                        textColor: "#d9a74a"
                        disabled: gs.isOut && !gs.hasBalance
                    }

                    MouseArea {
                        anchors.fill: parent
                        enabled: !gs.isOut || gs.hasBalance
                        hoverEnabled: true
                        preventStealing: true
                        cursorShape: Qt.SizeVerCursor
                        property real startY: 0
                        property real startVal: 0

                        onPressed: (mouse) => {
                            startY = mouse.y
                            startVal = gs.panVal
                        }
                        onPositionChanged: (mouse) => {
                            if (!pressed)
                                return
                            var sens = (mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 0.0025 : 0.011
                            var next = Math.max(-1.0, Math.min(1.0, startVal + (startY - mouse.y) * sens))
                            if (Math.abs(next) < 0.03)
                                next = 0.0
                            if (gs.isOut)
                                root.callStore("setHwBalance", [gs.sKey, Math.round(next * 100)])
                            else
                                root.callStore("setStripPan", [gs.sKey, next])
                        }
                        onDoubleClicked: {
                            if (gs.isOut)
                                root.callStore("setHwBalance", [gs.sKey, 0])
                            else
                                root.callStore("setStripPan", [gs.sKey, 0.0])
                        }
                        onWheel: (wheel) => {
                            var step = (wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) ? 0.01 : 0.05
                            var next = Math.max(-1.0, Math.min(1.0, gs.panVal + (wheel.angleDelta.y > 0 ? step : -step)))
                            if (Math.abs(next) < 0.025)
                                next = 0.0
                            if (gs.isOut)
                                root.callStore("setHwBalance", [gs.sKey, Math.round(next * 100)])
                            else
                                root.callStore("setStripPan", [gs.sKey, next])
                            wheel.accepted = true
                        }
                    }
                }

                Text {
                    width: root.dp(22)
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.formatPanShort(gs.panVal)
                    color: Math.abs(gs.panVal) < 0.02 ? root.colBone45 : root.colBone
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: root.dp(8)
                    horizontalAlignment: Text.AlignLeft
                }
            }

            // Clean scannable pills: M | S (or CUE) | DSP
            RowLayout {
                Layout.fillWidth: true
                spacing: root.dp(3)

                // Mute
                GhostMiniChip {
                    Layout.fillWidth: true
                    text: "M"
                    active: gs.isMuted || gs.isGroupMuted
                    tone: "danger"
                    onClicked: root.callStore("setStripMute", [gs.sKey, !gs.isMuted])
                }

                // Solo (inputs/playbacks) or CUE (outputs)
                GhostMiniChip {
                    Layout.fillWidth: true
                    text: gs.isOut ? "C" : "S"
                    active: gs.isOut ? gs.isCue : gs.isSolo
                    tone: "amber"
                    onClicked: {
                        if (gs.isOut)
                            root.callStore("setStripCue", [gs.sIdx, !gs.isCue])
                        else
                            root.callStore("setStripSolo", [gs.sKey, !gs.isSolo])
                    }
                }

                // Single DSP trigger
                GhostMiniChip {
                    Layout.fillWidth: true
                    text: "DSP"
                    active: gs.isDrawerOpen || gs.hasDspActive
                    tone: gs.isDrawerOpen ? "amber" : "ok"
                    onClicked: {
                        root.callStore("focusStrip", [gs.sKey])
                        root.callStore("toggleDrawer", [gs.sKey, gs.isOut ? "room" : "eq"])
                    }
                }
            }

            // Compact side-by-side 48V / HI-Z pills on mic/instrument inputs
            RowLayout {
                Layout.fillWidth: true
                visible: gs.hasP48 || gs.hasHiz
                spacing: root.dp(3)

                GhostMiniChip {
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.dp(15)
                    visible: gs.hasP48
                    text: "48V"
                    active: gs.isP48On
                    tone: "danger"
                    onClicked: root.callStore("setHwFlag", [gs.sKey, "p48", !gs.isP48On])
                }

                GhostMiniChip {
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.dp(15)
                    visible: gs.hasHiz
                    text: "HI-Z"
                    active: gs.isHizOn
                    tone: "amber"
                    onClicked: root.callStore("setHwFlag", [gs.sKey, "hiz", !gs.isHizOn])
                }
            }

            // Center Fader + Dual Pill GpuMeterBar
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: root.dp(88)
                spacing: root.dp(8)

                Item { Layout.fillWidth: true }

                FaderControl {
                    Layout.preferredWidth: root.dp(24)
                    Layout.fillHeight: true
                    orientation: "vertical"
                    capStyle: "ghost"
                    showRuler: false
                    accentColor: gs.stripAccent
                    db: gs.strip.off ? -120.0 : Number(gs.strip.db !== undefined ? gs.strip.db : 0.0)
                    mutedEff: gs.isMuted || gs.isGroupMuted
                    onDbMoved: (newDb) => root.callStore("setStripDb", [gs.sKey, newDb])
                    onResetRequested: root.callStore("setStripDb", [gs.sKey, 0.0])
                }

                Item {
                    Layout.preferredWidth: gs.strip.stereo ? root.dp(12) : root.dp(7)
                    Layout.fillHeight: true

                    GpuMeterBar {
                        anchors.fill: parent
                        styleName: "ghost"
                        orientation: "vertical"
                        channels: gs.strip.stereo ? 2 : 1
                        busKind: gs.sKind
                        chanIndex: gs.meterChanIdx
                        lowColor: "#78c88c"
                        midColor: "#78c88c"
                        highColor: "#d9a74a"
                        clipColor: "#f07860"
                        bgColor: "#090b0c"
                        holdColor: "#e8e2d2"
                        showRms: root.meterRms
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.callStore("resetPeaks", [])
                    }
                }

                Item { Layout.fillWidth: true }
            }

            // Recessed mono LCD dB readout
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: root.dp(18)
                radius: root.dp(4)
                color: root.colGlassInset
                border.width: 1
                border.color: (gs.isMuted || gs.isGroupMuted) ? Qt.rgba(240 / 255, 120 / 255, 96 / 255, 0.45) : root.colHair

                Text {
                    anchors.centerIn: parent
                    text: gs.strip.dbText || ThemeTokens.formatDb(gs.strip.off ? -120.0 : Number(gs.strip.db))
                    color: (gs.isMuted || gs.isGroupMuted) ? root.colDanger : root.colBone70
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: root.dp(9)
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onDoubleClicked: root.callStore("setStripDb", [gs.sKey, 0.0])
                }
            }
        }
    }

    component GhostMiniChip: Rectangle {
        id: mChip
        property string text: ""
        property bool active: false
        property string tone: "amber" // "amber" | "danger" | "ok"
        signal clicked()

        implicitHeight: root.dp(17)
        radius: height * 0.5
        color: active
               ? (tone === "danger" ? root.colDanger : (tone === "ok" ? root.colOkDim : root.colAmber))
               : Qt.rgba(9 / 255, 11 / 255, 12 / 255, 0.72)
        border.width: 1
        border.color: active
                      ? (tone === "danger" ? root.colDanger : (tone === "ok" ? Qt.rgba(120 / 255, 200 / 255, 140 / 255, 0.5) : root.colAmber))
                      : (mcMouse.containsMouse ? root.colHairStrong : root.colHair)

        Text {
            anchors.centerIn: parent
            text: mChip.text
            color: mChip.active
                   ? (mChip.tone === "ok" ? root.colOk : root.colVoid)
                   : (mcMouse.containsMouse ? root.colBone : root.colBone45)
            font.family: ThemeTokens.fontMono
            font.pixelSize: root.dp(8)
            font.weight: mChip.active ? Font.Bold : Font.DemiBold
        }

        MouseArea {
            id: mcMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: mChip.clicked()
        }
    }
}
