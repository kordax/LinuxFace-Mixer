import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import LinuxFace.Gpu 1.0
import "../style"
import "../components"

Item {
    id: root

    // Main.qml overlay contract.
    readonly property bool handlesMatrixView: false
    readonly property bool handlesAnalyzerView: false
    readonly property bool handlesRoomEqView: false

    readonly property var _store: (typeof store !== "undefined") ? store : null
    readonly property bool isWideDeck: root.width >= ThemeTokens.dp(1080)
    readonly property bool isNarrowFaceplate: root.width < ThemeTokens.dp(1220)
    readonly property bool isCompactFaceplate: root.width < ThemeTokens.dp(1040)

    readonly property var inStrips: (_store && _store.inStrips) ? _store.inStrips : []
    readonly property var playStrips: (_store && _store.playStrips) ? _store.playStrips : []
    readonly property var outStrips: (_store && _store.outStrips) ? _store.outStrips : []
    readonly property var visibleInStrips: filterVisible(inStrips)
    readonly property var visiblePlayStrips: filterVisible(playStrips)
    readonly property var visibleOutStrips: filterVisible(outStrips)
    readonly property var submixList: (_store && _store.submixList) ? _store.submixList : []
    readonly property var slotsList: (_store && _store.slotsList) ? _store.slotsList : []
    readonly property var focusedStrip: (_store && _store.focusedStrip) ? _store.focusedStrip : ({})
    readonly property string drawerKey: (_store && _store.drawerKey) ? String(_store.drawerKey) : ""
    readonly property string drawerTab: (_store && _store.drawerTab) ? String(_store.drawerTab) : "channel"
    readonly property var drawerStrip: findStripByKey(drawerKey)

    readonly property string activeViewMode: (_store && _store.viewMode) ? String(_store.viewMode) : "mixer"
    readonly property int selectedSubmix: (_store && _store.selectedSubmix !== undefined) ? Number(_store.selectedSubmix) : 0
    readonly property int phonesPair: (_store && _store.phonesPair !== undefined) ? Number(_store.phonesPair) : -1
    readonly property int activePhonesPair: {
        if (_store && _store.activePhonesPair !== undefined && Number(_store.activePhonesPair) >= 0)
            return Number(_store.activePhonesPair)
        if (phonesPair >= 0)
            return phonesPair
        return -1
    }
    readonly property int mainPair: (_store && _store.mainPair !== undefined) ? Number(_store.mainPair) : -1
    readonly property int activeMainPair: {
        if (_store && _store.activeMainPair !== undefined && Number(_store.activeMainPair) >= 0)
            return Number(_store.activeMainPair)
        if (mainPair >= 0)
            return mainPair
        return -1
    }
    readonly property bool storeArmed: Boolean(_store && _store.storeArmed)
    readonly property bool trimOn: Boolean(_store && _store.trimOn)
    readonly property bool extInOn: Boolean(_store && _store.extInOn)

    // Coherent hardware encoder/OLED target: "main" | "phones" | "in:0".."in:3".
    property string encoderTarget: "main"

    readonly property var phonesStrip: findOutStripByPair(activePhonesPair)
    readonly property var mainStrip: findOutStripByPair(activeMainPair)
    readonly property bool isPhonesEncoder: encoderTarget === "phones"
    readonly property var activeEncoderJack: {
        if (encoderTarget.indexOf("in:") !== 0)
            return null
        var ch = parseInt(encoderTarget.slice(3), 10)
        for (var i = 0; i < frontJackStrips.length; ++i) {
            var item = frontJackStrips[i]
            if (item && item.hwCh === ch)
                return item
        }
        return null
    }
    readonly property var frontJackStrips: {
        var defs = [
            { hwCh: 0, isCombo: true, label: "MIC/LN" },
            { hwCh: 1, isCombo: true, label: "MIC/LN" },
            { hwCh: 2, isCombo: false, label: "INST/LN" },
            { hwCh: 3, isCombo: false, label: "INST/LN" }
        ]
        var out = []
        for (var i = 0; i < defs.length; ++i) {
            var d = defs[i]
            var s = findInStripByChannel(d.hwCh)
            var linked = Boolean(s && s.stereo && s.channels && s.channels.length > 1)
            out.push({
                hwCh: d.hwCh,
                isCombo: d.isCombo,
                label: d.label,
                strip: s,
                linked: linked
            })
        }
        return out
    }

    // Palette tokens locked to RME Fireface UCX II brushed aluminum prototype 17.
    readonly property color colVoid: "#12161c"
    readonly property color colRail: "#0c0f14"
    readonly property color colMetalHi: "#2b3544"
    readonly property color colMetalMid: "#1f2631"
    readonly property color colMetalLo: "#141921"
    readonly property color colDeck: "#161b22"
    readonly property color colStripHi: "#212833"
    readonly property color colStripLo: "#181e27"
    readonly property color colOledBg: "#090d12"
    readonly property color colInk: "#e8eef5"
    readonly property color colInkDim: "#9aa8b8"
    readonly property color colInkMuted: "#8b9cb0"
    readonly property color colCyan: "#4db8ff"
    readonly property color colAmber: "#f0b849"
    readonly property color colRed: "#ff5c5c"
    readonly property color colGreen: "#4cd98c"
    readonly property color colBorderMetal: "#1ce8eef5"

    implicitWidth: 1440
    implicitHeight: 900

    function filterVisible(list) {
        if (!list)
            return []
        var res = []
        for (var i = 0; i < list.length; ++i) {
            var item = list[i]
            if (item && !item.hidden)
                res.push(item)
        }
        return res
    }

    function findStripByKey(key) {
        if (!key)
            return null
        var banks = [inStrips, playStrips, outStrips]
        for (var b = 0; b < banks.length; ++b) {
            var arr = banks[b]
            for (var i = 0; i < arr.length; ++i) {
                if (arr[i] && arr[i].key === key)
                    return arr[i]
            }
        }
        return null
    }

    function findOutStripByPair(pair) {
        if (pair < 0)
            return outStrips.length > 0 ? outStrips[0] : null
        for (var i = 0; i < outStrips.length; ++i) {
            if (outStrips[i] && Number(outStrips[i].index) === pair)
                return outStrips[i]
        }
        return outStrips.length > 0 ? outStrips[0] : null
    }

    function findInStripByChannel(ch) {
        for (var i = 0; i < inStrips.length; ++i) {
            var s = inStrips[i]
            if (!s)
                continue
            if (s.channels && s.channels.length > 0) {
                for (var c = 0; c < s.channels.length; ++c) {
                    if (Number(s.channels[c]) === ch)
                        return s
                }
            } else if (s.index !== undefined && Number(s.index) === ch) {
                return s
            } else if (s.key === ("in:" + ch)) {
                return s
            }
        }
        return null
    }

    function phonesShortLabel() {
        if (phonesStrip && phonesStrip.standardName)
            return String(phonesStrip.standardName)
        if (activePhonesPair >= 0)
            return "PH " + (activePhonesPair * 2 + 1) + "/" + (activePhonesPair * 2 + 2)
        return "PHONES"
    }

    function phonesDbValue() {
        if (phonesStrip && phonesStrip.db !== undefined)
            return phonesStrip.off ? -65.0 : Math.max(-65.0, Math.min(6.0, Number(phonesStrip.db)))
        if (_store && _store.phonesDb !== undefined)
            return _store.phonesOff ? -65.0 : Math.max(-65.0, Math.min(6.0, Number(_store.phonesDb)))
        return -12.0
    }

    function phonesDbDisplay() {
        if (phonesStrip && phonesStrip.dbText)
            return String(phonesStrip.dbText)
        if (_store && _store.phonesDbText)
            return String(_store.phonesDbText)
        return "None"
    }

    function applyPhonesDb(dbVal) {
        if (_store && _store.phonesPair >= 0)
            callStore("setPhonesDb", [dbVal])
        else if (activePhonesPair >= 0)
            callStore("setStripDb", ["out:" + activePhonesPair, dbVal])
    }

    function gainMaxForStrip(strip) {
        if (strip && strip.hw && strip.hw.gainMax !== undefined && Number(strip.hw.gainMax) > 0)
            return Number(strip.hw.gainMax)
        return 75.0
    }

    function selectEncoderTarget(target) {
        root.encoderTarget = target
        if (target === "phones") {
            focusPhones()
            return
        }
        if (target === "main") {
            if (activeMainPair >= 0)
                callStore("focusStrip", ["out:" + activeMainPair])
            return
        }
        if (target.indexOf("in:") === 0) {
            var ch = parseInt(target.slice(3), 10)
            var s = findInStripByChannel(ch)
            if (s && s.key)
                callStore("focusStrip", [s.key])
        }
    }

    function stepEncoderTarget(clicks, fine) {
        if (clicks === 0)
            return
        var step = fine ? 0.1 : 0.5
        if (isPhonesEncoder) {
            var phOff = phonesStrip ? Boolean(phonesStrip.off) : Boolean(_store && _store.phonesOff)
            var curPh = phonesDbValue()
            if (phOff) {
                if (clicks < 0)
                    return
                curPh = -65.0
            }
            var nextPh = curPh + clicks * step
            if (nextPh < -65.0)
                nextPh = -120.0
            else
                nextPh = Math.min(6.0, Math.round(nextPh * 10.0) / 10.0)
            applyPhonesDb(nextPh)
            return
        }
        var jk = activeEncoderJack
        if (jk && jk.strip && jk.strip.hw && jk.strip.hw.hasGain) {
            var maxG = gainMaxForStrip(jk.strip)
            var curG = Number(jk.strip.hw.gain || 0)
            var nextG = Math.max(0.0, Math.min(maxG, Math.round((curG + clicks * step) * 10.0) / 10.0))
            callStore("setHwGain", [jk.strip.key, nextG])
            return
        }
        if (fine) {
            var mOff = Boolean(_store && _store.mainOff)
            var curM = (_store && _store.mainDb !== undefined) ? Number(_store.mainDb) : 0.0
            if (mOff) {
                if (clicks < 0)
                    return
                curM = -65.0
            }
            var nextM = curM + clicks * 0.1
            if (nextM < -65.0)
                nextM = -120.0
            else
                nextM = Math.min(6.0, Math.round(nextM * 10.0) / 10.0)
            callStore("setMainDb", [nextM])
        } else {
            callStore("stepMainDb", [clicks])
        }
    }

    function resetEncoderTarget() {
        if (isPhonesEncoder) {
            applyPhonesDb(-12.0)
            return
        }
        var jk = activeEncoderJack
        if (jk && jk.strip && jk.strip.hw && jk.strip.hw.hasGain) {
            callStore("setHwGain", [jk.strip.key, 0.0])
            return
        }
        callStore("recallMain", [])
    }

    function firstChannelIndex(strip) {
        if (!strip)
            return 0
        if (strip.channels && strip.channels.length > 0)
            return Math.max(0, Number(strip.channels[0]))
        if (strip.index !== undefined)
            return Math.max(0, Number(strip.index))
        return 0
    }

    function shortClockLabel(raw) {
        var s = String(raw || "internal").toLowerCase()
        if (s === "internal" || s === "int")
            return "INT"
        if (s === "word" || s === "word clock")
            return "WC"
        if (s === "spdif")
            return "SPDIF"
        if (s === "aes")
            return "AES"
        if (s === "optical" || s === "adat")
            return "OPT"
        return s.toUpperCase()
    }

    function callStore(fnName, args) {
        if (_store && typeof _store[fnName] === "function")
            _store[fnName].apply(_store, args || [])
    }

    function closeDrawer() {
        if (drawerKey !== "") {
            callStore("closeDrawer", [])
            return true
        }
        return false
    }

    function focusPhones() {
        var ps = phonesStrip
        if (ps && ps.key) {
            callStore("focusStrip", [ps.key])
            if (ps.index !== undefined)
                callStore("selectSubmix", [Number(ps.index)])
        } else if (activePhonesPair >= 0) {
            callStore("selectSubmix", [activePhonesPair])
        }
    }

    function buildOledModeTag() {
        if (isPhonesEncoder)
            return phonesShortLabel().toUpperCase()
        var jk = activeEncoderJack
        if (jk)
            return "GAIN " + (jk.hwCh + 1)
        return "MAIN"
    }

    function buildOledChannelName() {
        if (isPhonesEncoder)
            return (phonesStrip && phonesStrip.name) ? String(phonesStrip.name).toUpperCase() : phonesShortLabel().toUpperCase()
        var jk = activeEncoderJack
        if (jk) {
            if (jk.strip && jk.strip.name)
                return String(jk.strip.name).toUpperCase()
            return "AN " + (jk.hwCh + 1)
        }
        if (mainStrip && mainStrip.name)
            return String(mainStrip.name).toUpperCase()
        return "MAIN OUT"
    }

    function buildOledSub() {
        if (isPhonesEncoder)
            return "HEADPHONE AMP LEVEL"
        var jk = activeEncoderJack
        if (jk) {
            if (!jk.strip)
                return "INPUT UNAVAILABLE"
            var linkTag = jk.linked ? " (LINKED)" : ""
            if (jk.strip.hw && jk.strip.hw.hasGain)
                return jk.label + " " + (jk.hwCh + 1) + " PREAMP GAIN" + linkTag
            return jk.label + " " + (jk.hwCh + 1) + " INPUT" + linkTag
        }
        if (_store && _store.speakerBOn && _store.speakerBAvailable)
            return "SPEAKER B MONITOR VOLUME"
        return "MAIN MONITOR VOLUME"
    }

    function buildOledValue() {
        if (isPhonesEncoder)
            return phonesDbDisplay()
        var jk = activeEncoderJack
        if (jk) {
            if (!jk.strip)
                return "N/A"
            if (jk.strip.hw && jk.strip.hw.hasGain) {
                var g = Number(jk.strip.hw.gain || 0)
                return (g >= 0 ? "+" : "") + g.toFixed(1)
            }
            return jk.strip.dbText ? String(jk.strip.dbText) : ThemeTokens.formatDb(jk.strip.db)
        }
        return _store ? String(_store.mainDbText || "0.0") : "0.0"
    }

    function buildOledUnit() {
        var v = buildOledValue()
        if (v === "-inf" || v === "-\u221e" || v === "None" || v === "N/A")
            return ""
        return "dB"
    }

    function buildOledFlags() {
        var list = []
        var jk = activeEncoderJack
        var fs = jk ? (jk.strip || ({})) : (isPhonesEncoder ? (phonesStrip || ({})) : (mainStrip || ({})))
        var hw = fs.hw || ({})
        if (hw.p48)
            list.push({ label: "48V", tone: "red" })
        if (hw.hiz)
            list.push({ label: "HI-Z", tone: "amber" })
        if (hw.autoset)
            list.push({ label: "AUTO", tone: "cyan" })
        if (fs.eqOn)
            list.push({ label: "EQ", tone: "cyan" })
        if (fs.dynOn)
            list.push({ label: "DYN", tone: "amber" })
        if (fs.roomOn)
            list.push({ label: "REQ", tone: "cyan" })
        if (root.extInOn)
            list.push({ label: "EXT", tone: "green" })
        if (root.trimOn)
            list.push({ label: "TRIM", tone: "amber" })
        if (_store && _store.dimOn)
            list.push({ label: "DIM", tone: "amber" })
        if (_store && _store.monoOn)
            list.push({ label: "MONO", tone: "cyan" })
        if ((_store && _store.mainMuted && !jk && !isPhonesEncoder) || fs.mute)
            list.push({ label: "MUTE", tone: "red" })
        return list
    }

    function encoderCaptionText() {
        if (isPhonesEncoder)
            return phonesShortLabel().toUpperCase() + " " + phonesDbDisplay() + (buildOledUnit() !== "" ? " dB" : "")
        var jk = activeEncoderJack
        if (jk) {
            if (!jk.strip || !jk.strip.hw || !jk.strip.hw.hasGain)
                return "IN " + (jk.hwCh + 1) + " N/A"
            return "GAIN " + (jk.hwCh + 1) + " +" + Number(jk.strip.hw.gain || 0).toFixed(1) + " dB"
        }
        var mt = (_store && _store.mainDbText) ? String(_store.mainDbText) : "0.0"
        return "MAIN " + mt + (mt === "None" || mt === "-inf" || mt === "-\u221e" ? "" : " dB")
    }

    function encoderAccentColor() {
        if (isPhonesEncoder)
            return (phonesStrip && phonesStrip.mute) ? "#ff5c5c" : "#f0b849"
        if (activeEncoderJack)
            return "#4cd98c"
        return (_store && _store.mainMuted) ? "#ff5c5c" : "#4db8ff"
    }

    function encoderValue() {
        if (isPhonesEncoder)
            return phonesDbValue()
        var jk = activeEncoderJack
        if (jk && jk.strip && jk.strip.hw && jk.strip.hw.hasGain)
            return Number(jk.strip.hw.gain || 0)
        return (_store && _store.mainDb !== undefined) ? Math.max(-65.0, Number(_store.mainDb)) : 0.0
    }

    function encoderMin() {
        return activeEncoderJack ? 0.0 : -65.0
    }

    function encoderMax() {
        var jk = activeEncoderJack
        if (jk && jk.strip)
            return gainMaxForStrip(jk.strip)
        return 6.0
    }

    function encoderDefault() {
        if (isPhonesEncoder)
            return -12.0
        if (activeEncoderJack)
            return 0.0
        return 0.0
    }

    // Inline machined hex bolt rendered with lightweight GPU vector shapes.
    component HexBolt: Item {
        id: hb
        width: ThemeTokens.dp(18)
        height: ThemeTokens.dp(18)
        readonly property real sockR: Math.min(width, height) * 0.21

        // Drop shadow.
        Rectangle {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: 1
            width: Math.min(hb.width, hb.height) * 0.90
            height: width
            radius: width * 0.5
            color: ThemeTokens.alphaColor("#000000", 0.72)
        }

        // Metallic bolt head.
        Rectangle {
            anchors.centerIn: parent
            width: Math.min(hb.width, hb.height) * 0.90
            height: width
            radius: width * 0.5
            border.width: 1
            border.color: ThemeTokens.alphaColor("#e8eef5", 0.20)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#5c697d" }
                GradientStop { position: 0.52; color: "#232a35" }
                GradientStop { position: 1.0; color: "#0b0e13" }
            }

            // Soft specular cap highlight.
            Rectangle {
                x: parent.width * 0.16
                y: parent.height * 0.12
                width: parent.width * 0.42
                height: parent.height * 0.28
                radius: height * 0.5
                color: ThemeTokens.alphaColor("#e8eef5", 0.18)
            }
        }

        // Recessed hex rim (3 rotated rectangles form an exact regular hexagon).
        Item {
            anchors.centerIn: parent
            width: hb.sockR * 2.2
            height: width
            Repeater {
                model: [0, 60, 120]
                delegate: Rectangle {
                    required property int modelData
                    anchors.centerIn: parent
                    width: hb.sockR + 1.0
                    height: (hb.sockR + 1.0) * 1.732
                    rotation: modelData
                    color: ThemeTokens.alphaColor("#e8eef5", 0.14)
                }
            }
            Repeater {
                model: [0, 60, 120]
                delegate: Rectangle {
                    required property int modelData
                    anchors.centerIn: parent
                    width: hb.sockR
                    height: hb.sockR * 1.732
                    rotation: modelData
                    color: "#080b10"
                }
            }
        }
    }

    // Backlit hardware tactile button with LED bar (right faceplate bay).
    component HwFuncButton: Item {
        id: hfb
        property string text: ""
        property bool active: false
        property color ledColor: root.colCyan
        property bool enabledState: true
        signal clicked()

        implicitHeight: ThemeTokens.dp(root.isCompactFaceplate ? 28 : 30)
        implicitWidth: ThemeTokens.dp(root.isCompactFaceplate ? 44 : 54)
        Layout.preferredWidth: implicitWidth
        Layout.preferredHeight: implicitHeight
        opacity: enabledState ? 1.0 : 0.45

        Rectangle {
            anchors.fill: parent
            radius: ThemeTokens.dp(4)
            border.width: 1
            border.color: hfb.active ? ThemeTokens.alphaColor(hfb.ledColor, 0.72) : "#0b0e14"
            gradient: Gradient {
                GradientStop { position: 0.0; color: hfbMouse.pressed ? "#181e27" : (hfbMouse.containsMouse ? "#343f50" : "#2d3645") }
                GradientStop { position: 0.55; color: hfbMouse.pressed ? "#131820" : "#1c232d" }
                GradientStop { position: 1.0; color: "#141920" }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 1
                height: 1
                color: ThemeTokens.alphaColor("#e8eef5", hfb.active ? 0.24 : 0.14)
            }

            Column {
                anchors.centerIn: parent
                spacing: ThemeTokens.dp(4)

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: hfb.text
                    color: hfb.active ? "#f2f8ff" : "#c2d1e0"
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Bold
                    font.letterSpacing: 0.5
                }

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: ThemeTokens.dp(22)
                    height: ThemeTokens.dp(3)
                    radius: 1.5
                    color: hfb.active ? hfb.ledColor : "#0d1218"
                    border.width: hfb.active ? 0 : 1
                    border.color: ThemeTokens.alphaColor("#000000", 0.85)
                }
            }

            // Soft LED glow halo when lit.
            Rectangle {
                visible: hfb.active
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: ThemeTokens.dp(5)
                width: ThemeTokens.dp(28)
                height: ThemeTokens.dp(7)
                radius: 3
                color: ThemeTokens.alphaColor(hfb.ledColor, 0.26)
            }
        }

        MouseArea {
            id: hfbMouse
            anchors.fill: parent
            enabled: hfb.enabledState
            hoverEnabled: true
            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: hfb.clicked()
        }
    }

    // Hardware micro LED button used under front Neutrik/TRS jacks.
    component HwMicroLedBtn: Item {
        id: mbtn
        property string text: ""
        property bool active: false
        property color ledColor: root.colRed
        signal clicked()

        implicitWidth: Math.max(ThemeTokens.dp(root.isCompactFaceplate ? 26 : 36), mbRow.implicitWidth + ThemeTokens.dp(root.isCompactFaceplate ? 5 : 9))
        implicitHeight: ThemeTokens.dp(17)

        Rectangle {
            anchors.fill: parent
            radius: ThemeTokens.dp(3)
            border.width: 1
            border.color: mbtn.active ? ThemeTokens.alphaColor(mbtn.ledColor, 0.72) : ThemeTokens.alphaColor("#e8eef5", 0.14)
            gradient: Gradient {
                GradientStop {
                    position: 0.0
                    color: mbtn.active ? ThemeTokens.alphaColor(mbtn.ledColor, 0.24) : (mbMouse.containsMouse ? "#2e3948" : "#252e3a")
                }
                GradientStop {
                    position: 1.0
                    color: mbtn.active ? ThemeTokens.alphaColor(mbtn.ledColor, 0.12) : "#171d25"
                }
            }

            Row {
                id: mbRow
                anchors.centerIn: parent
                spacing: ThemeTokens.dp(3)

                Rectangle {
                    width: ThemeTokens.dp(5)
                    height: ThemeTokens.dp(5)
                    radius: width * 0.5
                    anchors.verticalCenter: parent.verticalCenter
                    color: mbtn.active ? mbtn.ledColor : "#2f3a47"
                    border.width: mbtn.active ? 0 : 1
                    border.color: "#090c11"
                }

                Text {
                    text: mbtn.text
                    color: mbtn.active ? "#f4f8fc" : "#9db0c4"
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(root.isCompactFaceplate ? 7 : 8)
                    font.weight: Font.Bold
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }

        MouseArea {
            id: mbMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: mbtn.clicked()
        }
    }

    // Machined aluminum mixer channel strip (74px wide).
    component AluminumStrip: Rectangle {
        id: st
        property var strip: null
        readonly property string stripKey: (strip && strip.key) ? String(strip.key) : ""
        readonly property string stripKind: (strip && strip.kind) ? String(strip.kind) : "in"
        readonly property int stripIndex: (strip && strip.index !== undefined) ? Number(strip.index) : 0
        readonly property bool isOut: stripKind === "out"
        readonly property bool isSelected: Boolean(strip && (strip.focused || (root.focusedStrip && root.focusedStrip.key === stripKey)))
        readonly property bool isSubmixOut: isOut && stripIndex === root.selectedSubmix
        readonly property bool isMuted: Boolean(strip && (strip.mute || strip.groupMuted))
        readonly property bool isSolo: Boolean(strip && (isOut ? strip.isCue : strip.solo))
        readonly property var hw: (strip && strip.hw) ? strip.hw : ({})
        readonly property bool hasP48: Boolean(stripKind === "in" && hw.hasP48)
        readonly property bool hasDsp: Boolean(strip && strip.hasSettings && stripKind !== "play")
        readonly property bool dspOpen: Boolean(stripKey !== "" && root.drawerKey === stripKey)
        readonly property color stripAccent: isSubmixOut ? root.colAmber : root.colCyan
        readonly property string badgeText: {
            if (!strip)
                return ""
            if (stripKind === "in" && hw.hasGain)
                return "+" + Math.round(Number(hw.gain || 0))
            return strip.stereo ? "ST" : "M"
        }

        width: ThemeTokens.dp(74)
        height: parent ? parent.height : ThemeTokens.dp(320)
        radius: ThemeTokens.dp(4)
        border.width: 1
        border.color: isSubmixOut ? ThemeTokens.alphaColor(root.colAmber, 0.78)
                    : (isSelected ? ThemeTokens.alphaColor(root.colCyan, 0.75)
                    : (stripHover.containsMouse ? ThemeTokens.alphaColor("#e8eef5", 0.22)
                    : ThemeTokens.alphaColor("#e8eef5", 0.08)))

        gradient: Gradient {
            GradientStop {
                position: 0.0
                color: st.isSubmixOut ? "#2e291d" : (st.isSelected ? "#223040" : root.colStripHi)
            }
            GradientStop {
                position: 1.0
                color: st.isSubmixOut ? "#1c1a15" : (st.isSelected ? "#17202b" : root.colStripLo)
            }
        }

        MouseArea {
            id: stripHover
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.RightButton
            onClicked: (mouse) => {
                if (mouse.button === Qt.RightButton && st.strip)
                    stripContextMenu.openFor(st.strip)
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: ThemeTokens.dp(4)
            spacing: ThemeTokens.dp(4)

            // Strip head: standard hw tag + name (click focuses strip / selects output submix).
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(28)
                Layout.minimumHeight: ThemeTokens.dp(28)
                Layout.maximumHeight: ThemeTokens.dp(28)
                Layout.fillHeight: false

                Column {
                    anchors.fill: parent
                    spacing: 1

                    RowLayout {
                        width: parent.width
                        spacing: ThemeTokens.dp(2)

                        Text {
                            Layout.fillWidth: true
                            text: {
                                if (!st.strip)
                                    return st.stripKind.toUpperCase() + " " + (st.stripIndex + 1)
                                var stdName = st.strip.standardName ? String(st.strip.standardName) : ""
                                var dispName = st.strip.name ? String(st.strip.name) : ""
                                if (stdName !== "" && stdName !== dispName)
                                    return stdName
                                return (st.stripKind === "in" ? "IN " : (st.stripKind === "play" ? "PB " : "OUT ")) + (st.stripIndex + 1)
                            }
                            color: root.colInkMuted
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(8)
                            elide: Text.ElideRight
                        }

                        Text {
                            text: st.badgeText
                            color: (st.hasP48 && st.hw.p48) ? root.colRed : st.stripAccent
                            font.family: ThemeTokens.fontMono
                            font.pixelSize: ThemeTokens.dp(8)
                            font.weight: Font.Bold
                        }
                    }

                    Text {
                        width: parent.width
                        text: (st.strip && st.strip.name) ? st.strip.name : "-"
                        color: root.colInk
                        font.family: ThemeTokens.fontUi
                        font.pixelSize: ThemeTokens.dp(10)
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: ThemeTokens.alphaColor("#e8eef5", 0.08)
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: (mouse) => {
                        if (!st.strip)
                            return
                        if (mouse.button === Qt.RightButton) {
                            stripContextMenu.openFor(st.strip)
                            return
                        }
                        root.callStore("focusStrip", [st.stripKey])
                        if (st.isOut)
                            root.callStore("selectSubmix", [st.stripIndex])
                    }
                }
            }

            // M | S (or M | CUE for outputs).
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(18)
                Layout.minimumHeight: ThemeTokens.dp(18)
                Layout.maximumHeight: ThemeTokens.dp(18)
                Layout.fillHeight: false
                spacing: ThemeTokens.dp(3)

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(3)
                    color: st.isMuted ? ThemeTokens.alphaColor(root.colRed, 0.28) : "#131820"
                    border.width: 1
                    border.color: st.isMuted ? root.colRed : ThemeTokens.alphaColor("#e8eef5", 0.12)

                    Text {
                        anchors.centerIn: parent
                        text: "M"
                        color: st.isMuted ? "#ffd4d4" : root.colInkMuted
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(9)
                        font.weight: Font.Bold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.callStore("setStripMute", [st.stripKey, !(st.strip && st.strip.mute)])
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(3)
                    color: st.isSolo
                           ? ThemeTokens.alphaColor(st.isOut ? root.colCyan : root.colAmber, 0.26)
                           : "#131820"
                    border.width: 1
                    border.color: st.isSolo
                                  ? (st.isOut ? root.colCyan : root.colAmber)
                                  : ThemeTokens.alphaColor("#e8eef5", 0.12)

                    Text {
                        anchors.centerIn: parent
                        text: st.isOut ? "CUE" : "S"
                        color: st.isSolo ? (st.isOut ? "#dff3ff" : "#fff0c7") : root.colInkMuted
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(st.isOut ? 7 : 9)
                        font.weight: Font.Bold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (st.isOut)
                                root.callStore("setStripCue", [st.stripIndex, !st.isSolo])
                            else
                                root.callStore("setStripSolo", [st.stripKey, !st.isSolo])
                        }
                    }
                }
            }

            // Pan control on inputs/playback; Balance or stereo badge on outputs.
            PanBarControl {
                visible: !st.isOut
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(15)
                Layout.minimumHeight: ThemeTokens.dp(15)
                Layout.maximumHeight: ThemeTokens.dp(15)
                Layout.fillHeight: false
                pan: (st.strip && st.strip.pan !== undefined) ? Number(st.strip.pan) : 0.0
                accentColor: st.stripAccent
                showLabel: false
                onPanMoved: (newPan) => root.callStore("setStripPan", [st.stripKey, newPan])
            }

            RowLayout {
                visible: st.isOut && Boolean(st.hw.hasBalance)
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(15)
                Layout.minimumHeight: ThemeTokens.dp(15)
                Layout.maximumHeight: ThemeTokens.dp(15)
                Layout.fillHeight: false
                spacing: ThemeTokens.dp(2)

                Text {
                    text: "BAL"
                    color: root.colInkMuted
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(7)
                    font.weight: Font.Bold
                }

                PanBarControl {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    pan: (st.hw.balance !== undefined) ? Math.max(-1.0, Math.min(1.0, Number(st.hw.balance) / 100.0)) : 0.0
                    accentColor: st.stripAccent
                    showLabel: false
                    onPanMoved: (newPan) => root.callStore("setHwBalance", [st.stripKey, Math.round(newPan * 100)])
                }
            }

            Rectangle {
                visible: st.isOut && !Boolean(st.hw.hasBalance)
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(15)
                Layout.minimumHeight: ThemeTokens.dp(15)
                Layout.maximumHeight: ThemeTokens.dp(15)
                Layout.fillHeight: false
                radius: ThemeTokens.dp(3)
                color: "#11161d"
                border.width: 1
                border.color: ThemeTokens.alphaColor("#e8eef5", 0.08)

                Text {
                    anchors.centerIn: parent
                    text: (st.strip && st.strip.isMain) ? "MAIN OUT"
                        : ((st.strip && st.strip.isPhones) ? "PHONES"
                        : ((st.strip && st.strip.stereo) ? "STEREO OUT" : "OUT"))
                    color: st.isSubmixOut ? root.colAmber : root.colInkMuted
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(7)
                    font.weight: Font.Bold
                    font.letterSpacing: 0.4
                }
            }

            // Fader well + dual live GpuMeterBar.
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: ThemeTokens.dp(72)
                spacing: ThemeTokens.dp(4)

                FaderControl {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    orientation: "vertical"
                    capStyle: st.isSubmixOut ? "gold" : "aluminum"
                    accentColor: st.stripAccent
                    showRuler: false
                    mutedEff: st.isMuted
                    handleResetExternally: true
                    defaultDb: 0.0
                    db: (st.strip && st.strip.db !== undefined) ? Number(st.strip.db) : -80.0
                    onDbMoved: (newDb) => root.callStore("setStripDb", [st.stripKey, newDb])
                    onResetRequested: root.callStore("setStripDb", [st.stripKey, 0.0])
                }

                GpuMeterBar {
                    Layout.preferredWidth: ThemeTokens.dp(st.strip && st.strip.stereo ? 16 : 10)
                    Layout.fillHeight: true
                    Layout.topMargin: ThemeTokens.dp(4)
                    Layout.bottomMargin: ThemeTokens.dp(4)
                    orientation: "vertical"
                    styleName: "aluminum"
                    busKind: st.stripKind
                    chanIndex: root.firstChannelIndex(st.strip)
                    channels: (st.strip && st.strip.stereo) ? 2 : 1
                    lowColor: "#4cd98c"
                    midColor: "#7de07a"
                    highColor: "#f0b849"
                    clipColor: "#ff5c5c"
                    bgColor: "#0a0e13"
                    holdColor: "#e8eef5"
                }
            }

            // LCD dB readout.
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(19)
                Layout.minimumHeight: ThemeTokens.dp(19)
                Layout.maximumHeight: ThemeTokens.dp(19)
                Layout.fillHeight: false
                radius: ThemeTokens.dp(3)
                color: "#0e1319"
                border.width: 1
                border.color: ThemeTokens.alphaColor("#e8eef5", 0.09)

                Text {
                    anchors.centerIn: parent
                    text: (st.strip && st.strip.dbText) ? String(st.strip.dbText) : ThemeTokens.formatDb(st.strip ? st.strip.db : -80.0)
                    color: st.isMuted ? root.colRed : (st.isSubmixOut ? "#ffebbd" : "#b7c8da")
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Medium
                }
            }

            // Fixed bottom micro slot: keeps LCD dB readouts aligned across all 3 bays.
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(17)
                Layout.minimumHeight: ThemeTokens.dp(17)
                Layout.maximumHeight: ThemeTokens.dp(17)
                Layout.fillHeight: false
                spacing: ThemeTokens.dp(3)

                Rectangle {
                    visible: st.hasDsp
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(3)
                    color: st.dspOpen
                           ? ThemeTokens.alphaColor(root.colCyan, 0.24)
                           : ((st.strip && (st.strip.eqOn || st.strip.dynOn || st.strip.roomOn))
                              ? ThemeTokens.alphaColor(root.colCyan, 0.12)
                              : "#131820")
                    border.width: 1
                    border.color: (st.dspOpen || (st.strip && (st.strip.eqOn || st.strip.dynOn || st.strip.roomOn)))
                                  ? ThemeTokens.alphaColor(root.colCyan, 0.62)
                                  : ThemeTokens.alphaColor("#e8eef5", 0.12)

                    Text {
                        anchors.centerIn: parent
                        text: "DSP"
                        color: st.dspOpen ? "#dff3ff" : root.colInkDim
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(8)
                        font.weight: Font.Bold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            root.callStore("focusStrip", [st.stripKey])
                            root.callStore("toggleDrawer", [st.stripKey, "eq"])
                        }
                    }
                }

                Rectangle {
                    visible: st.hasP48
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: ThemeTokens.dp(3)
                    color: st.hw.p48 ? ThemeTokens.alphaColor(root.colRed, 0.28) : "#131820"
                    border.width: 1
                    border.color: st.hw.p48 ? root.colRed : ThemeTokens.alphaColor("#e8eef5", 0.12)

                    Text {
                        anchors.centerIn: parent
                        text: "48V"
                        color: st.hw.p48 ? "#ffd4d4" : root.colInkMuted
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(8)
                        font.weight: Font.Bold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.callStore("setHwFlag", [st.stripKey, "p48", !Boolean(st.hw.p48)])
                    }
                }

                Item {
                    visible: !st.hasDsp && !st.hasP48
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
            }
        }
    }

    // Brushed aluminum fader bay card.
    component FaderBay: Rectangle {
        id: bay
        property string title: ""
        property string subtitle: ""
        property var stripsModel: []

        radius: ThemeTokens.dp(6)
        border.width: 1
        border.color: ThemeTokens.alphaColor("#e8eef5", 0.11)
        clip: true
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#1a2029" }
            GradientStop { position: 1.0; color: "#141920" }
        }

        // Subtle metallic sheen highlight (GPU vector shape, no software Canvas).
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 1
            height: 1
            color: ThemeTokens.alphaColor("#e8eef5", 0.12)
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: Math.min(parent.height * 0.35, ThemeTokens.dp(120))
            opacity: 0.14
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#e8eef5" }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: ThemeTokens.dp(26)
                color: ThemeTokens.alphaColor("#0a0e13", 0.68)

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: ThemeTokens.alphaColor("#e8eef5", 0.08)
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: ThemeTokens.dp(9)
                    anchors.rightMargin: ThemeTokens.dp(9)
                    spacing: ThemeTokens.dp(8)

                    Text {
                        text: bay.title
                        color: "#b7c8da"
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(10)
                        font.weight: Font.Bold
                        font.letterSpacing: 0.8
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: bay.subtitle
                        color: root.colCyan
                        font.family: ThemeTokens.fontMono
                        font.pixelSize: ThemeTokens.dp(9)
                        elide: Text.ElideRight
                    }
                }
            }

            ListView {
                id: stripList
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: ThemeTokens.dp(5)
                Layout.rightMargin: ThemeTokens.dp(5)
                Layout.topMargin: ThemeTokens.dp(5)
                Layout.bottomMargin: ThemeTokens.dp(5)
                orientation: ListView.Horizontal
                spacing: ThemeTokens.dp(4)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: ThemeTokens.dp(160)
                model: bay.stripsModel
                ScrollBar.horizontal: ScrollBar {
                    id: stripHScroll
                    policy: ScrollBar.AsNeeded
                    height: ThemeTokens.dp(6)
                }
                delegate: AluminumStrip {
                    required property var modelData
                    strip: modelData
                    height: Math.max(0, stripList.height - (stripList.contentWidth > stripList.width ? ThemeTokens.dp(8) : 0))
                }
            }
        }
    }

    // Root background (#12161c with subtle GPU-composited radial glow).
    Rectangle {
        anchors.fill: parent
        color: root.colVoid
        clip: true

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: -height * 0.55
            width: Math.max(parent.width * 0.9, ThemeTokens.dp(720))
            height: width * 0.55
            radius: width * 0.5
            color: ThemeTokens.alphaColor(root.colCyan, 0.03)
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: -height * 0.58
            width: Math.max(parent.width * 0.58, ThemeTokens.dp(460))
            height: width * 0.5
            radius: width * 0.5
            color: ThemeTokens.alphaColor(root.colCyan, 0.032)
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: -height * 0.62
            width: Math.max(parent.width * 0.34, ThemeTokens.dp(280))
            height: width * 0.44
            radius: width * 0.5
            color: ThemeTokens.alphaColor(root.colCyan, 0.025)
        }
    }

    // Main vertical layout: faceplate + slim toolbar + 3-column fader deck (+ optional DSP drawer).
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: ThemeTokens.dp(8)
        spacing: ThemeTokens.dp(8)

        // ================= 1. TOP 1U RME HALF-RACK FACEPLATE (194dp) =================
        Rectangle {
            id: rackChassis
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(194)
            radius: ThemeTokens.dp(7)
            color: root.colRail
            border.width: 1
            border.color: "#090c10"
            clip: true

            RowLayout {
                anchors.fill: parent
                spacing: 0

                // LEFT BRUSHED STEEL RACK EAR (32dp)
                Rectangle {
                    id: leftEar
                    Layout.preferredWidth: ThemeTokens.dp(32)
                    Layout.fillHeight: true
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#1b2029" }
                        GradientStop { position: 0.55; color: "#12161d" }
                        GradientStop { position: 1.0; color: "#0e1218" }
                    }

                    // Subtle brushed steel vertical sheen bands (GPU vector shapes).
                    Rectangle {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        x: ThemeTokens.dp(5)
                        width: 1
                        color: ThemeTokens.alphaColor("#e8eef5", 0.04)
                    }
                    Rectangle {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        x: ThemeTokens.dp(16)
                        width: 1
                        color: ThemeTokens.alphaColor("#000000", 0.16)
                    }
                    Rectangle {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        x: ThemeTokens.dp(24)
                        width: 1
                        color: ThemeTokens.alphaColor("#e8eef5", 0.03)
                    }

                    Rectangle {
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: 1
                        color: "#090c10"
                    }

                    HexBolt {
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.top: parent.top
                        anchors.topMargin: ThemeTokens.dp(18)
                    }

                    HexBolt {
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: ThemeTokens.dp(18)
                    }
                }

                // BRUSHED ANODIZED BLUE-SLATE ALUMINUM FACEPLATE
                Rectangle {
                    id: faceplateBody
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#2b3544" }
                        GradientStop { position: 0.12; color: "#222a36" }
                        GradientStop { position: 0.54; color: "#1f2631" }
                        GradientStop { position: 0.92; color: "#1a212b" }
                        GradientStop { position: 1.0; color: "#141921" }
                    }

                    // Horizontal anodized aluminum sheen bands (GPU vector shapes).
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        y: parent.height * 0.18
                        height: ThemeTokens.dp(18)
                        opacity: 0.04
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: "transparent" }
                            GradientStop { position: 0.5; color: "#e8eef5" }
                            GradientStop { position: 1.0; color: "transparent" }
                        }
                    }
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        y: parent.height * 0.52
                        height: 1
                        color: ThemeTokens.alphaColor("#000000", 0.14)
                    }
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        y: parent.height * 0.52 + 1
                        height: 1
                        color: ThemeTokens.alphaColor("#e8eef5", 0.035)
                    }

                    // Inset top specular rim and bottom bevel.
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: 1
                        color: ThemeTokens.alphaColor("#e8eef5", 0.24)
                    }
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 2
                        color: ThemeTokens.alphaColor("#05080c", 0.82)
                    }

                    // Top silkscreen brand header.
                    RowLayout {
                        id: silkRow
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.leftMargin: ThemeTokens.dp(14)
                        anchors.rightMargin: ThemeTokens.dp(14)
                        anchors.topMargin: ThemeTokens.dp(6)
                        height: ThemeTokens.dp(18)

                        Row {
                            spacing: ThemeTokens.dp(8)
                            Layout.alignment: Qt.AlignVCenter

                            Image {
                                source: "../../linuxface-mixer.svg"
                                width: ThemeTokens.dp(16)
                                height: ThemeTokens.dp(16)
                                sourceSize: Qt.size(32, 32)
                                fillMode: Image.PreserveAspectFit
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Text {
                                text: "LINUXFACE MIXER"
                                color: root.colInk
                                font.family: ThemeTokens.fontDisplay
                                font.pixelSize: ThemeTokens.dp(10)
                                font.letterSpacing: 0.8
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Text {
                                text: (_store && _store.deviceShortName)
                                      ? _store.deviceShortName.toUpperCase()
                                      : "FIREFACE UCX II"
                                color: "#9bb0c7"
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.letterSpacing: 1.0
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }

                        Item { Layout.fillWidth: true }

                        Text {
                            visible: root.width >= ThemeTokens.dp(880)
                            text: "HALF-RACK DSP"
                            color: "#b7c8da"
                            font.family: ThemeTokens.fontDisplay
                            font.pixelSize: ThemeTokens.dp(9)
                            font.letterSpacing: 1.4
                        }
                    }

                    // Main 3-zone hardware interior.
                    RowLayout {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: silkRow.bottom
                        anchors.bottom: parent.bottom
                        anchors.leftMargin: ThemeTokens.dp(root.isCompactFaceplate ? 8 : 14)
                        anchors.rightMargin: ThemeTokens.dp(root.isCompactFaceplate ? 8 : 14)
                        anchors.topMargin: ThemeTokens.dp(4)
                        anchors.bottomMargin: ThemeTokens.dp(10)
                        spacing: ThemeTokens.dp(root.isCompactFaceplate ? 6 : 12)

                        // LEFT HARDWARE JACKS BAY (4 Neutrik Combo / TRS inputs)
                        Row {
                            id: jacksBay
                            Layout.alignment: Qt.AlignVCenter
                            spacing: ThemeTokens.dp(root.isCompactFaceplate ? 4 : 8)

                            Repeater {
                                model: root.frontJackStrips
                                delegate: Rectangle {
                                    id: jackCard
                                    required property var modelData
                                    readonly property int hwCh: Number(modelData.hwCh)
                                    readonly property bool isCombo: Boolean(modelData.isCombo)
                                    readonly property string jackLabel: String(modelData.label || "IN")
                                    readonly property var stripObj: modelData.strip
                                    readonly property bool isLinked: Boolean(modelData.linked)
                                    readonly property var hw: (stripObj && stripObj.hw) ? stripObj.hw : ({})
                                    readonly property bool hasGain: Boolean(hw.hasGain)
                                    readonly property bool isEncoderTarget: root.encoderTarget === ("in:" + hwCh)
                                    readonly property bool isFocused: isEncoderTarget || Boolean(stripObj && stripObj.key && root.focusedStrip && root.focusedStrip.key === stripObj.key)
                                    readonly property real gainVal: Number(hw.gain || 0)

                                    width: isCombo
                                           ? ThemeTokens.dp(root.isCompactFaceplate ? 76 : (root.isNarrowFaceplate ? 88 : 104))
                                           : ThemeTokens.dp(root.isCompactFaceplate ? 74 : (root.isNarrowFaceplate ? 80 : 90))
                                    height: ThemeTokens.dp(152)
                                    radius: ThemeTokens.dp(6)
                                    color: isEncoderTarget ? ThemeTokens.alphaColor("#0c1d1a", 0.62)
                                         : (isFocused ? ThemeTokens.alphaColor("#0c1622", 0.62) : ThemeTokens.alphaColor("#0b0f15", 0.30))
                                    border.width: 1
                                    border.color: isEncoderTarget
                                                  ? ThemeTokens.alphaColor(root.colGreen, 0.85)
                                                  : (isFocused
                                                     ? ThemeTokens.alphaColor(root.colCyan, 0.70)
                                                     : (jackCardMouse.containsMouse ? ThemeTokens.alphaColor(root.colCyan, 0.34) : ThemeTokens.alphaColor("#e8eef5", 0.08)))

                                    MouseArea {
                                        id: jackCardMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.selectEncoderTarget("in:" + jackCard.hwCh)
                                    }

                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: ThemeTokens.dp(5)
                                        spacing: ThemeTokens.dp(3)

                                        Row {
                                            Layout.alignment: Qt.AlignHCenter
                                            spacing: ThemeTokens.dp(3)

                                            Text {
                                                text: jackCard.jackLabel
                                                color: "#dbe6f2"
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(8)
                                                font.weight: Font.Bold
                                                font.letterSpacing: 0.4
                                            }
                                            Text {
                                                text: String(jackCard.hwCh + 1)
                                                color: jackCard.isEncoderTarget ? root.colGreen : root.colCyan
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(8)
                                                font.weight: Font.Bold
                                            }
                                            Text {
                                                visible: jackCard.isLinked
                                                text: "LNK"
                                                color: root.colAmber
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(7)
                                                font.weight: Font.Bold
                                            }
                                        }

                                        GpuJackSocket {
                                            id: jackSocket
                                            Layout.alignment: Qt.AlignHCenter
                                            Layout.preferredWidth: jackCard.isCombo
                                                                   ? ThemeTokens.dp(root.isCompactFaceplate ? 54 : 74)
                                                                   : ThemeTokens.dp(root.isCompactFaceplate ? 48 : 62)
                                            Layout.preferredHeight: Layout.preferredWidth
                                            jackKind: jackCard.isCombo ? "combo" : "trs"
                                            busKind: "in"
                                            chanIndex: jackCard.hwCh
                                            focused: jackCard.isFocused
                                            accentColor: jackCard.isEncoderTarget ? "#4cd98c" : "#4db8ff"
                                            lowColor: "#4cd98c"
                                            highColor: "#f0b849"
                                            clipColor: "#ff5c5c"

                                            // Interactive gain ring drag + wheel (with Shift anchor reset).
                                            MouseArea {
                                                anchors.fill: parent
                                                preventStealing: true
                                                cursorShape: jackCard.hasGain ? Qt.SizeVerCursor : Qt.PointingHandCursor
                                                property real startY: 0
                                                property real startGain: 0
                                                property real lastGain: 0
                                                property bool lastFine: false
                                                onPressed: (mouse) => {
                                                    root.selectEncoderTarget("in:" + jackCard.hwCh)
                                                    if (!jackCard.stripObj || !jackCard.hasGain)
                                                        return
                                                    if (mouse.modifiers & Qt.AltModifier) {
                                                        root.callStore("setHwGain", [jackCard.stripObj.key, 0.0])
                                                        return
                                                    }
                                                    startY = mouse.y
                                                    startGain = Number(jackCard.hw.gain || 0)
                                                    lastGain = startGain
                                                    lastFine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                }
                                                onPositionChanged: (mouse) => {
                                                    if (!pressed || !jackCard.stripObj || !jackCard.hasGain)
                                                        return
                                                    var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                    if (fine !== lastFine) {
                                                        lastFine = fine
                                                        startY = mouse.y
                                                        startGain = lastGain
                                                        return
                                                    }
                                                    var maxG = root.gainMaxForStrip(jackCard.stripObj)
                                                    var sens = fine ? 0.05 : 0.25
                                                    var nextG = Math.max(0.0, Math.min(maxG, Math.round((startGain + (startY - mouse.y) * sens) * 10.0) / 10.0))
                                                    lastGain = nextG
                                                    root.callStore("setHwGain", [jackCard.stripObj.key, nextG])
                                                }
                                                onDoubleClicked: {
                                                    if (jackCard.stripObj && jackCard.hasGain)
                                                        root.callStore("setHwGain", [jackCard.stripObj.key, 0.0])
                                                }
                                                onWheel: (wheel) => {
                                                    if (wheel.angleDelta.y === 0)
                                                        return
                                                    root.selectEncoderTarget("in:" + jackCard.hwCh)
                                                    if (!jackCard.stripObj || !jackCard.hasGain)
                                                        return
                                                    var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                    var step = fine ? 0.1 : 0.5
                                                    var dir = wheel.angleDelta.y > 0 ? 1 : -1
                                                    var maxG = root.gainMaxForStrip(jackCard.stripObj)
                                                    var curG = Number(jackCard.hw.gain || 0)
                                                    var nextG = Math.max(0.0, Math.min(maxG, Math.round((curG + dir * step) * 10.0) / 10.0))
                                                    root.callStore("setHwGain", [jackCard.stripObj.key, nextG])
                                                    wheel.accepted = true
                                                }
                                            }
                                        }

                                        Text {
                                            Layout.alignment: Qt.AlignHCenter
                                            text: jackCard.hasGain
                                                  ? ("+" + jackCard.gainVal.toFixed(1) + " dB")
                                                  : ((jackCard.stripObj && jackCard.stripObj.dbText) ? String(jackCard.stripObj.dbText) : "N/A")
                                            color: jackCard.isEncoderTarget ? "#a9f2ca" : "#9ec8e8"
                                            font.family: ThemeTokens.fontMono
                                            font.pixelSize: ThemeTokens.dp(9)
                                        }

                                        Row {
                                            Layout.alignment: Qt.AlignHCenter
                                            spacing: ThemeTokens.dp(3)

                                            HwMicroLedBtn {
                                                visible: Boolean(jackCard.stripObj && jackCard.hw.hasP48)
                                                text: "48V"
                                                active: Boolean(jackCard.hw.p48)
                                                ledColor: root.colRed
                                                onClicked: {
                                                    if (jackCard.stripObj)
                                                        root.callStore("setHwFlag", [jackCard.stripObj.key, "p48", !Boolean(jackCard.hw.p48)])
                                                }
                                            }

                                            HwMicroLedBtn {
                                                visible: Boolean(jackCard.stripObj && !jackCard.hw.hasP48 && jackCard.hw.hasHiz)
                                                text: "HI-Z"
                                                active: Boolean(jackCard.hw.hiz)
                                                ledColor: root.colAmber
                                                onClicked: {
                                                    if (jackCard.stripObj)
                                                        root.callStore("setHwFlag", [jackCard.stripObj.key, "hiz", !Boolean(jackCard.hw.hiz)])
                                                }
                                            }

                                            HwMicroLedBtn {
                                                visible: Boolean(jackCard.stripObj && jackCard.hw.hasAutoset)
                                                text: "AUTO"
                                                active: Boolean(jackCard.hw.autoset)
                                                ledColor: root.colCyan
                                                onClicked: {
                                                    if (jackCard.stripObj)
                                                        root.callStore("setHwFlag", [jackCard.stripObj.key, "autoset", !Boolean(jackCard.hw.autoset)])
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // CENTER RECESSED OLED BEZEL WITH ENCODER TARGET SELECTOR
                        Rectangle {
                            id: oledBezel
                            Layout.fillWidth: true
                            Layout.minimumWidth: ThemeTokens.dp(root.isCompactFaceplate ? 168 : 240)
                            Layout.preferredHeight: ThemeTokens.dp(152)
                            Layout.alignment: Qt.AlignVCenter
                            radius: ThemeTokens.dp(7)
                            border.width: 1
                            border.color: "#080b0f"
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: "#0d1117" }
                                GradientStop { position: 1.0; color: "#151b24" }
                            }

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: ThemeTokens.dp(5)
                                spacing: ThemeTokens.dp(3)

                                // Interactive OLED/encoder target selector bar.
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: ThemeTokens.dp(18)
                                    spacing: ThemeTokens.dp(3)

                                    Repeater {
                                        model: [
                                            { key: "main", label: "MAIN", col: root.colCyan },
                                            { key: "phones", label: "PH", col: root.colAmber },
                                            { key: "in:0", label: "G1", col: root.colGreen },
                                            { key: "in:1", label: "G2", col: root.colGreen },
                                            { key: "in:2", label: "G3", col: root.colGreen },
                                            { key: "in:3", label: "G4", col: root.colGreen }
                                        ]
                                        delegate: Rectangle {
                                            id: targetPill
                                            required property var modelData
                                            readonly property bool selected: root.encoderTarget === modelData.key
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            radius: ThemeTokens.dp(3)
                                            color: selected ? ThemeTokens.alphaColor(modelData.col, 0.24) : "#11161d"
                                            border.width: 1
                                            border.color: selected ? ThemeTokens.alphaColor(modelData.col, 0.80) : ThemeTokens.alphaColor("#e8eef5", 0.10)

                                            Text {
                                                anchors.centerIn: parent
                                                text: targetPill.modelData.label
                                                color: targetPill.selected ? "#f2f8ff" : root.colInkMuted
                                                font.family: ThemeTokens.fontMono
                                                font.pixelSize: ThemeTokens.dp(8)
                                                font.weight: Font.Bold
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: root.selectEncoderTarget(targetPill.modelData.key)
                                            }
                                        }
                                    }
                                }

                                GpuUcx2Oled {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    modeTag: root.buildOledModeTag()
                                    channelName: root.buildOledChannelName()
                                    channelSub: root.buildOledSub()
                                    valueText: root.buildOledValue()
                                    unitText: root.buildOledUnit()
                                    rateText: (root._store && root._store.rateText) ? String(root._store.rateText) : "48 kHz"
                                    clockText: root.shortClockLabel(root._store ? root._store.clockSource : "internal")
                                    dspText: (root._store && _store.dspText) ? String(_store.dspText) : ""
                                    flagsList: root.buildOledFlags()
                                    accentColor: root.encoderAccentColor()
                                    amberColor: "#f0b849"
                                    dangerColor: "#ff5c5c"
                                }
                            }
                        }

                        // RIGHT HARDWARE BAY: 2x4 Control Buttons + Encoder + Phones TRS Jack
                        RowLayout {
                            Layout.alignment: Qt.AlignVCenter
                            spacing: ThemeTokens.dp(root.isCompactFaceplate ? 6 : 10)

                            // 2x4 backlit hardware control room buttons.
                            GridLayout {
                                Layout.alignment: Qt.AlignVCenter
                                columns: 2
                                rowSpacing: ThemeTokens.dp(root.isCompactFaceplate ? 3 : 4)
                                columnSpacing: ThemeTokens.dp(root.isCompactFaceplate ? 4 : 5)

                                HwFuncButton {
                                    text: "PHONES"
                                    active: root.isPhonesEncoder || (root.activePhonesPair >= 0 && root.selectedSubmix === root.activePhonesPair)
                                    ledColor: root.colAmber
                                    onClicked: root.selectEncoderTarget("phones")
                                }
                                HwFuncButton {
                                    text: "EXT"
                                    active: root.extInOn
                                    ledColor: root.colGreen
                                    onClicked: root.callStore("toggleExtIn", [])
                                }
                                HwFuncButton {
                                    text: "DIM"
                                    active: Boolean(root._store && root._store.dimOn)
                                    ledColor: root.colAmber
                                    onClicked: root.callStore("toggleDim", [])
                                }
                                HwFuncButton {
                                    text: "MONO"
                                    active: Boolean(root._store && root._store.monoOn)
                                    ledColor: root.colCyan
                                    onClicked: root.callStore("toggleMono", [])
                                }
                                HwFuncButton {
                                    text: "SPK B"
                                    active: Boolean(root._store && root._store.speakerBOn)
                                    enabledState: Boolean(root._store && root._store.speakerBAvailable)
                                    ledColor: root.colAmber
                                    onClicked: root.callStore("toggleSpeakerB", [])
                                }
                                HwFuncButton {
                                    text: "RECALL"
                                    active: false
                                    ledColor: root.colCyan
                                    onClicked: root.callStore("recallMain", [])
                                }
                                HwFuncButton {
                                    text: "TB"
                                    active: Boolean(root._store && root._store.talkbackOn)
                                    ledColor: root.colRed
                                    onClicked: root.callStore("toggleTalkback", [])
                                }
                                HwFuncButton {
                                    text: "MUTE"
                                    active: Boolean(root._store && root._store.mainMuted)
                                    ledColor: root.colRed
                                    onClicked: root.callStore("toggleMainMute", [])
                                }
                            }

                            // Interactive knurled rotary main encoder (coherent with OLED target).
                            ColumnLayout {
                                Layout.alignment: Qt.AlignVCenter
                                spacing: ThemeTokens.dp(4)

                                Rectangle {
                                    Layout.alignment: Qt.AlignHCenter
                                    width: ThemeTokens.dp(root.isCompactFaceplate ? 82 : 106)
                                    height: width
                                    radius: width * 0.5
                                    color: "#0b0f14"
                                    border.width: 1
                                    border.color: ThemeTokens.alphaColor("#e8eef5", 0.14)

                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.margins: ThemeTokens.dp(3)
                                        radius: width * 0.5
                                        color: "transparent"
                                        border.width: 2
                                        border.color: ThemeTokens.alphaColor(root.encoderAccentColor(), 0.45)
                                    }

                                    GpuRotaryDial {
                                        id: mainEncoder
                                        anchors.centerIn: parent
                                        width: ThemeTokens.dp(root.isCompactFaceplate ? 74 : 98)
                                        height: width
                                        styleName: "ucx2_encoder"
                                        value: root.encoderValue()
                                        minValue: root.encoderMin()
                                        maxValue: root.encoderMax()
                                        defaultValue: root.encoderDefault()
                                        accentColor: root.encoderAccentColor()
                                        ringColor: "#2d3948"
                                        bodyTop: "#4e5968"
                                        bodyBot: "#141920"
                                        textColor: "#e8eef5"

                                        MouseArea {
                                            anchors.fill: parent
                                            preventStealing: true
                                            cursorShape: Qt.SizeVerCursor
                                            property real lastY: 0
                                            property real accumPx: 0
                                            property bool lastFine: false
                                            onPressed: (mouse) => {
                                                if (mouse.modifiers & Qt.AltModifier) {
                                                    root.resetEncoderTarget()
                                                    return
                                                }
                                                lastY = mouse.y
                                                accumPx = 0
                                                lastFine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                            }
                                            onPositionChanged: (mouse) => {
                                                if (!pressed)
                                                    return
                                                var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                if (fine !== lastFine) {
                                                    lastFine = fine
                                                    lastY = mouse.y
                                                    accumPx = 0
                                                    return
                                                }
                                                var dy = lastY - mouse.y
                                                lastY = mouse.y
                                                accumPx += dy
                                                var stepPx = fine ? 10.0 : 5.0
                                                var clicks = Math.trunc(accumPx / stepPx)
                                                if (clicks !== 0) {
                                                    accumPx -= clicks * stepPx
                                                    root.stepEncoderTarget(clicks, fine)
                                                }
                                            }
                                            onDoubleClicked: root.resetEncoderTarget()
                                            onWheel: (wheel) => {
                                                if (wheel.angleDelta.y === 0)
                                                    return
                                                var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                var clicks = wheel.angleDelta.y > 0 ? 1 : -1
                                                root.stepEncoderTarget(clicks, fine)
                                                wheel.accepted = true
                                            }
                                        }
                                    }
                                }

                                Text {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: root.encoderCaptionText()
                                    color: root.encoderAccentColor()
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    font.weight: Font.Bold
                                    font.letterSpacing: 0.6
                                }
                            }

                            // 1/4" Phones TRS Jack Socket + inline level fader (safe reset -12 dB).
                            Rectangle {
                                id: phonesJackCard
                                visible: root.width >= ThemeTokens.dp(820)
                                width: ThemeTokens.dp(root.isCompactFaceplate ? 70 : 88)
                                height: ThemeTokens.dp(152)
                                radius: ThemeTokens.dp(6)
                                color: (root.isPhonesEncoder || (root.activePhonesPair >= 0 && root.selectedSubmix === root.activePhonesPair))
                                       ? ThemeTokens.alphaColor("#1d170c", 0.48)
                                       : ThemeTokens.alphaColor("#0b0f15", 0.30)
                                border.width: 1
                                border.color: (root.isPhonesEncoder || (root.activePhonesPair >= 0 && root.selectedSubmix === root.activePhonesPair))
                                              ? ThemeTokens.alphaColor(root.colAmber, 0.78)
                                              : (phMouse.containsMouse ? ThemeTokens.alphaColor(root.colCyan, 0.38) : ThemeTokens.alphaColor("#e8eef5", 0.08))

                                MouseArea {
                                    id: phMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.selectEncoderTarget("phones")
                                }

                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: ThemeTokens.dp(5)
                                    spacing: ThemeTokens.dp(3)

                                    Text {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: "PHONES"
                                        color: "#dbe6f2"
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(8)
                                        font.weight: Font.Bold
                                        font.letterSpacing: 0.5
                                    }

                                    GpuJackSocket {
                                        Layout.alignment: Qt.AlignHCenter
                                        Layout.preferredWidth: ThemeTokens.dp(root.isCompactFaceplate ? 44 : 58)
                                        Layout.preferredHeight: Layout.preferredWidth
                                        jackKind: "phones"
                                        busKind: "out"
                                        chanIndex: root.firstChannelIndex(root.phonesStrip)
                                        focused: root.isPhonesEncoder || (root.activePhonesPair >= 0 && root.selectedSubmix === root.activePhonesPair)
                                        accentColor: "#f0b849"
                                        lowColor: "#4cd98c"
                                        highColor: "#f0b849"
                                        clipColor: "#ff5c5c"

                                        MouseArea {
                                            anchors.fill: parent
                                            preventStealing: true
                                            cursorShape: Qt.SizeVerCursor
                                            property real startY: 0
                                            property real startDb: -12.0
                                            property real lastDb: -12.0
                                            property bool lastFine: false
                                            onPressed: (mouse) => {
                                                root.selectEncoderTarget("phones")
                                                if (mouse.modifiers & Qt.AltModifier) {
                                                    root.applyPhonesDb(-12.0)
                                                    return
                                                }
                                                startY = mouse.y
                                                startDb = root.phonesDbValue()
                                                lastDb = startDb
                                                lastFine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                            }
                                            onPositionChanged: (mouse) => {
                                                if (!pressed)
                                                    return
                                                var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                if (fine !== lastFine) {
                                                    lastFine = fine
                                                    startY = mouse.y
                                                    startDb = lastDb
                                                    return
                                                }
                                                var sens = fine ? 0.05 : 0.25
                                                var nextDb = Math.max(-65.0, Math.min(6.0, Math.round((startDb + (startY - mouse.y) * sens) * 10.0) / 10.0))
                                                lastDb = nextDb
                                                root.applyPhonesDb(nextDb)
                                            }
                                            onDoubleClicked: root.applyPhonesDb(-12.0)
                                            onWheel: (wheel) => {
                                                if (wheel.angleDelta.y === 0)
                                                    return
                                                root.selectEncoderTarget("phones")
                                                var fine = Boolean(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                                var step = fine ? 0.1 : 0.5
                                                var dir = wheel.angleDelta.y > 0 ? 1 : -1
                                                var nextDb = Math.max(-65.0, Math.min(6.0, Math.round((root.phonesDbValue() + dir * step) * 10.0) / 10.0))
                                                root.applyPhonesDb(nextDb)
                                                wheel.accepted = true
                                            }
                                        }
                                    }

                                    Text {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: root.phonesDbDisplay() + (root.phonesDbDisplay() === "None" || root.phonesDbDisplay() === "-inf" || root.phonesDbDisplay() === "-\u221e" ? "" : " dB")
                                        color: "#ffdca0"
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(9)
                                    }

                                    FaderControl {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: ThemeTokens.dp(16)
                                        Layout.minimumHeight: ThemeTokens.dp(16)
                                        Layout.maximumHeight: ThemeTokens.dp(16)
                                        orientation: "horizontal"
                                        capStyle: "gold"
                                        accentColor: root.colAmber
                                        showRuler: false
                                        handleResetExternally: true
                                        minDb: -65.0
                                        maxDb: 6.0
                                        defaultDb: -12.0
                                        mutedEff: Boolean(root.phonesStrip && root.phonesStrip.mute)
                                        db: root.phonesDbValue()
                                        onDbMoved: (newDb) => root.applyPhonesDb(newDb)
                                        onResetRequested: root.applyPhonesDb(-12.0)
                                    }

                                    Text {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: root.phonesShortLabel()
                                        color: "#93a7bd"
                                        font.family: ThemeTokens.fontMono
                                        font.pixelSize: ThemeTokens.dp(8)
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }
                    }
                }

                // RIGHT BRUSHED STEEL RACK EAR (32dp)
                Rectangle {
                    id: rightEar
                    Layout.preferredWidth: ThemeTokens.dp(32)
                    Layout.fillHeight: true
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#1b2029" }
                        GradientStop { position: 0.55; color: "#12161d" }
                        GradientStop { position: 1.0; color: "#0e1218" }
                    }

                    // Subtle brushed steel vertical sheen bands (GPU vector shapes).
                    Rectangle {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        x: ThemeTokens.dp(5)
                        width: 1
                        color: ThemeTokens.alphaColor("#e8eef5", 0.04)
                    }
                    Rectangle {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        x: ThemeTokens.dp(16)
                        width: 1
                        color: ThemeTokens.alphaColor("#000000", 0.16)
                    }
                    Rectangle {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        x: ThemeTokens.dp(24)
                        width: 1
                        color: ThemeTokens.alphaColor("#e8eef5", 0.03)
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: 1
                        color: "#090c10"
                    }

                    HexBolt {
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.top: parent.top
                        anchors.topMargin: ThemeTokens.dp(18)
                    }

                    HexBolt {
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: ThemeTokens.dp(18)
                    }
                }
            }
        }

        // ================= 2. SLIM MACHINED CONTROL TOOLBAR (36dp) =================
        // NO theme switcher, NO Panels button, NO duplicated Control Room buttons.
        Rectangle {
            id: toolbar
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(36)
            radius: ThemeTokens.dp(6)
            border.width: 1
            border.color: ThemeTokens.alphaColor("#e8eef5", 0.11)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#1d232d" }
                GradientStop { position: 1.0; color: "#151a22" }
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: ThemeTokens.dp(10)
                anchors.rightMargin: ThemeTokens.dp(10)
                spacing: ThemeTokens.dp(8)

                // Segmented view tabs: Mixer | Matrix | Analyzer
                Row {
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
                            compact: true
                            checked: root.activeViewMode === modelData.key
                            customColor: root.colCyan
                            onClicked: root.callStore("setViewMode", [modelData.key])
                        }
                    }
                }

                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(18)
                    color: ThemeTokens.alphaColor("#e8eef5", 0.12)
                }

                // Compact submix selector pills.
                Text {
                    text: "SUBMIX"
                    color: root.colInkMuted
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Bold
                    font.letterSpacing: 0.6
                }

                Flickable {
                    id: submixFlick
                    Layout.fillWidth: true
                    Layout.preferredHeight: ThemeTokens.dp(24)
                    clip: true
                    contentWidth: submixRow.implicitWidth
                    contentHeight: height
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.horizontal: ScrollBar {
                        policy: ScrollBar.AsNeeded
                        height: ThemeTokens.dp(4)
                    }

                    Row {
                        id: submixRow
                        height: parent.height
                        spacing: ThemeTokens.dp(4)

                        Repeater {
                            model: root.submixList
                            delegate: ChipButton {
                                required property var modelData
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData && modelData.name ? String(modelData.name) : ""
                                compact: true
                                checked: Boolean(modelData && modelData.selected)
                                customColor: root.colAmber
                                onClicked: {
                                    if (modelData && modelData.pair !== undefined)
                                        root.callStore("selectSubmix", [Number(modelData.pair)])
                                }
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(18)
                    color: ThemeTokens.alphaColor("#e8eef5", 0.12)
                }

                // Snapshots 1..8 (left-click recall, right-click store) + Store arm toggle.
                Text {
                    text: "SNAP"
                    color: root.colInkMuted
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.Bold
                    font.letterSpacing: 0.6
                }

                Row {
                    spacing: ThemeTokens.dp(3)

                    Repeater {
                        model: root.slotsList.length > 0 ? root.slotsList.slice(0, 8) : [0, 1, 2, 3, 4, 5, 6, 7]
                        delegate: Rectangle {
                            id: snapBtn
                            required property var modelData
                            required property int index
                            readonly property bool isObj: typeof modelData === "object" && modelData !== null
                            readonly property int slotIdx: isObj && modelData.index !== undefined ? Number(modelData.index) : index
                            readonly property bool isActive: isObj && Boolean(modelData.active)
                            readonly property bool isFilled: isObj && Boolean(modelData.filled)

                            width: ThemeTokens.dp(22)
                            height: ThemeTokens.dp(20)
                            radius: ThemeTokens.dp(3)
                            color: root.storeArmed
                                   ? ThemeTokens.alphaColor(root.colRed, 0.18)
                                   : (isActive ? ThemeTokens.alphaColor(root.colCyan, 0.22)
                                      : (isFilled ? "#1b232e" : "#141920"))
                            border.width: 1
                            border.color: root.storeArmed
                                          ? ThemeTokens.alphaColor(root.colRed, 0.62)
                                          : (isActive ? root.colCyan
                                             : (isFilled ? ThemeTokens.alphaColor("#e8eef5", 0.24)
                                                : ThemeTokens.alphaColor("#e8eef5", 0.10)))

                            Text {
                                anchors.centerIn: parent
                                text: String(snapBtn.slotIdx + 1)
                                color: snapBtn.isActive ? "#dff3ff" : (snapBtn.isFilled ? root.colInk : root.colInkMuted)
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: snapBtn.isActive || snapBtn.isFilled ? Font.Bold : Font.Medium
                            }

                            MouseArea {
                                anchors.fill: parent
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                cursorShape: Qt.PointingHandCursor
                                onClicked: (mouse) => {
                                    if (mouse.button === Qt.RightButton)
                                        root.callStore("storeSlot", [snapBtn.slotIdx])
                                    else
                                        root.callStore("slotClicked", [snapBtn.slotIdx])
                                }
                            }
                        }
                    }

                    ChipButton {
                        text: "Store"
                        compact: true
                        checked: root.storeArmed
                        tone: "danger"
                        onClicked: {
                            if (root._store)
                                root._store.storeArmed = !Boolean(root._store.storeArmed)
                        }
                    }
                }

                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: ThemeTokens.dp(18)
                    color: ThemeTokens.alphaColor("#e8eef5", 0.12)
                }

                ChipButton {
                    text: "Trim"
                    compact: true
                    led: true
                    tone: "solo"
                    checked: root.trimOn
                    onClicked: root.callStore("setTrim", [!root.trimOn])
                }

                ChipButton {
                    text: "Reset Peaks"
                    compact: true
                    customColor: root.colCyan
                    onClicked: root.callStore("resetPeaks", [])
                }

                ChipButton {
                    text: "Settings"
                    compact: true
                    customColor: root.colCyan
                    onClicked: {
                        if (root._store)
                            root._store.settingsOpen = true
                    }
                }
            }
        }

        // ================= 3. BOTTOM 3-COLUMN MACHINED ALUMINUM FADER DECK =================
        // Side-by-side (1.32 : 1.0 : 0.92) at >= 1080dp; stacks vertically on narrower widths.
        GridLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            columns: root.isWideDeck ? 3 : 1
            rows: root.isWideDeck ? 1 : 3
            columnSpacing: ThemeTokens.dp(8)
            rowSpacing: ThemeTokens.dp(8)

            FaderBay {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.horizontalStretchFactor: root.isWideDeck ? 132 : 100
                Layout.preferredWidth: root.isWideDeck ? 0 : -1
                Layout.minimumHeight: ThemeTokens.dp(220)
                title: "INPUTS"
                subtitle: "Submix -> " + ((root._store && root._store.activeSubmixName) ? root._store.activeSubmixName : "Main Out")
                stripsModel: root.visibleInStrips
            }

            FaderBay {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.horizontalStretchFactor: 100
                Layout.preferredWidth: root.isWideDeck ? 0 : -1
                Layout.minimumHeight: ThemeTokens.dp(220)
                title: "PLAYBACK"
                subtitle: "Submix -> " + ((root._store && root._store.activeSubmixName) ? root._store.activeSubmixName : "Main Out")
                stripsModel: root.visiblePlayStrips
            }

            FaderBay {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.horizontalStretchFactor: root.isWideDeck ? 92 : 100
                Layout.preferredWidth: root.isWideDeck ? 0 : -1
                Layout.minimumHeight: ThemeTokens.dp(220)
                title: "OUTPUTS"
                subtitle: "Click header to select Submix"
                stripsModel: root.visibleOutStrips
            }
        }

        // Inline DSP drawer when user clicks DSP button on a strip.
        InlineDspDrawer {
            Layout.fillWidth: true
            Layout.preferredHeight: ThemeTokens.dp(196)
            visible: root.drawerKey !== "" && root.drawerStrip !== null
            strip: root.drawerStrip
            activeTab: root.drawerTab
            onActiveTabChanged: {
                if (root._store && root.drawerKey !== "" && activeTab && root._store.drawerTab !== activeTab)
                    root._store.drawerTab = activeTab
            }
            onCloseRequested: root.callStore("closeDrawer", [])
        }
    }

    StripContextMenu {
        id: stripContextMenu
    }
}
