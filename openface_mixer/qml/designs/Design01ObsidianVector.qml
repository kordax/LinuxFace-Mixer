import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Item {
    id: root

    // Main.qml checks these flags to decide whether to mount shared overlays.
    readonly property bool handlesMatrixView: false
    readonly property bool handlesAnalyzerView: false
    readonly property bool handlesRoomEqView: false

    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property string activeView: (_store && _store.viewMode) ? _store.viewMode : "mixer"
    readonly property var inModel: (_store && _store.inStrips) ? _store.inStrips : []
    readonly property var playModel: (_store && _store.playStrips) ? _store.playStrips : []
    readonly property var outModel: (_store && _store.outStrips) ? _store.outStrips : []
    readonly property var allModel: (_store && _store.allStrips) ? _store.allStrips : []
    readonly property var slotsModel: (_store && _store.slotsList) ? _store.slotsList : []
    readonly property var submixItems: (_store && _store.submixList) ? _store.submixList : []
    readonly property bool storeArmed: Boolean(_store && _store.storeArmed)
    property var _lastFxSendDb: ({})
    readonly property string drawerKey: (_store && _store.drawerKey) ? _store.drawerKey : ""
    readonly property string drawerTab: (_store && _store.drawerTab) ? _store.drawerTab : "eq"
    readonly property var drawerStrip: findStripByKey(drawerKey)
    readonly property int mainPairIdx: (_store && _store.mainPair !== undefined) ? _store.mainPair : 0
    readonly property int phonesPairIdx: (_store && _store.phonesPair !== undefined) ? _store.phonesPair : -1
    readonly property bool speakerBActive: Boolean(_store && _store.speakerBOn && _store.speakerBPair >= 0)
    readonly property int monitorPairIdx: speakerBActive ? _store.speakerBPair : mainPairIdx
    readonly property var phonesStrip: (phonesPairIdx >= 0) ? findStripByKey("out:" + phonesPairIdx) : null
    readonly property bool phonesMuted: Boolean(phonesStrip && phonesStrip.mute)
    readonly property bool anySoloActive: {
        for (let i = 0; i < inModel.length; i += 1) {
            if (inModel[i] && inModel[i].solo) return true
        }
        for (let j = 0; j < playModel.length; j += 1) {
            if (playModel[j] && playModel[j].solo) return true
        }
        return false
    }
    readonly property bool anyMuteActive: {
        for (let i = 0; i < inModel.length; i += 1) {
            if (inModel[i] && inModel[i].mute) return true
        }
        for (let j = 0; j < playModel.length; j += 1) {
            if (playModel[j] && playModel[j].mute) return true
        }
        return false
    }
    readonly property real dspPct: {
        if (!_store || _store.dspLoadPct === undefined) return 0.0
        return Math.max(0.0, Math.min(100.0, Number(_store.dspLoadPct)))
    }
    readonly property string activeMonitorName: {
        var s = findStripByKey("out:" + monitorPairIdx)
        if (s && s.name) return s.name
        return speakerBActive ? "Speaker B" : "Main Out"
    }

    function closeDrawer() {
        if (_store && _store.drawerKey && _store.drawerKey !== "") {
            if (typeof _store.closeDrawer === "function") {
                _store.closeDrawer()
            } else {
                _store.drawerKey = ""
            }
            return true
        }
        return false
    }

    function findStripByKey(key) {
        if (!key || key === "") return null
        for (let i = 0; i < allModel.length; i += 1) {
            if (allModel[i] && allModel[i].key === key) return allModel[i]
        }
        return null
    }

    function countChannels(list) {
        let total = 0
        for (let i = 0; i < list.length; i += 1) {
            if (list[i] && !list[i].hidden) {
                total += (list[i].stereo ? 2 : 1)
            }
        }
        return total
    }

    function clearAllSolos() {
        if (!_store || typeof _store.setStripSolo !== "function") return
        for (let i = 0; i < inModel.length; i += 1) {
            if (inModel[i] && inModel[i].solo) _store.setStripSolo(inModel[i].key, false)
        }
        for (let j = 0; j < playModel.length; j += 1) {
            if (playModel[j] && playModel[j].solo) _store.setStripSolo(playModel[j].key, false)
        }
    }

    function clearAllMutes() {
        if (!_store || typeof _store.setStripMute !== "function") return
        for (let i = 0; i < inModel.length; i += 1) {
            if (inModel[i] && inModel[i].mute) _store.setStripMute(inModel[i].key, false)
        }
        for (let j = 0; j < playModel.length; j += 1) {
            if (playModel[j] && playModel[j].mute) _store.setStripMute(playModel[j].key, false)
        }
    }

    function visibleStrips(list) {
        let out = []
        for (let i = 0; i < list.length; i += 1) {
            if (list[i] && !list[i].hidden) out.push(list[i])
        }
        return out
    }

    function isAdatStrip(s) {
        if (!s) return false
        var g = String(s.group || "").toUpperCase().trim()
        if (g === "A" || g === "ADAT" || g.indexOf("ADAT") >= 0 || /^AD\d+$/.test(g))
            return true
        var std = String(s.standardName || "").toUpperCase().trim()
        if (std.indexOf("A ") === 0 || std.indexOf("ADAT") === 0 || /^AD\d+\b/.test(std))
            return true
        if (std === "") {
            var lbl = String(s.label || s.name || "").toUpperCase().trim()
            if (lbl.indexOf("A ") === 0 || lbl.indexOf("ADAT") === 0 || /^AD\d+\b/.test(lbl))
                return true
        }
        return false
    }

    function stripTintColor(s) {
        if (!s) return ThemeTokens.accent
        if (s.color && String(s.color).length > 0) return s.color
        if (isAdatStrip(s)) return "#9e84dc"
        return ThemeTokens.categoryTint(s)
    }

    function stripCategoryTag(s) {
        if (!s) return ""
        var g = String(s.group || "").toUpperCase().trim()
        if (s.hw && s.hw.hasP48) return "MIC"
        if (s.hw && s.hw.hasHiz) return "INST"
        if (g.indexOf("SPDIF") >= 0) return "SPDF"
        if (g.indexOf("AES") >= 0) return "AES"
        if (isAdatStrip(s)) return "ADAT"
        if (g.indexOf("PHONE") >= 0 || g === "PH" || s.isPhones) return "PH"
        if (s.isMain) return "MAIN"
        if (g === "AN" || g.indexOf("ANALOG") >= 0) return "AN"
        return g.slice(0, 4)
    }

    function stripRoleTag(s) {
        if (!s) return ""
        var role = ""
        if (s.isMain) role = "Main Out"
        else if (s.isCue) role = "Cue Bus"
        else if (s.mirror) role = "Mirror"
        else if (s.isPhones) role = "Phones"
        else if (s.hw && s.hw.hasP48) role = "Mic Pre"
        else if (s.hw && s.hw.hasHiz) role = "Hi-Z Inst"
        else if (isAdatStrip(s)) role = (s.kind === "play") ? "ADAT Ret" : "ADAT Opt"
        else {
            var g = String(s.group || "").toUpperCase().trim()
            if (g.indexOf("SPDIF") >= 0) role = (s.kind === "play") ? "S/PDIF Ret" : "S/PDIF"
            else if (g.indexOf("AES") >= 0) role = (s.kind === "play") ? "AES Ret" : "AES/EBU"
            else if (g === "PH" || g.indexOf("PHONE") >= 0) role = "Phones"
            else if (s.kind === "play") role = "DAW Ret"
            else if (s.kind === "out") role = "Analog Out"
            else if (g === "AN" || g.indexOf("ANALOG") >= 0) role = "Line In"
        }
        var cur = String(s.name || s.standardName || "").trim().toLowerCase()
        if (role !== "" && role.toLowerCase() === cur) return ""
        return role
    }

    function rememberFxSend(key, db) {
        if (!key) return
        var v = Number(db)
        if (!isFinite(v) || v <= -65.0) return
        var clamped = Math.max(-64.5, Math.min(0.0, v))
        if (_lastFxSendDb[key] === clamped) return
        var next = Object.assign({}, _lastFxSendDb)
        next[key] = clamped
        _lastFxSendDb = next
    }

    function recalledFxSendDb(key) {
        var v = (_lastFxSendDb && _lastFxSendDb[key] !== undefined) ? Number(_lastFxSendDb[key]) : -12.0
        if (!isFinite(v) || v <= -65.0) return -12.0
        return Math.max(-64.5, Math.min(0.0, v))
    }

    function cycleSubmix(step) {
        if (!_store || typeof _store.selectSubmix !== "function") return
        var list = submixItems.length > 0 ? submixItems : outModel
        if (!list || list.length === 0) return
        var curPair = (_store.selectedSubmix !== undefined) ? Number(_store.selectedSubmix) : 0
        var curIdx = -1
        for (var i = 0; i < list.length; i += 1) {
            var p = (list[i].pair !== undefined) ? Number(list[i].pair) : Number(list[i].index)
            if (p === curPair) {
                curIdx = i
                break
            }
        }
        var nextIdx = (curIdx + step + list.length) % list.length
        var nextItem = list[nextIdx]
        var nextPair = (nextItem.pair !== undefined) ? Number(nextItem.pair) : Number(nextItem.index)
        _store.selectSubmix(nextPair)
        if (typeof _store.focusStrip === "function") {
            _store.focusStrip("out:" + nextPair)
        }
    }

    // Obsidian deep studio backdrop with subtle top-left radial glow.
    Rectangle {
        anchors.fill: parent
        color: ThemeTokens.bg

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#151922" }
                GradientStop { position: 0.45; color: "#0b0d10" }
                GradientStop { position: 1.0; color: "#0b0d10" }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Top Telemetry Bar (44px)
        Rectangle {
            id: topbar
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(44)
            z: 10
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#161a21" }
                GradientStop { position: 1.0; color: "#101318" }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: "#252b35"
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(12)
                anchors.rightMargin: ThemeTokens.dp(12)
                spacing: ThemeTokens.dp(8)

                // Brand lockup: SVG + Michroma wordmark + gold HW badge.
                Row {
                    Layout.alignment: Qt.AlignVCenter
                    spacing: ThemeTokens.dp(8)

                    Image {
                        width: ThemeTokens.dp(26)
                        height: ThemeTokens.dp(26)
                        source: "../../linuxface-mixer.svg"
                        sourceSize.width: ThemeTokens.dp(52)
                        sourceSize.height: ThemeTokens.dp(52)
                        smooth: true
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Text {
                        text: "LINUXFACE MIXER"
                        color: "#eceae2"
                        font.family: ThemeTokens.fontDisplay
                        font.pixelSize: ThemeTokens.dp(11)
                        font.letterSpacing: 0.7
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        radius: ThemeTokens.dp(3)
                        color: ThemeTokens.alphaColor("#e5c279", 0.10)
                        border.width: 1
                        border.color: ThemeTokens.alphaColor("#e5c279", 0.28)
                        implicitWidth: hwText.implicitWidth + ThemeTokens.dp(12)
                        implicitHeight: ThemeTokens.dp(19)

                        Text {
                            id: hwText
                            anchors.centerIn: parent
                            text: (root._store && root._store.deviceShortName) ? root._store.deviceShortName : "UCX II"
                            color: "#e5c279"
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                            font.weight: Font.Medium
                            font.letterSpacing: 0.4
                        }
                    }

                    Rectangle {
                        width: 1
                        height: ThemeTokens.dp(22)
                        color: "#252b35"
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                // Segmented View Switcher: Mixer | Matrix | Analyzer
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    radius: ThemeTokens.dp(4)
                    color: "#0c0e12"
                    border.width: 1
                    border.color: "#252b35"
                    implicitWidth: segRow.implicitWidth + ThemeTokens.dp(4)
                    implicitHeight: ThemeTokens.dp(26)

                    Row {
                        id: segRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(2)

                        Repeater {
                            model: [
                                { key: "mixer", label: "Mixer" },
                                { key: "matrix", label: "Matrix" },
                                { key: "analyzer", label: "Analyzer" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                readonly property bool isActive: root.activeView === modelData.key
                                radius: ThemeTokens.dp(3)
                                color: isActive ? "#e5c279" : (segMouse.containsMouse ? ThemeTokens.alphaColor("#ffffff", 0.05) : "transparent")
                                implicitWidth: segLbl.implicitWidth + ThemeTokens.dp(18)
                                implicitHeight: ThemeTokens.dp(22)

                                Text {
                                    id: segLbl
                                    anchors.centerIn: parent
                                    text: modelData.label
                                    color: isActive ? "#14120e" : (segMouse.containsMouse ? "#eceae2" : "#9e9d95")
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: isActive ? Font.DemiBold : Font.Medium
                                }

                                MouseArea {
                                    id: segMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (root._store && typeof root._store.setViewMode === "function") {
                                            root._store.setViewMode(modelData.key)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Active Submix Pill (click for chooser, wheel to cycle)
                Rectangle {
                    id: submixPill
                    Layout.alignment: Qt.AlignVCenter
                    radius: ThemeTokens.dp(4)
                    color: (submixMouse.containsMouse || submixMenu.opened)
                           ? ThemeTokens.alphaColor("#e5c279", 0.16)
                           : ThemeTokens.alphaColor("#e5c279", 0.08)
                    border.width: 1
                    border.color: (submixMouse.containsMouse || submixMenu.opened)
                                  ? "#e5c279"
                                  : ThemeTokens.alphaColor("#e5c279", 0.35)
                    implicitWidth: Math.min(ThemeTokens.dp(240), submixPillRow.implicitWidth + ThemeTokens.dp(18))
                    implicitHeight: ThemeTokens.dp(26)

                    Row {
                        id: submixPillRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(6)

                        Text {
                            text: "Submix"
                            color: "#9e9d95"
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(10)
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: (root._store && root._store.activeSubmixName) ? root._store.activeSubmixName : "Main Out"
                            color: "#e5c279"
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: "\u25be"
                            color: ThemeTokens.alphaColor("#e5c279", 0.85)
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(9)
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    MouseArea {
                        id: submixMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            submixMenu.popup(submixPill, 0, submixPill.height + ThemeTokens.dp(2))
                        }
                        onWheel: (wheel) => {
                            if (wheel.angleDelta.y === 0) return
                            root.cycleSubmix(wheel.angleDelta.y > 0 ? -1 : 1)
                            wheel.accepted = true
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                // Live Rate / Clock / DSP Telemetry Pill
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    radius: ThemeTokens.dp(4)
                    color: "#14181f"
                    border.width: 1
                    border.color: "#252b35"
                    implicitWidth: telRow.implicitWidth + ThemeTokens.dp(18)
                    implicitHeight: ThemeTokens.dp(26)

                    Row {
                        id: telRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(8)

                        Text {
                            text: (root._store && root._store.rateText) ? root._store.rateText : "48 kHz"
                            color: "#eceae2"
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.DemiBold
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Rectangle {
                            width: 1
                            height: ThemeTokens.dp(12)
                            color: "#252b35"
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: (root._store && root._store.clockSource) ? root._store.clockSource : "internal"
                            color: "#9e9d95"
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Rectangle {
                            width: 1
                            height: ThemeTokens.dp(12)
                            color: "#252b35"
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        // Live mini DSP load bar
                        Rectangle {
                            width: ThemeTokens.dp(44)
                            height: ThemeTokens.dp(5)
                            radius: ThemeTokens.dp(3)
                            color: "#0b0d10"
                            border.width: 1
                            border.color: "#222832"
                            anchors.verticalCenter: parent.verticalCenter
                            clip: true

                            Rectangle {
                                anchors.left: parent.left
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: Math.max(0, Math.round(parent.width * (root.dspPct / 100.0)))
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: "#58c982" }
                                    GradientStop { position: 1.0; color: root.dspPct > 80 ? "#e55b50" : "#e5c279" }
                                }
                            }
                        }

                        Text {
                            text: (root._store && root._store.dspText) ? root._store.dspText : "Offline"
                            color: (root._store && root._store.engineRunning) ? "#eceae2" : "#9e9d95"
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.Medium
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }

                // Trim mode toggle
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    text: "Trim"
                    compact: true
                    mono: false
                    checked: Boolean(root._store && root._store.trimOn)
                    tone: "accent"
                    onClicked: {
                        if (root._store && typeof root._store.setTrim === "function") {
                            root._store.setTrim(!root._store.trimOn)
                        }
                    }
                }

                // Reset meter peak holds
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    text: "Reset Peaks"
                    compact: true
                    mono: false
                    tone: "accent"
                    onClicked: {
                        if (root._store && typeof root._store.resetPeaks === "function") {
                            root._store.resetPeaks()
                        }
                    }
                }

                // Active solo/mute clear indicators (only visible when active)
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    visible: root.anySoloActive
                    text: "Clr Solo"
                    compact: true
                    mono: false
                    checked: true
                    tone: "solo"
                    onClicked: root.clearAllSolos()
                }

                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    visible: root.anyMuteActive
                    text: "Clr Mute"
                    compact: true
                    mono: false
                    checked: true
                    tone: "mute"
                    onClicked: root.clearAllMutes()
                }

                // Settings gear button (opens SettingsWindow)
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    width: ThemeTokens.dp(28)
                    height: ThemeTokens.dp(26)
                    radius: ThemeTokens.dp(4)
                    color: gearMouse.containsMouse ? "#222833" : "#181c24"
                    border.width: 1
                    border.color: gearMouse.containsMouse ? "#323a47" : "#252b35"

                    Canvas {
                        id: gearIcon
                        anchors.centerIn: parent
                        width: ThemeTokens.dp(14)
                        height: ThemeTokens.dp(14)
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            var cx = width * 0.5
                            var cy = height * 0.5
                            var rOut = width * 0.44
                            var rIn = width * 0.30
                            ctx.strokeStyle = gearMouse.containsMouse ? "#e5c279" : "#9e9d95"
                            ctx.lineWidth = Math.max(1.2, width * 0.11)
                            ctx.beginPath()
                            ctx.arc(cx, cy, rIn, 0, Math.PI * 2)
                            ctx.stroke()
                            for (let t = 0; t < 8; t += 1) {
                                let a = (t / 8) * Math.PI * 2
                                ctx.beginPath()
                                ctx.moveTo(cx + Math.cos(a) * (rIn + 0.5), cy + Math.sin(a) * (rIn + 0.5))
                                ctx.lineTo(cx + Math.cos(a) * rOut, cy + Math.sin(a) * rOut)
                                ctx.stroke()
                            }
                        }
                        Connections {
                            target: gearMouse
                            function onContainsMouseChanged() { gearIcon.requestPaint() }
                        }
                    }

                    MouseArea {
                        id: gearMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (root._store) {
                                root._store.settingsOpen = true
                            }
                        }
                    }
                }
            }
        }

        // Main Workspace
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Left Console Main: 3-Row Scalable Mixer + Docked InlineDspDrawer
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.margins: ThemeTokens.dp(6)
                spacing: ThemeTokens.dp(6)

                Flickable {
                    id: deckScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    contentWidth: width
                    contentHeight: Math.max(height, ThemeTokens.dp(660))
                    interactive: contentHeight > height + 1

                    ScrollBar.vertical: ScrollBar {
                        policy: deckScroll.contentHeight > deckScroll.height + 1 ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
                        width: ThemeTokens.dp(6)
                    }

                    ColumnLayout {
                        width: deckScroll.width - (deckScroll.contentHeight > deckScroll.height + 1 ? ThemeTokens.dp(8) : 0)
                        height: deckScroll.contentHeight
                        spacing: ThemeTokens.dp(4)

                        MixerDeckRow {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: ThemeTokens.dp(216)
                            rowTitle: "Hardware Inputs"
                            rowMeta: root.countChannels(root.inModel) + " ch (" + root.visibleStrips(root.inModel).length + " strips)"
                            rowHint: "Sends to " + ((root._store && root._store.activeSubmixName) ? root._store.activeSubmixName : "Main Out")
                            stripModel: root.visibleStrips(root.inModel)
                            isOutputRow: false
                        }

                        MixerDeckRow {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: ThemeTokens.dp(216)
                            rowTitle: "Software Playback"
                            rowMeta: root.countChannels(root.playModel) + " ch (" + root.visibleStrips(root.playModel).length + " strips)"
                            rowHint: "DAW & Host Returns"
                            stripModel: root.visibleStrips(root.playModel)
                            isOutputRow: false
                        }

                        MixerDeckRow {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: ThemeTokens.dp(216)
                            rowTitle: "Hardware Outputs"
                            rowMeta: root.visibleStrips(root.outModel).length + " output pairs"
                            rowHint: "Click any output strip to select active submix"
                            stripModel: root.visibleStrips(root.outModel)
                            isOutputRow: true
                        }
                    }
                }

                // Full Channel / DSP Inspector docked cleanly beside the console deck
                DspInspectorPane {
                    id: dspDrawer
                    visible: root.drawerKey !== "" && root.drawerStrip !== null
                    Layout.fillHeight: true
                    Layout.preferredWidth: ThemeTokens.dp(372)
                    Layout.minimumWidth: ThemeTokens.dp(340)
                    strip: root.drawerStrip
                    activeTab: root.drawerTab
                    onActiveTabChanged: {
                        if (root._store && root.drawerKey !== "" && root._store.drawerTab !== activeTab) {
                            root._store.drawerTab = activeTab
                        }
                    }
                    onCloseRequested: root.closeDrawer()
                    Connections {
                        target: root
                        function onDrawerTabChanged() {
                            if (dspDrawer.activeTab !== root.drawerTab) {
                                dspDrawer.activeTab = root.drawerTab
                            }
                        }
                        function onDrawerKeyChanged() {
                            if (root.drawerKey !== "" && dspDrawer.activeTab !== root.drawerTab) {
                                dspDrawer.activeTab = root.drawerTab
                            }
                        }
                    }
                }
            }

            // Right Control Room Rail (248px)
            Rectangle {
                Layout.preferredWidth: ThemeTokens.dp(248)
                Layout.minimumWidth: ThemeTokens.dp(224)
                Layout.fillHeight: true
                color: "#101318"

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 1
                    color: "#252b35"
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: ThemeTokens.dp(8)
                    spacing: ThemeTokens.dp(7)

                    // 1. Main Out / Control Room Card
                    Rectangle {
                        Layout.fillWidth: true
                        radius: ThemeTokens.dp(6)
                        color: "#13161b"
                        border.width: 1
                        border.color: "#252b35"
                        implicitHeight: crCol.implicitHeight + ThemeTokens.dp(16)

                        ColumnLayout {
                            id: crCol
                            anchors.fill: parent
                            anchors.margins: ThemeTokens.dp(8)
                            spacing: ThemeTokens.dp(6)

                            RowLayout {
                                Layout.fillWidth: true

                                Text {
                                    text: "CONTROL ROOM"
                                    color: "#9e9d95"
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.7
                                }

                                Item { Layout.fillWidth: true }

                                Text {
                                    text: root.activeMonitorName
                                    color: "#e5c279"
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(9)
                                    elide: Text.ElideRight
                                }
                            }

                            // Big Tabular Main Out Readout
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(32)
                                radius: ThemeTokens.dp(4)
                                color: "#0b0d10"
                                border.width: 1
                                border.color: "#252b35"

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: ThemeTokens.dp(8)
                                    anchors.rightMargin: ThemeTokens.dp(8)

                                    Text {
                                        text: (root._store && root._store.mainDbText) ? (root._store.mainDbText + (root._store.mainDbText === "-inf" || root._store.mainDbText === "None" ? "" : " dB")) : "-inf"
                                        color: (root._store && root._store.mainMuted) ? "#e55b50" : "#e5c279"
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(16)
                                        font.weight: Font.DemiBold
                                    }

                                    Item { Layout.fillWidth: true }

                                    Text {
                                        text: {
                                            if (root._store && root._store.mainMuted) return "MUTED"
                                            if (root._store && root._store.dimOn) return "DIM"
                                            if (root.speakerBActive) return "SPK B"
                                            return "MAIN"
                                        }
                                        color: (root._store && root._store.mainMuted) ? "#e55b50" : "#9e9d95"
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                        font.weight: Font.DemiBold
                                    }
                                }
                            }

                            // Horizontal Gold Main Fader
                            FaderControl {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(22)
                                orientation: "horizontal"
                                capStyle: "gold"
                                accentColor: "#e5c279"
                                showRuler: false
                                db: (root._store && root._store.mainDb !== undefined) ? root._store.mainDb : 0.0
                                mutedEff: Boolean(root._store && root._store.mainMuted)
                                onDbMoved: (newDb) => {
                                    if (root._store && typeof root._store.setMainDb === "function") {
                                        root._store.setMainDb(newDb)
                                    }
                                }
                            }

                            // Horizontal Main Stereo GPU Meter
                            GpuMeterBar {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(14)
                                orientation: "horizontal"
                                styleName: "obsidian"
                                channels: 2
                                busKind: root.speakerBActive ? "out" : "main"
                                chanIndex: root.speakerBActive ? (root._store.speakerBPair * 2) : 0
                                showRms: root._store ? Boolean(root._store.meterRms) : true
                                lowColor: ThemeTokens.meterLow
                                midColor: ThemeTokens.meterMid
                                highColor: ThemeTokens.meterHigh
                                clipColor: ThemeTokens.meterClip
                                bgColor: "#090b0e"
                                holdColor: "#f2f0e8"
                            }

                            // Single Main MUTE Button (not duplicated in the 2x3 grid below)
                            ChipButton {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(24)
                                text: (root._store && root._store.mainMuted) ? "MAIN MUTED" : "MUTE MAIN"
                                mono: false
                                led: true
                                tone: "mute"
                                checked: Boolean(root._store && root._store.mainMuted)
                                onClicked: {
                                    if (root._store && typeof root._store.toggleMainMute === "function") {
                                        root._store.toggleMainMute()
                                    }
                                }
                            }

                            // 2x3 Tactile Control Room Grid: DIM | MONO | SPK B | TB | EXT | RECALL
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 3
                                rowSpacing: ThemeTokens.dp(4)
                                columnSpacing: ThemeTokens.dp(4)

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(25)
                                    text: "DIM"
                                    compact: true
                                    tone: "accent"
                                    checked: Boolean(root._store && root._store.dimOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleDim === "function") root._store.toggleDim()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(25)
                                    text: "MONO"
                                    compact: true
                                    customColor: "#6aa2e8"
                                    checked: Boolean(root._store && root._store.monoOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleMono === "function") root._store.toggleMono()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(25)
                                    text: "SPK B"
                                    compact: true
                                    tone: "accent"
                                    enabledState: Boolean(root._store && root._store.speakerBAvailable)
                                    checked: Boolean(root._store && root._store.speakerBOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleSpeakerB === "function") root._store.toggleSpeakerB()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(25)
                                    text: "TB"
                                    compact: true
                                    tone: "danger"
                                    checked: Boolean(root._store && root._store.talkbackOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleTalkback === "function") root._store.toggleTalkback()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(25)
                                    text: "EXT"
                                    compact: true
                                    tone: "ok"
                                    checked: Boolean(root._store && root._store.extInOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleExtIn === "function") root._store.toggleExtIn()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(25)
                                    text: "RECALL"
                                    compact: true
                                    tone: "accent"
                                    onClicked: {
                                        if (root._store && typeof root._store.recallMain === "function") root._store.recallMain()
                                    }
                                }
                            }
                        }
                    }

                    // 2. Phones Card
                    Rectangle {
                        Layout.fillWidth: true
                        radius: ThemeTokens.dp(6)
                        color: "#13161b"
                        border.width: 1
                        border.color: "#252b35"
                        implicitHeight: phCol.implicitHeight + ThemeTokens.dp(16)

                        ColumnLayout {
                            id: phCol
                            anchors.fill: parent
                            anchors.margins: ThemeTokens.dp(8)
                            spacing: ThemeTokens.dp(5)

                            RowLayout {
                                Layout.fillWidth: true

                                Text {
                                    text: "PHONES"
                                    color: "#9e9d95"
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.7
                                }

                                Item { Layout.fillWidth: true }

                                Text {
                                    text: (root._store && root._store.phonesDbText) ? (root._store.phonesDbText + (root._store.phonesDbText === "-inf" || root._store.phonesDbText === "None" ? "" : " dB")) : "-inf"
                                    color: root.phonesMuted ? "#e55b50" : "#58c982"
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(11)
                                    font.weight: Font.DemiBold
                                }
                            }

                            FaderControl {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(18)
                                orientation: "horizontal"
                                capStyle: "obsidian"
                                accentColor: "#58c982"
                                showRuler: false
                                db: (root._store && root._store.phonesDb !== undefined) ? root._store.phonesDb : -8.0
                                mutedEff: root.phonesMuted
                                onDbMoved: (newDb) => {
                                    if (root._store && typeof root._store.setPhonesDb === "function") {
                                        root._store.setPhonesDb(newDb)
                                    }
                                }
                            }

                            GpuMeterBar {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(10)
                                orientation: "horizontal"
                                styleName: "obsidian"
                                channels: 2
                                busKind: "phones"
                                chanIndex: 0
                                showRms: root._store ? Boolean(root._store.meterRms) : true
                                lowColor: ThemeTokens.meterLow
                                midColor: ThemeTokens.meterMid
                                highColor: ThemeTokens.meterHigh
                                clipColor: ThemeTokens.meterClip
                                bgColor: "#090b0e"
                                holdColor: "#f2f0e8"
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(4)

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(22)
                                    text: "CUE"
                                    compact: true
                                    tone: "ok"
                                    enabledState: Boolean(root._store && root._store.cuePair >= 0)
                                    checked: Boolean(root._store && root._store.cuePair >= 0)
                                    onClicked: {
                                        if (root._store && root._store.cuePair >= 0 && typeof root._store.setStripCue === "function") {
                                            root._store.setStripCue(root._store.cuePair, false)
                                        }
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(22)
                                    text: root.phonesMuted ? "MUTED" : "MUTE"
                                    compact: true
                                    tone: "mute"
                                    enabledState: root.phonesPairIdx >= 0
                                    checked: root.phonesMuted
                                    onClicked: {
                                        if (root._store && root.phonesPairIdx >= 0 && typeof root._store.setStripMute === "function") {
                                            root._store.setStripMute("out:" + root.phonesPairIdx, !root.phonesMuted)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 3. Snapshots 1..8 Compact Grid (Left-click recall, Right-click store/rename/clear)
                    Rectangle {
                        Layout.fillWidth: true
                        radius: ThemeTokens.dp(6)
                        color: "#13161b"
                        border.width: 1
                        border.color: "#252b35"
                        implicitHeight: snapCol.implicitHeight + ThemeTokens.dp(16)

                        ColumnLayout {
                            id: snapCol
                            anchors.fill: parent
                            anchors.margins: ThemeTokens.dp(8)
                            spacing: ThemeTokens.dp(6)

                            RowLayout {
                                Layout.fillWidth: true

                                Text {
                                    text: "SNAPSHOTS"
                                    color: "#9e9d95"
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.7
                                }

                                Item { Layout.fillWidth: true }

                                ChipButton {
                                    text: "Store"
                                    compact: true
                                    mono: false
                                    led: true
                                    tone: root.storeArmed ? "danger" : "accent"
                                    checked: root.storeArmed
                                    Layout.preferredHeight: ThemeTokens.dp(19)
                                    onClicked: {
                                        if (root._store) {
                                            root._store.storeArmed = !root._store.storeArmed
                                        }
                                    }
                                }
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: 2
                                rowSpacing: ThemeTokens.dp(4)
                                columnSpacing: ThemeTokens.dp(4)

                                Repeater {
                                    model: root.slotsModel.length > 0 ? root.slotsModel.slice(0, 8) : [
                                        { index: 0, name: "Slot 1", filled: false, active: false },
                                        { index: 1, name: "Slot 2", filled: false, active: false },
                                        { index: 2, name: "Slot 3", filled: false, active: false },
                                        { index: 3, name: "Slot 4", filled: false, active: false },
                                        { index: 4, name: "Slot 5", filled: false, active: false },
                                        { index: 5, name: "Slot 6", filled: false, active: false },
                                        { index: 6, name: "Slot 7", filled: false, active: false },
                                        { index: 7, name: "Slot 8", filled: false, active: false }
                                    ]
                                    delegate: Rectangle {
                                        required property var modelData
                                        readonly property bool isActive: Boolean(modelData.active)
                                        readonly property bool isFilled: Boolean(modelData.filled)
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(24)
                                        radius: ThemeTokens.dp(4)
                                        color: root.storeArmed
                                               ? (snapMouse.containsMouse ? ThemeTokens.alphaColor("#e55b50", 0.24) : ThemeTokens.alphaColor("#e55b50", 0.10))
                                               : (isActive
                                                  ? ThemeTokens.alphaColor("#e5c279", 0.16)
                                                  : (snapMouse.containsMouse ? "#20252e" : "#171b23"))
                                        border.width: 1
                                        border.color: root.storeArmed
                                                      ? (snapMouse.containsMouse ? "#e55b50" : ThemeTokens.alphaColor("#e55b50", 0.55))
                                                      : (isActive
                                                         ? "#e5c279"
                                                         : (snapMouse.containsMouse ? "#323a47" : "#252b35"))

                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: ThemeTokens.dp(6)
                                            anchors.rightMargin: ThemeTokens.dp(6)
                                            spacing: ThemeTokens.dp(5)

                                            Text {
                                                text: String(modelData.index + 1)
                                                color: isActive || isFilled ? "#e5c279" : "#767671"
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(9)
                                                font.weight: Font.Bold
                                            }

                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.name || ("Slot " + (modelData.index + 1))
                                                color: isActive ? "#eceae2" : (isFilled ? "#c8c6bd" : "#767671")
                                                font.family: ThemeTokens.fontUi
                                                font.pixelSize: ThemeTokens.dp(9)
                                                elide: Text.ElideRight
                                            }
                                        }

                                        MouseArea {
                                            id: snapMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: (mouse) => {
                                                if (!root._store) return
                                                if (mouse.button === Qt.RightButton) {
                                                    slotMenu.openFor(modelData)
                                                } else if (mouse.modifiers & Qt.ShiftModifier) {
                                                    if (typeof root._store.storeSlot === "function") {
                                                        root._store.storeSlot(modelData.index, modelData.name || "")
                                                    }
                                                } else if (typeof root._store.slotClicked === "function") {
                                                    root._store.slotClicked(modelData.index)
                                                } else if (typeof root._store.recallSlot === "function") {
                                                    root._store.recallSlot(modelData.index)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 4. Compact Global FX Status Card (only when hardware supports FX)
                    Rectangle {
                        visible: Boolean(root._store && root._store.hasFx)
                        Layout.fillWidth: true
                        radius: ThemeTokens.dp(6)
                        color: "#13161b"
                        border.width: 1
                        border.color: "#252b35"
                        implicitHeight: fxCol.implicitHeight + ThemeTokens.dp(16)

                        ColumnLayout {
                            id: fxCol
                            anchors.fill: parent
                            anchors.margins: ThemeTokens.dp(8)
                            spacing: ThemeTokens.dp(5)

                            Text {
                                text: "GLOBAL FX"
                                color: "#9e9d95"
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(10)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.7
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(4)

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(22)
                                    text: "REVERB"
                                    compact: true
                                    led: true
                                    tone: "accent"
                                    checked: Boolean(root._store && root._store.globalFx && root._store.globalFx.reverb && root._store.globalFx.reverb.on)
                                    onClicked: {
                                        if (root._store && typeof root._store.setFxUnit === "function") {
                                            const cur = Boolean(root._store.globalFx && root._store.globalFx.reverb && root._store.globalFx.reverb.on)
                                            root._store.setFxUnit("reverb", "on", !cur)
                                        }
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(22)
                                    text: "ECHO"
                                    compact: true
                                    led: true
                                    tone: "accent"
                                    checked: Boolean(root._store && root._store.globalFx && root._store.globalFx.echo && root._store.globalFx.echo.on)
                                    onClicked: {
                                        if (root._store && typeof root._store.setFxUnit === "function") {
                                            const cur = Boolean(root._store.globalFx && root._store.globalFx.echo && root._store.globalFx.echo.on)
                                            root._store.setFxUnit("echo", "on", !cur)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Item { Layout.fillHeight: true }
                }
            }
        }
    }

    // Active Submix Chooser Menu
    Menu {
        id: submixMenu
        modal: false
        padding: ThemeTokens.dp(4)

        background: Rectangle {
            color: "#13161b"
            border.width: 1
            border.color: "#323a47"
            radius: ThemeTokens.dp(6)
        }

        Repeater {
            model: root.submixItems.length > 0 ? root.submixItems : root.outModel
            delegate: MenuItem {
                required property var modelData
                readonly property int itemPair: (modelData.pair !== undefined) ? Number(modelData.pair) : Number(modelData.index)
                readonly property bool isCurrent: Boolean(root._store && Number(root._store.selectedSubmix) === itemPair)
                readonly property string roleBadge: modelData.isMain ? "MAIN" : (modelData.isPhones ? "PH" : (modelData.isCue ? "CUE" : (modelData.mirror ? "MIR" : "")))
                text: String(modelData.name || ("Out " + (itemPair + 1)))
                onTriggered: {
                    if (root._store && typeof root._store.selectSubmix === "function") {
                        root._store.selectSubmix(itemPair)
                    }
                    if (root._store && typeof root._store.focusStrip === "function") {
                        root._store.focusStrip("out:" + itemPair)
                    }
                }
                contentItem: RowLayout {
                    spacing: ThemeTokens.dp(8)
                    Rectangle {
                        width: ThemeTokens.dp(6)
                        height: ThemeTokens.dp(6)
                        radius: width / 2
                        color: isCurrent ? "#e5c279" : "transparent"
                        border.width: 1
                        border.color: isCurrent ? "#e5c279" : "#4a5364"
                    }
                    Text {
                        Layout.fillWidth: true
                        text: String(modelData.name || ("Out " + (itemPair + 1)))
                        color: isCurrent ? "#e5c279" : "#eceae2"
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: isCurrent ? Font.DemiBold : Font.Normal
                        elide: Text.ElideRight
                    }
                    Text {
                        visible: roleBadge !== ""
                        text: roleBadge
                        color: isCurrent ? "#e5c279" : "#9e9d95"
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(9)
                    }
                }
            }
        }
    }

    // Reusable Channel Strip Context Menu
    StripContextMenu {
        id: stripCtxMenu
    }

    // Snapshot Right-Click Context Menu
    Menu {
        id: slotMenu
        property var slotData: null
        modal: false
        padding: ThemeTokens.dp(4)

        function openFor(data) {
            slotData = data
            popup()
        }

        MenuItem {
            text: "Store Current Mix"
            enabled: slotMenu.slotData !== null
            onTriggered: {
                if (root._store && slotMenu.slotData && typeof root._store.storeSlot === "function") {
                    root._store.storeSlot(slotMenu.slotData.index, slotMenu.slotData.name || "")
                }
            }
        }

        MenuItem {
            text: "Rename..."
            enabled: Boolean(slotMenu.slotData && slotMenu.slotData.filled)
            onTriggered: slotRenamePopup.openFor(slotMenu.slotData)
        }

        MenuSeparator {}

        MenuItem {
            text: "Clear Slot"
            enabled: Boolean(slotMenu.slotData && slotMenu.slotData.filled)
            onTriggered: {
                if (root._store && slotMenu.slotData && typeof root._store.clearSlot === "function") {
                    root._store.clearSlot(slotMenu.slotData.index)
                }
            }
        }
    }

    Popup {
        id: slotRenamePopup
        property var targetSlot: null
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: ThemeTokens.dp(230)
        padding: ThemeTokens.dp(12)

        background: Rectangle {
            color: "#13161b"
            border.width: 1
            border.color: "#323a47"
            radius: ThemeTokens.dp(6)
        }

        function openFor(slot) {
            if (!slot) return
            targetSlot = slot
            slotRenameField.text = slot.name || ("Slot " + (slot.index + 1))
            open()
            slotRenameField.forceActiveFocus()
            slotRenameField.selectAll()
        }

        Column {
            width: parent.width
            spacing: ThemeTokens.dp(8)

            Text {
                text: "RENAME SNAPSHOT"
                color: "#9e9d95"
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                font.letterSpacing: 1.0
            }

            TextField {
                id: slotRenameField
                width: parent.width
                placeholderText: "Snapshot name"
                Keys.onEscapePressed: (ev) => {
                    slotRenamePopup.close()
                    ev.accepted = true
                }
                onAccepted: {
                    var trimmed = text.trim()
                    if (trimmed !== "" && root._store && slotRenamePopup.targetSlot && typeof root._store.renameSlot === "function") {
                        root._store.renameSlot(slotRenamePopup.targetSlot.index, trimmed)
                    }
                    slotRenamePopup.close()
                }
            }

            Row {
                anchors.right: parent.right
                spacing: ThemeTokens.dp(6)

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
                        var trimmed = slotRenameField.text.trim()
                        if (trimmed !== "" && root._store && slotRenamePopup.targetSlot && typeof root._store.renameSlot === "function") {
                            root._store.renameSlot(slotRenamePopup.targetSlot.index, trimmed)
                        }
                        slotRenamePopup.close()
                    }
                }
            }
        }
    }

    // Mixer Deck Row Component
    component MixerDeckRow: Rectangle {
        id: deckRow
        property string rowTitle: ""
        property string rowMeta: ""
        property string rowHint: ""
        property var stripModel: []
        property bool isOutputRow: false

        radius: ThemeTokens.dp(6)
        color: "#13161b"
        border.width: 1
        border.color: "#252b35"
        clip: true

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // 23px dark gradient header
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(23)
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#191d25" }
                    GradientStop { position: 1.0; color: "#14181f" }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: "#252b35"
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: ThemeTokens.dp(10)
                    anchors.rightMargin: ThemeTokens.dp(10)
                    spacing: ThemeTokens.dp(8)

                    Text {
                        text: deckRow.rowTitle.toUpperCase()
                        color: "#eceae2"
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(10)
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.6
                    }

                    Text {
                        text: deckRow.rowMeta
                        color: "#9e9d95"
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(9)
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: deckRow.rowHint
                        color: "#e5c279"
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(9)
                        font.weight: Font.Medium
                        elide: Text.ElideRight
                    }
                }
            }

            // Horizontal scrollable strip rack with responsive balancing for sparse rows
            Item {
                id: stripRackHost
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.topMargin: ThemeTokens.dp(4)
                Layout.bottomMargin: ThemeTokens.dp(4)
                Layout.leftMargin: ThemeTokens.dp(6)
                Layout.rightMargin: ThemeTokens.dp(6)

                readonly property int stripCount: deckRow.stripModel ? deckRow.stripModel.length : 0
                readonly property int stripGap: ThemeTokens.dp(4)
                readonly property int naturalTotalW: {
                    var total = 0
                    if (!deckRow.stripModel) return 0
                    for (var i = 0; i < deckRow.stripModel.length; i += 1) {
                        var st = deckRow.stripModel[i] && deckRow.stripModel[i].stereo
                        total += ThemeTokens.dp(st ? 80 : 72)
                    }
                    if (stripCount > 1) total += (stripCount - 1) * stripGap
                    return total
                }
                readonly property int spareW: Math.max(0, width - naturalTotalW)
                readonly property int extraPerStrip: (stripCount > 0 && spareW > 0)
                    ? Math.floor(spareW / stripCount)
                    : 0
                readonly property int renderedTotalW: {
                    var total = 0
                    if (!deckRow.stripModel) return 0
                    for (var i = 0; i < deckRow.stripModel.length; i += 1) {
                        var st = deckRow.stripModel[i] && deckRow.stripModel[i].stereo
                        var baseW = ThemeTokens.dp(st ? 80 : 72)
                        var maxW = ThemeTokens.dp(st ? 128 : 116)
                        total += Math.min(maxW, baseW + extraPerStrip)
                    }
                    if (stripCount > 1) total += (stripCount - 1) * stripGap
                    return total
                }

                ListView {
                    id: stripList
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width, Math.max(0, stripRackHost.renderedTotalW))
                    orientation: ListView.Horizontal
                    spacing: stripRackHost.stripGap
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    flickableDirection: Flickable.HorizontalFlick
                    model: deckRow.stripModel

                    ScrollBar.horizontal: ScrollBar {
                        id: hScroll
                        policy: ScrollBar.AsNeeded
                        height: ThemeTokens.dp(5)
                        contentItem: Rectangle {
                            radius: ThemeTokens.dp(3)
                            color: hScroll.pressed ? "#3e4756" : "#2b323d"
                        }
                        background: Rectangle {
                            color: "#0d1014"
                        }
                    }

                    delegate: ObsidianStrip {
                        required property var modelData
                        height: stripList.height
                        stripData: modelData
                        isOut: deckRow.isOutputRow
                        extraWidth: stripRackHost.extraPerStrip
                    }
                }
            }
        }
    }

    // Obsidian Channel Strip Component
    component ObsidianStrip: Rectangle {
        id: strip
        property var stripData: null
        property bool isOut: false
        property int extraWidth: 0

        readonly property string sKey: (stripData && stripData.key) ? stripData.key : ""
        readonly property string sKind: (stripData && stripData.kind) ? stripData.kind : "in"
        readonly property int sIdx: (stripData && stripData.index !== undefined) ? stripData.index : 0
        readonly property string stdName: (stripData && stripData.standardName) ? String(stripData.standardName).trim() : ""
        readonly property string displayName: (stripData && stripData.name) ? String(stripData.name).trim() : ""
        readonly property bool hasCustomTitle: displayName !== "" && stdName !== "" && displayName.toLowerCase() !== stdName.toLowerCase()
        readonly property string secondaryTitle: hasCustomTitle ? stdName : root.stripRoleTag(stripData)
        readonly property bool isStereo: Boolean(stripData && stripData.stereo)
        readonly property bool isSubmix: Boolean(isOut && stripData && stripData.selected)
        readonly property bool isDrawerOpen: Boolean(root.drawerKey !== "" && root.drawerKey === sKey)
        readonly property bool isMuted: Boolean(stripData && (stripData.mute || stripData.groupMuted))
        readonly property bool isSoloed: Boolean(stripData && stripData.solo)
        readonly property bool hasP48: Boolean(stripData && stripData.hw && stripData.hw.hasP48)
        readonly property bool p48On: Boolean(stripData && stripData.hw && stripData.hw.p48)
        readonly property bool hasHiz: Boolean(stripData && stripData.hw && stripData.hw.hasHiz)
        readonly property bool hizOn: Boolean(stripData && stripData.hw && stripData.hw.hiz)
        readonly property bool settingsActive: Boolean(stripData && stripData.settingsActive)
        readonly property bool dspEngaged: Boolean(stripData && (stripData.eqOn || stripData.dynOn || stripData.roomOn))
        readonly property real fxSendDb: (stripData && stripData.fxSendDb !== undefined) ? Number(stripData.fxSendDb) : -65.0
        readonly property bool fxSendOn: Boolean(stripData && stripData.fxSendOff === false && fxSendDb > -65.0)
        readonly property bool isOff: Boolean(stripData && stripData.off)
        readonly property real sDb: (stripData && stripData.db !== undefined) ? Number(stripData.db) : 0.0
        readonly property color tintColor: root.stripTintColor(stripData)
        readonly property real tintAlpha: isSubmix ? 0.14 : 0.075

        onFxSendDbChanged: {
            if (fxSendOn) root.rememberFxSend(sKey, fxSendDb)
        }
        onSKeyChanged: {
            if (fxSendOn) root.rememberFxSend(sKey, fxSendDb)
        }
        Component.onCompleted: {
            if (fxSendOn) root.rememberFxSend(sKey, fxSendDb)
        }

        width: Math.min(ThemeTokens.dp(isStereo ? 128 : 116), ThemeTokens.dp(isStereo ? 80 : 72) + Math.max(0, extraWidth))
        radius: ThemeTokens.dp(5)
        clip: true

        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.tint("#1a1e25", ThemeTokens.alphaColor(strip.tintColor, strip.tintAlpha * 1.45)) }
            GradientStop { position: 0.45; color: Qt.tint("#1a1e25", ThemeTokens.alphaColor(strip.tintColor, strip.tintAlpha)) }
            GradientStop { position: 1.0; color: Qt.tint("#1a1e25", ThemeTokens.alphaColor(strip.tintColor, strip.tintAlpha * 0.55)) }
        }

        border.width: 1
        border.color: isSubmix
                      ? "#e5c279"
                      : (isDrawerOpen
                         ? ThemeTokens.alphaColor("#e5c279", 0.72)
                         : (stripHover.hovered
                            ? ThemeTokens.alphaColor(strip.tintColor, 0.48)
                            : ThemeTokens.alphaColor(strip.tintColor, 0.24)))

        opacity: isMuted ? 0.78 : 1.0

        HoverHandler { id: stripHover }

        // Background click handler (submix select on output + right-click context menu)
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: (mouse) => {
                if (!strip.stripData) return
                if (mouse.button === Qt.RightButton) {
                    stripCtxMenu.openFor(strip.stripData)
                } else if (root._store) {
                    if (strip.isOut && typeof root._store.selectSubmix === "function") {
                        root._store.selectSubmix(strip.sIdx)
                    } else if (typeof root._store.focusStrip === "function") {
                        root._store.focusStrip(strip.sKey)
                    }
                }
            }
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // 3px colored top accent bar (gold when active submix)
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(3)
                color: strip.isSubmix ? "#e5c279" : strip.tintColor
                opacity: strip.isSubmix ? 1.0 : 0.85
            }

            // Channel title + non-duplicate secondary HW label or role
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.minimumHeight: ThemeTokens.dp(25)
                Layout.maximumHeight: implicitHeight
                Layout.leftMargin: ThemeTokens.dp(5)
                Layout.rightMargin: ThemeTokens.dp(5)
                Layout.topMargin: ThemeTokens.dp(3)
                Layout.bottomMargin: ThemeTokens.dp(2)
                spacing: 1

                RowLayout {
                    Layout.fillWidth: true
                    spacing: ThemeTokens.dp(2)

                    Text {
                        Layout.fillWidth: true
                        text: strip.displayName !== "" ? strip.displayName : strip.stdName
                        color: "#eceae2"
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(10)
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }

                    Text {
                        text: strip.isStereo ? "ST" : "MN"
                        color: "#767671"
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(7)
                    }
                }

                Text {
                    Layout.fillWidth: true
                    visible: strip.secondaryTitle !== ""
                    text: strip.secondaryTitle
                    color: strip.hasCustomTitle ? "#9e9d95" : "#767671"
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(8)
                    elide: Text.ElideRight
                }
            }

            // Compact tactile button row: M | S (plus 48V only on mic preamps) or M | CUE on out
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.preferredHeight: ThemeTokens.dp(18)
                Layout.minimumHeight: ThemeTokens.dp(18)
                Layout.maximumHeight: ThemeTokens.dp(18)
                Layout.leftMargin: ThemeTokens.dp(4)
                Layout.rightMargin: ThemeTokens.dp(4)
                Layout.bottomMargin: ThemeTokens.dp(3)
                spacing: ThemeTokens.dp(2)

                ChipButton {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: "M"
                    compact: true
                    fontPixelSize: ThemeTokens.dp(8)
                    tone: "mute"
                    checked: strip.isMuted
                    onClicked: {
                        if (root._store && typeof root._store.setStripMute === "function") {
                            root._store.setStripMute(strip.sKey, !(strip.stripData && strip.stripData.mute))
                        }
                    }
                }

                ChipButton {
                    visible: !strip.isOut
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: "S"
                    compact: true
                    fontPixelSize: ThemeTokens.dp(8)
                    tone: "solo"
                    checked: strip.isSoloed
                    onClicked: {
                        if (root._store && typeof root._store.setStripSolo === "function") {
                            root._store.setStripSolo(strip.sKey, !strip.isSoloed)
                        }
                    }
                }

                ChipButton {
                    visible: !strip.isOut && strip.hasP48
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: "48"
                    compact: true
                    fontPixelSize: ThemeTokens.dp(8)
                    tone: "danger"
                    checked: strip.p48On
                    onClicked: {
                        if (root._store && typeof root._store.setHwFlag === "function") {
                            root._store.setHwFlag(strip.sKey, "p48", !strip.p48On)
                        }
                    }
                }

                ChipButton {
                    visible: !strip.isOut && strip.hasHiz
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: "HZ"
                    compact: true
                    fontPixelSize: ThemeTokens.dp(8)
                    tone: "accent"
                    checked: strip.hizOn
                    onClicked: {
                        if (root._store && typeof root._store.setHwFlag === "function") {
                            root._store.setHwFlag(strip.sKey, "hiz", !strip.hizOn)
                        }
                    }
                }

                ChipButton {
                    visible: strip.isOut
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: "CUE"
                    compact: true
                    fontPixelSize: ThemeTokens.dp(8)
                    tone: "ok"
                    checked: Boolean(strip.stripData && strip.stripData.isCue)
                    onClicked: {
                        if (root._store && typeof root._store.setStripCue === "function") {
                            root._store.setStripCue(strip.sIdx, !(strip.stripData && strip.stripData.isCue))
                        }
                    }
                }
            }

            // Split CH | DSP trigger on in/out strips (or level-preserving FX send on playback when supported)
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.preferredHeight: ThemeTokens.dp(18)
                Layout.minimumHeight: ThemeTokens.dp(18)
                Layout.maximumHeight: ThemeTokens.dp(18)
                Layout.leftMargin: ThemeTokens.dp(4)
                Layout.rightMargin: ThemeTokens.dp(4)
                Layout.bottomMargin: ThemeTokens.dp(2)

                RowLayout {
                    visible: strip.sKind !== "play"
                    anchors.fill: parent
                    spacing: ThemeTokens.dp(2)

                    ChipButton {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        text: "CH"
                        compact: true
                        fontPixelSize: ThemeTokens.dp(8)
                        tone: (strip.isDrawerOpen && root.drawerTab === "channel") ? "solo" : "accent"
                        led: strip.settingsActive && !(strip.isDrawerOpen && root.drawerTab === "channel")
                        checked: (strip.isDrawerOpen && root.drawerTab === "channel") || strip.settingsActive
                        onClicked: {
                            if (strip.isDrawerOpen && root.drawerTab === "channel") {
                                root.closeDrawer()
                            } else if (root._store && typeof root._store.toggleDrawer === "function") {
                                root._store.toggleDrawer(strip.sKey, "channel")
                            }
                        }
                    }

                    ChipButton {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        text: "DSP"
                        compact: true
                        fontPixelSize: ThemeTokens.dp(8)
                        tone: (strip.isDrawerOpen && root.drawerTab !== "channel") ? "solo" : "accent"
                        led: strip.dspEngaged && !(strip.isDrawerOpen && root.drawerTab !== "channel")
                        checked: (strip.isDrawerOpen && root.drawerTab !== "channel") || strip.dspEngaged
                        onClicked: {
                            if (strip.isDrawerOpen && root.drawerTab !== "channel") {
                                root.closeDrawer()
                            } else if (root._store && typeof root._store.toggleDrawer === "function") {
                                const tab = (strip.isOut && strip.stripData && strip.stripData.roomOn) ? "room" : "eq"
                                root._store.toggleDrawer(strip.sKey, tab)
                            }
                        }
                    }
                }

                ChipButton {
                    visible: strip.sKind === "play" && Boolean(root._store && root._store.hasFx)
                    anchors.fill: parent
                    text: strip.fxSendOn ? ("FX " + (strip.fxSendDb >= -0.05 ? "0" : strip.fxSendDb.toFixed(0))) : "FX Off"
                    compact: true
                    fontPixelSize: ThemeTokens.dp(8)
                    tone: "accent"
                    checked: strip.fxSendOn
                    onClicked: {
                        if (root._store && typeof root._store.setFxSend === "function") {
                            if (strip.fxSendOn) {
                                root.rememberFxSend(strip.sKey, strip.fxSendDb)
                                root._store.setFxSend(strip.sKey, -65.0)
                            } else {
                                root._store.setFxSend(strip.sKey, root.recalledFxSendDb(strip.sKey))
                            }
                        }
                    }

                    WheelHandler {
                        enabled: strip.sKind === "play" && Boolean(root._store && root._store.hasFx)
                        onWheel: (ev) => {
                            if (!root._store || typeof root._store.setFxSend !== "function") return
                            var step = (ev.modifiers & Qt.ShiftModifier) ? 0.5 : 1.0
                            var dir = ev.angleDelta.y > 0 ? 1 : -1
                            var baseDb = strip.fxSendOn ? strip.fxSendDb : root.recalledFxSendDb(strip.sKey)
                            var nextDb = Math.max(-65.0, Math.min(0.0, baseDb + dir * step))
                            if (nextDb > -65.0) root.rememberFxSend(strip.sKey, nextDb)
                            root._store.setFxSend(strip.sKey, nextDb)
                            ev.accepted = true
                        }
                    }
                }
            }

            // Inline Pan Bar (on in/play strips)
            PanBarControl {
                visible: !strip.isOut
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.preferredHeight: ThemeTokens.dp(16)
                Layout.minimumHeight: ThemeTokens.dp(16)
                Layout.maximumHeight: ThemeTokens.dp(16)
                Layout.leftMargin: ThemeTokens.dp(5)
                Layout.rightMargin: ThemeTokens.dp(5)
                Layout.bottomMargin: ThemeTokens.dp(2)
                pan: (strip.stripData && strip.stripData.pan !== undefined) ? Number(strip.stripData.pan) : 0.0
                accentColor: strip.tintColor
                showLabel: false
                onPanMoved: (newPan) => {
                    if (root._store && typeof root._store.setStripPan === "function") {
                        root._store.setStripPan(strip.sKey, newPan)
                    }
                }
            }

            // Recessed mono dB readout
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.preferredHeight: ThemeTokens.dp(17)
                Layout.minimumHeight: ThemeTokens.dp(17)
                Layout.maximumHeight: ThemeTokens.dp(17)
                Layout.leftMargin: ThemeTokens.dp(5)
                Layout.rightMargin: ThemeTokens.dp(5)
                Layout.bottomMargin: ThemeTokens.dp(3)
                radius: ThemeTokens.dp(3)
                color: "#0c0e12"
                border.width: 1
                border.color: ThemeTokens.alphaColor("#ffffff", 0.08)

                Text {
                    anchors.centerIn: parent
                    text: (strip.stripData && strip.stripData.dbText) ? (strip.isOff ? "-inf" : strip.stripData.dbText + " dB") : "0.0 dB"
                    color: strip.isOff ? "#767671" : (strip.sDb > 0.05 ? "#e5c279" : "#eceae2")
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Medium
                }
            }

            // Vertical Fader + Dual-Bar GPU Meter Body (stays paired on widened strips)
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: ThemeTokens.dp(56)
                Layout.leftMargin: ThemeTokens.dp(3)
                Layout.rightMargin: ThemeTokens.dp(4)
                Layout.bottomMargin: ThemeTokens.dp(3)

                RowLayout {
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width, ThemeTokens.dp(78))
                    spacing: ThemeTokens.dp(3)

                    FaderControl {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        orientation: "vertical"
                        capStyle: strip.isSubmix ? "gold" : "obsidian"
                        accentColor: strip.isSubmix ? "#e5c279" : strip.tintColor
                        showRuler: true
                        mutedEff: strip.isMuted
                        db: strip.sDb
                        onDbMoved: (newDb) => {
                            if (root._store && typeof root._store.setStripDb === "function") {
                                root._store.setStripDb(strip.sKey, newDb)
                            }
                        }
                    }

                    GpuMeterBar {
                        Layout.preferredWidth: ThemeTokens.dp(18)
                        Layout.fillHeight: true
                        orientation: "vertical"
                        styleName: "obsidian"
                        channels: strip.isStereo ? 2 : 1
                        busKind: strip.sKind
                        chanIndex: strip.isOut ? (strip.sIdx * 2) : strip.sIdx
                        showRms: root._store ? Boolean(root._store.meterRms) : true
                        lowColor: ThemeTokens.meterLow
                        midColor: ThemeTokens.meterMid
                        highColor: ThemeTokens.meterHigh
                        clipColor: ThemeTokens.meterClip
                        bgColor: "#090b0e"
                        holdColor: "#f2f0e8"
                    }
                }
            }

            // Bottom strip footer with group/category badges (never clipped at 100%-150%)
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.preferredHeight: Math.max(ThemeTokens.dp(20), footerRow.implicitHeight + ThemeTokens.dp(4))
                Layout.minimumHeight: Layout.preferredHeight
                Layout.maximumHeight: Layout.preferredHeight
                color: ThemeTokens.alphaColor("#080a0d", 0.65)

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 1
                    color: ThemeTokens.alphaColor("#ffffff", 0.05)
                }

                RowLayout {
                    id: footerRow
                    anchors.fill: parent
                    anchors.leftMargin: ThemeTokens.dp(5)
                    anchors.rightMargin: ThemeTokens.dp(5)
                    spacing: ThemeTokens.dp(3)

                    Rectangle {
                        visible: Boolean(strip.stripData && strip.stripData.faderGroup > 0)
                        Layout.alignment: Qt.AlignVCenter
                        radius: ThemeTokens.dp(2)
                        color: ThemeTokens.alphaColor("#6aa2e8", 0.22)
                        implicitWidth: fgTxt.implicitWidth + ThemeTokens.dp(6)
                        implicitHeight: Math.max(ThemeTokens.dp(13), fgTxt.implicitHeight + ThemeTokens.dp(2))
                        Text {
                            id: fgTxt
                            anchors.centerIn: parent
                            text: "F" + (strip.stripData ? strip.stripData.faderGroup : 0)
                            color: "#a9cefa"
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(7)
                            font.weight: Font.Bold
                        }
                    }

                    Rectangle {
                        visible: Boolean(strip.stripData && strip.stripData.muteGroup > 0)
                        Layout.alignment: Qt.AlignVCenter
                        radius: ThemeTokens.dp(2)
                        color: ThemeTokens.alphaColor("#e55b50", 0.22)
                        implicitWidth: mgTxt.implicitWidth + ThemeTokens.dp(6)
                        implicitHeight: Math.max(ThemeTokens.dp(13), mgTxt.implicitHeight + ThemeTokens.dp(2))
                        Text {
                            id: mgTxt
                            anchors.centerIn: parent
                            text: "M" + (strip.stripData ? strip.stripData.muteGroup : 0)
                            color: "#f3887f"
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(7)
                            font.weight: Font.Bold
                        }
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        id: catTxt
                        Layout.alignment: Qt.AlignVCenter
                        text: root.stripCategoryTag(strip.stripData)
                        color: strip.isSubmix ? "#e5c279" : "#9e9d95"
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(8)
                        font.weight: Font.Medium
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }
    }
}
