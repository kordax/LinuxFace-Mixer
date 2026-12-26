import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Rectangle {
    id: root

    // Inform Main.qml that this design embeds Matrix and Analyzer directly.
    readonly property bool handlesMatrixView: true
    readonly property bool handlesAnalyzerView: true

    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property string activeViewMode: (_store && _store.viewMode) ? _store.viewMode : "mixer"
    readonly property string activeBank: (_store && _store.bankFilter) ? _store.bankFilter : "all"
    readonly property string activeSearch: (_store && _store.searchQuery !== undefined) ? _store.searchQuery : ""
    readonly property int selectedSubmix: (_store && _store.selectedSubmix !== undefined) ? _store.selectedSubmix : 0
    readonly property string activeDrawerKey: (_store && _store.drawerKey !== undefined) ? _store.drawerKey : ""
    readonly property string activeDrawerTab: (_store && _store.drawerTab !== undefined) ? _store.drawerTab : "eq"
    readonly property string deviceLabel: (_store && _store.deviceShortName) ? _store.deviceShortName : "UCX II"

    // Surface tones matching Prototype 08 (Horizontal Blade Rack), respecting ThemeTokens.
    readonly property color colGround: ThemeTokens.bg
    readonly property color colCmdBar: ThemeTokens.panel
    readonly property color colBlade: ThemeTokens.card
    readonly property color colBladeAlt: ThemeTokens.alphaColor(ThemeTokens.panel, 0.94)
    readonly property color colBladeHover: ThemeTokens.bgElev
    readonly property color colColHead: ThemeTokens.well
    readonly property color colRail: ThemeTokens.panel

    property int _slotMenuIndex: -1
    property int _renameSlotIndex: -1

    // Shared column geometry constants for exact header-to-blade alignment.
    readonly property int colPadX: ThemeTokens.dp(12)
    readonly property int colSpacing: ThemeTokens.dp(10)
    readonly property int colChannelW: ThemeTokens.dp(186)
    readonly property int colPanW: ThemeTokens.dp(98)
    readonly property int colActionsW: ThemeTokens.dp(170)
    readonly property int colMeterReadoutW: ThemeTokens.dp(34)
    readonly property int colFaderReadoutW: ThemeTokens.dp(42)
    readonly property int _flexAvailW: Math.max(
        ThemeTokens.dp(240),
        bladeList.width - root.colPadX * 2 - root.colChannelW - root.colPanW - root.colActionsW - root.colSpacing * 4
    )
    readonly property int colMeterW: Math.floor(root._flexAvailW * 0.44)
    readonly property int colFaderW: root._flexAvailW - root.colMeterW

    // Persistent ListModel + key lookup map so drag/revision updates never tear down delegates.
    property var _stripLookup: ({})
    property string _lastBladeSig: ""
    property int visibleBladeCount: 0
    readonly property bool storeArmed: Boolean(_store && _store.storeArmed)

    color: colGround

    // Called by Main.qml Escape shortcut.
    function closeDrawer() {
        if (_store && activeDrawerKey !== "") {
            if (typeof _store.closeDrawer === "function") {
                _store.closeDrawer()
                return true
            }
        }
        return false
    }

    function _openSettings() {
        if (root.Window.window && typeof root.Window.window.toggleSettingsWindow === "function") {
            root.Window.window.toggleSettingsWindow()
        } else if (_store && _store.settingsOpen !== undefined) {
            _store.settingsOpen = !_store.settingsOpen
        }
    }

    function _setView(mode) {
        if (!_store)
            return
        if (typeof _store.setViewMode === "function")
            _store.setViewMode(mode)
    }

    function _setBank(bank) {
        if (!_store)
            return
        if (typeof _store.setBankFilter === "function")
            _store.setBankFilter(bank)
    }

    function _setSearch(q) {
        if (!_store)
            return
        if (typeof _store.setSearchQuery === "function")
            _store.setSearchQuery(q)
    }

    function _formatClock(raw) {
        var s = String(raw || "Internal")
        if (s.length === 0)
            return "Internal"
        return s.charAt(0).toUpperCase() + s.slice(1)
    }

    function _matchesSearch(stripObj, query) {
        if (!query || query.length === 0)
            return true
        var q = query.trim().toLowerCase()
        if (q.length === 0)
            return true
        var n = String(stripObj.name || "").toLowerCase()
        var std = String(stripObj.standardName || "").toLowerCase()
        var grp = String(stripObj.group || "").toLowerCase()
        var k = String(stripObj.key || "").toLowerCase()
        return n.indexOf(q) >= 0 || std.indexOf(q) >= 0 || grp.indexOf(q) >= 0 || k.indexOf(q) >= 0
    }

    function _isSlotFilled(idx) {
        var slots = (_store && _store.slotsList) ? _store.slotsList : []
        return idx >= 0 && idx < slots.length && Boolean(slots[idx] && slots[idx].filled)
    }

    function _rebuildStripLookup() {
        var map = {}
        if (!_store) {
            root._stripLookup = map
            return
        }
        var lists = [_store.inStrips, _store.playStrips, _store.outStrips]
        for (let l = 0; l < lists.length; ++l) {
            let arr = lists[l]
            if (!arr)
                continue
            for (let i = 0; i < arr.length; ++i) {
                let st = arr[i]
                if (st && st.key !== undefined)
                    map[String(st.key)] = st
            }
        }
        root._stripLookup = map
    }

    function _syncBladeModel() {
        _rebuildStripLookup()
        var out = []
        var total = 0
        if (_store) {
            var q = activeSearch
            var bank = activeBank

            function pushGroup(title, arr) {
                if (!arr || arr.length === 0)
                    return
                var items = []
                for (let i = 0; i < arr.length; ++i) {
                    let st = arr[i]
                    if (!st || st.hidden)
                        continue
                    if (!_matchesSearch(st, q))
                        continue
                    items.push(st)
                }
                if (items.length === 0)
                    return
                if (bank === "all") {
                    out.push({ isHeader: true, title: title, count: items.length, rowIndex: -1, key: "hdr:" + title })
                }
                for (let j = 0; j < items.length; ++j) {
                    out.push({ isHeader: false, title: "", count: 0, rowIndex: j, key: String(items[j].key) })
                    total += 1
                }
            }

            if (bank === "all" || bank === "in")
                pushGroup("HARDWARE INPUTS", _store.inStrips)
            if (bank === "all" || bank === "play")
                pushGroup("SOFTWARE PLAYBACKS", _store.playStrips)
            if (bank === "all" || bank === "out")
                pushGroup("HARDWARE OUTPUT BUSES", _store.outStrips)
        }

        root.visibleBladeCount = total

        var sigParts = []
        for (let i = 0; i < out.length; ++i) {
            let e = out[i]
            sigParts.push(e.isHeader ? ("H:" + e.key + ":" + e.count) : ("R:" + e.key + ":" + e.rowIndex))
        }
        var sig = sigParts.join("|")
        if (sig === root._lastBladeSig)
            return
        root._lastBladeSig = sig

        bladeListModel.clear()
        for (let i = 0; i < out.length; ++i) {
            bladeListModel.append(out[i])
        }
    }

    ListModel {
        id: bladeListModel
    }

    Connections {
        target: root._store
        ignoreUnknownSignals: true
        function onInStripsChanged() { root._syncBladeModel() }
        function onPlayStripsChanged() { root._syncBladeModel() }
        function onOutStripsChanged() { root._syncBladeModel() }
    }

    Component.onCompleted: root._syncBladeModel()
    on_StoreChanged: root._syncBladeModel()
    onActiveBankChanged: root._syncBladeModel()
    onActiveSearchChanged: root._syncBladeModel()

    function _formatPeakReadout(peakDb, clipped) {
        if (clipped)
            return "CLIP"
        if (peakDb === undefined || peakDb === null || isNaN(peakDb) || peakDb <= -79.5)
            return "-inf"
        return peakDb.toFixed(1)
    }

    function _safeStripHwLabel(stripObj) {
        if (!stripObj)
            return ""
        if (stripObj.standardName && stripObj.standardName.length > 0)
            return stripObj.standardName
        return String(stripObj.kind || "").toUpperCase() + " " + String((stripObj.index || 0) + 1)
    }

    function _openBladeDrawer(stripObj) {
        if (!_store || !stripObj)
            return
        var tab = stripObj.kind === "out" ? "room" : "eq"
        if (activeDrawerKey === stripObj.key) {
            if (typeof _store.closeDrawer === "function")
                _store.closeDrawer()
        } else if (typeof _store.toggleDrawer === "function") {
            _store.toggleDrawer(stripObj.key, tab)
        }
    }

    // Shared context menu for horizontal blade rows (actions run internally once).
    StripContextMenu {
        id: bladeContextMenu
    }

    // Snapshot slot context menu (Store / Rename / Clear).
    Menu {
        id: slotMenu
        padding: ThemeTokens.dp(4)

        MenuItem {
            text: "Store Current Mix"
            enabled: root._slotMenuIndex >= 0
            onTriggered: {
                if (_store && typeof _store.storeSlot === "function")
                    _store.storeSlot(root._slotMenuIndex, "")
            }
        }

        MenuItem {
            text: "Rename..."
            enabled: root._slotMenuIndex >= 0 && root._isSlotFilled(root._slotMenuIndex)
            onTriggered: {
                root._renameSlotIndex = root._slotMenuIndex
                var slots = (_store && _store.slotsList) ? _store.slotsList : []
                var cur = (root._renameSlotIndex >= 0 && root._renameSlotIndex < slots.length)
                          ? slots[root._renameSlotIndex] : null
                slotRenameField.text = cur && cur.filled ? String(cur.name || "") : ""
                slotRenamePopup.open()
                slotRenameField.forceActiveFocus()
                slotRenameField.selectAll()
            }
        }

        MenuSeparator {}

        MenuItem {
            text: "Clear Slot"
            enabled: root._slotMenuIndex >= 0
            onTriggered: {
                if (_store && typeof _store.clearSlot === "function")
                    _store.clearSlot(root._slotMenuIndex)
            }
        }
    }

    Popup {
        id: slotRenamePopup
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
                text: "RENAME SNAPSHOT " + (root._renameSlotIndex + 1)
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                font.letterSpacing: 0.9
            }

            TextField {
                id: slotRenameField
                width: parent.width
                placeholderText: "Snapshot name"
                onAccepted: {
                    if (_store && root._renameSlotIndex >= 0 && typeof _store.renameSlot === "function")
                        _store.renameSlot(root._renameSlotIndex, text.trim())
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
                        if (_store && root._renameSlotIndex >= 0 && typeof _store.renameSlot === "function")
                            _store.renameSlot(root._renameSlotIndex, slotRenameField.text.trim())
                        slotRenamePopup.close()
                    }
                }
            }
        }
    }

    // Main vertical frame: Top Command Bar + Split Workspace.
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ================= TOP COMMAND BAR =================
        Rectangle {
            id: cmdBar
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(48)
            color: root.colCmdBar

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: ThemeTokens.hairStrong
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(12)
                anchors.rightMargin: ThemeTokens.dp(12)
                spacing: ThemeTokens.dp(12)

                // Brand cluster
                RowLayout {
                    spacing: ThemeTokens.dp(8)

                    Image {
                        source: "../../linuxface-mixer.svg"
                        Layout.preferredWidth: ThemeTokens.dp(26)
                        Layout.preferredHeight: ThemeTokens.dp(26)
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                    }

                    ColumnLayout {
                        spacing: 0

                        Text {
                            text: "LINUXFACE MIXER"
                            color: ThemeTokens.text
                            font.family: ThemeTokens.fontDisplay
                            font.pixelSize: ThemeTokens.dp(11)
                            font.letterSpacing: 0.6
                        }

                        Text {
                            text: root.deviceLabel.toUpperCase() + " BLADE RACK"
                            color: ThemeTokens.muted
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(9)
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                // View switcher (Mixer | Matrix | Analyzer)
                Rectangle {
                    Layout.preferredHeight: ThemeTokens.dp(32)
                    implicitWidth: viewRow.implicitWidth + ThemeTokens.dp(6)
                    radius: ThemeTokens.radiusLg
                    color: ThemeTokens.well
                    border.width: 1
                    border.color: ThemeTokens.hair

                    Row {
                        id: viewRow
                        anchors.centerIn: parent
                        spacing: ThemeTokens.dp(2)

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
                                checked: root.activeViewMode === modelData.key
                                tone: "accent"
                                onClicked: root._setView(modelData.key)
                            }
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                // Right telemetry cluster + Settings gear button
                RowLayout {
                    spacing: ThemeTokens.dp(6)

                    Rectangle {
                        Layout.preferredHeight: ThemeTokens.dp(26)
                        implicitWidth: rateTxt.implicitWidth + ThemeTokens.dp(14)
                        radius: ThemeTokens.radiusMd
                        color: ThemeTokens.card
                        border.width: 1
                        border.color: ThemeTokens.hair

                        Text {
                            id: rateTxt
                            anchors.centerIn: parent
                            text: (_store && _store.rateText) ? _store.rateText : "48 kHz"
                            color: ThemeTokens.soft
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.Medium
                        }
                    }

                    Rectangle {
                        Layout.preferredHeight: ThemeTokens.dp(26)
                        implicitWidth: clkTxt.implicitWidth + ThemeTokens.dp(14)
                        radius: ThemeTokens.radiusMd
                        color: ThemeTokens.card
                        border.width: 1
                        border.color: ThemeTokens.hair

                        Text {
                            id: clkTxt
                            anchors.centerIn: parent
                            text: root._formatClock(_store ? _store.clockSource : "Internal")
                            color: ThemeTokens.soft
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(10)
                            font.weight: Font.Medium
                        }
                    }

                    Rectangle {
                        Layout.preferredHeight: ThemeTokens.dp(26)
                        implicitWidth: dspRow.implicitWidth + ThemeTokens.dp(14)
                        radius: ThemeTokens.radiusMd
                        color: ThemeTokens.card
                        border.width: 1
                        border.color: ThemeTokens.hair

                        Row {
                            id: dspRow
                            anchors.centerIn: parent
                            spacing: ThemeTokens.dp(5)

                            Rectangle {
                                width: ThemeTokens.dp(6)
                                height: ThemeTokens.dp(6)
                                radius: width / 2
                                anchors.verticalCenter: parent.verticalCenter
                                color: (_store && _store.engineRunning) ? ThemeTokens.ok : ThemeTokens.muted
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: (_store && _store.dspText) ? _store.dspText : "Offline"
                                color: ThemeTokens.text
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(10)
                                font.weight: Font.Medium
                            }
                        }
                    }

                    ChipButton {
                        id: settingsBtn
                        text: "Settings"
                        mono: false
                        onClicked: root._openSettings()
                    }
                }
            }
        }

        // ================= SPLIT WORKSPACE =================
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Left Blade Rack / Matrix / Analyzer Pane
            Item {
                id: leftPane
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                Rectangle {
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.right: parent.right
                    width: 1
                    color: ThemeTokens.hairStrong
                    z: 2
                }

                // Embedded Matrix View
                MatrixView {
                    anchors.fill: parent
                    anchors.rightMargin: 1
                    visible: root.activeViewMode === "matrix"
                    onCloseRequested: root._setView("mixer")
                }

                // Embedded Analyzer View (lazy-loaded so GPU canvases stay idle while hidden)
                Loader {
                    anchors.fill: parent
                    anchors.rightMargin: 1
                    active: root.activeViewMode === "analyzer"
                    visible: active
                    sourceComponent: AnalyzerView {
                        onCloseRequested: root._setView("mixer")
                    }
                }

                // Horizontal Blade Rack View
                ColumnLayout {
                    anchors.fill: parent
                    anchors.rightMargin: 1
                    spacing: 0
                    visible: root.activeViewMode !== "matrix" && root.activeViewMode !== "analyzer"

                    // Subbar: Bank filter pills + Submix context + Slim live search
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(36)
                        color: ThemeTokens.panel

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

                            // Compact bank filter tabs
                            Row {
                                spacing: ThemeTokens.dp(4)

                                Repeater {
                                    model: [
                                        { key: "all", label: "All" },
                                        { key: "in", label: "Inputs" },
                                        { key: "play", label: "Playback" },
                                        { key: "out", label: "Outputs" }
                                    ]
                                    delegate: ChipButton {
                                        required property var modelData
                                        text: modelData.label
                                        compact: true
                                        mono: false
                                        checked: root.activeBank === modelData.key
                                        tone: "accent"
                                        onClicked: root._setBank(modelData.key)
                                    }
                                }
                            }

                            Rectangle {
                                width: 1
                                height: ThemeTokens.dp(16)
                                color: ThemeTokens.hair
                            }

                            Text {
                                text: "Submix"
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(10)
                            }

                            Rectangle {
                                Layout.preferredHeight: ThemeTokens.dp(20)
                                implicitWidth: submixPillTxt.implicitWidth + ThemeTokens.dp(12)
                                radius: ThemeTokens.radiusSm
                                color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.14)
                                border.width: 1
                                border.color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.4)

                                Text {
                                    id: submixPillTxt
                                    anchors.centerIn: parent
                                    text: (_store && _store.activeSubmixName) ? _store.activeSubmixName : "Main Out"
                                    color: ThemeTokens.accent
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: Font.DemiBold
                                }
                            }

                            Text {
                                text: root.visibleBladeCount + (root.visibleBladeCount === 1 ? " blade" : " blades")
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(10)
                            }

                            Item { Layout.fillWidth: true }

                            ChipButton {
                                text: "Trim"
                                compact: true
                                mono: false
                                tone: "accent"
                                checked: Boolean(_store && _store.trimOn)
                                onClicked: {
                                    if (_store && typeof _store.setTrim === "function")
                                        _store.setTrim(!Boolean(_store.trimOn))
                                }
                            }

                            ChipButton {
                                text: "Reset Peaks"
                                compact: true
                                mono: false
                                tone: "danger"
                                onClicked: {
                                    if (_store && typeof _store.resetPeaks === "function")
                                        _store.resetPeaks()
                                }
                            }

                            // Slim live search box wired to store.searchQuery
                            Rectangle {
                                Layout.preferredWidth: ThemeTokens.dp(196)
                                Layout.preferredHeight: ThemeTokens.dp(24)
                                radius: ThemeTokens.radiusMd
                                color: ThemeTokens.well
                                border.width: 1
                                border.color: searchField.activeFocus ? ThemeTokens.accent : ThemeTokens.hairStrong

                                TextInput {
                                    id: searchField
                                    anchors.left: parent.left
                                    anchors.leftMargin: ThemeTokens.dp(8)
                                    anchors.right: clearBtn.visible ? clearBtn.left : parent.right
                                    anchors.rightMargin: ThemeTokens.dp(4)
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: ThemeTokens.text
                                    selectionColor: ThemeTokens.alphaColor(ThemeTokens.accent, 0.35)
                                    selectedTextColor: ThemeTokens.text
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(10)
                                    clip: true
                                    text: root.activeSearch
                                    onTextEdited: root._setSearch(text)

                                    Text {
                                        anchors.fill: parent
                                        verticalAlignment: Text.AlignVCenter
                                        text: "Search channels..."
                                        color: ThemeTokens.muted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(10)
                                        visible: searchField.text.length === 0
                                    }
                                }

                                Rectangle {
                                    id: clearBtn
                                    visible: searchField.text.length > 0
                                    anchors.right: parent.right
                                    anchors.rightMargin: ThemeTokens.dp(3)
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: ThemeTokens.dp(18)
                                    height: ThemeTokens.dp(18)
                                    radius: ThemeTokens.radiusSm
                                    color: clearMa.containsMouse ? ThemeTokens.bgElev : "transparent"

                                    Text {
                                        anchors.centerIn: parent
                                        text: "x"
                                        color: clearMa.containsMouse ? ThemeTokens.text : ThemeTokens.muted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(10)
                                    }

                                    MouseArea {
                                        id: clearMa
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            searchField.text = ""
                                            root._setSearch("")
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // Fixed Column Header Bar (shares exact widths with blade row delegates)
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: ThemeTokens.dp(26)
                        color: root.colColHead

                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: ThemeTokens.hairStrong
                        }

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: root.colPadX
                            anchors.rightMargin: root.colPadX
                            spacing: root.colSpacing

                            Text {
                                width: root.colChannelW
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                text: "CHANNEL"
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.6
                            }

                            Text {
                                width: root.colMeterW
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                text: "METER (L/R)"
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.6
                            }

                            Text {
                                width: root.colFaderW
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                text: "FADER (dB)"
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.6
                            }

                            Text {
                                width: root.colPanW
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: Text.AlignHCenter
                                text: "PAN"
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.6
                            }

                            Text {
                                width: root.colActionsW
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: Text.AlignRight
                                text: "48V / S / M / DSP"
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.6
                            }
                        }
                    }

                    // Virtualized ListView of horizontal blade rows + inline accordion drawer
                    ListView {
                        id: bladeList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: bladeListModel
                        boundsBehavior: Flickable.StopAtBounds
                        cacheBuffer: ThemeTokens.dp(240)
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Item {
                            id: entryDelegate
                            required property bool isHeader
                            required property string title
                            required property int count
                            required property int rowIndex
                            required property string key
                            readonly property var strip: isHeader ? null : (root._stripLookup[key] || null)
                            readonly property bool isOut: !isHeader && strip !== null && strip.kind === "out"
                            readonly property bool isSubmixTarget: isOut && strip.index === root.selectedSubmix
                            readonly property bool isExpanded: !isHeader && strip !== null && root.activeDrawerKey === key
                            readonly property string hwLabel: (!isHeader && strip !== null) ? root._safeStripHwLabel(strip) : ""
                            readonly property string displayName: (!isHeader && strip !== null) ? String(strip.name || hwLabel) : ""
                            readonly property bool showSecondLine: isSubmixTarget || (hwLabel.length > 0 && displayName !== hwLabel)
                            readonly property color tint: (isHeader || strip === null) ? ThemeTokens.accent : ThemeTokens.categoryTint(strip)
                            readonly property int bladeH: ThemeTokens.dp(44)
                            readonly property int drawerH: isExpanded ? ThemeTokens.dp(196) : 0

                            width: bladeList.width
                            height: isHeader ? ThemeTokens.dp(24) : (bladeH + drawerH)

                            // Section Group Header
                            Rectangle {
                                visible: entryDelegate.isHeader
                                anchors.fill: parent
                                color: ThemeTokens.well

                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.bottom: parent.bottom
                                    height: 1
                                    color: ThemeTokens.hair
                                }

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: root.colPadX
                                    anchors.rightMargin: root.colPadX

                                    Text {
                                        text: entryDelegate.isHeader ? entryDelegate.title : ""
                                        color: ThemeTokens.dim
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                        font.weight: Font.DemiBold
                                        font.letterSpacing: 0.7
                                    }

                                    Item { Layout.fillWidth: true }

                                    Text {
                                        text: entryDelegate.isHeader
                                              ? (entryDelegate.count + (entryDelegate.count === 1 ? " blade" : " blades"))
                                              : ""
                                        color: ThemeTokens.muted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                    }
                                }
                            }

                            // Horizontal Blade Row + Accordion DSP Drawer
                            Column {
                                visible: !entryDelegate.isHeader
                                anchors.fill: parent
                                spacing: 0

                                Rectangle {
                                    id: bladeRow
                                    width: parent.width
                                    height: entryDelegate.bladeH
                                    opacity: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.mute) ? 0.62 : 1.0
                                    color: {
                                        if (entryDelegate.isSubmixTarget)
                                            return ThemeTokens.alphaColor(ThemeTokens.accent, 0.10)
                                        if (entryDelegate.isExpanded)
                                            return ThemeTokens.bgElev
                                        if (rowHover.hovered)
                                            return root.colBladeHover
                                        return (!entryDelegate.isHeader && entryDelegate.rowIndex % 2 === 1)
                                               ? root.colBladeAlt : root.colBlade
                                    }

                                    // Category left accent stripe
                                    Rectangle {
                                        anchors.left: parent.left
                                        anchors.top: parent.top
                                        anchors.bottom: parent.bottom
                                        width: ThemeTokens.dp(3)
                                        color: entryDelegate.tint
                                        opacity: entryDelegate.isSubmixTarget ? 1.0 : 0.85
                                    }

                                    // Bottom hairline divider (gold tint when submix target or expanded)
                                    Rectangle {
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.bottom: parent.bottom
                                        height: 1
                                        color: entryDelegate.isSubmixTarget
                                               ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.35)
                                               : ThemeTokens.hair
                                    }

                                    HoverHandler { id: rowHover }

                                    MouseArea {
                                        anchors.fill: parent
                                        acceptedButtons: Qt.RightButton
                                        onClicked: (mouse) => {
                                            if (!entryDelegate.isHeader && entryDelegate.strip)
                                                bladeContextMenu.openFor(entryDelegate.strip)
                                        }
                                    }

                                    Row {
                                        anchors.fill: parent
                                        anchors.leftMargin: root.colPadX
                                        anchors.rightMargin: root.colPadX
                                        spacing: root.colSpacing

                                        // Cell 1: Signal pip + Channel Name + optional HW ID line
                                        Item {
                                            width: root.colChannelW
                                            height: parent.height

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: entryDelegate.isOut ? Qt.PointingHandCursor : Qt.ArrowCursor
                                                onClicked: {
                                                    if (entryDelegate.isOut && entryDelegate.strip && _store && typeof _store.selectSubmix === "function")
                                                        _store.selectSubmix(entryDelegate.strip.index)
                                                    else if (!entryDelegate.isHeader && entryDelegate.strip && _store && typeof _store.focusStrip === "function")
                                                        _store.focusStrip(entryDelegate.strip.key)
                                                }
                                            }

                                            RowLayout {
                                                anchors.fill: parent
                                                spacing: ThemeTokens.dp(7)

                                                // Live signal LED pip driven by row's GpuMeterBar
                                                Rectangle {
                                                    width: ThemeTokens.dp(7)
                                                    height: ThemeTokens.dp(7)
                                                    radius: width / 2
                                                    color: {
                                                        if (rowMeter && rowMeter.clipped)
                                                            return ThemeTokens.danger
                                                        if (rowMeter && rowMeter.peakDb > -30.0)
                                                            return ThemeTokens.ok
                                                        return ThemeTokens.alphaColor(entryDelegate.tint, 0.45)
                                                    }
                                                }

                                                ColumnLayout {
                                                    Layout.fillWidth: true
                                                    Layout.alignment: Qt.AlignVCenter
                                                    spacing: 1

                                                    Text {
                                                        Layout.fillWidth: true
                                                        text: entryDelegate.displayName
                                                        color: entryDelegate.isSubmixTarget ? ThemeTokens.accent : ThemeTokens.text
                                                        font.family: ThemeTokens.fontUi
                                                        font.pixelSize: ThemeTokens.dp(11)
                                                        font.weight: Font.DemiBold
                                                        elide: Text.ElideRight
                                                    }

                                                    Text {
                                                        Layout.fillWidth: true
                                                        visible: entryDelegate.showSecondLine
                                                        text: {
                                                            if (!entryDelegate.showSecondLine)
                                                                return ""
                                                            if (entryDelegate.isSubmixTarget) {
                                                                return (entryDelegate.displayName === entryDelegate.hwLabel)
                                                                       ? "SUBMIX"
                                                                       : (entryDelegate.hwLabel + " - SUBMIX")
                                                            }
                                                            return entryDelegate.hwLabel
                                                        }
                                                        color: entryDelegate.isSubmixTarget ? ThemeTokens.accent : ThemeTokens.muted
                                                        font.family: ThemeTokens.fontMono
                                                        font.pixelSize: ThemeTokens.dp(9)
                                                        elide: Text.ElideRight
                                                    }
                                                }
                                            }
                                        }

                                        // Cell 2: Wide Dual-Lane Horizontal GpuMeterBar + Peak dB
                                        RowLayout {
                                            width: root.colMeterW
                                            height: parent.height
                                            spacing: ThemeTokens.dp(6)

                                            GpuMeterBar {
                                                id: rowMeter
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: ThemeTokens.dp(18)
                                                orientation: "horizontal"
                                                styleName: "blade"
                                                showRms: true
                                                busKind: (!entryDelegate.isHeader && entryDelegate.strip) ? entryDelegate.strip.kind : "in"
                                                chanIndex: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.channels && entryDelegate.strip.channels.length > 0)
                                                           ? entryDelegate.strip.channels[0] : 0
                                                channels: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.channels)
                                                          ? Math.min(2, Math.max(1, entryDelegate.strip.channels.length)) : 1
                                                lowColor: ThemeTokens.meterLow
                                                midColor: ThemeTokens.meterMid
                                                highColor: ThemeTokens.meterHigh
                                                clipColor: ThemeTokens.meterClip
                                                bgColor: ThemeTokens.meterBg
                                                holdColor: ThemeTokens.text
                                            }

                                            Text {
                                                Layout.preferredWidth: root.colMeterReadoutW
                                                horizontalAlignment: Text.AlignRight
                                                text: root._formatPeakReadout(rowMeter ? rowMeter.peakDb : -80.0, Boolean(rowMeter && rowMeter.clipped))
                                                color: (rowMeter && rowMeter.clipped) ? ThemeTokens.danger : ThemeTokens.dim
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(9)
                                                font.weight: (rowMeter && rowMeter.clipped) ? Font.Bold : Font.Normal
                                            }
                                        }

                                        // Cell 3: Wide Horizontal Fader + Tabular dB Readout
                                        RowLayout {
                                            width: root.colFaderW
                                            height: parent.height
                                            spacing: ThemeTokens.dp(8)

                                            FaderControl {
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: ThemeTokens.dp(24)
                                                orientation: "horizontal"
                                                capStyle: entryDelegate.isSubmixTarget ? "gold" : "blade"
                                                accentColor: entryDelegate.isSubmixTarget ? ThemeTokens.accent : entryDelegate.tint
                                                showRuler: true
                                                handleResetExternally: true
                                                mutedEff: (!entryDelegate.isHeader && entryDelegate.strip)
                                                          ? Boolean(entryDelegate.strip.mute || entryDelegate.strip.groupMuted) : false
                                                db: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.db !== undefined)
                                                    ? entryDelegate.strip.db : -120.0
                                                onDbMoved: (newDb) => {
                                                    if (!entryDelegate.isHeader && entryDelegate.strip && _store && typeof _store.setStripDb === "function")
                                                        _store.setStripDb(entryDelegate.strip.key, newDb)
                                                }
                                                onResetRequested: {
                                                    if (!entryDelegate.isHeader && entryDelegate.strip && _store && typeof _store.setStripDb === "function")
                                                        _store.setStripDb(entryDelegate.strip.key, 0.0)
                                                }
                                            }

                                            Text {
                                                Layout.preferredWidth: root.colFaderReadoutW
                                                horizontalAlignment: Text.AlignRight
                                                text: (!entryDelegate.isHeader && entryDelegate.strip)
                                                      ? ThemeTokens.formatDb(entryDelegate.strip.db) : "-inf"
                                                color: entryDelegate.isSubmixTarget ? ThemeTokens.accent : ThemeTokens.text
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(10)
                                                font.weight: Font.DemiBold
                                            }
                                        }

                                        // Cell 4: Compact Pan / Balance Bar
                                        Item {
                                            width: root.colPanW
                                            height: parent.height

                                            PanBarControl {
                                                anchors.fill: parent
                                                anchors.topMargin: ThemeTokens.dp(12)
                                                anchors.bottomMargin: ThemeTokens.dp(12)
                                                visible: !entryDelegate.isOut
                                                accentColor: entryDelegate.tint
                                                pan: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.pan !== undefined)
                                                     ? entryDelegate.strip.pan : 0.0
                                                onPanMoved: (newPan) => {
                                                    if (!entryDelegate.isHeader && entryDelegate.strip && _store && typeof _store.setStripPan === "function")
                                                        _store.setStripPan(entryDelegate.strip.key, newPan)
                                                }
                                                onResetRequested: {
                                                    if (!entryDelegate.isHeader && entryDelegate.strip && _store && typeof _store.setStripPan === "function")
                                                        _store.setStripPan(entryDelegate.strip.key, 0.0)
                                                }
                                            }

                                            Text {
                                                anchors.centerIn: parent
                                                visible: entryDelegate.isOut
                                                text: entryDelegate.isSubmixTarget ? "ACTIVE" : "BUS"
                                                color: entryDelegate.isSubmixTarget ? ThemeTokens.accent : ThemeTokens.muted
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(9)
                                                font.weight: entryDelegate.isSubmixTarget ? Font.Bold : Font.Normal
                                            }
                                        }

                                        // Cell 5: Right-aligned action chips (48V/HZ on mic preamps, S or CUE, M, DSP)
                                        RowLayout {
                                            width: root.colActionsW
                                            height: parent.height
                                            spacing: ThemeTokens.dp(4)

                                            Item { Layout.fillWidth: true }

                                            ChipButton {
                                                visible: !entryDelegate.isHeader
                                                         && entryDelegate.strip
                                                         && entryDelegate.strip.kind === "in"
                                                         && entryDelegate.strip.hw
                                                         && Boolean(entryDelegate.strip.hw.hasP48)
                                                text: "48V"
                                                compact: true
                                                tone: "danger"
                                                checked: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.hw)
                                                         ? Boolean(entryDelegate.strip.hw.p48) : false
                                                onClicked: {
                                                    if (_store && entryDelegate.strip && typeof _store.setHwFlag === "function")
                                                        _store.setHwFlag(entryDelegate.strip.key, "p48", !(entryDelegate.strip.hw && entryDelegate.strip.hw.p48))
                                                }
                                            }

                                            ChipButton {
                                                visible: !entryDelegate.isHeader
                                                         && entryDelegate.strip
                                                         && entryDelegate.strip.kind === "in"
                                                         && entryDelegate.strip.hw
                                                         && Boolean(entryDelegate.strip.hw.hasHiz)
                                                text: "HZ"
                                                compact: true
                                                tone: "accent"
                                                checked: (!entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.hw)
                                                         ? Boolean(entryDelegate.strip.hw.hiz) : false
                                                onClicked: {
                                                    if (_store && entryDelegate.strip && typeof _store.setHwFlag === "function")
                                                        _store.setHwFlag(entryDelegate.strip.key, "hiz", !(entryDelegate.strip.hw && entryDelegate.strip.hw.hiz))
                                                }
                                            }

                                            ChipButton {
                                                visible: entryDelegate.isOut
                                                text: "CUE"
                                                compact: true
                                                tone: "solo"
                                                checked: (!entryDelegate.isHeader && entryDelegate.strip)
                                                         ? Boolean(entryDelegate.strip.isCue) : false
                                                onClicked: {
                                                    if (_store && entryDelegate.strip && typeof _store.setStripCue === "function")
                                                        _store.setStripCue(entryDelegate.strip.index, !Boolean(entryDelegate.strip.isCue))
                                                }
                                            }

                                            ChipButton {
                                                visible: !entryDelegate.isOut
                                                text: "S"
                                                compact: true
                                                tone: "solo"
                                                checked: (!entryDelegate.isHeader && entryDelegate.strip)
                                                         ? Boolean(entryDelegate.strip.solo) : false
                                                onClicked: {
                                                    if (_store && entryDelegate.strip && typeof _store.setStripSolo === "function")
                                                        _store.setStripSolo(entryDelegate.strip.key, !Boolean(entryDelegate.strip.solo))
                                                }
                                            }

                                            ChipButton {
                                                text: "M"
                                                compact: true
                                                tone: "mute"
                                                checked: (!entryDelegate.isHeader && entryDelegate.strip)
                                                         ? Boolean(entryDelegate.strip.mute) : false
                                                onClicked: {
                                                    if (_store && entryDelegate.strip && typeof _store.setStripMute === "function")
                                                        _store.setStripMute(entryDelegate.strip.key, !Boolean(entryDelegate.strip.mute))
                                                }
                                            }

                                            ChipButton {
                                                text: "DSP"
                                                compact: true
                                                led: !entryDelegate.isHeader && entryDelegate.strip
                                                     && Boolean(entryDelegate.strip.eqOn || entryDelegate.strip.dynOn || entryDelegate.strip.roomOn)
                                                tone: entryDelegate.isExpanded ? "accent" : "ok"
                                                checked: entryDelegate.isExpanded
                                                         || (!entryDelegate.isHeader && entryDelegate.strip
                                                             && Boolean(entryDelegate.strip.eqOn || entryDelegate.strip.dynOn || entryDelegate.strip.roomOn))
                                                enabledState: !entryDelegate.isHeader && entryDelegate.strip && entryDelegate.strip.kind !== "play"
                                                onClicked: {
                                                    if (!entryDelegate.isHeader && entryDelegate.strip)
                                                        root._openBladeDrawer(entryDelegate.strip)
                                                }
                                            }
                                        }
                                    }
                                }

                                // Expandable Inline DSP Accordion Drawer
                                Loader {
                                    width: parent.width
                                    height: entryDelegate.drawerH
                                    active: entryDelegate.isExpanded
                                    visible: entryDelegate.isExpanded
                                    sourceComponent: InlineDspDrawer {
                                        strip: entryDelegate.strip
                                        activeTab: root.activeDrawerTab
                                        radius: 0
                                        onActiveTabChanged: {
                                            if (root._store && root.activeDrawerKey !== "" && root._store.drawerTab !== activeTab)
                                                root._store.drawerTab = activeTab
                                        }
                                        onCloseRequested: root.closeDrawer()
                                    }
                                }
                            }
                        }

                        // Empty state when search matches nothing
                        Text {
                            anchors.centerIn: parent
                            visible: root.visibleBladeCount === 0
                            text: "No channels match the current filter."
                            color: ThemeTokens.muted
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(11)
                        }
                    }
                }
            }

            // ================= RIGHT CONTROL ROOM & SUBMIX RAIL =================
            Rectangle {
                id: rightRail
                Layout.preferredWidth: ThemeTokens.dp(276)
                Layout.fillHeight: true
                color: root.colRail

                Flickable {
                    anchors.fill: parent
                    clip: true
                    contentWidth: width
                    contentHeight: railCol.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    ColumnLayout {
                        id: railCol
                        width: rightRail.width
                        spacing: 0

                        // Block 1: Submix Target Bus List
                        Item {
                            Layout.fillWidth: true
                            implicitHeight: submixBlockCol.implicitHeight + ThemeTokens.dp(20)

                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                height: 1
                                color: ThemeTokens.hairStrong
                            }

                            ColumnLayout {
                                id: submixBlockCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: ThemeTokens.dp(11)
                                spacing: ThemeTokens.dp(7)

                                RowLayout {
                                    Layout.fillWidth: true

                                    Text {
                                        text: "Submix Targets"
                                        color: ThemeTokens.text
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(11)
                                        font.weight: Font.DemiBold
                                    }

                                    Item { Layout.fillWidth: true }

                                    Text {
                                        text: (_store && _store.activeSubmixName) ? _store.activeSubmixName : ""
                                        color: ThemeTokens.accent
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                    }
                                }

                                ListView {
                                    id: submixListView
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Math.min(ThemeTokens.dp(300), Math.max(ThemeTokens.dp(32), count * ThemeTokens.dp(30)))
                                    clip: true
                                    spacing: ThemeTokens.dp(3)
                                    interactive: contentHeight > height
                                    boundsBehavior: Flickable.StopAtBounds
                                    model: (_store && _store.submixList) ? _store.submixList : []
                                    ScrollBar.vertical: ScrollBar {
                                        id: smScrollBar
                                        policy: submixListView.contentHeight > submixListView.height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
                                    }

                                    delegate: Rectangle {
                                        id: smItem
                                        required property var modelData
                                        readonly property bool isSel: Boolean(modelData.selected)

                                        width: Math.max(0, submixListView.width - (smScrollBar.visible ? (smScrollBar.width + ThemeTokens.dp(4)) : 0))
                                        height: ThemeTokens.dp(27)
                                        radius: ThemeTokens.radiusMd
                                        color: isSel
                                               ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.16)
                                               : (smMa.containsMouse ? ThemeTokens.bgElev : ThemeTokens.well)
                                        border.width: 1
                                        border.color: isSel
                                                      ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.65)
                                                      : ThemeTokens.hair

                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: ThemeTokens.dp(8)
                                            anchors.rightMargin: ThemeTokens.dp(8)
                                            spacing: ThemeTokens.dp(6)

                                            Text {
                                                Layout.fillWidth: true
                                                text: String(smItem.modelData.name || ("Out " + (smItem.modelData.pair + 1)))
                                                color: smItem.isSel ? ThemeTokens.accent : ThemeTokens.text
                                                font.family: ThemeTokens.fontUi
                                                font.pixelSize: ThemeTokens.dp(10)
                                                font.weight: smItem.isSel ? Font.DemiBold : Font.Medium
                                                elide: Text.ElideRight
                                            }

                                            GpuMeterBar {
                                                Layout.preferredWidth: ThemeTokens.dp(58)
                                                Layout.preferredHeight: ThemeTokens.dp(10)
                                                orientation: "horizontal"
                                                styleName: "blade"
                                                showRms: false
                                                busKind: "out"
                                                chanIndex: (smItem.modelData.pair || 0) * 2
                                                channels: 2
                                                lowColor: ThemeTokens.meterLow
                                                midColor: ThemeTokens.meterMid
                                                highColor: ThemeTokens.meterHigh
                                                clipColor: ThemeTokens.meterClip
                                                bgColor: ThemeTokens.meterBg
                                                holdColor: ThemeTokens.text
                                            }
                                        }

                                        MouseArea {
                                            id: smMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (_store && typeof _store.selectSubmix === "function")
                                                    _store.selectSubmix(smItem.modelData.pair)
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Block 2: Control Room (Main Level + Stereo Meter + Mute + Dim / Mono / Spk B / TB)
                        Item {
                            Layout.fillWidth: true
                            implicitHeight: crBlockCol.implicitHeight + ThemeTokens.dp(20)

                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                height: 1
                                color: ThemeTokens.hairStrong
                            }

                            ColumnLayout {
                                id: crBlockCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: ThemeTokens.dp(11)
                                spacing: ThemeTokens.dp(8)

                                RowLayout {
                                    Layout.fillWidth: true

                                    Text {
                                        text: (_store && _store.speakerBOn) ? "Control Room : Spk B" : "Control Room : Main"
                                        color: ThemeTokens.text
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(11)
                                        font.weight: Font.DemiBold
                                    }

                                    Item { Layout.fillWidth: true }

                                    Text {
                                        text: (_store && _store.mainDbText) ? (_store.mainDbText + " dB") : "0.0 dB"
                                        color: (_store && _store.mainMuted) ? ThemeTokens.danger : ThemeTokens.accent
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(12)
                                        font.weight: Font.Bold
                                    }
                                }

                                FaderControl {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(26)
                                    orientation: "horizontal"
                                    capStyle: "gold"
                                    accentColor: ThemeTokens.accent
                                    showRuler: true
                                    handleResetExternally: true
                                    mutedEff: Boolean(_store && _store.mainMuted)
                                    db: (_store && _store.mainDb !== undefined) ? _store.mainDb : 0.0
                                    onDbMoved: (newDb) => {
                                        if (_store && typeof _store.setMainDb === "function")
                                            _store.setMainDb(newDb)
                                    }
                                    onResetRequested: {
                                        if (_store && typeof _store.setMainDb === "function")
                                            _store.setMainDb(0.0)
                                    }
                                }

                                GpuMeterBar {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(18)
                                    orientation: "horizontal"
                                    styleName: "blade"
                                    showRms: true
                                    busKind: "out"
                                    chanIndex: (_store && _store.mainPair >= 0) ? (_store.mainPair * 2) : 0
                                    channels: 2
                                    lowColor: ThemeTokens.meterLow
                                    midColor: ThemeTokens.meterMid
                                    highColor: ThemeTokens.meterHigh
                                    clipColor: ThemeTokens.meterClip
                                    bgColor: ThemeTokens.meterBg
                                    holdColor: ThemeTokens.text
                                }

                                ChipButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(26)
                                    text: (_store && _store.mainMuted) ? "MAIN MUTED" : "MUTE MAIN"
                                    tone: "mute"
                                    checked: Boolean(_store && _store.mainMuted)
                                    onClicked: {
                                        if (_store && typeof _store.toggleMainMute === "function")
                                            _store.toggleMainMute()
                                    }
                                }

                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 2
                                    columnSpacing: ThemeTokens.dp(5)
                                    rowSpacing: ThemeTokens.dp(5)

                                    ChipButton {
                                        Layout.fillWidth: true
                                        text: "DIM"
                                        tone: "accent"
                                        checked: Boolean(_store && _store.dimOn)
                                        onClicked: {
                                            if (_store && typeof _store.toggleDim === "function")
                                                _store.toggleDim()
                                        }
                                    }

                                    ChipButton {
                                        Layout.fillWidth: true
                                        text: "MONO"
                                        tone: "accent"
                                        checked: Boolean(_store && _store.monoOn)
                                        onClicked: {
                                            if (_store && typeof _store.toggleMono === "function")
                                                _store.toggleMono()
                                        }
                                    }

                                    ChipButton {
                                        Layout.fillWidth: true
                                        text: "SPK B"
                                        tone: "ok"
                                        enabledState: Boolean(_store && _store.speakerBAvailable)
                                        checked: Boolean(_store && _store.speakerBOn)
                                        onClicked: {
                                            if (_store && typeof _store.toggleSpeakerB === "function")
                                                _store.toggleSpeakerB()
                                        }
                                    }

                                    ChipButton {
                                        Layout.fillWidth: true
                                        text: "TB"
                                        tone: "danger"
                                        checked: Boolean(_store && _store.talkbackOn)
                                        onClicked: {
                                            if (_store && typeof _store.toggleTalkback === "function")
                                                _store.toggleTalkback()
                                        }
                                    }

                                    ChipButton {
                                        Layout.fillWidth: true
                                        text: "EXT"
                                        tone: "accent"
                                        checked: Boolean(_store && _store.extInOn)
                                        onClicked: {
                                            if (_store && typeof _store.toggleExtIn === "function")
                                                _store.toggleExtIn()
                                        }
                                    }

                                    ChipButton {
                                        Layout.fillWidth: true
                                        text: "RECALL"
                                        tone: "ok"
                                        onClicked: {
                                            if (_store && typeof _store.recallMain === "function")
                                                _store.recallMain()
                                        }
                                    }
                                }
                            }
                        }

                        // Block 3: Phones Cue Level
                        Item {
                            Layout.fillWidth: true
                            visible: _store ? (_store.phonesPair >= 0) : true
                            implicitHeight: phBlockCol.implicitHeight + ThemeTokens.dp(20)

                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                height: 1
                                color: ThemeTokens.hairStrong
                            }

                            ColumnLayout {
                                id: phBlockCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: ThemeTokens.dp(11)
                                spacing: ThemeTokens.dp(7)

                                RowLayout {
                                    Layout.fillWidth: true

                                    Text {
                                        text: "Phones"
                                        color: ThemeTokens.text
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(11)
                                        font.weight: Font.DemiBold
                                    }

                                    Item { Layout.fillWidth: true }

                                    Text {
                                        text: (_store && _store.phonesDbText) ? (_store.phonesDbText + " dB") : "-inf"
                                        color: ThemeTokens.soft
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(10)
                                        font.weight: Font.Medium
                                    }
                                }

                                FaderControl {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(22)
                                    orientation: "horizontal"
                                    capStyle: "blade"
                                    accentColor: ThemeTokens.ok
                                    showRuler: false
                                    handleResetExternally: true
                                    db: (_store && _store.phonesDb !== undefined) ? _store.phonesDb : -120.0
                                    onDbMoved: (newDb) => {
                                        if (_store && typeof _store.setPhonesDb === "function")
                                            _store.setPhonesDb(newDb)
                                    }
                                    onResetRequested: {
                                        if (_store && typeof _store.setPhonesDb === "function")
                                            _store.setPhonesDb(0.0)
                                    }
                                }

                                GpuMeterBar {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(12)
                                    orientation: "horizontal"
                                    styleName: "blade"
                                    showRms: true
                                    busKind: "out"
                                    chanIndex: (_store && _store.phonesPair >= 0) ? (_store.phonesPair * 2) : 0
                                    channels: 2
                                    lowColor: ThemeTokens.meterLow
                                    midColor: ThemeTokens.meterMid
                                    highColor: ThemeTokens.meterHigh
                                    clipColor: ThemeTokens.meterClip
                                    bgColor: ThemeTokens.meterBg
                                    holdColor: ThemeTokens.text
                                }
                            }
                        }

                        // Block 4: Snapshots 1..8 (left-click recall, right-click store/rename/clear)
                        Item {
                            Layout.fillWidth: true
                            implicitHeight: snapBlockCol.implicitHeight + ThemeTokens.dp(20)

                            ColumnLayout {
                                id: snapBlockCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: ThemeTokens.dp(11)
                                spacing: ThemeTokens.dp(7)

                                RowLayout {
                                    Layout.fillWidth: true

                                    Text {
                                        text: "Snapshots"
                                        color: ThemeTokens.text
                                        font.family: ThemeTokens.fontUi
                                        font.pixelSize: ThemeTokens.dp(11)
                                        font.weight: Font.DemiBold
                                    }

                                    Item { Layout.fillWidth: true }

                                    Text {
                                        text: "RMB: edit"
                                        color: ThemeTokens.muted
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                    }

                                    ChipButton {
                                        text: root.storeArmed ? "ARMED" : "Store"
                                        compact: true
                                        mono: false
                                        tone: "danger"
                                        checked: root.storeArmed
                                        onClicked: {
                                            if (_store && _store.storeArmed !== undefined)
                                                _store.storeArmed = !Boolean(_store.storeArmed)
                                        }
                                    }
                                }

                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 4
                                    columnSpacing: ThemeTokens.dp(4)
                                    rowSpacing: ThemeTokens.dp(4)

                                    Repeater {
                                        model: (_store && _store.slotsList) ? _store.slotsList : []
                                        delegate: Rectangle {
                                            id: snapPill
                                            required property var modelData
                                            readonly property int slotIdx: Number(modelData.index)
                                            readonly property bool isActive: Boolean(modelData.active)
                                            readonly property bool isFilled: Boolean(modelData.filled)

                                            Layout.fillWidth: true
                                            Layout.preferredHeight: ThemeTokens.dp(26)
                                            radius: ThemeTokens.radiusSm
                                            color: isActive
                                                   ? ThemeTokens.accent
                                                   : (snapMa.containsMouse ? ThemeTokens.bgElev : ThemeTokens.well)
                                            border.width: 1
                                            border.color: isActive
                                                          ? ThemeTokens.accent
                                                          : (root.storeArmed ? ThemeTokens.danger : (isFilled ? ThemeTokens.hairStrong : ThemeTokens.hair))

                                            Text {
                                                anchors.centerIn: parent
                                                width: parent.width - ThemeTokens.dp(4)
                                                horizontalAlignment: Text.AlignHCenter
                                                elide: Text.ElideRight
                                                text: String(snapPill.slotIdx + 1)
                                                color: snapPill.isActive
                                                       ? ThemeTokens.accentInk
                                                       : (snapPill.isFilled ? ThemeTokens.text : ThemeTokens.muted)
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(10)
                                                font.weight: snapPill.isActive ? Font.Bold : Font.Medium
                                            }

                                            Rectangle {
                                                visible: snapPill.isFilled && !snapPill.isActive
                                                anchors.top: parent.top
                                                anchors.right: parent.right
                                                anchors.margins: ThemeTokens.dp(3)
                                                width: ThemeTokens.dp(4)
                                                height: ThemeTokens.dp(4)
                                                radius: width / 2
                                                color: ThemeTokens.accent
                                            }

                                            ToolTip.visible: snapMa.containsMouse
                                            ToolTip.delay: 450
                                            ToolTip.text: (snapPill.slotIdx + 1) + ": "
                                                          + (root.storeArmed
                                                             ? "Click to store current mix"
                                                             : (snapPill.isFilled ? String(snapPill.modelData.name) : "Empty (right-click to store)"))

                                            MouseArea {
                                                id: snapMa
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: (mouse) => {
                                                    if (mouse.button === Qt.RightButton) {
                                                        root._slotMenuIndex = snapPill.slotIdx
                                                        slotMenu.popup()
                                                    } else if (_store && typeof _store.slotClicked === "function") {
                                                        _store.slotClicked(snapPill.slotIdx)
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
            }
        }
    }
}
