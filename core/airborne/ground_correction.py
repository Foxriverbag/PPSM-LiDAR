"""复用原 Notebook Step 16 的从化异常 Ground 检测与修正。"""

import csv
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
from scipy.interpolate import LinearNDInterpolator
from scipy.ndimage import generic_filter
from scipy.spatial import Delaunay

from core.airborne.dtm import read_ground_buffer, write_dtm_geotiff


def detect_ground_outliers(ground_xyz: np.ndarray, bounds: tuple[float, float, float, float],
                           reference_resolution: float = 10.0,
                           reference_window: int = 3,
                           threshold: float = 30.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """10 m 格中位数、3×3 局部中位数；z<0 或绝对残差超阈值。"""
    if reference_resolution <= 0 or reference_window < 1 or threshold < 0:
        raise ValueError("参考网格、窗口或残差阈值无效。")
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    if not np.isclose(width / reference_resolution, round(width / reference_resolution)) or not np.isclose(
            height / reference_resolution, round(height / reference_resolution)):
        raise ValueError("Buffer 范围须是参考网格分辨率的整数倍。")
    cols = rows = int(round(width / reference_resolution))
    col = np.clip(np.floor((ground_xyz[:, 0] - bounds[0]) / reference_resolution).astype(int), 0, cols - 1)
    row = np.clip(np.floor((bounds[3] - ground_xyz[:, 1]) / reference_resolution).astype(int), 0, rows - 1)
    medians = pd.DataFrame({"row": row, "col": col, "z": ground_xyz[:, 2]}).groupby(["row", "col"])["z"].median()
    reference = np.full((rows, cols), np.nan)
    reference[medians.index.get_level_values("row"), medians.index.get_level_values("col")] = medians.to_numpy()

    def finite_median(values):
        finite = values[np.isfinite(values)]
        return np.median(finite) if len(finite) else np.nan

    local = generic_filter(reference, finite_median, size=reference_window,
                           mode="constant", cval=np.nan)
    point_reference = local[row, col]
    residual = ground_xyz[:, 2] - point_reference
    outlier = ((ground_xyz[:, 2] < 0) |
               (np.isfinite(residual) & (np.abs(residual) > threshold)))
    return outlier, residual, point_reference


def inspect_ground_tile(tile: dict, inventory: list[dict], buffer_m: float = 50.0,
                        reference_resolution: float = 10.0,
                        reference_window: int = 3, threshold: float = 30.0,
                        ground_class: int = 2) -> dict:
    """仅检查选定支撑点；返回修正所需中间数组与审计统计。"""
    xmin, ymin, size = tile["tile_xmin"], tile["tile_ymin"], tile["tile_size"]
    bounds = (xmin-buffer_m, ymin-buffer_m, xmin+size+buffer_m, ymin+size+buffer_m)
    points, support = read_ground_buffer(tile, inventory, buffer_m, ground_class)
    outlier, residual, point_reference = detect_ground_outliers(
        points, bounds, reference_resolution, reference_window, threshold)
    low = outlier & (points[:, 2] >= 0) & (residual < 0)
    high = outlier & (points[:, 2] >= 0) & (residual > 0)
    return {"ground_xyz": points, "outlier": outlier, "residual": residual,
            "point_reference": point_reference,
            "summary": {"tile": tile["file_name"], "support_files": support,
                        "ground_points": len(points), "outlier_points": int(outlier.sum()),
                        "removed_below_zero": int((outlier & (points[:, 2] < 0)).sum()),
                        "removed_low_residual": int(low.sum()),
                        "removed_high_residual": int(high.sum()),
                        "buffer_m": buffer_m, "reference_resolution_m": reference_resolution,
                        "reference_window": reference_window, "threshold_m": threshold,
                        "ground_class": ground_class,
                        "method": "z<0 或绝对局部残差超阈值；仅适用已核实的从化规则"}}


def correct_ground_tile(tile: dict, inspected: dict, resolution: float = 1.0,
                        buffer_m: float = 50.0) -> dict:
    """按原算法以保留的 Ground 建 Buffer TIN，裁剪核心区。"""
    points = inspected["ground_xyz"][~inspected["outlier"]]
    unique_xy, unique_index = np.unique(points[:, :2], axis=0, return_index=True)
    interpolator = LinearNDInterpolator(
        Delaunay(unique_xy), points[unique_index, 2], fill_value=np.nan)
    xmin, ymin, size = tile["tile_xmin"], tile["tile_ymin"], tile["tile_size"]
    if not np.isclose(size / resolution, round(size / resolution)) or not np.isclose(
            buffer_m / resolution, round(buffer_m / resolution)):
        raise ValueError("Tile 大小和 Buffer 须是 DTM 分辨率的整数倍。")
    full_size = int(round((size + 2 * buffer_m) / resolution))
    full_x = xmin-buffer_m + (np.arange(full_size)+0.5)*resolution
    full_y = ymin+size+buffer_m - (np.arange(full_size)+0.5)*resolution
    grid_xx, grid_yy = np.meshgrid(full_x, full_y)
    full_dtm = np.asarray(interpolator(grid_xx, grid_yy), dtype=np.float32)
    pixels = int(round(buffer_m / resolution))
    core_size = int(round(size / resolution))
    dtm = full_dtm[pixels:pixels+core_size, pixels:pixels+core_size]
    valid = np.isfinite(dtm)
    return {"dtm": dtm, "xmin": xmin, "ymin": ymin, "tile_size": size,
            "resolution": resolution, "buffer_m": buffer_m,
            "valid_pixels": int(valid.sum()), "nodata_pixels": int((~valid).sum()),
            "negative_pixels": int((dtm[valid] < 0).sum()),
            "min_m": float(dtm[valid].min()) if valid.any() else None,
            "max_m": float(dtm[valid].max()) if valid.any() else None}


def write_ground_correction(output_path: str, tile: dict, inspected: dict,
                            corrected: dict, crs: str) -> tuple[str, str]:
    """另存修正 DTM 和异常点 CSV；两者均不覆盖已有文件。"""
    output = Path(output_path).resolve()
    audit = output.with_name(output.stem + "_ground_outliers.csv")
    if output.exists() or audit.exists():
        raise FileExistsError("修正 DTM 或配套异常点清单已存在。")
    temporary = audit.with_name(f".{audit.stem}.{uuid4().hex}.csv")
    try:
        with temporary.open("x", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(["x", "y", "z", "local_reference", "residual", "reason"])
            xyz = inspected["ground_xyz"]
            for index in np.flatnonzero(inspected["outlier"]):
                reason = "below_zero" if xyz[index, 2] < 0 else "local_residual"
                writer.writerow([*xyz[index], inspected["point_reference"][index],
                                 inspected["residual"][index], reason])
        dtm_path = write_dtm_geotiff(str(output), corrected, crs)
        try:
            temporary.rename(audit)
        except Exception:
            output.unlink(missing_ok=True)
            raise
        return dtm_path, str(audit)
    finally:
        temporary.unlink(missing_ok=True)
