import QtQuick
import QtQuick.Controls
import "../style"

Item {
    id: root

    readonly property var _store: (typeof store !== "undefined") ? store : null
    property bool showHeader: true
    readonly property var rows: (_store && _store.matrixRows) ? _store.matrixRows : []
    readonly property var cols: (_store && _store.matrixCols) ? _store.matrixCols : []
    readonly property int selectedSubmix: (_store && _store.selectedSubmix !== undefined) ? _store.selectedSubmix : 0

    readonly property int headerW: ThemeTokens.dp(146)
    readonly property int headerH: ThemeTokens.dp(62)
    readonly property int cellW: Math.min(ThemeTokens.dp(120), Math.max(ThemeTokens.dp(56), Math.floor((width - headerW - ThemeTokens.dp(18)) / Math.max(1, cols.length))))
    readonly property int cellH: ThemeTokens.dp(24)

    property int hoverRow: -1
    property int hoverCol: -1
    property bool dragActive: false
    property bool _suppressClick: false
    property bool dragLastShift: false
    property int dragRow: -1
    property int dragCol: -1
    property real dragStartY: 0
    property real dragStartDb: -120.0
    property real dragLastDb: -120.0

    signal closeRequested()

    function _cellDb(rowObj, colObj) {
        if (!rowObj || !colObj)
            return -120.0
        var pair = colObj.pair !== undefined ? colObj.pair : colObj.index
        if (rowObj.cells) {
            for (var i = 0; i < rowObj.cells.length; i++) {
                if (rowObj.cells[i].pair === pair) {
                    return rowObj.cells[i].off ? -120.0 : Number(rowObj.cells[i].db)
                }
            }
        }
        if (rowObj.gains && rowObj.gains[pair] !== undefined)
            return rowObj.gains[pair]
        return -120.0
    }

    function _setCellDb(rowObj, colObj, dbVal) {
        if (!rowObj || !colObj || !_store)
            return
        var clamped = dbVal <= -80.0 ? -120.0 : Math.max(-80.0, Math.min(6.0, dbVal))
        var pair = colObj.pair !== undefined ? colObj.pair : colObj.index
        if (typeof _store.setMatrixCell === "function" && rowObj.srcCh !== undefined) {
            _store.setMatrixCell(rowObj.srcCh, pair, clamped)
        }
    }

    function _intensityColor(dbVal, isSubmixCol) {
        if (dbVal <= -80.0 || !isFinite(dbVal))
            return isSubmixCol ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.06) : ThemeTokens.well
        var norm = Math.max(0.0, Math.min(1.0, (dbVal + 65.0) / 71.0))
        if (dbVal >= 0.0)
            return ThemeTokens.alphaColor(ThemeTokens.accent, 0.25 + 0.45 * Math.min(1.0, dbVal / 6.0 + 0.4))
        return ThemeTokens.alphaColor(ThemeTokens.ok, 0.14 + 0.46 * norm)
    }

    Rectangle {
        anchors.fill: parent
        color: ThemeTokens.bg
    }

    // Compact top header bar.
    Rectangle {
        id: topBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: root.showHeader ? ThemeTokens.dp(34) : ThemeTokens.dp(28)
        color: ThemeTokens.panel
        border.width: 0

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: ThemeTokens.hair
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: ThemeTokens.dp(12)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(10)

            Text {
                text: "ROUTING MATRIX"
                color: ThemeTokens.text
                font.family: ThemeTokens.fontDisplay
                font.pixelSize: ThemeTokens.dp(10)
                font.letterSpacing: 1.4
                anchors.verticalCenter: parent.verticalCenter
            }

            Rectangle {
                width: 1
                height: ThemeTokens.dp(14)
                color: ThemeTokens.hairStrong
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: rows.length + " Sources  x  " + cols.length + " Outputs"
                color: ThemeTokens.dim
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: ThemeTokens.dp(12)
            anchors.verticalCenter: parent.verticalCenter
            spacing: ThemeTokens.dp(8)

            Row {
                spacing: ThemeTokens.dp(4)
                anchors.verticalCenter: parent.verticalCenter
                Rectangle {
                    width: ThemeTokens.dp(8)
                    height: ThemeTokens.dp(8)
                    radius: 2
                    color: ThemeTokens.alphaColor(ThemeTokens.ok, 0.55)
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: "Active"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    anchors.verticalCenter: parent.verticalCenter
                }
                Item { width: ThemeTokens.dp(6); height: 1 }
                Rectangle {
                    width: ThemeTokens.dp(8)
                    height: ThemeTokens.dp(8)
                    radius: 2
                    color: ThemeTokens.alphaColor(ThemeTokens.accent, 0.55)
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: "0 dB+"
                    color: ThemeTokens.dim
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            Text {
                text: "Click: toggle  |  Drag / Ctrl+Wheel: dB"
                color: ThemeTokens.muted
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(9)
                anchors.verticalCenter: parent.verticalCenter
            }

            ChipButton {
                text: "Close"
                compact: true
                visible: root.showHeader
                onClicked: root.closeRequested()
            }
        }
    }

    // Matrix body with sticky corner, sticky top col headers, sticky left row headers.
    Item {
        anchors.top: topBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        // Top-left sticky corner.
        Rectangle {
            id: corner
            x: 0
            y: 0
            width: root.headerW
            height: root.headerH
            color: ThemeTokens.card
            z: 4

            Rectangle {
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: 1
                color: ThemeTokens.hairStrong
            }
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: ThemeTokens.hairStrong
            }

            Column {
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: ThemeTokens.dp(8)
                spacing: 2
                Text {
                    text: "OUT"
                    color: ThemeTokens.kindOut
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.DemiBold
                }
            }

            Column {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                anchors.margins: ThemeTokens.dp(8)
                spacing: 2
                Text {
                    text: "IN / PLAY"
                    color: ThemeTokens.kindIn
                    font.family: ThemeTokens.fontMono
                    font.pixelSize: ThemeTokens.dp(9)
                    font.weight: Font.DemiBold
                }
            }
        }

        // Sticky top column headers (synced horizontally with gridFlick).
        Item {
            id: colHeaderClip
            x: root.headerW
            y: 0
            width: parent.width - root.headerW
            height: root.headerH
            clip: true
            z: 3

            Row {
                x: -gridFlick.contentX
                height: parent.height

                Repeater {
                    model: root.cols
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        readonly property int colPair: modelData.pair !== undefined ? Number(modelData.pair) : index
                        readonly property bool isSubmix: colPair === root.selectedSubmix
                        readonly property bool isHover: index === root.hoverCol
                        width: root.cellW
                        height: root.headerH
                        color: isSubmix
                               ? ThemeTokens.alphaColor(ThemeTokens.accent, 0.14)
                               : (isHover ? ThemeTokens.bgElev : ThemeTokens.card)

                        Rectangle {
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            height: ThemeTokens.dp(2)
                            color: isSubmix ? ThemeTokens.accent : ThemeTokens.categoryTint(modelData)
                            opacity: isSubmix ? 1.0 : 0.65
                        }
                        Rectangle {
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 1
                            color: ThemeTokens.hair
                        }
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: ThemeTokens.hairStrong
                        }

                        Column {
                            anchors.centerIn: parent
                            spacing: ThemeTokens.dp(2)
                            width: parent.width - ThemeTokens.dp(4)

                            Text {
                                width: parent.width
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                                text: modelData.name || modelData.label || ("Out " + (colPair + 1))
                                color: isSubmix ? ThemeTokens.accent : ThemeTokens.text
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(9)
                                font.weight: isSubmix ? Font.DemiBold : Font.Medium
                            }

                            Text {
                                width: parent.width
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                                text: modelData.sub || modelData.port || ""
                                color: ThemeTokens.muted
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(8)
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onEntered: root.hoverCol = index
                            onClicked: {
                                if (root._store && typeof root._store.selectSubmix === "function")
                                    root._store.selectSubmix(colPair)
                            }
                        }
                    }
                }
            }
        }

        // Sticky left row headers (synced vertically with gridFlick).
        Item {
            id: rowHeaderClip
            x: 0
            y: root.headerH
            width: root.headerW
            height: parent.height - root.headerH
            clip: true
            z: 3

            Column {
                y: -gridFlick.contentY
                width: parent.width

                Repeater {
                    model: root.rows
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        readonly property bool isHover: index === root.hoverRow
                        width: root.headerW
                        height: root.cellH
                        color: isHover ? ThemeTokens.bgElev : ThemeTokens.panel

                        Rectangle {
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: ThemeTokens.dp(3)
                            color: ThemeTokens.categoryTint(modelData)
                        }
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: ThemeTokens.hair
                        }
                        Rectangle {
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 1
                            color: ThemeTokens.hairStrong
                        }

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: ThemeTokens.dp(8)
                            anchors.rightMargin: ThemeTokens.dp(6)
                            spacing: ThemeTokens.dp(5)

                            Text {
                                width: ThemeTokens.dp(24)
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.kind === "play" ? "PB" : "IN"
                                color: modelData.kind === "play" ? ThemeTokens.kindPlay : ThemeTokens.kindIn
                                font.family: ThemeTokens.fontMono
                                font.pixelSize: ThemeTokens.dp(8)
                                font.weight: Font.DemiBold
                            }

                            Text {
                                width: parent.width - ThemeTokens.dp(32)
                                anchors.verticalCenter: parent.verticalCenter
                                elide: Text.ElideRight
                                text: modelData.name || modelData.label || ("Ch " + (index + 1))
                                color: isHover ? ThemeTokens.text : ThemeTokens.soft
                                font.family: ThemeTokens.fontUi
                                font.pixelSize: ThemeTokens.dp(10)
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            onEntered: root.hoverRow = index
                        }
                    }
                }
            }
        }

        // Scrollable 2D crosspoint grid.
        Flickable {
            id: gridFlick
            x: root.headerW
            y: root.headerH
            width: parent.width - root.headerW
            height: parent.height - root.headerH
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            contentWidth: root.cols.length * root.cellW
            contentHeight: root.rows.length * root.cellH

            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

            Column {
                Repeater {
                    model: root.rows
                    delegate: Row {
                        id: rowItem
                        required property var modelData
                        required property int index
                        readonly property var rowObj: modelData
                        readonly property int rIdx: index

                        Repeater {
                            model: root.cols
                            delegate: Rectangle {
                                id: cell
                                required property var modelData
                                required property int index
                                readonly property var colObj: modelData
                                readonly property int cIdx: index
                                readonly property int colPair: (colObj && colObj.pair !== undefined) ? Number(colObj.pair) : cIdx
                                readonly property bool isSubmix: colPair === root.selectedSubmix
                                readonly property bool isCrossHover: (rowItem.rIdx === root.hoverRow || cIdx === root.hoverCol)
                                readonly property real gainDb: root._cellDb(rowItem.rowObj, colObj)
                                readonly property bool active: gainDb > -80.0 && isFinite(gainDb)

                                width: root.cellW
                                height: root.cellH
                                color: root._intensityColor(gainDb, isSubmix)
                                border.width: (rowItem.rIdx === root.hoverRow && cIdx === root.hoverCol) ? 1 : 0
                                border.color: ThemeTokens.accent

                                Rectangle {
                                    anchors.fill: parent
                                    visible: cell.isCrossHover && !(rowItem.rIdx === root.hoverRow && cIdx === root.hoverCol)
                                    color: ThemeTokens.alphaColor(ThemeTokens.text, 0.04)
                                }
                                Rectangle {
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    width: 1
                                    color: ThemeTokens.hair
                                }
                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.bottom: parent.bottom
                                    height: 1
                                    color: ThemeTokens.hair
                                }

                                Text {
                                    anchors.centerIn: parent
                                    visible: cell.active
                                    text: ThemeTokens.formatDb(cell.gainDb)
                                    color: cell.gainDb >= 0.0 ? ThemeTokens.text : ThemeTokens.soft
                                    font.family: ThemeTokens.fontMono
                                    font.pixelSize: ThemeTokens.dp(8)
                                    font.weight: cell.gainDb >= 0.0 ? Font.DemiBold : Font.Normal
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    preventStealing: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: {
                                        root.hoverRow = rowItem.rIdx
                                        root.hoverCol = cell.cIdx
                                    }
                                    onPressed: (mouse) => {
                                        root.dragStartY = mouse.y
                                        root.dragStartDb = cell.active ? cell.gainDb : -24.0
                                        root.dragLastDb = root.dragStartDb
                                        root.dragLastShift = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                        root.dragActive = false
                                        root._suppressClick = false
                                        root.dragRow = rowItem.rIdx
                                        root.dragCol = cell.cIdx
                                    }
                                    onPositionChanged: (mouse) => {
                                        if (!pressed)
                                            return
                                        var fine = Boolean(mouse.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
                                        var dy = root.dragStartY - mouse.y
                                        if (!root.dragActive && Math.abs(dy) < 4)
                                            return
                                        if (!root.dragActive) {
                                            root.dragActive = true
                                            root._suppressClick = true
                                            root.dragStartY = mouse.y
                                            root.dragLastShift = fine
                                            return
                                        }
                                        if (fine !== root.dragLastShift) {
                                            root.dragLastShift = fine
                                            root.dragStartY = mouse.y
                                            root.dragStartDb = root.dragLastDb
                                            return
                                        }
                                        var sens = fine ? 0.08 : 0.35
                                        var next = root.dragStartDb + (root.dragStartY - mouse.y) * sens
                                        var clamped = next <= -80.0 ? -120.0 : Math.max(-80.0, Math.min(6.0, next))
                                        root.dragLastDb = clamped
                                        root._setCellDb(rowItem.rowObj, cell.colObj, clamped)
                                    }
                                    onReleased: {
                                        root.dragActive = false
                                    }
                                    onCanceled: {
                                        root.dragActive = false
                                        root._suppressClick = false
                                    }
                                    onClicked: {
                                        if (root._suppressClick) {
                                            root._suppressClick = false
                                            return
                                        }
                                        root._setCellDb(rowItem.rowObj, cell.colObj, cell.active ? -120.0 : 0.0)
                                    }
                                    onDoubleClicked: {
                                        root._suppressClick = false
                                        root.dragActive = false
                                        root._setCellDb(rowItem.rowObj, cell.colObj, 0.0)
                                    }
                                    onWheel: (wheel) => {
                                        if (wheel.angleDelta.y === 0)
                                            return
                                        if (!(wheel.modifiers & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier))) {
                                            wheel.accepted = false
                                            return
                                        }
                                        var fine = Boolean(wheel.modifiers & Qt.ShiftModifier)
                                        var step = fine ? 0.5 : 1.5
                                        var dir = wheel.angleDelta.y > 0 ? 1 : -1
                                        if (!cell.active) {
                                            if (dir < 0) {
                                                wheel.accepted = true
                                                return
                                            }
                                            root._setCellDb(rowItem.rowObj, cell.colObj, -65.0)
                                            wheel.accepted = true
                                            return
                                        }
                                        var next = cell.gainDb + dir * step
                                        if (next < -80.0)
                                            next = -120.0
                                        root._setCellDb(rowItem.rowObj, cell.colObj, next)
                                        wheel.accepted = true
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: root.rows.length === 0 || root.cols.length === 0
                text: "No routing matrix data available."
                color: ThemeTokens.muted
                font.family: ThemeTokens.fontMono
                font.pixelSize: ThemeTokens.dp(11)
            }
        }
    }
}
