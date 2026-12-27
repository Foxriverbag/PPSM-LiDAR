"""按研究者确认的方法从原始点高生成单 Tile DSM。"""

from pathlib import Path
from uuid import uuid4

import laspy
import numpy as np
import rasterio
from rasterio.transform import from_origin

from core.airborne.tiles import build_tile_inventory


def process_dsm_tile(source_path: str, resolution: float = 1.0,
                     classifications: tuple[int, ...] | None = None,
                     chunk_size: int = 500_000, cancelled=None, progress=None) -> dict | None:
    """核心区非 withheld 点的原始 Z 按像元取最大值；不去噪或插值。"""
    if resolution <= 0 or chunk_size < 1:
        raise ValueError("分辨率和分块点数必须大于零。")
    if classifications is not None and (not classifications or any(
            not 0 <= code <= 255 for code in classifications)):
        raise ValueError("分类代码须在 0–255 之间。")
    tile = build_tile_inventory([source_path], "当前区域")[0]
    if tile["point_count"] == 0 or not tile["inside_named_tile"]:
        raise ValueError("LAS 没有点记录或范围超出文件名指定的核心 Tile。")
    xmin, ymin, size = tile["tile_xmin"], tile["tile_ymin"], tile["tile_size"]
    if not np.isclose(size / resolution, round(size / resolution)):
        raise ValueError("Tile 大小必须是 DSM 分辨率的整数倍。")
    grid_size = int(round(size / resolution))
    maximum = np.full(grid_size * grid_size, -np.inf, dtype=np.float64)
    input_count = selected_count = 0
    with laspy.open(source_path) as reader:
        for points in reader.chunk_iterator(chunk_size):
            if cancelled is not None and cancelled():
                return None
            x, y, z = np.asarray(points.x), np.asarray(points.y), np.asarray(points.z)
            inside = ((x >= xmin) & (x < xmin + size) &
                      (y >= ymin) & (y < ymin + size))
            selected = inside & ~np.asarray(points.withheld, dtype=bool) & np.isfinite(z)
            if classifications is not None:
                selected &= np.isin(np.asarray(points.classification), classifications)
            col = np.clip(np.floor((x[selected] - xmin) / resolution).astype(int), 0, grid_size - 1)
            row = np.clip(np.floor((ymin + size - y[selected]) / resolution).astype(int), 0, grid_size - 1)
            np.maximum.at(maximum, row * grid_size + col, z[selected])
            input_count += len(points)
            selected_count += int(selected.sum())
            if progress is not None:
                progress(int(5 + 80 * input_count / reader.header.point_count))
        if input_count != reader.header.point_count:
            raise ValueError("实际点数与 LAS/LAZ 文件头不一致。")
    dsm = maximum.reshape(grid_size, grid_size).astype(np.float32)
    dsm[~np.isfinite(dsm)] = np.nan
    return {"dsm": dsm, "source_path": str(Path(source_path).resolve()),
            "xmin": xmin, "ymin": ymin, "tile_size": size,
            "resolution": resolution, "classifications": list(classifications) if classifications else None,
            "input_count": input_count, "selected_count": selected_count,
            "valid_pixels": int(np.isfinite(dsm).sum()), "nodata_pixels": int(np.isnan(dsm).sum())}


def write_dsm_geotiff(output_path: str, result: dict, crs: str) -> str:
    """DSM 另存为 Float32 GeoTIFF；水平 CRS 须由用户确认的资料提供。"""
    output = Path(output_path).resolve()
    if output.exists():
        raise FileExistsError(f"成果文件已存在：{output}")
    if not output.parent.is_dir() or output.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("请选择已存在目录下的新 GeoTIFF 成果路径。")
    if not crs:
        raise ValueError("需要明确指定水平坐标参考信息。")
    data = result["dsm"]
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    try:
        with rasterio.open(
            temporary, "w", driver="GTiff", height=data.shape[0], width=data.shape[1],
            count=1, dtype="float32", crs=crs,
            transform=from_origin(result["xmin"], result["ymin"] + result["tile_size"],
                                  result["resolution"], result["resolution"]),
            nodata=-9999.0,
        ) as dataset:
            dataset.write(np.where(np.isfinite(data), data, -9999.0), 1)
        if output.exists():
            raise FileExistsError(f"成果文件已存在：{output}")
        temporary.rename(output)
    finally:
        temporary.unlink(missing_ok=True)
    return str(output)
