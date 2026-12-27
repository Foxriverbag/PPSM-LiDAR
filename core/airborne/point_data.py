"""完整 LAS/LAZ 点的属性检查和筛选；不使用显示抽样。"""

from pathlib import Path
from uuid import uuid4

import laspy
import numpy as np


def inspect_attributes(path: str, chunk_size: int = 500_000) -> dict:
    """逐块统计分类、回波、withheld 和强度；坐标沿用源文件单位。"""
    if chunk_size < 1:
        raise ValueError("分块点数必须大于零。")
    source = Path(path)
    with laspy.open(source) as reader:
        header = reader.header
        classes: dict[int, int] = {}
        returns: dict[int, int] = {}
        withheld_count = 0
        intensity_min, intensity_max = None, None
        xyz_min = np.full(3, np.inf)
        xyz_max = np.full(3, -np.inf)
        count = 0
        for points in reader.chunk_iterator(chunk_size):
            count += len(points)
            # 统计真实点坐标，不把可能过期的 Header 范围当作计算结果。
            xyz = np.column_stack((points.x, points.y, points.z))
            xyz_min = np.minimum(xyz_min, xyz.min(axis=0))
            xyz_max = np.maximum(xyz_max, xyz.max(axis=0))
            for values, totals in ((points.classification, classes),
                                   (points.return_number, returns)):
                keys, amounts = np.unique(np.asarray(values), return_counts=True)
                for key, amount in zip(keys, amounts):
                    code = int(key)
                    totals[code] = totals.get(code, 0) + int(amount)
            withheld_count += int(np.count_nonzero(points.withheld))
            intensity = np.asarray(points.intensity)
            if len(intensity):
                local_min, local_max = int(intensity.min()), int(intensity.max())
                intensity_min = local_min if intensity_min is None else min(intensity_min, local_min)
                intensity_max = local_max if intensity_max is None else max(intensity_max, local_max)
        if count != header.point_count:
            raise ValueError("实际点数与 LAS/LAZ 文件头不一致。")
        if count == 0:
            raise ValueError("点云文件没有点记录。")
        crs = header.parse_crs()
        return {
            "source_path": str(source.resolve()),
            "point_count": count,
            "xyz_min": xyz_min.tolist(),
            "xyz_max": xyz_max.tolist(),
            "source_crs": crs.to_string() if crs else None,
            "point_format": header.point_format.id,
            "las_version": str(header.version),
            "dimensions": list(header.point_format.dimension_names),
            "classification_counts": classes,
            "return_counts": returns,
            "withheld_count": withheld_count,
            "intensity_min": intensity_min,
            "intensity_max": intensity_max,
        }


def extract_points(
    source_path: str,
    output_path: str,
    classifications: set[int] | None = None,
    attribute_ranges: dict[str, tuple[float | None, float | None]] | None = None,
    exclude_withheld: bool = False,
    chunk_size: int = 500_000,
    xy_bounds: tuple[float, float, float, float] | None = None,
    cancelled=None,
    progress=None,
) -> dict | None:
    """按原始属性及可选 XY 矩形筛选，保留全部点维度；区间两端均包含。"""
    if chunk_size < 1:
        raise ValueError("分块点数必须大于零。")
    source, output = Path(source_path).resolve(), Path(output_path).resolve()
    if source == output or output.exists():
        raise FileExistsError(f"输出文件已存在或与原始文件相同：{output}")
    if source.suffix.lower() not in {".las", ".laz"} or output.suffix.lower() not in {".las", ".laz"}:
        raise ValueError("输入和输出均须为 LAS/LAZ 文件。")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"输出目录不存在：{output.parent}")
    ranges = attribute_ranges or {}
    if xy_bounds is not None:
        if len(xy_bounds) != 4 or not all(np.isfinite(xy_bounds)):
            raise ValueError("裁剪范围须为有限的 xmin、ymin、xmax、ymax。")
        xmin, ymin, xmax, ymax = xy_bounds
        if xmin >= xmax or ymin >= ymax:
            raise ValueError("裁剪范围须满足 xmin < xmax 且 ymin < ymax。")
    for name, bounds in ranges.items():
        if len(bounds) != 2 or (bounds[0] is not None and bounds[1] is not None and bounds[0] > bounds[1]):
            raise ValueError(f"属性范围无效：{name}")
    selected = 0
    total = 0
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    try:
        with laspy.open(source) as reader:
            dimensions = set(reader.header.point_format.dimension_names)
            if unknown := set(ranges) - dimensions:
                raise ValueError(f"LAS/LAZ 不含属性：{', '.join(sorted(unknown))}")
            with laspy.open(temporary, mode="w", header=reader.header) as writer:
                for points in reader.chunk_iterator(chunk_size):
                    if cancelled is not None and cancelled():
                        return None
                    total += len(points)
                    mask = np.ones(len(points), dtype=bool)
                    if xy_bounds is not None:
                        mask &= (points.x >= xmin) & (points.x <= xmax)
                        mask &= (points.y >= ymin) & (points.y <= ymax)
                    if classifications is not None:
                        mask &= np.isin(np.asarray(points.classification), list(classifications))
                    if exclude_withheld:
                        mask &= ~np.asarray(points.withheld, dtype=bool)
                    for name, (lower, upper) in ranges.items():
                        values = np.asarray(points[name])
                        if lower is not None:
                            mask &= values >= lower
                        if upper is not None:
                            mask &= values <= upper
                    if mask.any():
                        kept = points[mask]
                        writer.write_points(kept)
                        selected += len(kept)
                    if progress is not None and reader.header.point_count:
                        progress(5 + int(90 * total / reader.header.point_count))
            if total != reader.header.point_count:
                raise ValueError("实际点数与 LAS/LAZ 文件头不一致。")
        if cancelled is not None and cancelled():
            return None
        # 新文件写完后才进入正式路径，避免把中途失败的文件当作成果。
        if output.exists():
            raise FileExistsError(f"输出文件已存在：{output}")
        temporary.rename(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {"source_path": str(source), "output_path": str(output),
            "input_count": total, "selected_count": selected,
            "classifications": sorted(classifications) if classifications is not None else None,
            "attribute_ranges": ranges, "exclude_withheld": exclude_withheld,
            "xy_bounds": list(xy_bounds) if xy_bounds is not None else None}


def extract_ground_points(source_path: str, output_path: str, ground_class: int = 2) -> dict:
    """沿用原代码的 Ground 分类与 withheld 筛选，不修改原始文件。"""
    return extract_points(source_path, output_path,
                          classifications={ground_class}, exclude_withheld=True)
