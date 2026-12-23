"""OpenStreetMap 数据抓取：湖泊、森林、城市与立体建筑。"""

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
from .constants import OVERPASS_MIRRORS, OVERPASS_PROXY
from .utils import convert_to_blender_coordinates, delete_non_manifold, export_to_STL, recalculateNormals, show_message_box, writeMetadata

def fetch_osm_data(bbox, kind = "WATER"):
    south, west, north, east = bbox
    if kind == "WATER":
        query = f"""
        [out:json][timeout:25];
        (
            nwr["natural"="water"]({south},{west},{north},{east});
            nwr["water"="river"]({south},{west},{north},{east});
            nwr["water"="lake"]({south},{west},{north},{east});
         );
        out body;
        >;
        out skel qt;
        """
    if kind == "FOREST":
        query = f"""
        [out:json][timeout:25];
        (
            nwr["natural"="wood"]({south},{west},{north},{east});
            nwr["landuse"="forest"]({south},{west},{north},{east});
         );
        out body;
        >;
        out skel qt;
        """
    if kind == "CITY":
        query = f"""
        [out:json][timeout:25];
        (
            nwr["landuse"~"residential|urban|commercial|industrial"]({south},{west},{north},{east});
          );
        out body;
        >;
        out skel qt;
        """
    if kind == "GLACIER":
        query = f"""
        [out:json][timeout:25];
        (
            nwr["natural"="glacier"]({south},{west},{north},{east});
          );
        out body;
        >;
        out skel qt;
        """
    if kind == "BUILDING":
        query = f"""
        [out:json][timeout:25];
        (
            way["building"]({south},{west},{north},{east});
            relation["building"]({south},{west},{north},{east});
         );
        out body;
        >;
        out skel qt;
        """

    '''
    #way["landuse"~"residential|urban|commercial|industrial"]({south},{west},{north},{east});
    #relation["landuse"~"residential|urban|commercial|industrial"]({south},{west},{north},{east});

    nwr["natural"="water"]({south},{west},{north},{east});
    nwr["water"="river"]({south},{west},{north},{east});
    nwr["water"="lake"]({south},{west},{north},{east});

            
    way["natural"="water"]({south},{west},{north},{east});
        relation["natural"="water"]({south},{west},{north},{east});

        way["water"="river"]({south},{west},{north},{east});
        relation["water"="river"]({south},{west},{north},{east});

        way["waterway"="river"]({south},{west},{north},{east});
        way["waterway"="stream"]({south},{west},{north},{east});

    '''
    #print(query)
    for url in OVERPASS_MIRRORS:
        for attempt in range(2):
            try:
                response = requests.post(
                    url,
                    data={'data': query},
                    timeout=(10, 60),
                    proxies=OVERPASS_PROXY,
                    headers={'User-Agent': 'Blender-Trail-Generator/2.5.1'},
                )
                print(f"[{url}] Status: {response.status_code}")
                if response.status_code == 200:
                    return response
                if response.status_code in (429, 504):
                    print(f"Overpass busy (HTTP {response.status_code}), retrying... {attempt+1}/2")
                    time.sleep(5)
                    continue
                print(f"HTTP {response.status_code}, trying next mirror...")
                break

            except requests.exceptions.SSLError as e:
                print(f"SSL error on {url}: {e}")
                break
            except Exception as e:
                print(f"Request failed: {url}: {e}")
                time.sleep(3)
                break

    return None

def extract_multipolygon_bodies(elements, nodes):

    # Helper to get coordinates of a way by its node ids
    def way_coords(way):
        return [ (nodes[nid]['lat'], nodes[nid]['lon'], nodes[nid].get('elevation', 0)) for nid in way['nodes'] if nid in nodes ]

    # Store all multipolygon lakes as lists of outer rings (each ring = list of coords)
    multipolygon_lakes = []

    # Index ways by their id for quick lookup
    way_dict = {el['id']: el for el in elements if el['type'] == 'way'}

    for el in elements:
        if el['type'] in ('relation', 'way'):
            # Collect outer and inner member ways
            outer_ways = []
            inner_ways = []

            for member in el.get('members', []):
                if member['type'] != 'way':
                    continue
                way = way_dict.get(member['ref'])
                if not way:
                    continue

                role = member.get('role', '')
                if role == 'outer':
                    outer_ways.append(way)
                elif role == 'inner':
                    inner_ways.append(way)

            # Stitch ways to closed loops for outer and inner rings
            def stitch_ways(ways):
                loops = []
                # Convert ways to list of coords
                ways_coords = [way_coords(w) for w in ways]

                while ways_coords:
                    current = ways_coords.pop(0)
                    changed = True
                    while changed:
                        changed = False
                        i = 0
                        while i < len(ways_coords):
                            w = ways_coords[i]

                            # Check if current end connects to w start or end
                            if w:
                                if current[-1] == w[0]:
                                    current.extend(w[1:])
                                    ways_coords.pop(i)
                                    changed = True
                                elif current[-1] == w[-1]:
                                    current.extend(reversed(w[:-1]))
                                    ways_coords.pop(i)
                                    changed = True
                                # Also check if current start connects to w end or start
                                elif current[0] == w[-1]:
                                    current = w[:-1] + current
                                    ways_coords.pop(i)
                                    changed = True
                                elif current[0] == w[0]:
                                    current = list(reversed(w[1:])) + current
                                    ways_coords.pop(i)
                                    changed = True
                                else:
                                    i += 1
                    loops.append(current)

                return loops

            outer_loops = stitch_ways(outer_ways)
            inner_loops = stitch_ways(inner_ways)

            # For now, just add outer loops as separate lakes (you could add inner loops for holes)
            for loop in outer_loops:
                multipolygon_lakes.append(loop)

    return multipolygon_lakes

def col_create_line_mesh(name, coords):
    mesh = bpy.data.meshes.new(name)
    tobj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(tobj)

    bm = bmesh.new()
    verts = [bm.verts.new(c) for c in coords]
    for i in range(len(verts) - 1):
        bm.edges.new((verts[i], verts[i + 1]))
    bm.to_mesh(mesh)
    bm.free()
    return tobj

def col_create_face_mesh(name, coords):

    if len(coords) < 3:
        return  # Need at least 3 points for a face
      
    mesh = bpy.data.meshes.new(name)
    tobj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(tobj)

    bm = bmesh.new()
    verts = [bm.verts.new(c) for c in coords]
    try:
        bm.faces.new(verts)
        pass
    except ValueError:
        print(ValueError)
        pass  # face might already exist or be invalid
    bm.to_mesh(mesh)
    bm.free()
    return tobj

def calculate_polygon_area_2d(coords):
    area = 0.0
    
    if len(coords) >= 3:
        
        n = len(coords)
        for i in range(n):
            x0, y0, z0 = coords[i]
            x1, y1, z1 = coords[(i + 1) % n]  # Wrap around to the first point
            area += (x0 * y1) - (x1 * y0)

        return abs(area) * 0.5
    
    return 0.0  # <--- This line was missing, causing the crash

def build_osm_nodes(data):
    nodes = {}
    for element in data['elements']:
        if element['type'] == 'node':
            nodes[element['id']] = element
    return nodes

def coloring_main(map,kind = "WATER"):

    col_KeepManifold = (bpy.context.scene.tp3d.col_KeepManifold)
    if kind == "WATER":
        col_Area = (bpy.context.scene.tp3d.col_wArea)
    if kind == "FOREST":
        col_Area = (bpy.context.scene.tp3d.col_fArea)
    if kind == "CITY":
        col_Area = (bpy.context.scene.tp3d.col_cArea)
    if kind == "GLACIER":
        col_Area = (bpy.context.scene.tp3d.col_glArea)

    col_PaintMap = (bpy.context.scene.tp3d.col_PaintMap)

    if col_PaintMap == True:
        state.exportformat = "OBJ"

    bpy.context.preferences.edit.use_global_undo = False

    #print(f"ADDING {kind} MESH")
    #print(f"Map name: {map.name}")

    name = map.name

    lat_step = 2
    lon_step = 2

    waterDeleted = 0
    waterCreated = 0

    if state.maxLat - state.minLat < lat_step:
        lat_step = state.maxLat - state.minLat
    if state.maxLon - state.minLon < lon_step:
        lon_step = state.maxLon - state.minLon

    lats = math.ceil((state.maxLat - state.minLat) / lat_step)
    lons = math.ceil((state.maxLon - state.minLon) / lon_step)

    created_objects = []

    #print(f"lats: {lats}, lons: {lons}")
    if lats * lons < 20:
        for k in range(lats):
            for l in range(lons):
                print(f"loop: {((k) * lons + l + 1)}/{lats * lons}")
                south = state.minLat + k * lat_step
                north = south + lat_step
                west = state.minLon + l * lon_step
                east = west + lon_step

                bbox = (south, west, north, east)
                data = []
                #data = fetch_osm_data(bbox, kind)
                try:
                    #pass
                    resp = fetch_osm_data(bbox, kind)
                    if resp.status_code != 200:
                        print("OSM Timeout")
                        return 
                    
                except:
                    show_message_box("Something went wrong with fetching OSM data, Try again maybe or idk")
                    continue

                data = resp.json()
                nodes = build_osm_nodes(data)
                bodies = extract_multipolygon_bodies(data['elements'], nodes)
                #print(f"Nodes: {len(nodes)}, Bodies: {len(bodies)}")

                for i, coords in enumerate(bodies):
                    blender_coords = [convert_to_blender_coordinates(lat, lon, ele, 0) for lat, lon, ele in coords]
                    calcArea = calculate_polygon_area_2d(blender_coords)
                    #print(f"tArea1: {calcArea}")
                    if calcArea > col_Area:
                        tobj = col_create_face_mesh(f"Relation_{i}", blender_coords)
                        created_objects.append(tobj)
                        waterCreated += 1
                    else:
                        waterDeleted += 1

                for i, element in enumerate(data['elements']):
                    #print(i)
                    if element['type'] != 'way':
                        waterDeleted += 1
                        continue

                    coords = []
                    for node_id in element.get('nodes', []):
                        if node_id in nodes:
                            node = nodes[node_id]
                            coord = convert_to_blender_coordinates(
                                node['lat'], node['lon'], 0,0
                            )
                            coords.append(coord)
                    tArea = calculate_polygon_area_2d(coords)
                    #print(f"tArea2: {tArea}")
                    if len(coords) < 2 or tArea < col_Area:
                        waterDeleted += 1
                        continue
                    
                    tags = element.get("tags", {})
                    if coords[0] == coords[-1]:
                        tobj = col_create_face_mesh(f"coloredObject_{i}", coords)
                        created_objects.append(tobj)
                        waterCreated += 1
                    else:
                        tobj = col_create_line_mesh(f"OpenObject_{i}", coords)
                        created_objects.append(tobj)
                        waterCreated += 1
                    
                time.sleep(5)  # Pause to prevent request throttling
    else:
        print("Region too big. Cant Fetch All Water Sources")
    

    # --- Merge all created water meshes into one ---

    print(f"{kind} Objects Created: {waterCreated}, Objects Ignored: {waterDeleted}")

    #print(f"Creating {kind} Objects")
    if created_objects:
        ctx = bpy.context
        bpy.ops.object.select_all(action='DESELECT')
        found = 0
        biggestArea = 0
        for tobj in created_objects:
            
            bm = bmesh.new()
            bm.from_mesh(tobj.data)
            area = sum(f.calc_area() for f in bm.faces)
            bm.free()
            #print(f"Area: {area}")
            if area > biggestArea:
                biggestArea = area
            if area >= col_Area:
                found = 1
                tobj.select_set(True)
                ctx.view_layer.objects.active = tobj
                #print(f"Area: {area}")
            else:
                mesh_data = tobj.data
                bpy.data.objects.remove(tobj, do_unlink=True)
                bpy.data.meshes.remove(mesh_data)
                #print("Removed")

            if found == 0:
                continue

        print(f"Biggest {kind} Found has a Area of: {biggestArea}")

        if biggestArea == 0:
            print("No Water Found on Tile")
            return
        
        bpy.ops.object.join()  # This merges them into the active object

        merged_object = ctx.view_layer.objects.active
        bpy.ops.object.origin_set(type='ORIGIN_CURSOR', center='MEDIAN')


        #SETUP FOR MODIFIERS

        bpy.context.view_layer.objects.active = merged_object
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.extrude_region_move()
        bpy.ops.transform.translate(value=(0, 0, 200))#bpy.ops.mesh.select_all(action='DESELECT')
        bpy.ops.object.mode_set(mode='OBJECT')
        merged_object.location.z -= 1


        #Add Decimate modifier
        #dec_mod = merged_object.modifiers.new(name="Decimate", type="DECIMATE")
        #dec_mod.decimate_type = "UNSUBDIV"
        #dec_mod.iterations = 1

        #bpy.ops.object.modifier_apply(modifier=dec_mod.name)

        recalculateNormals(merged_object)


        # Add boolean modifier
        bool_mod = merged_object.modifiers.new(name="Boolean", type='BOOLEAN')
        bool_mod.object = map
        bool_mod.operation = 'INTERSECT'
        bool_mod.solver = 'MANIFOLD'


        #appla boolean modifier
        bpy.ops.object.modifier_apply(modifier=bool_mod.name)


        bpy.ops.object.mode_set(mode="EDIT")
        bm = bmesh.from_edit_mesh(merged_object.data)

        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
 

        #Get lowest Vertice
        try:
            min_z = min(v.co.z for v in bm.verts)
        #IF NO VERTICES ARE LEFT, END FUNCTION
        except:
            bpy.ops.object.mode_set(mode='OBJECT')
            return
        
        tol = 0.1

        lowestVert = 100
        for v in bm.verts:
            if abs(v.co.z - min_z) < tol:
                v.select = True
            else:
                v.select = False
                if v.co.z < lowestVert:
                    lowestVert = v.co.z

        bpy.context.tool_settings.mesh_select_mode = (True, False, False)
        bmesh.ops.delete(bm, geom=[elem for elem in bm.verts[:] + bm.edges[:] + bm.faces[:] if elem.select], context='VERTS')
    
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.extrude_region_move()
        bpy.ops.transform.translate(value=(0, 0, -1))#bpy.ops.mesh.select_all(action='DESELECT')


        bmesh.update_edit_mesh(merged_object.data)
        bpy.ops.object.mode_set(mode="OBJECT")

        #recalculate normals again after the Boolean operation
        recalculateNormals(merged_object)

        #Disabled for now
        if col_KeepManifold == 0 and 1 == 0:
            delete_non_manifold(merged_object)

        #merged_object.location.z += 0.05
        merged_object.name = name + "_" + kind

        # Wave function removed here

        meshm = merged_object.data
        for i, vert in enumerate(meshm.vertices):
            vert.co.z -= 0.9
        merged_object.location.z = 0

        #bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

          
        if merged_object:
            #print(f"Merged obj: {merged_object}, Kind: {kind}")
            writeMetadata(merged_object,kind)
            mat = bpy.data.materials.get(kind)
            merged_object.data.materials.clear()
            merged_object.data.materials.append(mat)
        
        if col_PaintMap == False:
            export_to_STL(merged_object)

        if col_PaintMap == True:
            color_map_faces_by_terrain(map, merged_object)
            mesh_data = merged_object.data
            bpy.data.objects.remove(merged_object, do_unlink=True)
            bpy.data.meshes.remove(mesh_data)

    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':  # make sure it's a 3D Viewport
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.shading.type = 'MATERIAL'  # switch shading 

    bpy.context.preferences.edit.use_global_undo = True

    if col_PaintMap == False:
        return merged_object
    else:
        return None

def color_map_faces_by_terrain(map_obj, terrain_obj, up_threshold=0.05):
    """
    Loops through every face of map_obj.
    If face is facing upwards, raycasts upwards to see if terrain_obj is above.
    If yes, colors the face with terrain_obj's material.
    
    up_threshold = dot(normal, Z) must be greater than this (0.5 ~ 60° angle limit).
    """
    if map_obj.type != 'MESH' or terrain_obj.type != 'MESH':
        print("Both inputs must be mesh objects.")
        return

    recalculateNormals(map_obj)

    #terrain_obj.location.z += 10

    # Ensure both have mesh data
    map_mesh = map_obj.data
    terrain_mesh = terrain_obj.data

    # Build bmesh for Map
    bm = bmesh.new()
    bm.from_mesh(map_mesh)
    bm.faces.ensure_lookup_table()

    # Build BVH tree for Terrain
    verts = [v.co for v in terrain_mesh.vertices]
    polys = [p.vertices for p in terrain_mesh.polygons]
    bvh = bvhtree.BVHTree.FromPolygons(verts, polys)

    # Get or create a material for terrain color
    if terrain_obj.active_material:
        mat = terrain_obj.active_material
    else:
        mat = bpy.data.materials.new(name="TerrainColor")
        terrain_obj.data.materials.append(mat)

    # Make sure Map has material slots
    if mat.name not in [m.name for m in map_mesh.materials]:
        map_mesh.materials.append(mat)
    mat_index = map_mesh.materials.find(mat.name)

    up = Vector((0, 0, 1))
    colored_count = 0

    for f in bm.faces:
        normal = f.normal.normalized()
        dot = normal.dot(up)
        # Only consider faces facing upward
        if dot > up_threshold:
            center = f.calc_center_median()
            loc, norm, idx, dist = bvh.ray_cast(center, up,1000)

            if loc is not None and dist > 0:
                # Assign terrain material to this face
                f.material_index = mat_index
                colored_count += 1

    bm.to_mesh(map_mesh)
    bm.free()

    print(f"Colored {colored_count} faces on {map_obj.name} based on {terrain_obj.name}")


def apply_water_waves(obj, wave_height=0.25, water_mat_name="WATER", attenuate_by_land=True):
    """给湖面顶面叠加多频正弦波纹，岸线处平滑衰减归零，避免与地形撕裂。"""
    if obj is None or obj.type != 'MESH' or wave_height <= 0:
        return 0
    mesh = obj.data
    water_idx = next((i for i, m in enumerate(mesh.materials) if m and m.name == water_mat_name), -1)
    if water_idx < 0:
        return 0

    water_verts = set()
    land_verts = set()
    for poly in mesh.polygons:
        if poly.normal.z <= 0.3:
            continue
        if poly.material_index == water_idx:
            water_verts.update(poly.vertices)
        elif attenuate_by_land:
            land_verts.add(poly.vertices[0])

    kd = None
    if attenuate_by_land and land_verts:
        from mathutils.kdtree import KDTree
        kd = KDTree(len(land_verts))
        for idx in land_verts:
            kd.insert(mesh.vertices[idx].co, idx)
        kd.balance()

    for idx in water_verts:
        co = mesh.vertices[idx].co
        atten = 1.0
        if kd is not None:
            _, _, dist = kd.find(co)
            t = min(1.0, dist / 2.5)
            atten = t * t * (3.0 - 2.0 * t)
        # 多方向叠加，且只向上抬升 [0, wave_height]，避免波谷穿进地形
        wave = (0.6 * math.sin(co.x * 0.85 + co.y * 0.45)
                + 0.4 * math.sin(co.y * 1.35 - co.x * 0.70 + 1.2))
        co.z += wave_height * (0.5 + 0.5 * wave) * atten

    mesh.update()
    print(f"湖面波纹已 applying: {len(water_verts)} 个顶点, 幅值 {wave_height:.2f}mm")
    return len(water_verts)


def _building_height_mm(tags):
    """按 OSM 高度/楼层估算微缩建筑高度（mm），缺失时用确定性哈希生成高低错落。"""
    height_m = None
    if tags.get("height"):
        try:
            height_m = float(str(tags["height"]).replace("m", "").strip())
        except ValueError:
            height_m = None
    if height_m and height_m > 0:
        levels = height_m / 3.2
    elif tags.get("building:levels"):
        try:
            levels = float(tags["building:levels"])
        except ValueError:
            levels = None
    else:
        levels = None
    if levels is None or levels <= 0:
        seed = zlib.crc32(str(tags.get("id", 0)).encode("utf-8"))
        levels = 1.5 + (seed % 30) / 10.0
    return max(0.3, min(8.0, levels * 0.45 * state.col_bHeight))


def create_buildings(map_obj):
    """抓取 OSM 真实建筑轮廓，贴合地形挤出带四坡屋顶的 3D 微缩建筑群。"""
    if map_obj is None or map_obj.type != 'MESH':
        return None
    col_area = state.col_bMinArea
    lat_step, lon_step = 2, 2
    if state.maxLat - state.minLat < lat_step:
        lat_step = state.maxLat - state.minLat
    if state.maxLon - state.minLon < lon_step:
        lon_step = state.maxLon - state.minLon
    lats = math.ceil((state.maxLat - state.minLat) / lat_step)
    lons = math.ceil((state.maxLon - state.minLon) / lon_step)
    if lats * lons >= 20:
        print("区域过大，跳过建筑生成")
        return None

    # 地形世界坐标 BVH，用于把建筑底部贴合到真实高程
    bpy.context.view_layer.update()
    mw = map_obj.matrix_world
    verts_world = [mw @ v.co for v in map_obj.data.vertices]
    polys_up = [list(p.vertices) for p in map_obj.data.polygons if p.normal.z > 0.1]
    if not polys_up:
        return None
    terrain_bvh = bvhtree.BVHTree.FromPolygons(verts_world, polys_up)
    down = Vector((0, 0, -1))

    bm = bmesh.new()
    built = 0
    skipped = 0

    for k in range(lats):
        for l in range(lons):
            south = state.minLat + k * lat_step
            north = south + lat_step
            west = state.minLon + l * lon_step
            east = west + lon_step
            try:
                resp = fetch_osm_data((south, west, north, east), "BUILDING")
                if resp is None or resp.status_code != 200:
                    print("OSM building fetch failed, skipping tile")
                    continue
                data = resp.json()
            except Exception as e:
                print(f"OSM building parse error: {e}")
                continue

            nodes = build_osm_nodes(data)
            for element in data.get("elements", []):
                if element.get("type") != "way" or "building" not in element.get("tags", {}):
                    continue
                coords = []
                for nid in element.get("nodes", []):
                    if nid in nodes:
                        coords.append(convert_to_blender_coordinates(
                            nodes[nid]["lat"], nodes[nid]["lon"], 0, 0))
                if len(coords) < 3:
                    skipped += 1
                    continue
                if coords[0] != coords[-1]:
                    coords.append(coords[0])
                if len(coords) > 42 or calculate_polygon_area_2d(coords) < col_area:
                    skipped += 1
                    continue

                # 底环逐点贴地
                base = []
                for x, y, _ in coords[:-1]:
                    hit, _, _, _ = terrain_bvh.ray_cast(Vector((x, y, 10000.0)), down)
                    if hit is None:
                        break
                    base.append((x, y, hit.z))
                if len(base) < 3:
                    skipped += 1
                    continue

                h = _building_height_mm(element["tags"])
                roof_z = max(p[2] for p in base) + h
                top = [bm.verts.new((x, y, roof_z)) for x, y, _ in base]
                bottom = [bm.verts.new(p) for p in base]
                n = len(base)
                for i in range(n):
                    j = (i + 1) % n
                    wall = bm.faces.new((bottom[i], bottom[j], top[j], top[i]))
                    wall.material_index = 0
                # 四坡屋顶：中心抬高，形成可见的坡顶轮廓
                cx = sum(p[0] for p in base) / n
                cy = sum(p[1] for p in base) / n
                apex = bm.verts.new((cx, cy, roof_z + min(0.35, h * 0.28)))
                for i in range(n):
                    roof = bm.faces.new((top[i], top[(i + 1) % n], apex))
                    roof.material_index = 1
                floor = bm.faces.new(list(reversed(bottom)))
                floor.material_index = 0
                built += 1
            time.sleep(2)

    print(f"3D 建筑生成完成: {built} 栋, 过滤 {skipped} 个轮廓")
    if built == 0:
        bm.free()
        return None

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(state.name + "_BUILDINGS")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(state.name + "_BUILDINGS", mesh)
    bpy.context.collection.objects.link(obj)
    obj["Object type"] = "BUILDINGS"
    obj.data.materials.append(bpy.data.materials.get("BUILDING_WALL"))
    obj.data.materials.append(bpy.data.materials.get("BUILDING_ROOF"))
    export_to_STL(obj, state.exportformat)
    return obj
