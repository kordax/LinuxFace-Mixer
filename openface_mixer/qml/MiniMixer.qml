import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import LinuxFace.Gpu 1.0
import "style"
import "components"

Window {
    id: miniWin

    signal openMainRequested()
    signal quitRequested()

    readonly property int shadowPad: ThemeTokens.dp(8)
    readonly property int cardWidth: ThemeTokens.dp(344)

    width: cardWidth + shadowPad * 2
    height: miniCard.implicitHeight + shadowPad * 2
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    transientParent: null
    title: "LinuxFace Mixer Mini-Mixer"
    visible: false

    property bool _everActivated: false
    property double _shownAtMs: 0

    readonly property int mainPair: store ? store.mainPair : -1
    readonly property int phonesPair: store ? store.phonesPair : -1
    readonly property int activeMainPair: {
        if (!store)
            return -1
        if (store.activeMainPair !== undefined && store.activeMainPair >= 0)
            return Number(store.activeMainPair)
        if (store.speakerBOn && store.speakerBAvailable && store.speakerBPair >= 0)
            return store.speakerBPair
        return store.mainPair
    }
    readonly property int activePhonesPair: {
        if (!store)
            return -1
        if (store.activePhonesPair !== undefined && store.activePhonesPair >= 0)
            return Number(store.activePhonesPair)
        return store.phonesPair
    }
    readonly property var mainStripObj: _findOutStrip(activeMainPair >= 0 ? activeMainPair : mainPair)
    readonly property var phonesStripObj: _findOutStrip(activePhonesPair >= 0 ? activePhonesPair : phonesPair)
    readonly property bool mainOk: activeMainPair >= 0 || mainPair >= 0
    readonly property bool phonesOk: activePhonesPair >= 0 || phonesPair >= 0
    readonly property bool mainMuted: store ? !!store.mainMuted : false
    readonly property bool phonesMuted: phonesStripObj ? !!phonesStripObj.mute : false
    readonly property string mainOutName: _outName(mainStripObj, activeMainPair, "Unassigned")
    readonly property string phonesOutName: _outName(phonesStripObj, activePhonesPair, "Unassigned")
    readonly property string mainReadout: mainOk && store ? (store.mainDbText + " dB") : "None"
    readonly property string phonesReadout: phonesOk && store ? (store.phonesDbText + " dB") : "None"
    readonly property var topInputs: (store && store.inStrips) ? store.inStrips.slice(0, 4) : []
    readonly property bool spkBAvailable: store ? !!store.speakerBAvailable : false
    readonly property real dspPct: (store && store.dspLoadPct !== undefined)
        ? Math.max(0.0, Math.min(100.0, Number(store.dspLoadPct)))
        : 0.0
    readonly property string livePillText: {
        if (!store)
            return "Offline"
        var rate = store.rateText || "- kHz"
        var dsp = store.dspText || "Offline"
        return rate + " \u00b7 " + dsp
    }
    readonly property color statusDotColor: {
        var tone = store ? String(store.statusTone || "muted") : "muted"
        if (tone === "ok")
            return ThemeTokens.ok
        if (tone === "warn")
            return ThemeTokens.warn
        if (tone === "error")
            return ThemeTokens.danger
        return ThemeTokens.muted
    }
    readonly property color dspPillBorder: {
        if (!store || !store.engineRunning)
            return ThemeTokens.hair
        if (dspPct >= 85.0)
            return ThemeTokens.alphaColor(ThemeTokens.danger, 0.55)
        if (dspPct >= 65.0)
            return ThemeTokens.alphaColor(ThemeTokens.warn, 0.52)
        return ThemeTokens.hairStrong
    }
    readonly property color dspPillTextColor: {
        if (!store || !store.engineRunning)
            return ThemeTokens.dim
        if (dspPct >= 85.0)
            return ThemeTokens.danger
        if (dspPct >= 65.0)
            return ThemeTokens.warn
        return ThemeTokens.soft
    }

    function _findOutStrip(pair) {
        if (pair < 0 || !store || !store.outStrips)
            return null
        const list = store.outStrips
        for (let i = 0; i < list.length; ++i) {
            if (list[i] && list[i].index === pair)
                return list[i]
        }
        return null
    }

    function _outName(stripObj, pair, fallbackText) {
        if (stripObj)
            return String(stripObj.name || stripObj.standardName || fallbackText)
        if (pair >= 0)
            return "Out " + (pair * 2 + 1) + "/" + (pair * 2 + 2)
        return fallbackText
    }

    function _findScreen(gx, gy) {
        const screens = Application.screens
        if (screens && screens.length > 0) {
            for (let i = 0; i < screens.length; ++i) {
                const sc = screens[i]
                if (gx >= sc.virtualX && gx < sc.virtualX + sc.width
                        && gy >= sc.virtualY && gy < sc.virtualY + sc.height) {
                    return sc
                }
            }
            return screens[0]
        }
        return null
    }

    function placeNear(gx, gy) {
        var w = miniWin.width > 0 ? miniWin.width : (miniWin.cardWidth + miniWin.shadowPad * 2)
        var h = (miniCard.implicitHeight > 0 ? (miniCard.implicitHeight + miniWin.shadowPad * 2)
                 : (miniWin.height > 0 ? miniWin.height : ThemeTokens.dp(380)))
        var margin = ThemeTokens.dp(8)
        var gap = ThemeTokens.dp(6)

        var areaX = 0
        var areaY = 0
        var areaW = Screen.desktopAvailableWidth
        var areaH = Screen.desktopAvailableHeight
        var wa = (typeof appController !== "undefined" && appController
                  && typeof appController.miniWorkArea === "function")
                 ? appController.miniWorkArea(gx, gy)
                 : null
        if (wa && wa.width > 0 && wa.height > 0) {
            areaX = Number(wa.x)
            areaY = Number(wa.y)
            areaW = Number(wa.width)
            areaH = Number(wa.height)
        } else {
            var sc = _findScreen(gx, gy)
            if (sc) {
                areaX = sc.virtualX
                areaY = sc.virtualY
                areaW = sc.width
                areaH = sc.height
            }
        }

        if (gx < 0 || gy < 0) {
            miniWin.x = Math.round(areaX + areaW - w - margin)
            miniWin.y = Math.round(areaY + areaH - h - gap)
            return
        }

        var targetX = Math.round(gx - w / 2)
        var centerY = areaY + areaH * 0.5
        var targetY = (gy >= centerY)
            ? Math.round(areaY + areaH - h - gap)
            : Math.round(areaY + gap)

        var minX = areaX + margin
        var maxX = Math.max(minX, areaX + areaW - w - margin)
        var minY = areaY + margin
        var maxY = Math.max(minY, areaY + areaH - h - gap)

        miniWin.x = Math.max(minX, Math.min(targetX, maxX))
        miniWin.y = Math.max(minY, Math.min(targetY, maxY))
    }

    Component.onCompleted: {
        miniWin.transientParent = null
        if (typeof appController !== "undefined" && appController
                && typeof appController.registerMiniWindow === "function") {
            appController.registerMiniWindow(miniWin)
        }
    }

    onActiveChanged: {
        if (miniWin.active) {
            miniWin._everActivated = true
        } else if (miniWin.visible
                   && (miniWin._everActivated || (Date.now() - miniWin._shownAtMs) > 180)) {
            miniWin.hide()
        }
    }

    function showAt(gx, gy) {
        miniWin._everActivated = false
        miniWin._shownAtMs = Date.now()
        miniWin.transientParent = null
        miniWin.placeNear(gx, gy)
        miniWin.show()
        miniWin.raise()
        miniWin.requestActivate()
    }

    function toggleAt(gx, gy) {
        if (miniWin.visible) {
            miniWin.hide()
            return
        }
        miniWin.showAt(gx, gy)
    }

    onVisibleChanged: {
        if (store && store.miniMixerOpen !== miniWin.visible)
            store.miniMixerOpen = miniWin.visible
    }

    Connections {
        target: store
        ignoreUnknownSignals: true
        function onMiniMixerOpenChanged() {
            if (!store)
                return
            if (store.miniMixerOpen && !miniWin.visible)
                miniWin.showAt(-1, -1)
            else if (!store.miniMixerOpen && miniWin.visible)
                miniWin.hide()
        }
    }

    Shortcut {
        sequence: "Escape"
        context: Qt.WindowShortcut
        onActivated: miniWin.hide()
    }

    // Clicking the transparent shadow margin outside the card also closes the popover.
    MouseArea {
        anchors.fill: parent
        onPressed: miniWin.hide()
    }

    // Separate shadow silhouette so live QCanvasPainterItem meters never render through an FBO.
    Rectangle {
        id: shadowSilhouette
        x: miniCard.x
        y: miniCard.y
        width: miniCard.width
        height: miniCard.height
        radius: miniCard.radius
        color: "#000000"
        visible: false
    }

    MultiEffect {
        anchors.fill: shadowSilhouette
        source: shadowSilhouette
        shadowEnabled: true
        shadowColor: ThemeTokens.alphaColor("#000000", 0.62)
        shadowBlur: 0.65
        shadowVerticalOffset: ThemeTokens.dp(3)
        shadowHorizontalOffset: 0
        autoPaddingEnabled: true
    }

    Rectangle {
        id: miniCard
        x: miniWin.shadowPad
        y: miniWin.shadowPad
        width: miniWin.cardWidth
        implicitHeight: contentCol.implicitHeight + ThemeTokens.dp(18)
        height: implicitHeight
        radius: ThemeTokens.radiusLg
        color: ThemeTokens.panel
        border.width: 1
        border.color: ThemeTokens.hairStrong
        clip: true

        ColumnLayout {
            id: contentCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: ThemeTokens.dp(9)
            spacing: ThemeTokens.dp(7)

            // 1. Header: icon, status dot, device short name, compact live pill
            RowLayout {
                Layout.fillWidth: true
                spacing: ThemeTokens.dp(6)

                Image {
                    source: Qt.resolvedUrl("../linuxface-mixer.svg")
                    Layout.preferredWidth: ThemeTokens.dp(18)
                    Layout.preferredHeight: ThemeTokens.dp(18)
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    mipmap: true
                }

                Item {
                    Layout.preferredWidth: ThemeTokens.dp(10)
                    Layout.preferredHeight: ThemeTokens.dp(10)

                    Rectangle {
                        anchors.centerIn: parent
                        width: ThemeTokens.dp(10)
                        height: ThemeTokens.dp(10)
                        radius: width / 2
                        color: ThemeTokens.alphaColor(miniWin.statusDotColor, 0.24)
                        visible: store && store.statusTone === "ok"
                    }

                    Rectangle {
                        anchors.centerIn: parent
                        width: ThemeTokens.dp(7)
                        height: ThemeTokens.dp(7)
                        radius: width / 2
                        color: miniWin.statusDotColor
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: store ? store.deviceShortName : "LinuxFace Mixer"
                    color: ThemeTokens.text
                    font.family: ThemeTokens.fontUi
                    font.pixelSize: ThemeTokens.dp(12)
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }

                Rectangle {
                    Layout.preferredHeight: ThemeTokens.dp(18)
                    implicitWidth: livePillTextItem.implicitWidth + ThemeTokens.dp(10)
                    radius: ThemeTokens.radiusSm
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: miniWin.dspPillBorder

                    Text {
                        id: livePillTextItem
                        anchors.centerIn: parent
                        text: miniWin.livePillText
                        color: miniWin.dspPillTextColor
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(9)
                        font.weight: Font.DemiBold
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: ThemeTokens.hair
            }

            // 2. Main Out card
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: mainCardCol.implicitHeight + ThemeTokens.dp(12)
                radius: ThemeTokens.radiusMd
                color: ThemeTokens.card
                border.width: 1
                border.color: ThemeTokens.hair

                ColumnLayout {
                    id: mainCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: ThemeTokens.dp(7)
                    spacing: ThemeTokens.dp(4)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(6)

                        Text {
                            text: (store && store.speakerBOn && store.speakerBAvailable) ? "SPK B" : "MAIN OUT"
                            color: ThemeTokens.dim
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(9)
                            font.weight: Font.Bold
                            font.letterSpacing: 0.7
                        }

                        Text {
                            Layout.fillWidth: true
                            text: miniWin.mainOutName
                            color: ThemeTokens.muted
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(9)
                            elide: Text.ElideRight
                        }

                        Text {
                            Layout.minimumWidth: ThemeTokens.dp(50)
                            text: miniWin.mainReadout
                            color: miniWin.mainMuted ? ThemeTokens.muted : ThemeTokens.text
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignRight
                        }

                        ChipButton {
                            text: "M"
                            tone: "mute"
                            compact: true
                            checked: miniWin.mainMuted
                            enabledState: miniWin.mainOk
                            Layout.preferredWidth: ThemeTokens.dp(24)
                            Layout.preferredHeight: ThemeTokens.dp(19)
                            onClicked: {
                                if (store)
                                    store.toggleMainMute()
                            }
                        }
                    }

                    GpuMeterBar {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(11)
                        busKind: "out"
                        chanIndex: miniWin.activeMainPair >= 0 ? miniWin.activeMainPair * 2 : 0
                        channels: 2
                        orientation: "horizontal"
                        styleName: ThemeTokens.meterStyle
                        lowColor: ThemeTokens.meterLow
                        midColor: ThemeTokens.meterMid
                        highColor: ThemeTokens.meterHigh
                        clipColor: ThemeTokens.meterClip
                        bgColor: ThemeTokens.meterBg
                        holdColor: ThemeTokens.text
                        showRms: store ? !!store.meterRms : true
                    }

                    FaderControl {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(21)
                        orientation: "horizontal"
                        db: store ? store.mainDb : -120.0
                        showRuler: false
                        mutedEff: miniWin.mainMuted
                        enabledState: miniWin.mainOk
                        accentColor: ThemeTokens.accent
                        handleResetExternally: true
                        onDbMoved: (newDb) => {
                            if (store)
                                store.setMainDb(newDb)
                        }
                        onResetRequested: {
                            if (store)
                                store.setMainDb(0.0)
                        }
                    }
                }
            }

            // 3. Phones card
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: phonesCardCol.implicitHeight + ThemeTokens.dp(12)
                radius: ThemeTokens.radiusMd
                color: ThemeTokens.card
                border.width: 1
                border.color: ThemeTokens.hair

                ColumnLayout {
                    id: phonesCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: ThemeTokens.dp(7)
                    spacing: ThemeTokens.dp(4)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(6)

                        Text {
                            text: "PHONES"
                            color: ThemeTokens.dim
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(9)
                            font.weight: Font.Bold
                            font.letterSpacing: 0.7
                        }

                        Text {
                            Layout.fillWidth: true
                            text: miniWin.phonesOutName
                            color: ThemeTokens.muted
                            font.family: ThemeTokens.fontUi
                            font.pixelSize: ThemeTokens.dp(9)
                            elide: Text.ElideRight
                        }

                        Text {
                            Layout.minimumWidth: ThemeTokens.dp(50)
                            text: miniWin.phonesReadout
                            color: miniWin.phonesMuted ? ThemeTokens.muted : ThemeTokens.text
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignRight
                        }

                        ChipButton {
                            text: "M"
                            tone: "mute"
                            compact: true
                            checked: miniWin.phonesMuted
                            enabledState: miniWin.phonesOk
                            Layout.preferredWidth: ThemeTokens.dp(24)
                            Layout.preferredHeight: ThemeTokens.dp(19)
                            onClicked: {
                                if (store && miniWin.phonesOk)
                                    store.setStripMute("out:" + miniWin.activePhonesPair, !miniWin.phonesMuted)
                            }
                        }
                    }

                    GpuMeterBar {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(11)
                        busKind: "out"
                        chanIndex: miniWin.activePhonesPair >= 0 ? miniWin.activePhonesPair * 2 : 2
                        channels: 2
                        orientation: "horizontal"
                        styleName: ThemeTokens.meterStyle
                        lowColor: ThemeTokens.meterLow
                        midColor: ThemeTokens.meterMid
                        highColor: ThemeTokens.meterHigh
                        clipColor: ThemeTokens.meterClip
                        bgColor: ThemeTokens.meterBg
                        holdColor: ThemeTokens.text
                        showRms: store ? !!store.meterRms : true
                    }

                    FaderControl {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(21)
                        orientation: "horizontal"
                        db: store ? store.phonesDb : -120.0
                        showRuler: false
                        mutedEff: miniWin.phonesMuted
                        enabledState: miniWin.phonesOk
                        accentColor: ThemeTokens.accentAlt
                        handleResetExternally: true
                        onDbMoved: (newDb) => {
                            if (store)
                                store.setPhonesDb(newDb)
                        }
                        onResetRequested: {
                            if (store)
                                store.setPhonesDb(0.0)
                        }
                    }
                }
            }

            // 4. Compact Control Room row
            RowLayout {
                Layout.fillWidth: true
                spacing: ThemeTokens.dp(5)

                ChipButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(22)
                    text: "Dim"
                    tone: "accent"
                    compact: true
                    led: true
                    mono: false
                    checked: store ? !!store.dimOn : false
                    enabledState: miniWin.mainOk
                    onClicked: {
                        if (store)
                            store.toggleDim()
                    }
                }

                ChipButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(22)
                    text: "Mono"
                    tone: "accent"
                    compact: true
                    led: true
                    mono: false
                    checked: store ? !!store.monoOn : false
                    enabledState: miniWin.mainOk
                    onClicked: {
                        if (store)
                            store.toggleMono()
                    }
                }

                ChipButton {
                    visible: miniWin.spkBAvailable
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(22)
                    text: "Spk B"
                    tone: "accent"
                    compact: true
                    led: true
                    mono: false
                    checked: store ? !!store.speakerBOn : false
                    enabledState: miniWin.spkBAvailable
                    onClicked: {
                        if (store)
                            store.toggleSpeakerB()
                    }
                }

                ChipButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(22)
                    text: "TB"
                    tone: "ok"
                    compact: true
                    led: true
                    mono: false
                    checked: store ? !!store.talkbackOn : false
                    onClicked: {
                        if (store)
                            store.toggleTalkback()
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: ThemeTokens.hair
            }

            // 5. Compact Input Activity strip
            ColumnLayout {
                Layout.fillWidth: true
                spacing: ThemeTokens.dp(4)
                visible: miniWin.topInputs.length > 0

                Text {
                    text: "INPUT ACTIVITY"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontUi
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Bold
                    font.letterSpacing: 0.7
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: ThemeTokens.dp(5)

                    Repeater {
                        model: miniWin.topInputs

                        delegate: Rectangle {
                            id: inTile
                            required property var modelData
                            required property int index

                            readonly property int baseChan: (modelData.channels && modelData.channels.length > 0)
                                ? modelData.channels[0]
                                : index
                            readonly property int chanCount: (modelData.channels && modelData.channels.length > 1)
                                ? 2
                                : 1

                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            implicitHeight: tileCol.implicitHeight + ThemeTokens.dp(9)
                            radius: ThemeTokens.radiusSm
                            color: ThemeTokens.card
                            border.width: 1
                            border.color: ThemeTokens.hair

                            ColumnLayout {
                                id: tileCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: ThemeTokens.dp(5)
                                spacing: ThemeTokens.dp(3)

                                Text {
                                    Layout.fillWidth: true
                                    text: String(inTile.modelData.name || inTile.modelData.standardName || ("IN " + (inTile.index + 1)))
                                    color: ThemeTokens.soft
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(9)
                                    font.weight: Font.Medium
                                    elide: Text.ElideRight
                                }

                                GpuMeterBar {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: inTile.chanCount > 1 ? ThemeTokens.dp(9) : ThemeTokens.dp(7)
                                    busKind: "in"
                                    chanIndex: inTile.baseChan
                                    channels: inTile.chanCount
                                    orientation: "horizontal"
                                    styleName: ThemeTokens.meterStyle
                                    lowColor: ThemeTokens.meterLow
                                    midColor: ThemeTokens.meterMid
                                    highColor: ThemeTokens.meterHigh
                                    clipColor: ThemeTokens.meterClip
                                    bgColor: ThemeTokens.meterBg
                                    holdColor: ThemeTokens.text
                                    showRms: store ? !!store.meterRms : true
                                }
                            }
                        }
                    }
                }
            }

            // 6. Compact Presets row (1..8)
            RowLayout {
                Layout.fillWidth: true
                spacing: ThemeTokens.dp(4)

                Text {
                    text: "PRESETS"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontUi
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Bold
                    font.letterSpacing: 0.7
                    Layout.rightMargin: ThemeTokens.dp(3)
                }

                Repeater {
                    model: (store && store.slotsList) ? store.slotsList : []

                    delegate: Rectangle {
                        id: slotTile
                        required property var modelData
                        required property int index

                        readonly property bool isFilled: !!modelData.filled
                        readonly property bool isActive: !!modelData.active
                        readonly property int slotIdx: modelData.index !== undefined ? modelData.index : index

                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.preferredHeight: ThemeTokens.dp(22)
                        radius: ThemeTokens.radiusSm
                        color: slotTile.isActive
                            ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.18)
                            : (slotMouse.containsMouse && slotTile.isFilled ? ThemeTokens.bgElev : ThemeTokens.well)
                        border.width: 1
                        border.color: slotTile.isActive
                            ? ThemeTokens.accent
                            : (slotMouse.containsMouse && slotTile.isFilled
                                ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.55)
                                : (slotTile.isFilled ? ThemeTokens.hairStrong : ThemeTokens.hair))

                        ToolTip.visible: slotMouse.containsMouse
                        ToolTip.delay: 400
                        ToolTip.text: slotTile.isFilled
                            ? ("Preset " + (slotTile.slotIdx + 1) + ": " + String(slotTile.modelData.name || ""))
                            : ("Slot " + (slotTile.slotIdx + 1) + " (empty)")

                        Text {
                            anchors.centerIn: parent
                            text: String(slotTile.slotIdx + 1)
                            color: slotTile.isActive
                                ? ThemeTokens.accent
                                : (slotTile.isFilled ? ThemeTokens.text : ThemeTokens.muted)
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                            font.weight: slotTile.isActive ? Font.Bold : Font.Medium
                        }

                        MouseArea {
                            id: slotMouse
                            anchors.fill: parent
                            enabled: slotTile.isFilled
                            hoverEnabled: true
                            cursorShape: slotTile.isFilled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: {
                                if (store)
                                    store.recallSlot(slotTile.slotIdx)
                            }
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: ThemeTokens.hair
            }

            // 7. Footer: compact Open LinuxFace Mixer button
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(24)

                Rectangle {
                    id: openBtn
                    anchors.centerIn: parent
                    width: openLabel.implicitWidth + ThemeTokens.dp(24)
                    height: ThemeTokens.dp(24)
                    radius: ThemeTokens.radiusSm
                    color: openMouse.pressed
                        ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.28)
                        : (openMouse.containsMouse
                            ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.20)
                            : ThemeTokens.alphaColor(ThemeTokens.accent, 0.12))
                    border.width: 1
                    border.color: openMouse.containsMouse
                        ? ThemeTokens.accent
                        : ThemeTokens.alphaColor(ThemeTokens.accent, 0.45)

                    Text {
                        id: openLabel
                        anchors.centerIn: parent
                        text: "Open LinuxFace Mixer"
                        color: openMouse.containsMouse ? ThemeTokens.text : ThemeTokens.accent
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(10.5)
                        font.weight: Font.DemiBold
                    }

                    MouseArea {
                        id: openMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            miniWin.hide()
                            miniWin.openMainRequested()
                        }
                    }
                }
            }
        }
    }
}
