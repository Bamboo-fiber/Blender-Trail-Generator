"""参数定义、操作算子与侧边栏面板。"""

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
from .generator import runGeneration
from .geometry import BottomText
from .materials import apply_hypsometric_tint
from .utils import convert_to_blender_coordinates, export_selected_to_STL, recalculateNormals, selectBottomFaces, selectTopFaces, show_message_box, writeMetadata

def shape_callback(self,context):
    #print(f"Shape: {self.shape}")
    if self.shape == "HEXAGON INNER TEXT" or self.shape == "HEXAGON OUTER TEXT" or self.shape =="OCTAGON OUTER TEXT" or self.shape == "HEXAGON FRONT TEXT":
        try:
            bpy.utils.register_class(MY_PT_Shapes)
        except:
            pass
    else:
        try:
            bpy.utils.unregister_class(MY_PT_Shapes)
        except:
            pass

def get_external_collections(path):
    if not os.path.exists(path):
        return []
    with bpy.data.libraries.load(path, link=True) as (data_from, _):
        return list(data_from.collections)

def update_collection_items(self, context):
    
    print("Updating")
    path = bpy.context.scene.tp3d.specialBlend_path
    path = bpy.path.abspath(path)
    names = get_external_collections(path)
    print(names)
    state.specialCollection = [(name, name, "") for name in names]

def dynamic_specialCollection_items(self, context):
    return state.specialCollection

class MyProperties(bpy.types.PropertyGroup):
    file_path: bpy.props.StringProperty(
        name="轨迹文件路径",
        description="选择一个GPX或IGC文件",
        default="",
        maxlen=1024,
        subtype='FILE_PATH'
    )
    export_path: bpy.props.StringProperty(
        name="导出路径",
        description="保存STL文件的文件夹路径",
        default="",
        maxlen=1024,
        subtype='DIR_PATH'
    )
    chain_path: bpy.props.StringProperty(
        name="文件夹路径",
        description="选择包含多个GPX文件的文件夹",
        default="",
        maxlen=1024,
        subtype='DIR_PATH'
    )
    trailName: bpy.props.StringProperty(name="地图名称", default="", description="留空则使用文件名")
    
    shape: bpy.props.EnumProperty(
        name = "形状",
        items=[
            ("HEXAGON", "六边形", "六边形地图"),
            ("SQUARE", "正方形", "正方形地图"),
            ("CIRCLE", "圆形", "圆形地图"),
            ("HEXAGON INNER TEXT", "六边形(内嵌文字)", "带文字切割的六边形地图"),
            ("HEXAGON OUTER TEXT", "六边形(外置文字)", "带底盘和外部文字的六边形地图"),
            ("HEXAGON FRONT TEXT", "六边形(正前文字)", "带底盘且文字在正前方的六边形地图")
        ],
        default = "HEXAGON",
        update = shape_callback 
    )
    
    shapeRotation: bpy.props.FloatProperty(
        name="形状旋转",
        default=0.0,
        min=-360.0,
        max=360.0,
        description="旋转地图形状的起始角度"
    )
    
    api: bpy.props.EnumProperty(
        name = "API 来源",
        items=[
            ("OPENTOPODATA", "Opentopodata", "较慢但高度精确"),
            ("OPEN-ELEVATION","Open-Elevation","较快但部分区域质量一般"),
            ("TERRAIN-TILES", "Terrain-Tiles", "目前最快的可用数据集")
        ],
        default = "TERRAIN-TILES"
    )

    dataset: bpy.props.EnumProperty(
        name = "数据集",
        items=[
            ("srtm30m", "srtm30m", "纬度 -60 到 60"),
            ("aster30m","aster30m","全球范围"),
            ("ned10m","ned10m","美国本土/夏威夷/阿拉斯加部分"),
            ("mapzen","mapzen","全球范围"),
            ("nzdem8m","nzdem8m","新西兰 8m"),
            ("eudem25m","eudem25m","欧洲")
        ],
        default = "aster30m"
    )

    scalemode: bpy.props.EnumProperty(
        name="缩放模式",
        items=[
            ('FACTOR', "自适应比例", "根据底座尺寸自动撑满轨迹"),
            ('COORDINATES', "经纬度对应", "通过两个坐标点计算精确物理比例"),
            ('SCALE', "全球统一比例", "使用固定的墨卡托投影比例（多块拼图推荐）")
        ],
        default='FACTOR'
    )

    pathScale: bpy.props.FloatProperty(name = "轨迹占比", default = 0.8, min = 0.01, max = 200, description = "轨迹相对于底座的大小（1.0为撑满）")
    scaleLon1: bpy.props.FloatProperty(name = "经度1", default = 0)
    scaleLat1: bpy.props.FloatProperty(name = "纬度1", default = 0)
    scaleLon2: bpy.props.FloatProperty(name = "经度2", default = 0)
    scaleLat2: bpy.props.FloatProperty(name = "纬度2", default = 0)

    selfHosted: bpy.props.StringProperty(name="私有 API 地址", default="")

    objSize: bpy.props.IntProperty(name="六边形宽度 (mm)", default = 100, min = 5, max = 10000)
    num_subdivisions: bpy.props.IntProperty(name = "网格精细度", default = 4, min = 1, max = 10)
    scaleElevation: bpy.props.FloatProperty(name = "垂直夸张倍数", default = 10, min = 0, max = 10000)
    pathThickness: bpy.props.FloatProperty(name = "轨迹线径 (mm)", default = 1.2, min = 0.1, max = 5)
    
    overwritePathElevation: bpy.props.BoolProperty(name="路径贴合地面", default=True)

    o_verticesPath: bpy.props.StringProperty(name="轨迹顶点", default="等待数据...")
    o_verticesMap: bpy.props.StringProperty(name="地图顶点", default="等待数据...")
    o_mapScale: bpy.props.StringProperty(name="比例尺", default = "")
    o_time: bpy.props.StringProperty(name="生成状态", default="等待生成...")
    
    o_apiCounter_OpenTopoData: bpy.props.StringProperty(name="API 计数 (Daily)", default = "API 限制: ---/1000")
    o_apiCounter_OpenElevation: bpy.props.StringProperty(name="API 计数 (Monthly)", default = "API 限制: ---/1000")
    o_centerx: bpy.props.FloatProperty(name = "中心 X", default = 0)
    o_centery: bpy.props.FloatProperty(name = "中心 Y", default = 0)

    magnetHeight: bpy.props.FloatProperty(name = "Magnet Height", default = 2.5, description = "Height of the Holes for Magnets")
    magnetDiameter: bpy.props.FloatProperty(name = "Magnet Diameter", default = 6.3, description = "Diameter of the Holes for Magnets")

    bottomMarkCutout: bpy.props.BoolProperty(name="Bottom Mark Cutout", default = False, description = "Creates Bottom mark as a Cutout")

    textFont: bpy.props.StringProperty(
        name="字体路径",
        description="选择一个字体文件",
        default=r"C:\Windows\Fonts\msyhbd.ttc", 
        maxlen=1024,
        subtype='FILE_PATH'
    )
    
    textSize: bpy.props.IntProperty(name="Text Size", default = 5, min = 0, max = 1000)
    textSizeTitle: bpy.props.IntProperty(name="Title Text Size", default = 0, min = 0, max = 1000, description = "Keep 0 to use value from 'Text Size'")
    overwriteLength: bpy.props.StringProperty(name="text1", default = "")
    overwriteHeight: bpy.props.StringProperty(name="text2", default = "")
    overwriteTime: bpy.props.StringProperty(name="text3", default = "")
    outerBorderSize: bpy.props.IntProperty(name="BorderSize in %", default = 20, min = 0, max = 1000, description="Only for Shapes with Plate")
    text_angle_preset: bpy.props.IntProperty(name="Text Angle", description="Rotate Text on Shape", default=0, min = 0, max = 260)
    plateThickness: bpy.props.FloatProperty(name="plateThickness", default = 5, description="Thickness of the Additional Plate")
    plateInsertValue: bpy.props.FloatProperty(name="plateInsertValue", default = 0, description="Depth of Cutout for the Map in the Plate, 0  to ignore")

    tileSpacing: bpy.props.FloatProperty(name="tileSpacing", default = 0, description="Distance between Tiles when Extending")
   
    minThickness: bpy.props.IntProperty(name="minThickness", default = 2, min = 0, max = 1000, description="Additional Thickness on lowest point")
    xTerrainOffset: bpy.props.FloatProperty(name="xTerrainOffset", default = 0, description="Gives the map an Offset in X-Direction from the path")
    yTerrainOffset: bpy.props.FloatProperty(name="yTerrainOffset", default = 0, description="Gives the map an Offset in Y-Direction from the path")

    rescaleMultiplier: bpy.props.FloatProperty(name = "scale", default = 1, min = 0, max = 10000)
    thickenValue: bpy.props.FloatProperty(name="thickenValue", default = 1, description = "Makes your Map 1mm thicker")
    fixedElevationScale: bpy.props.BoolProperty(name="FixedElevationScale(10mm)", default=False, description = "Force the elevation to be 10mm High from highest to lowest point (ElevationScale still applies after that)")
    singleColorMode: bpy.props.BoolProperty(name="SingleColorMode", default = False, description = "Enable this if you dont have a Multicolor printer")
    tolerance: bpy.props.FloatProperty(name="Tolerance", default = 0.2, description="Tolerance of the Trail for the SingleColorMode")
    disableCache: bpy.props.BoolProperty(name="disableCache", default = False, description = "disabling cache if you encounter random holes in your mesh")
    ccacheSize: bpy.props.IntProperty(name = "Cache Size", default = 50000, min = 0)
    indipendendTiles : bpy.props.BoolProperty(name="IndipendendTiles", default = False, description = "Tile minThickness is indipendend from other tiles")
  
    sAdditionalExtrusion: bpy.props.FloatProperty(name="sAdditionalExtrusion",default = 0)
    sAutoScale: bpy.props.FloatProperty(name="sAutoScale",default = 1)
    sScaleHor: bpy.props.FloatProperty(name="sScaleHor",default = 1, description = "Scale of the Map")
    sElevationOffset: bpy.props.FloatProperty(name="sElevationOffset", default = 0)
    sMapInKm: bpy.props.FloatProperty(name = "Map Length", default = 0, description = "How much Km are the equivalent of the Map Size")

    col_wActive: bpy.props.BoolProperty(name="Include Water", default=False, description = "Include Water (lakes, ponds) (experimental), Seas dont work yet")
    col_wArea: bpy.props.FloatProperty(name="Water Size Treshold", default = 1, description = "lakes smaller than the treshold wont be included")
    col_fActive: bpy.props.BoolProperty(name="Include Forests", default=False, description = "Include Forests (experimental)")
    col_fArea: bpy.props.FloatProperty(name="Forest Size Treshold", default = 10, description = "Forests smaller than the treshold wont be included")
    col_cActive: bpy.props.BoolProperty(name="Include City Boundaries", default=False, description = "Include City Boundaries(experimental)")
    col_cArea: bpy.props.FloatProperty(name="City Size Treshold", default = 1, description = "Cities smaller than the treshold wont be included")
    col_glActive: bpy.props.BoolProperty(name="Include Glaciers", default=False, description = "Include Glaciers (If there are any)")
    col_glArea: bpy.props.FloatProperty(name="Glacier Size Treshold", default = 1, description = "Glaciers smaller than the treshold wont be included")
    col_KeepManifold: bpy.props.BoolProperty(name="Keep Non-Manifold Objects", default=False, description = "Keep Broken/Non-Manifold Water Parts")
    col_PaintMap: bpy.props.BoolProperty(name="Paint Map", default=True, description = "Paint map instead of Generating Separate Objects (Reccomended for MAC users)")
    col_waveHeight: bpy.props.FloatProperty(name="湖面波纹高度 (mm)", default=0.25, min=0.0, max=2.0, description="给湖面叠加几何波纹，0 表示关闭")
    col_bActive: bpy.props.BoolProperty(name="生成真实 3D 建筑", default=True, description="从 OSM 抓取真实建筑轮廓并挤出立体房屋")
    col_bHeight: bpy.props.FloatProperty(name="建筑高度倍率", default=1.0, min=0.1, max=5.0, description="微调微缩建筑的高度")
    col_bMinArea: bpy.props.FloatProperty(name="最小建筑面积 (mm²)", default=0.15, min=0.0, max=100.0, description="过滤过小的零散建筑轮廓")
    col_AutoColor: bpy.props.BoolProperty(name="自动高程分层设色", default=True, description="按海拔和坡度自动分配草甸/岩石/雪顶材质")
    col_ScenePolish: bpy.props.BoolProperty(name="优化场景光影", default=True, description="设置柔和天光与太阳光，让预览色彩更鲜艳")

    mountain_treshold:bpy.props.IntProperty(name="Mountain Treshold", default = 60, min = 0, max = 100,subtype='PERCENTAGE', description="Height Treshold to Color Mountians")
    cl_thickness: bpy.props.FloatProperty(name="Contour Line Thickness", default = 0.2, description = "Thickness of the Contour Line")
    cl_distance: bpy.props.FloatProperty(name="Contour Line distance", default = 2, description = "Distance between Contour lines")
    cl_offset: bpy.props.FloatProperty(name="Contour Line offset", default = 0.0, description = "Offset of the Countour lines")

    show_stats: bpy.props.BoolProperty(name="Additional Info", default=False)
    show_coloring: bpy.props.BoolProperty(name="Include Elements", default=False)
    show_chain: bpy.props.BoolProperty(name="Multi Generation", default=False)
    show_map: bpy.props.BoolProperty(name="Map",default=False)
    show_pin: bpy.props.BoolProperty(name="Pin",default=False)
    show_special: bpy.props.BoolProperty(name="Special",default=False)
    show_postProcess: bpy.props.BoolProperty(name="Post Process", default = False)
    show_api: bpy.props.BoolProperty(name="API", default=False)
    show_attribution: bpy.props.BoolProperty(name="Attribution", default = False)
    show_preset: bpy.props.BoolProperty(name="Preset", default=False)

    cityname: bpy.props.StringProperty(name="Cityname", default="Berlin", description = "Get coordinates of a City")
    pinLat: bpy.props.FloatProperty(name="标记点纬度", default = 48.00)
    pinLon: bpy.props.FloatProperty(name="标记点经度", default = 8.00)

    mapmode: bpy.props.EnumProperty(
        name="区域生成模式",
        items=[
            ('FROMPLANE', "基于物体平面", "根据场景中的平面物体生成地图"),
            ('FROMCENTER', "中心点+半径", "根据中心经纬度和半径公里数生成"),
            ('2POINTS', "两点坐标范围", "根据两个对角线坐标点生成")
        ],
        default='FROMPLANE'
    )

    jMapLat: bpy.props.FloatProperty(name="中心纬度", default = 49.00)
    jMapLon: bpy.props.FloatProperty(name="中心经度", default = 9.00)
    jMapRadius: bpy.props.FloatProperty(name="抓取半径(km)", default = 200)

    jMapLat1: bpy.props.FloatProperty(name="纬度 1", default = 48.00)
    jMapLon1: bpy.props.FloatProperty(name="经度 1", default = 8.00)
    jMapLat2: bpy.props.FloatProperty(name="纬度 2", default = 49.00)
    jMapLon2: bpy.props.FloatProperty(name="经度 2", default = 9.00)

    specialBlend_path: bpy.props.StringProperty(
        name="TP3dSpecial.blend Path",
        description="Select the TP3dSpecial.blend file you got from Patreon",
        default="",
        maxlen=1024,
        subtype='FILE_PATH',  # Enables file selection
        #update = update_collection_items
    )# type: ignore

    # Custom property to store selection
    specialCollectionName: bpy.props.EnumProperty(
        name="specialCollection",
        description="Choose a collection from the external .blend",
        items=dynamic_specialCollection_items
    )# type: ignore

class MY_OT_runGeneration(bpy.types.Operator):
    bl_idname = "wm.run_my_script"
    bl_label = "开始生成"
    bl_description = "根据当前设置生成轨迹和地图模型"

    def execute(self, context):
        props = context.scene.tp3d  # Access stored variables
        
        runGeneration(0)
        
        return {'FINISHED'}

class MY_OT_ExportSTL(bpy.types.Operator):
    bl_idname = "wm.exportstl"
    bl_label = "导出 STL"
    bl_description = "将选中对象导出为单独的STL文件 (不含颜色)"

    def execute(self, context):
        props = context.scene.tp3d  # Access stored variables
        
        state.exportPath = bpy.context.scene.tp3d.get('export_path', None)

        if state.exportPath == None:
            show_message_box("'Export path' is Empty. Please select a Directory For the finished files")
            return {'FINISHED'}
            
        state.exportPath = bpy.path.abspath(state.exportPath)

        if not state.exportPath or state.exportPath == "":
            show_message_box("Export path is empty! Please select a valid folder.")
            return {'FINISHED'}
        if not os.path.isdir(state.exportPath):
            show_message_box(f"Invalid export Directory: {state.exportPath}. Please select a valid Directory.")
            return {'FINISHED'}
        
        if not bpy.context.selected_objects:
            show_message_box("Please select the Object you want to Export")
            return{'FINISHED'}
        
        export_selected_to_STL("STL") 
        
        return {'FINISHED'}

class MY_OT_ExportOBJ(bpy.types.Operator):
    bl_idname = "wm.exportobj"
    bl_label = "Export OBJ"
    bl_description = "Export Selected Objects as Separate OBJ"

    def execute(self, context):
        props = context.scene.tp3d  # Access stored variables
        
        state.exportPath = bpy.context.scene.tp3d.get('export_path', None)

        if state.exportPath == None:
            show_message_box("'Export path' is Empty. Please select a Directory For the finished files")
            return {'FINISHED'}
            
        state.exportPath = bpy.path.abspath(state.exportPath)

        if not state.exportPath or state.exportPath == "":
            show_message_box("Export path is empty! Please select a valid folder.")
            return {'FINISHED'}
        if not os.path.isdir(state.exportPath):
            show_message_box(f"Invalid export Directory: {state.exportPath}. Please select a valid Directory.")
            return {'FINISHED'}
        
        if not bpy.context.selected_objects:
            show_message_box("Please select the Object you want to Export")
            return{'FINISHED'}
        
        export_selected_to_STL("OBJ") 
        
        return {'FINISHED'}

def open_website(self, context):
    webbrowser.open("https://patreon.com/EmGi3D?utm_source=Blender")

class MY_OT_OpenWebsite(bpy.types.Operator):
    bl_idname = "wm.open_website"
    bl_label = "Visit My Website"
    bl_description = "The Patreon Version as Additional Features!"

    def execute(self, context):
        open_website(self, context)
        #self.report({'INFO'}, "Opening website...")
        return {'FINISHED'}

def open_discord(self, context):
    webbrowser.open("https://discord.gg/C67H9EJFbz")

class MY_OT_JoinDiscord(bpy.types.Operator):
    bl_idname = "wm.join_discord"
    bl_label = "Join Discord"
    bl_description = "Discord Community for TrailPrint3D!"

    def execute(self, context):
        open_discord(self, context)
        #self.report({'INFO'}, "Opening website...")
        return {'FINISHED'}

class MY_OT_Rescale(bpy.types.Operator):
    bl_idname = "wm.rescale"
    bl_label = "Rescale the z value"
    bl_description = "Rescales the Elevation the Currently selected objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        multiZ = bpy.context.scene.tp3d.get('rescaleMultiplier', 1)

        selected_objects = [obj for obj in bpy.context.selected_objects if obj.type in {'MESH', 'CURVE'}]
        lowestZ = 1000

        print("Rescaling")
        for obj in selected_objects:
            if obj.type == 'MESH':
                mesh = obj.data
                for i, vert in enumerate(mesh.vertices):
                    if vert.co.z < lowestZ and vert.co.z > 0.1:
                        lowestZ = vert.co.z
            if obj.type == "CURVE":
                if lowestZ == 1000:
                    for spline in obj.data.splines:
                        for point in spline.bezier_points:
                            if point.co.z > 0.1 and point.co.z < lowestZ:
                                lowestZ = point.co.z

        print(f"lowestZ: {lowestZ}")

        for obj in selected_objects:
        
            print(obj.name)
            if lowestZ != 1000 and obj.type == "MESH":
                    bpy.context.view_layer.objects.active = obj  # Make it active
                    bpy.ops.object.mode_set(mode='EDIT')
                    # Access mesh data
                    mesh = bmesh.from_edit_mesh(obj.data)
                    for v in mesh.verts:
                        if v.co.z > 0.1:
                            v.co.z = (v.co.z - lowestZ) * (multiZ) + lowestZ
                    bmesh.update_edit_mesh(obj.data)
            
            bpy.ops.object.mode_set(mode='OBJECT')  # Exit Edit Mode
            
            if lowestZ != 1000 and obj.type =="CURVE":
                # Access curve splines
                for spline in obj.data.splines:
                    for point in spline.bezier_points:
                        if point.co.z > -0.5:
                            point.co.z = (point.co.z - lowestZ) * (multiZ) + lowestZ
                    for point in spline.points:  # For NURBS
                        if point.co.z > -0.5:
                            point.co.z = (point.co.z - lowestZ) * (multiZ) + lowestZ

            bpy.ops.object.mode_set(mode='OBJECT')  # Exit Edit Mode

            if "Elevation Scale" in obj:
                obj["Elevation Scale"] *= multiZ

        print(f"Scaled all elevation points by Factor {multiZ} on {len(selected_objects)} object(s).")

        return {'FINISHED'}

class MY_OT_savePreset(bpy.types.Operator):
    bl_idname="wm.savepreset"
    bl_label = "Save preset"
    bl_description = "Save the current settings as a preset"
    bl_options = {'REGISTER', 'UNDO'}

    user_input: bpy.props.StringProperty(name="Preset name")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "user_input")

    def execute(self,context):
       save_myproperties_to_csv(self.user_input)

       show_message_box("Saved Preset","CHECKMARK", " ")

       return {'FINISHED'}

class MY_OT_loadPreset(bpy.types.Operator):
    bl_idname="wm.loadpreset"
    bl_label = "Load preset"
    bl_description = "Load the current settings as a preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self,context):
        current = bpy.context.scene.preset_list
        load_myproperties_from_csv(current)

        show_message_box("Preset Loaded","CHECKMARK", " ")

        return {'FINISHED'}

class MY_OT_deletePreset(bpy.types.Operator):
    bl_idname="wm.deletepreset"
    bl_label = "Delete preset"
    bl_description = "Delete the current selected preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self,context):
        current = bpy.context.scene.preset_list
        delete_preset_file(current)

        show_message_box("Deleted Selected Preset","CHECKMARK", " ")

        return {'FINISHED'}

class MY_OT_thicken(bpy.types.Operator):
    bl_idname="wm.thicken"
    bl_label = "Thicken Map"
    bl_description = "Make the selected Map thicker"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self,context):
        
        selected_objects = context.selected_objects
        val = bpy.context.scene.tp3d.thickenValue

        bpy.context.tool_settings.mesh_select_mode = (False, False, True)

        bpy.ops.object.select_all(action='DESELECT')
        for zobj in selected_objects:
            zobj.select_set(False)

        if not selected_objects:
            show_message_box("No objects selected.")
            return {'CANCELLED'}

        for zobj in selected_objects:
            # Check if the custom property 'Object type' exists
            if "Object type" in zobj:
                print(zobj.name)
                if zobj["Object type"] == "TRAIL" or zobj["Object type"] == "WATER" or zobj["Object type"] == "FOREST" or zobj["Object type"] == "CITY":
                    zobj.location.z += val
                elif zobj["Object type"] == "MAP" :
                    zobj.select_set(True)
                    bpy.context.view_layer.objects.active = zobj
                    selectBottomFaces(zobj)
                    bpy.ops.mesh.select_more()
                    bpy.ops.mesh.select_all(action='INVERT')
                    mesh = bmesh.from_edit_mesh(zobj.data)
                    
                    verts_to_move = set()
                    for face in mesh.faces:
                        if face.select:
                            verts_to_move.update(face.verts)

                    for vert in verts_to_move:
                        vert.co.z += val
                    bpy.ops.object.mode_set(mode='OBJECT')
                    bpy.ops.object.select_all(action='DESELECT')
                    zobj.select_set(False)
                    zobj["minThickness"] += val
                    
        bpy.context.view_layer.objects.active = selected_objects[0]
        for zobj in selected_objects:
            zobj.select_set(True)
            
        return {'FINISHED'}

class MY_OT_PinCoords(bpy.types.Operator):
    bl_idname="wm.pincoords"
    bl_label = "PinCoords"
    bl_description = "Place a Pin on a Coordinate"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        
        minThickness = bpy.context.scene.tp3d.minThickness

        centerlat = bpy.context.scene.tp3d.pinLat
        centerlon = bpy.context.scene.tp3d.pinLon
        
        xp,yp,zp = convert_to_blender_coordinates(float(centerlat),float(centerlon),0,0)
        name = "Pin_" + str(round(centerlat,2)) + "." + str(round(centerlon,2))

        #Delete existing object with same name (optional)
        if name in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)

        #Creatin the Cone
        bpy.ops.mesh.primitive_cone_add(
            vertices=16,
            radius1=0.4,
            radius2=0.8,
            depth=4,
            location=(xp, yp, minThickness + 2)  # Position base at Z=0
        )
        pin = bpy.context.active_object
        pin.name = name

        return {'FINISHED'}

class MY_OT_MagnetHoles(bpy.types.Operator):
    bl_idname = "wm.magnetholes"
    bl_label = "Magnet Holes"
    bl_options = {'REGISTER', 'UNDO'}
    
    
    def execute(self,context):

        selected_objects = context.selected_objects

        if not selected_objects:
            show_message_box("No objects selected")
            #return{'FINISHED'}
            return{'FINISHED'}

        
        
        bpy.ops.object.select_all(action='DESELECT')
        for zobj in selected_objects:
            zobj.select_set(False)

        for zobj in selected_objects:

            if zobj.type != 'MESH':
                continue

            zobj.select_set(True)
            bpy.context.view_layer.objects.active = zobj

            obj_size = bpy.context.scene.tp3d.objSize

            #Check for selection and custom property
            if zobj:
                if "objSize" in zobj.keys():
                    obj_size = zobj["objSize"]
            elif not zobj:
                    print("Select a Map.")
                    return{'FINISHED'}
            
            if "MagnetHoles" not in zobj.keys():
                continue

            if zobj["MagnetHoles"] == True:
                continue

            magnetDiameter = bpy.context.scene.tp3d.magnetDiameter
            magnetHeight = bpy.context.scene.tp3d.magnetHeight

            #Flip normals and Get bottom faces
            selectBottomFaces(zobj)

            #get the lowest zValue of one the faces
            zValue = 0

            # Switch to Edit Mode
            bpy.ops.object.mode_set(mode='EDIT')
            mesh = bmesh.from_edit_mesh(zobj.data)

            # Get the world matrix to convert local to global coordinates
            world_matrix = zobj.matrix_world

            # Collect global Z-values of selected faces
            z_values = [
                (world_matrix @ face.calc_center_median()).z
                for face in mesh.faces if face.select
            ]
            
            zValue = min(z_values)
            
            bpy.ops.object.mode_set(mode='OBJECT')
            
            #Set 3D cursor to object's origin
            bpy.context.scene.cursor.location = zobj.location

            #Create 4 cylinders around the object
            radius = obj_size / 3
            angle_step = math.radians(90)
            created_cylinders = []

            for i in range(4):
                angle = i * angle_step
                offset_x = math.cos(angle) * radius
                offset_y = math.sin(angle) * radius
                pos = zobj.location + Vector((offset_x, offset_y, zValue))
                pos = zobj.location + Vector((offset_x, offset_y, 0))

                bpy.ops.mesh.primitive_cylinder_add(
                    radius=magnetDiameter / 2,
                    depth=magnetHeight*2,
                    location=pos
                )
                cyl = bpy.context.active_object
                created_cylinders.append(cyl)

            #Merge cylinders into one object
            bpy.ops.object.select_all(action='DESELECT')
            for cyl in created_cylinders:
                cyl.select_set(True)
            bpy.context.view_layer.objects.active = created_cylinders[0]
            bpy.ops.object.join()
            merged_cylinders = bpy.context.active_object

            #Perform boolean difference
            bpy.ops.object.select_all(action='DESELECT')
            zobj.select_set(True)
            bpy.context.view_layer.objects.active = zobj

            bool_mod = zobj.modifiers.new(name="MagnetCutout", type='BOOLEAN')
            bool_mod.operation = 'DIFFERENCE'
            bool_mod.object = merged_cylinders

            bpy.ops.object.modifier_apply(modifier=bool_mod.name)

            #Cleanup - delete the merged cutter object
            bpy.data.objects.remove(merged_cylinders, do_unlink=True)

            zobj["MagnetHoles"] = True

            bpy.ops.object.select_all(action='DESELECT')
            zobj.select_set(False)

            print("Shlong")

        bpy.context.view_layer.objects.active = selected_objects[0]
        for zobj in selected_objects:
            zobj.select_set(True)
        
        print("Magnet holes Added")
        
        return{'FINISHED'}

class MY_OT_Dovetail(bpy.types.Operator):
    bl_idname = "wm.dovetail"
    bl_label = "Dovetail"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self,context):

        selected_objects = context.selected_objects

        if not selected_objects:
            show_message_box("No objects selected")
            return{'FINISHED'}
        
        bpy.ops.object.select_all(action='DESELECT')
        for zobj in selected_objects:
            zobj.select_set(False)
        
        for zobj in selected_objects:

            if zobj.type != 'MESH':
                continue
            
            if "Dovetail" not in zobj.keys():
                continue

            if zobj["Dovetail"] == True:
                continue

            zobj.select_set(True)
            bpy.context.view_layer.objects.active = zobj
            
            #Check for selection and custom property
            if zobj:
                if "objSize" not in zobj.keys():
                    break
                        
                obj_size = zobj["objSize"]

            dovetailSize = 15
            dovetailHeight = 3
            
            if obj_size <= 50:
                dovetailSize = 5
            elif obj_size <= 75:
                dovetailSize = 10

            #Flip normals and Get bottom faces
            selectBottomFaces(zobj)

            #get the lowest zValue of one the faces
            zValue = 0

            # Switch to Edit Mode
            #bpy.ops.object.mode_set(mode='EDIT')
            mesh = bmesh.from_edit_mesh(zobj.data)

            # Get the world matrix to convert local to global coordinates
            world_matrix = zobj.matrix_world

            # Collect global Z-values of selected faces
            z_values = [
                (world_matrix @ face.calc_center_median()).z
                for face in mesh.faces if face.select
            ]
            
            zValue = min(z_values)

            bpy.ops.object.mode_set(mode='OBJECT')
            
            #Set 3D cursor to object's origin
            bpy.context.scene.cursor.location = zobj.location

            #Create 4 cylinders around the object
            radius = obj_size/2 * 0.866 - dovetailSize/2
            angle_step = math.radians(60)
            steps = 6
            created_cylinders = []

            for i in range(steps):
                angle = i * angle_step + math.radians(30)
                offset_x = math.cos(angle) * radius
                offset_y = math.sin(angle) * radius
                #pos = zobj.location + Vector((offset_x, offset_y, zValue + dovetailHeight/2))
                pos = zobj.location + Vector((offset_x, offset_y, 0 + dovetailHeight/2))
                rotation = Euler((0, 0, angle - math.radians(90)), 'XYZ')

                bpy.ops.mesh.primitive_cylinder_add(
                    vertices = 3,
                    radius=dovetailSize,
                    depth=dovetailHeight,
                    location=pos,
                    rotation = rotation
                )
                cyl = bpy.context.active_object
                created_cylinders.append(cyl)
            
            #Merge cylinders into one object
            bpy.ops.object.select_all(action='DESELECT')
            for cyl in created_cylinders:
                cyl.select_set(True)
            bpy.context.view_layer.objects.active = created_cylinders[0]
            bpy.ops.object.join()
            merged_cylinders = bpy.context.active_object

            #Select top faces of the Triangles to scale them up slightly
            selectTopFaces(merged_cylinders)

            mesh = bmesh.from_edit_mesh(merged_cylinders.data)
            # Scale factor
            scale_factor = 1.05

            # Scale each selected face from its own center
            for face in mesh.faces:
                if face.select:
                    center = face.calc_center_median()
                    for vert in face.verts:
                        direction = vert.co - center
                        vert.co = center + direction * scale_factor

            # Update the mesh
            bmesh.update_edit_mesh(merged_cylinders.data, loop_triangles=False)

            bpy.ops.object.mode_set(mode='OBJECT')

            #Perform boolean difference
            bpy.ops.object.select_all(action='DESELECT')
            zobj.select_set(True)
            bpy.context.view_layer.objects.active = zobj

            bool_mod = zobj.modifiers.new(name="DovetailCutout", type='BOOLEAN')
            bool_mod.operation = 'DIFFERENCE'
            bool_mod.object = merged_cylinders
            
            zobj["Dovetail"] = True

            bpy.ops.object.modifier_apply(modifier=bool_mod.name)

            #Cleanup - delete the merged cutter object
            bpy.data.objects.remove(merged_cylinders, do_unlink=True)

            bpy.ops.object.select_all(action='DESELECT')
            zobj.select_set(False)
        
        bpy.context.view_layer.objects.active = selected_objects[0]
        for zobj in selected_objects:
            zobj.select_set(True)
        
        print("Dovetail Added")
        
        return{"FINISHED"}

class MY_OT_TerrainDummy(bpy.types.Operator):
    bl_idname = "wm.dummy"
    bl_label = "Dummy Operator"
    def execute(self,context):
        show_message_box("This Feature is Exclusive for Patreon Supporters")
        return{"FINISHED"}

class MY_OT_BottomMark(bpy.types.Operator):
    bl_idname = "wm.bottommark"
    bl_label = "Bottom Mark"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self,context):

        selected_objects = context.selected_objects

        bottomMarkCutout = bpy.context.scene.tp3d.bottomMarkCutout

        if not selected_objects:
            show_message_box("No objects selected")
            return{'FINISHED'}
        
        bpy.ops.object.select_all(action='DESELECT')
        for zobj in selected_objects:
            zobj.select_set(False)

        generated = False
        for zobj in selected_objects:
            
            #Check for selection and custom property
            if "BottomMark" not in zobj.keys():
                continue

            if zobj["BottomMark"] == True:
                continue

            if zobj.type == "MESH" and "objSize" in zobj:

                zobj.select_set(True)
                bpy.context.view_layer.objects.active = zobj

                mark = BottomText(zobj)
                generated = True

                if bottomMarkCutout == True:

                    mark.scale.z = 2
                    recalculateNormals(mark)
                    # Add boolean modifier
                    bool_mod = zobj.modifiers.new(name="Boolean", type='BOOLEAN')
                    bool_mod.object = mark
                    bool_mod.operation = 'DIFFERENCE'
                    bool_mod.solver = 'EXACT'

                    bpy.context.view_layer.objects.active = zobj
                    bpy.ops.object.modifier_apply(modifier=bool_mod.name)

                    bpy.data.objects.remove(mark, do_unlink=True)
                
                bpy.ops.object.select_all(action='DESELECT')
                zobj.select_set(False)
            
        if generated == False:
            show_message_box("Not a valid Object selected")

        bpy.context.view_layer.objects.active = selected_objects[0]
        for zobj in selected_objects:
            zobj.select_set(True)
        
        return{'FINISHED'}

class MY_OT_ColorMountain(bpy.types.Operator):
    bl_idname="wm.colormountain"
    bl_label = "Color Mountains"
    bl_description = "Color Mountains above a certain Treshold"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self,context):
        selected_objects = bpy.context.selected_objects
        if not selected_objects:
            show_message_box("No Object Selected. Please select a Map first")
            return {'CANCELLED'}

        threshold = bpy.context.scene.tp3d.mountain_treshold
        for obj in selected_objects:
            if obj.type == 'MESH' and obj.get("Object type") == "MAP":
                apply_hypsometric_tint(obj, threshold)
        return {'FINISHED'}

class MY_OT_ContourLines(bpy.types.Operator):
    bl_idname="wm.contourlines"
    bl_label = "Contour Lines"
    bl_description = "Color Mountains above a certain Treshold"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self,context):
        
        selected_objects = bpy.context.selected_objects
        cl_thickness = bpy.context.scene.tp3d.cl_thickness
        cl_distance = bpy.context.scene.tp3d.cl_distance
        cl_offset = bpy.context.scene.tp3d.cl_offset

        size = bpy.context.scene.tp3d.objSize
        
        if not selected_objects:
            show_message_box("No Object Selected. Please select a Map first")
            return {'CANCELLED'}

        for obj in selected_objects:

            if not "Object type" in obj:
                continue
            if obj["Object type"] != "MAP":
                continue

            objs = list(bpy.context.scene.objects)
            for o in objs:
                if "Object type" in o and "PARENT" in o:
                    if o["PARENT"] == obj and  o["Object type"] == "LINES":
                        bpy.data.objects.remove(o, do_unlink=True)

            # Deselect everything
            bpy.ops.object.select_all(action='DESELECT')
            
            # Create plane at 3D cursor
            bpy.ops.mesh.primitive_plane_add(size=size + 10, enter_editmode=False, align='WORLD',
                                            location=bpy.context.scene.cursor.location)
            plane = bpy.context.active_object
            plane.name = "CuttingPlane"
            plane.location.z += cl_offset
            
            # Add Array modifier in Z direction
            array_mod = plane.modifiers.new(name="ArrayZ", type='ARRAY')
            array_mod.relative_offset_displace = (0, 0, 0)   # disable relative offset
            array_mod.constant_offset_displace = (0, 0, cl_distance)   # fixed step in Z
            array_mod.use_relative_offset = False
            array_mod.use_constant_offset = True
            array_mod.count = 100  # you can adjust how many slices
            
            # Add Solidify modifier for thickness
            solidify_mod = plane.modifiers.new(name="Solidify", type='SOLIDIFY')
            solidify_mod.thickness = cl_thickness
            
            # Apply modifiers up to solidify
            bpy.context.view_layer.objects.active = plane
            bpy.ops.object.modifier_apply(modifier=array_mod.name)
            bpy.ops.object.modifier_apply(modifier=solidify_mod.name)
            
            # Add Boolean modifier with INTERSECT mode
            bool_mod = plane.modifiers.new(name="Boolean", type='BOOLEAN')
            bool_mod.operation = 'INTERSECT'
            bool_mod.solver = 'MANIFOLD'  # or 'EXACT'
            bool_mod.use_self = False
            bool_mod.use_hole_tolerant = True  # helps with manifold issues
            bool_mod.object = obj

            plane.name = obj.name + "_LINES"

            mat = bpy.data.materials.get("WHITE")
            plane.data.materials.clear()
            plane.data.materials.append(mat)

            writeMetadata(plane,"LINES")
            plane["PARENT"] = obj
            
            # Apply Boolean
            bpy.context.view_layer.objects.active = plane
            
            bpy.ops.object.modifier_apply(modifier=bool_mod.name)
        
        bpy.ops.object.select_all(action='DESELECT')
        for obj in selected_objects:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = selected_objects[0]
            
        return {'FINISHED'}

class MY_PT_Generate(bpy.types.Panel):
    bl_label = "创建地图"
    bl_idname = "PT_EmGi_3DPath+"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "TrailPrint3D"
    
    def draw(self, context):
        layout = self.layout
        props = context.scene.tp3d  # Get properties

        # Add input fields
        layout.label(text = "开发者: Bamboo-fiber")
        layout.label(text = "版本: 2.6.0（CN）")
        layout.separator() 
        
        # Add the script execution button
        layout.label(text = "生成模型")
        layout.operator("wm.run_my_script", text="点击生成模型", icon='DISC')
        
        box = layout.box()
        box.prop(props, "file_path", icon = "ANIM")
        box.prop(props, "export_path", icon = "FILE_FOLDER")
        box.prop(props, "trailName", icon = "SORTALPHA")
        
        # Shape Selection
        box.prop(props, "shape")
        box.separator()

        # --- MODIFIED SECTION START ---
        # Change the label based on the selected shape
        if props.shape == "CIRCLE":
            box.prop(props, "objSize", text="圆形直径 (mm)")
        elif props.shape == "SQUARE":
            box.prop(props, "objSize", text="正方形边长 (mm)")
        elif props.shape == "HEXAGON":
            box.prop(props, "objSize", text="六边形宽度 (mm)")
        else:
            box.prop(props, "objSize") # Default fallback
        # --- MODIFIED SECTION END ---

        box.prop(props, "num_subdivisions")
        box.prop(props, "scaleElevation")
        box.prop(props, "pathThickness")
        
        box.prop(props, "scalemode")
        if props.scalemode == "FACTOR":
            box.prop(props, "pathScale")
        elif props.scalemode == "COORDINATES":
            row = box.row()
            row.prop(props,"scaleLat1")
            row.prop(props,"scaleLon1")
            row = box.row()
            row.prop(props,"scaleLat2")
            row.prop(props,"scaleLon2")
        elif props.scalemode == "SCALE":
            box.prop(props, "pathScale")
        else:
            box.label(text=props.scalemode)

        box.prop(props, "overwritePathElevation") 

        layout.label(text = props.o_time, icon = "TIME")
        layout.label(text = "------------------------------")

class MY_PT_Advanced(bpy.types.Panel):
    bl_label = "高级功能"
    bl_idname = "PT_Advanced"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "TrailPrint3D"
    
    def draw(self, context):
        layout = self.layout
        props = context.scene.tp3d  # Get properties
        
        # STL EXPORT
        box = layout.box()
        box.label(text = "手动导出选中项")
        box.operator("wm.exportstl", text="导出 STL", icon="EXPORT")
        box.operator("wm.exportobj", text="导出 OBJ", icon = "EXPORT")

        # MAP 设置部分
        layout.prop(props,"show_map", text="地图详细设置", icon="TRIA_DOWN" if props.show_map else "TRIA_RIGHT")
        if props.show_map:
            box = layout.box()
            box.prop(props, "fixedElevationScale", text="固定高程比例(10mm)")
            box.prop(props, "minThickness", text="底座物理厚度")
            box.prop(props, "shapeRotation", text="形状旋转")
            box.prop(props, "xTerrainOffset", text="地形 X 偏移")
            box.prop(props, "yTerrainOffset", text="地形 Y 偏移")
            box.prop(props, "singleColorMode", text="单色打印模式")
            box.prop(props, "tolerance", text="轨迹容差")
            box.prop(props, "disableCache", text="禁用缓存")
            box.prop(props, "ccacheSize", text="缓存大小")
            box.separator()

            box.label(text="自定义范围地图")
            if bpy.context.scene.tp3d.sScaleHor != 0: # 修正判断逻辑
                box.prop(props, "mapmode", text="生成模式")
                if props.mapmode == "FROMPLANE":
                    box.operator("wm.dummy", text = "从选区创建地图", icon = "OBJECT_DATA")
                    box.prop(props,"indipendendTiles", text="独立分块")
                elif props.mapmode == "FROMCENTER":
                    row = box.row()
                    row.prop(props, "jMapLat", text="中心纬度") # 强制中文显示
                    row.prop(props, "jMapLon", text="中心经度") # 强制中文显示
                    box.prop(props, "jMapRadius", text="抓取半径(km)")
                elif props.mapmode == "2POINTS":
                    row = box.row()
                    row.prop(props, "jMapLat1")
                    row.prop(props, "jMapLon1")
                    row = box.row()
                    row.prop(props, "jMapLat2")
                    row.prop(props, "jMapLon2")
            layout.separator()

        # 元素包含 (水体/森林/建筑) 部分
        layout.prop(props,"show_coloring", text="地图元素包含", icon="TRIA_DOWN" if props.show_coloring else "TRIA_RIGHT")
        if props.show_coloring:
            boxer = layout.box()
            box = boxer.box()
            box.label(text = "水体设置")
            box.prop(props, "col_wActive", text="包含水体")
            box.prop(props, "col_wArea", text="面积过滤阈值")
            box.prop(props, "col_waveHeight", text="湖面波纹高度 (mm)")
            
            box = boxer.box()
            box.label(text = "森林设置")
            box.prop(props, "col_fActive", text="包含森林")
            box.prop(props, "col_fArea", text="面积过滤阈值")
            
            box = boxer.box()
            box.label(text = "建筑/城市设置")
            box.prop(props, "col_cActive", text="包含城市用地")
            box.prop(props, "col_cArea", text="面积过滤阈值")
            box.prop(props, "col_bActive", text="生成真实 3D 建筑")
            if props.col_bActive:
                box.prop(props, "col_bHeight", text="建筑高度倍率")
                box.prop(props, "col_bMinArea", text="最小建筑面积")
            
            boxer.prop(props,"col_PaintMap", text="直接绘制在地图上")

        # PIN 标记点部分
        layout.prop(props,"show_pin", text="标记点设置", icon="TRIA_DOWN" if props.show_pin else "TRIA_RIGHT")
        if props.show_pin:
            box = layout.box()
            box.label(text="通过坐标放置标记点") # 如果这里是英文请修改
            row = box.row()
            row.prop(props, "pinLat", text="纬度") # 添加 text="..." 强制指定中文
            row.prop(props, "pinLon", text="经度") # 添加 text="..." 强制指定中文
            box.operator("wm.pincoords", text = "在坐标处放置标记点", icon = "PINNED")

        # 后期处理部分
        layout.prop(props,"show_postProcess", text="后期处理", icon = "TRIA_DOWN" if props.show_postProcess else "TRIA_RIGHT")
        if props.show_postProcess:
            box = layout.box()
            box.label(text="山脉与地形效果")
            box.prop(props,"col_AutoColor", text="自动高程分层设色")
            box.prop(props,"col_ScenePolish", text="优化场景光影")
            box.prop(props,"mountain_treshold", text="山脉上色阈值")
            box.operator("wm.colormountain", text="高海拔上色", icon = "RNDCURVE")
            box.separator()
            box.prop(props,"cl_thickness", text="等高线粗细")
            box.prop(props,"cl_distance", text="等高线间距")
            box.operator("wm.contourlines", text="生成等高线", icon = "ALIGN_JUSTIFY")
            box.separator()
            box.operator("wm.magnetholes", text="生成磁铁孔", icon = "SNAP_OFF")
            box.operator("wm.dovetail", text="生成燕尾榫", icon = "SHAPEKEY_DATA")
            box.operator("wm.bottommark", text="生成底部文字", icon = "SMALL_CAPS")

        # 统计信息部分
        layout.prop(props,"show_stats", text="统计与 API 信息", icon="TRIA_DOWN" if props.show_stats else "TRIA_RIGHT")
        if props.show_stats:
            box = layout.box()
            box.label(text=props.o_verticesPath)
            box.label(text=props.o_verticesMap)
            box.label(text=f"水平缩放: {props.sScaleHor}")
            box.label(text=props.o_time)
            box.label(text=props.o_apiCounter_OpenTopoData)

class MY_PT_Shapes(bpy.types.Panel):
    bl_label = "形状附加设置"  # 修改这里，原词是 "Additional Shape Settings"
    bl_idname = "PT_ShapeSettings"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "TrailPrint3D"
    
    def draw(self, context):
        layout = self.layout
        props = context.scene.tp3d  # Get properties
        
        if props.shape == "HEXAGON INNER TEXT" or props.shape == "HEXAGON OUTER TEXT" or props.shape == "OCTAGON OUTER TEXT" or props.shape == "HEXAGON FRONT TEXT": 
            if not props.textFont:
                props.textFont = r"C:\Windows\Fonts\msyhbd.ttc"
            # 修改以下显示文字
            layout.prop(props, "textFont", text="选择字体") 
            layout.prop(props, "textSize", text="文本大小")
            layout.prop(props, "textSizeTitle", text="标题大小")
            layout.separator()
            layout.label(text = "手动覆盖文本内容:") # 修改这里，原词是 "Overwrite text:"
            layout.prop(props, "overwriteLength", text="覆盖长度文字")
            layout.prop(props, "overwriteHeight", text="覆盖海拔文字")
            layout.prop(props, "overwriteTime", text="覆盖耗时文字")
            layout.prop(props, "plateThickness", text="底盘厚度")
            layout.prop(props, "outerBorderSize", text="外边框占比(%)")
            layout.prop(props, "plateInsertValue", text="底座切口深度")
            layout.prop(props, "text_angle_preset", text="文字旋转角度")

class OBJECT_OT_ShowCustomPropsPopup(bpy.types.Operator):
    bl_idname = "object.show_custom_props_popup"
    bl_label = "Generation Settings"
    bl_description = "Show what Settings were used to Generate this Object (With Map object Selected)"
    bl_options = {'REGISTER'}

    MAX_PER_COLUMN = 25
    NORMAL_WIDTH = 400
    DOUBLE_WIDTH = 800

    def draw(self, context):
        layout = self.layout
        obj = context.active_object

        if not obj:
            layout.label(text="No active object.", icon="ERROR")
            return

        custom_props = [k for k in obj.keys() if not k.startswith("_")]

        if not custom_props:
            layout.label(text="No custom properties found. Please Select a Map", icon="INFO")
            return

        total = len(custom_props)

        if total > self.MAX_PER_COLUMN:
            split = layout.split(factor=0.5)
            col1 = split.column(align=True)
            col2 = split.column(align=True)

            mid = (total + 1) // 2

            for col, chunk in zip((col1, col2), (custom_props[:mid], custom_props[mid:])):
                for key in chunk:
                    row = col.row()
                    row.label(text=key + ":", icon='DOT')
                    row.label(text=str(obj[key]))
        else:
            col = layout.column(align=True)
            for key in custom_props:
                row = col.row()
                row.label(text=key + ":", icon='DOT')
                row.label(text=str(obj[key]))

    def execute(self, context):
        return {'FINISHED'}

    def invoke(self, context, event):
        obj = context.active_object
        custom_props = [k for k in obj.keys() if not k.startswith("_")] if obj else []
        width = self.DOUBLE_WIDTH if len(custom_props) > self.MAX_PER_COLUMN else self.NORMAL_WIDTH
        return context.window_manager.invoke_props_dialog(self, width=width)

def register():
    bpy.utils.register_class(MyProperties)
    bpy.types.Scene.tp3d = bpy.props.PointerProperty(type=MyProperties)

    bpy.utils.register_class(MY_OT_runGeneration)
    bpy.utils.register_class(MY_OT_ExportSTL)
    bpy.utils.register_class(MY_OT_ExportOBJ)
    bpy.utils.register_class(MY_PT_Generate)
    bpy.utils.register_class(MY_PT_Advanced)
    bpy.utils.register_class(MY_OT_OpenWebsite)
    bpy.utils.register_class(MY_OT_JoinDiscord)
    bpy.utils.register_class(MY_OT_Rescale)
    bpy.utils.register_class(OBJECT_OT_ShowCustomPropsPopup)
    bpy.utils.register_class(MY_OT_PinCoords)
    bpy.utils.register_class(MY_OT_TerrainDummy)
    bpy.utils.register_class(MY_OT_MagnetHoles)
    bpy.utils.register_class(MY_OT_Dovetail)
    bpy.utils.register_class(MY_OT_thicken)
    bpy.utils.register_class(MY_OT_BottomMark)
    bpy.utils.register_class(MY_OT_ColorMountain)
    bpy.utils.register_class(MY_OT_ContourLines)
    bpy.utils.register_class(MY_OT_savePreset)
    bpy.utils.register_class(MY_OT_loadPreset)
    bpy.utils.register_class(MY_OT_deletePreset)

def unregister():
    del bpy.types.Scene.tp3d
    bpy.utils.unregister_class(MyProperties)

    bpy.utils.unregister_class(MY_OT_runGeneration)
    bpy.utils.unregister_class(MY_OT_ExportSTL)
    bpy.utils.unregister_class(MY_OT_ExportOBJ)
    bpy.utils.unregister_class(MY_PT_Generate)
    bpy.utils.unregister_class(MY_PT_Advanced)
    bpy.utils.unregister_class(MY_OT_OpenWebsite)
    bpy.utils.unregister_class(MY_OT_JoinDiscord)
    bpy.utils.unregister_class(MY_OT_Rescale)
    bpy.utils.unregister_class(OBJECT_OT_ShowCustomPropsPopup)
    bpy.utils.unregister_class(MY_OT_PinCoords)
    bpy.utils.unregister_class(MY_OT_TerrainDummy)
    bpy.utils.unregister_class(MY_OT_MagnetHoles)
    bpy.utils.unregister_class(MY_OT_Dovetail)
    bpy.utils.unregister_class(MY_OT_thicken)
    bpy.utils.unregister_class(MY_OT_BottomMark)
    bpy.utils.unregister_class(MY_OT_ColorMountain)
    bpy.utils.unregister_class(MY_OT_ContourLines)
    bpy.utils.unregister_class(MY_OT_savePreset)
    bpy.utils.unregister_class(MY_OT_loadPreset)
    bpy.utils.unregister_class(MY_OT_deletePreset)

def save_myproperties_to_csv(filename):
    """
    Save all writable properties of a MyProperties instance to a CSV file.
    Each row is: property_name , value
    """
    folder = os.path.join(bpy.utils.user_resource('CONFIG'), "presets")
    os.makedirs(folder, exist_ok=True)

    filepath = os.path.join(folder, filename + ".csv")

    props = bpy.context.scene.tp3d

    print(filepath)

    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["property", "value"])  # header

        for p in props.bl_rna.properties:
            name = p.identifier
            if name == "rna_type" or p.is_readonly:
                continue

            try:
                value = getattr(props, name)
            except:
                continue

            # Convert lists/tuples to string
            if isinstance(value, (list, tuple)):
                value = ",".join(map(str, value))

            writer.writerow([name, value])

def load_myproperties_from_csv(filename):
    """
    Load all properties from a CSV file and overwrite the values in MyProperties.
    """
    folder = os.path.join(bpy.utils.user_resource('CONFIG'), "presets")
    filepath = os.path.join(folder, filename + ".csv")

    if not os.path.isfile(filepath):
        print("Preset file not found:", filepath)
        return

    props = bpy.context.scene.tp3d

    with open(filepath, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)  # skip header

        for row in reader:
            if len(row) < 2:
                continue

            name, value = row[0], row[1]

            if not hasattr(props, name):
                continue  # skip unknown properties

            current = getattr(props, name)

            try:
                # Convert back to correct type
                if isinstance(current, bool):
                    value = value.lower() == "true"
                
                elif isinstance(current, int):
                    value = int(value)
                
                elif isinstance(current, float):
                    value = float(value)
                
                elif isinstance(current, (list, tuple)):
                    # Split list stored as comma-separated string
                    value = [float(v) for v in value.split(",")]
                
                # strings stay strings
            except:
                # Failed conversion → keep original
                continue

            try:
                setattr(props, name, value)
            except:
                pass

def delete_preset_file(preset_name):
    """
    Deletes a preset .csv file from the Blender CONFIG/presets folder.
    preset_name = name WITHOUT extension
    """
    folder = os.path.join(bpy.utils.user_resource('CONFIG'), "presets")
    filepath = os.path.join(folder, preset_name + ".csv")

    if not os.path.isfile(filepath):
        print("File not found:", filepath)
        return False

    try:
        os.remove(filepath)
        print("Deleted:", filepath)
        return True
    except Exception as e:
        print("Error deleting file:", e)
        return False
