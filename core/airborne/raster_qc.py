"""只读 CHM 覆盖、极高值与局部尖刺检查。"""

from pathlib import Path

import numpy as np
import rasterio
from scipy.ndimage import convolve, maximum_filter


def inspect_chm_raster(path: str, extreme_height: float = 35.0,
                       spike_excess: float = 5.0,
                       minimum_valid_neighbors: int = 5) -> dict:
    """沿用单 Tile Notebook 的 8 邻域尖刺判定；不改写栅格。"""
    if not 0 <= minimum_valid_neighbors <= 8 or spike_excess < 0:
        raise ValueError("邻域点数或尖刺超高阈值无效。")
    source = Path(path).resolve()
    with rasterio.open(source) as raster:
        if raster.count != 1:
            raise ValueError("仅支持单波段 CHM。")
        data = raster.read(1).astype(np.float64)
        valid = np.isfinite(data)
        if raster.nodata is not None:
            valid &= data != raster.nodata
        kernel = np.ones((3, 3), dtype=float)
        kernel[1, 1] = 0
        footprint = kernel.astype(bool)
        neighbor_max = maximum_filter(np.where(valid, data, -np.inf),
                                      footprint=footprint, mode="constant", cval=-np.inf)
        neighbor_count = convolve(valid.astype(float), kernel, mode="constant", cval=0.0)
        local_excess = data - neighbor_max
        usable = valid & (neighbor_count >= minimum_valid_neighbors)
        extreme = valid & (data > extreme_height)
        spike = usable & (local_excess > spike_excess)
        spike_locations = []
        for row, col in np.argwhere(spike)[:20]:
            x, y = raster.transform * (float(col) + 0.5, float(row) + 0.5)
            spike_locations.append({"x": x, "y": y, "height": float(data[row, col]),
                                    "excess": float(local_excess[row, col])})
        return {"source_path": str(source), "width": raster.width,
                "height": raster.height, "pixel_count": int(data.size),
                "valid_pixels": int(valid.sum()), "no_coverage_pixels": int((~valid).sum()),
                "negative_pixels": int((valid & (data < 0)).sum()),
                "extreme_height": extreme_height, "extreme_pixels": int(extreme.sum()),
                "spike_excess": spike_excess,
                "minimum_valid_neighbors": minimum_valid_neighbors,
                "spike_pixels": int(spike.sum()),
                "spike_locations_first_20": spike_locations,
                "method": "3x3 八邻域最大值和有效邻居数；只标记不修改"}
