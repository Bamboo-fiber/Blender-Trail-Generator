"""生成期共享状态：所有模块通过 state.<名字> 读写，避免全局变量散落。"""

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

gpx_file_path = ""

exportPath = ""

shape = ""

name = ""

size =  48

num_subdivisions = 4

scaleElevation = 5

pathThickness = 1.2

pathScale = 0.8

shapeRotation = 0

autoScale = 1

dataset = "srtm30m"  # OpenTopoData dataset

textFont = r"C:\Windows\Fonts\msyhbd.ttc"

textSize = 0

overwriteLength = ""

overwriteHeight = ""

overwriteTime = ""

outerBorderSize = 0

minLat = 0

maxLat = 0

minLon = 0

maxLon = 0

lowestZ = 0

highestZ = 0

overwritePathElevation = False

centerx = 0

centery = 0

total_length = 0

total_elevation = 0

total_time = 0

time_str = ""

elevationOffset = 0

additionalExtrusion = 0

specialCollection = [("----", "----", "")]

duration = 0

api = 0

fixedElevationScale = False

minThickness = 2

selfHosted = ""

opentopoAdress = ""

scaleHor = 0

MapObject  = None

plateobj = None

textobj = None

objWater = None

objForest = None

objCity = None

objGlacier = None

_elevation_cache = {}

cacheSize = 100000

buggyDataset = 0

exportformat = "STL"


curveObj = None


disableCache = None


gpx_chain_path = None


jMapLat = None


jMapLat1 = None


jMapLat2 = None


jMapLon = None


jMapLon1 = None


jMapLon2 = None


jMapRadius = None


obj = None


plateThickness = 5


scaleLat1 = None


scaleLat2 = None


scaleLon1 = None


scaleLon2 = None


scalemode = 'FACTOR'


singleColorMode = None


text_angle_preset = 0


xTerrainOffset = 0


yTerrainOffset = 0

# 视觉增强参数（由 generator.runGeneration 从面板同步）
col_bHeight = 1.0
col_bMinArea = 0.15
