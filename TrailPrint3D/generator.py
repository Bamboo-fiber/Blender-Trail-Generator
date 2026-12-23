"""主生成流程：串联高程、形状、轨迹、元素与导出。"""

import bpy # type: ignore
import bmesh # type: ignore
from mathutils import Vector, bvhtree, Euler
import math
import requests # type: ignore
import time
import os
import sys
import json
import csv
import zlib
import struct
import platform
import webbrowser
import xml.etree.ElementTree as ET
from datetime import date, datetime
from . import state
from .constants import *
from .geometry import HexagonFrontText, HexagonInnerText, HexagonOuterText, create_circle, create_curve_from_coordinates, create_hexagon, create_rectangle
from .gpx_elevation import calculate_total_elevation, calculate_total_length, calculate_total_time, get_tile_elevation, read_gpx_directory, read_gpx_file
from .materials import apply_hypsometric_tint, setupColors, setup_scene_lighting
from .osm import apply_water_waves, coloring_main, create_buildings
from .utils import RaycastCurveToMesh, calculate_scale, convert_to_blender_coordinates, export_to_STL, haversine, midpoint_spherical, move_coordinates, plateInsert, recalculateNormals, separate_duplicate_xy, set_origin_to_3d_cursor, show_message_box, simplify_curve, single_color_mode, toggle_console, transform_MapObject, writeMetadata, zoom_camera_to_selected

def runGeneration(type):

    #CHECK BLENDER VERSION
    # Minimum required version
    required_version = (4, 5, 0)

    if bpy.app.version < required_version:
        show_message_box(f"TrailPrint3D 2.1 requires Blender {required_version[0]}.{required_version[1]} or higher. (you are using {bpy.app.version_string}).  ")
        return 
        
    start_time = time.time()

    toggle_console()
    
    for i in range(30):
        print(" ")
    print("------------------------------------------------")
    print("SCRIPT STARTED - DO NOT CLOSE THIS WINDOW")
    print("------------------------------------------------")
    print(" ")

    # Path to your GPX file
    state.gpx_file_path = bpy.context.scene.tp3d.get('file_path', None)
    state.gpx_chain_path = bpy.context.scene.tp3d.get('chain_path', None)
    state.exportPath = bpy.context.scene.tp3d.get('export_path', None)
    state.shape = (bpy.context.scene.tp3d.shape)
    state.name = bpy.context.scene.tp3d.get('trailName', "")
    state.size =  bpy.context.scene.tp3d.get('objSize', 100)
    state.num_subdivisions = bpy.context.scene.tp3d.get('num_subdivisions', 4)
    state.scaleElevation = bpy.context.scene.tp3d.get('scaleElevation', 10)
    state.pathThickness = bpy.context.scene.tp3d.get('pathThickness', 1.2)
    state.scalemode = bpy.context.scene.tp3d.scalemode
    state.pathScale = bpy.context.scene.tp3d.get('pathScale', 0.8)
    state.scaleLon1 = bpy.context.scene.tp3d.get('scaleLon1', 0)
    state.scaleLat1 = bpy.context.scene.tp3d.get('scaleLat1', 0)
    state.scaleLon2 = bpy.context.scene.tp3d.get('scaleLon2', 0)
    state.scaleLat2 = bpy.context.scene.tp3d.get('scaleLat2', 0)
    state.shapeRotation = bpy.context.scene.tp3d.get('shapeRotation', 0)
    state.overwritePathElevation = bpy.context.scene.tp3d.get('overwritePathElevation', True)
    state.api = bpy.context.scene.tp3d.get('api',2)
    #dataset_int = bpy.context.scene.tp3d.get("dataset",1)
    state.dataset = bpy.context.scene.tp3d.dataset
    state.selfHosted = bpy.context.scene.tp3d.get("selfHosted","")
    state.fixedElevationScale = bpy.context.scene.tp3d.get('fixedElevationScale', False)
    state.minThickness = bpy.context.scene.tp3d.get("minThickness",2)
    state.xTerrainOffset = bpy.context.scene.tp3d.get("xTerrainOffset",0)
    state.yTerrainOffset = bpy.context.scene.tp3d.get("yTerrainOffset",0)
    state.singleColorMode = bpy.context.scene.tp3d.get("singleColorMode",0)
    state.disableCache = bpy.context.scene.tp3d.get("disableCache",0)
    state.cacheSize = bpy.context.scene.tp3d.get("ccacheSize",50000)

    #OTHER VARIABLES FOR TEXT BASED SHAPES
    #Add input fields
    state.textFont = bpy.context.scene.tp3d.get("textFont","")
    state.textSize = bpy.context.scene.tp3d.get("textSize",10)
    state.overwriteLength = bpy.context.scene.tp3d.get("overwriteLength","")
    state.overwriteHeight = bpy.context.scene.tp3d.get("overwriteHeight","")
    state.overwriteTime = bpy.context.scene.tp3d.get("overwriteTime","")
    state.outerBorderSize = bpy.context.scene.tp3d.get("outerBorderSize",20)
    state.text_angle_preset = int(bpy.context.scene.tp3d.text_angle_preset)
    state.plateThickness = bpy.context.scene.tp3d.get("plateThickness",5)

    col_wActive = (bpy.context.scene.tp3d.col_wActive)
    col_fActive = (bpy.context.scene.tp3d.col_fActive)
    col_cActive = (bpy.context.scene.tp3d.col_cActive)
    col_glActive = (bpy.context.scene.tp3d.col_glActive)
    col_bActive = bpy.context.scene.tp3d.col_bActive
    col_waveHeight = bpy.context.scene.tp3d.col_waveHeight
    col_AutoColor = bpy.context.scene.tp3d.col_AutoColor
    col_ScenePolish = bpy.context.scene.tp3d.col_ScenePolish
    mountain_treshold = bpy.context.scene.tp3d.mountain_treshold
    state.col_bHeight = bpy.context.scene.tp3d.col_bHeight
    state.col_bMinArea = bpy.context.scene.tp3d.col_bMinArea

    state.jMapLat = bpy.context.scene.tp3d.get("jMapLat",49)
    state.jMapLon = bpy.context.scene.tp3d.get("jMapLon",9)
    state.jMapRadius = bpy.context.scene.tp3d.get("jMapRadius",50)

    state.jMapLat1 = bpy.context.scene.tp3d.get("jMapLat1",48)
    state.jMapLon1 = bpy.context.scene.tp3d.get("jMapLon1",8)
    state.jMapLat2 = bpy.context.scene.tp3d.get("jMapLat2",49)
    state.jMapLon2 = bpy.context.scene.tp3d.get("jMapLon2",9)
 

    state.buggyDataset = 0

    state.exportformat = "STL"
    
      
    state.opentopoAdress = "https://api.opentopodata.org/v1/"
    if state.selfHosted != "" and state.selfHosted != None and state.api == 1:
        state.opentopoAdress = state.selfHosted
        print(f"!!using {state.opentopoAdress} instead of Opentopodata!!")
        
        
    #CHECK FOR VALID INPUTS
    if type == 0 or type == 4:
        
        if not state.gpx_file_path or state.gpx_file_path == "":
            show_message_box("File path is empty! Please select a valid file.")
            toggle_console()
            return
        
        if not os.path.isfile(state.gpx_file_path):
            show_message_box(f"无效的文件路径: {state.gpx_file_path}。请选择正确的文件。")
            toggle_console()
            return
        state.gpx_file_path = bpy.path.abspath(state.gpx_file_path)

        file_extension = os.path.splitext(state.gpx_file_path)[1].lower()
        if file_extension != '.gpx' and file_extension != ".igc":
            show_message_box(f"Invalid file format. Please Use a .GPX file")
            toggle_console()
            return

    if type == 1:
        if not state.gpx_chain_path or state.gpx_chain_path == "":
            show_message_box("CHAIN path is empty! Please select a valid folder.")
            toggle_console()
            return
        state.gpx_chain_path = bpy.path.abspath(state.gpx_chain_path)
    if type == 2:
        #check if inputs are valid
        pass
    if type == 3:
        #check if inputs are valid
        pass
    if state.exportPath == None:
        show_message_box("“导出路径”为空。请选择保存文件的文件夹。")
        return {'FINISHED'} 
    
    state.exportPath = bpy.path.abspath(state.exportPath)

    if not state.exportPath or state.exportPath == "":
        show_message_box("Export path is empty! Please select a valid folder.")
        toggle_console()
        return
    if not os.path.isdir(state.exportPath):
        show_message_box(f"Invalid export Directory: {state.exportPath}. Please select a valid Directory.")
        toggle_console()
        return
    

    if state.textFont == "":
        if platform.system() == "Windows":
            state.textFont = r"C:\Windows\Fonts\msyhbd.ttc"  # 修改这里
        elif platform.system() == "Darwin":
            state.textFont = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
        else:
            state.textFont = ""
            #show_message_box(f"Please select a font in the Shape Settings Tab.")
            #toggle_console()
            #return
            
    if state.name == "":
        if type == 0 or type == 4:
            name_with_ext = os.path.basename(state.gpx_file_path)
            state.name = os.path.splitext(name_with_ext)[0]
        if type == 1:
            name_with_ext = os.path.basename(os.path.normpath(state.gpx_chain_path))
            state.name = os.path.splitext(name_with_ext)[0]
        if type == 2 or type == 3:
            state.name = "T"
            
    #GENERATE COLORS IF THEY ARENT THERE YET
    setupColors()
        
    #CONSOLE MESSAGES
    if state.disableCache == 1:
        print("Cache Disabled (in Advanced Settings)")
    if state.overwritePathElevation == True and state.singleColorMode == False:
        print("Overwrite Path Elevation enabled: Path Elevation will be overwritten")
    if type == 0 or type == 1 or type == 4:
        if state.xTerrainOffset > 0:
            print(f"Map will be moved in X by {state.xTerrainOffset} (Advanced Settings -> Map -> xTerrainOffset)")
        if state.yTerrainOffset > 0:
            print(f"Map will be moved in Y by {state.yTerrainOffset} (Advanced Settings -> Map -> yTerrainOffset)")
     
    if state.singleColorMode == True:
        #overwritePathElevation = False
        print("Overwrite path Elevation was disabled as its not needed in Single Color mode")

    #STARTSETTINGS
    #Leave edit mode
     
    if bpy.context.object and bpy.context.object.mode == 'EDIT':
        bpy.ops.object.mode_set(mode='OBJECT')

    # Disable Auto Merge Vertices
    bpy.context.scene.tool_settings.use_mesh_automerge = False
    
    
    coordinates = []
    coordinates2 = []
    tempcoordinates = []
    separate_paths = []
    blender_coords_separate = []
    # Load GPX data
      
    if 1 == 1:
    #try:
        if type == 0:
            
            separate_paths = read_gpx_file()
        if type == 1:
            separate_paths = read_gpx_directory(state.gpx_chain_path)
        if type == 2 or type == 4:
            nlat,nlon = move_coordinates(state.jMapLat,state.jMapLon,state.jMapRadius,"e")
            separate_paths.append([(nlat,nlon,0,0)])
            nlat,nlon = move_coordinates(state.jMapLat,state.jMapLon,state.jMapRadius,"s")
            separate_paths.append([(nlat,nlon,0,0)])
            nlat,nlon = move_coordinates(state.jMapLat,state.jMapLon,state.jMapRadius,"w")
            separate_paths.append([(nlat,nlon,0,0)])
            nlat,nlon = move_coordinates(state.jMapLat,state.jMapLon,state.jMapRadius,"n")
            separate_paths.append([(nlat,nlon,0,0)])

            print(separate_paths)

            if type == 4:
                tempcoordinates = read_gpx_file()
                coordinates2 = [item for sublist in tempcoordinates for item in sublist]

        if type == 3:
            separate_paths.append([(state.jMapLat1,state.jMapLon1,0,0)])
            separate_paths.append([(state.jMapLat2,state.jMapLon2,0,0)])
    #except Exception as e:
    else:
        show_message_box(f"Something went Wrong reading the GPX. Type {type}")
        return
    coordinates = [item for sublist in separate_paths for item in sublist]
    #coordinates = separate_paths

    #print(f"separaite paits: {len(separate_paths)}")

            
    #Calculating some Stats about the path
    state.total_length = 0
    state.total_elevation = 0
    state.total_time = 0
    if type == 0 or type == 1:
        state.total_length = calculate_total_length(coordinates)
        state.total_elevation = calculate_total_elevation(coordinates)
        state.total_time = calculate_total_time(coordinates)
    
    hours = int(state.total_time)
    minutes = int((state.total_time - hours) * 60)
    state.time_str = f"{hours}h {minutes}m"

    while len(coordinates) < 300 and len(coordinates) > 1 and type != 2:
        i = 0
        while i < len(coordinates) - 1:
            p1 = coordinates[i]
            p2 = coordinates[i + 1]

            # Calculate midpoint (only for x, y, z)
            midpoint = (
                (p1[0] + p2[0]) / 2,
                (p1[1] + p2[1]) / 2,
                (p1[2] + p2[2]) / 2,
                (p1[3])  # Optional: interpolate time too
            )

            # Insert midpoint before p2
            coordinates.insert(i + 1, midpoint)

            # Skip over the new point and the original next point
            i += 2
    
    #CALCULATE biggest distance so you can calculate the value for the smoothing
    min_x = max(point[0] for point in coordinates)
    max_x = max(point[0] for point in coordinates)
    min_y = min(point[1] for point in coordinates)
    max_y = max(point[1] for point in coordinates)
    p1 = convert_to_blender_coordinates(min_x, min_y, 0,"")
    p2 = convert_to_blender_coordinates(max_x,max_y, 0,"")

    distance = math.sqrt((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2)
  
    #CALCULATE SCALE


    scalecoords = coordinates
    if state.scalemode == "COORDINATES" and (type == 0 or type == 1):
        c2 = ((state.scaleLon1,state.scaleLat1),(state.scaleLon2,state.scaleLat2))
        scalecoords = c2
    
    state.scaleHor = calculate_scale(state.size, scalecoords, type)
    print(f"scaleHor: {state.scaleHor}")

    bpy.context.scene.tp3d["sScaleHor"] = state.scaleHor
            
    # Convert coordinates to Blender format and create a curve
    #print("Converting Coordinates to Blender format coordinates for X and Y coordsd")
    blender_coords = [convert_to_blender_coordinates(lat, lon, ele,timestamp) for lat, lon, ele, timestamp in coordinates]
    
    if type == 1 or len(separate_paths) > 1:
        blender_coords_separate = [
            [convert_to_blender_coordinates(lat, lon, ele, timestamp) for lat, lon, ele, timestamp in path]
            for path in separate_paths
            ]

    #CALCULATE CENTER
    min_x = min(point[0] for point in blender_coords)
    max_x = max(point[0] for point in blender_coords)
    min_y = min(point[1] for point in blender_coords)
    max_y = max(point[1] for point in blender_coords)
    
    state.centerx = (max_x-min_x)/2 + min_x
    state.centery = (max_y-min_y)/2 + min_y

    #if type == 2:
    #centerx,centery,z = convert_to_blender_coordinates(jMapLat,jMapLon,0,0)
    
    bpy.context.scene.tp3d["o_centerx"] = state.centerx
    bpy.context.scene.tp3d["o_centery"] = state.centery

    #print(f"CenterX: {centerx}, CenterY: {centery}")
    
    #DELETE OBJECTS THAT SIT AT THE CENTER TO PREVENT OVERLAPPING
    target_location_2d = Vector((state.centerx,state.centery))
    target_location_2d_offset = Vector((state.centerx + state.xTerrainOffset, state.centery + state.yTerrainOffset))
    for obs in bpy.data.objects:
        obj_location_2d = Vector((obs.location.x, obs.location.y))
        if (obj_location_2d - target_location_2d).length <= 0.1 or (obj_location_2d - target_location_2d_offset).length <= 0.1:
            bpy.data.objects.remove(obs, do_unlink = True)
            print("deleted overlapping object (Previous generated objects)")

    bpy.ops.object.select_all(action='DESELECT')

    # CREATE SHAPES
    #print("Creating MapObject")
    if state.shape == "HEXAGON": #hexagon
        state.MapObject = create_hexagon(state.size/2)
    elif state.shape == "SQUARE": #rectangle
        state.MapObject = create_rectangle(state.size,state.size)
    elif state.shape == "CIRCLE": # ADDED CIRCLE LOGIC HERE
        state.MapObject = create_circle(state.size/2)
    elif state.shape == "HEXAGON INNER TEXT": #Hexagon with inner text
        state.MapObject = create_hexagon(state.size/2)
    elif state.shape == "HEXAGON OUTER TEXT": #Hexagon with outer text
        state.MapObject = create_hexagon(state.size/2)
    elif state.shape == "HEXAGON FRONT TEXT": #Hexagon with front text
        state.MapObject = create_hexagon(state.size/2)
    else:
        state.MapObject = create_hexagon(state.size/2)
    
    recalculateNormals(state.MapObject)
    

    #SHAPE ROTATION
    state.MapObject.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    state.MapObject.select_set(True)
    bpy.context.view_layer.objects.active = state.MapObject
    bpy.ops.object.transform_apply(location = False, rotation=True, scale = False)

    targetx = state.centerx + state.xTerrainOffset
    targety = state.centery + state.yTerrainOffset
    #print(f"targetx: {targetx}, targety: {targety}")
    if state.scalemode == "COORDINATES" and type == 1:
        midLat, midLon = midpoint_spherical(state.scaleLat1,state.scaleLon1,state.scaleLat2,state.scaleLon2)
        targetx, targety, el = convert_to_blender_coordinates(midLat,midLon,0,0)
    #print(f"targetx: {targetx}, targety: {targety}")

    transform_MapObject(state.MapObject, targetx, targety)

    if type == 4:
        coordinates = coordinates2
    

    #fetch and apply the elevation
    print("------------------------------------------------")
    print("FETCHING ELEVATION DATA FOR THE MAP")
    print("------------------------------------------------")
    
    bpy.ops.object.transform_apply(location = False, rotation = True, scale = True)
    tileVerts, diff = get_tile_elevation(state.MapObject)

    if len(tileVerts) < 2000:
            show_message_box(f"Mesh has only {len(tileVerts)} Points. Add more Points to Increase Resolution (e.G Subdivision)", "INFO", "INFO")

    if state.fixedElevationScale == True:
        if diff > 0:
            state.autoScale = 10/(diff/1000)
        else:
            state.autoScale = 10
    else:
        state.autoScale = state.scaleHor
    
    bpy.context.scene.tp3d["sAutoScale"] = state.autoScale
  
    if state.fixedElevationScale == False:
        if diff == 0:
            pass
            show_message_box("Terrain seems to be really Flat. Might not have Elevation data for that Region. Try Diffrent Api or diffrent Datasets", "INFO", "INFO")
        elif (diff/1000) * state.autoScale * state.scaleElevation < 2 :
            show_message_box("Terrain seems to be Flat. Increasing ScaleElevation could helpk", "INFO", "INFO")
    

    #RECALCULATE THE COORDS WITH AUTOSCALE APPLIED
    blender_coords = [convert_to_blender_coordinates(lat, lon, ele,timestamp) for lat, lon, ele, timestamp in coordinates]

    blender_coords = simplify_curve(blender_coords, .12)

    #PREVENT CLIPPING OF IDENTICAL COORDINATES
    blender_coords = separate_duplicate_xy(blender_coords, 0.05)
    

    if (type == 1 or len(separate_paths) > 1) and type != 4:
        blender_coords_separate = [
            [convert_to_blender_coordinates(lat, lon, ele, timestamp) for lat, lon, ele, timestamp in path]
            for path in separate_paths
            ]

    #calculate real Scale
    tdist = 0
    lat1 = coordinates[0][0]
    lon1 = coordinates[0][1]
    lat2 = coordinates[-1][0]
    lon2 = coordinates[-1][1]
    tdist = haversine(lat1,lon1 ,lat2 , lon2)
    #print(f"lat1: {lat1} | lon1: {lon1} ||| lat2: {lat2} | lon2: {lon2}")
    #print(f"tdist:{tdist}")
    mscale = (tdist/state.size) * 1000000
    #print(f"scale: {mscale}")
    bpy.context.scene.tp3d["o_mapScale"] = f"{mscale:.0f}"

    #------------------------------------------------------------------------------------------------------------------------
    #CREATE THE PATH
    #print("Creating Curve")
    state.curveObj = None

    print("YES=")
    print(f"paths: {len(blender_coords_separate)}")
    #if 1 == 1:
    try:
        if (type == 0 and len(blender_coords_separate) <= 1) and type != 2 or type == 4:
            #print(blender_coords)
            print("YES")
            create_curve_from_coordinates(blender_coords)
            state.curveObj = bpy.context.view_layer.objects.active
        elif (type == 1 or len(blender_coords_separate) > 1) and type != 4 and type != 2:
            for crds in blender_coords_separate:
                create_curve_from_coordinates(crds)
                
                bpy.ops.object.join()
                state.curveObj = bpy.context.view_layer.objects.active
    except Exception as e:
    #else:
        show_message_box("Bad Response from API while creating the curve. If this happens everytime contact dev")
        return 
    
    bpy.ops.object.select_all(action='DESELECT')


    #APPLY TERRAIN ELEVATION
    mesh = state.MapObject.data

  
    state.lowestZ = 1000
    state.highestZ = 0
    for i, vert in enumerate(mesh.vertices):
        vert.co.z = (tileVerts[i] - state.elevationOffset)/1000 * state.scaleElevation * state.autoScale
        if vert.co.z < state.lowestZ:
            state.lowestZ = vert.co.z
        if vert.co.z > state.highestZ:
            state.highestZ = vert.co.z
            
    state.additionalExtrusion = state.lowestZ
    
    bpy.context.scene.tp3d["sAdditionalExtrusion"] = state.additionalExtrusion
    
    #Raycast the curve points onto the Mesh surface
    if state.overwritePathElevation == True and state.curveObj != None:
        RaycastCurveToMesh(state.curveObj, state.MapObject)

    # Extrude hexagon to z=0 and scale bottom face
    #bpy.context.scene.tool_settings.transform_pivot_point = 'CURSOR'
    bpy.context.view_layer.objects.active = state.MapObject
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.extrude_region_move()
    bpy.ops.mesh.dissolve_faces() #Merge the bottom faces to a single face
    bpy.ops.transform.translate(value=(0, 0, -1))#bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.object.mode_set(mode='OBJECT')

    state.obj = bpy.context.object 

    # Get the mesh data
    mesh = state.obj.data
    # Get selected faces
    selected_faces = [face for face in mesh.polygons if face.select]
    
    if selected_faces:
        for face in selected_faces:
            for vert_idx in face.vertices:
                vert = mesh.vertices[vert_idx]
                vert.co.z = state.additionalExtrusion - state.minThickness
    else:
        print("No face selected.")

    #CHANGE OBJECT ORIGIN
    bpy.context.view_layer.objects.active = state.MapObject
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.transform.translate(value=(0, 0, -state.additionalExtrusion+state.minThickness))#bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.object.mode_set(mode='OBJECT')

    if state.curveObj:
        bpy.context.view_layer.objects.active = state.curveObj
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.curve.select_all(action='SELECT')
        bpy.ops.transform.translate(value=(0, 0, -state.additionalExtrusion+state.minThickness))#bpy.ops.mesh.select_all(action='DESELECT')
        bpy.ops.object.mode_set(mode='OBJECT')
      
    #sets 3D cursor to origin of tile
    location = state.obj.location
    bpy.context.scene.cursor.location = location
    if state.curveObj:
        state.curveObj.select_set(True)
        bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    
    #Set tile as parent to path
    #curveObj.parent = obj
    #curveObj.matrix_parent_inverse = obj.matrix_world.inverted()

    recalculateNormals(state.obj)
  
    #ADDITIONAL SHAPE STUFF
    if state.shape == "HEXAGON INNER TEXT":
        HexagonInnerText()
    if state.shape == "HEXAGON OUTER TEXT":
        HexagonOuterText()
        state.obj.location.z += state.plateThickness
        state.curveObj.location.z += state.plateThickness
    if state.shape == "OCTAGON OUTER TEXT":
        #OctagonOuterText() 
        state.obj.location.z += state.plateThickness
        state.curveObj.location.z += state.plateThickness
    if state.shape == "HEXAGON FRONT TEXT":
        HexagonFrontText()
        state.obj.location.z += state.plateThickness
        state.curveObj.location.z += state.plateThickness
    else:
        pass
        #BottomText()
          
    #PLATESHAPE INSERT
    bpy.ops.object.select_all(action='DESELECT')
    dist = bpy.context.scene.tp3d.plateInsertValue
    if state.shape == "HEXAGON OUTER TEXT" or state.shape == "OCTAGON OUTER TEXT" or state.shape == "HEXAGON FRONT TEXT":
        #plate = bpy.data.objects.get(name + "_Plate")
        #text = bpy.data.objects.get(name + "_Text")
        plate = state.plateobj
        text = state.textobj
        if dist > 0:
            plateInsert(plate, state.obj)
            text.location.z += dist
        print("SHeesh")
        print(state.xTerrainOffset)
        print(state.yTerrainOffset)
        transform_MapObject(plate, state.xTerrainOffset, state.yTerrainOffset)
        transform_MapObject(text, state.xTerrainOffset, state.yTerrainOffset)
        set_origin_to_3d_cursor(plate)
        set_origin_to_3d_cursor(text)
        if state.shapeRotation != 0:
            text.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    
    #ADD COLORS TO OBJECTS
    mat = bpy.data.materials.get("BASE")
    state.obj.data.materials.clear()
    state.obj.data.materials.append(mat)
    if col_AutoColor:
        apply_hypsometric_tint(state.obj, mountain_treshold)

    #MATERIAL PREVIEW MODE
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':  # make sure it's a 3D Viewport
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.shading.type = 'MATERIAL'  # switch shading

    #WATER MESH
    if col_wActive == 1:
        objWater = coloring_main(state.obj, "WATER")
    if col_fActive == 1:
        objForest = coloring_main(state.obj, "FOREST")
    if col_cActive == 1:
        objCity = coloring_main(state.obj, "CITY")
    if col_glActive == 1:
        objGlacier = coloring_main(state.obj, "GLACIER")

    #真实 3D 建筑与湖面波纹：放在所有 OSM 元素之后，避免影响元素射线检测
    if col_bActive:
        objBuildings = create_buildings(state.obj)
    if col_wActive == 1 and col_waveHeight > 0:
        wave_target = objWater if not bpy.context.scene.tp3d.col_PaintMap else state.obj
        apply_water_waves(wave_target, col_waveHeight, attenuate_by_land=bool(bpy.context.scene.tp3d.col_PaintMap))
    if col_ScenePolish:
        setup_scene_lighting()
      
    #bpy.ops.object.select_all(action='DESELECT')
    #obj.select_set(True)
    #SINGLE COLOR 

    if state.singleColorMode == 1:
        single_color_mode(state.curveObj,state.obj.name)

    #SCM for Elements Currently Paused because it doesnt work if the Water object is Non-manifold
    #    if col_wActive == 1 and objWater != None:
    #        single_color_mode(objWater,obj.name)
 
    if state.curveObj:
        mat = bpy.data.materials.get("TRAIL")
        state.curveObj.data.materials.clear()
        state.curveObj.data.materials.append(mat)
 
    #ZOOM TO OBJECT
    zoom_camera_to_selected(state.obj)
    
    bpy.ops.object.select_all(action='DESELECT')
    
    #EXPORT STL
    if state.curveObj:
        export_to_STL(state.curveObj,state.exportformat)
    export_to_STL(state.obj, state.exportformat)
    
    if state.shape in ["HEXAGON INNER TEXT", "HEXAGON OUTER TEXT", "OCTAGON OUTER TEXT", "HEXAGON FRONT TEXT"]:
        tobj = state.textobj
        mat = bpy.data.materials.get("WHITE")
        if state.shape == "HEXAGON INNER TEXT":
            mat = bpy.data.materials.get("TRAIL")
        
        if tobj:
            tobj.data.materials.clear()
            tobj.data.materials.append(mat)
            export_to_STL(tobj, state.exportformat)

    # 如果有底盘对象，写入元数据并导出
    if state.plateobj:
        try:
            writeMetadata(state.plateobj, "PLATE")
            export_to_STL(state.plateobj, state.exportformat)
        except ReferenceError:
            print("plateobj was removed before metadata could be written.")

    # 为主地图写入元数据
    writeMetadata(state.obj, "MAP")
    
    # 计算生成耗时
    end_time = time.time()
    state.duration = round(end_time - start_time, 2)
    bpy.context.scene.tp3d.o_time = f"生成耗时: {state.duration}s"
    
    print("------------------------------------------------")
    print(f"生成完成！总耗时: {state.duration} 秒")
    print("------------------------------------------------")
    
    toggle_console()
    
    return {'FINISHED'}
