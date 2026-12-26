import QtQuick 2.3

PinchArea {
    id: area
    property var map
    readonly property bool moving: pan.moving || pinch.active
    property string pinchMode: ""
    property real startZoom
    property real pendingBearing
    property real appliedBearing
    property real startBearing
    property real previousRotation: 0
    property real accumulatedRotation: 0
    signal clicked(var mouse)
    signal rotated(real angle)

    function beginPinch() {
        pan.cancelFlick()
        map.pauseFollowing()
        startZoom = map.zoomLevel
        startBearing = map.bearing
        pendingBearing = startBearing
        appliedBearing = startBearing
        previousRotation = 0
        accumulatedRotation = 0
        pinchMode = ""
    }

    function updatePinch(scale, rotation, center) {
        if (!isFinite(scale) || scale <= 0 || !isFinite(rotation))
            return
        // The finger axis looks identical when the two touch points swap.
        // Resolve that ambiguity against the previous event.
        var change = ((rotation - previousRotation) % 180 + 270) % 180 - 90
        previousRotation = rotation
        accumulatedRotation += change
        var delta = Math.log(scale) / Math.LN2
        if (!pinchMode) {
            if (Math.abs(accumulatedRotation) >= 8 && Math.abs(delta) < 0.12)
                pinchMode = "rotate"
            else if (Math.abs(delta) >= 0.075)
                pinchMode = "zoom"
        }
        if (pinchMode === "rotate") {
            pendingBearing = ((startBearing - accumulatedRotation) % 360 + 360) % 360
            rotationFrame.start()
        } else if (pinchMode === "zoom") {
            var target = Math.max(map.minimumZoomLevel, Math.min(map.maximumZoomLevel, startZoom + delta))
            if (Math.abs(target - map.zoomLevel) > 0.001)
                map.setZoomLevel(target, center)
        }
    }

    function applyRotation() {
        if (pinchMode !== "rotate" || pendingBearing === appliedBearing)
            return
        appliedBearing = pendingBearing
        rotated(appliedBearing)
    }

    function finishPinch() {
        rotationFrame.stop()
        applyRotation()
        pinchMode = ""
    }

    Timer { id: rotationFrame; interval: 32; onTriggered: area.applyRotation() }

    onPinchStarted: beginPinch()
    onPinchUpdated: updatePinch(pinch.scale, pinch.rotation, pinch.center)
    onPinchFinished: finishPinch()

    Flickable {
        id: pan
        anchors.fill: parent
        contentWidth: width * 40
        contentHeight: height * 40
        boundsBehavior: Flickable.StopAtBounds
        property real lastX: contentX
        property real lastY: contentY

        function recenter() {
            contentX = (contentWidth - width) / 2
            contentY = (contentHeight - height) / 2
        }

        function moveCamera() {
            var dx = lastX - contentX
            var dy = lastY - contentY
            lastX = contentX
            lastY = contentY
            if (moving && !area.pinch.active && (dx || dy))
                area.map.pan(dx, dy)
        }

        Component.onCompleted: recenter()
        onMovementEnded: recenter()
        onContentXChanged: moveCamera()
        onContentYChanged: moveCamera()

        MouseArea {
            x: pan.contentX
            y: pan.contentY
            width: pan.width
            height: pan.height
            onClicked: area.clicked(mouse)
            onWheel: if (wheel.angleDelta.y)
                area.map.zoomManually(wheel.angleDelta.y / 600, Qt.point(wheel.x, wheel.y))
        }
    }
}
