"""通用点云工具：完整点记录合并与矩形裁剪。"""

from pathlib import Path
from uuid import uuid4

import laspy
import numpy as np

from core.airborne.point_data import extract_points


def merge_point_clouds(source_paths: list[str], output_path: str,
                       chunk_size: int = 500_000,
                       cancelled=None, progress=None) -> dict | None:
    """按输入顺序逐块合并兼容 LAS/LAZ；不重投影、不去重。"""
    if chunk_size < 1:
        raise ValueError("分块点数必须大于零。")
    sources = [Path(path).resolve() for path in source_paths]
    output = Path(output_path).resolve()
    if len(sources) < 2 or len(set(sources)) != len(sources):
        raise ValueError("合并须选择至少两个不重复的 LAS/LAZ。")
    if output.exists() or output in sources:
        raise FileExistsError(f"输出文件已存在或与原始文件相同：{output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"输出目录不存在：{output.parent}")
    if output.suffix.lower() not in {".las", ".laz"}:
        raise ValueError("输出须为 LAS/LAZ 文件。")
    for source in sources:
        if not source.is_file() or source.suffix.lower() not in {".las", ".laz"}:
            raise ValueError(f"输入须为存在的 LAS/LAZ：{source}")
        if source.parent == output.parent:
            raise ValueError("处理成果须保存到与原始输入不同的目录。")

    headers = []
    for source in sources:
        with laspy.open(source) as reader:
            headers.append(reader.header)
    first = headers[0]
    for source, header in zip(sources[1:], headers[1:]):
        if (str(header.version) != str(first.version)
                or header.point_format.dtype() != first.point_format.dtype()
                or not np.array_equal(header.scales, first.scales)
                or header.parse_crs() != first.parse_crs()):
            raise ValueError(f"点格式、版本、坐标精度或 CRS 不兼容：{source}")
        # Tile 可有不同整数坐标偏移；仅在可精确换算到首文件网格时合并。
        shift = (header.offsets - first.offsets) / first.scales
        if not np.allclose(shift, np.rint(shift), rtol=0, atol=1e-6):
            raise ValueError(f"坐标偏移无法按原精度精确换算：{source}")
        raw_min = (header.mins - first.offsets) / first.scales
        raw_max = (header.maxs - first.offsets) / first.scales
        if np.any(raw_min < np.iinfo(np.int32).min) or np.any(raw_max > np.iinfo(np.int32).max):
            raise ValueError(f"输出 LAS 整数坐标范围不足：{source}")
    expected = sum(header.point_count for header in headers)
    if expected == 0:
        raise ValueError("输入点云没有点记录。")
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    counts = []
    written = 0
    try:
        with laspy.open(temporary, mode="w", header=first) as writer:
            for source, header in zip(sources, headers):
                count = 0
                with laspy.open(source) as reader:
                    for points in reader.chunk_iterator(chunk_size):
                        if cancelled is not None and cancelled():
                            return None
                        writer.write_points(points)
                        count += len(points)
                        written += len(points)
                        if progress is not None:
                            progress(5 + int(90 * written / expected))
                if count != header.point_count:
                    raise ValueError(f"实际点数与文件头不一致：{source}")
                counts.append(count)
        if cancelled is not None and cancelled():
            return None
        if output.exists():
            raise FileExistsError(f"输出文件已存在：{output}")
        temporary.rename(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {"source_paths": [str(path) for path in sources], "source_counts": counts,
            "output_path": str(output), "output_count": written,
            "source_crs": first.parse_crs().to_string() if first.parse_crs() else None,
            "point_format": first.point_format.id, "las_version": str(first.version)}


def crop_point_cloud(source_path: str, output_path: str,
                     xy_bounds: tuple[float, float, float, float],
                     classifications: set[int] | None = None,
                     attribute_ranges: dict | None = None,
                     exclude_withheld: bool = False,
                     cancelled=None, progress=None) -> dict | None:
    """直接复用 Step 2 的全量点筛选，附加 XY 矩形条件。"""
    source = Path(source_path).resolve()
    output = Path(output_path).resolve()
    if source.parent == output.parent:
        raise ValueError("处理成果须保存到与原始输入不同的目录。")
    return extract_points(source_path, output_path, classifications,
                          attribute_ranges, exclude_withheld, xy_bounds=xy_bounds,
                          cancelled=cancelled, progress=progress)
