import QtQuick
import QtQuick.Controls
import Qt.labs.StyleKit
import QtQuick.Layouts
import "style"
import "components"
import "designs"

ApplicationWindow {
    id: rootWin

    StyleKit.style: LinuxFaceStyle {}

    width: 1600
    height: 960
    minimumWidth: ThemeTokens.dp(760)
    minimumHeight: ThemeTokens.dp(500)
    title: "LinuxFace Mixer - " + (store ? store.deviceName : "RME")
    color: ThemeTokens.bg

    readonly property string activeThemeKey: (store && store.themeKey) ? store.themeKey : "obsidian_vector"
    readonly property string activeViewMode: (store && store.viewMode) ? store.viewMode : "mixer"
    readonly property string toastMessage: (store && store.toastText) ? store.toastText : ""

    readonly property bool designHandlesMatrix: !!(designLoader.item && designLoader.item.handlesMatrixView === true)
    readonly property bool designHandlesAnalyzer: !!(designLoader.item && designLoader.item.handlesAnalyzerView === true)
    readonly property bool designHandlesRoomEq: !!(designLoader.item && designLoader.item.handlesRoomEqView === true)

    readonly property bool showMatrixOverlay: activeViewMode === "matrix" && !designHandlesMatrix
    readonly property bool showAnalyzerOverlay: activeViewMode === "analyzer" && !designHandlesAnalyzer
    readonly property bool showRoomEqOverlay: activeViewMode === "roomeq" && !designHandlesRoomEq
    readonly property bool showAnyOverlay: showMatrixOverlay || showAnalyzerOverlay || showRoomEqOverlay

    function designSourceForTheme(key) {
        switch (key) {
        case "obsidian_vector":
            return "designs/Design01ObsidianVector.qml";
        case "ucx2_faceplate":
            return "designs/Design02Ucx2Faceplate.qml";
        case "copper_analog":
            return "designs/Design03CopperAnalog.qml";
        case "cacao_espresso":
            return "designs/Design04CacaoEspresso.qml";
        case "horizontal_blade":
            return "designs/Design05HorizontalBlade.qml";
        case "switchpoint_ghost":
            return "designs/Design06SwitchpointGhost.qml";
        case "focus_inspector":
            return "designs/Design07FocusInspector.qml";
        default:
            return "designs/Design01ObsidianVector.qml";
        }
    }

    function _activeOutputKey() {
        if (!store) {
            return "out:0";
        }
        var pair = -1;
        if (store.activeMainPair !== undefined && store.activeMainPair >= 0) {
            pair = Number(store.activeMainPair);
        } else if (store.speakerBOn && store.speakerBAvailable && store.speakerBPair >= 0) {
            pair = Number(store.speakerBPair);
        } else if (store.mainPair !== undefined && store.mainPair >= 0) {
            pair = Number(store.mainPair);
        } else {
            pair = 0;
        }
        return "out:" + pair;
    }

    function _ensureRoomEqOutputFocused() {
        if (!store) {
            return;
        }
        var focused = store.focusedStrip;
        var fk = String(store.focusedKey || "");
        var isOut = (focused && focused.kind === "out") || fk.indexOf("out:") === 0;
        if (!isOut && typeof store.focusStrip === "function") {
            store.focusStrip(rootWin._activeOutputKey());
        }
    }

    function setViewMode(mode) {
        if (!store) {
            return;
        }
        if (mode === "roomeq") {
            rootWin._ensureRoomEqOutputFocused();
        }
        if (typeof store.setViewMode === "function") {
            store.setViewMode(mode);
        } else if (store.viewMode !== undefined) {
            store.viewMode = mode;
        }
    }

    function presentMainWindow() {
        if (!rootWin.visible) {
            rootWin.show();
        }
        if (rootWin.visibility === Window.Minimized) {
            rootWin.showNormal();
        }
        rootWin.raise();
        rootWin.requestActivate();
    }

    function toggleSettingsWindow() {
        if (store) {
            store.settingsOpen = !store.settingsOpen;
            return;
        }
        if (settingsWin) {
            settingsWin.visible = !settingsWin.visible;
        }
    }

    function toggleMiniMixerAt(globalX, globalY) {
        if (!miniWin) {
            return;
        }
        if (miniWin.visible) {
            miniWin.hide();
            return;
        }
        if (typeof miniWin.toggleAt === "function") {
            miniWin.toggleAt(globalX, globalY);
        } else if (typeof miniWin.showAt === "function") {
            miniWin.showAt(globalX, globalY);
        } else {
            if (globalX >= 0 && globalY >= 0) {
                var targetW = miniWin.width > 0 ? miniWin.width : ThemeTokens.dp(360);
                var targetH = miniWin.height > 0 ? miniWin.height : ThemeTokens.dp(480);
                miniWin.x = Math.max(0, Math.round(globalX - targetW / 2));
                miniWin.y = Math.max(0, Math.round(globalY - targetH - ThemeTokens.dp(8)));
            }
            miniWin.show();
            miniWin.raise();
            miniWin.requestActivate();
        }
    }

    function handleEscape() {
        if (settingsWin && settingsWin.visible) {
            if (store) {
                store.settingsOpen = false;
            } else {
                settingsWin.visible = false;
            }
            return;
        }
        if (designLoader.item && typeof designLoader.item.closeDrawer === "function") {
            if (designLoader.item.closeDrawer()) {
                return;
            }
        }
        if (showAnyOverlay || activeViewMode !== "mixer") {
            setViewMode("mixer");
            return;
        }
        if (store) {
            store.storeArmed = false;
            store.clearToast();
        }
    }

    onVisibleChanged: {
        if (appController && typeof appController.setWindowVisible === "function") {
            appController.setWindowVisible(rootWin.visible);
        }
    }

    onClosing: function(close) {
        if (appController && typeof appController.handleWindowClose === "function") {
            appController.handleWindowClose(close);
        }
    }

    onToastMessageChanged: {
        if (toastMessage !== "") {
            toastPill.visible = true;
            toastPill.opacity = 1.0;
            toastFadeAnim.stop();
            toastTimer.restart();
        } else {
            toastTimer.stop();
            toastFadeAnim.stop();
            toastPill.visible = false;
            toastPill.opacity = 0.0;
        }
    }

    Loader {
        id: designLoader
        anchors.fill: parent
        source: rootWin.designSourceForTheme(rootWin.activeThemeKey)
        asynchronous: false
    }

    Rectangle {
        id: overlayBackdrop
        anchors.fill: parent
        visible: rootWin.showAnyOverlay
        color: ThemeTokens.bg
        z: 20

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Rectangle {
                id: overlayHeader
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(42)
                color: ThemeTokens.bgElev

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

                    Button {
                        id: backToMixerBtn
                        text: "Back to Mixer"
                        focusPolicy: Qt.NoFocus
                        implicitHeight: ThemeTokens.dp(28)
                        leftPadding: ThemeTokens.dp(12)
                        rightPadding: ThemeTokens.dp(12)

                        contentItem: Text {
                            text: backToMixerBtn.text
                            color: ThemeTokens.text
                            font.family: "Sora"
                            font.pixelSize: ThemeTokens.dp(12)
                            font.weight: Font.Medium
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }

                        background: Rectangle {
                            radius: ThemeTokens.dp(6)
                            color: backToMixerBtn.hovered ? ThemeTokens.card : ThemeTokens.well
                            border.width: 1
                            border.color: backToMixerBtn.hovered ? ThemeTokens.accent : ThemeTokens.hairStrong
                        }

                        onClicked: rootWin.setViewMode("mixer")
                    }

                    Text {
                        text: rootWin.showMatrixOverlay
                              ? "Routing Matrix"
                              : (rootWin.showAnalyzerOverlay ? "Signal Analyzer" : "Room EQ")
                        color: ThemeTokens.text
                        font.family: "Sora"
                        font.pixelSize: ThemeTokens.dp(13)
                        font.weight: Font.DemiBold
                    }

                    Item {
                        Layout.fillWidth: true
                    }

                    Text {
                        text: "Esc to return"
                        color: ThemeTokens.dim
                        font.family: "JetBrains Mono"
                        font.pixelSize: ThemeTokens.dp(11)
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Loader {
                    id: matrixOverlayLoader
                    anchors.fill: parent
                    active: rootWin.showMatrixOverlay
                    visible: rootWin.showMatrixOverlay
                    source: "components/MatrixView.qml"
                    onLoaded: {
                        if (item && item.hasOwnProperty("showHeader")) {
                            item.showHeader = false;
                        }
                    }
                }

                Loader {
                    id: analyzerOverlayLoader
                    anchors.fill: parent
                    active: rootWin.showAnalyzerOverlay
                    visible: rootWin.showAnalyzerOverlay
                    source: "components/AnalyzerView.qml"
                    onLoaded: {
                        if (item && item.hasOwnProperty("showHeader")) {
                            item.showHeader = false;
                        }
                    }
                }

                Loader {
                    id: roomEqOverlayLoader
                    anchors.fill: parent
                    active: rootWin.showRoomEqOverlay
                    visible: rootWin.showRoomEqOverlay
                    source: "components/DspInspectorPane.qml"
                    onLoaded: {
                        rootWin._ensureRoomEqOutputFocused();
                        if (item && item.hasOwnProperty("activeTab")) {
                            item.activeTab = "room";
                        }
                    }
                }

                Connections {
                    target: matrixOverlayLoader.item
                    ignoreUnknownSignals: true
                    function onCloseRequested() {
                        rootWin.setViewMode("mixer");
                    }
                }

                Connections {
                    target: analyzerOverlayLoader.item
                    ignoreUnknownSignals: true
                    function onCloseRequested() {
                        rootWin.setViewMode("mixer");
                    }
                }

                Connections {
                    target: roomEqOverlayLoader.item
                    ignoreUnknownSignals: true
                    function onCloseRequested() {
                        rootWin.setViewMode("mixer");
                    }
                }

                Text {
                    anchors.centerIn: parent
                    visible: (rootWin.showMatrixOverlay && matrixOverlayLoader.status === Loader.Error)
                             || (rootWin.showAnalyzerOverlay && analyzerOverlayLoader.status === Loader.Error)
                             || (rootWin.showRoomEqOverlay && roomEqOverlayLoader.status === Loader.Error)
                    text: "This view is unavailable in the current build."
                    color: ThemeTokens.dim
                    font.family: "Sora"
                    font.pixelSize: ThemeTokens.dp(13)
                }
            }
        }
    }

    Rectangle {
        id: toastPill
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: ThemeTokens.dp(56)
        z: 100
        visible: false
        opacity: 0.0
        radius: ThemeTokens.dp(18)
        color: ThemeTokens.panel
        border.width: 1
        border.color: ThemeTokens.hairStrong
        implicitWidth: Math.min(rootWin.width - ThemeTokens.dp(48), toastLabel.implicitWidth + ThemeTokens.dp(28))
        implicitHeight: toastLabel.implicitHeight + ThemeTokens.dp(14)

        Text {
            id: toastLabel
            anchors.centerIn: parent
            width: Math.min(implicitWidth, rootWin.width - ThemeTokens.dp(76))
            text: rootWin.toastMessage
            color: ThemeTokens.text
            font.family: "Sora"
            font.pixelSize: ThemeTokens.dp(12)
            font.weight: Font.Medium
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }

        Timer {
            id: toastTimer
            interval: 2600
            repeat: false
            onTriggered: toastFadeAnim.start()
        }

        NumberAnimation {
            id: toastFadeAnim
            target: toastPill
            property: "opacity"
            from: toastPill.opacity
            to: 0.0
            duration: 400
            easing.type: Easing.InOutQuad
            onFinished: {
                if (toastPill.opacity <= 0.01) {
                    toastPill.visible = false;
                }
            }
        }
    }

    SettingsWindow {
        id: settingsWin
        onVisibleChanged: {
            if (visible) {
                raise();
                requestActivate();
            }
        }
    }

    MiniMixer {
        id: miniWin
        onOpenMainRequested: rootWin.presentMainWindow()
        onQuitRequested: {
            if (appController) {
                appController.quitApp();
            }
        }
        onVisibleChanged: {
            if (appController && typeof appController.setMiniVisible === "function") {
                appController.setMiniVisible(miniWin.visible);
            }
        }
    }

    Connections {
        target: appController
        ignoreUnknownSignals: true

        function onShowMainRequested() {
            rootWin.presentMainWindow();
        }

        function onHideMainRequested() {
            rootWin.close();
        }

        function onToggleSettingsRequested() {
            rootWin.toggleSettingsWindow();
        }

        function onToggleMiniMixerRequested(globalX, globalY) {
            rootWin.toggleMiniMixerAt(globalX, globalY);
        }

        function onViewModeRequested(mode) {
            rootWin.setViewMode(mode);
        }
    }

    Shortcut {
        sequence: "Ctrl+,"
        context: Qt.ApplicationShortcut
        onActivated: rootWin.toggleSettingsWindow()
    }

    Shortcut {
        sequence: "Ctrl+1"
        context: Qt.ApplicationShortcut
        onActivated: rootWin.setViewMode("mixer")
    }

    Shortcut {
        sequence: "Ctrl+2"
        context: Qt.ApplicationShortcut
        onActivated: rootWin.setViewMode("matrix")
    }

    Shortcut {
        sequence: "Ctrl+3"
        context: Qt.ApplicationShortcut
        onActivated: rootWin.setViewMode("roomeq")
    }

    Shortcut {
        sequence: "Ctrl+4"
        context: Qt.ApplicationShortcut
        onActivated: rootWin.setViewMode("analyzer")
    }

    Shortcut {
        sequence: "Ctrl+="
        context: Qt.ApplicationShortcut
        onActivated: {
            if (store && typeof store.stepUiScale === "function") {
                store.stepUiScale(1);
            }
        }
    }

    Shortcut {
        sequence: "Ctrl++"
        context: Qt.ApplicationShortcut
        onActivated: {
            if (store && typeof store.stepUiScale === "function") {
                store.stepUiScale(1);
            }
        }
    }

    Shortcut {
        sequence: "Ctrl+-"
        context: Qt.ApplicationShortcut
        onActivated: {
            if (store && typeof store.stepUiScale === "function") {
                store.stepUiScale(-1);
            }
        }
    }

    Shortcut {
        sequence: "Ctrl+0"
        context: Qt.ApplicationShortcut
        onActivated: {
            if (store && typeof store.setUiScale === "function") {
                store.setUiScale(1.0);
            }
        }
    }

    Shortcut {
        sequence: "Escape"
        context: Qt.WindowShortcut
        onActivated: rootWin.handleEscape()
    }

    Shortcut {
        sequence: "Ctrl+Q"
        context: Qt.ApplicationShortcut
        onActivated: {
            if (appController) {
                appController.quitApp();
            } else {
                Qt.quit();
            }
        }
    }
}
