pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Item {
    id: root

    // Contract matched by Main.qml. Matrix and Analyzer use Main.qml shared overlays.
    property bool handlesMatrixView: false
    property bool handlesAnalyzerView: false
    property bool handlesRoomEqView: false

    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property var _appCtrl: (typeof appController !== "undefined") ? appController : null

    readonly property string activeViewMode: (_store && _store.viewMode) ? String(_store.viewMode) : "mixer"
    readonly property string focusedKey: (_store && _store.focusedKey) ? String(_store.focusedKey) : "in:0"
    readonly property int selectedSubmix: (_store && _store.selectedSubmix !== undefined) ? Number(_store.selectedSubmix) : 0

    readonly property var inStrips: (_store && _store.inStrips) ? _store.inStrips : []
    readonly property var playStrips: (_store && _store.playStrips) ? _store.playStrips : []
    readonly property var outStrips: (_store && _store.outStrips) ? _store.outStrips : []
    readonly property var slotsList: (_store && _store.slotsList) ? _store.slotsList : []

    readonly property var visibleInStrips: filterVisible(inStrips)
    readonly property var visiblePlayStrips: filterVisible(playStrips)
    readonly property var visibleOutStrips: filterVisible(outStrips)
    readonly property var visibleAllStrips: visibleInStrips.concat(visiblePlayStrips).concat(visibleOutStrips)

    readonly property var focusedStrip: {
        if (_store && _store.focusedStrip && _store.focusedStrip.key)
            return _store.focusedStrip
        if (visibleInStrips.length > 0)
            return visibleInStrips[0]
        if (visiblePlayStrips.length > 0)
            return visiblePlayStrips[0]
        if (visibleOutStrips.length > 0)
            return visibleOutStrips[0]
        return null
    }

    readonly property string focusedKind: (focusedStrip && focusedStrip.kind) ? String(focusedStrip.kind) : "in"
    readonly property color focusedAccent: kindColor(focusedKind)
    readonly property bool focusedIsMic: {
        if (!focusedStrip || focusedKind !== "in")
            return false
        const hw = focusedStrip.hw
        return Boolean(hw && hw.hasP48 === true)
    }
    readonly property bool focusedPhantomOn: {
        if (!focusedIsMic)
            return false
        return Boolean(focusedStrip.hw && focusedStrip.hw.p48)
    }

    readonly property real dspPct: {
        if (!_store || _store.dspLoadPct === undefined)
            return 0.0
        return Math.max(0.0, Math.min(100.0, Number(_store.dspLoadPct)))
    }
    readonly property color dspBarColor: dspPct > 80 ? ThemeTokens.danger : (dspPct > 60 ? ThemeTokens.kindOut : ThemeTokens.kindIn)
    readonly property int mainPairIdx: (_store && _store.mainPair !== undefined && _store.mainPair >= 0) ? Number(_store.mainPair) : 0
    readonly property int cuePairIdx: (_store && _store.cuePair !== undefined) ? Number(_store.cuePair) : -1
    readonly property string cueName: {
        if (cuePairIdx < 0)
            return ""
        for (let i = 0; i < outStrips.length; ++i) {
            if (outStrips[i] && Number(outStrips[i].index) === cuePairIdx)
                return String(outStrips[i].name || outStrips[i].standardName || ("Out " + (cuePairIdx + 1)))
        }
        return "Out " + (cuePairIdx + 1)
    }

    readonly property string mainHwLabel: outLabelByPair(mainPairIdx, "AN 1/2")
    readonly property string spkBHwLabel: (_store && _store.speakerBPair >= 0) ? outLabelByPair(Number(_store.speakerBPair), "AN 3/4") : "Unassigned"
    readonly property int activePhonesPairIdx: {
        if (!_store)
            return -1
        if (_store.activePhonesPair !== undefined && Number(_store.activePhonesPair) >= 0)
            return Number(_store.activePhonesPair)
        if (_store.phonesPair !== undefined && Number(_store.phonesPair) >= 0)
            return Number(_store.phonesPair)
        return -1
    }
    readonly property var phonesStripObj: {
        if (activePhonesPairIdx < 0)
            return null
        for (let i = 0; i < outStrips.length; ++i) {
            const s = outStrips[i]
            if (s && Number(s.index) === activePhonesPairIdx)
                return s
        }
        return null
    }
    readonly property string phonesHwLabel: activePhonesPairIdx >= 0 ? outLabelByPair(activePhonesPairIdx, "PH 7/8") : "Unassigned"
    readonly property real phonesDbVal: (_store && _store.phonesDb !== undefined) ? Number(_store.phonesDb) : -120.0
    readonly property string phonesDbLabel: {
        if (activePhonesPairIdx < 0)
            return "None"
        if (_store && _store.phonesDbText !== undefined && _store.phonesDbText !== "") {
            const txt = String(_store.phonesDbText)
            return (txt === "-inf" || txt === "None") ? txt : (txt + " dB")
        }
        return ThemeTokens.formatDb(phonesDbVal) + " dB"
    }
    readonly property bool phonesMuted: isMutedEff(phonesStripObj)

    property bool inspectorCollapsed: false
    property int ctxSlotIdx: -1

    function closeDrawer() {
        return false
    }

    function filterVisible(list) {
        if (!list)
            return []
        const out = []
        for (let i = 0; i < list.length; ++i) {
            const s = list[i]
            if (s && !s.hidden)
                out.push(s)
        }
        return out
    }

    function outLabelByPair(pairIdx, fallback) {
        if (pairIdx < 0)
            return fallback
        for (let i = 0; i < outStrips.length; ++i) {
            const s = outStrips[i]
            if (s && Number(s.index) === pairIdx)
                return String(s.standardName || s.name || fallback)
        }
        return fallback
    }

    function kindColor(kind) {
        if (kind === "play")
            return ThemeTokens.kindPlay
        if (kind === "out")
            return ThemeTokens.kindOut
        return ThemeTokens.kindIn
    }

    function kindLabel(kind) {
        if (kind === "play")
            return "PLAYBACK"
        if (kind === "out")
            return "OUTPUT"
        return "INPUT"
    }

    function meterChanIndex(s) {
        if (!s)
            return 0
        if (s.kind === "out")
            return Math.max(0, Number(s.index || 0) * 2)
        if (s.channels && s.channels.length > 0)
            return Math.max(0, Number(s.channels[0] || 0))
        return Math.max(0, Number(s.index || 0))
    }

    function meterChannels(s) {
        if (!s)
            return 2
        if (s.kind === "out" || s.stereo)
            return 2
        if (s.channels && s.channels.length > 1)
            return 2
        return 1
    }

    function isMutedEff(s) {
        if (!s)
            return false
        return Boolean(s.mute || s.groupMuted)
    }

    function stripPrimaryName(s) {
        if (!s)
            return ""
        const custom = String(s.name || "").trim()
        const std = String(s.standardName || "").trim()
        return custom || std
    }

    function stripSecondaryLabel(s) {
        if (!s)
            return ""
        const primary = stripPrimaryName(s)
        const std = String(s.standardName || "").trim()
        if (!std || std === primary)
            return ""
        return std
    }

    function navigateFocus(delta) {
        const list = root.visibleAllStrips
        if (!list || list.length === 0)
            return
        let curIdx = -1
        for (let i = 0; i < list.length; ++i) {
            if (list[i] && String(list[i].key) === root.focusedKey) {
                curIdx = i
                break
            }
        }
        const n = list.length
        const nextIdx = (curIdx < 0)
                        ? (delta < 0 ? n - 1 : 0)
                        : ((curIdx + delta) % n + n) % n
        const target = list[nextIdx]
        if (_store && target && target.key && typeof _store.focusStrip === "function")
            _store.focusStrip(String(target.key))
    }

    function focusAndSelect(s) {
        if (!_store || !s || !s.key)
            return
        if (typeof _store.focusStrip === "function")
            _store.focusStrip(String(s.key))
        if (s.kind === "out" && typeof _store.selectSubmix === "function")
            _store.selectSubmix(Number(s.index || 0))
    }

    function setViewMode(mode) {
        if (!_store)
            return
        if (typeof _store.setViewMode === "function")
            _store.setViewMode(mode)
        else if (_store.viewMode !== undefined)
            _store.viewMode = mode
    }

    function toggleSettings() {
        if (_appCtrl && typeof _appCtrl.toggleSettings === "function") {
            _appCtrl.toggleSettings()
        } else if (_store && _store.settingsOpen !== undefined) {
            _store.settingsOpen = !_store.settingsOpen
        }
    }

    // Studio console ground.
    Rectangle {
        anchors.fill: parent
        color: ThemeTokens.bg
    }

    // Reusable bank row with 28px vertical rotated spine and scrollable 76px focus strips.
    component BankRow: Rectangle {
        id: bankRow
        property string bankTitle: "Inputs"
        property string bankKind: "in"
        property var strips: []
        readonly property color accentCol: root.kindColor(bankKind)

        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: ThemeTokens.dp(150)
        radius: ThemeTokens.radiusLg
        color: ThemeTokens.alphaColor(ThemeTokens.panel, 0.92)
        border.width: 1
        border.color: ThemeTokens.hair
        clip: true

        RowLayout {
            anchors.fill: parent
            spacing: 0

            // 28px vertical rotated bank spine.
            Rectangle {
                Layout.preferredWidth: ThemeTokens.dp(28)
                Layout.fillHeight: true
                color: ThemeTokens.well

                Rectangle {
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.right: parent.right
                    width: 1
                    color: ThemeTokens.hair
                }

                Item {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: countLabel.top
                    anchors.topMargin: ThemeTokens.dp(8)
                    anchors.bottomMargin: ThemeTokens.dp(4)

                    Text {
                        anchors.centerIn: parent
                        text: bankRow.bankTitle.toUpperCase()
                        color: bankRow.accentCol
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(9)
                        font.weight: Font.Bold
                        font.letterSpacing: 1.4
                        rotation: -90
                    }
                }

                Text {
                    id: countLabel
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: ThemeTokens.dp(8)
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: String(bankRow.strips.length)
                    color: ThemeTokens.muted
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Medium
                }
            }

            // Horizontal scrollable strip deck.
            ListView {
                id: stripList
                Layout.fillWidth: true
                Layout.fillHeight: true
                orientation: ListView.Horizontal
                spacing: ThemeTokens.dp(5)
                clip: true
                leftMargin: ThemeTokens.dp(6)
                rightMargin: ThemeTokens.dp(6)
                topMargin: ThemeTokens.dp(5)
                bottomMargin: ThemeTokens.dp(5)
                boundsBehavior: Flickable.StopAtBounds
                model: bankRow.strips

                ScrollBar.horizontal: ScrollBar {
                    policy: stripList.contentWidth > stripList.width ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
                }

                delegate: Rectangle {
                    id: tile
                    required property var modelData
                    readonly property var stripData: modelData
                    readonly property bool isFocused: Boolean(stripData && stripData.key === root.focusedKey)
                    readonly property bool isSubmixTarget: Boolean(stripData && stripData.kind === "out" && Number(stripData.index) === root.selectedSubmix)
                    readonly property color tileAccent: bankRow.accentCol
                    readonly property bool isOut: bankRow.bankKind === "out"
                    readonly property bool mutedEff: root.isMutedEff(stripData)

                    width: ThemeTokens.dp(76)
                    height: Math.max(ThemeTokens.dp(120), stripList.height - stripList.topMargin - stripList.bottomMargin)
                    radius: ThemeTokens.radiusMd
                    color: isFocused ? ThemeTokens.bgElev : (tileHover.containsMouse ? Qt.lighter(ThemeTokens.panel, 1.12) : ThemeTokens.panel)
                    border.width: 1
                    border.color: isFocused
                                  ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.58)
                                  : (isSubmixTarget ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.36) : ThemeTokens.hair)
                    clip: true

                    Behavior on color { ColorAnimation { duration: 100 } }
                    Behavior on border.color { ColorAnimation { duration: 100 } }

                    // 3px glowing top focus bar.
                    Rectangle {
                        id: focusGlowHalo
                        visible: tile.isFocused
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: ThemeTokens.dp(9)
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: ThemeTokens.alphaColor(tile.tileAccent, 0.38) }
                            GradientStop { position: 1.0; color: "transparent" }
                        }
                    }

                    Rectangle {
                        id: focusTopBar
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: ThemeTokens.dp(3)
                        color: tile.isFocused ? tile.tileAccent : ThemeTokens.alphaColor(tile.tileAccent, 0.24)
                    }

                    // Full-tile click-to-focus and right-click menu.
                    MouseArea {
                        id: tileHover
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: (mouse) => {
                            if (mouse.button === Qt.RightButton) {
                                sharedStripCtxMenu.openFor(tile.stripData)
                            } else {
                                root.focusAndSelect(tile.stripData)
                            }
                        }
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.topMargin: ThemeTokens.dp(6)
                        anchors.leftMargin: ThemeTokens.dp(5)
                        anchors.rightMargin: ThemeTokens.dp(5)
                        anchors.bottomMargin: ThemeTokens.dp(5)
                        spacing: ThemeTokens.dp(3)

                        // Name + sub-label + tiny EQ/DYN dots (or MIX tag).
                        Column {
                            Layout.fillWidth: true
                            spacing: 1

                            Text {
                                width: parent.width
                                text: root.stripPrimaryName(tile.stripData)
                                color: tile.isFocused ? ThemeTokens.text : ThemeTokens.soft
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }

                            RowLayout {
                                width: parent.width
                                height: ThemeTokens.dp(11)
                                spacing: ThemeTokens.dp(2)

                                Text {
                                    readonly property string subLabel: root.stripSecondaryLabel(tile.stripData)
                                    Layout.fillWidth: true
                                    visible: subLabel.length > 0
                                    text: subLabel
                                    color: ThemeTokens.muted
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    elide: Text.ElideRight
                                }

                                Item {
                                    Layout.fillWidth: true
                                    visible: root.stripSecondaryLabel(tile.stripData).length === 0
                                }

                                Rectangle {
                                    visible: tile.isSubmixTarget
                                    color: ThemeTokens.accent
                                    radius: ThemeTokens.dp(2)
                                    implicitWidth: mixTagText.implicitWidth + ThemeTokens.dp(4)
                                    implicitHeight: ThemeTokens.dp(10)

                                    Text {
                                        id: mixTagText
                                        anchors.centerIn: parent
                                        text: "MIX"
                                        color: ThemeTokens.accentInk
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(7)
                                        font.weight: Font.Bold
                                    }
                                }

                                Row {
                                    visible: !tile.isOut
                                    spacing: ThemeTokens.dp(2)

                                    Rectangle {
                                        width: ThemeTokens.dp(4)
                                        height: width
                                        radius: width / 2
                                        color: (tile.stripData && tile.stripData.eqOn) ? tile.tileAccent : ThemeTokens.hairStrong
                                    }
                                    Rectangle {
                                        width: ThemeTokens.dp(4)
                                        height: width
                                        radius: width / 2
                                        color: (tile.stripData && tile.stripData.dynOn) ? tile.tileAccent : ThemeTokens.hairStrong
                                    }
                                }
                            }
                        }

                        // Compact pan bar on inputs and playbacks.
                        PanBarControl {
                            visible: !tile.isOut
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(14)
                            pan: tile.stripData && tile.stripData.pan !== undefined ? Number(tile.stripData.pan) : 0.0
                            accentColor: tile.tileAccent
                            showLabel: false
                            onPanMoved: (newPan) => {
                                if (root._store && tile.stripData)
                                    root._store.setStripPan(String(tile.stripData.key), newPan)
                            }
                            onResetRequested: {
                                if (root._store && tile.stripData)
                                    root._store.setStripPan(String(tile.stripData.key), 0.0)
                            }
                        }

                        // Subtle spacer for outputs to keep fader bottoms aligned.
                        Item {
                            visible: tile.isOut
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(14)
                        }

                        // Slim M | S (or M | CUE) chips.
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(3)

                            ChipButton {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(18)
                                text: "M"
                                compact: true
                                tone: "mute"
                                fontPixelSize: ThemeTokens.dp(8)
                                checked: tile.mutedEff
                                onClicked: {
                                    if (root._store && tile.stripData)
                                        root._store.setStripMute(String(tile.stripData.key), !Boolean(tile.stripData.mute))
                                }
                            }

                            ChipButton {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(18)
                                text: tile.isOut ? "CUE" : "S"
                                compact: true
                                tone: "solo"
                                fontPixelSize: ThemeTokens.dp(8)
                                checked: tile.isOut
                                         ? Boolean(tile.stripData && tile.stripData.isCue)
                                         : Boolean(tile.stripData && tile.stripData.solo)
                                onClicked: {
                                    if (!root._store || !tile.stripData)
                                        return
                                    if (tile.isOut)
                                        root._store.setStripCue(Number(tile.stripData.index), !Boolean(tile.stripData.isCue))
                                    else
                                        root._store.setStripSolo(String(tile.stripData.key), !Boolean(tile.stripData.solo))
                                }
                            }
                        }

                        // Fader + dual GPU meter well.
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: ThemeTokens.dp(56)
                            spacing: ThemeTokens.dp(4)

                            FaderControl {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                orientation: "vertical"
                                capStyle: "focus"
                                showRuler: false
                                handleResetExternally: true
                                accentColor: tile.tileAccent
                                mutedEff: tile.mutedEff
                                db: tile.stripData && tile.stripData.db !== undefined ? Number(tile.stripData.db) : -120.0
                                onDbMoved: (newDb) => {
                                    if (root._store && tile.stripData)
                                        root._store.setStripDb(String(tile.stripData.key), newDb)
                                }
                                onResetRequested: {
                                    if (root._store && tile.stripData)
                                        root._store.setStripDb(String(tile.stripData.key), 0.0)
                                }
                            }

                            GpuMeterBar {
                                Layout.preferredWidth: ThemeTokens.dp(14)
                                Layout.fillHeight: true
                                channels: root.meterChannels(tile.stripData)
                                orientation: "vertical"
                                styleName: "focus"
                                busKind: bankRow.bankKind
                                chanIndex: root.meterChanIndex(tile.stripData)
                                lowColor: String(ThemeTokens.meterLow)
                                midColor: String(ThemeTokens.meterMid)
                                highColor: String(ThemeTokens.meterHigh)
                                clipColor: String(ThemeTokens.meterClip)
                                bgColor: String(ThemeTokens.meterBg)
                                holdColor: String(ThemeTokens.text)
                                showRms: root._store ? Boolean(root._store.meterRms) : true
                            }
                        }

                        // Recessed dB LCD.
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(18)
                            radius: ThemeTokens.dp(3)
                            color: ThemeTokens.well
                            border.width: 1
                            border.color: tile.isFocused ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.36) : ThemeTokens.hair

                            Text {
                                anchors.centerIn: parent
                                text: ThemeTokens.formatDb(tile.stripData && tile.stripData.db !== undefined ? Number(tile.stripData.db) : -120.0)
                                color: tile.isFocused ? ThemeTokens.text : ThemeTokens.dim
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: tile.isFocused ? Font.DemiBold : Font.Normal
                            }

                            MouseArea {
                                anchors.fill: parent
                                onDoubleClicked: {
                                    if (root._store && tile.stripData)
                                        root._store.setStripDb(String(tile.stripData.key), 0.0)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Main vertical frame: 44px topbar + asymmetric split workspace.
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ================= 44px TOP CONSOLE BAR =================
        Rectangle {
            id: topBar
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(44)
            color: ThemeTokens.alphaColor(ThemeTokens.panel, 0.98)

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: ThemeTokens.hair
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(12)
                anchors.rightMargin: ThemeTokens.dp(12)
                spacing: ThemeTokens.dp(10)

                // Brand and device badge.
                Row {
                    Layout.alignment: Qt.AlignVCenter
                    spacing: ThemeTokens.dp(8)

                    Image {
                        width: ThemeTokens.dp(22)
                        height: ThemeTokens.dp(22)
                        source: "../../linuxface-mixer.svg"
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Text {
                        text: "LINUXFACE MIXER"
                        color: ThemeTokens.text
                        font.family: ThemeTokens.fontDisplay
                        font.pixelSize: ThemeTokens.dp(11)
                        font.letterSpacing: 0.6
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        radius: ThemeTokens.radiusSm
                        color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.12)
                        border.width: 1
                        border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.34)
                        implicitWidth: hwTagText.implicitWidth + ThemeTokens.dp(10)
                        implicitHeight: ThemeTokens.dp(20)

                        Text {
                            id: hwTagText
                            anchors.centerIn: parent
                            text: (root._store && root._store.deviceShortName) ? String(root._store.deviceShortName) : "RME"
                            color: ThemeTokens.accent
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                            font.weight: Font.DemiBold
                        }
                    }
                }

                Rectangle {
                    width: 1
                    Layout.preferredHeight: ThemeTokens.dp(20)
                    color: ThemeTokens.hairStrong
                }

                // Clean view tabs: Mixer | Matrix | Analyzer.
                Row {
                    Layout.alignment: Qt.AlignVCenter
                    spacing: ThemeTokens.dp(3)

                    Repeater {
                        model: [
                            { key: "mixer", label: "Mixer" },
                            { key: "matrix", label: "Matrix" },
                            { key: "analyzer", label: "Analyzer" }
                        ]
                        delegate: ChipButton {
                            required property var modelData
                            text: modelData.label
                            mono: false
                            compact: true
                            checked: root.activeViewMode === modelData.key
                            customColor: ThemeTokens.accent
                            onClicked: root.setViewMode(modelData.key)
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true
                }

                // Active submix pill.
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    radius: ThemeTokens.radiusSm
                    color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.1)
                    border.width: 1
                    border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.36)
                    implicitWidth: submixRow.implicitWidth + ThemeTokens.dp(16)
                    implicitHeight: ThemeTokens.dp(24)

                    Row {
                        id: submixRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(6)

                        Rectangle {
                            width: ThemeTokens.dp(6)
                            height: width
                            radius: width / 2
                            color: ThemeTokens.accent
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: "Submix: " + ((root._store && root._store.activeSubmixName) ? String(root._store.activeSubmixName) : "Main")
                            color: ThemeTokens.accent
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.Medium
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (root._store && typeof root._store.focusStrip === "function")
                                root._store.focusStrip("out:" + root.selectedSubmix)
                        }
                    }
                }

                // Trim gains toggle.
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    text: "TRIM"
                    compact: true
                    tone: "accent"
                    checked: Boolean(root._store && root._store.trimOn)
                    onClicked: {
                        if (root._store && typeof root._store.setTrim === "function")
                            root._store.setTrim(!Boolean(root._store.trimOn))
                    }
                }

                // Compact 1..8 Snapshot pills (left-click recall, right-click store/rename/clear).
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    radius: ThemeTokens.radiusMd
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: ThemeTokens.hair
                    implicitWidth: snapRow.implicitWidth + ThemeTokens.dp(6)
                    implicitHeight: ThemeTokens.dp(26)

                    Row {
                        id: snapRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(2)

                        Repeater {
                            model: 8
                            delegate: Rectangle {
                                id: slotPill
                                required property int index
                                readonly property var slotObj: (slotPill.index < root.slotsList.length) ? root.slotsList[slotPill.index] : null
                                readonly property bool isActive: Boolean(slotPill.slotObj && slotPill.slotObj.active)
                                readonly property bool isFilled: Boolean(slotPill.slotObj && slotPill.slotObj.filled)

                                width: ThemeTokens.dp(22)
                                height: ThemeTokens.dp(20)
                                radius: ThemeTokens.dp(4)
                                color: slotPill.isActive
                                       ? ThemeTokens.accent
                                       : (snapMouse.containsMouse ? ThemeTokens.bgElev : (slotPill.isFilled ? ThemeTokens.card : "transparent"))
                                border.width: slotPill.isFilled && !slotPill.isActive ? 1 : 0
                                border.color: ThemeTokens.hairStrong

                                Text {
                                    anchors.centerIn: parent
                                    text: String(slotPill.index + 1)
                                    color: slotPill.isActive ? ThemeTokens.accentInk : (slotPill.isFilled ? ThemeTokens.soft : ThemeTokens.muted)
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(9)
                                    font.weight: slotPill.isActive ? Font.Bold : Font.Medium
                                }

                                ToolTip.visible: snapMouse.containsMouse
                                ToolTip.delay: 400
                                ToolTip.text: (slotPill.slotObj && slotPill.slotObj.filled)
                                              ? ("Slot " + (slotPill.index + 1) + ": " + slotPill.slotObj.name + " (right-click for options)")
                                              : ("Slot " + (slotPill.index + 1) + " empty (right-click to store)")

                                MouseArea {
                                    id: snapMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onClicked: (mouse) => {
                                        if (!root._store)
                                            return
                                        if (mouse.button === Qt.RightButton) {
                                            root.ctxSlotIdx = slotPill.index
                                            slotCtxMenu.popup()
                                        } else if (typeof root._store.recallSlot === "function") {
                                            if (slotPill.slotObj && slotPill.slotObj.filled)
                                                root._store.recallSlot(slotPill.index)
                                            else
                                                root._store.storeSlot(slotPill.index, "")
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true
                }

                // Compact telemetry: rateText, clockSource, dspText + bar.
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    radius: ThemeTokens.radiusSm
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: ThemeTokens.hair
                    implicitWidth: telRow.implicitWidth + ThemeTokens.dp(14)
                    implicitHeight: ThemeTokens.dp(24)

                    Row {
                        id: telRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(8)

                        Text {
                            text: (root._store && root._store.rateText) ? String(root._store.rateText) : "48 kHz"
                            color: ThemeTokens.soft
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: (root._store && root._store.clockSource) ? String(root._store.clockSource) : "internal"
                            color: ThemeTokens.muted
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Rectangle {
                            width: ThemeTokens.dp(40)
                            height: ThemeTokens.dp(5)
                            radius: ThemeTokens.dp(2)
                            color: ThemeTokens.panel
                            anchors.verticalCenter: parent.verticalCenter

                            Rectangle {
                                anchors.left: parent.left
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: Math.round(parent.width * (root.dspPct / 100.0))
                                radius: parent.radius
                                color: root.dspBarColor
                            }
                        }

                        Text {
                            text: (root._store && root._store.dspText) ? String(root._store.dspText) : "Offline"
                            color: ThemeTokens.soft
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }

                // Reset peak hold indicators.
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    text: "Reset Peaks"
                    mono: false
                    compact: true
                    onClicked: {
                        if (root._store && typeof root._store.resetPeaks === "function")
                            root._store.resetPeaks()
                    }
                }

                // Inspector collapse/expand toggle.
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    text: root.inspectorCollapsed ? "Show DSP" : "Hide DSP"
                    mono: false
                    compact: true
                    checked: !root.inspectorCollapsed
                    tone: "accent"
                    onClicked: root.inspectorCollapsed = !root.inspectorCollapsed
                }

                // Settings button (no theme switcher, no Panels button).
                ChipButton {
                    Layout.alignment: Qt.AlignVCenter
                    text: "Settings"
                    mono: false
                    compact: true
                    onClicked: root.toggleSettings()
                }
            }
        }

        // ================= ASYMMETRIC SPLIT WORKSPACE =================
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Left: 3 compact bank rows with 28px rotated spines.
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.margins: ThemeTokens.dp(8)
                spacing: ThemeTokens.dp(6)

                BankRow {
                    bankTitle: "Inputs"
                    bankKind: "in"
                    strips: root.visibleInStrips
                }

                BankRow {
                    bankTitle: "Playback"
                    bankKind: "play"
                    strips: root.visiblePlayStrips
                }

                BankRow {
                    bankTitle: "Outputs"
                    bankKind: "out"
                    strips: root.visibleOutStrips
                }
            }

            // Center: Oversized focused channel strip (no secondary DSP duplication).
            Rectangle {
                id: focusStripPane
                Layout.preferredWidth: ThemeTokens.dp(182)
                Layout.fillHeight: true
                color: ThemeTokens.bgElev

                // Right-click anywhere on the focus strip opens the shared StripContextMenu.
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: (mouse) => {
                        if (mouse.button === Qt.RightButton && root.focusedStrip)
                            sharedStripCtxMenu.openFor(root.focusedStrip)
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 1
                    color: ThemeTokens.hairStrong
                }

                // 3px vivid top focus bar.
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: ThemeTokens.dp(3)
                    color: root.focusedAccent
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: ThemeTokens.dp(14)
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: ThemeTokens.alphaColor(root.focusedAccent, 0.25) }
                        GradientStop { position: 1.0; color: "transparent" }
                    }
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.topMargin: ThemeTokens.dp(10)
                    anchors.leftMargin: ThemeTokens.dp(12)
                    anchors.rightMargin: ThemeTokens.dp(12)
                    anchors.bottomMargin: ThemeTokens.dp(12)
                    spacing: ThemeTokens.dp(8)

                    // Header: bank badge + prev/next arrows.
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(6)

                        Rectangle {
                            radius: ThemeTokens.dp(3)
                            color: ThemeTokens.alphaColor(root.focusedAccent, 0.16)
                            border.width: 1
                            border.color: ThemeTokens.alphaColor(root.focusedAccent, 0.45)
                            implicitWidth: fKindTxt.implicitWidth + ThemeTokens.dp(8)
                            implicitHeight: ThemeTokens.dp(18)

                            Text {
                                id: fKindTxt
                                anchors.centerIn: parent
                                text: root.kindLabel(root.focusedKind)
                                color: root.focusedAccent
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(8)
                                font.weight: Font.Bold
                                font.letterSpacing: 0.6
                            }
                        }

                        Item { Layout.fillWidth: true }

                        ChipButton {
                            text: "<"
                            compact: true
                            fontPixelSize: ThemeTokens.dp(10)
                            enabledState: root.visibleAllStrips.length > 1
                            onClicked: root.navigateFocus(-1)
                        }

                        ChipButton {
                            text: ">"
                            compact: true
                            fontPixelSize: ThemeTokens.dp(10)
                            enabledState: root.visibleAllStrips.length > 1
                            onClicked: root.navigateFocus(1)
                        }
                    }

                    // Channel identity.
                    Column {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(2)

                        Text {
                            width: parent.width
                            text: root.focusedStrip ? root.stripPrimaryName(root.focusedStrip) : "No Channel"
                            color: ThemeTokens.text
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(14)
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                        }

                        Text {
                            readonly property string subTxt: root.focusedStrip ? root.stripSecondaryLabel(root.focusedStrip) : ""
                            visible: subTxt.length > 0
                            width: parent.width
                            text: subTxt
                            color: ThemeTokens.muted
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                            elide: Text.ElideRight
                        }
                    }

                    // Pan bar on inputs and playbacks.
                    PanBarControl {
                        visible: root.focusedKind !== "out"
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(20)
                        pan: (root.focusedStrip && root.focusedStrip.pan !== undefined) ? Number(root.focusedStrip.pan) : 0.0
                        accentColor: root.focusedAccent
                        showLabel: true
                        onPanMoved: (newPan) => {
                            if (root._store && root.focusedStrip)
                                root._store.setStripPan(String(root.focusedStrip.key), newPan)
                        }
                        onResetRequested: {
                            if (root._store && root.focusedStrip)
                                root._store.setStripPan(String(root.focusedStrip.key), 0.0)
                        }
                    }

                    // Primary tactile controls: M, S (or CUE on outputs), and 48V ONLY on mic preamps.
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(5)

                        ChipButton {
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(26)
                            text: "M"
                            tone: "mute"
                            led: true
                            checked: root.isMutedEff(root.focusedStrip)
                            onClicked: {
                                if (root._store && root.focusedStrip)
                                    root._store.setStripMute(String(root.focusedStrip.key), !Boolean(root.focusedStrip.mute))
                            }
                        }

                        ChipButton {
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(26)
                            text: root.focusedKind === "out" ? "CUE" : "S"
                            tone: "solo"
                            led: true
                            checked: root.focusedKind === "out"
                                     ? Boolean(root.focusedStrip && root.focusedStrip.isCue)
                                     : Boolean(root.focusedStrip && root.focusedStrip.solo)
                            onClicked: {
                                if (!root._store || !root.focusedStrip)
                                    return
                                if (root.focusedKind === "out")
                                    root._store.setStripCue(Number(root.focusedStrip.index), !Boolean(root.focusedStrip.isCue))
                                else
                                    root._store.setStripSolo(String(root.focusedStrip.key), !Boolean(root.focusedStrip.solo))
                            }
                        }

                        ChipButton {
                            visible: root.focusedIsMic
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(26)
                            text: "48V"
                            tone: "danger"
                            led: true
                            checked: root.focusedPhantomOn
                            onClicked: {
                                if (root._store && root.focusedStrip)
                                    root._store.setHwFlag(String(root.focusedStrip.key), "p48", !root.focusedPhantomOn)
                            }
                        }

                        ChipButton {
                            visible: Boolean(root.focusedStrip && root.focusedStrip.hw && root.focusedStrip.hw.hasHiz)
                            Layout.fillWidth: true
                            Layout.preferredHeight: ThemeTokens.dp(26)
                            text: "HI-Z"
                            tone: "accent"
                            led: true
                            checked: Boolean(root.focusedStrip && root.focusedStrip.hw && root.focusedStrip.hw.hiz)
                            onClicked: {
                                if (root._store && root.focusedStrip)
                                    root._store.setHwFlag(String(root.focusedStrip.key), "hiz", !Boolean(root.focusedStrip.hw && root.focusedStrip.hw.hiz))
                            }
                        }
                    }

                    // Tall focus fader + wide dual GPU meter.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: ThemeTokens.dp(180)
                        radius: ThemeTokens.radiusMd
                        color: ThemeTokens.well
                        border.width: 1
                        border.color: ThemeTokens.hair

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: ThemeTokens.dp(10)
                            spacing: ThemeTokens.dp(12)

                            FaderControl {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                orientation: "vertical"
                                capStyle: "focus"
                                showRuler: true
                                handleResetExternally: true
                                accentColor: root.focusedAccent
                                mutedEff: root.isMutedEff(root.focusedStrip)
                                db: (root.focusedStrip && root.focusedStrip.db !== undefined) ? Number(root.focusedStrip.db) : -120.0
                                onDbMoved: (newDb) => {
                                    if (root._store && root.focusedStrip)
                                        root._store.setStripDb(String(root.focusedStrip.key), newDb)
                                }
                                onResetRequested: {
                                    if (root._store && root.focusedStrip)
                                        root._store.setStripDb(String(root.focusedStrip.key), 0.0)
                                }
                            }

                            GpuMeterBar {
                                Layout.preferredWidth: ThemeTokens.dp(34)
                                Layout.fillHeight: true
                                channels: root.meterChannels(root.focusedStrip)
                                orientation: "vertical"
                                styleName: "focus"
                                busKind: root.focusedKind
                                chanIndex: root.meterChanIndex(root.focusedStrip)
                                lowColor: String(ThemeTokens.meterLow)
                                midColor: String(ThemeTokens.meterMid)
                                highColor: String(ThemeTokens.meterHigh)
                                clipColor: String(ThemeTokens.meterClip)
                                bgColor: String(ThemeTokens.meterBg)
                                holdColor: String(ThemeTokens.text)
                                showRms: root._store ? Boolean(root._store.meterRms) : true
                            }
                        }
                    }

                    // Big tabular dB LCD readout.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(40)
                        radius: ThemeTokens.radiusMd
                        color: ThemeTokens.well
                        border.width: 1
                        border.color: ThemeTokens.alphaColor(root.focusedAccent, 0.42)

                        Text {
                            anchors.centerIn: parent
                            text: ThemeTokens.formatDb(root.focusedStrip && root.focusedStrip.db !== undefined ? Number(root.focusedStrip.db) : -120.0) + " dB"
                            color: root.focusedAccent
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(19)
                            font.weight: Font.Bold
                        }

                        MouseArea {
                            anchors.fill: parent
                            onDoubleClicked: {
                                if (root._store && root.focusedStrip)
                                    root._store.setStripDb(String(root.focusedStrip.key), 0.0)
                            }
                        }
                    }
                }
            }

            // Right: Collapsible Deep DSP Inspector + Integrated Bottom Control Room Dock.
            Rectangle {
                id: inspectorColumn
                Layout.preferredWidth: root.inspectorCollapsed ? ThemeTokens.dp(32) : ThemeTokens.dp(460)
                Layout.fillHeight: true
                color: ThemeTokens.card

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 1
                    color: ThemeTokens.hairStrong
                    z: 2
                }

                // Collapsed vertical rail with click-to-expand control.
                Item {
                    id: collapsedRail
                    anchors.fill: parent
                    visible: root.inspectorCollapsed

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.inspectorCollapsed = false
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.topMargin: ThemeTokens.dp(10)
                        anchors.bottomMargin: ThemeTokens.dp(10)
                        spacing: ThemeTokens.dp(8)

                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: "<"
                            color: ThemeTokens.accent
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(12)
                            font.weight: Font.Bold
                        }

                        Item {
                            Layout.fillWidth: true
                            Layout.fillHeight: true

                            Text {
                                anchors.centerIn: parent
                                text: "DSP INSPECTOR"
                                color: ThemeTokens.dim
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.Bold
                                font.letterSpacing: 1.4
                                rotation: -90
                            }
                        }
                    }
                }

                ColumnLayout {
                    anchors.fill: parent
                    visible: !root.inspectorCollapsed
                    spacing: 0

                    DspInspectorPane {
                        id: dspInspector
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        strip: root.focusedStrip
                        radius: 0
                        border.width: 0
                        onCloseRequested: {
                            root.inspectorCollapsed = true
                        }
                    }

                    // Integrated Bottom Control Room Dock.
                    Rectangle {
                        id: crDock
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(168)
                        color: ThemeTokens.well

                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            height: 1
                            color: ThemeTokens.hairStrong
                        }

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.leftMargin: ThemeTokens.dp(12)
                            anchors.rightMargin: ThemeTokens.dp(12)
                            anchors.topMargin: ThemeTokens.dp(9)
                            anchors.bottomMargin: ThemeTokens.dp(9)
                            spacing: ThemeTokens.dp(6)

                            // Title + live stereo Main meter + big tabular dB.
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(10)

                                Text {
                                    text: "CONTROL ROOM"
                                    color: ThemeTokens.accent
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(9)
                                    font.weight: Font.Bold
                                    font.letterSpacing: 1.2
                                }

                                GpuMeterBar {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(12)
                                    channels: 2
                                    orientation: "horizontal"
                                    styleName: "focus"
                                    busKind: "main"
                                    chanIndex: root.mainPairIdx * 2
                                    lowColor: String(ThemeTokens.meterLow)
                                    midColor: String(ThemeTokens.meterMid)
                                    highColor: String(ThemeTokens.meterHigh)
                                    clipColor: String(ThemeTokens.meterClip)
                                    bgColor: String(ThemeTokens.bg)
                                    holdColor: String(ThemeTokens.text)
                                    showRms: root._store ? Boolean(root._store.meterRms) : true
                                }

                                Text {
                                    text: (root._store && root._store.mainDbText) ? (String(root._store.mainDbText) + " dB") : "0.0 dB"
                                    color: ThemeTokens.accent
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(13)
                                    font.weight: Font.Bold
                                    horizontalAlignment: Text.AlignRight
                                    Layout.preferredWidth: ThemeTokens.dp(68)
                                }
                            }

                            // Main Out horizontal fader.
                            FaderControl {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(20)
                                orientation: "horizontal"
                                capStyle: "focus"
                                showRuler: false
                                handleResetExternally: true
                                accentColor: ThemeTokens.accent
                                mutedEff: Boolean(root._store && root._store.mainMuted)
                                db: (root._store && root._store.mainDb !== undefined) ? Number(root._store.mainDb) : 0.0
                                onDbMoved: (newDb) => {
                                    if (root._store && typeof root._store.setMainDb === "function")
                                        root._store.setMainDb(newDb)
                                }
                                onResetRequested: {
                                    if (root._store && typeof root._store.setMainDb === "function")
                                        root._store.setMainDb(0.0)
                                }
                            }

                            // Phones row: label + stereo meter + mute chip + dB readout.
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(8)

                                Text {
                                    text: "PHONES"
                                    color: ThemeTokens.kindOut
                                    font.family: ThemeTokens.fontUi
                                    font.pixelSize: ThemeTokens.dp(9)
                                    font.weight: Font.Bold
                                    font.letterSpacing: 1.0
                                }

                                GpuMeterBar {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(10)
                                    channels: 2
                                    orientation: "horizontal"
                                    styleName: "focus"
                                    busKind: "out"
                                    chanIndex: root.activePhonesPairIdx >= 0 ? root.activePhonesPairIdx * 2 : 0
                                    lowColor: String(ThemeTokens.meterLow)
                                    midColor: String(ThemeTokens.meterMid)
                                    highColor: String(ThemeTokens.meterHigh)
                                    clipColor: String(ThemeTokens.meterClip)
                                    bgColor: String(ThemeTokens.bg)
                                    holdColor: String(ThemeTokens.text)
                                    showRms: root._store ? Boolean(root._store.meterRms) : true
                                }

                                ChipButton {
                                    Layout.preferredWidth: ThemeTokens.dp(22)
                                    Layout.preferredHeight: ThemeTokens.dp(18)
                                    text: "M"
                                    compact: true
                                    tone: "mute"
                                    fontPixelSize: ThemeTokens.dp(8)
                                    enabledState: root.activePhonesPairIdx >= 0
                                    checked: root.phonesMuted
                                    onClicked: {
                                        if (root._store && root.activePhonesPairIdx >= 0 && typeof root._store.setStripMute === "function")
                                            root._store.setStripMute("out:" + root.activePhonesPairIdx, !root.phonesMuted)
                                    }
                                }

                                Text {
                                    text: root.phonesDbLabel
                                    color: root.activePhonesPairIdx >= 0 ? ThemeTokens.kindOut : ThemeTokens.muted
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(11)
                                    font.weight: Font.DemiBold
                                    horizontalAlignment: Text.AlignRight
                                    Layout.preferredWidth: ThemeTokens.dp(62)
                                }
                            }

                            // Phones horizontal fader with safe -12 dB reset.
                            FaderControl {
                                Layout.fillWidth: true
                                Layout.preferredHeight: ThemeTokens.dp(20)
                                orientation: "horizontal"
                                capStyle: "focus"
                                showRuler: false
                                defaultDb: -12.0
                                handleResetExternally: true
                                enabledState: root.activePhonesPairIdx >= 0
                                accentColor: ThemeTokens.kindOut
                                mutedEff: root.phonesMuted
                                db: (root._store && root._store.phonesOff) ? -120.0 : root.phonesDbVal
                                onDbMoved: (newDb) => {
                                    if (root._store && typeof root._store.setPhonesDb === "function")
                                        root._store.setPhonesDb(newDb)
                                }
                                onResetRequested: {
                                    if (root._store && typeof root._store.setPhonesDb === "function")
                                        root._store.setPhonesDb(-12.0)
                                }
                            }

                            // Tactile Control Room pills.
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(4)

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "MUTE"
                                    compact: true
                                    tone: "mute"
                                    checked: Boolean(root._store && root._store.mainMuted)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleMainMute === "function")
                                            root._store.toggleMainMute()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "DIM"
                                    compact: true
                                    tone: "accent"
                                    checked: Boolean(root._store && root._store.dimOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleDim === "function")
                                            root._store.toggleDim()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "MONO"
                                    compact: true
                                    tone: "accent"
                                    checked: Boolean(root._store && root._store.monoOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleMono === "function")
                                            root._store.toggleMono()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "SPK B"
                                    compact: true
                                    tone: "accent"
                                    enabledState: root._store ? Boolean(root._store.speakerBAvailable) : false
                                    checked: Boolean(root._store && root._store.speakerBOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleSpeakerB === "function")
                                            root._store.toggleSpeakerB()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "TB"
                                    compact: true
                                    tone: "danger"
                                    checked: Boolean(root._store && root._store.talkbackOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleTalkback === "function")
                                            root._store.toggleTalkback()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "EXT"
                                    compact: true
                                    tone: "ok"
                                    checked: Boolean(root._store && root._store.extInOn)
                                    onClicked: {
                                        if (root._store && typeof root._store.toggleExtIn === "function")
                                            root._store.toggleExtIn()
                                    }
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(24)
                                    text: "RECALL"
                                    compact: true
                                    tone: "accent"
                                    onClicked: {
                                        if (root._store && typeof root._store.recallMain === "function")
                                            root._store.recallMain()
                                    }
                                }
                            }

                            // Hardware assignment summary and active Cue chip.
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(8)

                                Text {
                                    Layout.fillWidth: true
                                    text: "Main: " + root.mainHwLabel + " | SpkB: " + root.spkBHwLabel + " | Ph: " + root.phonesHwLabel
                                    color: ThemeTokens.muted
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    visible: root.cuePairIdx >= 0
                                    radius: ThemeTokens.dp(3)
                                    color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.16)
                                    border.width: 1
                                    border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.48)
                                    implicitWidth: cueChipTxt.implicitWidth + ThemeTokens.dp(10)
                                    implicitHeight: ThemeTokens.dp(15)

                                    Text {
                                        id: cueChipTxt
                                        anchors.centerIn: parent
                                        text: "CUE: " + root.cueName
                                        color: ThemeTokens.accent
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(8)
                                        font.weight: Font.DemiBold
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (root._store && typeof root._store.setStripCue === "function")
                                                root._store.setStripCue(root.cuePairIdx, false)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Snapshot right-click menu: Store / Rename / Clear.
    Menu {
        id: slotCtxMenu
        padding: ThemeTokens.dp(4)

        MenuItem {
            text: "Store Current Mix"
            enabled: root.ctxSlotIdx >= 0
            onTriggered: {
                if (root._store && typeof root._store.storeSlot === "function")
                    root._store.storeSlot(root.ctxSlotIdx, "")
            }
        }

        MenuItem {
            text: "Rename Slot..."
            enabled: root.ctxSlotIdx >= 0 && root.ctxSlotIdx < root.slotsList.length && Boolean(root.slotsList[root.ctxSlotIdx].filled)
            onTriggered: {
                slotRenamePopup.slotIndex = root.ctxSlotIdx
                const cur = (root.ctxSlotIdx >= 0 && root.ctxSlotIdx < root.slotsList.length) ? root.slotsList[root.ctxSlotIdx] : null
                slotRenameInput.text = (cur && cur.filled) ? String(cur.name) : ("Mix " + (root.ctxSlotIdx + 1))
                slotRenamePopup.open()
                slotRenameInput.forceActiveFocus()
                slotRenameInput.selectAll()
            }
        }

        MenuSeparator {}

        MenuItem {
            text: "Clear Slot"
            enabled: root.ctxSlotIdx >= 0 && root.ctxSlotIdx < root.slotsList.length && Boolean(root.slotsList[root.ctxSlotIdx].filled)
            onTriggered: {
                if (root._store && typeof root._store.clearSlot === "function")
                    root._store.clearSlot(root.ctxSlotIdx)
            }
        }
    }

    Popup {
        id: slotRenamePopup
        property int slotIndex: -1
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: ThemeTokens.dp(240)
        padding: ThemeTokens.dp(12)

        background: Rectangle {
            color: ThemeTokens.panel
            border.width: 1
            border.color: ThemeTokens.hairStrong
            radius: ThemeTokens.radiusMd
        }

        Column {
            width: parent.width
            spacing: ThemeTokens.dp(8)

            Text {
                text: "RENAME SNAPSHOT " + (slotRenamePopup.slotIndex + 1)
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                font.letterSpacing: 0.9
            }

            TextField {
                id: slotRenameInput
                width: parent.width
                placeholderText: "Snapshot name"
                onAccepted: {
                    if (root._store && slotRenamePopup.slotIndex >= 0 && typeof root._store.renameSlot === "function")
                        root._store.renameSlot(slotRenamePopup.slotIndex, text.trim())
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
                        if (root._store && slotRenamePopup.slotIndex >= 0 && typeof root._store.renameSlot === "function")
                            root._store.renameSlot(slotRenamePopup.slotIndex, slotRenameInput.text.trim())
                        slotRenamePopup.close()
                    }
                }
            }
        }
    }

    StripContextMenu {
        id: sharedStripCtxMenu
    }
}
