"""复用原 Notebook 的 DTM 双线性采样与逐点离地高度计算。"""

from pathlib import Path
from uuid import uuid4

import laspy
import numpy as np
import rasterio
from rasterio.windows import Window
from scipy.interpolate import RegularGridInterpolator


def make_dtm_sampler(dtm_path: str, xy_bounds: tuple[float, float, float, float]):
    """只读取点云范围及一像元邻域；返回原算法所用的线性采样器。"""
    with rasterio.open(Path(dtm_path)) as dataset:
        transform = dataset.transform
        if transform.b != 0 or transform.d != 0 or transform.a <= 0 or transform.e >= 0:
            raise ValueError("当前仅支持北向上的无旋转 DTM 栅格。")
        xmin, ymin, xmax, ymax = xy_bounds
        col0 = max(0, int(np.floor((xmin - transform.c) / transform.a)) - 1)
        col1 = min(dataset.width, int(np.ceil((xmax - transform.c) / transform.a)) + 2)
        row0 = max(0, int(np.floor((transform.f - ymax) / -transform.e)) - 1)
        row1 = min(dataset.height, int(np.ceil((transform.f - ymin) / -transform.e)) + 2)
        if col1 - col0 < 2 or row1 - row0 < 2:
            raise ValueError("DTM 与点云无足够的可采样重叠范围。")
        dtm = dataset.read(1, window=Window(col0, row0, col1-col0, row1-row0)).astype(float)
        if dataset.nodata is not None:
            dtm[dtm == dataset.nodata] = np.nan
        dtm_x = transform.c + (col0 + np.arange(dtm.shape[1]) + 0.5) * transform.a
        dtm_y = transform.f + (row0 + np.arange(dtm.shape[0]) + 0.5) * transform.e
        sampler = RegularGridInterpolator(
            (dtm_y[::-1], dtm_x), dtm[::-1], bounds_error=False, fill_value=np.nan)
        return sampler, dataset.crs.to_string() if dataset.crs else None


def calculate_normalized_height(x: np.ndarray, y: np.ndarray, z: np.ndarray,
                                withheld: np.ndarray, sampler) -> tuple[np.ndarray, np.ndarray]:
    """非 withheld 点计算 H=Z-DTM；无效点保留 NaN，XYZ 不变。"""
    normalization_input = ~np.asarray(withheld, dtype=bool)
    point_dtm = np.full(z.shape, np.nan, dtype=np.float64)
    sample_xy = np.column_stack((y[normalization_input], x[normalization_input]))
    point_dtm[normalization_input] = sampler(sample_xy)
    normalized_valid = normalization_input & np.isfinite(point_dtm)
    normalized_height = np.full(z.shape, np.nan, dtype=np.float64)
    normalized_height[normalized_valid] = z[normalized_valid] - point_dtm[normalized_valid]
    return normalized_height, normalized_valid


def normalize_point_cloud(source_path: str, dtm_path: str, output_path: str,
                          chunk_size: int = 500_000, cancelled=None, progress=None) -> dict | None:
    """逐块写出原始点及 Float64 离地高度；取消时不留下成果。"""
    if chunk_size < 1:
        raise ValueError("分块点数必须大于零。")
    source, dtm, output = (Path(path).resolve() for path in
                           (source_path, dtm_path, output_path))
    if source.suffix.lower() not in {".las", ".laz"} or output.suffix.lower() not in {".las", ".laz"}:
        raise ValueError("输入和输出均须为 LAS/LAZ 文件。")
    if not source.is_file() or not dtm.is_file():
        raise FileNotFoundError("输入 LAS/LAZ 或 DTM 不存在。")
    if source == output or output.exists():
        raise FileExistsError(f"成果路径已存在或与输入相同：{output}")
    if not output.parent.is_dir() or output.parent == source.parent:
        raise ValueError("成果须保存到已存在且不同于原始 LAS 的目录。")
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    counts = {"input_count": 0, "valid_count": 0, "withheld_count": 0,
              "dtm_unsampleable_count": 0, "negative_height_count": 0}
    try:
        with laspy.open(source) as reader:
            original_header = reader.header
            if "height_above_ground" in original_header.point_format.dimension_names:
                raise ValueError("输入点云已包含 height_above_ground 属性。")
            if original_header.point_count == 0:
                raise ValueError("输入点云没有点记录。")
            bounds = (original_header.mins[0], original_header.mins[1],
                      original_header.maxs[0], original_header.maxs[1])
            sampler, dtm_crs = make_dtm_sampler(str(dtm), bounds)
            header = original_header.copy()
            header.add_extra_dim(laspy.ExtraBytesParams(
                name="height_above_ground", type=np.float64,
                description="Z minus bilinear DTM"))
            with laspy.open(temporary, mode="w", header=header) as writer:
                for points in reader.chunk_iterator(chunk_size):
                    if cancelled is not None and cancelled():
                        return None
                    heights, valid = calculate_normalized_height(
                        np.asarray(points.x), np.asarray(points.y), np.asarray(points.z),
                        np.asarray(points.withheld), sampler)
                    converted = laspy.PackedPointRecord.from_point_record(points, header.point_format)
                    converted["height_above_ground"] = heights
                    writer.write_points(converted)
                    counts["input_count"] += len(points)
                    counts["valid_count"] += int(np.count_nonzero(valid))
                    counts["withheld_count"] += int(np.count_nonzero(points.withheld))
                    counts["dtm_unsampleable_count"] += int(np.count_nonzero(
                        ~np.asarray(points.withheld, dtype=bool) & ~valid))
                    counts["negative_height_count"] += int(np.count_nonzero(heights < 0))
                    if progress is not None:
                        progress(int(10 + 85 * counts["input_count"] / original_header.point_count))
            if counts["input_count"] != original_header.point_count:
                raise ValueError("实际点数与 LAS/LAZ 文件头不一致。")
            if cancelled is not None and cancelled():
                return None
            if output.exists():
                raise FileExistsError(f"成果文件已存在：{output}")
            temporary.rename(output)
            return {"source_path": str(source), "dtm_path": str(dtm),
                    "output_path": str(output), "height_dimension": "height_above_ground",
                    "height_unit": "与源 LAS 高程及 DTM 一致", "dtm_crs": dtm_crs,
                    "source_crs": (original_header.parse_crs().to_string()
                                   if original_header.parse_crs() else None), **counts}
    finally:
        temporary.unlink(missing_ok=True)
