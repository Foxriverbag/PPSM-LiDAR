"""只读提取 LAS/LAZ 的有限显示样本，不改变科研原始数据。"""

from dataclasses import dataclass
from pathlib import Path

import laspy
import numpy as np
from pyproj import CRS


CHUNK_SIZE = 1_000_000
DEFAULT_PREVIEW_POINTS = 500_000


@dataclass
class PointCloudPreview:
    path: Path
    source_count: int
    sample_indices: np.ndarray
    source_xyz: np.ndarray
    intensity: np.ndarray
    classification: np.ndarray
    source_crs: str | None
    source_bounds: tuple[tuple[float, float, float], tuple[float, float, float]]
    point_format: int
    crs_override: str | None = None
    crs_label: str | None = None
    vertical_reference: str | None = None

    @property
    def display_count(self) -> int:
        return len(self.sample_indices)

    @property
    def effective_crs(self) -> str | None:
        return self.source_crs or self.crs_override


def read_point_cloud(
    path: str,
    max_points: int = DEFAULT_PREVIEW_POINTS,
    crs_override: str | None = None,
    crs_label: str | None = None,
    vertical_reference: str | None = None,
) -> PointCloudPreview:
    """按文件顺序均匀取样，始终分块读取全部记录。"""
    source = Path(path)
    if source.suffix.lower() not in {".las", ".laz"}:
        raise ValueError("仅支持 LAS 和 LAZ 文件。")
    if not source.is_file():
        raise FileNotFoundError(f"找不到点云文件：{source}")
    if max_points <= 0:
        raise ValueError("显示点数上限必须大于 0。")

    with laspy.open(source) as reader:
        header = reader.header
        source_count = int(header.point_count)
        if source_count == 0:
            raise ValueError("点云文件没有点记录。")
        sample_count = min(source_count, max_points)
        sample_indices = np.linspace(
            0, source_count - 1, sample_count, dtype=np.int64
        )
        source_xyz = np.empty((sample_count, 3), dtype=np.float64)
        intensity = np.empty(sample_count, dtype=np.uint16)
        classification = np.empty(sample_count, dtype=np.uint8)

        first_index = 0
        selected_until = 0
        for chunk in reader.chunk_iterator(CHUNK_SIZE):
            next_index = first_index + len(chunk)
            next_selected = int(np.searchsorted(sample_indices, next_index))
            positions = sample_indices[selected_until:next_selected] - first_index
            if len(positions):
                source_xyz[selected_until:next_selected, 0] = np.asarray(chunk.x)[positions]
                source_xyz[selected_until:next_selected, 1] = np.asarray(chunk.y)[positions]
                source_xyz[selected_until:next_selected, 2] = np.asarray(chunk.z)[positions]
                intensity[selected_until:next_selected] = np.asarray(chunk.intensity)[positions]
                classification[selected_until:next_selected] = np.asarray(chunk.classification)[positions]
            first_index = next_index
            selected_until = next_selected

        if selected_until != sample_count:
            raise ValueError("文件中的点数与 LAS/LAZ 文件头不一致。")
        crs = header.parse_crs()
        if crs is None and crs_override:
            crs_override = CRS.from_user_input(crs_override).to_string()
        else:
            crs_override = None
        return PointCloudPreview(
            path=source,
            source_count=source_count,
            sample_indices=sample_indices,
            source_xyz=source_xyz,
            intensity=intensity,
            classification=classification,
            source_crs=str(crs) if crs is not None else None,
            source_bounds=(tuple(header.mins), tuple(header.maxs)),
            point_format=header.point_format.id,
            crs_override=crs_override,
            crs_label=crs_label if crs_override else None,
            vertical_reference=vertical_reference if crs_override else None,
        )
