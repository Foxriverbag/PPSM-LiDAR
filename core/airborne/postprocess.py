"""复用原科研代码的 CHM 高度过滤与二值森林掩膜。"""

from pathlib import Path
from uuid import uuid4

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject


def process_chm_product(source_path: str, output_path: str,
                        height_bounds: tuple[float, float] | None = None,
                        forest_mask_path: str | None = None) -> dict:
    """仅保留满足条件的原始 CHM 像元；两种条件可分别或组合使用。"""
    if height_bounds is None and forest_mask_path is None:
        raise ValueError("至少选择一种后处理条件。")
    if height_bounds is not None and height_bounds[0] > height_bounds[1]:
        raise ValueError("高度下限不得大于上限。")
    source, output = Path(source_path).resolve(), Path(output_path).resolve()
    if not source.is_file() or source == output or output.exists():
        raise FileExistsError("原始 CHM 不存在或成果路径已存在。")
    if not output.parent.is_dir() or output.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("请选择已有目录下新的 GeoTIFF 成果路径。")
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}{output.suffix}")
    try:
        with rasterio.open(source) as raw:
            if raw.count != 1 or raw.crs is None or raw.nodata is None:
                raise ValueError("原始 CHM 须为带 CRS 和 NoData 的单波段栅格。")
            data = raw.read(1)
            valid = np.isfinite(data) & (data != raw.nodata)
            selected = valid.copy()
            if height_bounds is not None:
                selected &= (data >= height_bounds[0]) & (data <= height_bounds[1])
            if forest_mask_path is not None:
                with rasterio.open(forest_mask_path) as mask:
                    if mask.count != 1 or mask.crs is None:
                        raise ValueError("森林掩膜须为带 CRS 的单波段栅格。")
                    aligned = np.zeros(data.shape, dtype=np.uint8)
                    # GDAL Warp 在同 CRS 的降采样中选源概览层；保留其最近邻取样路径。
                    ratio = (min(abs(raw.res[0] / mask.res[0]), abs(raw.res[1] / mask.res[1]))
                             if raw.crs == mask.crs else 1)
                    overviews = [factor for factor in mask.overviews(1) if factor <= ratio]
                    factor = max(overviews, default=1)
                    if factor > 1:
                        shape = (int(np.ceil(mask.height / factor)), int(np.ceil(mask.width / factor)))
                        source = mask.read(1, out_shape=shape, resampling=Resampling.nearest)
                        source_transform = mask.transform * rasterio.Affine.scale(
                            mask.width / shape[1], mask.height / shape[0])
                        reproject(source=source, destination=aligned,
                                  src_transform=source_transform, src_crs=mask.crs,
                                  dst_transform=raw.transform, dst_crs=raw.crs,
                                  dst_nodata=255, resampling=Resampling.nearest)
                    else:
                        reproject(source=rasterio.band(mask, 1), destination=aligned,
                                  dst_transform=raw.transform, dst_crs=raw.crs,
                                  dst_nodata=255, resampling=Resampling.nearest)
                    selected &= aligned == 1
            profile = raw.profile.copy()
            profile.update(driver="GTiff", count=1, dtype="float32", nodata=-9999.0)
            with rasterio.open(temporary, "w", **profile) as target:
                target.write(np.where(selected, data, -9999.0).astype(np.float32), 1)
            if output.exists():
                raise FileExistsError(f"成果路径已存在：{output}")
            temporary.rename(output)
            return {"source_path": str(source), "output_path": str(output),
                    "forest_mask_path": str(Path(forest_mask_path).resolve()) if forest_mask_path else None,
                    "height_bounds": list(height_bounds) if height_bounds else None,
                    "input_valid_pixels": int(valid.sum()),
                    "output_valid_pixels": int(selected.sum()),
                    "removed_pixels": int((valid & ~selected).sum()),
                    "width": raw.width, "height": raw.height,
                    "crs": raw.crs.to_string()}
    finally:
        temporary.unlink(missing_ok=True)
