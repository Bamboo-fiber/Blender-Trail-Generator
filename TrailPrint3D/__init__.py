"""TrailPrint3D - 轨迹3D打印插件包（拆分版）。

原单文件已按职责拆分为多个模块：
  constants.py 元数据与常量
  state.py     生成期共享状态
  materials.py 配色与材质节点
  gpx_elevation.py 轨迹与高程
  geometry.py  形状与铭牌
  osm.py       OSM 水体/森林/建筑
  generator.py 主生成流程
  ui.py        参数面板与算子
"""
from .constants import bl_info
from .ui import register, unregister
