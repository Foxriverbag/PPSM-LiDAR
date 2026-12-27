"""复用原 Notebook 的命名 Tile 清单、来源优先级与邻块范围判断。"""

from pathlib import Path
import re

import laspy
import numpy as np


TILE_NAME = re.compile(r"(?P<y>\d+(?:\.\d+)?)-(?P<x>\d+(?:\.\d+)?)")


def build_tile_inventory(paths: list[str], region: str, tile_size: float = 1000.0,
                         tolerance: float = 0.05) -> list[dict]:
    """只读指定文件 Header；文件名按原数据的 Y_km-X_km 解释。"""
    if tile_size <= 0 or tolerance < 0:
        raise ValueError("Tile 大小和容差无效。")
    rows = []
    seen = set()
    for name in paths:
        path = Path(name).resolve()
        match = TILE_NAME.fullmatch(path.stem)
        if not match or path.suffix.lower() not in {".las", ".laz"}:
            raise ValueError(f"文件名不符合 Y_km-X_km.las/.laz：{path.name}")
        xmin = float(match["x"]) * 1000
        ymin = float(match["y"]) * 1000
        key = (xmin, ymin)
        if key in seen:
            raise ValueError(f"区域内存在重复 Tile：{path.name}")
        seen.add(key)
        with laspy.open(path) as reader:
            header = reader.header
            mins, maxs = header.mins, header.maxs
            width, height = float(maxs[0] - mins[0]), float(maxs[1] - mins[1])
            crs = header.parse_crs()
            rows.append({
                "file_name": path.name, "path": str(path), "region": region,
                "tile_xmin": xmin, "tile_ymin": ymin, "tile_size": tile_size,
                "point_count": int(header.point_count),
                "xyz_min": mins.tolist(), "xyz_max": maxs.tolist(),
                "header_width_m": width, "header_height_m": height,
                "scale": header.scales.tolist(),
                "point_format": header.point_format.id, "las_version": str(header.version),
                "header_crs": crs.to_string() if crs else None,
                "full_header_coverage": bool(
                    np.isclose(width, tile_size, atol=tolerance)
                    and np.isclose(height, tile_size, atol=tolerance)),
                "inside_named_tile": bool(
                    mins[0] >= xmin - tolerance and maxs[0] <= xmin + tile_size + tolerance
                    and mins[1] >= ymin - tolerance and maxs[1] <= ymin + tile_size + tolerance),
            })
    return rows


def select_tile_sources(inventories: list[list[dict]], priority_regions: list[str]) -> list[dict]:
    """每个空间 Tile 只选一个来源；列表顺序与原 Notebook 的优先顺序相同。"""
    priority = {region: rank for rank, region in enumerate(priority_regions)}
    if len(priority) != len(priority_regions):
        raise ValueError("区域优先顺序中有重复项。")
    candidates = [row for inventory in inventories for row in inventory]
    if any(row["region"] not in priority for row in candidates):
        raise ValueError("Tile 的区域未列入优先顺序。")
    chosen = {}
    for row in sorted(candidates, key=lambda item: priority[item["region"]]):
        key = (row["tile_xmin"], row["tile_ymin"])
        if key in chosen and chosen[key]["region"] == row["region"]:
            raise ValueError(f"同一区域存在重复 Tile：{row['file_name']}")
        chosen.setdefault(key, row)
    return sorted(chosen.values(), key=lambda row: (row["tile_ymin"], row["tile_xmin"]))


def find_support_tiles(tile: dict, inventory: list[dict], buffer_m: float) -> list[dict]:
    """与核心 Tile 加 Buffer 范围相交的真实文件；不虚构缺失邻块。"""
    if buffer_m < 0:
        raise ValueError("Buffer 不能为负数。")
    x, y, size = tile["tile_xmin"], tile["tile_ymin"], tile["tile_size"]
    left, bottom, right, top = x - buffer_m, y - buffer_m, x + size + buffer_m, y + size + buffer_m
    return [row for row in inventory if
            row["tile_xmin"] < right and row["tile_xmin"] + row["tile_size"] > left
            and row["tile_ymin"] < top and row["tile_ymin"] + row["tile_size"] > bottom]
