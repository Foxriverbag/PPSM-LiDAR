"""科研项目的 JSON 保存与校验；仅引用原始数据路径。"""

import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app_info import APP_VERSION
from data.map_data import RASTER_COLORMAPS


SCHEMA_VERSION = 1
BASEMAP_TYPES = {"none", "osm", "tianditu", "esri", "opentopo"}


def _valid_raster_rendering(rendering) -> bool:
    """校验项目中的栅格显示参数，不影响旧项目兼容性。"""
    if rendering is None:
        return True
    if not isinstance(rendering, dict):
        return False
    required = {
        "colormap", "reversed", "stretch", "percentile_low", "percentile_high",
        "colorbar_visible", "colorbar_title", "colorbar_unit",
    }
    if not required.issubset(rendering):
        return False
    low, high = rendering["percentile_low"], rendering["percentile_high"]
    numeric_percentiles = (
        isinstance(low, (int, float)) and not isinstance(low, bool)
        and isinstance(high, (int, float)) and not isinstance(high, bool)
        and math.isfinite(low) and math.isfinite(high) and 0 <= low < high <= 100
    )
    manual_low = rendering.get("manual_minimum")
    manual_high = rendering.get("manual_maximum")
    valid_manual = rendering["stretch"] != "manual" or (
        isinstance(manual_low, (int, float)) and not isinstance(manual_low, bool)
        and isinstance(manual_high, (int, float)) and not isinstance(manual_high, bool)
        and math.isfinite(manual_low) and math.isfinite(manual_high)
        and manual_low < manual_high
    )
    decimal_places = rendering.get("legend_decimal_places", 2)
    scientific_notation = rendering.get("legend_scientific_notation", False)
    return (
        rendering["colormap"] in RASTER_COLORMAPS
        and isinstance(rendering["reversed"], bool)
        and rendering["stretch"] in {"automatic", "percentile", "manual"}
        and numeric_percentiles and valid_manual
        and isinstance(rendering["colorbar_visible"], bool)
        and isinstance(rendering["colorbar_title"], str)
        and isinstance(rendering["colorbar_unit"], str)
        and isinstance(decimal_places, int) and not isinstance(decimal_places, bool)
        and 0 <= decimal_places <= 8
        and isinstance(scientific_notation, bool)
    )


def new_project(name: str) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": SCHEMA_VERSION,
        "name": name,
        "app_version": APP_VERSION,
        "created_at": now,
        "updated_at": now,
        "layers": [],
        "point_clouds": [],
        "atl03": None,
        "gedi_l1b": None,
        "parameters": {},
        "basemap": {"type": "tianditu", "tianditu_labels": True},
        "processing_history": [],
        "output_dir": "outputs",
        "cache_dir": "cache",
        "logs_dir": "logs",
    }


def load_project(path: str) -> dict:
    source = Path(path)
    with source.open("r", encoding="utf-8") as file:
        project = json.load(file)
    if not isinstance(project, dict) or project.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("项目文件版本不受支持。")
    for field in ("layers", "point_clouds", "processing_history"):
        if not isinstance(project.get(field), list):
            raise ValueError(f"项目文件缺少有效的 {field}。")
    if not isinstance(project.get("name"), str) or not isinstance(project.get("parameters"), dict):
        raise ValueError("项目名称或参数记录无效。")
    basemap = project.get("basemap", {"type": "tianditu", "tianditu_labels": True})
    if (not isinstance(basemap, dict) or basemap.get("type") not in BASEMAP_TYPES
            or not isinstance(basemap.get("tianditu_labels"), bool)):
        raise ValueError("项目中的底图设置无效。")
    project["basemap"] = basemap
    for field, kinds in (("layers", {"raster", "vector"}), ("point_clouds", {"cloud"})):
        for record in project[field]:
            if not isinstance(record, dict) or record.get("kind") not in kinds:
                raise ValueError(f"项目中的 {field} 类型无效。")
            if not isinstance(record.get("path"), str):
                raise ValueError(f"项目中的 {field} 缺少源路径。")
            if field == "layers" and (
                not isinstance(record.get("visible"), bool)
                or not isinstance(record.get("opacity"), int)
                or not 0 <= record["opacity"] <= 100
                or not isinstance(record.get("color"), str)
            ):
                raise ValueError("地图图层的显隐、透明度或颜色无效。")
            if (field == "layers" and record["kind"] == "raster"
                    and not _valid_raster_rendering(record.get("rendering"))):
                raise ValueError("项目中的栅格渲染参数无效。")
            if field == "point_clouds" and (
                not isinstance(record.get("max_points"), int)
                or record["max_points"] < 1
                or not isinstance(record.get("visible"), bool)
            ):
                raise ValueError("点云图层的显示参数无效。")
    if any(not isinstance(record, dict) for record in project["processing_history"]):
        raise ValueError("处理历史记录无效。")
    for field, kind in (("atl03", "atl03"), ("gedi_l1b", "gedi")):
        record = project.get(field)
        if record is not None and (
            not isinstance(record, dict) or record.get("kind") != kind
            or not isinstance(record.get("path"), str)
        ):
            raise ValueError(f"项目中的 {field} 记录无效。")
    for field in ("output_dir", "cache_dir", "logs_dir"):
        if project.get(field) not in ("outputs", "cache", "logs"):
            raise ValueError(f"项目目录设置无效：{field}")
    return project


def save_project(path: str, project: dict) -> None:
    target = Path(path)
    if target.name.lower() != "project.json":
        raise ValueError("项目文件名必须是 project.json。")
    if project.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("项目文件版本不受支持。")
    target.parent.mkdir(parents=True, exist_ok=True)
    for dirname in ("outputs", "cache", "logs"):
        (target.parent / dirname).mkdir(exist_ok=True)
    project["updated_at"] = datetime.now(timezone.utc).isoformat()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent,
            prefix=".project-", suffix=".tmp", delete=False,
        ) as file:
            temporary = Path(file.name)
            json.dump(project, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
