"""底座形状、轨迹曲线与铭牌文字几何生成。"""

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
from .utils import convert_text_to_mesh, transform_MapObject, update_text_object

def create_curve_from_coordinates(coordinates):
    """
    Create a curve in Blender based on a list of (x, y, z) coordinates.
    """
    # Create a new curve object
    curve_data = bpy.data.curves.new('GPX_Curve', type='CURVE')
    curve_data.dimensions = '3D'
    polyline = curve_data.splines.new('POLY')
    polyline.points.add(count=len(coordinates) - 1)

    # Populate the curve with points
    for i, coord in enumerate(coordinates):
        polyline.points[i].co = (coord[0], coord[1], coord[2], 1)  # (x, y, z, w)

    # Create an object with this curve
    curve_object = bpy.data.objects.new('GPX_Curve_Object', curve_data)
    bpy.context.collection.objects.link(curve_object)
    curve_object.data.bevel_depth = state.pathThickness/2  # Set the thickness of the curve
    curve_object.data.bevel_resolution = 4  # Set the resolution for smoothness
    
    mod = curve_object.modifiers.new(name="Remesh",type="REMESH")
    mod.mode = "VOXEL"
    mod.voxel_size = 0.05 * state.pathThickness * 10/2
    mod.adaptivity = 0.0
    curve_object.data.use_fill_caps = True
        
    curve_object.data.name = state.name + "_Trail"
    curve_object.name = state.name + "_Trail"
         
    curve_object.select_set(True)
  
    bpy.context.view_layer.objects.active = curve_object

    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.curve.select_all(action='SELECT')
    #bpy.ops.curve.smooth()
    bpy.ops.object.mode_set(mode='OBJECT')
  
    # Convert to mesh
    if state.shape == "HEXAGON INNER TEXT" or state.shape == "HEXAGON OUTER TEXT" or state.shape == "OCTAGON OUTER TEXT" or state.shape == "HEXAGON FRONT TEXT":
        #bpy.ops.object.convert(target='MESH')
        pass

def create_hexagon(size):
    """Creates a hexagon at (0,0,0), subdivides it, and rotates it by 90 degrees."""
    verts = []
    faces = []
    num_subdivisions = bpy.context.scene.tp3d.num_subdivisions

    for i in range(6):
        angle = math.radians(60 * i)
        x = size * math.cos(angle)
        y = size * math.sin(angle)
        verts.append((x, y, 0))
    verts.append((0, 0, 0))  # Center vertex
    faces = [[i, (i + 1) % 6, 6] for i in range(6)]
    mesh = bpy.data.meshes.new("Hexagon")
    obj = bpy.data.objects.new("Hexagon", mesh)
    bpy.context.collection.objects.link(obj)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    #bpy.ops.mesh.subdivide(number_cuts=num_subdivisions)
    for _ in range(num_subdivisions):
        bpy.ops.mesh.subdivide(number_cuts=1)  # 1 cut per loop for even refinement
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.name = state.name
    obj.data.name = state.name
    return obj

def create_rectangle(width, height):
    """Creates a rectangle at (0,0,0), subdivides it, and rotates it by 90 degrees."""

    num_subdivisions = bpy.context.scene.tp3d.get('num_subdivisions', 4)
    verts = [
        (-width / 2, -height / 2, 0),  # Bottom-left
        (width / 2, -height / 2, 0),   # Bottom-right
        (width / 2, height / 2, 0),    # Top-right
        (-width / 2, height / 2, 0)    # Top-left
    ]
    faces = [[0, 1, 2, 3]]
    mesh = bpy.data.meshes.new("Rectangle")
    obj = bpy.data.objects.new("Rectangle", mesh)
    bpy.context.collection.objects.link(obj)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    for _ in range(num_subdivisions+1):
        bpy.ops.mesh.subdivide(number_cuts=1)  # 1 cut per loop for even refinement
    #bpy.ops.mesh.subdivide(number_cuts=num_subdivisions)  # Can change number of subdivisions if needed
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.name = state.name
    obj.data.name = state.name
    
    return obj

def create_circle(radius):
    """Creates a circle at (0,0,0), subdivides it."""
    verts = []
    faces = []
    num_subdivisions = bpy.context.scene.tp3d.num_subdivisions
    
    # 64 segments creates a smooth looking circle
    segments = 64
    
    # Create the outer ring vertices
    for i in range(segments):
        angle = math.radians((360 / segments) * i)
        x = radius * math.cos(angle)
        y = radius * math.sin(angle)
        verts.append((x, y, 0))
    
    verts.append((0, 0, 0))  # Center vertex
    
    # Create faces connecting outer ring to center
    # The center vertex is at index 'segments'
    faces = [[i, (i + 1) % segments, segments] for i in range(segments)]
    
    mesh = bpy.data.meshes.new("Circle")
    obj = bpy.data.objects.new("Circle", mesh)
    bpy.context.collection.objects.link(obj)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    
    # Subdivide to create grid for terrain elevation
    for _ in range(num_subdivisions):
        bpy.ops.mesh.subdivide(number_cuts=1) 
        
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.name = state.name
    obj.data.name = state.name
    return obj

def create_text(name, text, position, scale_multiplier, rotation=(0, 0, 0), extrude=20):
    txt_data = bpy.data.curves.new(name=name, type='FONT')
    txt_obj = bpy.data.objects.new(name=name, object_data=txt_data)
    bpy.context.collection.objects.link(txt_obj)
    
    # 不要只用 .get("textFont", "")，如果得到的是空字符串，就赋给它默认值
    temp_font = bpy.context.scene.tp3d.textFont
    if not temp_font:
        state.textFont = r"C:\Windows\Fonts\msyhbd.ttc"
    else:
        state.textFont = temp_font
        
    txt_data.body = text
    txt_data.extrude = extrude
    #txt_data.font = bpy.data.fonts.load("C:/Windows/Fonts/ariblk.ttf")  # Adjust path if needed
    txt_data.font = bpy.data.fonts.load(state.textFont)
    txt_data.align_x = 'CENTER'
    txt_data.align_y = "CENTER"
    
    txt_obj.scale = (scale_multiplier, scale_multiplier, 1)
    txt_obj.location = position
    txt_obj.rotation_euler = rotation
    
    txt_obj.location.z -= 1
    
    return txt_obj

def HexagonInnerText():


    textSize = bpy.context.scene.tp3d.textSize
    textSize2 = bpy.context.scene.tp3d.textSizeTitle

    if textSize2 == 0:
        textSize2 = textSize
          
        
    dist =  (state.size/2 - state.size/2 * (1-state.pathScale)/2)
    
    temp_y = math.sin(math.radians(90)) * (dist  * math.cos(math.radians(30)))
      
    tName = create_text("t_name", "Name", (0, temp_y, 0.1),1)

    for i, (text_name, angle) in enumerate(zip(["t_length", "t_elevation", "t_duration"], [210, 270, 330])):
        angle_centered = angle + 90
        x = math.cos(math.radians(angle)) * (dist * math.cos(math.radians(30)))
        y = math.sin(math.radians(angle)) * (dist * math.cos(math.radians(30)))
        rot_z = math.radians(angle_centered)
        create_text(text_name, text_name.split("_")[1].capitalize(), (x, y, 0.1),1,  (0, 0, rot_z), 100)

    tElevation = bpy.data.objects.get("t_elevation")
    tLength = bpy.data.objects.get("t_length")
    tDuration = bpy.data.objects.get("t_duration")
            
    transform_MapObject(tName, state.centerx + state.xTerrainOffset, state.centery + state.yTerrainOffset)
    transform_MapObject(tElevation, state.centerx + state.xTerrainOffset, state.centery + state.yTerrainOffset)
    transform_MapObject(tLength, state.centerx + state.xTerrainOffset, state.centery + state.yTerrainOffset)
    transform_MapObject(tDuration,state.centerx + state.xTerrainOffset, state.centery + state.yTerrainOffset)
    

    update_text_object("t_name", f"{state.name}")
    update_text_object("t_elevation", f"{state.total_elevation:.2f} hm")
    update_text_object("t_length", f"{state.total_length:.2f} km")
    update_text_object("t_duration", f"{state.time_str}")

    if state.overwriteLength != "":
        update_text_object("t_length", state.overwriteLength)
    if state.overwriteHeight != "":
        update_text_object("t_elevation", state.overwriteHeight)
    if state.overwriteTime != "":
        update_text_object("t_duration", state.overwriteTime)

    #Scale text sizes to mm values (blender units)
    bpy.context.view_layer.update()
    current_height = tName.dimensions.y
    if current_height == 0:
        current_height = tElevation.dimensions.y
    if current_height == 0:
        current_height = tLength.dimensions.y
    if current_height == 0:
        current_height = 5
    scale_factor = textSize2 / current_height
    tName.scale.x *= scale_factor
    tName.scale.y *= scale_factor

    scale_factor = textSize / current_height
    tElevation.scale.x *= scale_factor
    tLength.scale.x *= scale_factor
    tDuration.scale.x *= scale_factor
    tElevation.scale.y *= scale_factor
    tLength.scale.y *= scale_factor
    tDuration.scale.y *= scale_factor

    #SHAPE ROTATION
    tName.select_set(True)
    tElevation.select_set(True)
    tLength.select_set(True)
    tDuration.select_set(True)
    bpy.context.view_layer.objects.active = tName
    #bpy.ops.object.transform_apply(location = False, rotation=True, scale = False)
    bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')
    tName.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    tElevation.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    tLength.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    tDuration.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)

    convert_text_to_mesh("t_name", state.MapObject.name)
    convert_text_to_mesh("t_elevation", state.MapObject.name)
    convert_text_to_mesh("t_length", state.MapObject.name)
    convert_text_to_mesh("t_duration", state.MapObject.name)
        

    bpy.ops.object.select_all(action='DESELECT')

    tName.select_set(True)
    tElevation.select_set(True)
    tLength.select_set(True)
    tDuration.select_set(True)
    #curveObj.select_set(True)
    
    bpy.context.view_layer.objects.active = tName
    
    bpy.ops.object.join()

    tName.name = state.name + "_Text"


    #SHAPE ROTATION
    tName.select_set(True)
    bpy.context.view_layer.objects.active = tName
    bpy.ops.object.transform_apply(location = False, rotation=True, scale = False)
    bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')


    state.textobj = tName

def HexagonOuterText():
    
    outersize = state.size * ( 1 + state.outerBorderSize/100)
    thickness = state.plateThickness
    textSize = bpy.context.scene.tp3d.textSize
    textSize2 = bpy.context.scene.tp3d.textSizeTitle

    if textSize2 == 0:
        textSize2 = textSize
        

    verts = []
    faces = []
    for i in range(6):
        angle = math.radians(60 * i)
        x = outersize/2 * math.cos(angle)
        y = outersize/2 * math.sin(angle)
        verts.append((x, y, 0))
    verts.append((0, 0, 0))  # Center vertex
    faces = [[i, (i + 1) % 6, 6] for i in range(6)]
    mesh = bpy.data.meshes.new("HexagonOuter")
    outerHex = bpy.data.objects.new("HexagonOuter", mesh)
    bpy.context.collection.objects.link(outerHex)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    outerHex.name = state.name
    outerHex.data.name = state.name
    
    bpy.context.view_layer.objects.active = outerHex
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.extrude_region_move()
    bpy.ops.transform.translate(value=(0, 0, -8))#bpy.ops.mesh.select_all(action='DESELECT')

    bpy.ops.object.mode_set(mode='OBJECT')

    # Get the mesh data
    mesh = outerHex.data

    # Get selected faces
    selected_faces = [face for face in mesh.polygons if face.select]
    
    if selected_faces:
        for face in selected_faces:
            for vert_idx in face.vertices:
                vert = mesh.vertices[vert_idx]
                vert.co.z =  - thickness
    else:
        print("No face selected.")

    transform_MapObject(outerHex, state.centerx, state.centery)
        

    dist = (outersize - state.size)/4 + state.size/2
    
    temp_y = math.sin(math.radians(90)) * (dist  * math.cos(math.radians(30)))
        

    #t_name = create_text("t_name", "Name", (0, temp_y, 1 + additionalExtrusion - 2 ),text_size,(0, 0, 0),0.4)

    for i, (text_name, angle) in enumerate(zip(["t_name","t_length", "t_elevation", "t_duration"], [90 + state.text_angle_preset, 210 + state.text_angle_preset, 270 + state.text_angle_preset, 330 + state.text_angle_preset])):
        angle_centered = angle + 90
        x = math.cos(math.radians(angle)) * (dist * math.cos(math.radians(30)))
        y = math.sin(math.radians(angle)) * (dist * math.cos(math.radians(30)))
        rot_z = math.radians(angle_centered)
        if i == 0:
            rot_z += math.radians(180)
        create_text(text_name, text_name.split("_")[1].capitalize(), (x, y,1.4),1,  (0, 0, rot_z), 0.4)

    tName = bpy.data.objects.get("t_name")
    tElevation = bpy.data.objects.get("t_elevation")
    tLength = bpy.data.objects.get("t_length")
    tDuration = bpy.data.objects.get("t_duration")
          
    transform_MapObject(tName, state.centerx, state.centery)
    transform_MapObject(tElevation, state.centerx, state.centery)
    transform_MapObject(tLength, state.centerx, state.centery)
    transform_MapObject(tDuration, state.centerx, state.centery)
    

    update_text_object("t_name", f"{state.name}")
    update_text_object("t_elevation", f"{state.total_elevation:.2f} hm")
    update_text_object("t_length", f"{state.total_length:.2f} km")
    update_text_object("t_duration", f"{state.time_str}")

    if state.overwriteLength != "":
        update_text_object("t_length", state.overwriteLength)
    if state.overwriteHeight != "":
        update_text_object("t_elevation", state.overwriteHeight)
    if state.overwriteTime != "":
        update_text_object("t_duration", state.overwriteTime)

    #Scale text sizes to mm values (blender units)
    bpy.context.view_layer.update()
    current_height = tName.dimensions.y
    if current_height == 0:
        current_height = tElevation.dimensions.y
    if current_height == 0:
        current_height = tLength.dimensions.y
    if current_height == 0:
        current_height = 5
            
    scale_factor = textSize2 / current_height
    tName.scale.x *= scale_factor
    tName.scale.y *= scale_factor

    scale_factor = textSize / current_height
    tElevation.scale.x *= scale_factor
    tLength.scale.x *= scale_factor
    tDuration.scale.x *= scale_factor
    tElevation.scale.y *= scale_factor
    tLength.scale.y *= scale_factor
    tDuration.scale.y *= scale_factor

    
    convert_text_to_mesh("t_name", outerHex.name, False)
    convert_text_to_mesh("t_elevation", outerHex.name, False)
    convert_text_to_mesh("t_length", outerHex.name, False)
    convert_text_to_mesh("t_duration", outerHex.name, False)
        

    bpy.ops.object.select_all(action='DESELECT')

    tName.select_set(True)
    tElevation.select_set(True)
    tLength.select_set(True)
    tDuration.select_set(True)
    
    bpy.context.view_layer.objects.active = tName
    
    bpy.ops.object.join()

    bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')
    
    tName.name = state.name + "_Text"
    outerHex.name = state.name + "_Plate"

    tName.location.z += state.plateThickness
    outerHex.location.z += state.plateThickness
  
    # 设置底盘为黑色
    mat_black = bpy.data.materials.get("BLACK")
    if mat_black:
        if len(outerHex.data.materials) > 0:
            outerHex.data.materials.clear()
        outerHex.data.materials.append(mat_black)
  
    #SHAPE ROTATION
    outerHex.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    outerHex.select_set(True)
    bpy.context.view_layer.objects.active = outerHex
    bpy.ops.object.transform_apply(location = False, rotation=True, scale = False)

    bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')


    state.plateobj = outerHex

    state.textobj = tName

def HexagonFrontText():
    
    outersize = state.size * ( 1 + state.outerBorderSize/100)
    thickness = state.plateThickness
    textSize = bpy.context.scene.tp3d.textSize
    textSize2 = bpy.context.scene.tp3d.textSizeTitle

    if textSize2 == 0:
        textSize2 = textSize
        

    verts = []
    faces = []
    for i in range(6):
        angle = math.radians(60 * i)
        x = outersize/2 * math.cos(angle)
        y = outersize/2 * math.sin(angle)
        verts.append((x, y, 0))
    verts.append((0, 0, 0))  # Center vertex
    faces = [[i, (i + 1) % 6, 6] for i in range(6)]
    mesh = bpy.data.meshes.new("HexagonOuter")
    outerHex = bpy.data.objects.new("HexagonOuter", mesh)
    bpy.context.collection.objects.link(outerHex)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    outerHex.name = state.name
    outerHex.data.name = state.name
    
    bpy.context.view_layer.objects.active = outerHex
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.extrude_region_move()
    bpy.ops.transform.translate(value=(0, 0, -8))#bpy.ops.mesh.select_all(action='DESELECT')

    bpy.ops.object.mode_set(mode='OBJECT')

    # Get the mesh data
    mesh = outerHex.data

    # Get selected faces
    selected_faces = [face for face in mesh.polygons if face.select]
    
    if selected_faces:
        for face in selected_faces:
            for vert_idx in face.vertices:
                vert = mesh.vertices[vert_idx]
                vert.co.z =  - thickness;
    else:
        print("No face selected.")

    transform_MapObject(outerHex, state.centerx, state.centery)

    dist = outersize/2
    
    temp_y = math.sin(math.radians(90)) * (dist  * math.cos(math.radians(30)))
        

    for i, (text_name, angle) in enumerate(zip(["t_name","t_length", "t_elevation", "t_duration"], [90 + state.text_angle_preset, 210 + state.text_angle_preset, 270 + state.text_angle_preset, 330 + state.text_angle_preset])):
        angle_centered = angle + 90
        x = math.cos(math.radians(angle)) * (dist * math.cos(math.radians(30)))
        y = math.sin(math.radians(angle)) * (dist * math.cos(math.radians(30)))
        rot_z = math.radians(angle_centered)
        #if i == 0:
            #rot_z += math.radians(180)
        create_text(text_name, text_name.split("_")[1].capitalize(), (x, y,state.minThickness/2 - state.plateThickness / 2),1,  (math.radians(90), 0, rot_z), 0.4)

    tName = bpy.data.objects.get("t_name")
    tElevation = bpy.data.objects.get("t_elevation")
    tLength = bpy.data.objects.get("t_length")
    tDuration = bpy.data.objects.get("t_duration")
          
    transform_MapObject(tName, state.centerx, state.centery)
    transform_MapObject(tElevation, state.centerx, state.centery)
    transform_MapObject(tLength, state.centerx, state.centery)
    transform_MapObject(tDuration, state.centerx, state.centery)
    

    update_text_object("t_name", f"{state.name}")
    update_text_object("t_elevation", f"{state.total_elevation:.2f} hm")
    update_text_object("t_length", f"{state.total_length:.2f} km")
    update_text_object("t_duration", f"{state.time_str}")

    if state.overwriteLength != "":
        update_text_object("t_length", state.overwriteLength)
    if state.overwriteHeight != "":
        update_text_object("t_elevation", state.overwriteHeight)
    if state.overwriteTime != "":
        update_text_object("t_duration", state.overwriteTime)

    #Scale text sizes to mm values (blender units)
    bpy.context.view_layer.update()
    current_height = tName.dimensions.y
    if current_height == 0:
        current_height = tElevation.dimensions.y
    if current_height == 0:
        current_height = tLength.dimensions.y
    if current_height == 0:
        current_height = 5
    scale_factor = textSize2 / current_height
    tName.scale.x *= scale_factor
    tName.scale.y *= scale_factor

    scale_factor = textSize / current_height
    tElevation.scale.x *= scale_factor
    tLength.scale.x *= scale_factor
    tDuration.scale.x *= scale_factor
    tElevation.scale.y *= scale_factor
    tLength.scale.y *= scale_factor
    tDuration.scale.y *= scale_factor

    
    convert_text_to_mesh("t_name", outerHex.name, False)
    convert_text_to_mesh("t_elevation", outerHex.name, False)
    convert_text_to_mesh("t_length", outerHex.name, False)
    convert_text_to_mesh("t_duration", outerHex.name, False)
        

    bpy.ops.object.select_all(action='DESELECT')

    tName.select_set(True)
    tElevation.select_set(True)
    tLength.select_set(True)
    tDuration.select_set(True)
    
    bpy.context.view_layer.objects.active = tName
    
    bpy.ops.object.join()
    bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')
    

    tName.name = state.name + "_Text"
    outerHex.name = state.name + "_Plate"

    tName.location.z += state.plateThickness
    outerHex.location.z += state.plateThickness
  
    # 设置底盘为黑色
    mat_black = bpy.data.materials.get("BLACK")
    if mat_black:
        if len(outerHex.data.materials) > 0:
            outerHex.data.materials.clear()
        outerHex.data.materials.append(mat_black)

    #SHAPE ROTATION
    outerHex.rotation_euler[2] += state.shapeRotation * (3.14159265 / 180)
    outerHex.select_set(True)
    bpy.context.view_layer.objects.active = outerHex
    bpy.ops.object.transform_apply(location = False, rotation=True, scale = False)
    bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')


    state.plateobj = outerHex

    state.textobj = tName

def BottomText(obj):

 
    name = obj.name
    if "objSize" in obj:
        size = obj["objSize"]
    else:
        return

    thickness = 0.1
    # Place text objects
    text_size = (size / 10)
      
    
    dist =  (size/2 - size/2 * (1-state.pathScale)/2)
    
    temp_y = size/4
    temp_y = 0
        
    state.additionalExtrusion = obj["AdditionalExtrusion"]

    tName = create_text("t_name", "Name", (0, 0,1.1),text_size)
    
    cx = obj.location.x
    cy = obj.location.y

    transform_MapObject(tName, cx, cy)

    tName.data.extrude = 0.1

    tName.scale.x *= -1
    
    update_text_object("t_name", name)

    convert_text_to_mesh("t_name", obj.name, False)

    tName.name = name + "_Mark"

    bpy.ops.object.select_all(action='DESELECT')

    tName.select_set(True)

    bpy.context.view_layer.objects.active = tName

    mat = bpy.data.materials.get("TRAIL")
    tName.data.materials.clear()
    tName.data.materials.append(mat)

    return tName
