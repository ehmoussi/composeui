import QtQuick
import QtLocation
import QtPositioning

Item {
    id: root
    property var points: []
    // each point's color, in the order of the points, or a single color for all of them
    property var colors: []
    // each point's radius, in pixels, or a single radius for all of them
    property var radii: []
    // the opacity of every point, from 0 to 1
    property real pointOpacity: 1
    // each point's text on hover, in the order of the points; empty: no point has one
    property var texts: []
    // the text of the point under the pointer, shown beside it; "": none
    property string hoveredText: ""
    // where each point was drawn last, in pixels, its radius and its text: what the pointer is
    // over until the next paint, which may come after a new list of texts
    property var spots: ({ texts: [], xs: new Float64Array(0), ys: new Float64Array(0), radii: new Float64Array(0) })

    // Show the text of the point drawn last under `position`, the one on top, as the web does:
    // none if that point has none.
    function hoverAt(position) {
        const spots = root.spots
        for (let i = spots.xs.length - 1; i >= 0; --i) {
            const dx = position.x - spots.xs[i]
            const dy = position.y - spots.ys[i]
            if (dx * dx + dy * dy <= spots.radii[i] * spots.radii[i]) {
                tip.x = Math.min(position.x + 12, Math.max(0, width - tip.width))
                tip.y = Math.min(position.y + 12, Math.max(0, height - tip.height))
                hoveredText = spots.texts[i]
                return
            }
        }
        hoveredText = ""
    }
    property bool tiles: true
    property real latitude: 0
    property real longitude: 0
    property alias zoom: map.zoomLevel
    focus: true
    signal viewportMoved(real latitude, real longitude, real zoom)
    signal pointClicked(real latitude, real longitude)

    function moved() {
        // Copy both numbers before changing the properties that bind map.center.
        const movedLatitude = map.center.latitude
        const movedLongitude = map.center.longitude
        latitude = Math.max(-85.05112878, Math.min(85.05112878, movedLatitude))
        longitude = movedLongitude
        viewportMoved(latitude, longitude, map.zoomLevel)
    }

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal) zoom = Math.min(19, zoom + 1)
        else if (event.key === Qt.Key_Minus) zoom = Math.max(0, zoom - 1)
        else if (event.key === Qt.Key_Left) map.pan(-40, 0)
        else if (event.key === Qt.Key_Right) map.pan(40, 0)
        else if (event.key === Qt.Key_Up) map.pan(0, -40)
        else if (event.key === Qt.Key_Down) map.pan(0, 40)
        else return
        event.accepted = true
        moved()
    }

    Map {
        id: map
        center: QtPositioning.coordinate(root.latitude, root.longitude)
        anchors.fill: parent
        visible: root.tiles
        copyrightsVisible: root.tiles
        color: "#e5e7eb"
        plugin: tilePlugin
        onSupportedMapTypesChanged: {
            // The custom host is the last map type; never select a provider repository URL.
            if (root.tiles && supportedMapTypes.length)
                activeMapType = supportedMapTypes[supportedMapTypes.length - 1]
        }
        onCenterChanged: overlay.requestPaint()
        onZoomLevelChanged: overlay.requestPaint()
        onMapReadyChanged: overlay.requestPaint()
    }
    Plugin {
        id: tilePlugin
        name: root.tiles ? "osm" : "itemsoverlay"
        PluginParameter { name: "osm.useragent"; value: mapUserAgent }
        PluginParameter { name: "osm.mapping.providersrepository.disabled"; value: true }
        PluginParameter {
            name: "osm.mapping.custom.host"
            value: "https://tile.openstreetmap.org/"
        }
        PluginParameter {
            name: "osm.mapping.custom.mapcopyright"
            value: "© OpenStreetMap contributors"
        }
        PluginParameter { name: "osm.mapping.prefetching_style"; value: "NoPrefetching" }
    }
    Item {
        anchors.fill: parent
        DragHandler {
            target: null
            onTranslationChanged: (delta) => {
                map.pan(-delta.x, -delta.y)
                root.moved()
            }
        }
        WheelHandler {
            target: null
            onWheel: (event) => {
                map.zoomLevel = Math.max(0, Math.min(19, map.zoomLevel + event.angleDelta.y / 120))
                root.moved()
            }
        }
        TapHandler {
            onTapped: (eventPoint) => {
                const position = map.toCoordinate(eventPoint.position, false)
                root.pointClicked(position.latitude, position.longitude)
            }
        }
        HoverHandler {
            id: hover
            enabled: root.texts.length > 0
            onPointChanged: root.hoverAt(point.position)
            onHoveredChanged: if (!hovered) root.hoveredText = ""
        }
    }
    Canvas {
        id: overlay
        anchors.fill: parent
        onPaint: {
            const ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            ctx.globalAlpha = root.pointOpacity
            const world = 256 * Math.pow(2, root.zoom)
            function mercator(latitude) {
                const sine = Math.sin(latitude * Math.PI / 180)
                return 0.5 - Math.log((1 + sine) / (1 - sine)) / (4 * Math.PI)
            }
            const centerY = mercator(root.latitude)
            const points = root.points
            const colors = root.colors
            const radii = root.radii
            const oneColor = colors.length === 1
            const oneRadius = radii.length === 1
            // the spots only when a point has a text: else nothing reads them
            const count = root.texts.length > 0 ? points.length : 0
            const spots = { texts: root.texts, xs: new Float64Array(count), ys: new Float64Array(count),
                radii: new Float64Array(count) }
            let fill = ""
            // a fill per point, in their order as on the web: one path of thousands of circles
            // took 5 times longer to draw
            for (let i = 0; i < points.length; ++i) {
                const p = points[i]
                const radius = radii[oneRadius ? 0 : i]
                let dx = (p[1] - root.longitude) / 360
                dx -= Math.round(dx)
                const x = width / 2 + dx * world
                const y = height / 2 + (mercator(p[0]) - centerY) * world
                if (count > 0) {
                    spots.xs[i] = x
                    spots.ys[i] = y
                    spots.radii[i] = radius
                }
                if (x < -radius || x > width + radius || y < -radius || y > height + radius)
                    continue
                const color = colors[oneColor ? 0 : i]
                if (color !== fill) {
                    ctx.fillStyle = color
                    fill = color
                }
                ctx.beginPath()
                ctx.arc(x, y, radius, 0, 2 * Math.PI)
                ctx.fill()
            }
            root.spots = spots
            // the points moved under the pointer, or others came
            if (hover.hovered) root.hoverAt(hover.point.position)
            else root.hoveredText = ""
        }
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
    }
    Rectangle {
        id: tip
        visible: root.hoveredText !== ""
        width: label.implicitWidth + 12
        height: label.implicitHeight + 8
        radius: 4
        color: "#1f2937"
        Text {
            id: label
            objectName: "hoverLabel"
            anchors.centerIn: parent
            // never rich text: a point's text is the app's data
            textFormat: Text.PlainText
            text: root.hoveredText
            color: "#ffffff"
        }
    }
    onPointsChanged: overlay.requestPaint()
    onColorsChanged: overlay.requestPaint()
    onRadiiChanged: overlay.requestPaint()
    onTextsChanged: overlay.requestPaint()
    onPointOpacityChanged: overlay.requestPaint()
}
