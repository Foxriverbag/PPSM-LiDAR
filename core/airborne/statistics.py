"""LAS/LAZ 基础统计：逐点扫描原始数据，不使用显示抽样。"""

from pathlib import Path
from typing import Callable

import laspy
import numpy as np


class TaskCancelled(Exception):
    """调用者请求停止，结果不应作为完成结果保存。"""


def summarize_point_cloud(
    path: str,
    progress: Callable[[int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    chunk_size: int = 100_000,
) -> dict:
    """返回点数、XYZ 范围与均值、分类点数；XYZ 单位沿用源文件。"""
    source = Path(path)
    if not source.is_file() or source.suffix.lower() not in {".las", ".laz"}:
        raise ValueError(f"找不到 LAS/LAZ 文件：{source}")
    if chunk_size < 1:
        raise ValueError("分块点数必须大于零。")
    count = 0
    minimum = np.full(3, np.inf)
    maximum = np.full(3, -np.inf)
    sums = np.zeros(3, dtype=np.float64)
    classes: dict[int, int] = {}
    with laspy.open(source) as reader:
        total = int(reader.header.point_count)
        if total == 0:
            raise ValueError("点云文件没有点记录。")
        crs = reader.header.parse_crs()
        for chunk in reader.chunk_iterator(chunk_size):
            if cancelled and cancelled():
                raise TaskCancelled("任务已取消。")
            xyz = np.column_stack((chunk.x, chunk.y, chunk.z))
            minimum = np.minimum(minimum, xyz.min(axis=0))
            maximum = np.maximum(maximum, xyz.max(axis=0))
            sums += xyz.sum(axis=0, dtype=np.float64)
            keys, values = np.unique(np.asarray(chunk.classification), return_counts=True)
            for key, value in zip(keys, values):
                code = int(key)
                classes[code] = classes.get(code, 0) + int(value)
            count += len(chunk)
            if progress:
                progress(min(100, count * 100 // total))
    if cancelled and cancelled():
        raise TaskCancelled("任务已取消。")
    if count != total:
        raise ValueError("实际点数与文件头不一致。")
    return {
        "method": "完整点云基础统计",
        "source_path": str(source.resolve()),
        "source_crs": crs.to_string() if crs else None,
        "point_count": count,
        "xyz_min": minimum.tolist(),
        "xyz_max": maximum.tolist(),
        "xyz_mean": (sums / count).tolist(),
        "classification_counts": {str(k): classes[k] for k in sorted(classes)},
        "coordinate_unit": "源文件单位（LAS 文件头未声明时需用户确认）",
        "used_display_sample": False,
    }
