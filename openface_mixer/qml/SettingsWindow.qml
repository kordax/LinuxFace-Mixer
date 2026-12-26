import QtQuick
import QtQuick.Controls
import Qt.labs.StyleKit
import QtQuick.Layouts
import QtQuick.Dialogs
import "style"

Window {
    id: settingsWin

    StyleKit.style: LinuxFaceStyle {}
    title: "LinuxFace Mixer Settings"
    width: ThemeTokens.dp(1060)
    height: ThemeTokens.dp(680)
    minimumWidth: ThemeTokens.dp(760)
    minimumHeight: ThemeTokens.dp(480)
    color: ThemeTokens.bg
    visible: store ? Boolean(store.settingsOpen) : false

    onClosing: function(close) {
        if (store) {
            store.settingsOpen = false
        }
        close.accepted = true
    }

    onVisibleChanged: {
        if (visible && store) {
            store.refreshSettings()
            syncOscDraft()
        }
    }

    readonly property string uiFont: ThemeTokens.fontUi
    readonly property string monoFont: ThemeTokens.fontMono
    readonly property bool isWide: width >= ThemeTokens.dp(880)
    readonly property bool desktopIsWide: width >= ThemeTokens.dp(980)

    property int activeTab: 0
    readonly property var tabKeys: ["interface", "control", "desktop", "view", "remote", "files", "about"]

    property string mixStatusMessage: ""
    property bool mixStatusError: false
    property string pendingMixAction: ""
    property bool confirmResetOpen: false
    property string activeDialogAction: ""
    property bool layoutStoreArmed: false

    // Draft OSC fields applied cleanly on button press.
    property bool oscDraftEnabled: false
    property string oscDraftBindHost: "127.0.0.1"
    property string oscDraftPortInText: "7001"
    property string oscDraftTargetHost: ""
    property string oscDraftPortOutText: "9001"
    property string oscDraftError: ""

    function syncTabFromStore() {
        if (!store) {
            return
        }
        var key = String(store.settingsTab || "")
        var idx = tabKeys.indexOf(key)
        if (idx >= 0 && idx !== activeTab) {
            activeTab = idx
        }
    }

    function syncOscDraft() {
        if (!store) {
            return
        }
        oscDraftEnabled = Boolean(store.oscEnabled)
        oscDraftBindHost = String(store.oscBindHost || "127.0.0.1")
        oscDraftPortInText = String(store.oscPortIn || 7001)
        oscDraftTargetHost = String(store.oscTargetHost || "")
        oscDraftPortOutText = String(store.oscPortOut || 9001)
        oscDraftError = ""
    }

    function applyOscDraft() {
        if (!store) {
            return
        }
        var bhost = String(oscDraftBindHost || "").trim()
        if (!bhost) {
            oscDraftError = "Bind address cannot be empty."
            return
        }
        var pinStr = String(oscDraftPortInText || "").trim()
        if (!/^\d+$/.test(pinStr)) {
            oscDraftError = "Incoming port must be an integer (1024-65535)."
            return
        }
        var pin = parseInt(pinStr, 10)
        if (pin < 1024 || pin > 65535) {
            oscDraftError = "Incoming port must be between 1024 and 65535."
            return
        }
        var poutStr = String(oscDraftPortOutText || "").trim()
        if (!/^\d+$/.test(poutStr)) {
            oscDraftError = "Outgoing port must be an integer (1-65535)."
            return
        }
        var pout = parseInt(poutStr, 10)
        if (pout < 1 || pout > 65535) {
            oscDraftError = "Outgoing port must be between 1 and 65535."
            return
        }
        oscDraftError = ""
        store.setOscConfig(
            oscDraftEnabled,
            bhost,
            pin,
            pout,
            String(oscDraftTargetHost || "").trim()
        )
        Qt.callLater(settingsWin.syncOscDraft)
    }

    function handleMixResult(actionLabel, result, fallbackSuccess) {
        if (result === false) {
            setMixStatus(actionLabel + " failed.", true)
            pendingMixAction = ""
            return
        }
        if (result && typeof result === "object") {
            if (result.ok === false || result.error) {
                setMixStatus(String(result.error || (actionLabel + " failed.")), true)
                pendingMixAction = ""
                return
            }
            if (result.message) {
                setMixStatus(String(result.message), false)
                pendingMixAction = ""
                return
            }
        }
        if (store && store.toastText) {
            var t = String(store.toastText)
            var low = t.toLowerCase()
            var isErr = low.indexOf("fail") >= 0 || low.indexOf("could not") >= 0 || low.indexOf("error") >= 0
            setMixStatus(t, isErr)
            pendingMixAction = ""
            return
        }
        setMixStatus(fallbackSuccess, false)
        pendingMixAction = ""
    }

    Component.onCompleted: {
        syncTabFromStore()
        syncOscDraft()
    }

    Connections {
        target: store ? store : null
        ignoreUnknownSignals: true
        function onSettingsTabChanged() {
            settingsWin.syncTabFromStore()
        }
        function onOscEnabledChanged() {
            settingsWin.syncOscDraft()
        }
        function onOscBindHostChanged() {
            settingsWin.syncOscDraft()
        }
        function onOscPortInChanged() {
            settingsWin.syncOscDraft()
        }
        function onOscPortOutChanged() {
            settingsWin.syncOscDraft()
        }
        function onOscTargetHostChanged() {
            settingsWin.syncOscDraft()
        }
        function onToastTextChanged() {
            if (!settingsWin.pendingMixAction || !store || !store.toastText) {
                return
            }
            var msg = String(store.toastText)
            var low = msg.toLowerCase()
            var isErr = low.indexOf("fail") >= 0 || low.indexOf("could not") >= 0 || low.indexOf("error") >= 0
            settingsWin.setMixStatus(msg, isErr)
            settingsWin.pendingMixAction = ""
        }
    }

    readonly property var tabMeta: [
        { key: "interface", title: "Interface", desc: "Engine telemetry, metering point, PipeWire clock, and hardware options." },
        { key: "control", title: "Control Room", desc: "Speaker routing, headphones, reference levels, talkback, and monitoring toggles." },
        { key: "desktop", title: "Desktop Audio", desc: "Virtual playback and recording devices exposed to desktop applications." },
        { key: "view", title: "View", desc: "Themes, UI scale, startup behavior, tray icon, GPU rendering, channels, layouts, and meters." },
        { key: "remote", title: "Remote Control", desc: "Global OSC network control, Mackie Control sharing, and ARC USB status." },
        { key: "files", title: "Mix Files", desc: "Export, import, back up, restore, or reset mixer state and workspace files." },
        { key: "about", title: "About", desc: "Version, Qt 6.12 LTS RHI runtime info, GPU backend, and keyboard shortcuts." }
    ]

    readonly property var scaleChoices: [
        { value: 0.5, label: "50%" },
        { value: 0.75, label: "75%" },
        { value: 1.0, label: "100%" },
        { value: 1.25, label: "125%" },
        { value: 1.5, label: "150%" },
        { value: 1.75, label: "175%" },
        { value: 2.0, label: "200%" }
    ]

    readonly property var trayChoices: [
        { value: "always", label: "Always" },
        { value: "background", label: "In background mode" },
        { value: "never", label: "Never" }
    ]

    readonly property var formatChoices: [
        { value: "mono", label: "Mono" },
        { value: "stereo", label: "Stereo" },
        { value: "quad", label: "Quad" },
        { value: "5.1", label: "5.1" },
        { value: "6.0-front", label: "6.0 Front" },
        { value: "7.1", label: "7.1" },
        { value: "cube", label: "Cube" }
    ]

    readonly property var meteringChoices: [
        { value: 0, label: "Post-FX" },
        { value: 1, label: "Pre-FX" },
        { value: 2, label: "Post-Fader" },
        { value: 3, label: "Pre-Fader" }
    ]

    readonly property var pwRateChoices: [
        { value: 0, label: "Auto" },
        { value: 44100, label: "44.1 kHz" },
        { value: 48000, label: "48 kHz" },
        { value: 88200, label: "88.2 kHz" },
        { value: 96000, label: "96 kHz" },
        { value: 176400, label: "176.4 kHz" },
        { value: 192000, label: "192 kHz" }
    ]

    readonly property var pwBufferChoices: [
        { value: 0, label: "Auto" },
        { value: 32, label: "32 samples" },
        { value: 64, label: "64 samples" },
        { value: 128, label: "128 samples" },
        { value: 256, label: "256 samples" },
        { value: 512, label: "512 samples" },
        { value: 1024, label: "1024 samples" },
        { value: 2048, label: "2048 samples" }
    ]

    readonly property var peakHoldChoices: [
        { value: 0.5, label: "0.5 s" },
        { value: 1.0, label: "1.0 s" },
        { value: 1.5, label: "1.5 s" },
        { value: 2.0, label: "2.0 s" },
        { value: 3.0, label: "3.0 s" },
        { value: 5.0, label: "5.0 s" },
        { value: 9.9, label: "9.9 s" }
    ]

    readonly property var clipAfterChoices: [
        { value: 1, label: "1 sample" },
        { value: 2, label: "2 samples" },
        { value: 3, label: "3 samples" },
        { value: 4, label: "4 samples" },
        { value: 5, label: "5 samples" },
        { value: 10, label: "10 samples" }
    ]

    readonly property var mackieFocusChoices: [
        { value: "hardware", label: "Hardware mixer" },
        { value: "daw", label: "DAW" }
    ]

    readonly property var shortcutsList: [
        { keys: "Ctrl+,", action: "Open or close LinuxFace Mixer Settings" },
        { keys: "Ctrl+1", action: "Switch to Mixer view" },
        { keys: "Ctrl+2", action: "Switch to Routing Matrix view" },
        { keys: "Ctrl+3", action: "Switch to Room EQ view" },
        { keys: "Ctrl+4", action: "Switch to Signal Analyzer view" },
        { keys: "Ctrl+= / +", action: "Increase UI scale" },
        { keys: "Ctrl+-", action: "Decrease UI scale" },
        { keys: "Ctrl+0", action: "Reset UI scale to 100%" },
        { keys: "Esc", action: "Close active dialog or Settings window" },
        { keys: "Ctrl+Q", action: "Quit LinuxFace Mixer" }
    ]

    readonly property var optionalOutputPairs: {
        var res = [{ value: -1, label: "None" }]
        if (store && store.outputPairs) {
            for (var i = 0; i < store.outputPairs.length; i++) {
                res.push(store.outputPairs[i])
            }
        }
        return res
    }

    readonly property var optionalInputChannels: {
        var res = [{ value: -1, label: "None" }]
        if (store && store.inputChannels) {
            for (var i = 0; i < store.inputChannels.length; i++) {
                res.push(store.inputChannels[i])
            }
        }
        return res
    }

    readonly property var optionalInputPairs: {
        var res = []
        if (store && store.inputChannels) {
            var byVal = {}
            for (var i = 0; i < store.inputChannels.length; i++) {
                var item = store.inputChannels[i]
                byVal[Number(itemValue(item))] = itemLabel(item)
            }
            for (var j = 0; j < store.inputChannels.length; j++) {
                var ch = Number(itemValue(store.inputChannels[j]))
                if (ch >= 0 && (ch % 2) === 0 && byVal[ch + 1] !== undefined) {
                    res.push({ value: ch, label: byVal[ch] + " / " + byVal[ch + 1] })
                }
            }
        }
        return res
    }

    function itemLabel(item) {
        if (item === null || item === undefined) {
            return ""
        }
        if (typeof item === "string" || typeof item === "number") {
            return String(item)
        }
        if (item.label !== undefined) {
            return String(item.label)
        }
        if (item.name !== undefined) {
            return String(item.name)
        }
        if (item.key !== undefined) {
            return String(item.key)
        }
        return String(item)
    }

    function itemValue(item) {
        if (item === null || item === undefined) {
            return ""
        }
        if (typeof item === "string" || typeof item === "number" || typeof item === "boolean") {
            return item
        }
        if (item.value !== undefined) {
            return item.value
        }
        if (item.key !== undefined) {
            return item.key
        }
        return itemLabel(item)
    }

    function indexOfValue(list, target) {
        if (!list || !list.length || target === null || target === undefined) {
            return -1
        }
        var targetNum = Number(target)
        var targetIsNum = typeof target === "number" || (String(target).trim() !== "" && !isNaN(targetNum))
        for (var i = 0; i < list.length; i++) {
            var v = itemValue(list[i])
            var vNum = Number(v)
            var vIsNum = typeof v === "number" || (String(v).trim() !== "" && !isNaN(vNum))
            if (targetIsNum && vIsNum) {
                if (Math.abs(vNum - targetNum) < 0.0001) {
                    return i
                }
            } else if (String(v) === String(target)) {
                return i
            }
        }
        return -1
    }

    function statusColor(stateStr) {
        var s = String(stateStr || "").toLowerCase()
        if (s === "ok" || s === "active" || s === "running" || s === "connected" || s === "true") {
            return ThemeTokens.ok
        }
        if (s === "warn" || s === "starting" || s === "muted") {
            return ThemeTokens.warn
        }
        return ThemeTokens.danger
    }

    function shortGpuLabel() {
        var raw = store ? String(store.gpuLabel || "") : ""
        return raw.replace(/^OpenGL\s+\d+\.\d+(?:\.\d+)?\s*-\s*/i, "").trim() || raw || "Unknown"
    }

    function fileUrlToPath(url) {
        var s = String(url || "")
        if (s.indexOf("file://") === 0) {
            return decodeURIComponent(s.substring(7))
        }
        return s
    }

    function openMixFileDialog(action) {
        activeDialogAction = action
        if (action === "export_mix") {
            saveFileDialog.title = "Export Mix"
            saveFileDialog.nameFilters = ["LinuxFace Mixer mix files (*.json)", "All files (*)"]
            saveFileDialog.open()
        } else if (action === "import_mix") {
            openFileDialog.title = "Import Mix"
            openFileDialog.nameFilters = ["LinuxFace Mixer mix files (*.json)", "All files (*)"]
            openFileDialog.open()
        } else if (action === "save_workspace") {
            saveFileDialog.title = "Save Workspace"
            saveFileDialog.nameFilters = ["LinuxFace Mixer workspace (*.lmxws *.json)", "All files (*)"]
            saveFileDialog.open()
        } else if (action === "load_workspace") {
            openFileDialog.title = "Load Workspace"
            openFileDialog.nameFilters = ["LinuxFace Mixer workspace (*.lmxws *.json)", "All files (*)"]
            openFileDialog.open()
        }
    }

    function setMixStatus(msg, isError) {
        mixStatusMessage = msg
        mixStatusError = Boolean(isError)
    }

    function closeSettings() {
        if (store) {
            store.settingsOpen = false
        } else {
            visible = false
        }
    }

    Shortcut {
        sequence: "Escape"
        context: Qt.WindowShortcut
        onActivated: {
            if (settingsWin.confirmResetOpen) {
                settingsWin.confirmResetOpen = false
            } else {
                settingsWin.closeSettings()
            }
        }
    }

    Shortcut {
        sequence: "Ctrl+W"
        context: Qt.WindowShortcut
        onActivated: settingsWin.closeSettings()
    }

    FileDialog {
        id: saveFileDialog
        fileMode: FileDialog.SaveFile
        onAccepted: {
            var path = settingsWin.fileUrlToPath(selectedFile)
            if (!path || !store) {
                return
            }
            if (settingsWin.activeDialogAction === "export_mix") {
                settingsWin.pendingMixAction = "export"
                var expRes = store.exportMixFile(path)
                settingsWin.handleMixResult("Export mix", expRes, "Exported mix to " + path)
            } else if (settingsWin.activeDialogAction === "save_workspace") {
                settingsWin.pendingMixAction = "save_workspace"
                var saveRes = store.saveWorkspaceFile(path)
                settingsWin.handleMixResult("Save workspace", saveRes, "Saved workspace to " + path)
            }
        }
    }

    FileDialog {
        id: openFileDialog
        fileMode: FileDialog.OpenFile
        onAccepted: {
            var path = settingsWin.fileUrlToPath(selectedFile)
            if (!path || !store) {
                return
            }
            if (settingsWin.activeDialogAction === "import_mix") {
                settingsWin.pendingMixAction = "import"
                var impRes = store.importMixFile(path)
                settingsWin.handleMixResult("Import mix", impRes, "Imported mix from " + path)
            } else if (settingsWin.activeDialogAction === "load_workspace") {
                settingsWin.pendingMixAction = "load_workspace"
                var loadRes = store.loadWorkspaceFile(path)
                settingsWin.handleMixResult("Load workspace", loadRes, "Loaded workspace from " + path)
            }
        }
    }

    // ------------------------------------------------------------------ Inline Components
    component SlimScrollBar: ScrollBar {
        id: sb
        policy: ScrollBar.AsNeeded
        implicitWidth: ThemeTokens.dp(8)
        padding: ThemeTokens.dp(2)
        visible: size < 0.999

        background: Rectangle { color: "transparent" }
        contentItem: Rectangle {
            implicitWidth: ThemeTokens.dp(4)
            radius: ThemeTokens.dp(2)
            color: sb.pressed ? ThemeTokens.accent
                 : sb.hovered ? ThemeTokens.soft
                 : ThemeTokens.hairStrong
            opacity: sb.active || sb.hovered || sb.pressed ? 0.95 : 0.6
        }
    }

    component StatusDot: Rectangle {
        property color dotColor: ThemeTokens.muted
        width: ThemeTokens.dp(7)
        height: ThemeTokens.dp(7)
        radius: width / 2
        color: dotColor
        border.width: 1
        border.color: Qt.rgba(dotColor.r, dotColor.g, dotColor.b, 0.35)
    }

    component SectionCard: Rectangle {
        id: cardRoot
        property string heading: ""
        property string subtitle: ""
        default property alias body: innerCol.data

        color: ThemeTokens.panel
        border.width: 1
        border.color: ThemeTokens.hair
        radius: ThemeTokens.radiusLg
        implicitHeight: outerCol.implicitHeight + ThemeTokens.dp(28)
        Layout.fillWidth: true

        ColumnLayout {
            id: outerCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: ThemeTokens.dp(14)
            spacing: ThemeTokens.dp(10)

            ColumnLayout {
                visible: cardRoot.heading.length > 0 || cardRoot.subtitle.length > 0
                Layout.fillWidth: true
                spacing: ThemeTokens.dp(3)

                Text {
                    visible: cardRoot.heading.length > 0
                    text: cardRoot.heading.toUpperCase()
                    font.family: settingsWin.uiFont
                    font.pixelSize: ThemeTokens.dp(10)
                    font.weight: Font.DemiBold
                    font.letterSpacing: 0.9
                    color: ThemeTokens.dim
                    Layout.fillWidth: true
                }

                Text {
                    visible: cardRoot.subtitle.length > 0
                    text: cardRoot.subtitle
                    font.family: settingsWin.uiFont
                    font.pixelSize: ThemeTokens.dp(11)
                    color: ThemeTokens.muted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
            }

            ColumnLayout {
                id: innerCol
                Layout.fillWidth: true
                spacing: ThemeTokens.dp(8)
            }
        }
    }

    component MetricRow: RowLayout {
        property string label: ""
        property string value: "-"
        property color valueColor: ThemeTokens.text
        property bool mono: true

        Layout.fillWidth: true
        spacing: ThemeTokens.dp(12)

        Text {
            text: label
            font.family: settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            color: ThemeTokens.soft
            Layout.fillWidth: true
            elide: Text.ElideRight
        }

        Text {
            text: value
            font.family: mono ? settingsWin.monoFont : settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            font.features: mono ? ({ "tnum": 1 }) : ({})
            color: valueColor
            horizontalAlignment: Text.AlignRight
            elide: Text.ElideMiddle
            Layout.maximumWidth: ThemeTokens.dp(300)
        }
    }

    component StyledButton: Button {
        id: btn
        property string variant: "default"

        implicitHeight: ThemeTokens.dp(30)
        leftPadding: ThemeTokens.dp(12)
        rightPadding: ThemeTokens.dp(12)
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus

        readonly property color baseBg: variant === "primary" ? ThemeTokens.accent
            : variant === "danger" ? Qt.rgba(ThemeTokens.danger.r, ThemeTokens.danger.g, ThemeTokens.danger.b, 0.16)
            : ThemeTokens.bgElev
        readonly property color hoverBg: variant === "primary" ? Qt.lighter(ThemeTokens.accent, 1.08)
            : variant === "danger" ? Qt.rgba(ThemeTokens.danger.r, ThemeTokens.danger.g, ThemeTokens.danger.b, 0.28)
            : Qt.lighter(ThemeTokens.bgElev, 1.18)
        readonly property color baseBorder: variant === "primary" ? ThemeTokens.accent
            : variant === "danger" ? Qt.rgba(ThemeTokens.danger.r, ThemeTokens.danger.g, ThemeTokens.danger.b, 0.5)
            : ThemeTokens.hairStrong
        readonly property color fgColor: variant === "primary" ? ThemeTokens.accentInk
            : variant === "danger" ? ThemeTokens.danger
            : ThemeTokens.text

        contentItem: Text {
            text: btn.text
            font.family: settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            font.weight: btn.variant === "primary" ? Font.DemiBold : Font.Medium
            color: btn.enabled ? btn.fgColor : ThemeTokens.muted
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        background: Rectangle {
            radius: ThemeTokens.radiusMd
            color: !btn.enabled ? ThemeTokens.well
                 : btn.down ? Qt.darker(btn.baseBg, 1.12)
                 : btn.hovered ? btn.hoverBg
                 : btn.baseBg
            border.width: btn.activeFocus ? 2 : 1
            border.color: btn.activeFocus ? ThemeTokens.accent : btn.baseBorder
        }
    }

    component ChipToggle: Button {
        id: chip
        checkable: false
        property color activeColor: ThemeTokens.accent
        property color activeInk: ThemeTokens.accentInk

        implicitHeight: ThemeTokens.dp(32)
        leftPadding: ThemeTokens.dp(12)
        rightPadding: ThemeTokens.dp(12)
        hoverEnabled: true

        contentItem: RowLayout {
            spacing: ThemeTokens.dp(6)

            Rectangle {
                width: ThemeTokens.dp(6)
                height: ThemeTokens.dp(6)
                radius: width / 2
                color: chip.checked ? chip.activeInk : ThemeTokens.muted
                opacity: chip.checked ? 0.9 : 0.6
            }

            Text {
                text: chip.text
                font.family: settingsWin.uiFont
                font.pixelSize: ThemeTokens.dp(12)
                font.weight: Font.Medium
                color: chip.checked ? chip.activeInk : ThemeTokens.text
            }
        }

        background: Rectangle {
            radius: ThemeTokens.radiusMd
            color: chip.checked ? chip.activeColor
                 : chip.hovered ? ThemeTokens.card
                 : ThemeTokens.well
            border.width: 1
            border.color: chip.checked ? chip.activeColor : ThemeTokens.hairStrong
        }
    }

    component StyledCheckBox: CheckBox {
        id: cb
        checkable: false
        spacing: text.length > 0 ? ThemeTokens.dp(8) : 0
        hoverEnabled: true
        leftPadding: 0
        rightPadding: text.length > 0 ? ThemeTokens.dp(4) : 0
        topPadding: ThemeTokens.dp(2)
        bottomPadding: ThemeTokens.dp(2)
        implicitWidth: text.length > 0
            ? (indicator.implicitWidth + spacing + contentItem.implicitWidth + leftPadding + rightPadding)
            : (indicator.implicitWidth + leftPadding + rightPadding)

        indicator: Rectangle {
            implicitWidth: ThemeTokens.dp(16)
            implicitHeight: ThemeTokens.dp(16)
            x: cb.leftPadding
            y: Math.round((cb.height - height) / 2)
            radius: ThemeTokens.radiusSm
            color: cb.checked ? ThemeTokens.accent : ThemeTokens.well
            border.width: 1
            border.color: cb.checked ? ThemeTokens.accent
                        : cb.hovered || cb.activeFocus ? ThemeTokens.hairStrong
                        : ThemeTokens.hair

            Canvas {
                anchors.fill: parent
                visible: cb.checked
                property color tickColor: ThemeTokens.accentInk
                onTickColorChanged: requestPaint()
                onWidthChanged: requestPaint()
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    ctx.strokeStyle = tickColor
                    ctx.lineWidth = Math.max(1.6, width * 0.14)
                    ctx.lineCap = "round"
                    ctx.lineJoin = "round"
                    ctx.beginPath()
                    ctx.moveTo(width * 0.24, height * 0.52)
                    ctx.lineTo(width * 0.43, height * 0.72)
                    ctx.lineTo(width * 0.78, height * 0.30)
                    ctx.stroke()
                }
            }
        }

        contentItem: Text {
            text: cb.text
            font.family: settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            color: cb.enabled ? ThemeTokens.text : ThemeTokens.muted
            verticalAlignment: Text.AlignVCenter
            leftPadding: cb.indicator.width + (cb.text.length > 0 ? cb.spacing : 0)
            wrapMode: Text.WordWrap
        }
    }

    component StyledTextField: TextField {
        id: tf
        implicitHeight: ThemeTokens.dp(30)
        leftPadding: ThemeTokens.dp(9)
        rightPadding: ThemeTokens.dp(9)
        topPadding: ThemeTokens.dp(4)
        bottomPadding: ThemeTokens.dp(4)
        color: ThemeTokens.text
        placeholderTextColor: ThemeTokens.muted
        selectionColor: ThemeTokens.accent
        selectedTextColor: ThemeTokens.accentInk
        selectByMouse: true
        clip: true
        horizontalAlignment: TextInput.AlignLeft
        font.family: settingsWin.uiFont
        font.pixelSize: ThemeTokens.dp(12)

        function pinStart() {
            if (!activeFocus) {
                cursorPosition = 0
                ensureVisible(0)
            }
        }

        Component.onCompleted: {
            cursorPosition = 0
            ensureVisible(0)
            Qt.callLater(pinStart)
        }
        onTextChanged: {
            if (!activeFocus) {
                cursorPosition = 0
                ensureVisible(0)
            }
            Qt.callLater(pinStart)
        }
        onWidthChanged: Qt.callLater(pinStart)
        onEditingFinished: Qt.callLater(pinStart)
        onActiveFocusChanged: {
            if (!activeFocus) {
                Qt.callLater(pinStart)
            }
        }

        ToolTip.visible: hovered && text.length > 0
        ToolTip.delay: 450
        ToolTip.text: text

        background: Rectangle {
            radius: ThemeTokens.radiusSm
            color: ThemeTokens.well
            border.width: tf.activeFocus ? 1.5 : 1
            border.color: tf.activeFocus ? ThemeTokens.accent
                        : tf.hovered ? ThemeTokens.hairStrong
                        : ThemeTokens.hair
        }
    }

    component WideComboBox: ComboBox {
        id: combo
        property var itemsData: []
        property var selectedValue: null
        signal valueActivated(var val)

        model: itemsData
        textRole: ""
        implicitHeight: ThemeTokens.dp(30)
        leftPadding: ThemeTokens.dp(10)
        rightPadding: ThemeTokens.dp(26)
        hoverEnabled: true

        function syncIndex() {
            if (typeof settingsWin === "undefined" || !settingsWin) {
                return
            }
            var idx = settingsWin.indexOfValue(itemsData, selectedValue)
            currentIndex = idx >= 0 ? idx : (itemsData && itemsData.length > 0 ? 0 : -1)
        }

        Component.onCompleted: {
            syncIndex()
            Qt.callLater(syncIndex)
        }
        onModelChanged: {
            syncIndex()
            Qt.callLater(syncIndex)
        }
        onItemsDataChanged: {
            syncIndex()
            Qt.callLater(syncIndex)
        }
        onSelectedValueChanged: {
            syncIndex()
            Qt.callLater(syncIndex)
        }
        onActivated: (idx) => {
            if (itemsData && idx >= 0 && idx < itemsData.length) {
                valueActivated(settingsWin.itemValue(itemsData[idx]))
            }
            Qt.callLater(syncIndex)
        }

        Connections {
            target: (typeof store !== "undefined" && store) ? store : null
            ignoreUnknownSignals: true
            function onRevisionChanged() {
                combo.syncIndex()
            }
        }

        displayText: (currentIndex >= 0 && itemsData && currentIndex < itemsData.length)
            ? settingsWin.itemLabel(itemsData[currentIndex]) : ""

        contentItem: Text {
            text: combo.displayText
            color: combo.enabled ? ThemeTokens.text : ThemeTokens.muted
            font.family: settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        indicator: Canvas {
            x: combo.width - width - ThemeTokens.dp(8)
            y: Math.round((combo.height - height) / 2)
            width: ThemeTokens.dp(10)
            height: ThemeTokens.dp(6)
            property color chevCol: combo.hovered ? ThemeTokens.text : ThemeTokens.soft
            onChevColChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                ctx.strokeStyle = chevCol
                ctx.lineWidth = 1.5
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
            border.width: combo.activeFocus || combo.popup.visible ? 1.5 : 1
            border.color: combo.activeFocus || combo.popup.visible ? ThemeTokens.accent
                        : combo.hovered ? ThemeTokens.hairStrong
                        : ThemeTokens.hair
        }

        delegate: ItemDelegate {
            width: combo.popup.width
            height: ThemeTokens.dp(28)
            highlighted: combo.highlightedIndex === index
            contentItem: Text {
                text: settingsWin.itemLabel(modelData)
                color: highlighted ? ThemeTokens.accentInk : ThemeTokens.text
                font.family: settingsWin.uiFont
                font.pixelSize: ThemeTokens.dp(12)
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            background: Rectangle {
                color: highlighted ? ThemeTokens.accent : "transparent"
                radius: ThemeTokens.radiusSm
            }
        }

        popup: Popup {
            y: combo.height + ThemeTokens.dp(3)
            width: Math.max(combo.width, ThemeTokens.dp(180))
            implicitHeight: Math.min(contentItem.implicitHeight + ThemeTokens.dp(8), ThemeTokens.dp(260))
            padding: ThemeTokens.dp(4)

            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: combo.popup.visible ? combo.delegateModel : null
                currentIndex: combo.highlightedIndex
                ScrollIndicator.vertical: ScrollIndicator {}
            }

            background: Rectangle {
                color: ThemeTokens.bgElev
                border.width: 1
                border.color: ThemeTokens.hairStrong
                radius: ThemeTokens.radiusMd
            }
        }
    }

    component FormRow: RowLayout {
        property string label: ""
        property real labelWidth: ThemeTokens.dp(146)
        default property alias control: slot.data

        Layout.fillWidth: true
        spacing: ThemeTokens.dp(10)

        Text {
            text: label
            font.family: settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            color: ThemeTokens.soft
            Layout.preferredWidth: labelWidth
            elide: Text.ElideRight
        }

        RowLayout {
            id: slot
            Layout.fillWidth: true
            spacing: ThemeTokens.dp(6)
        }
    }

    component DbSliderRow: RowLayout {
        id: dbr
        property string label: ""
        property real value: 0.0
        property real minVal: -40.0
        property real maxVal: 0.0
        property real step: 0.5
        signal valueEdited(real val)

        Layout.fillWidth: true
        spacing: ThemeTokens.dp(10)

        Text {
            text: dbr.label
            font.family: settingsWin.uiFont
            font.pixelSize: ThemeTokens.dp(12)
            color: ThemeTokens.soft
            Layout.preferredWidth: ThemeTokens.dp(136)
        }

        Slider {
            id: dbSlider
            Layout.fillWidth: true
            from: dbr.minVal
            to: dbr.maxVal
            stepSize: dbr.step
            value: dbr.value
            onMoved: {
                dbr.valueEdited(Math.round(value * 2) / 2)
                Qt.callLater(function() {
                    if (!dbSlider.pressed) {
                        dbSlider.value = dbr.value
                    }
                })
            }
            onPressedChanged: {
                if (!pressed) {
                    dbSlider.value = dbr.value
                }
            }
            Connections {
                target: (typeof store !== "undefined" && store) ? store : null
                ignoreUnknownSignals: true
                function onRevisionChanged() {
                    if (!dbSlider.pressed) {
                        dbSlider.value = dbr.value
                    }
                }
            }
        }

        Text {
            text: dbr.value.toFixed(1) + " dB"
            font.family: settingsWin.monoFont
            font.pixelSize: ThemeTokens.dp(11)
            font.features: ({ "tnum": 1 })
            color: ThemeTokens.text
            Layout.preferredWidth: ThemeTokens.dp(62)
            horizontalAlignment: Text.AlignRight
        }
    }

    component NavIcon: Canvas {
        property string iconKey: ""
        property color strokeColor: ThemeTokens.soft
        width: ThemeTokens.dp(16)
        height: ThemeTokens.dp(16)
        onStrokeColorChanged: requestPaint()
        onIconKeyChanged: requestPaint()
        onWidthChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            ctx.save()
            ctx.scale(width / 16.0, height / 16.0)
            ctx.strokeStyle = strokeColor
            ctx.lineWidth = 1.45
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            if (iconKey === "interface") {
                ctx.strokeRect(1.5, 4.5, 13, 7)
                ctx.beginPath()
                ctx.arc(4.8, 8, 1.0, 0, Math.PI * 2)
                ctx.moveTo(8, 8); ctx.lineTo(12.2, 8)
                ctx.stroke()
            } else if (iconKey === "control") {
                ctx.beginPath()
                ctx.arc(8, 8.8, 5, Math.PI, 0, false)
                ctx.stroke()
                ctx.strokeRect(2.2, 8.8, 2.2, 4.2)
                ctx.strokeRect(11.6, 8.8, 2.2, 4.2)
            } else if (iconKey === "desktop") {
                ctx.strokeRect(2, 2.5, 12, 8.5)
                ctx.beginPath()
                ctx.moveTo(5.5, 13.5); ctx.lineTo(10.5, 13.5)
                ctx.moveTo(8, 11); ctx.lineTo(8, 13.5)
                ctx.stroke()
            } else if (iconKey === "view") {
                ctx.beginPath()
                ctx.moveTo(3.5, 2.5); ctx.lineTo(3.5, 13.5)
                ctx.moveTo(8, 2.5); ctx.lineTo(8, 13.5)
                ctx.moveTo(12.5, 2.5); ctx.lineTo(12.5, 13.5)
                ctx.moveTo(2, 6); ctx.lineTo(5, 6)
                ctx.moveTo(6.5, 10.5); ctx.lineTo(9.5, 10.5)
                ctx.moveTo(11, 5); ctx.lineTo(14, 5)
                ctx.stroke()
            } else if (iconKey === "remote") {
                ctx.beginPath()
                ctx.arc(8, 12.2, 1.1, 0, Math.PI * 2)
                ctx.stroke()
                ctx.beginPath()
                ctx.arc(8, 12.2, 4.0, Math.PI * 1.22, Math.PI * 1.78, false)
                ctx.stroke()
                ctx.beginPath()
                ctx.arc(8, 12.2, 7.2, Math.PI * 1.20, Math.PI * 1.80, false)
                ctx.stroke()
            } else if (iconKey === "files") {
                ctx.beginPath()
                ctx.moveTo(2, 4.2); ctx.lineTo(6.2, 4.2); ctx.lineTo(7.8, 6); ctx.lineTo(14, 6)
                ctx.lineTo(14, 12.8); ctx.lineTo(2, 12.8); ctx.closePath()
                ctx.stroke()
            } else {
                ctx.beginPath()
                ctx.arc(8, 8, 6, 0, Math.PI * 2)
                ctx.moveTo(8, 7.3); ctx.lineTo(8, 11.2)
                ctx.stroke()
                ctx.beginPath()
                ctx.arc(8, 4.8, 0.7, 0, Math.PI * 2)
                ctx.fillStyle = strokeColor
                ctx.fill()
            }
            ctx.restore()
        }
    }

    // ------------------------------------------------------------------ Root Layout
    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Sidebar
        Rectangle {
            id: sidebar
            Layout.preferredWidth: ThemeTokens.dp(224)
            Layout.fillHeight: true
            color: ThemeTokens.card

            Rectangle {
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.right: parent.right
                width: 1
                color: ThemeTokens.hair
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: ThemeTokens.dp(12)
                spacing: ThemeTokens.dp(10)

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: ThemeTokens.dp(2)

                    Text {
                        text: "LinuxFace Mixer"
                        font.family: settingsWin.uiFont
                        font.pixelSize: ThemeTokens.dp(11)
                        font.weight: Font.DemiBold
                        color: ThemeTokens.accent
                    }

                    Text {
                        text: "Settings"
                        font.family: settingsWin.uiFont
                        font.pixelSize: ThemeTokens.dp(18)
                        font.weight: Font.DemiBold
                        color: ThemeTokens.text
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: ThemeTokens.dp(4)

                    Text {
                        text: "DEVICE"
                        font.family: settingsWin.uiFont
                        font.pixelSize: ThemeTokens.dp(10)
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.9
                        color: ThemeTokens.dim
                    }

                    WideComboBox {
                        Layout.fillWidth: true
                        itemsData: store ? store.devicesList : []
                        selectedValue: store ? store.deviceKey : ""
                        onValueActivated: (val) => {
                            if (store) {
                                store.switchDevice(String(val))
                            }
                        }
                    }
                }

                Rectangle { Layout.fillWidth: true; height: 1; color: ThemeTokens.hair }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: ThemeTokens.dp(3)

                    Repeater {
                        model: settingsWin.tabMeta
                        delegate: Rectangle {
                            id: navRow
                            required property var modelData
                            required property int index
                            readonly property bool selected: settingsWin.activeTab === index

                            Layout.fillWidth: true
                            height: ThemeTokens.dp(34)
                            radius: ThemeTokens.radiusMd
                            color: selected ? Qt.rgba(ThemeTokens.accent.r, ThemeTokens.accent.g, ThemeTokens.accent.b, 0.14)
                                 : navMouse.containsMouse ? ThemeTokens.panel
                                 : "transparent"

                            Rectangle {
                                visible: navRow.selected
                                width: ThemeTokens.dp(3)
                                height: ThemeTokens.dp(18)
                                radius: 1.5
                                color: ThemeTokens.accent
                                anchors.left: parent.left
                                anchors.leftMargin: ThemeTokens.dp(3)
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: ThemeTokens.dp(12)
                                anchors.rightMargin: ThemeTokens.dp(10)
                                spacing: ThemeTokens.dp(9)

                                NavIcon {
                                    iconKey: navRow.modelData.key
                                    strokeColor: navRow.selected ? ThemeTokens.accent
                                               : navMouse.containsMouse ? ThemeTokens.text
                                               : ThemeTokens.soft
                                }

                                Text {
                                    text: navRow.modelData.title
                                    font.family: settingsWin.uiFont
                                    font.pixelSize: ThemeTokens.dp(12)
                                    font.weight: navRow.selected ? Font.DemiBold : Font.Medium
                                    color: navRow.selected ? ThemeTokens.text : ThemeTokens.soft
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                            }

                            MouseArea {
                                id: navMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    settingsWin.activeTab = navRow.index
                                    if (store) {
                                        store.settingsTab = settingsWin.tabKeys[navRow.index]
                                    }
                                }
                            }
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                // Live status footer
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: statusCol.implicitHeight + ThemeTokens.dp(16)
                    radius: ThemeTokens.radiusMd
                    color: ThemeTokens.panel
                    border.width: 1
                    border.color: ThemeTokens.hair

                    ColumnLayout {
                        id: statusCol
                        anchors.fill: parent
                        anchors.margins: ThemeTokens.dp(8)
                        spacing: ThemeTokens.dp(5)

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(7)
                            StatusDot { dotColor: settingsWin.statusColor(store ? store.hwState : "offline") }
                            Text {
                                text: "Hardware"
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.muted
                                Layout.fillWidth: true
                            }
                            Text {
                                text: store ? String(store.hwText || "Offline") : "Offline"
                                font.family: settingsWin.monoFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.soft
                                elide: Text.ElideRight
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(7)
                            StatusDot { dotColor: (store && store.engineRunning) ? ThemeTokens.ok : ThemeTokens.danger }
                            Text {
                                text: "Engine"
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.muted
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (store && store.engineRunning) ? "Running" : "Stopped"
                                font.family: settingsWin.monoFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.soft
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(7)
                            StatusDot { dotColor: settingsWin.statusColor(store ? store.desktopAudioState : "muted") }
                            Text {
                                text: "Desktop Audio"
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.muted
                                Layout.fillWidth: true
                            }
                            Text {
                                text: store ? String(store.desktopAudioLabel || "Unknown") : "Unknown"
                                font.family: settingsWin.monoFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.soft
                                elide: Text.ElideRight
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: ThemeTokens.dp(7)
                            StatusDot { dotColor: (store && store.gpuAccel) ? ThemeTokens.ok : ThemeTokens.warn }
                            Text {
                                text: "GPU"
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.muted
                            }
                            Text {
                                text: settingsWin.shortGpuLabel()
                                font.family: settingsWin.monoFont
                                font.pixelSize: ThemeTokens.dp(9)
                                color: ThemeTokens.soft
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignRight
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }

        // Main Content Pane
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Header
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(62)
                color: ThemeTokens.bg

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: ThemeTokens.hair
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: ThemeTokens.dp(22)
                    anchors.rightMargin: ThemeTokens.dp(20)
                    spacing: ThemeTokens.dp(12)

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: ThemeTokens.dp(2)

                        Text {
                            text: settingsWin.tabMeta[settingsWin.activeTab].title
                            font.family: settingsWin.uiFont
                            font.pixelSize: ThemeTokens.dp(19)
                            font.weight: Font.DemiBold
                            color: ThemeTokens.text
                        }

                        Text {
                            text: settingsWin.tabMeta[settingsWin.activeTab].desc
                            font.family: settingsWin.uiFont
                            font.pixelSize: ThemeTokens.dp(11)
                            color: ThemeTokens.muted
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }

                    StyledButton {
                        text: "Close"
                        onClicked: settingsWin.closeSettings()
                    }
                }
            }

            // Scrollable Page Stack
            Flickable {
                id: pageFlick
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: pageStack.implicitHeight + ThemeTokens.dp(36)
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: SlimScrollBar {}

                Item {
                    id: pageStack
                    width: pageFlick.width
                    implicitHeight: {
                        var children = [pageInterface, pageControl, pageDesktop, pageView, pageRemote, pageFiles, pageAbout]
                        var cur = children[settingsWin.activeTab]
                        return cur ? cur.implicitHeight : ThemeTokens.dp(300)
                    }

                    // ================= 1. INTERFACE =================
                    GridLayout {
                        id: pageInterface
                        visible: settingsWin.activeTab === 0
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        columns: settingsWin.isWide ? 2 : 1
                        columnSpacing: ThemeTokens.dp(14)
                        rowSpacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "Engine & Status"
                            subtitle: "Live telemetry from the low-latency SHM audio routing engine."
                            Layout.alignment: Qt.AlignTop

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(8)
                                StatusDot { dotColor: (store && store.engineRunning) ? ThemeTokens.ok : ThemeTokens.danger }
                                Text {
                                    text: (store && store.engineRunning) ? "Engine running" : "Engine stopped"
                                    font.family: settingsWin.uiFont
                                    font.pixelSize: ThemeTokens.dp(13)
                                    font.weight: Font.Medium
                                    color: ThemeTokens.text
                                    Layout.fillWidth: true
                                }
                                StyledButton {
                                    text: "Restart engine"
                                    onClicked: { if (store) store.restartEngine() }
                                }
                            }

                            Rectangle { Layout.fillWidth: true; height: 1; color: ThemeTokens.hair }

                            MetricRow {
                                label: "Sample rate"
                                value: store ? String(store.rateText) : "-"
                            }
                            MetricRow {
                                label: "Active routes"
                                value: store ? String(store.hwRoutes) : "0"
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(4)
                                MetricRow {
                                    label: "DSP load"
                                    value: {
                                        if (!store) return "0%"
                                        var s = Math.round(store.dspLoadPct) + "%"
                                        if (store.dspVersion > 0) s += " (v" + store.dspVersion + ")"
                                        return s
                                    }
                                    valueColor: (store && store.dspLoadPct >= 85) ? ThemeTokens.danger : ThemeTokens.text
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    height: ThemeTokens.dp(5)
                                    radius: ThemeTokens.dp(3)
                                    color: ThemeTokens.well
                                    Rectangle {
                                        width: parent.width * Math.max(0.02, Math.min(1.0, (store ? store.dspLoadPct : 0) / 100.0))
                                        height: parent.height
                                        radius: parent.radius
                                        color: (store && store.dspLoadPct >= 85) ? ThemeTokens.danger
                                             : (store && store.dspLoadPct >= 65) ? ThemeTokens.warn
                                             : ThemeTokens.ok
                                    }
                                }
                            }

                            MetricRow {
                                label: "Hardware sync"
                                value: store ? String(store.hwText || "Offline") : "Offline"
                                valueColor: settingsWin.statusColor(store ? store.hwState : "offline")
                            }

                            Rectangle { Layout.fillWidth: true; height: 1; color: ThemeTokens.hair }

                            FormRow {
                                label: "Metering point"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.meteringChoices
                                    selectedValue: store ? store.meterMode : 0
                                    onValueActivated: (val) => {
                                        if (store) store.setMeterMode(Number(val))
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            spacing: ThemeTokens.dp(14)

                            SectionCard {
                                heading: "PipeWire Clock & Profile"
                                subtitle: "Global sample rate, buffer size, and card profile settings."

                                FormRow {
                                    label: "PipeWire sample rate"
                                    WideComboBox {
                                        Layout.fillWidth: true
                                        itemsData: settingsWin.pwRateChoices
                                        selectedValue: store ? store.pwRate : 0
                                        onValueActivated: (val) => {
                                            if (store) store.setPipeWireRate(Number(val))
                                        }
                                    }
                                }

                                FormRow {
                                    label: "PipeWire buffer"
                                    WideComboBox {
                                        Layout.fillWidth: true
                                        itemsData: settingsWin.pwBufferChoices
                                        selectedValue: store ? store.pwQuantum : 0
                                        onValueActivated: (val) => {
                                            if (store) store.setPipeWireQuantum(Number(val))
                                        }
                                    }
                                }

                                StyledCheckBox {
                                    visible: Boolean(store && store.proAudioAvailable)
                                    text: "Record all inputs (Pro Audio card profile)"
                                    checked: Boolean(store && store.proAudio)
                                    onClicked: {
                                        if (store) store.setProAudio(!checked)
                                    }
                                }
                            }

                            SectionCard {
                                heading: "Hardware Options"
                                subtitle: "Clock source and digital I/O options stored directly on the RME interface."

                                FormRow {
                                    label: "Clock source"
                                    WideComboBox {
                                        Layout.fillWidth: true
                                        itemsData: (store && store.hwInfo && store.hwInfo.clockSources) ? store.hwInfo.clockSources : [{ key: "internal", label: "Internal" }]
                                        selectedValue: store ? store.clockSource : "internal"
                                        onValueActivated: (val) => {
                                            if (store) store.setHwGlobal("clock", String(val))
                                        }
                                    }
                                }

                                Repeater {
                                    model: (store && store.hwOptionRows) ? store.hwOptionRows : []
                                    delegate: FormRow {
                                        required property var modelData
                                        label: String(modelData.label || "")
                                        WideComboBox {
                                            Layout.fillWidth: true
                                            itemsData: modelData.items || []
                                            selectedValue: modelData.value
                                            onValueActivated: (val) => {
                                                if (store) store.setHwGlobal(String(modelData.key), val)
                                            }
                                        }
                                    }
                                }

                                StyledCheckBox {
                                    visible: Boolean(store && store.hasWordSingle)
                                    text: "Word clock out: single speed"
                                    checked: Boolean(store && store.hwInfo && store.hwInfo.word_single)
                                    onClicked: {
                                        if (store) store.setHwGlobal("word_single", !checked)
                                    }
                                }
                            }
                        }
                    }

                    // ================= 2. CONTROL ROOM =================
                    GridLayout {
                        id: pageControl
                        visible: settingsWin.activeTab === 1
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        columns: settingsWin.isWide ? 2 : 1
                        columnSpacing: ThemeTokens.dp(14)
                        rowSpacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "Routing Assignments"
                            subtitle: "Physical outputs and talkback microphone assigned to Control Room controls."
                            Layout.alignment: Qt.AlignTop

                            FormRow {
                                label: "Main Out"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.optionalOutputPairs
                                    selectedValue: store ? store.crMainOut : -1
                                    onValueActivated: (val) => { if (store) store.setControlRoomConfig("main", Number(val)) }
                                }
                            }
                            FormRow {
                                label: "Speaker B"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.optionalOutputPairs
                                    selectedValue: store ? store.crSpeakerBOut : -1
                                    onValueActivated: (val) => { if (store) store.setControlRoomConfig("main_b", Number(val)) }
                                }
                            }
                            FormRow {
                                label: "Phones"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.optionalOutputPairs
                                    selectedValue: store ? store.crPhonesOut : -1
                                    onValueActivated: (val) => { if (store) store.setControlRoomConfig("phones_primary", Number(val)) }
                                }
                            }
                            FormRow {
                                label: "Talkback Mic"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.optionalInputChannels
                                    selectedValue: store ? store.crTalkbackSrc : -1
                                    onValueActivated: (val) => { if (store) store.setControlRoomConfig("talkback_src", Number(val)) }
                                }
                            }
                            FormRow {
                                label: "Ext In Source"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.optionalInputPairs
                                    selectedValue: (store && store.crExtSrc !== undefined) ? store.crExtSrc : 0
                                    onValueActivated: (val) => { if (store) store.setControlRoomConfig("ext_src", Number(val)) }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            spacing: ThemeTokens.dp(14)

                            SectionCard {
                                heading: "Reference Levels"
                                subtitle: "Monitor attenuation and recall levels in dB."

                                DbSliderRow {
                                    label: "Dim reduction"
                                    minVal: -40.0
                                    maxVal: 0.0
                                    value: store ? store.crDimDb : -20.0
                                    onValueEdited: (val) => { if (store) store.setControlRoomConfig("dim_db", val) }
                                }
                                DbSliderRow {
                                    label: "Recall level"
                                    minVal: -65.0
                                    maxVal: 6.0
                                    value: store ? store.crRecallDb : -10.0
                                    onValueEdited: (val) => { if (store) store.setControlRoomConfig("recall_db", val) }
                                }
                                DbSliderRow {
                                    label: "Talkback dim"
                                    minVal: -40.0
                                    maxVal: 0.0
                                    value: store ? store.crTalkbackDimDb : -20.0
                                    onValueEdited: (val) => { if (store) store.setControlRoomConfig("talkback_dim_db", val) }
                                }
                                DbSliderRow {
                                    label: "Talkback gain"
                                    minVal: -65.0
                                    maxVal: 6.0
                                    value: (store && store.crTalkbackGain !== undefined) ? store.crTalkbackGain : 0.0
                                    onValueEdited: (val) => { if (store) store.setControlRoomConfig("talkback_gain", val) }
                                }
                            }

                            SectionCard {
                                heading: "Live Monitor Switches"
                                subtitle: "Instant access to active monitoring bus states."

                                Flow {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(8)

                                    ChipToggle {
                                        text: "Dim"
                                        checked: Boolean(store && store.dimOn)
                                        onClicked: { if (store) store.toggleDim() }
                                    }
                                    StyledButton {
                                        text: "Recall Main"
                                        onClicked: { if (store) store.recallMain() }
                                    }
                                    ChipToggle {
                                        text: "Speaker B"
                                        enabled: Boolean(store && store.speakerBAvailable)
                                        checked: Boolean(store && store.speakerBOn)
                                        onClicked: { if (store) store.toggleSpeakerB() }
                                    }
                                    ChipToggle {
                                        text: "Talkback"
                                        activeColor: ThemeTokens.danger
                                        activeInk: "#ffffff"
                                        checked: Boolean(store && store.talkbackOn)
                                        onClicked: { if (store) store.toggleTalkback() }
                                    }
                                    ChipToggle {
                                        text: "Mono"
                                        checked: Boolean(store && store.monoOn)
                                        onClicked: { if (store) store.toggleMono() }
                                    }
                                    ChipToggle {
                                        text: "Ext In"
                                        checked: Boolean(store && store.extInOn)
                                        onClicked: { if (store) store.toggleExtIn() }
                                    }
                                }
                            }
                        }
                    }

                    // ================= 3. DESKTOP AUDIO =================
                    GridLayout {
                        id: pageDesktop
                        visible: settingsWin.activeTab === 2
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        columns: settingsWin.desktopIsWide ? 2 : 1
                        columnSpacing: ThemeTokens.dp(14)
                        rowSpacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "Outputs"
                            subtitle: "Programs play to these devices in your desktop sound settings."
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: 1

                            Text {
                                visible: Boolean(store && store.desktopAudioNoteOut && store.desktopAudioNoteOut.length > 0)
                                text: store ? String(store.desktopAudioNoteOut) : ""
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(11)
                                color: ThemeTokens.muted
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            Repeater {
                                model: (store && store.desktopOutputs) ? store.desktopOutputs : []
                                delegate: Rectangle {
                                    id: outCard
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: outCol.implicitHeight + ThemeTokens.dp(18)
                                    color: ThemeTokens.card
                                    border.width: 1
                                    border.color: ThemeTokens.hair
                                    radius: ThemeTokens.radiusMd

                                    ColumnLayout {
                                        id: outCol
                                        anchors.fill: parent
                                        anchors.margins: ThemeTokens.dp(9)
                                        spacing: ThemeTokens.dp(8)

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: ThemeTokens.dp(8)

                                            StyledCheckBox {
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: ThemeTokens.dp(18)
                                                checked: Boolean(outCard.modelData.enabled)
                                                onClicked: {
                                                    if (store) store.updateDesktopDevice(String(outCard.modelData.id), "enabled", !checked)
                                                }
                                            }

                                            StyledTextField {
                                                Layout.fillWidth: true
                                                Layout.minimumWidth: ThemeTokens.dp(180)
                                                text: String(outCard.modelData.name || "")
                                                placeholderText: "Output name"
                                                onEditingFinished: {
                                                    if (store) store.updateDesktopDevice(String(outCard.modelData.id), "name", text)
                                                }
                                            }

                                            StyledButton {
                                                variant: "danger"
                                                text: "x"
                                                implicitWidth: ThemeTokens.dp(30)
                                                leftPadding: 0
                                                rightPadding: 0
                                                onClicked: {
                                                    if (store) store.removeDesktopSide(String(outCard.modelData.id), "output")
                                                }
                                            }
                                        }

                                        FormRow {
                                            label: "Layout"
                                            labelWidth: ThemeTokens.dp(74)
                                            WideComboBox {
                                                Layout.fillWidth: true
                                                itemsData: settingsWin.formatChoices
                                                selectedValue: String(outCard.modelData.layout || "stereo")
                                                onValueActivated: (val) => {
                                                    if (store) store.updateDesktopDevice(String(outCard.modelData.id), "layout", String(val))
                                                }
                                            }
                                        }

                                        Repeater {
                                            model: outCard.modelData.pairs || []
                                            delegate: FormRow {
                                                required property var modelData
                                                required property int index
                                                label: (outCard.modelData.slotLabels && outCard.modelData.slotLabels[index])
                                                    ? String(outCard.modelData.slotLabels[index])
                                                    : "Channels"
                                                labelWidth: ThemeTokens.dp(116)

                                                WideComboBox {
                                                    Layout.fillWidth: true
                                                    itemsData: outCard.modelData.pairChoices || []
                                                    selectedValue: Number(modelData)
                                                    onValueActivated: (val) => {
                                                        if (store) store.setDesktopOutputPair(String(outCard.modelData.id), index, Number(val))
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            StyledButton {
                                text: "+ Add output"
                                onClicked: { if (store) store.addDesktopOutput() }
                            }
                        }

                        SectionCard {
                            heading: "Inputs"
                            subtitle: "Programs record from these devices, such as microphones or stereo line inputs."
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: 1

                            Text {
                                visible: Boolean(!store || !store.desktopInputs || store.desktopInputs.length === 0)
                                text: "No desktop recording devices configured yet."
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(11)
                                color: ThemeTokens.muted
                                Layout.fillWidth: true
                            }

                            Repeater {
                                model: (store && store.desktopInputs) ? store.desktopInputs : []
                                delegate: Rectangle {
                                    id: inCard
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: inCol.implicitHeight + ThemeTokens.dp(18)
                                    color: ThemeTokens.card
                                    border.width: 1
                                    border.color: ThemeTokens.hair
                                    radius: ThemeTokens.radiusMd

                                    ColumnLayout {
                                        id: inCol
                                        anchors.fill: parent
                                        anchors.margins: ThemeTokens.dp(9)
                                        spacing: ThemeTokens.dp(8)

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: ThemeTokens.dp(8)

                                            StyledCheckBox {
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: ThemeTokens.dp(18)
                                                checked: Boolean(inCard.modelData.enabled)
                                                onClicked: {
                                                    if (store) store.updateDesktopDevice(String(inCard.modelData.id), "enabled", !checked)
                                                }
                                            }

                                            StyledTextField {
                                                Layout.fillWidth: true
                                                Layout.minimumWidth: ThemeTokens.dp(180)
                                                text: String(inCard.modelData.name || "")
                                                placeholderText: "Input name"
                                                onEditingFinished: {
                                                    if (store) store.updateDesktopDevice(String(inCard.modelData.id), "name", text)
                                                }
                                            }

                                            StyledButton {
                                                variant: "danger"
                                                text: "x"
                                                implicitWidth: ThemeTokens.dp(30)
                                                leftPadding: 0
                                                rightPadding: 0
                                                onClicked: {
                                                    if (store) store.removeDesktopSide(String(inCard.modelData.id), "input")
                                                }
                                            }
                                        }

                                        Repeater {
                                            model: inCard.modelData.channels || []
                                            delegate: RowLayout {
                                                required property var modelData
                                                required property int index
                                                Layout.fillWidth: true
                                                spacing: ThemeTokens.dp(6)

                                                ChipToggle {
                                                    text: modelData.stereo ? "Stereo" : "Mono"
                                                    implicitHeight: ThemeTokens.dp(28)
                                                    checked: Boolean(modelData.stereo)
                                                    onClicked: {
                                                        if (store) store.setDesktopInputStereo(String(inCard.modelData.id), index, !Boolean(modelData.stereo))
                                                    }
                                                }

                                                WideComboBox {
                                                    Layout.fillWidth: true
                                                    itemsData: modelData.sourceChoices || []
                                                    selectedValue: Number(modelData.ch)
                                                    onValueActivated: (val) => {
                                                        if (store) store.setDesktopInputSource(String(inCard.modelData.id), index, Number(val))
                                                    }
                                                }

                                                StyledButton {
                                                    variant: "danger"
                                                    text: "-"
                                                    implicitWidth: ThemeTokens.dp(28)
                                                    implicitHeight: ThemeTokens.dp(28)
                                                    leftPadding: 0
                                                    rightPadding: 0
                                                    onClicked: {
                                                        if (store) store.removeDesktopInputChannel(String(inCard.modelData.id), index)
                                                    }
                                                }
                                            }
                                        }

                                        StyledButton {
                                            text: "+ Channel"
                                            implicitHeight: ThemeTokens.dp(26)
                                            onClicked: {
                                                if (store) store.addDesktopInputChannel(String(inCard.modelData.id))
                                            }
                                        }
                                    }
                                }
                            }

                            StyledButton {
                                text: "+ Add input"
                                onClicked: { if (store) store.addDesktopInput() }
                            }
                        }
                    }

                    // ================= 4. VIEW =================
                    GridLayout {
                        id: pageView
                        visible: settingsWin.activeTab === 3
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        columns: settingsWin.isWide ? 2 : 1
                        columnSpacing: ThemeTokens.dp(14)
                        rowSpacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "Appearance"
                            subtitle: "All design themes and global UI scaling are managed here."
                            Layout.alignment: Qt.AlignTop

                            FormRow {
                                label: "Theme"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: (store && store.themesList) ? store.themesList : []
                                    selectedValue: store ? store.themeKey : "obsidian_vector"
                                    onValueActivated: (val) => {
                                        if (store) store.setTheme(String(val), true)
                                    }
                                }
                            }

                            FormRow {
                                label: "UI scale"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.scaleChoices
                                    selectedValue: store ? store.uiScale : 1.0
                                    onValueActivated: (val) => {
                                        if (store) store.setUiScale(Number(val))
                                    }
                                }
                            }
                        }

                        SectionCard {
                            heading: "Startup & Tray"
                            subtitle: "Launch behavior, system tray visibility, and GPU acceleration."
                            Layout.alignment: Qt.AlignTop

                            StyledCheckBox {
                                text: "Start minimized to tray"
                                checked: Boolean(store && store.startInTray)
                                onClicked: { if (store) store.setStartInTray(!checked) }
                            }

                            StyledCheckBox {
                                text: "Launch at login (Cinnamon autostart)"
                                checked: Boolean(store && store.autostartEnabled)
                                onClicked: { if (store) store.setAutostartEnabled(!checked) }
                            }

                            FormRow {
                                label: "Tray icon"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.trayChoices
                                    selectedValue: store ? store.trayMode : "always"
                                    onValueActivated: (val) => {
                                        if (store) store.setTrayMode(String(val))
                                    }
                                }
                            }

                            StyledCheckBox {
                                text: "GPU acceleration (OpenGL RHI)"
                                checked: Boolean(store && store.gpuAccel)
                                onClicked: { if (store) store.setGpuAccel(!checked) }
                            }

                            Text {
                                text: store ? String(store.gpuLabel) : ""
                                font.family: settingsWin.monoFont
                                font.pixelSize: ThemeTokens.dp(10)
                                color: ThemeTokens.muted
                                Layout.leftMargin: ThemeTokens.dp(24)
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                        }

                        SectionCard {
                            heading: "Channels & Layout Presets"
                            subtitle: "Channel naming, visible groups, hidden strips, and visibility layout slots."
                            Layout.alignment: Qt.AlignTop

                            StyledCheckBox {
                                text: "Custom channel names"
                                checked: Boolean(store && store.customNames)
                                onClicked: { if (store) store.setCustomNames(!checked) }
                            }

                            Text {
                                text: "CHANNEL GROUPS"
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(10)
                                font.weight: Font.DemiBold
                                font.letterSpacing: 0.8
                                color: ThemeTokens.dim
                            }

                            Flow {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(10)
                                Repeater {
                                    model: (store && store.channelGroups) ? store.channelGroups : []
                                    delegate: StyledCheckBox {
                                        required property var modelData
                                        text: String(modelData.label || modelData.key)
                                        checked: Boolean(modelData.visible)
                                        onClicked: {
                                            if (store) store.setChannelGroupVisible(String(modelData.key), !checked)
                                        }
                                    }
                                }
                            }

                            StyledButton {
                                visible: Boolean(store && store.hiddenStrips && store.hiddenStrips.length > 0)
                                text: "Show all hidden channels (" + ((store && store.hiddenStrips) ? store.hiddenStrips.length : 0) + ")"
                                onClicked: { if (store) store.unhideAllStrips() }
                            }

                            Rectangle { Layout.fillWidth: true; height: 1; color: ThemeTokens.hair }

                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    text: "LAYOUT PRESETS (RIGHT-CLICK CLEAR)"
                                    font.family: settingsWin.uiFont
                                    font.pixelSize: ThemeTokens.dp(10)
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.8
                                    color: ThemeTokens.dim
                                    Layout.fillWidth: true
                                }
                                ChipToggle {
                                    text: "Store"
                                    implicitHeight: ThemeTokens.dp(24)
                                    activeColor: ThemeTokens.danger
                                    activeInk: "#ffffff"
                                    checked: settingsWin.layoutStoreArmed
                                    onClicked: settingsWin.layoutStoreArmed = !settingsWin.layoutStoreArmed
                                }
                            }

                            Flow {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(5)
                                Repeater {
                                    model: (store && store.layoutSlots) ? store.layoutSlots : []
                                    delegate: Rectangle {
                                        id: layBtn
                                        required property var modelData
                                        width: ThemeTokens.dp(34)
                                        height: ThemeTokens.dp(26)
                                        radius: ThemeTokens.radiusSm
                                        color: settingsWin.layoutStoreArmed
                                            ? Qt.rgba(ThemeTokens.danger.r, ThemeTokens.danger.g, ThemeTokens.danger.b, 0.2)
                                            : (modelData.filled ? ThemeTokens.bgElev : ThemeTokens.well)
                                        border.width: 1
                                        border.color: settingsWin.layoutStoreArmed
                                            ? ThemeTokens.danger
                                            : (modelData.filled ? ThemeTokens.accent : ThemeTokens.hair)

                                        Text {
                                            anchors.centerIn: parent
                                            text: String(modelData.index + 1)
                                            font.family: settingsWin.monoFont
                                            font.pixelSize: ThemeTokens.dp(11)
                                            color: modelData.filled ? ThemeTokens.text : ThemeTokens.muted
                                        }

                                        ToolTip.visible: layMouse.containsMouse
                                        ToolTip.text: modelData.filled ? String(modelData.name) : ("Empty slot " + (modelData.index + 1))

                                        MouseArea {
                                            id: layMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: (mouse) => {
                                                if (!store) return
                                                if (mouse.button === Qt.RightButton) {
                                                    store.clearLayoutSlot(modelData.index)
                                                } else if (settingsWin.layoutStoreArmed) {
                                                    store.storeLayoutSlot(modelData.index, "")
                                                    settingsWin.layoutStoreArmed = false
                                                } else {
                                                    store.recallLayoutSlot(modelData.index)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        SectionCard {
                            heading: "Meters"
                            subtitle: "Peak ballistics, RMS overlay, and clip indicator hold behavior."
                            Layout.alignment: Qt.AlignTop

                            StyledCheckBox {
                                text: "Show RMS level"
                                checked: Boolean(store && store.meterRms)
                                onClicked: {
                                    if (store) store.setMeterPrefs(!checked, store.peakHold, store.overSamples)
                                }
                            }

                            FormRow {
                                label: "Peak hold"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.peakHoldChoices
                                    selectedValue: store ? store.peakHold : 1.5
                                    onValueActivated: (val) => {
                                        if (store) store.setMeterPrefs(store.meterRms, Number(val), store.overSamples)
                                    }
                                }
                            }

                            FormRow {
                                label: "Clip after"
                                WideComboBox {
                                    Layout.fillWidth: true
                                    itemsData: settingsWin.clipAfterChoices
                                    selectedValue: store ? store.overSamples : 3
                                    onValueActivated: (val) => {
                                        if (store) store.setMeterPrefs(store.meterRms, store.peakHold, Number(val))
                                    }
                                }
                            }
                        }
                    }

                    // ================= 5. REMOTE CONTROL =================
                    GridLayout {
                        id: pageRemote
                        visible: settingsWin.activeTab === 4
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        columns: settingsWin.isWide ? 2 : 1
                        columnSpacing: ThemeTokens.dp(14)
                        rowSpacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "OSC Network Remote"
                            subtitle: "TotalMix Global OSC compatible UDP control for TouchOSC, Companion, and Stream Deck."
                            Layout.alignment: Qt.AlignTop

                            StyledCheckBox {
                                text: "Enable OSC remote"
                                checked: settingsWin.oscDraftEnabled
                                onClicked: settingsWin.oscDraftEnabled = !settingsWin.oscDraftEnabled
                            }

                            FormRow {
                                label: "Bind address"
                                StyledTextField {
                                    Layout.fillWidth: true
                                    text: settingsWin.oscDraftBindHost
                                    placeholderText: "127.0.0.1 or 0.0.0.0"
                                    onTextEdited: {
                                        settingsWin.oscDraftBindHost = text
                                        settingsWin.oscDraftError = ""
                                    }
                                }
                            }

                            FormRow {
                                label: "Incoming port"
                                StyledTextField {
                                    Layout.fillWidth: true
                                    text: settingsWin.oscDraftPortInText
                                    placeholderText: "1024-65535"
                                    onTextEdited: {
                                        settingsWin.oscDraftPortInText = text
                                        settingsWin.oscDraftError = ""
                                    }
                                }
                            }

                            FormRow {
                                label: "Send to host"
                                StyledTextField {
                                    Layout.fillWidth: true
                                    text: settingsWin.oscDraftTargetHost
                                    placeholderText: "Optional IP or hostname"
                                    onTextEdited: {
                                        settingsWin.oscDraftTargetHost = text
                                        settingsWin.oscDraftError = ""
                                    }
                                }
                            }

                            FormRow {
                                label: "Outgoing port"
                                StyledTextField {
                                    Layout.fillWidth: true
                                    text: settingsWin.oscDraftPortOutText
                                    placeholderText: "1-65535"
                                    onTextEdited: {
                                        settingsWin.oscDraftPortOutText = text
                                        settingsWin.oscDraftError = ""
                                    }
                                }
                            }

                            Text {
                                visible: settingsWin.oscDraftError.length > 0
                                text: settingsWin.oscDraftError
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(11)
                                color: ThemeTokens.danger
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(8)
                                StyledButton {
                                    variant: "primary"
                                    text: "Apply OSC settings"
                                    onClicked: settingsWin.applyOscDraft()
                                }
                                Text {
                                    text: store ? String(store.oscStatus) : "Off"
                                    font.family: settingsWin.monoFont
                                    font.pixelSize: ThemeTokens.dp(10)
                                    color: ThemeTokens.soft
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                            }

                            MetricRow {
                                label: "Connected peers"
                                value: store ? String(store.oscPeers) : "0"
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            spacing: ThemeTokens.dp(14)

                            SectionCard {
                                heading: "Mackie Control"
                                subtitle: "Share a hardware control surface between LinuxFace Mixer and a DAW."

                                StyledCheckBox {
                                    text: "Enable controller sharing"
                                    checked: Boolean(store && store.mackieEnabled)
                                    onClicked: { if (store) store.setMackieEnabled(!checked) }
                                }

                                FormRow {
                                    label: "Active focus"
                                    WideComboBox {
                                        Layout.fillWidth: true
                                        enabled: Boolean(store && store.mackieEnabled)
                                        itemsData: settingsWin.mackieFocusChoices
                                        selectedValue: store ? store.mackieFocus : "hardware"
                                        onValueActivated: (val) => {
                                            if (store) store.setMackieFocus(String(val))
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(8)
                                    StyledButton {
                                        text: "Refresh faders"
                                        enabled: Boolean(store && store.mackieEnabled)
                                        onClicked: { if (store) store.refreshMackie() }
                                    }
                                    Text {
                                        text: store ? String(store.mackieStatus) : "Off"
                                        font.family: settingsWin.monoFont
                                        font.pixelSize: ThemeTokens.dp(10)
                                        color: ThemeTokens.soft
                                        Layout.fillWidth: true
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }

                            SectionCard {
                                heading: "RME ARC USB"
                                subtitle: "Direct USB remote encoder and key integration."

                                MetricRow {
                                    label: "Status"
                                    value: store ? String(store.arcStatus) : "Not connected"
                                    mono: false
                                }
                            }
                        }
                    }

                    // ================= 6. MIX FILES =================
                    ColumnLayout {
                        id: pageFiles
                        visible: settingsWin.activeTab === 5
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        spacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "Mix & Workspace Files"
                            subtitle: "Save or load complete mixes, preset banks, and workspace snapshots."

                            Flow {
                                Layout.fillWidth: true
                                spacing: ThemeTokens.dp(8)

                                StyledButton {
                                    text: "Export mix..."
                                    onClicked: settingsWin.openMixFileDialog("export_mix")
                                }
                                StyledButton {
                                    text: "Import mix..."
                                    onClicked: settingsWin.openMixFileDialog("import_mix")
                                }
                                StyledButton {
                                    text: "Save workspace..."
                                    onClicked: settingsWin.openMixFileDialog("save_workspace")
                                }
                                StyledButton {
                                    text: "Load workspace..."
                                    onClicked: settingsWin.openMixFileDialog("load_workspace")
                                }
                                StyledButton {
                                    text: "Restore previous mix"
                                    onClicked: {
                                        if (store) {
                                            settingsWin.pendingMixAction = "restore"
                                            var r = store.restorePreviousMix()
                                            settingsWin.handleMixResult("Restore previous mix", r, "Requested previous mix restore.")
                                        }
                                    }
                                }
                                StyledButton {
                                    variant: "danger"
                                    text: "Reset mix to default"
                                    onClicked: settingsWin.confirmResetOpen = true
                                }
                            }

                            Text {
                                visible: settingsWin.mixStatusMessage.length > 0
                                text: settingsWin.mixStatusMessage
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(11)
                                color: settingsWin.mixStatusError ? ThemeTokens.danger : ThemeTokens.ok
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                        }

                        SectionCard {
                            visible: settingsWin.confirmResetOpen
                            heading: "Confirm Reset"
                            subtitle: "This clears current fader levels, sends, and mutes. Previous mix backup is preserved."

                            RowLayout {
                                spacing: ThemeTokens.dp(8)
                                StyledButton {
                                    variant: "danger"
                                    text: "Confirm reset"
                                    onClicked: {
                                        settingsWin.confirmResetOpen = false
                                        if (store) {
                                            settingsWin.pendingMixAction = "reset"
                                            var r = store.resetMixToDefault()
                                            settingsWin.handleMixResult("Reset mix", r, "Mix reset to default.")
                                        }
                                    }
                                }
                                StyledButton {
                                    text: "Cancel"
                                    onClicked: settingsWin.confirmResetOpen = false
                                }
                            }
                        }
                    }

                    // ================= 7. ABOUT =================
                    GridLayout {
                        id: pageAbout
                        visible: settingsWin.activeTab === 6
                        x: ThemeTokens.dp(22)
                        y: ThemeTokens.dp(18)
                        width: Math.max(ThemeTokens.dp(360), pageFlick.width - ThemeTokens.dp(44))
                        columns: settingsWin.isWide ? 2 : 1
                        columnSpacing: ThemeTokens.dp(14)
                        rowSpacing: ThemeTokens.dp(14)

                        SectionCard {
                            heading: "LinuxFace Mixer"
                            subtitle: "GPU-accelerated TotalMix-style console for RME interfaces on Linux."
                            Layout.alignment: Qt.AlignTop

                            MetricRow {
                                label: "Version"
                                value: store ? String(store.appVersion) : "0.5.0"
                            }
                            MetricRow {
                                label: "Device"
                                value: store ? String(store.deviceName) : "RME"
                                mono: false
                            }
                            MetricRow {
                                label: "UI Stack"
                                value: "Qt 6.12 QML + QCanvasPainter"
                                mono: false
                            }
                            MetricRow {
                                label: "GPU Backend"
                                value: store ? String(store.gpuLabel) : "Unknown"
                                mono: false
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "Fork of Openface Mixer (github.com/thomas-nelson23/Openface-Mixer) by Thomas Nelson, MIT license."
                                wrapMode: Text.WordWrap
                                font.family: settingsWin.uiFont
                                font.pixelSize: ThemeTokens.dp(11)
                                color: ThemeTokens.soft
                            }
                        }

                        SectionCard {
                            heading: "Keyboard Shortcuts"
                            subtitle: "Global shortcuts available inside the main console window."
                            Layout.alignment: Qt.AlignTop

                            Repeater {
                                model: settingsWin.shortcutsList
                                delegate: RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: ThemeTokens.dp(12)

                                    Text {
                                        text: modelData.action
                                        font.family: settingsWin.uiFont
                                        font.pixelSize: ThemeTokens.dp(12)
                                        color: ThemeTokens.soft
                                        Layout.fillWidth: true
                                    }
                                    Rectangle {
                                        implicitWidth: kTxt.implicitWidth + ThemeTokens.dp(12)
                                        implicitHeight: ThemeTokens.dp(22)
                                        radius: ThemeTokens.radiusSm
                                        color: ThemeTokens.well
                                        border.width: 1
                                        border.color: ThemeTokens.hairStrong
                                        Text {
                                            id: kTxt
                                            anchors.centerIn: parent
                                            text: modelData.keys
                                            font.family: settingsWin.monoFont
                                            font.pixelSize: ThemeTokens.dp(10)
                                            color: ThemeTokens.text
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
