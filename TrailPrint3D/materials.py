"""材质配色、程序化纹理与地形高程分层设色。改配色优先看这里。"""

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

def apply_hypsometric_tint(map_obj, threshold=60):
    """按高程与坡度给地形分层上色：草甸/岩石/高山/雪顶，保留已有 OSM 元素材质。"""
    if map_obj.type != 'MESH' or not map_obj.data.vertices:
        return

    mesh = map_obj.data
    zs = [v.co.z for v in mesh.vertices]
    min_z, max_z = min(zs), max(zs)
    diff = max_z - min_z
    if diff < 0.5:
        print("地形高差过小，跳过高程分层设色")
        return

    # 确保四个地形材质槽存在
    terrain_names = ["BASE", "MOUNTAIN", "MOUNTAIN_HIGH", "GLACIER"]
    for mname in terrain_names:
        if bpy.data.materials.get(mname) is None:
            setupColors()
            break
    for mname in terrain_names:
        if mname not in [m.name for m in mesh.materials if m]:
            mesh.materials.append(bpy.data.materials[mname])
    slot = {mname: mesh.materials.find(mname) for mname in terrain_names}

    rock_start = max(0.15, min(0.90, threshold / 100.0))
    high_start = rock_start + (1.0 - rock_start) * 0.55
    snow_start = 0.90
    # 平坦地区不出雪顶，避免整块发白
    allow_snow = diff > 4.0

    counted = 0
    for poly in mesh.polygons:
        current = mesh.materials[poly.material_index].name if poly.material_index < len(mesh.materials) and mesh.materials[poly.material_index] else ""
        if current not in terrain_names:
            continue  # 水面/森林/城市等 OSM 覆盖层不参与高程设色
        avg_z = sum(mesh.vertices[i].co.z for i in poly.vertices) / len(poly.vertices)
        norm = (avg_z - min_z) / diff
        # 陡坡露出岩石，让山脊更有层次
        steep = poly.normal.z < 0.55
        if allow_snow and norm >= snow_start and not steep:
            target = "GLACIER"
        elif norm >= high_start or (steep and norm >= rock_start + 0.08):
            target = "MOUNTAIN_HIGH"
        elif norm >= rock_start or steep:
            target = "MOUNTAIN"
        else:
            target = "BASE"
        poly.material_index = slot[target]
        counted += 1

    print(f"高程分层设色完成: {counted} 个面, 高差 {diff:.2f}mm")

def _setup_material(mat_name):
    """取得或新建材质，清空旧节点后返回 (mat, nodes, links, bsdf)。每次生成重设，避免节点堆积。"""
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not bsdf:
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    output = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL'), None)
    if not output:
        output = nodes.new(type="ShaderNodeOutputMaterial")
    for node in list(nodes):
        if node not in (bsdf, output):
            nodes.remove(node)
    if not bsdf.outputs["BSDF"].is_linked:
        links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    bsdf.location = (240, 0)
    output.location = (560, 0)
    return mat, nodes, links, bsdf

def _add_color_variation(nodes, links, bsdf, color_a, color_b, scale=0.25, detail=4.0):
    """用物体坐标噪声在两种相近色之间过渡，避免纯色塑料感。返回噪声节点供凹凸复用。"""
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-760, 120)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-540, 120)
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    noise.inputs["Roughness"].default_value = 0.6
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-280, 120)
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = color_a
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = color_b
    links.new(tex.outputs["Object"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return noise

def setupColors():
    # 鲜艳自然配色：草甸 / 森林 / 岩石 / 高山 / 雪顶 / 城市 / 屋顶
    terrain_palette = {
        "BASE":          ((0.05, 0.48, 0.05, 1), (0.16, 0.76, 0.08, 1), 0.22, 0.85),
        "FOREST":        ((0.01, 0.18, 0.03, 1), (0.04, 0.38, 0.06, 1), 0.32, 0.90),
        "MOUNTAIN":      ((0.36, 0.33, 0.28, 1), (0.58, 0.52, 0.44, 1), 0.18, 0.88),
        "MOUNTAIN_HIGH": ((0.22, 0.21, 0.21, 1), (0.42, 0.38, 0.35, 1), 0.25, 0.85),
        "GLACIER":       ((0.78, 0.90, 1.00, 1), (0.98, 0.99, 1.00, 1), 0.18, 0.42),
        "CITY":          ((0.72, 0.58, 0.34, 1), (0.88, 0.74, 0.46, 1), 0.35, 0.90),
        "BUILDING_ROOF": ((0.62, 0.12, 0.06, 1), (0.86, 0.26, 0.10, 1), 0.55, 0.75),
    }
    for mat_name, (color_a, color_b, scale, rough) in terrain_palette.items():
        _, nodes, links, bsdf = _setup_material(mat_name)
        noise = _add_color_variation(nodes, links, bsdf, color_a, color_b, scale)
        bsdf.inputs["Roughness"].default_value = rough
        bump = nodes.new("ShaderNodeBump")
        bump.location = (0, -220)
        bump.inputs["Strength"].default_value = 0.12 if mat_name not in ("GLACIER", "BUILDING_ROOF") else 0.06
        bump.inputs["Distance"].default_value = 0.10
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # 水面：交错波纹法线 + 低粗糙度 + 清漆，形成波光粼粼的高光
    _, nodes, links, bsdf = _setup_material("WATER")
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-900, 0)
    wave_a = nodes.new("ShaderNodeTexWave")
    wave_a.location = (-660, 220)
    wave_a.wave_type = 'BANDS'
    wave_a.bands_direction = 'X'
    wave_a.inputs["Scale"].default_value = 0.28
    wave_a.inputs["Distortion"].default_value = 3.5
    wave_a.inputs["Detail"].default_value = 2.0
    wave_b = nodes.new("ShaderNodeTexWave")
    wave_b.location = (-660, -40)
    wave_b.wave_type = 'BANDS'
    wave_b.bands_direction = 'Y'
    wave_b.inputs["Scale"].default_value = 0.42
    wave_b.inputs["Distortion"].default_value = 4.2
    wave_b.inputs["Detail"].default_value = 2.0
    add = nodes.new("ShaderNodeMath")
    add.location = (-420, 80)
    add.operation = 'ADD'
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-200, 260)
    ramp.color_ramp.elements[0].position = 0.15
    ramp.color_ramp.elements[0].color = (0.002, 0.16, 0.50, 1)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (0.01, 0.50, 0.86, 1)
    bump = nodes.new("ShaderNodeBump")
    bump.location = (0, -140)
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.08
    links.new(tex.outputs["Object"], wave_a.inputs["Vector"])
    links.new(tex.outputs["Object"], wave_b.inputs["Vector"])
    links.new(wave_a.outputs["Fac"], add.inputs[0])
    links.new(wave_b.outputs["Fac"], add.inputs[1])
    links.new(add.outputs["Value"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(add.outputs["Value"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.05
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Specular IOR Level"].default_value = 0.9
    bsdf.inputs["Coat Weight"].default_value = 0.85
    bsdf.inputs["Coat Roughness"].default_value = 0.03

    # 建筑墙面：窗玻璃与浅色墙体的砖格纹理，让微缩建筑有立面层次
    _, nodes, links, bsdf = _setup_material("BUILDING_WALL")
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-820, 0)
    brick = nodes.new("ShaderNodeTexBrick")
    brick.location = (-580, 80)
    brick.offset = 0.0
    brick.inputs["Color1"].default_value = (0.10, 0.18, 0.26, 1)
    brick.inputs["Color2"].default_value = (0.14, 0.24, 0.34, 1)
    brick.inputs["Mortar"].default_value = (0.88, 0.83, 0.74, 1)
    brick.inputs["Scale"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = 0.18
    brick.inputs["Mortar Smooth"].default_value = 0.02
    brick.inputs["Brick Width"].default_value = 0.55
    brick.inputs["Row Height"].default_value = 0.55
    links.new(tex.outputs["Object"], brick.inputs["Vector"])
    links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.72
    bump = nodes.new("ShaderNodeBump")
    bump.location = (-40, -180)
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.05
    links.new(brick.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # 纯色材质
    for mat_name, color, rough in (
        ("TRAIL", (0.96, 0.10, 0.06, 1), 0.45),
        ("BLACK", (0.0, 0.0, 0.0, 1), 0.50),
        ("WHITE", (1.0, 1.0, 1.0, 1), 0.50),
    ):
        _, _, _, bsdf = _setup_material(mat_name)
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = rough


def setup_scene_lighting():
    """配置柔和天光与暖色太阳光，提升材质预览和渲染的色彩层次。"""
    scene = bpy.context.scene

    # 世界背景：淡蓝天空 + 柔和强度，避免死黑反射
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("TP3D_World")
        scene.world = world
    world.use_nodes = True
    wnodes = world.node_tree.nodes
    wlinks = world.node_tree.links
    bg = next((n for n in wnodes if n.type == 'BACKGROUND'), None)
    if bg is None:
        bg = wnodes.new("ShaderNodeBackground")
        out = wnodes.new("ShaderNodeOutputWorld")
        wlinks.new(bg.outputs["Background"], out.inputs["Surface"])
    bg.inputs["Color"].default_value = (0.45, 0.62, 0.85, 1.0)
    bg.inputs["Strength"].default_value = 0.8

    # 太阳光：暖白主光，制造山体明暗和水面高光
    sun = bpy.data.objects.get("TP3D_Sun")
    if sun is None:
        sun_data = bpy.data.lights.new("TP3D_Sun", type='SUN')
        sun = bpy.data.objects.new("TP3D_Sun", sun_data)
        scene.collection.objects.link(sun)
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.95, 0.86)
    sun.data.angle = math.radians(3.0)
    sun.rotation_euler = (math.radians(48), math.radians(15), math.radians(-35))

    # 补光：冷色面光，让背光面不死黑
    fill = bpy.data.objects.get("TP3D_Fill")
    if fill is None:
        fill_data = bpy.data.lights.new("TP3D_Fill", type='AREA')
        fill = bpy.data.objects.new("TP3D_Fill", fill_data)
        scene.collection.objects.link(fill)
    fill.data.energy = 350
    fill.data.color = (0.72, 0.85, 1.0)
    fill.data.size = 120
    fill.location = (-90, -70, 110)
    direction = Vector((0, 0, 0)) - fill.location
    fill.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()

    # 色彩管理：AgX Punchy 让色彩更鲜艳且不溢出
    try:
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Punchy'
        scene.view_settings.exposure = 0.15
    except TypeError:
        scene.view_settings.look = 'None'
