import QtQuick 2.3
import Sailfish.Silica 1.0

Item {
    id: view
    property bool outdoor: false
    property var hiddenPois: []
    signal cachePinSelected(var entry)
    signal poiSelected(var poi)
    property bool show3dBuildings: false
    property real centerX: 1123876022.809
    property real centerY: 737407896.388
    property real targetZoom: zoomForScale(centerY, Theme.itemSizeLarge, 50.01)
    property bool instantZoom: false
    property real zoom: targetZoom
    property bool automaticZoom: false
    Behavior on zoom {
        enabled: !view.instantZoom
        NumberAnimation { duration: view.automaticZoom ? 1200 : 280; easing.type: Easing.InOutQuad }
    }
    property real renderZoom: targetZoom
    onTargetZoomChanged: {
        if (!automaticZoom) renderZoom = targetZoom
        else if (Math.abs(targetZoom - renderZoom) > 0.35) renderZoom = Math.round(targetZoom * 2) / 2
    }
    onAutomaticZoomChanged: {
        renderZoom = automaticZoom ? Math.round(targetZoom * 2) / 2 : targetZoom
        viewportUpdated()
    }
    property var features: []
    property var frame: null
    property bool useRenderedTiles: false
    property int tilePaintCount: 0
    property bool measureRender: false
    signal frameMeasured(var sourceFrame, var timing)

    function reportRender(canvas, reused) {
        if (!measureRender) return
        var now = Date.now()
        frameMeasured(canvas.drawSourceFrame, {
            mode: canvas.drawTilted ? "3D" : "2D",
            paint_ms: reused ? 0 : now - canvas.paintStarted,
            tiles_ms: reused || !canvas.drawTiles.length ? 0 : canvas.tilesReadyAt - canvas.paintStarted,
            projection_ms: reused ? -1 : canvas.projectionMs,
            terrain_ms: reused ? -1 : canvas.terrainMs,
            geometry_ms: reused ? -1 : canvas.geometryMs,
            labels_ms: reused ? -1 : canvas.labelsMs,
            canvas_wait_ms: reused || !canvas.commandsReadyAt ? -1 : canvas.labelsReadyAt - canvas.commandsReadyAt,
            zoom: Math.round(canvas.drawFrame.zoom),
            frame_width: Math.round(canvas.width),
            frame_height: Math.round(canvas.height),
            tiles: canvas.drawTiles.length, reused: reused
        })
    }

    property var terrainSamples: []
    property int terrainSampleCount: 0

    function cachedTerrainSamples(frame, features) {
        for (var i = 0; i < terrainSamples.length; i++) {
            var entry = terrainSamples[i]
            if (entry.frame === frame && entry.features === features) {
                terrainSamples.splice(i, 1)
                terrainSamples.push(entry)
                return entry.paths
            }
        }
        return null
    }

    function storeTerrainSamples(frame, features, paths, count) {
        if (count > 120000) return
        while (terrainSamples.length >= 2 || terrainSampleCount + count > 120000)
            terrainSampleCount -= terrainSamples.shift().count
        terrainSamples.push({frame:frame, features:features, paths:paths, count:count})
        terrainSampleCount += count
    }

    function sampleGeometry(canvas, points, subdivide) {
        var grid = canvas.drawFrame.reliefGrid
        var width = canvas.width, height = canvas.height
        var samples = []
        for (var i = 0; i < points.length; i += 2) {
            var x = points[i], y = points[i + 1]
            if (i > 0 && subdivide) {
                var ax = points[i - 2], ay = points[i - 1]
                var span = Math.max(Math.abs(x - ax) * width, Math.abs(y - ay) * height)
                var steps = Math.min(20, Math.ceil(span / 30))
                for (var j = 1; j < steps; j++) {
                    var sx = ax + (x - ax) * j / steps, sy = ay + (y - ay) * j / steps
                    samples.push(sx, sy, sampleHeight(grid, sx, sy))
                }
            }
            samples.push(x, y, sampleHeight(grid, x, y))
        }
        return samples
    }

    function projectSamples(canvas, samples) {
        var geometry = new Array(samples.length / 3 * 2)
        var sx = canvas.liftX / canvas.width, sy = canvas.liftY / canvas.height
        var limit = canvas.liftLimit, scale = canvas.liftScale
        for (var i = 0, j = 0; i < samples.length; i += 3, j += 2) {
            var lift = Math.max(-limit, Math.min(limit, samples[i + 2] * scale))
            geometry[j] = samples[i] + lift * sx
            geometry[j + 1] = samples[i + 1] - lift * sy
        }
        return geometry
    }


    function planTiles(frame, features) {
        if (!useRenderedTiles || tilted || frame.zoom < 16 || (frame.terrain && frame.terrain.cell))
            return []
        var units = 2147483648 / (256 * Math.pow(2, frame.zoom))
        var size = 256
        var left = frame.x / units - frame.width / 2
        var top = frame.y / units - frame.height / 2
        var right = left + frame.width
        var bottom = top + frame.height
        var firstX = Math.floor(left / size), lastX = Math.ceil(right / size) - 1
        var firstY = Math.floor(top / size), lastY = Math.ceil(bottom / size) - 1
        if ((lastX - firstX + 1) * (lastY - firstY + 1) > 40)
            return []
        var density = Math.max(1, Math.min(2.2, view.width / 450))
        var margin = 18 * density
        var planned = []
        var missing = Object.create(null)
        var prefix = [frame.sourceTag, frame.zoom, frame.details, density, outdoor].join("/")
        var protectedTiles = Object.create(null)
        var current = visibleCanvas ? visibleCanvas.drawTiles : []
        for (var index = 0; index < current.length; index++)
            protectedTiles[current[index].slot] = true
        var cached = Object.create(null)
        for (var n = 0; n < rasterTiles.count; n++) {
            var existing = rasterTiles.itemAt(n)
            if (existing.tileReady && existing.tileKey)
                cached[existing.tileKey] = existing
        }
        var pending = []
        var now = Date.now()
        for (var row = firstY; row <= lastY; row++) {
            for (var column = firstX; column <= lastX; column++) {
                var x = column * size, y = row * size
                var complete = x - margin >= left && y - margin >= top
                        && x + size + margin <= right && y + size + margin <= bottom
                var key = complete ? prefix + "/" + column + "/" + row : ""
                var tile = cached[key]
                if (tile) {
                    protectedTiles[tile.slot] = true
                    tile.lastUsed = now
                    planned.push(tile)
                } else {
                    pending.push({column:column, row:row, key:key, x:x, y:y})
                }
            }
        }
        var free = []
        for (var slot = 0; slot < rasterTiles.count; slot++) {
            if (!protectedTiles[slot])
                free.push(rasterTiles.itemAt(slot))
        }
        if (free.length < pending.length) return []
        free.sort(function(a,b) {
            // Evict unused slots first, then edge tiles that cannot be reused, then the oldest full tiles.
            var rankA = !a.job ? 0 : a.tileKey ? 2 : 1
            var rankB = !b.job ? 0 : b.tileKey ? 2 : 1
            return rankA - rankB || a.lastUsed - b.lastUsed
        })
        for (var q = 0; q < pending.length; q++) {
            var entry = pending[q]
            entry.tile = free[q]
            entry.groups = Object.create(null)
            missing[entry.column + "/" + entry.row] = entry
            planned.push(entry.tile)
        }
        if (!pending.length) return planned
        for (var f = 0; f < features.length; f++) {
            var feature = features[f], kind = feature[0], points = feature[1]
            if (!points.length || ["settlement","business","forest","fields","meadow","scrub","orchard",
                    "green","sports","wetland","water","building","river","path","rail","main","road"].indexOf(kind) < 0)
                continue
            var minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity
            for (var p = 0; p < points.length; p += 2) {
                var px = left + points[p] * frame.width, py = top + points[p + 1] * frame.height
                minX = Math.min(minX, px); maxX = Math.max(maxX, px)
                minY = Math.min(minY, py); maxY = Math.max(maxY, py)
            }
            for (var ty = Math.max(firstY, Math.floor((minY - margin) / size));
                     ty <= Math.min(lastY, Math.floor((maxY + margin) / size)); ty++) {
                for (var tx = Math.max(firstX, Math.floor((minX - margin) / size));
                         tx <= Math.min(lastX, Math.floor((maxX + margin) / size)); tx++) {
                    var job = missing[tx + "/" + ty]
                    if (!job) continue
                    var line = []
                    for (var j = 0; j < points.length; j += 2)
                        line.push((left + points[j] * frame.width - job.x) / size,
                                  (top + points[j + 1] * frame.height - job.y) / size)
                    if (!job.groups[kind]) job.groups[kind] = []
                    job.groups[kind].push([kind, line, feature[2], feature[3]])
                }
            }
        }
        for (var id in missing) {
            var entry = missing[id]
            entry.tile.prepare(entry.key, entry.x * units, entry.y * units, frame.zoom, frame.details, density, entry.groups)
        }
        return planned
    }

    property real bearing: 0
    property real rotationOverride: NaN
    property bool headingUp: false
    property bool tilted: false
    property int tiltAngle: 45
    readonly property real tiltRadians: tiltAngle * Math.PI / 180
    readonly property real tiltScale: tilted ? Math.max(0.45, Math.cos(tiltRadians)) : 1
    readonly property real tiltDepth: tilted ? Math.min(0.15, 0.22 * Math.sin(tiltRadians)) / Math.max(1, height) : 0
    property bool compactFrame: false
    readonly property real coverageFactor: tilted ? (compactFrame ? 1.10 : 1.20)
                                                  : (compactFrame ? 1.25 : 1.50)
    readonly property var terrainViewport: {
        // Use the rotated bounds of the oblique view, with a margin for a turn before the next request.
        var baseWidth = width / (1 - 0.5 * tiltDepth * height / tiltScale)
        var baseHeight = height / (tiltScale - 0.5 * tiltDepth * height)
        var center = headingUp ? Math.round(bearing / 15) * 15 : 0
        var halfStep = headingUp ? 7.5 : 0
        var boundWidth = 0, boundHeight = 0
        for (var i = -1; i <= 1; i++) {
            var angle = (center + i * halfStep) * Math.PI / 180
            var cosine = Math.abs(Math.cos(angle)), sine = Math.abs(Math.sin(angle))
            boundWidth = Math.max(boundWidth, baseWidth * cosine + baseHeight * sine)
            boundHeight = Math.max(boundHeight, baseWidth * sine + baseHeight * cosine)
        }
        return [boundWidth, boundHeight]
    }
    readonly property real previewAreaWidth: tilted ? terrainViewport[0] : headingUp ? diagonal : width
    readonly property real previewAreaHeight: tilted ? terrainViewport[1] : headingUp ? diagonal : height
    readonly property real frameWidth: Math.ceil(previewAreaWidth * coverageFactor)
    readonly property real frameHeight: Math.ceil(previewAreaHeight * coverageFactor)
    property bool animateViewport: false
    property bool followPosition: false
    property real followScreenY: 0
    readonly property var liveFollowOffset: followPosition && displayFix
        ? followOffset(displayFix, followScreenY, bearing * Math.PI / 180, units) : [0, 0]
    readonly property real viewX: followPosition && displayFix ? displayFix.x - liveFollowOffset[0] : centerX
    readonly property real viewY: followPosition && displayFix ? displayFix.y - liveFollowOffset[1] : centerY
    readonly property real diagonal: Math.ceil(Math.sqrt(width * width + height * height))
    Behavior on centerX { enabled: view.animateViewport; NumberAnimation { duration: 800 } }
    Behavior on centerY { enabled: view.animateViewport; NumberAnimation { duration: 800 } }
    Behavior on bearing { enabled: view.animateViewport; RotationAnimation { duration: 600; direction: RotationAnimation.Shortest } }

    readonly property var relief: tilted && displayedFrame ? displayedFrame.reliefGrid : null
    readonly property bool reliefVisible: !!relief
    readonly property string reliefStatus: tilted && displayedFrame && displayedFrame.tilted && !relief
                                           ? "Für diesen Kartenausschnitt fehlen Höhendaten" : ""
    readonly property real reliefLimit: height * 0.33

    function sampleHeight(grid, x, y) {
        var col = Math.max(0, Math.min(grid.columns - 1, (x - grid.left) / grid.dx))
        var row = Math.max(0, Math.min(grid.rows - 1, (y - grid.top) / grid.dy))
        var i = Math.min(Math.floor(col), grid.columns - 2)
        var j = Math.min(Math.floor(row), grid.rows - 2)
        var offset = j * grid.columns + i
        var h = grid.heights
        var a = h[offset] + (col - i) * (h[offset + 1] - h[offset])
        offset += grid.columns
        var b = h[offset] + (col - i) * (h[offset + 1] - h[offset])
        return a + (row - j) * (b - a) - grid.base
    }

    function reliefDisplacement(x, y, cosine, sine) {
        if (!relief)
            return [0, 0]
        var canvas = visibleCanvas
        var f = displayedFrame
        var frameUnits = 2147483648 / (256 * Math.pow(2, f.zoom))
        var nx = (x - f.x) / (frameUnits * f.width) + 0.5
        var ny = (y - f.y) / (frameUnits * f.height) + 0.5
        if (nx < 0 || nx > 1 || ny < 0 || ny > 1)
            return [0, 0]
        var lift = heightLift(canvas, nx, ny) * canvas.scale
        // The visible frame can still be using an earlier bearing while it repaints.
        return [lift * (canvas.liftX * cosine - canvas.liftY * sine),
                -lift * (canvas.liftX * sine + canvas.liftY * cosine)]
    }

    function heightLift(canvas, x, y) {
        return Math.max(-canvas.liftLimit, Math.min(canvas.liftLimit,
                       sampleHeight(canvas.drawFrame.reliefGrid, x, y) * canvas.liftScale))
    }

    function drapePoint(canvas, result, x, y) {
        var lift = heightLift(canvas, x, y)
        result.push(x + lift * canvas.liftX / canvas.width, y - lift * canvas.liftY / canvas.height)
    }

    function drapeGeometry(canvas, points, subdivide) {
        var result = []
        for (var i = 0; i < points.length; i += 2) {
            var x = points[i], y = points[i + 1]
            if (i > 0 && subdivide) {
                var ax = points[i - 2], ay = points[i - 1]
                var span = Math.max(Math.abs(x - ax) * canvas.width, Math.abs(y - ay) * canvas.height)
                var steps = Math.min(20, Math.ceil(span / 30))
                for (var j = 1; j < steps; j++)
                    drapePoint(canvas, result, ax + (x - ax) * j / steps, ay + (y - ay) * j / steps)
            }
            drapePoint(canvas, result, x, y)
        }
        return result
    }

    function unprojectScreen(x, y) {
        var depth = 1 + tiltDepth * y / tiltScale
        return [x / depth, y / (tiltScale * depth)]
    }

    function followOffset(position, screenY, radians, targetUnits) {
        var cosine = Math.cos(radians), sine = Math.sin(radians)
        var ground = unprojectScreen(0, screenY)
        var relief = reliefDisplacement(position.x, position.y, cosine, sine)
        var x = ground[0] * targetUnits - relief[0] * units
        var y = ground[1] * targetUnits - relief[1] * units
        return [x * cosine - y * sine, x * sine + y * cosine]
    }

    function offsetToWorld(x, y) {
        var angle = bearing * Math.PI / 180
        return [x * Math.cos(angle) - y * Math.sin(angle), x * Math.sin(angle) + y * Math.cos(angle)]
    }
    property bool planOnMap: false
    property var planningMarkers: []
    signal plannerPointSelected(real worldX, real worldY)

    function locationAtScreen(x, y) {
        var plane = unprojectScreen(x - width / 2, y - height / 2)
        var px = (plane[0] - shiftX) / gestureScale
        var py = (plane[1] - shiftY) / gestureScale
        var radians = bearing * Math.PI / 180
        var cosine = Math.cos(radians), sine = Math.sin(radians)
        var lift = [0, 0]
        var result
        // The tilted map moves elevated features visually toward the horizon.
        for (var i = 0; i < (tilted && relief ? 3 : 1); ++i) {
            var offset = offsetToWorld(px - lift[0], py - lift[1])
            result = [viewX + offset[0] * units, viewY + offset[1] * units]
            if (tilted && relief)
                lift = reliefDisplacement(result[0], result[1], cosine, sine)
        }
        return result
    }

    property var routePath: []
    property var trafficSections: []
    property var trafficMarkerHits: []
    property var flowTiles: []
    property var onlineCameras: []
    property real cameraTapDiameter: 48
    readonly property real cameraDensity: Math.max(1, Math.min(2.2, width / 450))
    readonly property real cameraRadius: 35
    readonly property real cameraSpacing: 2 * cameraRadius
    readonly property real blitzerPinRadius: 48 * 1.90 / 2
    readonly property real osmPinWidth: 44 * 1.78
    readonly property real osmPinHeight: 64 * 1.78
    readonly property real poiDiameter: 46 * 1.60
    readonly property real cameraPinLabelOffset: blitzerPinRadius * 43 / 24
    property var gpsFix: null
    property var positionOnRoute: null
    property real gpsX: gpsFix ? gpsFix.x : 0
    property real gpsY: gpsFix ? gpsFix.y : 0
    property bool smoothGps: false
    Behavior on gpsX { enabled: view.smoothGps && !view.positionOnRoute; NumberAnimation { duration: 850 } }
    Behavior on gpsY { enabled: view.smoothGps && !view.positionOnRoute; NumberAnimation { duration: 850 } }
    readonly property var displayFix: positionOnRoute || (gpsFix ? {x: gpsX, y: gpsY} : null)
    property real deviceAzimuth: NaN
    property bool showPositionDirection: true
    readonly property real horizonAmount: tilted ? Math.max(0, (tiltAngle - 60) / 15) : 0
    property var destination: null
    property bool showCameras: true
    property real shiftX: 0
    property real shiftY: 0
    property real gestureScale: 1
    readonly property real units: 2147483648 / (256 * Math.pow(2, zoom))
    readonly property real metresPerPixel: groundResolution(zoom, viewY)
    signal viewportUpdated
    signal manualViewport
    signal panUpdated
    signal mobileCameraSelected(var camera)

    readonly property var panOffset: offsetToWorld(shiftX, shiftY)
    readonly property real previewX: viewX - panOffset[0] * units
    readonly property real previewY: viewY - panOffset[1] * units

    function roadTypeAt(position, segment, metresPerUnit) {
        if (!frame || !position || !segment)
            return ""
        var frameUnits = 2147483648 / (256 * Math.pow(2, frame.zoom))
        var localX = (position.x - frame.x) / frameUnits + frame.width / 2
        var localY = (position.y - frame.y) / frameUnits + frame.height / 2
        if (localX < 0 || localX >= frame.width || localY < 0 || localY >= frame.height)
            return ""
        var radius = 22 / (metresPerUnit * frameUnits)
        var best = radius * radius
        var result = ""
        var routeX = segment[1][0] - segment[0][0], routeY = segment[1][1] - segment[0][1]
        var routeLength = routeX * routeX + routeY * routeY
        for (var i = 0; i < features.length; i++) {
            var feature = features[i]
            if (feature[0] !== "main" && feature[0] !== "road")
                continue
            var points = feature[1]
            for (var j = 2; j < points.length; j += 2) {
                var ax = points[j - 2] * frame.width - localX, ay = points[j - 1] * frame.height - localY
                var bx = points[j] * frame.width - localX, by = points[j + 1] * frame.height - localY
                if (Math.min(ax, bx) > radius || Math.max(ax, bx) < -radius
                        || Math.min(ay, by) > radius || Math.max(ay, by) < -radius)
                    continue
                var dx = bx - ax, dy = by - ay
                var len = dx * dx + dy * dy
                var dot = dx * routeX + dy * routeY
                if (!len || (routeLength && dot * dot < 0.5 * len * routeLength))
                    continue
                var t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / len))
                var x = ax + t * dx, y = ay + t * dy
                var distance = x * x + y * y
                if (distance < best) {
                    result = feature[3] || ""
                    best = distance
                }
            }
        }
        return result
    }

    function zoomAt(x, y, steps) {
        var centred = x === width / 2 && y === height / 2
        var liveZoom = automaticZoom
        var baseZoom = liveZoom ? zoom : targetZoom
        var next = Math.max(6, Math.min(21, baseZoom + steps))
        if (next === baseZoom)
            return
        if (!centred || followPosition || liveZoom)
            manualViewport()
        if (liveZoom)
            stopZoomAtCurrentScale()
        if (!centred) {
            var screen = unprojectScreen(x - width / 2, y - height / 2)
            var offset = offsetToWorld(screen[0], screen[1])
            var change = units - 2147483648 / (256 * Math.pow(2, next))
            instantZoom = true
            centerX += offset[0] * change
            centerY += offset[1] * change
        }
        targetZoom = next
        instantZoom = false
        viewportUpdated()
    }

    property bool pinching: false
    property real pinchStartZoom: 0
    property real pinchStartBearing: 0
    property string pinchMode: ""
    property real previousPinchRotation: 0
    property real accumulatedPinchRotation: 0

    function stopZoomAtCurrentScale() {
        var current = zoom
        instantZoom = true
        targetZoom = current
    }

    function startPinch() {
        pinching = true
        manualViewport()
        stopZoomAtCurrentScale()
        pinchStartZoom = targetZoom
        pinchStartBearing = bearing
        pinchMode = ""
        previousPinchRotation = 0
        accumulatedPinchRotation = 0
        shiftX = 0
        shiftY = 0
    }

    function updatePinch(start, current, scale, rotation) {
        var from = unprojectScreen(start.x - width / 2, start.y - height / 2)
        var to = unprojectScreen(current.x - width / 2, current.y - height / 2)
        if (!isFinite(scale) || scale <= 0)
            return
        if (!isFinite(rotation)) rotation = previousPinchRotation
        // Track the finger axis across touch-point swaps.
        var change = ((rotation - previousPinchRotation) % 180 + 270) % 180 - 90
        previousPinchRotation = rotation
        accumulatedPinchRotation += change
        var delta = Math.log(scale) / Math.LN2
        if (!pinchMode) {
            if (Math.abs(accumulatedPinchRotation) >= 8 && Math.abs(delta) < 0.12)
                pinchMode = "rotate"
            else if (Math.abs(delta) >= 0.075)
                pinchMode = "zoom"
        }
        if (pinchMode === "rotate") {
            rotationOverride = ((pinchStartBearing - accumulatedPinchRotation) % 360 + 360) % 360
        } else if (pinchMode === "zoom") {
            gestureScale = Math.max(Math.pow(2, Math.max(-1, 6 - pinchStartZoom)),
                                    Math.min(Math.pow(2, Math.min(1, 21 - pinchStartZoom)), scale))
        }
        var angle = (pinchStartBearing - bearing) * Math.PI / 180
        var cos = Math.cos(angle), sin = Math.sin(angle)
        shiftX = to[0] - (from[0] * cos - from[1] * sin) * gestureScale
        shiftY = to[1] - (from[0] * sin + from[1] * cos) * gestureScale
    }

    function finishPinch() {
        var next = pinchStartZoom + Math.log(gestureScale) / Math.LN2
        var finalUnits = 2147483648 / (256 * Math.pow(2, next))
        var offset = offsetToWorld(shiftX, shiftY)
        centerX -= offset[0] * finalUnits
        centerY -= offset[1] * finalUnits
        targetZoom = next
        shiftX = 0
        shiftY = 0
        gestureScale = 1
        instantZoom = false
        pinching = false
        viewportUpdated()
    }

    readonly property bool hasOverlay: !!gpsFix || !!destination || routePath.length > 0
                                       || trafficSections.length > 0 || onlineCameras.length > 0
    property bool redrawPending: false
    property var visibleCanvas: null
    property var paintingCanvas: null
    readonly property var displayedFrame: visibleCanvas ? visibleCanvas.drawFrame : null

    function needsPanCoverage() {
        var old = displayedFrame
        if (!old || !frame || old === frame || old.zoom !== frame.zoom
                || (Math.abs(shiftX) + Math.abs(shiftY) < 1 && gestureScale === 1))
            return false
        var drawUnits = 2147483648 / (256 * Math.pow(2, old.zoom))
        var viewWidth = previewAreaWidth / gestureScale
        var viewHeight = previewAreaHeight / gestureScale
        var oldX = Math.abs(previewX - old.x), oldY = Math.abs(previewY - old.y)
        var newX = Math.abs(previewX - frame.x), newY = Math.abs(previewY - frame.y)
        var marginX = (old.width - viewWidth * 0.86) * drawUnits / 2
        var marginY = (old.height - viewHeight * 0.86) * drawUnits / 2
        return (oldX > marginX || oldY > marginY)
                && newX <= marginX && newY <= marginY
    }

    property bool paintingEnabled: true

    onPaintingEnabledChanged: if (paintingEnabled) scheduleMapPaint()

    function scheduleMapPaint() {
        redrawPending = true
        if (!paintingEnabled)
            return
        if (!displayedFrame || needsPanCoverage() || (Math.abs(shiftX) + Math.abs(shiftY) < 1
                && gestureScale === 1 && (automaticZoom || Math.abs(zoom - targetZoom) < 0.001))) {
            mapPaint.interval = 0
        } else {
            mapPaint.interval = 90
        }
        mapPaint.restart()
    }

    onFrameChanged: scheduleMapPaint()
    onDisplayedFrameChanged: { scheduleOverlay(); labelRefresh.start() }
    onVisibleCanvasChanged: labelRefresh.start()
    onViewXChanged: labelRefresh.start()
    onViewYChanged: labelRefresh.start()
    onReliefVisibleChanged: scheduleOverlay()
    onFeaturesChanged: scheduleMapPaint()
    onHiddenPoisChanged: {
        labelRefresh.start()
        scheduleOverlay()
    }
    onShowCamerasChanged: scheduleMapPaint()
    onShiftXChanged: { if (redrawPending) scheduleMapPaint(); labelRefresh.start() }
    onShiftYChanged: { if (redrawPending) scheduleMapPaint(); labelRefresh.start() }
    onGestureScaleChanged: { if (redrawPending) scheduleMapPaint(); labelRefresh.start() }
    onRoutePathChanged: navigationOverlay.requestPaint()
    onOutdoorChanged: scheduleMapPaint()
    onShow3dBuildingsChanged: {
        if (tilted) {
            scheduleMapPaint()
            labelRefresh.start()
        }
    }
    onTiltedChanged: {
        labelRefresh.start()
        scheduleMapPaint()
        viewportUpdated()
    }
    onTiltAngleChanged: {
        labelRefresh.start()
        if (tilted) {
            scheduleMapPaint()
            viewportUpdated()
        }
    }
    onBearingChanged: {
        labelRefresh.start()
        if (relief && Math.abs(visibleCanvas.drawBearing - bearing) >= 15 && !paintingCanvas)
            scheduleMapPaint()
    }
    onOnlineCamerasChanged: labelRefresh.start()
    onTrafficSectionsChanged: navigationOverlay.requestPaint()
    onPositionOnRouteChanged: scheduleOverlay()
    onDestinationChanged: navigationOverlay.requestPaint()
    onZoomChanged: {
        labelRefresh.start()
        if (redrawPending) scheduleMapPaint()
    }
    onVisibleChanged: if (visible) scheduleMapPaint()
    onWidthChanged: viewportUpdated()
    onHeightChanged: viewportUpdated()

    function scheduleOverlay() {
        if (hasOverlay && !overlayTick.running)
            overlayTick.start()
    }
    Timer {
        id: overlayTick
        interval: 30
        onTriggered: navigationOverlay.requestPaint()
    }
    function canReuseCanvas(canvas) {
        return canvas && canvas.labelsReady && canvas.drawTiles.every(function(tile, index) {
                    return tile.tileReady && tile.revision === canvas.drawTileRevisions[index]
                }) && canvas.drawTilted === tilted
                && canvas.drawSourceFrame === frame && canvas.drawFeatures === features
                && canvas.drawWidth === width && canvas.drawShowCameras === showCameras
                && (frame.zoom === renderZoom || (automaticZoom && Math.abs(frame.zoom - renderZoom) <= 0.5))
                && (!tilted || (canvas.drawTiltAngle === tiltAngle && canvas.liftLimit === reliefLimit
                                && Math.abs(canvas.drawBearing - bearing) < 1))
    }

    Timer {
        id: tileDeadline
        interval: 1200
        onTriggered: {
            var canvas = view.paintingCanvas
            if (!canvas || !canvas.drawTiles.length)
                return
            canvas.drawTiles = []
            canvas.labelsReady = false
            canvas.requestPaint()
        }
    }

    Timer {
        id: mapPaint
        onTriggered: {
            if (!view.paintingEnabled || view.paintingCanvas || !view.frame || layers.count < 2)
                return
            var next = layers.itemAt(0) === view.visibleCanvas ? layers.itemAt(1) : layers.itemAt(0)
            if (view.canReuseCanvas(view.visibleCanvas)) {
                view.redrawPending = false
                return
            }
            if (!next.available)
                return
            if (view.canReuseCanvas(next)) {
                var now = Date.now()
                for (var i = 0; i < next.drawTiles.length; i++)
                    next.drawTiles[i].lastUsed = now
                view.visibleCanvas = next
                view.reportRender(next, true)
                view.redrawPending = false
                return
            }
            view.paintingCanvas = next
            next.paintStarted = view.measureRender ? Date.now() : 0
            next.tilesReadyAt = 0
            next.commandsReadyAt = 0
            view.redrawPending = false
            var f = view.frame
            var grid = view.tilted && f.terrain ? f.terrain.relief : null
            var drawBearing = view.bearing
            var radians = drawBearing * Math.PI / 180
            next.drawBearing = drawBearing
            next.drawTilted = view.tilted
            next.drawTiltAngle = view.tiltAngle
            var verticalScale = Math.sin(view.tiltRadians) / Math.max(0.01, view.groundResolution(f.zoom, f.y))
            next.buildingScale = verticalScale
            next.liftX = Math.sin(radians)
            next.liftY = Math.cos(radians)
            next.liftScale = 1.08 * verticalScale
            next.liftLimit = view.reliefLimit
            next.drawSourceFrame = f
            next.drawFrame = grid ? {x: f.x, y: f.y, zoom: f.zoom, width: f.width, height: f.height,
                              details: f.details, tilted: f.tilted, terrain: f.terrain, reliefGrid: grid} : f
            next.drawFeatures = view.features
            next.drawWidth = view.width
            next.drawShowCameras = view.showCameras
            next.drawTiles = view.planTiles(f, view.features)
            next.drawTileRevisions = next.drawTiles.map(function(tile) { return tile.revision })
            next.labelsReady = false
            next.roadCells = null
            if (next.drawTiles.length)
                tileDeadline.restart()
            next.requestPaint()
        }
    }

    function presentCanvas(canvas) {
        if (!canvas || canvas !== paintingCanvas || !canvas.drawFrame)
            return
        for (var i = 0; i < canvas.drawTiles.length; i++) {
            if (!canvas.drawTiles[i].tileReady)
                return
        }
        if (measureRender && !canvas.tilesReadyAt) canvas.tilesReadyAt = Date.now()
        if (!canvas.labelsReady)
            return
        tileDeadline.stop()
        if (!displayedFrame || canvas.drawFrame.zoom === renderZoom
                || (automaticZoom && Math.abs(canvas.drawFrame.zoom - renderZoom) <= 0.5)) {
            visibleCanvas = canvas
            reportRender(canvas, false)
        }
        paintingCanvas = null
        if (redrawPending)
            scheduleMapPaint()
    }

    function drawGeometry(ctx, canvas, points) {
        ctx.beginPath()
        appendGeometry(ctx, canvas, points)
    }

    function appendGeometry(ctx, canvas, points) {
        ctx.moveTo(points[0] * canvas.width, points[1] * canvas.height)
        for (var j = 2; j < points.length; j += 2)
            ctx.lineTo(points[j] * canvas.width, points[j + 1] * canvas.height)
    }

    function drawTerrain(ctx, canvas, terrain, density) {
        if (!terrain || !terrain.cell)
            return
        ctx.save()
        var cellWidth = terrain.cell[0] * canvas.width
        var cellHeight = terrain.cell[1] * canvas.height
        for (var i = 0; i < terrain.shade.length; i++) {
            var band = terrain.shade[i]
            var tone = band[0]
            ctx.fillStyle = tone < 0 ? "#30251a" : "#fff8e8"
            ctx.globalAlpha = Math.abs(tone) * (canvas.drawFrame.reliefGrid ? 0.063 : 0.045)
            // Filling runs individually avoids tessellating thousands of adjacent rectangles.
            for (var j = 0; j < band[1].length; j += 3) {
                var startX = band[1][j], startY = band[1][j + 1]
                if (canvas.drawFrame.reliefGrid) {
                    var endX = startX + band[1][j + 2] * terrain.cell[0]
                    var endY = startY + terrain.cell[1]
                    var polygon = [startX, startY, endX, startY, endX, endY, startX, endY]
                    drawGeometry(ctx, canvas, drapeGeometry(canvas, polygon, false))
                    ctx.closePath()
                    ctx.fill()
                } else {
                    ctx.fillRect(startX * canvas.width, startY * canvas.height,
                                 band[1][j + 2] * cellWidth, cellHeight)
                }
            }
        }
        ctx.globalAlpha = 1
        ctx.font = Math.round(12 * density) + "px sans-serif"
        ctx.textAlign = "center"
        ctx.textBaseline = "middle"
        var labels = []
        var occupied = Object.create(null)
        for (var k = 0; k < terrain.contours.length; k++) {
            var line = terrain.contours[k]
            var points = canvas.drawFrame.reliefGrid ? drapeGeometry(canvas, line[2], false) : line[2]
            ctx.strokeStyle = line[1] ? "#977148" : "#ad8a62"
            ctx.lineWidth = (line[1] ? 1.15 : 0.65) * density
            ctx.beginPath()
            for (var n = 0; n < points.length; n += 4) {
                var ax = points[n] * canvas.width, ay = points[n + 1] * canvas.height
                var bx = points[n + 2] * canvas.width, by = points[n + 3] * canvas.height
                ctx.moveTo(ax, ay)
                ctx.lineTo(bx, by)
                if (n % 256 === 252) {
                    ctx.stroke()
                    ctx.beginPath()
                }
                if (line[1] && Math.abs(bx - ax) + Math.abs(by - ay) > 4) {
                    var x = (ax + bx) / 2, y = (ay + by) / 2
                    var cell = Math.floor(x / (140 * density)) + ":" + Math.floor(y / (95 * density))
                    if (!occupied[cell]) {
                        occupied[cell] = true
                        labels.push([line[0], x, y])
                    }
                }
            }
            ctx.stroke()
        }
        ctx.lineWidth = 3 * density
        ctx.strokeStyle = "#f4f0e7"
        ctx.fillStyle = "#664526"
        for (var label = 0; label < labels.length; label++) {
            var item = labels[label]
            ctx.strokeText(item[0] + " m", item[1], item[2])
            ctx.fillText(item[0] + " m", item[1], item[2])
        }
        ctx.restore()
    }

    function drawAreaPattern(ctx, canvas, points, pattern, ink, density) {
        var spacing = Math.round((pattern === "trees" ? 29 : 19) * density
                                 * (canvas.drawTilted ? 1.3 : 1))
        var left = canvas.width, right = 0, top = canvas.height, bottom = 0
        for (var i = 0; i < points.length; i += 2) {
            var px = points[i] * canvas.width
            var py = points[i + 1] * canvas.height
            left = Math.min(left, px)
            right = Math.max(right, px)
            top = Math.min(top, py)
            bottom = Math.max(bottom, py)
        }
        // Keep the drawing work bounded by the canvas, even for large polygons.
        left = Math.max(0, left); right = Math.min(canvas.width, right)
        top = Math.max(0, top); bottom = Math.min(canvas.height, bottom)
        if (right - left < spacing / 2 || bottom - top < spacing / 2)
            return
        ctx.save()
        ctx.clip()
        ctx.beginPath()
        ctx.strokeStyle = ink
        ctx.lineWidth = Math.max(1, density * 0.9)
        var mark = 3 * density
        var originX = canvas.patternX || 0, originY = canvas.patternY || 0
        for (var row = Math.floor((top + originY) / spacing);
                row * spacing - originY <= bottom + mark; row++) {
            var y = row * spacing - originY
            var offset = pattern === "rows" ? 0 : (row % 2) * spacing / 2
            for (var x = Math.floor((left + originX) / spacing) * spacing - originX + offset - spacing;
                    x <= right + mark; x += spacing) {
                if (pattern === "trees") {
                    ctx.moveTo(x - mark, y + mark)
                    ctx.lineTo(x, y - mark)
                    ctx.lineTo(x + mark, y + mark)
                    ctx.closePath()
                    ctx.moveTo(x, y + mark)
                    ctx.lineTo(x, y + mark * 1.65)
                } else if (pattern === "dots") {
                    ctx.moveTo(x + mark * 0.66, y)
                    ctx.arc(x, y, mark * 0.66, 0, 2 * Math.PI)
                } else {
                    ctx.moveTo(x - mark, y + (pattern === "waves" ? 0 : mark))
                    ctx.lineTo(x + mark, y - (pattern === "waves" ? 0 : mark))
                }
            }
        }
        ctx.stroke()
        ctx.restore()
    }

    function drawBuildings(ctx, canvas, buildings, density) {
        var visible = []
        for (var i = 0; i < buildings.length; i++) {
            var points = buildings[i][1]
            var x = (points[0] - 0.5) * canvas.width
            var y = (points[1] - 0.5) * canvas.height
            var depth = y * canvas.liftY - x * canvas.liftX
            visible.push({feature: buildings[i], distance: x * x + y * y, depth: depth})
        }
        visible.sort(function(a,b) { return a.distance - b.distance })
        var solids = visible.slice(0, 420)
        solids.sort(function(a,b) { return a.depth - b.depth })
        ctx.lineWidth = 0.65 * density
        ctx.strokeStyle = "rgba(150, 131, 111, 0.38)"
        for (var k = 0; k < solids.length; k++) {
            var feature = solids[k].feature
            var footprint = feature[1]
            var height = Math.min(115 * density, (feature[3] || 8) * canvas.buildingScale)
            var dx = height * canvas.liftX / canvas.width
            var dy = height * canvas.liftY / canvas.height
            var roof = []
            var orientation = 0
            for (var edge = 0; edge < footprint.length; edge += 2) {
                var next = (edge + 2) % footprint.length
                orientation += footprint[edge] * footprint[next + 1] - footprint[next] * footprint[edge + 1]
            }
            ctx.beginPath()
            for (var j = 0; j < footprint.length; j += 2) {
                var ax = footprint[j], ay = footprint[j + 1]
                roof.push(ax + dx, ay - dy)
                var end = (j + 2) % footprint.length
                var bx = footprint[end], by = footprint[end + 1]
                // Only draw the walls facing the viewer. Filling opposite faces together
                // cancels out overlapping parts and can leave the roof looking detached.
                var facing = -((bx - ax) * canvas.width * canvas.liftY
                               + (by - ay) * canvas.height * canvas.liftX)
                if (facing * orientation <= 0)
                    continue
                ctx.moveTo(ax * canvas.width, ay * canvas.height)
                ctx.lineTo(bx * canvas.width, by * canvas.height)
                ctx.lineTo((bx + dx) * canvas.width, (by - dy) * canvas.height)
                ctx.lineTo((ax + dx) * canvas.width, (ay - dy) * canvas.height)
                ctx.closePath()
            }
            ctx.fillStyle = "rgba(179, 155, 134, 0.24)"
            ctx.fill()
            ctx.stroke()
            drawGeometry(ctx, canvas, roof)
            ctx.closePath()
            ctx.fillStyle = "rgba(227, 211, 195, 0.34)"
            ctx.fill()
            ctx.stroke()
            feature[1] = roof
        }
    }

    function drawRoads(ctx, canvas, roads, roadWidth, outlineWidth, fill, outline) {
        if (!roads.length) return
        ctx.beginPath()
        for (var i = 0; i < roads.length; i++)
            appendGeometry(ctx, canvas, roads[i][1])
        ctx.lineWidth = roadWidth + 2 * outlineWidth
        ctx.strokeStyle = outline
        ctx.stroke()
        ctx.lineWidth = roadWidth
        ctx.strokeStyle = fill
        ctx.stroke()
    }

    function groundResolution(drawZoom, centerY) {
        var latitudeProjection = Math.PI * (1 - centerY / 1073741824)
        var latitudeScale = 2 / (Math.exp(latitudeProjection) + Math.exp(-latitudeProjection))
        return 40075016.69 * latitudeScale / (256 * Math.pow(2, drawZoom))
    }

    function zoomForScale(centerY, scalePixels, metres) {
        var zoom = Math.log(groundResolution(0, centerY) * scalePixels / metres) / Math.LN2
        return Math.max(6, Math.min(21, zoom))
    }

    function roadKind(feature) {
        return feature[3] === "motorway" ? "motorway" : feature[0]
    }

    function routeRoadIndex(canvas) {
        if (canvas.roadCells)
            return canvas.roadCells
        var cells = Object.create(null)
        var lastCol = Math.floor(canvas.width / 64), lastRow = Math.floor(canvas.height / 64)
        for (var i = 0; i < canvas.drawFeatures.length; i++) {
            var feature = canvas.drawFeatures[i]
            if (feature[0] !== "main" && feature[0] !== "road")
                continue
            var points = feature[1], kind = roadKind(feature)
            for (var j = 2; j < points.length; j += 2) {
                var ax = points[j - 2] * canvas.width, ay = points[j - 1] * canvas.height
                var bx = points[j] * canvas.width, by = points[j + 1] * canvas.height
                var edge = [ax, ay, bx - ax, by - ay, kind]
                var firstCol = Math.max(0, Math.floor(Math.min(ax, bx) / 64))
                var firstRow = Math.max(0, Math.floor(Math.min(ay, by) / 64))
                var endCol = Math.min(lastCol, Math.floor(Math.max(ax, bx) / 64))
                var endRow = Math.min(lastRow, Math.floor(Math.max(ay, by) / 64))
                for (var row = firstRow; row <= endRow; row++) {
                    for (var col = firstCol; col <= endCol; col++) {
                        var key = row + ":" + col
                        if (!cells[key])
                            cells[key] = []
                        cells[key].push(edge)
                    }
                }
            }
        }
        canvas.roadCells = cells
        return cells
    }

    function routeRoadKind(canvas, a, b) {
        var frame = canvas.drawFrame
        var frameUnits = 2147483648 / (256 * Math.pow(2, frame.zoom))
        var x = ((a[0] + b[0]) / 2 - frame.x) / frameUnits + canvas.width / 2
        var y = ((a[1] + b[1]) / 2 - frame.y) / frameUnits + canvas.height / 2
        if (x < 0 || y < 0 || x >= canvas.width || y >= canvas.height)
            return "road"
        var cells = routeRoadIndex(canvas)
        var vx = b[0] - a[0], vy = b[1] - a[1]
        var routeLength = vx * vx + vy * vy
        var radius = Math.max(3, Math.min(24, 15 / groundResolution(frame.zoom, frame.y)))
        var best = radius * radius, kind = "road"
        for (var row = Math.floor((y - radius) / 64); row <= Math.floor((y + radius) / 64); row++) {
            for (var col = Math.floor((x - radius) / 64); col <= Math.floor((x + radius) / 64); col++) {
                var edges = cells[row + ":" + col] || []
                for (var i = 0; i < edges.length; i++) {
                    var edge = edges[i], dx = edge[2], dy = edge[3]
                    var length = dx * dx + dy * dy, dot = dx * vx + dy * vy
                    if (!length || dot * dot < 0.5 * length * routeLength)
                        continue
                    var ax = edge[0] - x, ay = edge[1] - y
                    var t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / length))
                    var gapX = ax + t * dx, gapY = ay + t * dy
                    var distance = gapX * gapX + gapY * gapY
                    if (distance < best) {
                        best = distance
                        kind = edge[4]
                    }
                }
            }
        }
        return kind
    }

    function roadWidth(kind, resolution, density) {
        var metres = kind === "motorway" ? 11 : kind === "main" ? 8 : 5
        var minimum = (kind === "road" ? 2.5 : 4) * density
        return Math.max(minimum, Math.min(metres / resolution, view.width * 0.28))
    }

    function roadAnchor(canvas, points) {
        var best = null
        var distance = 0
        for (var i = 2; i < points.length; i += 2) {
            var x = (points[i] + points[i - 2]) * canvas.width / 2
            var y = (points[i + 1] + points[i - 1]) * canvas.height / 2
            var dx = (points[i] - points[i - 2]) * canvas.width
            var dy = (points[i + 1] - points[i - 1]) * canvas.height
            var length = dx * dx + dy * dy
            if (x < 0 || x >= canvas.width || y < 0 || y >= canvas.height || length <= distance)
                continue
            distance = length
            var angle = Math.atan2(dy, dx)
            if (angle > Math.PI / 2)
                angle -= Math.PI
            else if (angle < -Math.PI / 2)
                angle += Math.PI
            best = [x, y, angle]
        }
        return best
    }

    property var labelWidths: Object.create(null)
    property int labelWidthCount: 0

    function measureLabel(ctx, font, label) {
        var key = font + "\n" + label
        var width = labelWidths[key]
        if (width !== undefined)
            return width
        if (labelWidthCount >= 2048) {
            labelWidths = Object.create(null)
            labelWidthCount = 0
        }
        ctx.font = font
        width = ctx.measureText(label).width
        labelWidths[key] = width
        labelWidthCount++
        return width
    }

    function mapLabels(canvas, scale, groups, drawZoom) {
        var labels = []
        var order = ["place", "camera", "main", "road", "parking", "transit", "food",
                     "fuel", "pharmacy", "culture", "building", "number"]
        var symbols = {
            parking: ["P", "#174cb4"], transit: ["H", "#35869e"], food: ["G", "#ba6135"],
            fuel: ["T", "#4d799e"], pharmacy: ["+", "#ad4876"], culture: ["K", "#428e59"],
            camera: ["F", "#111111"]
        }
        for (var tier = 0; tier < order.length; tier++) {
            var kind = order[tier]
            var layer = groups[kind] || []
            for (var i = 0; i < layer.length; i++) {
                var feature = layer[i]
                var mark = symbols[kind]
                var road = kind === "road" || kind === "main"
                var number = kind === "number" || kind === "building"
                var points = feature[1]
                var label = mark ? mark[0] : feature[2]
                var motorway = feature[3] === "motorway"
                var ref = road && feature[4] && (motorway || feature[3] === "rural")
                          && drawZoom >= (motorway ? 11 : 13) ? feature[4].replace(/\s+/g, "") : ""
                if ((!label && !ref) || (kind === "camera" && !showCameras)
                        || (number && drawZoom < 19) || !points.length)
                    continue
                var anchor = road ? roadAnchor(canvas, points) : [points[0] * canvas.width, points[1] * canvas.height, 0]
                if (!anchor)
                    continue
                labels.push({x: anchor[0], y: anchor[1], angle: anchor[2], label: label,
                             kind: kind, name: feature[2], info: mark ? feature[3] : null,
                             color: mark ? mark[1] : "",
                             road: road, number: number, ref: ref, motorway: motorway,
                             fuel: kind === "fuel" ? feature[3] : null,
                             parkingType: kind === "parking" && feature[3] ? feature[3].parking_type : "unknown",
                             fontSize: Math.round((number ? 12 : kind === "place" ? 19 : 15) * scale),
                             showName: !!label && (!road || drawZoom >= 15)})
            }
        }
        return labels
    }

    function drawBaseMap(ctx, canvas, drawFrame, groups, density, drawZoom, showPatterns) {
        ctx.fillStyle = "#f4f0e7"
        ctx.fillRect(0, 0, canvas.width, canvas.height)
        var areas = [
            ["settlement", "#ebe6df"], ["business", "#e7dce1"],
            ["forest", "#b9d4a9", "trees", "#87ad7b"],
            ["fields", "#eddeac", "rows", "#c4ab70"],
            ["meadow", "#d9e7ad", "grass", "#a9bd7a"],
            ["scrub", "#cbd9b3", "dots", "#9cad80"],
            ["orchard", "#d0dfaa", "dots", "#8ba966"],
            ["green", "#c4e3ba"], ["sports", "#a9d8bd"],
            ["wetland", "#b9d9cf", "waves", "#82b3a5"],
            ["water", "#89c4d6"], ["building", "#d9cdbf"]
        ]
        var lines = [["river", "#77b9cc", 1.6], ["path", outdoor ? "#796244" : "#9b8b72", outdoor ? 1.65 : 0.9],
                     ["rail", "#81828a", 1.2]]
        ctx.lineCap = "round"
        ctx.lineJoin = "round"
        for (var layer = 0; layer < areas.length; layer++) {
            var area = areas[layer]
            if (area[0] === "water") {
                var terrainStarted = view.measureRender && drawFrame.terrain ? Date.now() : 0
                drawTerrain(ctx, canvas, drawFrame.terrain, density)
                if (terrainStarted)
                    canvas.terrainMs = Date.now() - terrainStarted
            }
            var polygons = groups[area[0]] || []
            for (var i = 0; i < polygons.length; i++) {
                var feature = polygons[i]
                drawGeometry(ctx, canvas, feature[1])
                ctx.closePath()
                var extrudedBuilding = area[0] === "building" && canvas.drawTilted && view.show3dBuildings && drawZoom >= 17
                ctx.fillStyle = extrudedBuilding ? "rgba(217, 205, 191, 0.16)" : area[1]
                ctx.fill()
                if (area[0] === "building") {
                    ctx.lineWidth = 0.6 * density
                    ctx.strokeStyle = extrudedBuilding ? "rgba(169, 156, 139, 0.24)" : "#a99c8b"
                    ctx.stroke()
                } else if (showPatterns && area[2]) {
                    drawAreaPattern(ctx, canvas, feature[1], area[2], area[3], density)
                }
            }
        }
        for (var lineLayer = 0; lineLayer < lines.length; lineLayer++) {
            var line = lines[lineLayer]
            ctx.save()
            ctx.lineWidth = line[2] * density
            ctx.strokeStyle = line[1]
            if (line[0] === "path" && typeof ctx.setLineDash === "function")
                ctx.setLineDash([3 * density, 3 * density])
            var segments = groups[line[0]] || []
            for (var j = 0; j < segments.length; j++) {
                drawGeometry(ctx, canvas, segments[j][1])
                ctx.stroke()
            }
            ctx.restore()
        }
        var resolution = groundResolution(drawZoom, drawFrame.y)
        var mainRoads = groups.main || []
        var motorways = mainRoads.filter(function(road) { return road[3] === "motorway" })
        var otherMainRoads = mainRoads.filter(function(road) { return road[3] !== "motorway" })
        drawRoads(ctx, canvas, groups.road || [], roadWidth("road", resolution, density), 0.75 * density, "#fffdfa", "#bcb2a2")
        drawRoads(ctx, canvas, otherMainRoads, roadWidth("main", resolution, density), density, "#f7cb75", "#ba8746")
        drawRoads(ctx, canvas, motorways, roadWidth("motorway", resolution, density), density, "#f7cb75", "#ba8746")
        if (canvas.drawTilted && view.show3dBuildings && drawZoom >= 17)
            drawBuildings(ctx, canvas, groups.building || [], density)
    }

    Rectangle { anchors.fill: parent; color: "#f4f0e7" }

    Item {
        x: view.width / 2
        y: view.height / 2
        transform: Matrix4x4 {
            matrix: Qt.matrix4x4(1, 0, 0, 0,
                                 0, view.tiltScale, 0, 0,
                                 0, 0, 1, 0,
                                 0, -view.tiltDepth, 0, 1)
        }
        Item {
            x: -view.width / 2
            y: -view.height / 2
            width: view.width
            height: view.height

            Item {
                anchors.fill: parent
                rotation: -view.bearing
                scale: view.gestureScale
                transform: Translate { x: view.shiftX; y: view.shiftY }

                Repeater {
                    id: rasterTiles
                    model: view.useRenderedTiles ? 80 : 0
                    Canvas {
                        id: raster
                        objectName: "baseMapTile"
                        property int slot: index
                        property string tileKey: ""
                        property int revision: 0
                        property double lastUsed: 0
                        property bool tileReady: false
                        property var job: null
                        readonly property real patternX: job ? Math.round(job.x / (2147483648 / (256 * Math.pow(2, job.zoom)))) : 0
                        readonly property real patternY: job ? Math.round(job.y / (2147483648 / (256 * Math.pow(2, job.zoom)))) : 0
                        width: job ? 256 : 1
                        height: width
                        opacity: view.visibleCanvas && view.visibleCanvas.drawTiles.indexOf(raster) >= 0 ? 1 : 0
                        renderTarget: Canvas.Image
                        renderStrategy: Canvas.Threaded
                        transformOrigin: Item.TopLeft
                        scale: job ? Math.pow(2, view.zoom - job.zoom) : 1
                        x: job ? (job.x - view.viewX) / view.units + view.width / 2 : 0
                        y: job ? (job.y - view.viewY) / view.units + view.height / 2 : 0
                        function prepare(key, x, y, zoom, details, density, groups) {
                            tileKey = key
                            revision++
                            lastUsed = Date.now()
                            tileReady = false
                            job = {x:x, y:y, zoom:zoom, details:details, density:density, groups:groups}
                            if (available) requestPaint()
                        }
                        onAvailableChanged: if (available && job && !tileReady) requestPaint()
                        onPaint: {
                            if (!job || tileReady) return
                            var ctx = getContext("2d")
                            var detail = job.zoom + (job.details ? 1 : 0)
                            view.drawBaseMap(ctx, raster, {y:job.y, terrain:null}, job.groups, job.density, job.zoom, detail >= 15)
                            view.tilePaintCount++
                        }
                        onPainted: {
                            if (!job) return
                            job.groups = null
                            tileReady = true
                            view.presentCanvas(view.paintingCanvas)
                        }
                    }
                }

                Repeater {
                    id: layers
                    model: 2
                    Canvas {
                        id: drawing
                        opacity: view.visibleCanvas === drawing ? 1 : 0
                        onPainted: {
                            if (view.paintingCanvas !== drawing) return
                            labelsReady = true
                            if (view.measureRender) labelsReadyAt = Date.now()
                            view.presentCanvas(drawing)
                        }
                        renderTarget: Canvas.Image
                        renderStrategy: Canvas.Threaded
                        property var drawFrame: null
                        property var drawSourceFrame: null
                        property var drawFeatures: []
                        property var drawTiles: []
                        property var drawTileRevisions: []
                        property bool labelsReady: false
                        property double paintStarted: 0
                        property double tilesReadyAt: 0
                        property double labelsReadyAt: 0
                        property double commandsReadyAt: 0
                        property int projectionMs: -1
                        property int terrainMs: -1
                        property int geometryMs: -1
                        property int labelsMs: -1
                        property real drawWidth: 0
                        property bool drawShowCameras: false
                        property var roadCells: null
                        property var labels: []
                        property real liftX: 0
                        property real liftY: 1
                        property real liftScale: 0
                        property real liftLimit: 0
                        property real drawBearing: 0
                        property bool drawTilted: false
                        property int drawTiltAngle: 0
                        property real buildingScale: 0
                        width: drawFrame ? drawFrame.width : 1
                        height: drawFrame ? drawFrame.height : 1
                        scale: drawFrame ? Math.pow(2, view.zoom - drawFrame.zoom) : 1
                        x: (view.width - width) / 2 + (drawFrame ? (drawFrame.x - view.viewX) / view.units : 0)
                        y: (view.height - height) / 2 + (drawFrame ? (drawFrame.y - view.viewY) / view.units : 0)
                        onAvailableChanged: {
                            if (available && view.redrawPending)
                                view.scheduleMapPaint()
                        }
                        onPaint: {
                            if (view.paintingCanvas !== drawing || !drawFrame)
                                return
                            var started = view.measureRender ? Date.now() : 0
                            var ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            var density = Math.max(1, Math.min(2.2, view.width / 450))
                            var drawZoom = drawFrame ? drawFrame.zoom : view.zoom
                            var displayDetail = drawZoom + (drawFrame && drawFrame.details ? 1 : 0)
                            var showPatterns = displayDetail >= 15
                            var groups = Object.create(null)
                            var samples = drawFrame.reliefGrid ? view.cachedTerrainSamples(drawSourceFrame, drawFeatures) : null
                            var newSamples = drawFrame.reliefGrid && !samples ? [] : null
                            var sampleCount = 0
                            for (var index = 0; index < drawFeatures.length; index++) {
                                var feature = drawFeatures[index]
                                var kind = feature[0]
                                if (!groups[kind])
                                    groups[kind] = []
                                if (drawFrame.reliefGrid) {
                                    var warped = feature.slice()
                                    var path = samples ? samples[index] : view.sampleGeometry(drawing, feature[1],
                                                kind === "road" || kind === "main" || kind === "rail"
                                                || kind === "path" || kind === "river")
                                    if (newSamples) {
                                        sampleCount += path.length / 3
                                        if (sampleCount <= 120000) newSamples.push(path)
                                        else newSamples = null
                                    }
                                    warped[1] = view.projectSamples(drawing, path)
                                    groups[kind].push(warped)
                                } else {
                                    groups[kind].push(kind === "building" && drawing.drawTilted ? feature.slice() : feature)
                                }
                            }
                            if (newSamples)
                                view.storeTerrainSamples(drawSourceFrame, drawFeatures, newSamples, sampleCount)
                            var geometryStarted = started ? Date.now() : 0
                            if (started) {
                                projectionMs = geometryStarted - started
                                terrainMs = -1
                                geometryMs = -1
                            }
                            if (!drawing.drawTiles.length) {
                                view.drawBaseMap(ctx, drawing, drawFrame, groups, density, drawZoom, showPatterns)
                                if (started)
                                    geometryMs = Date.now() - geometryStarted - Math.max(0, terrainMs)
                            }
                            var labelsStarted = started ? Date.now() : 0
                            drawing.labels = view.mapLabels(drawing, density, groups, displayDetail)
                            if (started) {
                                commandsReadyAt = Date.now()
                                labelsMs = commandsReadyAt - labelsStarted
                            }
                        }
                    }
                }

                Repeater {
                    model: view.tilted ? [] : view.flowTiles
                    Image {
                        objectName: "trafficFlowTile"
                        readonly property var tile: modelData
                        x: (tile.x - view.viewX) / view.units + view.width / 2
                        y: (tile.y - view.viewY) / view.units + view.height / 2
                        width: tile.size / view.units
                        height: width
                        source: tile.source
                        cache: false
                        opacity: 0.38
                    }
                }

                Canvas {
                    id: navigationOverlay
                    objectName: "navigationOverlay"
                    readonly property var mapCanvas: view.visibleCanvas
                    property var cachedCanvas: null
                    property var cachedRoute: null
                    property var routeKinds: []
                    width: mapCanvas ? mapCanvas.width : 1
                    height: mapCanvas ? mapCanvas.height : 1
                    x: mapCanvas ? mapCanvas.x : 0
                    y: mapCanvas ? mapCanvas.y : 0
                    scale: mapCanvas ? mapCanvas.scale : 1
                    function screenPoint(x, y) {
                        var frame = view.displayedFrame
                        var units = 2147483648 / (256 * Math.pow(2, frame.zoom))
                        var nx = (x - frame.x) / units + width / 2
                        var ny = (y - frame.y) / units + height / 2
                        if (frame.reliefGrid && nx >= 0 && nx <= width && ny >= 0 && ny <= height) {
                            var lift = view.heightLift(mapCanvas, nx / width, ny / height)
                            nx += lift * mapCanvas.liftX
                            ny -= lift * mapCanvas.liftY
                        }
                        return [nx, ny]
                    }
                    onAvailableChanged: {
                        if (available)
                            requestPaint()
                    }
                    function drawLine(ctx, points, pixel, trafficColor, position) {
                        if (points.length < 2)
                            return
                        var canvas = view.visibleCanvas
                        var roadScale = 1
                        var resolution = canvas ? view.groundResolution(canvas.drawFrame.zoom, canvas.drawFrame.y)
                                                : view.metresPerPixel
                        var margin = trafficColor ? 15 : 15 + view.roadWidth("motorway", resolution, pixel) * roadScale / 2
                        ctx.lineCap = "round"
                        ctx.lineJoin = "round"
                        ctx.beginPath()
                        var started = false
                        var kind = ""
                        var marker = null
                        var closest = Infinity
                        var startIndex = position ? position.index : 0
                        var start = position ? [position.x, position.y] : points[startIndex]
                        var first = screenPoint(start[0], start[1])
                        var prevX = first[0], prevY = first[1]
                        for (var i = startIndex + 1; i < points.length; ++i) {
                            var point = screenPoint(points[i][0], points[i][1])
                            var x = point[0], y = point[1]
                            if (!(Math.max(prevX, x) < -margin || Math.min(prevX, x) > width + margin
                                  || Math.max(prevY, y) < -margin || Math.min(prevY, y) > height + margin)) {
                                if (!trafficColor) {
                                    var nextKind = routeKinds[i]
                                    if (!nextKind) {
                                        nextKind = view.routeRoadKind(canvas, points[i - 1], points[i])
                                        routeKinds[i] = nextKind
                                    }
                                    if (nextKind !== kind) {
                                        if (kind)
                                            ctx.stroke()
                                        kind = nextKind
                                        ctx.beginPath()
                                        ctx.strokeStyle = "#245ab5"
                                        ctx.lineWidth = 0.7 * view.roadWidth(kind, resolution, pixel) * roadScale
                                        started = false
                                    }
                                }
                                if (!started)
                                    ctx.moveTo(prevX, prevY)
                                if (view.reliefVisible) {
                                    var previous = i === startIndex + 1 ? start : points[i - 1]
                                    var ax = previous[0], ay = previous[1]
                                    var bx = points[i][0], by = points[i][1]
                                    var steps = Math.min(64, Math.ceil(Math.sqrt(Math.pow(x - prevX, 2) + Math.pow(y - prevY, 2)) / 18))
                                    for (var step = 1; step < steps; step++) {
                                        var fraction = step / steps
                                        var middle = screenPoint(ax + (bx - ax) * fraction, ay + (by - ay) * fraction)
                                        ctx.lineTo(middle[0], middle[1])
                                    }
                                }
                                ctx.lineTo(x, y)
                                started = true
                                if (trafficColor) {
                                    var dx = x - prevX, dy = y - prevY
                                    var length = Math.sqrt(dx * dx + dy * dy)
                                    if (length > 0) {
                                        var part = Math.max(0, Math.min(1, ((width / 2 - prevX) * dx
                                                    + (height / 2 - prevY) * dy) / (length * length)))
                                        var mx = prevX + part * dx, my = prevY + part * dy
                                        var distance = Math.pow(mx - width / 2, 2) + Math.pow(my - height / 2, 2)
                                        if (distance < closest) {
                                            marker = [mx - 17 * pixel * dy / length, my + 17 * pixel * dx / length]
                                            closest = distance
                                        }
                                    }
                                }
                            } else {
                                started = false
                            }
                            prevX = x
                            prevY = y
                        }
                        if (!trafficColor) {
                            if (kind)
                                ctx.stroke()
                            return null
                        }
                        var middleIndex = Math.max(1, Math.floor(points.length / 2))
                        var eventRoad = view.routeRoadKind(canvas, points[middleIndex - 1], points[middleIndex])
                        var bandWidth = Math.max(12 * pixel, view.roadWidth(eventRoad, resolution, pixel) * 1.05)
                        ctx.strokeStyle = "#ffffff"
                        ctx.lineWidth = bandWidth + 2 * pixel
                        ctx.stroke()
                        ctx.strokeStyle = trafficColor
                        ctx.lineWidth = bandWidth
                        ctx.stroke()
                        return marker
                    }

                    function drawWarning(ctx, marker, pixel, color, symbol) {
                        ctx.save()
                        ctx.translate(marker[0], marker[1])
                        ctx.beginPath()
                        ctx.moveTo(0, -9 * pixel)
                        ctx.lineTo(9 * pixel, 7 * pixel)
                        ctx.lineTo(-9 * pixel, 7 * pixel)
                        ctx.closePath()
                        ctx.fillStyle = "white"
                        ctx.fill()
                        ctx.strokeStyle = color
                        ctx.lineWidth = 2 * pixel
                        ctx.stroke()
                        ctx.font = "bold " + Math.round(11 * pixel) + "px sans-serif"
                        ctx.textAlign = "center"
                        ctx.textBaseline = "middle"
                        ctx.fillStyle = "#171717"
                        ctx.fillText(symbol, 0, 2 * pixel)
                        ctx.restore()
                    }

                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        if (!view.displayedFrame) {
                            view.trafficMarkerHits = []
                            return
                        }
                        var pixel = Math.max(1, Math.min(2.2, view.width / 450))
                        if (cachedCanvas !== mapCanvas || cachedRoute !== view.routePath) {
                            cachedCanvas = mapCanvas
                            cachedRoute = view.routePath
                            routeKinds = []
                        }
                        var markers = []
                        for (var i = 0; i < view.trafficSections.length; ++i) {
                            var event = view.trafficSections[i]
                            var color = event.kind === "Baustelle" ? "#ad560c"
                                      : event.kind === "Sperrung" ? "#752251" : "#ce282d"
                            var symbol = event.kind === "Baustelle" ? "B"
                                       : event.kind === "Sperrung" ? "×"
                                       : event.kind === "Unfall" ? "U" : "!"
                            var marker = drawLine(ctx, event.path, pixel, color)
                            if (!marker && event.path.length === 1)
                                marker = screenPoint(event.path[0][0], event.path[0][1])
                            if (marker && view.hiddenPois.indexOf("traffic_pin") === -1)
                                markers.push({point: marker, color: color, symbol: symbol, event: event})
                        }
                        view.trafficMarkerHits = markers
                        drawLine(ctx, view.routePath, pixel, false, view.positionOnRoute)
                        for (var j = 0; j < markers.length; ++j)
                            drawWarning(ctx, markers[j].point, pixel, markers[j].color, markers[j].symbol)

                        if (view.destination) {
                            ctx.beginPath()
                            var to = screenPoint(view.destination[0], view.destination[1])
                            ctx.arc(to[0], to[1], 8 * pixel, 0, Math.PI * 2)
                            ctx.fillStyle = "#b13d4f"
                            ctx.fill()
                            ctx.lineWidth = 2 * pixel
                            ctx.strokeStyle = "#ffffff"
                            ctx.stroke()
                        }
                    }
                }
            }

            Repeater {
                id: mapPins
                model: view.planningMarkers
                Item {
                    id: routePin
                    property var world: modelData.world
                    property real angle: view.bearing * Math.PI / 180
                    property real cosine: Math.cos(angle)
                    property real sine: Math.sin(angle)
                    property real dx: (world[0] - view.viewX) / view.units
                    property real dy: (world[1] - view.viewY) / view.units
                    property var lift: view.reliefDisplacement(world[0], world[1], cosine, sine)
                    readonly property var cache: modelData.cache || null
                    readonly property bool geocache: !!cache
                    width: geocache ? 48 * 2.05 : 38
                    height: geocache ? width * 4 / 3 : width
                    x: (parent.width - width) / 2 + (dx * cosine + dy * sine + lift[0]) * view.gestureScale + view.shiftX
                    y: parent.height / 2 - (geocache ? height : height / 2)
                       + (-dx * sine + dy * cosine + lift[1]) * view.gestureScale + view.shiftY

                    Rectangle {
                        anchors.fill: parent
                        visible: !routePin.geocache
                        radius: width / 2
                        color: modelData.marker === "S" ? "#167549" : "#1d5ca6"
                        border.color: "#fff"
                        border.width: Math.max(2, view.cameraDensity)
                    }
                    Image {
                        anchors.fill: parent
                        visible: routePin.geocache
                        source: routePin.geocache ? Qt.resolvedUrl("poi-icons/geocache.png") : ""
                        smooth: true
                    }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: routePin.geocache ? parent.height * 0.29 - height / 2 : (parent.height - height) / 2
                        color: "#fff"
                        font.bold: true
                        font.pixelSize: routePin.width * (routePin.geocache ? 0.42 : 0.53)
                        text: modelData.marker
                    }
                }
            }

            Item {
                id: positionMarker
                visible: !!view.displayFix
                width: 18 * Math.max(1, Math.min(2.2, view.width / 450))
                height: width
                readonly property real cosine: Math.cos(view.bearing * Math.PI / 180)
                readonly property real sine: Math.sin(view.bearing * Math.PI / 180)
                readonly property var point: {
                    var fix = view.displayFix
                    if (!fix) return [0, 0]
                    var dx = (fix.x - view.viewX) / view.units
                    var dy = (fix.y - view.viewY) / view.units
                    var relief = view.reliefDisplacement(fix.x, fix.y, cosine, sine)
                    return [dx * cosine + dy * sine + relief[0], -dx * sine + dy * cosine + relief[1]]
                }
                x: (parent.width - width) / 2 + point[0] * view.gestureScale + view.shiftX
                y: (parent.height - height) / 2 + point[1] * view.gestureScale + view.shiftY

                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: "#0876d2"
                    border.color: "white"
                    border.width: Math.max(1, width / 9)
                    visible: !positionArrow.visible
                }
                Text {
                    id: positionArrow
                    anchors.centerIn: parent
                    visible: view.showPositionDirection && isFinite(view.deviceAzimuth)
                    text: "▲"
                    color: "#0876d2"
                    style: Text.Outline
                    styleColor: "white"
                    font.pixelSize: positionMarker.width * 1.6
                    rotation: view.deviceAzimuth - view.bearing
                }
            }
        }
    }

    Timer {
        id: labelRefresh
        interval: view.pinching || mapMouse.panning ? 64 : 32
        onTriggered: mapLabelsOverlay.requestPaint()
    }
    Timer { id: panPrefetch; interval: 32; onTriggered: view.panUpdated() }

    Canvas {
        id: mapLabelsOverlay
        objectName: "mapLabelsOverlay"
        property var poiHits: []
        anchors.fill: parent
        onImageLoaded: requestPaint()
        onAvailableChanged: if (available) requestPaint()
        Component.onCompleted: {
            loadImage(Qt.resolvedUrl("poi-icons/parking.png"))
            var parkingTypes = ["garage", "underground", "unknown"]
            parkingTypes.forEach(function(kind) {
                mapLabelsOverlay.loadImage(Qt.resolvedUrl("poi-icons/parking-" + kind + ".png"))
            })
            loadImage(Qt.resolvedUrl("poi-icons/fuel.png"))
            loadImage(Qt.resolvedUrl("poi-icons/dkv-badge.png"))
            var brands = ["agip", "aral", "eni", "esso"]
            brands.forEach(function(brand) {
                mapLabelsOverlay.loadImage(Qt.resolvedUrl("poi-icons/fuel-" + brand + "-map.png"))
            })
            loadImage(Qt.resolvedUrl("blitzer-pins/osm.png"))
            var colors = ["bc333d", "7f3ab1", "d47722", "2875ad"]
            colors.forEach(function(color) {
                mapLabelsOverlay.loadImage(Qt.resolvedUrl("blitzer-pins/" + color + ".png"))
            })
        }

        function roundMarker(ctx, x, y, radius, color) {
            ctx.beginPath()
            ctx.arc(x, y, radius, 0, 2 * Math.PI)
            ctx.fillStyle = color
            ctx.fill()
            ctx.lineWidth = Math.max(1, radius / 10)
            ctx.strokeStyle = "#fffdf8"
            ctx.stroke()
        }

        function drawOnlineCameras(ctx, scale) {
            var shown = []
            for (var i = 0; i < view.onlineCameras.length; ++i) {
                var entry = view.onlineCameras[i]
                var local = navigationOverlay.screenPoint(entry[0], entry[1])
                var p = navigationOverlay.mapToItem(mapLabelsOverlay, local[0], local[1])
                if (p.x < 0 || p.y < 0 || p.x > width || p.y > height)
                    continue
                if (shown.some(function(other) {
                    return Math.abs(p.x - other.x) + Math.abs(p.y - other.y) < view.cameraSpacing
                })) continue
                shown.push(p)
                var color = entry[6] ? entry[6].color : entry[3] ? "#a43339" : "#593289"
                var pin = entry[2] === "Blitzer.de" && entry[6]
                        ? Qt.resolvedUrl("blitzer-pins/" + color.slice(1) + ".png") : null
                var labelY = p.y
                var hasPin = pin && isImageLoaded(pin)
                var radius = hasPin ? view.blitzerPinRadius : view.cameraRadius
                if (hasPin) {
                    var pinHeight = radius * 64 / 24
                    ctx.drawImage(pin, p.x - radius, p.y - pinHeight, 2 * radius, pinHeight)
                    labelY -= view.cameraPinLabelOffset
                    ctx.fillStyle = "#172330"
                } else {
                    roundMarker(ctx, p.x, p.y, radius, color)
                    ctx.fillStyle = "white"
                }
                ctx.font = "bold " + (hasPin ? 31 : 25) + "px sans-serif"
                ctx.fillText(entry[6] ? entry[6].symbol : entry[5] === "police" ? "P" : entry[3] ? "M" : "L",
                             p.x, labelY)
            }
        }

        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            var canvas = view.visibleCanvas
            if (!canvas || !view.displayedFrame) {
                poiHits = []
                return
            }
            var hits = []
            var scale = view.cameraDensity
            var candidates = []
            var shields = []
            var occupied = []
            var roads = Object.create(null)
            ctx.textAlign = "center"
            ctx.textBaseline = "middle"
            for (var i = 0; i < canvas.labels.length; i++) {
                var label = canvas.labels[i]
                var point = canvas.mapToItem(mapLabelsOverlay, label.x, label.y)
                if (point.x < 0 || point.y < 0 || point.x > width || point.y > height)
                    continue
                candidates.push({label: label, point: point})
                if (label.ref) {
                    var dx = point.x - width / 2, dy = point.y - height / 2
                    shields.push({label: label, point: point, distance: dx * dx + dy * dy})
                }
            }

            function reserve(x, y, halfWidth, halfHeight) {
                if (x - halfWidth < 0 || x + halfWidth > width || y - halfHeight < 0 || y + halfHeight > height
                        || occupied.some(function(box) {
                            return Math.abs(box[0] - x) < box[2] + halfWidth
                                && Math.abs(box[1] - y) < box[3] + halfHeight
                        })) return false
                occupied.push([x, y, halfWidth, halfHeight])
                return true
            }

            shields.sort(function(a, b) { return a.distance - b.distance })
            var references = Object.create(null)
            var shownShields = 0
            ctx.font = "bold " + Math.round(14 * scale) + "px sans-serif"
            for (var j = 0; j < shields.length && shownShields < 2; j++) {
                var shield = shields[j], ref = shield.label.ref
                if (references[ref]) continue
                var w = view.measureLabel(ctx, ctx.font, ref) + 10 * scale
                var h = 19 * scale
                var x = shield.point.x, y = shield.point.y
                if (!reserve(x, y, w / 2 + 3 * scale, h / 2 + 3 * scale)) continue
                references[ref] = true
                shownShields++
                ctx.fillStyle = shield.label.motorway ? "#1556a6" : "#ffd53b"
                ctx.fillRect(x - w / 2, y - h / 2, w, h)
                ctx.lineWidth = scale
                ctx.strokeStyle = shield.label.motorway ? "#fffaf0" : "#574520"
                ctx.strokeRect(x - w / 2, y - h / 2, w, h)
                ctx.fillStyle = shield.label.motorway ? "white" : "#252a32"
                ctx.fillText(ref, x, y)
            }

            for (var k = 0; k < candidates.length; k++) {
                var candidate = candidates[k]
                var item = candidate.label
                var showDkv = view.hiddenPois.indexOf("dkv") === -1
                if (!item.showName || view.hiddenPois.indexOf(item.kind) !== -1
                        || (item.kind === "parking" && view.hiddenPois.indexOf("parking_" + item.parkingType) !== -1)
                        || (!showDkv && item.fuel && item.fuel.dkv_only))
                    continue
                var px = candidate.point.x, py = candidate.point.y
                var camera = item.kind === "camera"
                var labelY = camera ? py - view.osmPinHeight * 0.69 : py
                var angle = 0
                if (item.road) {
                    var along = canvas.mapToItem(mapLabelsOverlay, item.x + Math.cos(item.angle) * 24,
                                                 item.y + Math.sin(item.angle) * 24)
                    angle = Math.atan2(along.y - py, along.x - px)
                    if (angle > Math.PI / 2) angle -= Math.PI
                    if (angle < -Math.PI / 2) angle += Math.PI
                    var prior = roads[item.label]
                    if (prior && Math.abs(prior[0] - px) + Math.abs(prior[1] - py) < 120 * scale)
                        continue
                }
                var font = (item.road || item.color || item.kind === "place" ? "bold " : "")
                           + item.fontSize + "px sans-serif"
                var iconSize = camera ? view.osmPinWidth
                             : item.kind === "fuel" || item.kind === "parking" ? view.poiDiameter : 70
                if (camera) font = "bold 25px sans-serif"
                else if (item.color) font = "bold 36px sans-serif"
                var hasDkv = showDkv && item.fuel && item.fuel.dkv
                var textWidth = hasDkv ? iconSize + 55 : item.color || camera ? iconSize
                              : view.measureLabel(ctx, font, item.label) + 8 * scale
                var textHeight = camera ? view.osmPinHeight
                               : item.color ? iconSize : item.fontSize + 4 * scale
                var halfWidth = (Math.abs(Math.cos(angle)) * textWidth + Math.abs(Math.sin(angle)) * textHeight) / 2
                var halfHeight = (Math.abs(Math.sin(angle)) * textWidth + Math.abs(Math.cos(angle)) * textHeight) / 2
                if (!reserve(px, labelY, halfWidth, halfHeight)) continue
                if (item.road) roads[item.label] = [px, py]
                if (item.color) {
                    var detail = {kind: item.kind, name: item.name, world: view.locationAtScreen(px, py)}
                    if (item.info && typeof item.info === "object") {
                        Object.keys(item.info).forEach(function(key) { detail[key] = item.info[key] })
                    }
                    hits.push({x: px, y: labelY, halfWidth: halfWidth, halfHeight: halfHeight, poi: detail})
                }
                var fuelLogo = item.fuel && item.fuel.fuel_logo
                var sign = item.kind === "parking"
                         ? Qt.resolvedUrl(item.parkingType === "surface" ? "poi-icons/parking.png"
                                          : "poi-icons/parking-" + item.parkingType + ".png")
                         : item.kind === "fuel"
                         ? Qt.resolvedUrl(fuelLogo ? "poi-icons/fuel-" + fuelLogo + "-map.png" : "poi-icons/fuel.png")
                         : camera ? Qt.resolvedUrl("blitzer-pins/osm.png") : null
                if (sign && isImageLoaded(sign)) {
                    if (camera)
                        ctx.drawImage(sign, px - view.osmPinWidth / 2, py - view.osmPinHeight, view.osmPinWidth, view.osmPinHeight)
                    else {
                        ctx.drawImage(sign, px - iconSize / 2, py - iconSize / 2, iconSize, iconSize)
                        if (showDkv && item.fuel && item.fuel.dkv) {
                            var badge = Qt.resolvedUrl("poi-icons/dkv-badge.png")
                            if (isImageLoaded(badge))
                                ctx.drawImage(badge, px + 10, py - 43, 52, 31)
                        }
                        continue
                    }
                } else if (item.color) {
                    roundMarker(ctx, px, labelY, iconSize / 2, item.color)
                }
                ctx.save()
                ctx.font = font
                ctx.translate(px, labelY)
                ctx.rotate(angle)
                if (!item.color) {
                    ctx.lineWidth = (item.road ? 3.5 : 3) * scale
                    ctx.strokeStyle = "#fffdf8"
                    ctx.strokeText(item.label, 0, 0)
                }
                ctx.fillStyle = item.color ? "#fffdf8" : item.number ? "#403a32" : "#1d2730"
                ctx.fillText(item.label, 0, 0)
                ctx.restore()
            }
            drawOnlineCameras(ctx, scale)
            poiHits = hits
        }
    }

    Rectangle {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: view.height * (0.08 + 0.19 * view.horizonAmount)
        opacity: view.horizonAmount
        visible: opacity > 0
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#b3d6e8" }
            GradientStop { position: 0.44; color: "#e5edf0" }
            GradientStop { position: 1.0; color: "#00e5edf0" }
        }
    }

    function cachePinAt(x, y) {
        for (var i = mapPins.count - 1; i >= 0; i--) {
            var pin = mapPins.itemAt(i)
            if (!pin || !pin.cache || !pin.visible)
                continue
            var point = pin.mapFromItem(view, x, y)
            if (point.x >= 0 && point.x <= pin.width && point.y >= 0 && point.y <= pin.height)
                return pin.cache
        }
        return null
    }

    function poiAt(x, y) {
        var hits = mapLabelsOverlay.poiHits
        for (var i = hits.length - 1; i >= 0; i--) {
            var hit = hits[i]
            if (Math.abs(x - hit.x) <= hit.halfWidth && Math.abs(y - hit.y) <= hit.halfHeight)
                return hit.poi
        }
        return null
    }

    function cameraAt(x, y) {
        if (!displayedFrame)
            return null
        var nearest = Infinity
        var selected = null
        var shown = []
        for (var i = 0; i < onlineCameras.length; i++) {
            var entry = onlineCameras[i]
            var point = navigationOverlay.screenPoint(entry[0], entry[1])
            if (point[0] < 0 || point[0] > navigationOverlay.width
                    || point[1] < 0 || point[1] > navigationOverlay.height)
                continue
            if (shown.some(function(other) {
                return Math.abs(point[0] - other[0]) + Math.abs(point[1] - other[1]) < view.cameraSpacing
            })) continue
            shown.push(point)
            var onScreen = navigationOverlay.mapToItem(view, point[0], point[1])
            var dx = x - onScreen.x, dy = y - onScreen.y
            var distance = dx * dx + dy * dy
            var pin = entry[2] === "Blitzer.de" && entry[6]
            var radius = Math.max(cameraTapDiameter / 2, pin ? blitzerPinRadius : cameraRadius)
            if (pin) {
                var headDx = x - onScreen.x, headDy = y - (onScreen.y - cameraPinLabelOffset)
                distance = Math.min(distance, headDx * headDx + headDy * headDy)
            }
            if (distance <= radius * radius && distance < nearest) {
                selected = entry
                nearest = distance
            }
        }
        return selected
    }

    PinchArea {
        anchors.fill: parent
        onPinchStarted: view.startPinch()
        onPinchUpdated: view.updatePinch(pinch.startCenter, pinch.center, pinch.scale, pinch.rotation)
        onPinchFinished: view.finishPinch()

        MouseArea {
            id: mapMouse
            anchors.fill: parent
            property real startX
            property real startY
            property bool panning: false
            onPressed: {
                startX = mouse.x
                startY = mouse.y
                panning = false
            }
            onPositionChanged: {
                if (pressed && !view.pinching) {
                    var from = view.unprojectScreen(startX - width / 2, startY - height / 2)
                    var to = view.unprojectScreen(mouse.x - width / 2, mouse.y - height / 2)
                    if (!panning && (Math.abs(mouse.x - startX) + Math.abs(mouse.y - startY) > 4)) {
                        panning = true
                        view.manualViewport()
                        view.stopZoomAtCurrentScale()
                    }
                    if (panning) {
                        view.shiftX = to[0] - from[0]
                        view.shiftY = to[1] - from[1]
                        // Move the existing frame immediately. Coalesce coverage checks.
                        panPrefetch.start()
                    }
                }
            }
            onReleased: {
                panPrefetch.stop()
                if (!view.pinching && panning) {
                    var x = view.previewX, y = view.previewY
                    view.shiftX = 0
                    view.shiftY = 0
                    view.centerX = x
                    view.centerY = y
                    view.instantZoom = false
                    view.panUpdated()
                } else if (!view.pinching && view.planOnMap) {
                    var location = view.locationAtScreen(mouse.x, mouse.y)
                    view.plannerPointSelected(location[0], location[1])
                } else if (!view.pinching) {
                    var cache = view.cachePinAt(mouse.x, mouse.y)
                    if (cache) {
                        view.cachePinSelected(cache)
                    } else {
                        var camera = view.cameraAt(mouse.x, mouse.y)
                        if (camera) {
                            view.mobileCameraSelected(camera)
                        } else {
                            var traffic = null
                            for (var index = 0; index < view.trafficMarkerHits.length; index++) {
                                var hit = view.trafficMarkerHits[index]
                                var center = navigationOverlay.mapToItem(view, hit.point[0], hit.point[1])
                                if (Math.abs(center.x - mouse.x) <= 23 && Math.abs(center.y - mouse.y) <= 23) {
                                    traffic = hit
                                    break
                                }
                            }
                            if (traffic) {
                                var event = traffic.event
                                var location = event.path[Math.floor(event.path.length / 2)]
                                view.mobileCameraSelected([location[0], location[1], "TomTom", false, "", "",
                                    {label: event.kind, reportKind: ({"Stau": "traffic_jam", "Baustelle": "roadworks",
                                        "Sperrung": "closure", "Unfall": "accident"})[event.kind] || ""}])
                            } else {
                                var poi = view.poiAt(mouse.x, mouse.y)
                                if (poi) view.poiSelected(poi)
                            }
                        }
                    }
                }
                panning = false
                labelRefresh.restart()
            }
            onCanceled: {
                panPrefetch.stop()
                panning = false
                labelRefresh.restart()
                if (!view.pinching) {
                    view.shiftX = 0
                    view.shiftY = 0
                    view.instantZoom = false
                    view.panUpdated()
                }
            }
            onWheel: {
                var delta = wheel.angleDelta.y
                if (delta)
                    view.zoomAt(wheel.x, wheel.y, delta / 240)
            }
        }
    }
}
