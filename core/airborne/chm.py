"""复用科研 Notebook Step 13E/16 的单 Tile 原始 CHM 计算。"""

from pathlib import Path
from uuid import uuid4

import laspy
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_origin

from core.airborne.normalization import make_dtm_sampler
from core.airborne.tiles import build_tile_inventory


def process_chm_tile(source_path: str, dtm_path: str, resolution: float = 25.0,
                     percentile: float = 98.0, canopy_classes: tuple[int, ...] = (1, 4),
                     minimum_height: float = 0.0, minimum_points: int = 1,
                     chunk_size: int = 500_000, cancelled=None, progress=None) -> dict | None:
    """仅核心区指定类别非 withheld 点；逐点归一化后按格分位数聚合。"""
    if chunk_size < 1 or resolution <= 0 or not 0 < percentile <= 100 or minimum_points < 1:
        raise ValueError("分块点数、分辨率、百分位或最少点数无效。")
    if not canopy_classes or any(not 0 <= code <= 255 for code in canopy_classes):
        raise ValueError("请选择有效的冠层分类代码。")
    tile = build_tile_inventory([source_path], "当前区域")[0]
    if tile["point_count"] == 0:
        raise ValueError("输入点云没有点记录。")
    if not tile["inside_named_tile"]:
        raise ValueError("LAS 范围超出文件名指定的核心 Tile。")
    xmin, ymin, size = tile["tile_xmin"], tile["tile_ymin"], tile["tile_size"]
    if not np.isclose(size / resolution, round(size / resolution)):
        raise ValueError("Tile 大小必须是 CHM 分辨率的整数倍。")
    grid_size = int(round(size / resolution))
    sampler, dtm_crs = make_dtm_sampler(
        dtm_path, (xmin, ymin, xmin + size, ymin + size))
    if dtm_crs is None:
        raise ValueError("输入 DTM 缺少水平 CRS，不能写出 CHM。")
    parts = []
    with laspy.open(source_path) as reader:
        read_count = 0
        for points in reader.chunk_iterator(chunk_size):
            if cancelled is not None and cancelled():
                return None
            x, y, z = np.asarray(points.x), np.asarray(points.y), np.asarray(points.z)
            inside = ((x >= xmin) & (x < xmin + size) &
                      (y >= ymin) & (y < ymin + size))
            canopy = (inside & np.isin(np.asarray(points.classification), canopy_classes)
                      & ~np.asarray(points.withheld, dtype=bool))
            if canopy.any():
                parts.append(np.column_stack((x[canopy], y[canopy], z[canopy])))
            read_count += len(points)
            if progress is not None:
                progress(int(5 + 40 * read_count / reader.header.point_count))
        if read_count != reader.header.point_count:
            raise ValueError("实际点数与 LAS/LAZ 文件头不一致。")
    canopy_xyz = np.concatenate(parts) if parts else np.empty((0, 3), dtype=float)
    if cancelled is not None and cancelled():
        return None
    # 保留原 Notebook 的 (y, x) 采样、非负高度筛选及 Pandas 分组分位数。
    terrain = sampler(np.column_stack((canopy_xyz[:, 1], canopy_xyz[:, 0])))
    height = canopy_xyz[:, 2] - terrain
    valid = np.isfinite(height) & (height >= minimum_height)
    col = np.floor((canopy_xyz[valid, 0] - xmin) / resolution).astype(int)
    row = np.floor((ymin + size - canopy_xyz[valid, 1]) / resolution).astype(int)
    col = np.clip(col, 0, grid_size - 1)
    row = np.clip(row, 0, grid_size - 1)
    grouped = pd.DataFrame({"cell": row * grid_size + col,
                            "height": height[valid]}).groupby("cell")["height"]
    counts = grouped.size()
    values = grouped.max() if percentile == 100 else grouped.quantile(percentile / 100)
    selected = counts.index[counts >= minimum_points].to_numpy(dtype=int)
    chm = np.full((grid_size, grid_size), np.nan, dtype=np.float32)
    chm.ravel()[selected] = values.loc[selected].to_numpy(dtype=np.float32)
    if progress is not None:
        progress(85)
    return {"chm": chm, "source_path": str(Path(source_path).resolve()),
            "dtm_path": str(Path(dtm_path).resolve()), "dtm_crs": dtm_crs,
            "xmin": xmin, "ymin": ymin, "tile_size": size,
            "resolution": resolution, "percentile": percentile,
            "canopy_classes": list(canopy_classes), "minimum_height": minimum_height,
            "minimum_points": minimum_points, "canopy_input_count": len(canopy_xyz),
            "valid_height_count": int(valid.sum()), "valid_pixels": int(np.isfinite(chm).sum()),
            "nodata_pixels": int(np.isnan(chm).sum())}


def write_chm_geotiff(output_path: str, result: dict) -> str:
    """将单 Tile Raw CHM 另存为 Float32 GeoTIFF。"""
    output = Path(output_path).resolve()
    if output.exists():
        raise FileExistsError(f"成果文件已存在：{output}")
    if not output.parent.is_dir() or output.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("请选择已存在目录下的新 GeoTIFF 成果路径。")
    data = result["chm"]
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    try:
        with rasterio.open(
            temporary, "w", driver="GTiff", height=data.shape[0], width=data.shape[1],
            count=1, dtype="float32", crs=result["dtm_crs"],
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
