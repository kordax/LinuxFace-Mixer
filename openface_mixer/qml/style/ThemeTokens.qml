pragma Singleton
import QtQuick

QtObject {
    id: root

    // Optional explicit binding when used outside a root context carrying `store`.
    property var appStore: null
    readonly property var _store: appStore !== null ? appStore : (typeof store !== "undefined" ? store : null)

    readonly property string themeKey: {
        if (_store && _store.themeKey && palettes[_store.themeKey] !== undefined)
            return _store.themeKey
        return "obsidian_vector"
    }

    readonly property real scale: {
        if (_store && _store.uiScale !== undefined && _store.uiScale > 0)
            return _store.uiScale
        return 1.0
    }

    readonly property var palettes: ({
        "obsidian_vector": {
            label: "Obsidian Vector",
            bg: "#0b0d10",
            bgElev: "#20252e",
            panel: "#13161b",
            well: "#1a1e25",
            card: "#101318",
            hair: "#252b35",
            hairStrong: "#323a47",
            text: "#eceae2",
            soft: "#c8c6bd",
            dim: "#9e9d95",
            muted: "#767671",
            accent: "#e5c279",
            accentAlt: "#6aa2e8",
            accentInk: "#14120e",
            danger: "#e55b50",
            warn: "#e2aa48",
            ok: "#58c982",
            muteCol: "#e55b50",
            soloCol: "#e5c279",
            kindIn: "#e5c279",
            kindPlay: "#62c498",
            kindOut: "#7caed2",
            meterLow: "#58c982",
            meterMid: "#e2aa48",
            meterHigh: "#f0b849",
            meterClip: "#e55b50",
            meterBg: "#0b0d10",
            capTop: "#4b5260",
            capMid: "#1d2129",
            capBot: "#20242d",
            radiusSm: 4,
            radiusMd: 6,
            radiusLg: 8,
            meterStyle: "obsidian",
            dialStyle: "obsidian",
            faderStyle: "obsidian"
        },
        "ucx2_faceplate": {
            label: "UCX II Rack",
            bg: "#12161c",
            bgElev: "#2b3442",
            panel: "#202731",
            well: "#161b22",
            card: "#1b212a",
            hair: "#2d3642",
            hairStrong: "#3d4959",
            text: "#e8eef5",
            soft: "#c3d0df",
            dim: "#9aa8b8",
            muted: "#8b9cb0",
            accent: "#4db8ff",
            accentAlt: "#f0b849",
            accentInk: "#090d12",
            danger: "#ff5c5c",
            warn: "#f0b849",
            ok: "#4cd98c",
            muteCol: "#ff5c5c",
            soloCol: "#f0b849",
            kindIn: "#4db8ff",
            kindPlay: "#4cd98c",
            kindOut: "#f0b849",
            meterLow: "#4cd98c",
            meterMid: "#f0b849",
            meterHigh: "#f0b849",
            meterClip: "#ff5c5c",
            meterBg: "#090d12",
            capTop: "#dce5ef",
            capMid: "#7c8a9a",
            capBot: "#b7c4d2",
            radiusSm: 3,
            radiusMd: 4,
            radiusLg: 6,
            meterStyle: "aluminum",
            dialStyle: "aluminum",
            faderStyle: "aluminum"
        },
        "copper_analog": {
            label: "Copper Analog",
            bg: "#17110e",
            bgElev: "#2b201b",
            panel: "#221915",
            well: "#19120e",
            card: "#33251e",
            hair: "#3e2e26",
            hairStrong: "#5a4134",
            text: "#faeee6",
            soft: "#e2cbbd",
            dim: "#cdb4a4",
            muted: "#9e8475",
            accent: "#f1bc96",
            accentAlt: "#d98a5f",
            accentInk: "#17110e",
            danger: "#d95b48",
            warn: "#f5cf8b",
            ok: "#c0d9ac",
            muteCol: "#d95b48",
            soloCol: "#f2be6b",
            kindIn: "#f1bc96",
            kindPlay: "#c0d9ac",
            kindOut: "#d98a5f",
            meterLow: "#6b9154",
            meterMid: "#c0d9ac",
            meterHigh: "#f1bc96",
            meterClip: "#ffb8ab",
            meterBg: "#110c09",
            capTop: "#594236",
            capMid: "#1b120e",
            capBot: "#2f211b",
            radiusSm: 4,
            radiusMd: 6,
            radiusLg: 10,
            meterStyle: "copper",
            dialStyle: "copper",
            faderStyle: "copper"
        },
        "cacao_espresso": {
            label: "Cacao Espresso",
            bg: "#12100d",
            bgElev: "#302920",
            panel: "#1a1713",
            well: "#0e0c09",
            card: "#26211a",
            hair: "#443a2b",
            hairStrong: "#5c4d38",
            text: "#f7f1e4",
            soft: "#dcd0ba",
            dim: "#bfb29b",
            muted: "#9b8e78",
            accent: "#e5c279",
            accentAlt: "#f0ce8e",
            accentInk: "#1a1713",
            danger: "#ef6a5b",
            warn: "#f0ce8e",
            ok: "#bddba7",
            muteCol: "#ef6a5b",
            soloCol: "#e5c279",
            kindIn: "#e5c279",
            kindPlay: "#bddba7",
            kindOut: "#f0ce8e",
            meterLow: "#7ea96a",
            meterMid: "#bddba7",
            meterHigh: "#e5c279",
            meterClip: "#ffb6ad",
            meterBg: "#0e0c09",
            capTop: "#40372c",
            capMid: "#191510",
            capBot: "#3d3429",
            radiusSm: 8,
            radiusMd: 12,
            radiusLg: 16,
            meterStyle: "cacao",
            dialStyle: "cacao",
            faderStyle: "cacao"
        },
        "horizontal_blade": {
            label: "Horizontal Blade",
            bg: "#0d0f11",
            bgElev: "#1a1e23",
            panel: "#111417",
            well: "#0a0c0e",
            card: "#131619",
            hair: "#23282e",
            hairStrong: "#353b42",
            text: "#e8e2d2",
            soft: "#cbc5b6",
            dim: "#b3ae9f",
            muted: "#949085",
            accent: "#d9a74a",
            accentAlt: "#78c88c",
            accentInk: "#0d0f11",
            danger: "#f07860",
            warn: "#e2b458",
            ok: "#78c88c",
            muteCol: "#f07860",
            soloCol: "#d9a74a",
            kindIn: "#d9a74a",
            kindPlay: "#8eb4cc",
            kindOut: "#78c88c",
            meterLow: "#4da671",
            meterMid: "#78c88c",
            meterHigh: "#e2b458",
            meterClip: "#f07860",
            meterBg: "#0a0c0e",
            capTop: "#f3ede0",
            capMid: "#cfc8b6",
            capBot: "#9c9584",
            radiusSm: 3,
            radiusMd: 5,
            radiusLg: 7,
            meterStyle: "blade",
            dialStyle: "blade",
            faderStyle: "blade"
        },
        "switchpoint_ghost": {
            label: "Switchpoint Ghost",
            bg: "#0e1011",
            bgElev: "#16191b",
            panel: "#121516",
            well: "#090b0c",
            card: "#15181a",
            hair: "#252829",
            hairStrong: "#393d3d",
            text: "#e8e2d2",
            soft: "#c8c3b6",
            dim: "#a6a297",
            muted: "#949085",
            accent: "#d9a74a",
            accentAlt: "#78c88c",
            accentInk: "#0e1011",
            danger: "#f07860",
            warn: "#d9a74a",
            ok: "#78c88c",
            muteCol: "#f07860",
            soloCol: "#d9a74a",
            kindIn: "#d9a74a",
            kindPlay: "#8eb4cc",
            kindOut: "#78c88c",
            meterLow: "#78c88c",
            meterMid: "#d9a74a",
            meterHigh: "#d9a74a",
            meterClip: "#f07860",
            meterBg: "#090b0c",
            capTop: "#f0ebe0",
            capMid: "#d8d2c3",
            capBot: "#c8c0ae",
            radiusSm: 3,
            radiusMd: 5,
            radiusLg: 8,
            meterStyle: "ghost",
            dialStyle: "ghost",
            faderStyle: "ghost"
        },
        "focus_inspector": {
            label: "Focus Inspector",
            bg: "#111316",
            bgElev: "#222730",
            panel: "#181b20",
            well: "#0d0f12",
            card: "#1f242c",
            hair: "#232830",
            hairStrong: "#383f4b",
            text: "#eef1f5",
            soft: "#c4cbd6",
            dim: "#a1aab8",
            muted: "#8b95a8",
            accent: "#f0b866",
            accentAlt: "#7fd4a8",
            accentInk: "#111316",
            danger: "#f07167",
            warn: "#eab452",
            ok: "#58c98a",
            muteCol: "#f07167",
            soloCol: "#f0b866",
            kindIn: "#7fd4a8",
            kindPlay: "#b39dff",
            kindOut: "#f0b866",
            meterLow: "#58c98a",
            meterMid: "#eab452",
            meterHigh: "#f0b866",
            meterClip: "#f0655b",
            meterBg: "#0d0f12",
            capTop: "#434b5a",
            capMid: "#2c323d",
            capBot: "#222730",
            radiusSm: 4,
            radiusMd: 6,
            radiusLg: 8,
            meterStyle: "focus",
            dialStyle: "focus",
            faderStyle: "focus"
        }
    })

    readonly property var current: palettes[themeKey] || palettes["obsidian_vector"]

    readonly property color bg: current.bg
    readonly property color bgElev: current.bgElev
    readonly property color panel: current.panel
    readonly property color well: current.well
    readonly property color card: current.card
    readonly property color hair: current.hair
    readonly property color hairStrong: current.hairStrong
    readonly property color text: current.text
    readonly property color soft: current.soft
    readonly property color dim: current.dim
    readonly property color muted: current.muted
    readonly property color accent: current.accent
    readonly property color accentAlt: current.accentAlt
    readonly property color accentInk: current.accentInk
    readonly property color danger: current.danger
    readonly property color warn: current.warn
    readonly property color ok: current.ok
    readonly property color muteCol: current.muteCol
    readonly property color soloCol: current.soloCol
    readonly property color kindIn: current.kindIn
    readonly property color kindPlay: current.kindPlay
    readonly property color kindOut: current.kindOut
    readonly property color meterLow: current.meterLow
    readonly property color meterMid: current.meterMid
    readonly property color meterHigh: current.meterHigh
    readonly property color meterClip: current.meterClip
    readonly property color meterBg: current.meterBg
    readonly property color capTop: current.capTop
    readonly property color capMid: current.capMid
    readonly property color capBot: current.capBot

    readonly property int radiusSm: dp(current.radiusSm)
    readonly property int radiusMd: dp(current.radiusMd)
    readonly property int radiusLg: dp(current.radiusLg)

    readonly property string fontUi: "Sora"
    readonly property string fontMono: "JetBrains Mono"
    readonly property string fontDisplay: "Michroma"

    readonly property string meterStyle: current.meterStyle
    readonly property string dialStyle: current.dialStyle
    readonly property string faderStyle: current.faderStyle

    function dp(v) {
        if (v === 0)
            return 0
        if (v < 0)
            return Math.min(-1, Math.round(v * scale))
        return Math.max(1, Math.round(v * scale))
    }

    function alphaColor(c, a) {
        var col = Qt.color(c)
        return Qt.rgba(col.r, col.g, col.b, Math.max(0.0, Math.min(1.0, a)))
    }

    // Obsidian Vector category tint lookup for strips.
    function categoryTint(strip) {
        if (!strip)
            return accent
        if (strip.color && strip.color.length > 0)
            return strip.color
        var raw = String(strip.tint || strip.category || "").toLowerCase()
        var name = String(strip.name || strip.label || "").toLowerCase()
        var kind = String(strip.kind || "").toLowerCase()

        if (raw === "mic" || name.indexOf("mic") >= 0)
            return "#e5c279"
        if (raw === "inst" || name.indexOf("inst") >= 0 || name.indexOf("gtr") >= 0 || name.indexOf("guitar") >= 0)
            return "#da805c"
        if (raw === "spdif" || name.indexOf("spdif") >= 0 || name.indexOf("s/pdif") >= 0)
            return "#6aa2e8"
        if (raw === "aes" || name.indexOf("aes") >= 0)
            return "#7898e0"
        if (raw === "adat" || name.indexOf("adat") >= 0 || name.indexOf("ad1") >= 0 || name.indexOf("ad2") >= 0)
            return "#9e84dc"
        if (raw === "line")
            return "#58b8c0"
        if (raw === "out-main" || (kind === "out" && (strip.isMain || name.indexOf("main") >= 0)))
            return "#e5c279"
        if (raw === "out-phones" || (kind === "out" && (strip.isPhones || name.indexOf("ph") >= 0 || name.indexOf("phone") >= 0)))
            return "#60c68c"
        if (raw === "out-analog" || kind === "out")
            return "#7caed2"
        if (raw === "play-phones" || (kind === "play" && (name.indexOf("ph") >= 0 || name.indexOf("phone") >= 0)))
            return "#d89a6c"
        if (raw === "play" || raw === "play-analog" || kind === "play")
            return "#62c498"
        if (kind === "in") {
            if (name.indexOf("line") >= 0 || name.indexOf("an ") >= 0 || name.indexOf("analog") >= 0)
                return "#58b8c0"
            return "#e5c279"
        }
        return accent
    }

    function kindAccent(kind) {
        var k = String(kind || "").toLowerCase()
        if (k === "in" || k === "input")
            return kindIn
        if (k === "play" || k === "playback")
            return kindPlay
        if (k === "out" || k === "output")
            return kindOut
        return accent
    }

    function formatDb(db) {
        if (db === undefined || db === null || isNaN(db) || db <= -80.0 || !isFinite(db))
            return "-inf"
        if (Math.abs(db) < 0.05)
            return "0.0"
        var sign = db > 0 ? "+" : ""
        return sign + db.toFixed(1)
    }

    readonly property var colorPresets: [
        { name: "Gold", hex: "#e5c279" },
        { name: "Coral", hex: "#da805c" },
        { name: "Teal", hex: "#58b8c0" },
        { name: "Blue", hex: "#6aa2e8" },
        { name: "Indigo", hex: "#7898e0" },
        { name: "Violet", hex: "#9e84dc" },
        { name: "Emerald", hex: "#62c498" },
        { name: "Steel", hex: "#7caed2" },
        { name: "Copper", hex: "#d98a5f" },
        { name: "Crimson", hex: "#e55b50" }
    ]
}
