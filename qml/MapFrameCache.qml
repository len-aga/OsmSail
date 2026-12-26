import QtQuick 2.0

QtObject {
    property var entries: []
    property int points: 0

    function needsCoverage(frame, x, y, viewWidth, viewHeight, fraction) {
        var units = 2147483648 / (256 * Math.pow(2, frame.zoom))
        var marginX = Math.max(0, frame.width - viewWidth) * fraction * units
        var marginY = Math.max(0, frame.height - viewHeight) * fraction * units
        return Math.abs(x - frame.x) > marginX || Math.abs(y - frame.y) > marginY
    }

    function lookAhead(frame, previous, viewWidth, viewHeight) {
        if (!previous || previous.zoom !== frame.zoom || previous.tilted !== frame.tilted
                || previous.width !== frame.width || previous.height !== frame.height
                || previous.details !== frame.details || previous.contours !== frame.contours
                || previous.hillshade !== frame.hillshade)
            return
        var units = 2147483648 / (256 * Math.pow(2, frame.zoom))
        var dx = frame.x - previous.requestX
        var dy = frame.y - previous.requestY
        var distance = Math.sqrt(dx * dx + dy * dy)
        if (!isFinite(distance) || distance < 8 * units || distance > Math.min(frame.width, frame.height) * units)
            return
        // Keep enough coverage around the actual viewport even after rounding to the frame grid.
        frame.x += dx / distance * Math.max(0, frame.width - viewWidth) * 0.22 * units
        frame.y += dy / distance * Math.max(0, frame.height - viewHeight) * 0.22 * units
    }

    function align(frame, viewWidth, viewHeight) {
        var units = 2147483648 / (256 * Math.pow(2, frame.zoom))
        var stepX = (frame.width - viewWidth) * 0.4 * units
        var stepY = (frame.height - viewHeight) * 0.4 * units
        if (stepX > 0) frame.x = Math.round(frame.x / stepX) * stepX
        if (stepY > 0) frame.y = Math.round(frame.y / stepY) * stepY
        return [frame.x, frame.y, frame.zoom, frame.width, frame.height, frame.details,
                !!frame.tilted, !!frame.contours, !!frame.hillshade].join("/")
    }

    function get(key) {
        for (var i = 0; i < entries.length; ++i) {
            var entry = entries[i]
            if (entry.key !== key) continue
            entries.splice(i, 1)
            if (Date.now() - entry.time > 60000) {
                points -= entry.points
                return null
            }
            entries.push(entry)
            return entry
        }
        return null
    }

    function put(key, frame, result) {
        if (!result.features.length || result.limited) return
        var count = 0
        for (var i = 0; i < result.features.length; ++i)
            count += result.features[i][1].length / 2
        var terrain = result.terrain
        if (terrain) {
            if (terrain.relief) count += terrain.relief.heights.length
            for (var j = 0; j < terrain.contours.length; ++j)
                count += terrain.contours[j][2].length / 2
            for (var k = 0; k < terrain.shade.length; ++k)
                count += terrain.shade[k][1].length / 3
        }
        if (count > 160000) return
        while (entries.length >= 4 || points + count > 160000)
            points -= entries.shift().points
        entries.push({key: key, frame: frame, result: result, points: count, time: Date.now()})
        points += count
    }

    function clear() {
        entries = []
        points = 0
    }
}
