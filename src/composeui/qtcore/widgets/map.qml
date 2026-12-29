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
    // the indexes of the points selected, drawn opaque, in a ring, over the others
    property var selected: []
    // the opacity of every point, from 0 to 1
    property real pointOpacity: 1
    // each point's text on hover, in the order of the points; empty: no point has one
    property var texts: []
    // each area's text on hover; empty: none has one, and the pointer looks for no area
    property var areaTexts: []
    // where the areas are painted, under the points
    property alias areasPlace: areasPlace
    // where the countries are painted, under the tiles
    property alias countriesPlace: countriesPlace
    // the text of the point, or of the area, under the pointer, shown beside it; "": none
    property string hoveredText: ""
    // where each point was drawn last, in pixels, its radius and its text: what the pointer is
    // over until the next paint, which may come after a new list of texts
    property var spots: ({ texts: [], selected: [], xs: new Float64Array(0), ys: new Float64Array(0), radii: new Float64Array(0) })

    function mercator(latitude) {
        const sine = Math.sin(latitude * Math.PI / 180)
        return 0.5 - Math.log((1 + sine) / (1 - sine)) / (4 * Math.PI)
    }

    // The points' places on the map as it is now, in pixels: `xs`, `ys` and `radii`.
    function places() {
        const points = root.points
        const count = points.length
        const radii = root.radii
        const oneRadius = radii.length === 1
        const found = { xs: new Float64Array(count), ys: new Float64Array(count),
            radii: new Float64Array(count) }
        const world = 256 * Math.pow(2, root.zoom)
        const centerY = mercator(root.latitude)
        for (let i = 0; i < count; ++i) {
            const p = points[i]
            let dx = (p[1] - root.longitude) / 360
            dx -= Math.round(dx)
            found.xs[i] = width / 2 + dx * world
            found.ys[i] = height / 2 + (mercator(p[0]) - centerY) * world
            found.radii[i] = radii[oneRadius ? 0 : i]
        }
        return found
    }

    // The index of the point of `places` under `position`, the one on top: a selected one, else
    // the one drawn last. Else the nearest within `reach` pixels of its edge, or -1. As the web's.
    function pointAt(position, places, selected, reach) {
        const count = places.xs.length
        let nearest = -1
        let least = reach
        for (let i = selected.length + count - 1; i >= 0; --i) {
            const index = i < count ? i : selected[i - count]
            const dx = position.x - places.xs[index]
            const dy = position.y - places.ys[index]
            const distance = Math.sqrt(dx * dx + dy * dy) - places.radii[index]
            if (distance <= 0) return index
            if (distance < least) {
                nearest = index
                least = distance
            }
        }
        return nearest
    }

    // Show the text of the point under `position`, none if that point has none. Without a point,
    // the text of the area.
    function hoverAt(position) {
        const index = pointAt(position, root.spots, root.spots.selected, 0)
        if (index < 0) {
            const place = map.toCoordinate(position, false)
            hoveredText = areaTexts.length === 0 ? ""
                : areaTexts[areaFinder.areaAt(place.latitude, place.longitude)] || ""
        } else {
            hoveredText = root.spots.texts[index]
        }
        tip.x = Math.min(position.x + 12, Math.max(0, width - tip.width))
        tip.y = Math.min(position.y + 12, Math.max(0, height - tip.height))
    }
    // the address of the tiles, where %z, %x and %y stand for a tile; "": the map has none
    property string tilesAddress: ""
    // where the tiles are kept on the disk
    property string tilesFolder: ""
    // whose tiles they are
    property string attribution: ""
    property real latitude: 0
    property real longitude: 0
    property alias zoom: map.zoomLevel
    focus: true
    signal viewportMoved(real latitude, real longitude, real zoom)
    // a click, and the index of the point under it, -1 for none
    signal clicked(real latitude, real longitude, int index)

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

    Item {
        id: countriesPlace
        anchors.fill: parent
    }
    Map {
        id: map
        center: QtPositioning.coordinate(root.latitude, root.longitude)
        anchors.fill: parent
        visible: root.tilesAddress !== ""
        // Qt's own reads the text as HTML, after a "Map ©"
        copyrightsVisible: false
        // the countries show where a tile is missing
        color: "transparent"
        plugin: tilePlugin
        onSupportedMapTypesChanged: {
            // The custom host is the last map type; never select a provider repository URL.
            if (root.tilesAddress !== "" && supportedMapTypes.length)
                activeMapType = supportedMapTypes[supportedMapTypes.length - 1]
        }
        onCenterChanged: overlay.requestPaint()
        onZoomLevelChanged: overlay.requestPaint()
        onMapReadyChanged: overlay.requestPaint()
    }
    Plugin {
        id: tilePlugin
        name: root.tilesAddress !== "" ? "osm" : "itemsoverlay"
        PluginParameter { name: "osm.useragent"; value: mapUserAgent }
        PluginParameter { name: "osm.mapping.providersrepository.disabled"; value: true }
        PluginParameter { name: "osm.mapping.custom.host"; value: root.tilesAddress }
        // its name for a tile doesn't tell the server: one folder would mix the tiles of several
        PluginParameter { name: "osm.mapping.cache.directory"; value: root.tilesFolder }
        PluginParameter { name: "osm.mapping.prefetching_style"; value: "NoPrefetching" }
    }
    Item {
        id: areasPlace
        anchors.fill: parent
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
                // from the points as they are, not as last painted: other points may have come
                const index = root.pointAt(eventPoint.position, root.places(), root.selected, 5)
                root.clicked(position.latitude, position.longitude, index)
            }
        }
        HoverHandler {
            id: hover
            enabled: root.texts.length > 0 || root.areaTexts.length > 0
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
            const places = root.places()
            const colors = root.colors
            const oneColor = colors.length === 1
            const xs = places.xs
            const ys = places.ys
            const radii = places.radii
            const right = width
            const bottom = height
            const turn = 2 * Math.PI
            let fill = ""
            function isShown(x, y, radius) {
                return x >= -radius && x <= right + radius && y >= -radius && y <= bottom + radius
            }
            // a fill per point, in their order as on the web: one path of thousands of circles
            // took 5 times longer to draw
            for (let i = 0; i < xs.length; ++i) {
                const x = xs[i]
                const y = ys[i]
                const radius = radii[i]
                if (!isShown(x, y, radius)) continue
                const color = colors[oneColor ? 0 : i]
                if (color !== fill) {
                    ctx.fillStyle = color
                    fill = color
                }
                ctx.beginPath()
                ctx.arc(x, y, radius, 0, turn)
                ctx.fill()
            }
            // the selected points over the others: a dark ring, a white one, then the point
            ctx.globalAlpha = 1
            const selected = root.selected
            for (const [margin, ring] of [[4, "#111827"], [2, "#ffffff"], [0, ""]]) {
                for (const i of selected) {
                    if (!isShown(xs[i], ys[i], radii[i] + margin)) continue
                    ctx.fillStyle = ring || colors[oneColor ? 0 : i]
                    ctx.beginPath()
                    ctx.arc(xs[i], ys[i], radii[i] + margin, 0, turn)
                    ctx.fill()
                }
            }
            // the spots only when a point has a text: else nothing reads them
            const hasTexts = root.texts.length > 0
            root.spots = { texts: root.texts, selected: hasTexts ? selected : [],
                xs: hasTexts ? places.xs : [], ys: hasTexts ? places.ys : [], radii: places.radii }
            // the points moved under the pointer, or others came
            if (hover.hovered) root.hoverAt(hover.point.position)
            else root.hoveredText = ""
        }
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
    }
    Rectangle {
        visible: root.attribution !== ""
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        width: owner.implicitWidth + 8
        height: owner.implicitHeight + 4
        color: "#ccffffff"
        Text {
            id: owner
            objectName: "attributionLabel"
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: root.attribution
            color: "#1f2937"
        }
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
    onSelectedChanged: overlay.requestPaint()
    onAreaTextsChanged: overlay.requestPaint()
    onPointOpacityChanged: overlay.requestPaint()
}
