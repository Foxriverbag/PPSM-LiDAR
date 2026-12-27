"""复用原批处理 Notebook Step 13D 的 Ground Buffer TIN DTM。"""

from pathlib import Path
from uuid import uuid4

import laspy
import numpy as np
import rasterio
from rasterio.transform import from_origin
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay

from core.airborne.tiles import find_support_tiles


def read_ground_buffer(tile: dict, support_index: list[dict], buffer_m: float,
                       ground_class: int = 2, chunk_size: int = 1_000_000) -> tuple[np.ndarray, list[str]]:
    """读取与核心 Tile 加 Buffer 相交的真实 LAS；XY/Z 单位沿用源文件。"""
    if chunk_size < 1 or buffer_m < 0:
        raise ValueError("分块点数或 Buffer 无效。")
    xmin, ymin, size = tile["tile_xmin"], tile["tile_ymin"], tile["tile_size"]
    bounds = (xmin - buffer_m, ymin - buffer_m,
              xmin + size + buffer_m, ymin + size + buffer_m)
    support = find_support_tiles(tile, support_index, buffer_m)
    ground_parts = []
    for source in support:
        with laspy.open(Path(source["path"])) as reader:
            for points in reader.chunk_iterator(chunk_size):
                x, y, z = np.asarray(points.x), np.asarray(points.y), np.asarray(points.z)
                inside = ((x >= bounds[0]) & (x <= bounds[2]) &
                          (y >= bounds[1]) & (y <= bounds[3]))
                point_class = np.asarray(points.classification)
                withheld = np.asarray(points.withheld, dtype=bool)
                ground = inside & (point_class == ground_class) & ~withheld
                if ground.any():
                    ground_parts.append(np.column_stack((x[ground], y[ground], z[ground])))
    if not ground_parts:
        raise ValueError(f"Buffer 范围没有有效 Ground：{tile['file_name']}")
    return np.concatenate(ground_parts), [row["file_name"] for row in support]


def process_dtm_tile(tile: dict, support_index: list[dict], resolution: float,
                     buffer_m: float, ground_class: int = 2,
                     chunk_size: int = 1_000_000) -> dict:
    """按原算法在 Buffer 网格建 TIN，返回中心核心区 Float32 DTM。"""
    size = tile["tile_size"]
    if resolution <= 0 or size <= 0:
        raise ValueError("Tile 大小和分辨率必须大于零。")
    if not np.isclose(size / resolution, round(size / resolution)) or not np.isclose(
            buffer_m / resolution, round(buffer_m / resolution)):
        raise ValueError("Tile 大小和 Buffer 必须是分辨率的整数倍。")
    xmin, ymin = tile["tile_xmin"], tile["tile_ymin"]
    ground_xyz, support_files = read_ground_buffer(
        tile, support_index, buffer_m, ground_class, chunk_size)

    buffer_pixels = int(round(buffer_m / resolution))
    core_size = int(round(size / resolution))
    full_size = core_size + 2 * buffer_pixels
    full_x = xmin-buffer_m + (np.arange(full_size)+0.5)*resolution
    full_y = ymin+size+buffer_m - (np.arange(full_size)+0.5)*resolution

    # 保留原 Notebook 的 XY 去重、TIN 插值及像元中心采样顺序。
    unique_xy, unique_index = np.unique(ground_xyz[:, :2], axis=0, return_index=True)
    triangulation = Delaunay(unique_xy)
    interpolator = LinearNDInterpolator(
        triangulation, ground_xyz[unique_index, 2], fill_value=np.nan)
    grid_xx, grid_yy = np.meshgrid(full_x, full_y)
    full_dtm = np.asarray(interpolator(grid_xx, grid_yy), dtype=np.float32)
    core_dtm = full_dtm[buffer_pixels:buffer_pixels+core_size,
                        buffer_pixels:buffer_pixels+core_size]
    valid = np.isfinite(core_dtm)
    return {"dtm": core_dtm, "ground_count": len(ground_xyz),
            "unique_xy_count": len(unique_xy), "support_files": support_files,
            "xmin": xmin, "ymin": ymin, "tile_size": size,
            "resolution": resolution, "buffer_m": buffer_m, "ground_class": ground_class,
            "valid_pixels": int(valid.sum()), "nodata_pixels": int((~valid).sum()),
            "min_m": float(core_dtm[valid].min()) if valid.any() else None,
            "max_m": float(core_dtm[valid].max()) if valid.any() else None}


def write_dtm_geotiff(output_path: str, result: dict, crs: str,
                      nodata: float = -9999.0) -> str:
    """把计算结果另存为 GeoTIFF；CRS 必须由调用者明确提供。"""
    output = Path(output_path).resolve()
    if output.exists():
        raise FileExistsError(f"成果文件已存在：{output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"输出目录不存在：{output.parent}")
    if output.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("DTM 输出须为 GeoTIFF。")
    if not crs:
        raise ValueError("需要明确指定水平坐标参考信息。")
    data = result["dtm"]
    if data.ndim != 2 or data.dtype != np.float32:
        raise ValueError("DTM 必须为二维 Float32 数组。")
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    try:
        with rasterio.open(
            temporary, "w", driver="GTiff", height=data.shape[0], width=data.shape[1],
            count=1, dtype="float32", crs=crs,
            transform=from_origin(result["xmin"], result["ymin"] + result["tile_size"],
                                  result["resolution"], result["resolution"]),
            nodata=nodata,
        ) as dataset:
            dataset.write(np.where(np.isfinite(data), data, nodata), 1)
        if output.exists():
            raise FileExistsError(f"成果文件已存在：{output}")
        temporary.rename(output)
    finally:
        temporary.unlink(missing_ok=True)
    return str(output)
