import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import ".."
import "../components"
import "../logic.js" as Logic
import "../benchmark.js" as Benchmark

ColumnLayout {
    id: page
    property var backend
    property string kind: "all"
    property string selectedRepo: ""
    property string selectedVariant: ""
    property bool searched: false
    property string benchmarkId: ""
    readonly property var picks: searched ? Benchmark.featured(benchmarks, query.text.trim(), kind) : []
    readonly property var picked: picks.find(row => row.id === benchmarkId) || null
    readonly property bool empty: !visibleResults.length && !picks.length && !selectedRepo

    function openBenchmark(suffix) {
        const url = "https://benchmark.raytone.com/" + suffix
        if (!Qt.openUrlExternally(url))
            backend.lastError = I18n.tr("Could not open the browser. Visit %1 manually.", url)
    }

    function showBenchmark(key) {
        selectedRepo = ""
        selectedVariant = ""
        benchmarkId = key
    }
    readonly property real total: page.backend.stats ? page.backend.stats.memory.total : 0
    readonly property var visibleResults: !searched || !query.text.trim() ? [] : page.backend.searchResults.filter(function (r) {
        if (page.kind === "llm") return /text-generation|image-text-to-text/.test(r.pipeline) || r.gguf
        return true
    })
    spacing: 16

    function blurSearch() {
        query.deselect()
        query.focus = false
    }
    property var benchmarks: null
    property double nextCheck: 0
    function loadBenchmarks() {
        if (!visible || benchmarkFeed.running || Date.now() < nextCheck) return
        nextCheck = Date.now() + 3600000
        benchmarkFeed.running = true
    }
    Component.onCompleted: loadBenchmarks()
    onVisibleChanged: visible ? loadBenchmarks() : blurSearch()
    Process {
        id: benchmarkFeed
        command: ["python3", "-I", decodeURIComponent(Qt.resolvedUrl("../benchmark.py").toString().replace(/^file:\/\//, ""))]
        stdout: SplitParser {
            onRead: line => {
                const feed = JSON.parse(line)
                if (Array.isArray(feed.rows)) page.benchmarks = feed
            }
        }
    }
    PointHandler {
        onActiveChanged: if (active && query.activeFocus && !query.contains(query.mapFromItem(page, point.position))) page.blurSearch()
    }
    function submit() {
        blurSearch()
        if (query.text.trim() === "") return
        page.searched = true
        page.benchmarkId = ""
        Qt.callLater(results.positionViewAtBeginning)
        page.selectedRepo = ""
        page.selectedVariant = ""
        page.backend.search(query.text.trim(), page.kind === "video" ? "video" : "")
    }

    PageHeader { title: I18n.tr("Discover"); subtitle: I18n.tr("Find a model on Hugging Face and download the variant that fits this machine.") }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        TextField {
            id: query
            objectName: "modelSearch"
            Keys.onEscapePressed: page.blurSearch()
            onTextEdited: {
                page.searched = false
                page.selectedRepo = ""
                page.selectedVariant = ""
            }
            Layout.fillWidth: true
            implicitHeight: 40
            placeholderText: width < 520 ? I18n.tr("Search Hugging Face") : I18n.tr("Search Hugging Face, e.g. Qwen3.8, Nemotron, Wan")
            placeholderTextColor: Theme.muted
            color: Theme.text
            font.family: Theme.font
            font.pixelSize: Theme.sizeBody
            leftPadding: 36
            rightPadding: searchAction.width + 46
            selectionColor: Theme.accent
            selectedTextColor: Theme.accentText
            background: Rectangle {
                radius: Theme.radiusCallout
                color: Theme.glassRaised
                border.color: query.activeFocus ? Theme.muted : query.hovered ? Theme.hoverBorder : Theme.border
                Behavior on border.color { ColorAnimation { duration: 140 } }
                Image { x: 11; width: 17; height: 17; anchors.verticalCenter: parent.verticalCenter; source: Theme.icon("discover") }
            }
            onAccepted: if (searchAction.enabled) page.submit()
            Accessible.name: I18n.tr("Search Hugging Face")
            RButton {
                objectName: "clearSearch"
                anchors.right: searchAction.left
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                dense: true
                variant: "plain"
                width: height
                leftPadding: 0
                text: "×"
                font.pixelSize: 17
                Accessible.name: I18n.tr("Clear search")
                enabled: query.length > 0
                opacity: enabled ? 1 : 0
                visible: opacity > 0
                scale: enabled ? (down ? 0.94 : 1) : 0.8
                onClicked: {
                    query.clear()
                    page.selectedRepo = ""
                    page.selectedVariant = ""
                    page.searched = false
                    query.forceActiveFocus(Qt.MouseFocusReason)
                }
            }
            RButton {
                id: searchAction
                anchors.right: parent.right
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                dense: true
                text: I18n.tr("Search")
                variant: "primary"
                enabled: query.text.trim().length > 0 && !page.backend.searching
                onClicked: page.submit()
            }
        }
        SegmentedControl {
            implicitHeight: query.implicitHeight
            readonly property var kinds: ["all", "llm", "video"]
            labels: [I18n.tr("All"), I18n.tr("LLM"), I18n.tr("Video")]
            currentIndex: kinds.indexOf(page.kind)
            onSelected: index => {
                page.kind = kinds[index]
                if (query.text.trim()) page.submit()
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.maximumHeight: page.empty
            ? Math.min(320, Math.max(240, Math.round(page.height * 0.4))) : Infinity
        spacing: 16

        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radiusCard
            ColumnLayout {
                id: searchGuide
                anchors.centerIn: parent
                width: Math.min(parent.width - 32, 720)
                visible: page.empty
                spacing: parent.height >= 270 ? 32 : 24
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 14
                    BrandMark { visible: !page.backend.searching; brand: "huggingface" }
                    WaitingDots { visible: page.backend.searching }
                    Text {
                        text: page.backend.searching ? I18n.tr("Searching…") : (page.searched && query.text ? I18n.tr("No models match these filters.") : I18n.tr("Search Hugging Face for a model."))
                        color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeFeatured; font.weight: Font.DemiBold
                        Layout.maximumWidth: searchGuide.width - 60
                        wrapMode: Text.Wrap
                    }
                }
                RowLayout {
                    visible: !page.backend.searching
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 16
                    Repeater {
                        id: suggestions
                        model: page.kind === "video" ? ["MiniMax H3", "Wan"] : ["Qwen3.8", "Nemotron", "MiniCPM"]
                        RButton {
                            required property string modelData
                            text: modelData
                            id: suggestion
                            implicitHeight: 54
                            implicitWidth: Math.min(180, Math.floor((searchGuide.width - 16 * (suggestions.count - 1)) / Math.max(1, suggestions.count)))
                            font.pixelSize: Theme.sizeBody
                            contentItem: Item {
                                Row {
                                    anchors.centerIn: parent
                                    spacing: 10
                                    ModelLogo { modelName: suggestion.modelData; extent: 23; anchors.verticalCenter: parent.verticalCenter }
                                    Text { text: suggestion.text; font: suggestion.font; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
                                }
                            }
                            onClicked: { query.text = modelData; page.submit() }
                        }
                    }
                }
            }
            ListView {
                id: results
                visible: count > 0 || page.picks.length > 0
                anchors.fill: parent
                anchors.margins: 8
                spacing: 4
                clip: true
                model: page.visibleResults
                header: Column {
                    width: results.width
                    visible: page.picks.length > 0
                    height: visible ? implicitHeight : 0
                    BenchmarkResults {
                        width: parent.width
                        rows: page.picks
                        selectedId: page.benchmarkId
                        onPicked: key => page.showBenchmark(key)
                        onViewAll: page.openBenchmark("?q=" + encodeURIComponent(query.text.trim())
                            + (page.kind === "all" ? "" : "&task=" + page.kind))
                    }
                    Text {
                        width: parent.width
                        height: visible ? 48 : 0
                        visible: !results.count
                        text: page.backend.searching ? I18n.tr("Searching…") : I18n.tr("No models match these filters.")
                        font.family: Theme.font; font.pixelSize: Theme.sizeBody; color: Theme.muted
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                    }
                }
                onCountChanged: if (count) Qt.callLater(positionViewAtBeginning)
                ScrollBar.vertical: RScrollBar {}
                HoverHighlight {
                    id: resultHighlight
                    parent: results.contentItem
                    container: results.contentItem
                    width: results.width
                    height: 74
                    z: -1
                }
                delegate: Rectangle {
                    id: r
                    required property var modelData
                    readonly property bool current: page.selectedRepo === modelData.id
                    readonly property var report: Benchmark.match(page.benchmarks, modelData.id, "")
                    readonly property bool hovered: repoHover.hovered
                    onHoveredChanged: resultHighlight.track(r)
                    width: results.width
                    implicitHeight: resultHighlight.height
                    radius: Theme.radiusOption
                    color: current ? (Theme.dark ? "#21ffffff" : "#11000000") : "transparent"
                    HoverHandler { id: repoHover }
                    Behavior on color { ColorAnimation { duration: 145; easing.type: Easing.OutCubic } }
                    ModelLogo {
                        id: resultLogo
                        modelName: r.modelData.id
                        x: 12
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Pill {
                        id: accessStatus
                        height: 2 * Math.ceil(implicitHeight / 2)
                        anchors.right: parent.right
                        anchors.rightMargin: 16
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(implicitWidth, parent.width * 0.4)
                        text: r.modelData.gated ? I18n.tr("Gated · access required") : I18n.tr("Ungated")
                        kind: r.modelData.gated ? "pending" : "neutral"
                    }
                    ColumnLayout {
                        id: repoColumn
                        anchors.left: parent.left
                        anchors.right: accessStatus.left
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: resultLogo.visible ? 48 : 12
                        anchors.rightMargin: 16
                        spacing: 5
                        Text {
                            id: repoName
                            text: r.modelData.id
                            color: Theme.text
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeNav
                            font.weight: Font.DemiBold
                            elide: Text.ElideMiddle
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignLeft
                            RTip { visible: repoHover.hovered && repoName.truncated; text: repoName.text }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Text { text: "↓ " + Number(r.modelData.downloads).toLocaleString(I18n.locale, "f", 0); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
                            Text {
                                text: r.modelData.gguf ? "GGUF" : (r.modelData.library || I18n.tr("Library not specified"))
                                visible: !r.report || repoColumn.width >= (r.modelData.gguf ? 205 : 260)
                                Layout.maximumWidth: 110
                                color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: !r.report ? "" : repoColumn.width < 350 ? I18n.tr("Benchmark")
                                    : I18n.tr("Benchmark") + " · " + (r.report.matched ? r.report.row.metric : r.report.hardware)
                                color: Theme.availableText
                                font.family: Theme.font; font.pixelSize: Theme.sizeCaption; font.weight: Font.Medium
                                textFormat: Text.PlainText; elide: Text.ElideRight
                            }
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { page.benchmarkId = ""; page.selectedRepo = r.modelData.id; page.selectedVariant = ""; page.backend.openRepo(r.modelData.id) }
                    }
                }
            }
        }

        GlassPanel {
            id: detailPane
            visible: page.selectedRepo !== "" || !!page.picked
            Layout.preferredWidth: Math.min(410, page.width * 0.48)
            onVisibleChanged: if (visible) revealDetails.restart()
            NumberAnimation { id: revealDetails; target: detailPane; property: "opacity"; from: 0; to: 1; duration: 180 }
            Layout.fillHeight: true
            radius: Theme.radiusCard
            readonly property var detail: page.selectedRepo ? page.backend.repoDetail : null
            readonly property var variants: detail ? detail.variants : []
            readonly property string recommended: Logic.recommended(variants, page.total)
            readonly property var report: page.picked ? { row: page.picked, matched: true }
                : Benchmark.match(page.benchmarks, page.selectedRepo, page.selectedVariant)
            onReportChanged: metrics.contentY = 0
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 10
                Text { visible: !page.picked; text: I18n.tr("REPOSITORY DETAILS"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4; font.weight: Font.Bold }
                Text {
                    text: page.picked?.name || page.selectedRepo
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.family: Theme.font; font.pixelSize: Theme.sizeCard; font.weight: Font.Bold
                    wrapMode: Text.WrapAnywhere; Layout.fillWidth: true
                }
                Text {
                    visible: detailPane.detail !== null
                    text: detailPane.detail ? I18n.tr("%1 · %2", Logic.shortRev(detailPane.detail.revision),
                                                      I18n.plural(detailPane.variants.length, "%1 variant", "%1 variants")) : ""
                    color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeCaption
                }
                Text { visible: !!page.selectedRepo && page.backend.loadingRepo; text: I18n.tr("Resolving files…"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody }
                ListView {
                    id: variantList
                    visible: !!page.selectedRepo
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 2
                    model: detailPane.variants
                    ScrollBar.vertical: RScrollBar {}
                    delegate: Rectangle {
                        id: v
                        required property var modelData
                        readonly property string fitState: Logic.fit(modelData.size, page.total)
                        readonly property bool chosen: page.selectedVariant === modelData.name
                        width: variantList.width
                        implicitHeight: 38
                        radius: Theme.radiusOption
                        color: chosen ? Theme.selected : variantHover.hovered ? Theme.raised : "transparent"
                        HoverHandler { id: variantHover }
                        Behavior on color { ColorAnimation { duration: 120 } }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 8
                            Rectangle { width: 14; height: 14; radius: 7; color: "transparent"; border.color: v.chosen ? Theme.accent : Theme.dark ? Theme.muted : Theme.border; border.width: 2
                                Rectangle { anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: Theme.accent; visible: v.chosen } }
                            Text { text: v.modelData.name; color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeControl; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight; horizontalAlignment: Text.AlignLeft }
                            Pill { visible: v.modelData.name === detailPane.recommended; text: I18n.tr("Recommended"); kind: "ready" }
                            Pill { text: I18n.tr(v.fitState); kind: v.fitState === "fits" ? "neutral" : v.fitState === "tight" ? "pending" : "error"; visible: v.fitState !== "fits" }
                            Text { text: Logic.gib(v.modelData.size); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl }
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: v.chosen ? Qt.ArrowCursor : Qt.PointingHandCursor
                            onClicked: page.selectedVariant = v.modelData.name
                        }
                    }
                }
                Rectangle {
                    visible: !!detailPane.report && !page.picked
                    Layout.fillWidth: true; implicitHeight: 1; color: Theme.border
                }
                Flickable {
                    id: metrics
                    visible: !!detailPane.report
                    Layout.fillWidth: true
                    Layout.fillHeight: !!page.picked
                    Layout.preferredHeight: Math.min(contentHeight, Math.max(90, detailPane.height - 260))
                    contentWidth: width
                    contentHeight: benchmarkDetail.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: RScrollBar {}
                    BenchmarkDetails {
                        id: benchmarkDetail
                        width: metrics.width - (metrics.contentHeight > metrics.height ? 12 : 0)
                        row: detailPane.report?.row || ({})
                        reference: !detailPane.report?.matched
                        onOpenReport: page.openBenchmark("#r-" + encodeURIComponent(row.id))
                    }
                }
                RButton {
                    visible: !!page.selectedRepo
                    Layout.fillWidth: true
                    variant: "primary"
                    readonly property var chosen: (detailPane.variants || []).filter(function (x) { return x.name === page.selectedVariant })[0]
                    text: chosen ? I18n.tr("Download · %1", Logic.gib(chosen.size)) : I18n.tr("Choose a variant")
                    enabled: !!chosen && page.backend.busy === ""
                    onClicked: page.backend.act("download:" + page.selectedRepo,
                                                ["download", page.selectedRepo + "@" + detailPane.detail.revision, "--variant", page.selectedVariant, "--json"],
                                                "Downloading %1", page.selectedVariant)
                }
            }
        }
    }

    Card {
        id: tray
        property bool collapsed: false
        Layout.fillWidth: true
        visible: page.backend.downloads.length > 0
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Text { text: I18n.tr("Download queue"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold }
            Pill { text: I18n.tr("%1 active", page.backend.downloads.filter(entry => entry.state === "running").length) }
            Item { Layout.fillWidth: true }
            RButton {
                dense: true
                variant: "plain"
                text: tray.collapsed ? I18n.tr("Expand") : I18n.tr("Collapse")
                onClicked: tray.collapsed = !tray.collapsed
            }
        }
        ListView {
            Layout.fillWidth: true
            implicitHeight: tray.collapsed ? 0 : Math.min(count * 84, Math.max(84, Math.floor(page.height / 300) * 84))
            visible: implicitHeight > 0
            Behavior on implicitHeight { NumberAnimation { duration: Theme.morphDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeSpring } }
            clip: true
            model: page.backend.downloads
            ScrollBar.vertical: RScrollBar {}
            delegate: Rectangle {
                id: task
                required property var modelData
                readonly property real progress: modelData.state === "done" ? 1 : Math.max(0, Math.min(1, Number(modelData.progress) || 0))
                width: ListView.view.width - 10
                height: 84
                color: "transparent"

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 4
                    spacing: 14
                    ModelLogo { modelName: task.modelData.repo; extent: 28 }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 5
                        spacing: 6
                        Text { text: task.modelData.repo; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold; elide: Text.ElideMiddle; Layout.fillWidth: true }
                        Text { text: Logic.gib(task.modelData.done) + " / " + Logic.gib(task.modelData.expected); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
                    }
                    ProgressLine { Layout.fillWidth: true; Layout.preferredWidth: 4; Layout.maximumWidth: 440; value: task.progress }
                    Text { text: Math.floor(task.progress * 100) + "%"; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeControl; font.weight: Font.DemiBold; Layout.minimumWidth: 42 }
                    Pill {
                        text: task.modelData.state === "running" ? I18n.tr("Downloading…") : I18n.tr(task.modelData.state)
                        kind: task.modelData.state === "failed" ? "error" : task.modelData.state === "done" ? "active" : "pending"
                    }
                }
            }
        }
    }
    Item { Layout.fillHeight: true; visible: page.empty }
}
