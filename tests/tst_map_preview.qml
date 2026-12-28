import QtQuick 2.3
import QtTest 1.2
import "../qml"
Item {
 id: fixture
 width: 400; height: 600
 MapPreview { id: map; anchors.fill: parent }
 Component {
  id: routeMap
  MapPreview { anchors.fill: parent }
 }
 MapFrameCache { id: frameCache }
 SignalSpy { id: cacheTaps; target: map; signalName: "cachePinSelected" }
 TestCase {
  name: "SmoothMap"
  when: windowShown
  function test_maplibre_pinch_locks_zoom_or_rotation() {
   var camera = {zoomLevel: 16, minimumZoomLevel: 8, maximumZoomLevel: 20, bearing: 0,
                 pauseFollowing: function() {}, setZoomLevel: function(level) { this.zoomLevel = level }}
   var gestures = Qt.createQmlObject('import QtQuick 2.3; import "../qml"; MapLibreGestureArea {}',
                                     fixture, "MapLibreGestureTest")
   gestures.map = camera
   var angle = null
   gestures.rotated.connect(function(value) { angle = value })
   gestures.beginPinch()
   gestures.updatePinch(1.02, 6, Qt.point(100, 100))
   compare(camera.zoomLevel, 16)
   compare(angle, null)
   gestures.updatePinch(1.20, 6, Qt.point(100, 100))
   verify(camera.zoomLevel > 16)
   gestures.updatePinch(1.30, 25, Qt.point(100, 100))
   compare(angle, null)
   var before = camera.zoomLevel
   gestures.beginPinch()
   gestures.updatePinch(1.015, 8, Qt.point(100, 100))
   tryCompare(gestures, "appliedBearing", 352)
   compare(angle, 352)
   gestures.updatePinch(1.015, 188, Qt.point(100, 100))
   gestures.applyRotation()
   compare(angle, 352)
   gestures.updatePinch(1.30, 205, Qt.point(100, 100))
   compare(camera.zoomLevel, before)
   compare(angle, 352)
   gestures.finishPinch()
   compare(angle, 335)
   gestures.destroy()
  }
  function test_cache_pin_can_be_tapped_through_map_gestures() {
   var entry = {code: "OC123"}
   map.planningMarkers = [{world: [map.viewX, map.viewY], marker: "C", cache: entry}]
   cacheTaps.clear()
   tryVerify(function() { return map.cachePinAt(map.width / 2, map.height / 2 - 20) !== null })
   mouseClick(map, map.width / 2, map.height / 2 - 20)
   compare(cacheTaps.count, 1)
   compare(cacheTaps.signalArguments[0][0].code, entry.code)
   mouseClick(map, map.width / 2 + 90, map.height / 2 - 20)
   compare(cacheTaps.count, 1)
   map.tilted = true
   tryVerify(function() { return map.cachePinAt(map.width / 2, map.height / 2 - 20) !== null })
   mouseClick(map, map.width / 2, map.height / 2 - 20)
   compare(cacheTaps.count, 2)
   map.tilted = false
   map.planningMarkers = []
  }
  function test_center_zoom_suspends_autozoom_at_the_visible_scale() {
   var map = createTemporaryObject(routeMap, fixture, {automaticZoom: true, zoom: 16, targetZoom: 17})
   verify(map)
   var paused = false
   map.manualViewport.connect(function() {
    paused = true
    map.automaticZoom = false
   })
   map.zoomAt(map.width / 2, map.height / 2, 0.5)
   verify(paused)
   compare(map.targetZoom, 16.5)
  }
  function test_two_finger_rotation_preserves_the_anchor_and_keeps_the_bearing() {
   var map = createTemporaryObject(routeMap, fixture)
   verify(map)
   map.bearing = Qt.binding(function() { return isFinite(map.rotationOverride) ? map.rotationOverride : 20 })
   var start = Qt.point(120, 230)
   var end = Qt.point(130, 245)
   var anchor = map.locationAtScreen(start.x, start.y)
   map.startPinch()
   map.updatePinch(start, start, 1, 2)
   compare(map.bearing, 20)
   map.updatePinch(start, start, 1.01, 8)
   compare(map.bearing, 12)
   map.updatePinch(start, start, 1.01, 188)
   compare(map.bearing, 12)
   map.updatePinch(start, end, 1.25, 230)
   compare(map.bearing, 330)
   compare(map.gestureScale, 1)
   var during = map.locationAtScreen(end.x, end.y)
   fuzzyCompare(during[0], anchor[0], 0.01)
   fuzzyCompare(during[1], anchor[1], 0.01)
   map.finishPinch()
   compare(map.bearing, 330)
   var after = map.locationAtScreen(end.x, end.y)
   fuzzyCompare(after[0], anchor[0], 0.01)
   fuzzyCompare(after[1], anchor[1], 0.01)
  }
  function test_pan_reuses_nearby_frame_and_bounds_the_cache() {
   frameCache.clear()
   var base={x:1000000,y:1000000,zoom:17,width:800,height:1000,details:false}
   var key=frameCache.align(base,400,600)
   var nearby={x:base.x+100,y:base.y+100,zoom:17,width:800,height:1000,details:false}
   compare(frameCache.align(nearby,400,600),key)
   nearby.tilted=true
   verify(frameCache.align(nearby,400,600)!==key)
   nearby.tilted=false
   nearby.contours=true
   verify(frameCache.align(nearby,400,600)!==key)
   var result={features:[["main",[0,0,1,1],""]],limited:false}
   frameCache.put(key,base,result)
   compare(frameCache.get(key).frame,base)
   compare(frameCache.points,2)
   for (var i=0;i<5;i++) frameCache.put("other"+i,base,result)
   compare(frameCache.entries.length,4)
   compare(frameCache.get(key),null)
   frameCache.clear()
   compare(frameCache.points,0)
  }
  function test_lookahead_covers_viewport_in_both_directions() {
   var previous={requestX:1000000,requestY:1000000,zoom:17,width:800,height:1000,tilted:true}
   var right={x:1006400,y:1000000,zoom:17,width:800,height:1000,tilted:true}
   var left={x:993600,y:1000000,zoom:17,width:800,height:1000,tilted:true}
   frameCache.lookAhead(right,previous,400,600)
   frameCache.lookAhead(left,previous,400,600)
   verify(right.x>1006400)
   verify(left.x<993600)
   compare(right.y,1000000)
   frameCache.align(right,400,600)
   frameCache.align(left,400,600)
   verify(!frameCache.needsCoverage(right,1006400,1000000,400,600,0.5))
   verify(!frameCache.needsCoverage(left,993600,1000000,400,600,0.5))
   verify(frameCache.needsCoverage(right,993600,1000000,400,600,0.5))
   var changedZoom={x:1006400,y:1000000,zoom:18,width:800,height:1000,tilted:true}
   frameCache.lookAhead(changedZoom,previous,400,600)
   compare(changedZoom.x,1006400)
  }
  function test_label_measurements_are_reused_and_bounded() {
   var map = createTemporaryObject(routeMap, fixture)
   var calls = 0
   var context = {font: "", measureText: function(label) { calls++; return {width: label.length * 5} }}
   compare(map.measureLabel(context, "12px sans-serif", "Teststraße"), 50)
   compare(map.measureLabel(context, "12px sans-serif", "Teststraße"), 50)
   compare(calls, 1)
   map.measureLabel(context, "bold 12px sans-serif", "Teststraße")
   compare(calls, 2)
   for (var i=0;i<2049;i++) map.measureLabel(context, "12px sans-serif", "Name " + i)
   verify(map.labelWidthCount < 2048)
  }
  function test_recent_frame_reuses_its_canvas_until_visual_options_change() {
   var map = createTemporaryObject(routeMap, fixture)
   // The synthetic frames below are always at zoom 17, independent of screen density.
   map.targetZoom = 17
   map.instantZoom = true
   var first = {x:map.centerX,y:map.centerY,zoom:17,width:700,height:900}
   var second = {x:first.x+1000,y:first.y,zoom:17,width:700,height:900}
   var firstFeatures = [["road",[0.1,0.5,0.9,0.5],"Erste Straße"]]
   var secondFeatures = [["road",[0.2,0.5,0.8,0.5],"Zweite Straße"]]
   var starts = 0
   map.paintingCanvasChanged.connect(function(){ if (map.paintingCanvas) starts++ })
   map.frame = first
   map.features = firstFeatures
   tryVerify(function(){return map.displayedFrame===first})
   var firstCanvas = map.visibleCanvas
   map.frame = second
   map.features = secondFeatures
   tryVerify(function(){return map.displayedFrame===second})
   var before = starts
   map.frame = first
   map.features = firstFeatures
   tryVerify(function(){return map.displayedFrame===first})
   compare(map.visibleCanvas,firstCanvas)
   compare(starts,before)
   map.showCameras = !map.showCameras
   tryVerify(function(){return starts>before && map.paintingCanvas===null})
   verify(map.visibleCanvas!==firstCanvas)
  }
  function test_3d_texture_is_reused_and_invalidated_by_tilt_and_bearing() {
   var map = createTemporaryObject(routeMap, fixture)
   // The synthetic frames below are always at zoom 17, independent of screen density.
   map.targetZoom = 17
   map.instantZoom = true
   map.tilted = true
   var grid = {columns:2,rows:2,left:0,top:0,dx:1,dy:1,base:0,heights:[0,0,20,20]}
   var terrain = {relief:grid,cell:[1,1],shade:[],contours:[]}
   var first = {x:map.centerX,y:map.centerY,zoom:17,width:700,height:900,tilted:true,terrain:terrain}
   var second = {x:first.x+1000,y:first.y,zoom:17,width:700,height:900,tilted:true,terrain:terrain}
   var features = [["main",[0.1,0.5,0.9,0.5],"Erste Straße"]]
   var starts = 0
   map.paintingCanvasChanged.connect(function(){ if (map.paintingCanvas) starts++ })
   map.frame = first
   map.features = features
   tryVerify(function(){return map.visibleCanvas && map.visibleCanvas.drawSourceFrame===first})
   var firstCanvas = map.visibleCanvas
   var firstSamples = map.cachedTerrainSamples(first,features)
   verify(!!firstSamples)
   map.frame = second
   tryVerify(function(){return map.visibleCanvas.drawSourceFrame===second})
   var before = starts
   map.frame = first
   tryVerify(function(){return map.visibleCanvas===firstCanvas})
   compare(starts,before)
   map.bearing += 20
   tryVerify(function(){return starts>before && map.paintingCanvas===null})
   compare(map.visibleCanvas.drawBearing,map.bearing)
   verify(map.cachedTerrainSamples(first,features)===firstSamples)
   var expected=map.drapeGeometry(map.visibleCanvas,features[0][1],true)
   var reprojected=map.projectSamples(map.visibleCanvas,firstSamples[0])
   compare(reprojected.length,expected.length)
   for (var i=0;i<expected.length;i++)
    fuzzyCompare(reprojected[i],expected[i],0.000001)
   before=starts
   map.tiltAngle += 5
   tryVerify(function(){return starts>before && map.paintingCanvas===null})
   compare(map.visibleCanvas.drawTiltAngle,map.tiltAngle)
  }
  function test_rendered_2d_tiles_survive_pan_and_keep_overlay_labels() {
   var map = createTemporaryObject(routeMap, fixture)
   map.useRenderedTiles = true
   // The synthetic frames below are always at zoom 17, independent of screen density.
   map.targetZoom = 17
   map.instantZoom = true
   var units = map.units
   var x = Math.floor(map.centerX / (units * 256)) * units * 256
   var y = Math.floor(map.centerY / (units * 256)) * units * 256
   var first = {x:x,y:y,zoom:17,width:1024,height:1024,sourceTag:"test"}
   var second = {x:x+256*units,y:y,zoom:17,width:1024,height:1024,sourceTag:"test"}
   map.centerX = x
   map.centerY = y
   var firstFeatures = [["main",[0,0.5,1,0.5],"Teststraße","main"]]
   map.frame = first
   map.features = firstFeatures
   tryVerify(function(){return map.displayedFrame===first},5000)
   var before = map.tilePaintCount
   var tiles = map.visibleCanvas.drawTiles.slice()
   verify(tiles.length>0)
   verify(map.visibleCanvas.labels.some(function(label) { return label.road && label.label === "Teststraße" }))
   map.centerX=second.x
   map.frame=second
   map.features=[["main",[-0.25,0.5,0.75,0.5],"Teststraße","main"]]
   tryVerify(function(){return map.displayedFrame===second},5000)
   verify(map.visibleCanvas.drawTiles.some(function(tile){return tiles.indexOf(tile)>=0}))
   verify(map.tilePaintCount-before<map.visibleCanvas.drawTiles.length)
   verify(map.visibleCanvas.labels.some(function(label) { return label.road && label.label === "Teststraße" }))
   var after = map.tilePaintCount
   map.centerX = first.x
   map.frame = first
   map.features = firstFeatures
   tryVerify(function(){return map.displayedFrame===first},5000)
   compare(map.tilePaintCount,after)
   var replacement = {x:x,y:y,zoom:17,width:1024,height:1024,sourceTag:"another map"}
   map.frame = replacement
   tryVerify(function(){return map.displayedFrame===replacement},5000)
   verify(map.tilePaintCount>after)
  }
  function test_automatic_zoom_keeps_a_20_metre_scale() {
   var scalePixels=100
   var zoom=map.zoomForScale(map.centerY,scalePixels,20)
   fuzzyCompare(map.groundResolution(zoom,map.centerY)*scalePixels,20,0.001)
   var far=map.zoomForScale(map.centerY,scalePixels,50)
   fuzzyCompare(map.groundResolution(far,map.centerY)*scalePixels,50,0.001)
   verify(far<zoom)
  }
  function test_route_width_match_prefers_the_parallel_road() {
   var x=map.centerX, y=map.centerY
   var canvas={width:400,height:600,roadCells:null,drawFrame:{x:x,y:y,zoom:17},
    drawFeatures:[["main",[0.5,0.2,0.5,0.8],"", "motorway"],["road",[0.2,0.5,0.8,0.5],""]]}
   compare(map.routeRoadKind(canvas,[x-100,y],[x+100,y]),"road")
   compare(map.routeRoadKind(canvas,[x,y-100],[x,y+100]),"motorway")
  }
  function test_road_name_is_drawn_above_route() {
   var map=createTemporaryObject(routeMap,fixture)
   map.instantZoom=true; map.targetZoom=18; map.bearing=0; map.tilted=false
   var x=map.centerX, y=map.centerY, width=520
   var points=[0.1,0.5,0.9,0.5]
   map.features=[["main",points,""]]
   map.frame={x:x,y:y,zoom:18,width:width,height:790}
   tryVerify(function(){return map.displayedFrame===map.frame})
   map.routePath=[[x-0.4*width*map.units,y],[x+0.4*width*map.units,y]]
   var overlay=findChild(map,"navigationOverlay")
   var context=overlay.getContext("2d")
   function alpha(px) {
    var point=overlay.mapFromItem(map,px,300)
    return context.getImageData(Math.round(point.x),Math.round(point.y),1,1).data[3]
   }
   tryVerify(function(){return alpha(200)===255})
   map.features=[["main",points,"Teststraße"]]
   tryVerify(function(){return map.visibleCanvas.labels.length===1})
   var labels=findChild(map,"mapLabelsOverlay")
   var labelContext=labels.getContext("2d")
   tryVerify(function(){
    if (alpha(115)!==255)
     return false
    for (var px=175; px<225; px++) {
     if (labelContext.getImageData(px,300,1,1).data[3]===255)
      return true
    }
    return false
   })
   map.bearing=180
   tryVerify(function(){
    var pixels=labelContext.getImageData(175,294,50,12).data
    for (var index=3; index<pixels.length; index+=4) {
     if (pixels[index]===255)
      return true
    }
    return false
   })
  }
  function test_follow_position_uses_same_screen_height_in_2d_and_3d() {
   var position={x:map.centerX,y:map.centerY}
   var screenY=185
   var targetUnits=map.units
   map.tilted=false
   var flat=map.followOffset(position,screenY,0,targetUnits)
   fuzzyCompare(flat[1]/targetUnits,screenY,0.001)
   map.tilted=true
   var tilted=map.followOffset(position,screenY,0,targetUnits)
   var projectedY=tilted[1]/targetUnits
   fuzzyCompare(projectedY*map.tiltScale/(1-map.tiltDepth*projectedY),screenY,0.001)
   map.tilted=false
  }
  function test_road_width_follows_map_scale() {
   var overview = map.groundResolution(12, map.centerY)
   var streetZoom = map.groundResolution(18, map.centerY)
   var closeZoom = map.groundResolution(19, map.centerY)
   compare(map.roadWidth("road", overview, 1), 2.5)
   fuzzyCompare(map.roadWidth("road", closeZoom, 1), 2 * map.roadWidth("road", streetZoom, 1), 0.001)
   verify(map.roadWidth("motorway", closeZoom, 1) > map.roadWidth("main", closeZoom, 1))
   verify(map.roadWidth("main", closeZoom, 1) > map.roadWidth("road", closeZoom, 1))
  }
  function test_pinch_release_keeps_the_same_map_point_under_the_fingers(){
   map.instantZoom=true; map.targetZoom=17; map.bearing=38
   map.frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   tryVerify(function(){return map.displayedFrame && map.displayedFrame.zoom===17})
   var canvas=map.visibleCanvas
   var start=Qt.point(145,260), finish=Qt.point(170,285)
   var point=canvas.mapFromItem(map,start.x,start.y)
   map.startPinch()
   map.updatePinch(start,finish,1.37)
   var during=canvas.mapToItem(map,point.x,point.y)
   fuzzyCompare(during.x,finish.x,0.5)
   fuzzyCompare(during.y,finish.y,0.5)
   map.finishPinch()
   var after=canvas.mapToItem(map,point.x,point.y)
   fuzzyCompare(after.x,during.x,0.5)
   fuzzyCompare(after.y,during.y,0.5)
   map.instantZoom=true;map.targetZoom=17;map.bearing=0;map.instantZoom=false
  }

  function test_pan_release_keeps_the_same_screen_position(){
   map.bearing=38
   map.frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   tryVerify(function(){return map.visibleCanvas && map.displayedFrame.x===map.centerX})
   var canvas=map.visibleCanvas
   mousePress(map,190,300,Qt.LeftButton)
   mouseMove(map,245,325,10,Qt.LeftButton)
   verify(map.shiftX!==0)
   var during=canvas.mapToItem(map,260,395)
   mouseRelease(map,245,325,Qt.LeftButton)
   var after=canvas.mapToItem(map,260,395)
   fuzzyCompare(after.x,during.x,0.5)
   fuzzyCompare(after.y,during.y,0.5)
   map.bearing=0
  }

  function test_drag_stops_zoom_at_the_visible_scale() {
   map.instantZoom=true; map.targetZoom=17; map.instantZoom=false
   map.targetZoom=18
   tryVerify(function(){return map.zoom>17.02 && map.zoom<17.95},150)
   mousePress(map,190,300,Qt.LeftButton)
   mouseMove(map,245,325,10,Qt.LeftButton)
   var current=map.zoom
   verify(current<18)
   wait(110)
   fuzzyCompare(map.zoom,current,0.001)
   mouseRelease(map,245,325,Qt.LeftButton)
   fuzzyCompare(map.targetZoom,current,0.001)
   verify(!map.instantZoom)
   map.instantZoom=true;map.targetZoom=17;map.instantZoom=false
  }

  function test_route_texture_uses_map_transform_during_pan_and_zoom() {
   var map=createTemporaryObject(routeMap,fixture)
   map.targetZoom=17
   map.frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   tryVerify(function(){return !!map.visibleCanvas})
   var canvas=map.visibleCanvas, overlay=findChild(map,"navigationOverlay")
   map.bearing=38
   map.shiftX=120
   map.shiftY=-80
   map.gestureScale=1.25
   map.targetZoom=17.5
   wait(110)
   var road=canvas.mapToItem(map,250,375)
   var route=overlay.mapToItem(map,250,375)
   fuzzyCompare(road.x,route.x,0.01)
   fuzzyCompare(road.y,route.y,0.01)
  }

  function test_flow_tile_uses_the_world_position() {
   var map=createTemporaryObject(routeMap,fixture)
   var extent=128*map.units
   map.flowTiles=[{x:map.centerX,y:map.centerY,size:extent,
    source:"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="}]
   var tile
   tryVerify(function(){tile=findChild(map,"trafficFlowTile"); return tile && tile.status===Image.Ready})
   var origin=tile.mapToItem(map,0,0)
   fuzzyCompare(origin.x,map.width/2,0.01)
   fuzzyCompare(origin.y,map.height/2,0.01)
   map.shiftX=25
   origin=tile.mapToItem(map,0,0)
   fuzzyCompare(origin.x,map.width/2+25,0.01)
  }

  function test_poi_taps_during_autozoom() {
   var map = createTemporaryObject(routeMap, fixture, {automaticZoom: true})
   map.frame = {x: map.centerX, y: map.centerY, zoom: 17, width: 520, height: 790}
   map.features = [["parking", [0.5, 0.5], "Test-Parkplatz", {parking_type: "surface", parking_code: "P"}]]
   var tapped = null
   map.poiSelected.connect(function(poi) { tapped = poi })
   tryVerify(function() { return !!map.poiAt(map.width / 2, map.height / 2) })
   mouseClick(map, map.width / 2, map.height / 2)
   verify(tapped)
   compare(tapped.name, "Test-Parkplatz")
   compare(tapped.parking_type, "surface")
   verify(map.automaticZoom)
  }

  function test_mobile_camera_marker_is_selectable() {
   var map=createTemporaryObject(routeMap,fixture)
   map.frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   map.onlineCameras=[[map.centerX,map.centerY,"OpenBlitzer",true,"42"]]
   tryVerify(function(){return !!map.visibleCanvas})
   compare(map.cameraAt(map.width/2,map.height/2)[4],"42")
   compare(map.cameraAt(map.width/2+map.cameraRadius-2,map.height/2)[4],"42")
   compare(map.cameraAt(map.width/2+map.cameraRadius+2,map.height/2),null)
   map.targetZoom=17.5
   wait(110)
   compare(map.cameraAt(map.width/2+map.cameraRadius-2,map.height/2)[4],"42")
  }

  function test_texture_is_retained_while_pan_keeps_moving() {
   var old={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   map.frame=old
   map.features=[["road",[0,0,1,1],"Test Street"]]
   tryVerify(function(){return map.displayedFrame && map.displayedFrame.x===old.x})
   map.shiftX=20
   map.frame={x:old.x+20,y:old.y,zoom:17,width:520,height:790}
   for (var i=0;i<5;i++) {
    wait(25)
    map.shiftX += 5
    compare(map.displayedFrame.x,old.x)
    verify(map.redrawPending)
   }
   map.shiftX=0
   tryVerify(function(){return map.displayedFrame.x===old.x+20})
   compare(map.redrawPending,false)
  }
  function test_prefetched_frame_can_fill_exposed_edge_during_pan() {
   var old={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   map.frame=old
   tryVerify(function(){return map.displayedFrame && map.displayedFrame.x===old.x})
   map.shiftX=120
   var newX=map.previewX
   map.frame={x:newX,y:old.y,zoom:17,width:520,height:790}
   tryVerify(function(){return map.displayedFrame.x===newX})
   compare(map.shiftX,120)
   map.shiftX=0
  }
  function test_texture_stays_in_use_during_zoom_animation() {
   map.frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   tryVerify(function(){return map.displayedFrame && map.displayedFrame.zoom===17})
   map.targetZoom=18
   map.frame={x:map.centerX,y:map.centerY,zoom:18,width:520,height:790}
   wait(110)
   compare(map.displayedFrame.zoom,17)
   tryVerify(function(){return map.displayedFrame.zoom===18})
  }
  function test_z_terrain_is_painted_with_the_map_frame() {
   map.instantZoom=true; map.targetZoom=17
   map.features=[]
   var frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790}
   map.frame=frame
   tryVerify(function(){return map.displayedFrame===frame})
   var before=map.visibleCanvas.toDataURL()
   var terrainFrame={x:frame.x,y:frame.y,zoom:17,width:520,height:790,
                     terrain:{cell:[1,1],shade:[[-6,[0,0,1]]],contours:[[200,true,[0,0.5,1,0.5]]]}}
   map.frame=terrainFrame
   tryVerify(function(){return map.displayedFrame===terrainFrame})
   tryVerify(function(){return map.visibleCanvas.toDataURL() !== before})
  }
  function test_z_projection_uses_height_and_respects_the_tilt_angle() {
   map.instantZoom=true; map.targetZoom=17
   map.features=[["main", [0.2,0.2,0.8,0.8], "Teststraße"]]
   map.tiltAngle=20
   map.tilted=true
   var shallow=map.tiltScale
   map.tiltAngle=50
   verify(map.tiltScale < shallow)
   var grid={columns:2,rows:2,left:0,top:0,dx:1,dy:1,base:0,heights:[0,0,100,100]}
   map.frame={x:map.centerX,y:map.centerY,zoom:17,width:520,height:790,tilted:true,
              terrain:{relief:grid,cell:[1,1],shade:[],contours:[]}}
   tryVerify(function(){return map.reliefVisible})
   var canvas=map.visibleCanvas
   var angle=canvas.drawBearing * Math.PI / 180
   var aligned=map.reliefDisplacement(map.centerX,map.centerY,Math.cos(angle),Math.sin(angle))
   fuzzyCompare(aligned[0],0,0.001)
   verify(aligned[1]<0)
   var quarterTurn=angle + Math.PI / 2
   var rotated=map.reliefDisplacement(map.centerX,map.centerY,Math.cos(quarterTurn),Math.sin(quarterTurn))
   fuzzyCompare(rotated[0],aligned[1],0.001)
   fuzzyCompare(rotated[1],0,0.001)
   map.tilted=false
   compare(map.reliefDisplacement(map.centerX,map.centerY,1,0),[0,0])
  }
  function test_building_wall_connects_footprint_and_roof() {
   var paths=[], fills=[], current=[]
   var ctx={
    beginPath:function(){current=[]},
    moveTo:function(x,y){current.push([x,y])},
    lineTo:function(x,y){current.push([x,y])},
    closePath:function(){},
    fill:function(){paths.push(current);fills.push(this.fillStyle)},
    stroke:function(){}
   }
   var building=["building",[0.2,0.2,0.4,0.2,0.4,0.4,0.2,0.4],"21",10]
   map.drawBuildings(ctx,{width:500,height:500,liftX:0,liftY:1,buildingScale:3},[building],1)
   compare(paths.length,2)
   compare(fills,["rgba(179, 155, 134, 0.24)","rgba(227, 211, 195, 0.34)"])
   compare(paths[0],[[200,200],[100,200],[100,170],[200,170]])
   compare(paths[1],[[100,70],[200,70],[200,170],[100,170]])
  }
 }
}
