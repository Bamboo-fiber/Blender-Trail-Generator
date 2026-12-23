"""插件元数据、外部服务地址与缓存路径常量。"""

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

bl_info = {
    "name": "轨迹3D打印 (TrailPrint3D)",
    "blender": (4, 5, 2),
    "category": "Object",
    "author": "Bamboo-fiber",
    "version": (2, 6, 0),
    "description": "为您的小型冒险创建3D打印地形图",
    "warning": "",
    "doc_url": "",
    "tracker_url": "",
    "support": "COMMUNITY"
}

category = "TrailPrint3D"

AddonVersion = (2, 6, 0)

LAT_LON_TO_METERS = 111.32

GPXsections = 0

counter_file = os.path.join(bpy.utils.user_resource('CONFIG'), "api_request_counter.json")

elevation_cache_file = os.path.join(bpy.utils.user_resource('CONFIG'), "elevation_cache.json")

terrarium_cache_dir = os.path.join(bpy.utils.user_resource('CONFIG'), "terrarium_cache")

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
    "https://overpass.bbox.earth/api/interpreter",
    "https://overpass.osm.jp/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]

OVERPASS_PROXY = None
