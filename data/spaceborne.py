"""只读获取 ATL03 光子与 GEDI L1B 接收波形，供图表预览。"""

from dataclasses import dataclass
from pathlib import Path

import h5py
import numpy as np


@dataclass
class PhotonProfile:
    path: Path
    beam: str
    distance_m: np.ndarray
    height_m: np.ndarray
    source_count: int
    loaded_count: int
    invalid_count: int


@dataclass
class GediWaveform:
    path: Path
    beam: str
    shot_index: int
    shot_number: int
    time_ns: np.ndarray
    amplitude: np.ndarray
    shot_count: int


def inspect_beams(path: str, kind: str) -> list[tuple[str, int]]:
    """仅检查 HDF5 元数据，不读取大型观测数组。"""
    if kind not in ("atl03", "gedi"):
        raise ValueError("不支持的数据类型。")
    with h5py.File(path, "r") as file:
        beams = []
        for name in file:
            group = file[name]
            if not isinstance(group, h5py.Group):
                continue
            if kind == "atl03" and name.startswith("gt"):
                if "heights/h_ph" in group and "geolocation/segment_dist_x" in group:
                    beams.append((name, len(group["heights/h_ph"])))
            elif kind == "gedi" and name.startswith("BEAM"):
                if all(field in group for field in (
                    "shot_number", "rxwaveform", "rx_sample_start_index", "rx_sample_count",
                    "geolocation/bounce_time_offset_bin0", "geolocation/bounce_time_offset_lastbin",
                )):
                    beams.append((name, len(group["shot_number"])))
    if not beams:
        raise ValueError("未发现所需的 ATL03 光子束或 GEDI L1B 波形束。请核对数据产品。")
    return beams


def read_atl03(path: str, beam: str, limit: int = 200_000) -> PhotonProfile:
    """读取指定束开头的光子；横轴为段起点加段内距离，单位米。"""
    if limit < 1:
        raise ValueError("读取光子数量必须大于零。")
    with h5py.File(path, "r") as file:
        if beam not in file or not beam.startswith("gt"):
            raise ValueError(f"找不到 ATL03 光子束：{beam}")
        group = file[beam]
        heights = group["heights"]
        geolocation = group["geolocation"]
        source_count = len(heights["h_ph"])
        count = min(source_count, limit)
        if count == 0:
            raise ValueError("所选光子束没有光子。")
        h = np.asarray(heights["h_ph"][:count], dtype=np.float64)
        along = np.asarray(heights["dist_ph_along"][:count], dtype=np.float64)
        starts = np.asarray(geolocation["ph_index_beg"][:], dtype=np.int64)
        counts = np.asarray(geolocation["segment_ph_cnt"][:], dtype=np.int64)
        segment_distance = np.asarray(geolocation["segment_dist_x"][:], dtype=np.float64)
        valid = (starts > 0) & (counts > 0)
        starts, counts, segment_distance = starts[valid] - 1, counts[valid], segment_distance[valid]
        if len(starts) == 0 or not np.all(np.diff(starts) > 0):
            raise ValueError("ATL03 分段索引缺失或顺序异常。")
        indices = np.arange(count)
        segment_index = np.searchsorted(starts, indices, side="right") - 1
        if np.any(segment_index < 0) or np.any(indices >= starts[segment_index] + counts[segment_index]):
            raise ValueError("ATL03 光子与分段索引不匹配。")
        distance = segment_distance[segment_index] + along
        finite = np.isfinite(distance) & np.isfinite(h)
        invalid_count = int(count - np.count_nonzero(finite))
        if not np.any(finite):
            raise ValueError("所选范围没有可绘制的有效光子坐标。")
        return PhotonProfile(Path(path), beam, distance[finite], h[finite], source_count, count, invalid_count)


def read_gedi_l1b(path: str, beam: str, shot_index: int) -> GediWaveform:
    """按一基索引读取 L1B 校正后接收波形和采样相对时间。"""
    with h5py.File(path, "r") as file:
        if beam not in file or not beam.startswith("BEAM"):
            raise ValueError(f"找不到 GEDI 波形束：{beam}")
        group = file[beam]
        shot_count = len(group["shot_number"])
        if shot_index < 0 or shot_index >= shot_count:
            raise ValueError("足印序号超出当前束的范围。")
        start = int(group["rx_sample_start_index"][shot_index]) - 1
        count = int(group["rx_sample_count"][shot_index])
        if start < 0 or count < 1 or start + count > len(group["rxwaveform"]):
            raise ValueError("GEDI 接收波形索引无效。")
        amplitude = np.asarray(group["rxwaveform"][start:start + count], dtype=np.float64)
        geolocation = group["geolocation"]
        first = float(geolocation["bounce_time_offset_bin0"][shot_index])
        last = float(geolocation["bounce_time_offset_lastbin"][shot_index])
        if not np.all(np.isfinite(amplitude)) or not np.isfinite([first, last]).all():
            raise ValueError("波形包含非有限数值，未进行自动修补。")
        if last < first:
            raise ValueError("接收窗末采样时间早于首采样时间。")
        # 两端时间来自产品字段；不假定固定采样间隔。
        time_ns = np.linspace(0.0, (last - first) * 1e9, count)
        return GediWaveform(
            Path(path), beam, shot_index, int(group["shot_number"][shot_index]),
            time_ns, amplitude, shot_count,
        )
