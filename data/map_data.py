"""只读加载二维地图数据，并生成供显示使用的副本。"""

from pathlib import Path
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine, array_bounds
from rasterio.warp import calculate_default_transform, reproject


MAX_PREVIEW_SIDE = 1600
MAX_PERCENTILE_SAMPLES = 1_000_000
RASTER_COLORMAPS = ("Gray", "Viridis", "Terrain", "YlGn", "Jet", "Plasma")


def format_legend_value(value: float, decimal_places: int = 2,
                        scientific_notation: bool = False) -> str:
    """统一格式化 Colorbar 数值，不改变参与渲染的原始数值。"""
    if not 0 <= decimal_places <= 8:
        raise ValueError("图例小数位数须在 0～8 之间。")
    number = Decimal(str(float(value)))
    if not number.is_finite():
        return str(value)
    if number == 0:
        return "0"
    try:
        if scientific_notation:
            exponent = number.adjusted()
            quantum = Decimal(1).scaleb(exponent - decimal_places)
            rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)
            exponent = rounded.adjusted()
            mantissa = rounded.scaleb(-exponent)
            text = format(mantissa, "f").rstrip("0").rstrip(".")
            return f"{text}e{exponent:+d}"
        quantum = Decimal(1).scaleb(-decimal_places)
        rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)
        text = format(rounded, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return "0" if text in {"", "-0"} else text
    except InvalidOperation:
        return str(value)


def load_vector(path: str) -> dict:
    """读取矢量数据，转换显示副本到经纬度；不写回源文件。"""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"找不到矢量文件：{source}")
    frame = gpd.read_file(source)
    if frame.empty:
        raise ValueError("矢量文件没有要素。")
    if frame.crs is None:
        raise ValueError("矢量文件缺少坐标系，无法正确放置在地图上。")

    return {
        "kind": "vector",
        "name": source.name,
        "source_crs": str(frame.crs),
        "feature_count": len(frame),
        "geojson": frame.to_crs("EPSG:4326").to_json(drop_id=True),
    }


def _stretch(values: np.ndarray, valid: np.ndarray, preserve_uint8: bool) -> np.ndarray:
    if preserve_uint8:
        scaled = values
    else:
        low, high = np.percentile(values[valid], [2, 98])
        if high <= low:
            scaled = np.full(values.shape, 128, dtype=np.float32)
        else:
            scaled = (values - low) * (255.0 / (high - low))
    return np.nan_to_num(np.clip(scaled, 0, 255), nan=0).astype(np.uint8)


def _valid_values(values) -> np.ndarray:
    data = values.compressed() if np.ma.isMaskedArray(values) else np.asarray(values).ravel()
    return np.asarray(data[np.isfinite(data)], dtype=np.float64)


def _sample_band(dataset) -> np.ndarray:
    """从原始第一波段取得有限数量的最近邻样本，供百分位显示拉伸使用。"""
    scale = min(1.0, (MAX_PERCENTILE_SAMPLES / (dataset.width * dataset.height)) ** 0.5)
    width = max(1, round(dataset.width * scale))
    height = max(1, round(dataset.height * scale))
    return _valid_values(dataset.read(
        1, masked=True, out_shape=(height, width), resampling=Resampling.nearest,
    ))


def _raster_statistics(dataset) -> tuple[dict, np.ndarray]:
    minimum, maximum = np.inf, -np.inf
    for _, window in dataset.block_windows(1):
        values = _valid_values(dataset.read(1, window=window, masked=True))
        if values.size:
            minimum = min(minimum, float(values.min()))
            maximum = max(maximum, float(values.max()))
    if not np.isfinite(minimum) or not np.isfinite(maximum):
        raise ValueError("栅格第一波段没有可显示的有效像元。")
    sample = _sample_band(dataset)
    if not sample.size:
        raise ValueError("栅格第一波段没有可用于拉伸的有效像元。")
    p2, p98 = np.percentile(sample, [2, 98])
    return {
        "minimum": minimum, "maximum": maximum,
        "p2": float(p2), "p98": float(p98),
        "percentile_sample_count": int(sample.size),
    }, sample


def _rendering_defaults(source: Path) -> dict:
    return {
        "colormap": "Gray", "reversed": False,
        "stretch": "automatic", "percentile_low": 2.0, "percentile_high": 98.0,
        "manual_minimum": None, "manual_maximum": None,
        "colorbar_visible": True, "colorbar_title": source.stem, "colorbar_unit": "",
        "legend_decimal_places": 2, "legend_scientific_notation": False,
    }


def _render_limits(rendering: dict, statistics: dict, sample: np.ndarray) -> tuple[float, float]:
    method = rendering["stretch"]
    if method == "automatic":
        low, high = statistics["minimum"], statistics["maximum"]
    elif method == "manual":
        low, high = rendering["manual_minimum"], rendering["manual_maximum"]
    else:
        low, high = np.percentile(
            sample, [rendering["percentile_low"], rendering["percentile_high"]]
        )
    low, high = float(low), float(high)
    if not np.isfinite(low) or not np.isfinite(high) or high < low:
        raise ValueError("栅格渲染范围须为有限数值，且最大值不得小于最小值。")
    if method == "manual" and high == low:
        raise ValueError("手动渲染最大值必须大于最小值。")
    return low, high


def _colormap_colors(name: str, reversed_: bool, count: int = 32) -> list[str]:
    from matplotlib import colormaps

    cmap = colormaps[name.lower() if name != "YlGn" else "YlGn"]
    if reversed_:
        cmap = cmap.reversed()
    rgb = cmap(np.linspace(0, 1, count), bytes=True)[:, :3]
    return [f"#{red:02x}{green:02x}{blue:02x}" for red, green, blue in rgb]


def load_raster(path: str, rendering: dict | None = None,
                statistics: dict | None = None) -> dict:
    """按需重投影并抽样生成有限尺寸的 RGBA 预览。"""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"找不到栅格文件：{source}")

    with rasterio.open(source) as dataset:
        if dataset.crs is None:
            raise ValueError("栅格文件缺少坐标系，无法正确放置在地图上。")
        if dataset.count == 0:
            raise ValueError("栅格文件没有可显示的波段。")

        transform, width, height = calculate_default_transform(
            dataset.crs,
            "EPSG:3857",
            dataset.width,
            dataset.height,
            *dataset.bounds,
        )
        if width <= 0 or height <= 0:
            raise ValueError("栅格坐标范围无效。")
        scale = min(1.0, MAX_PREVIEW_SIDE / max(width, height))
        preview_width = max(1, round(width * scale))
        preview_height = max(1, round(height * scale))
        preview_transform = transform @ Affine.scale(
            width / preview_width, height / preview_height
        )

        band_numbers = (1, 2, 3) if dataset.count >= 3 else (1,)
        single_band = dataset.count == 1
        settings = {**_rendering_defaults(source), **(rendering or {})}
        if single_band:
            if settings["colormap"] not in RASTER_COLORMAPS:
                raise ValueError(f"不支持的栅格色带：{settings['colormap']}")
            if settings["stretch"] not in {"automatic", "percentile", "manual"}:
                raise ValueError("不支持的栅格拉伸方式。")
            if not 0 <= settings["percentile_low"] < settings["percentile_high"] <= 100:
                raise ValueError("百分位范围须满足 0 ≤ 下限 < 上限 ≤ 100。")
            raster_statistics, sample = (
                (statistics, _sample_band(dataset))
                if statistics is not None else _raster_statistics(dataset)
            )
        else:
            raster_statistics, sample = {}, np.empty(0, dtype=np.float64)
        bands = []
        for band_number in band_numbers:
            destination = np.full(
                (preview_height, preview_width), np.nan, dtype=np.float32
            )
            reproject(
                source=rasterio.band(dataset, band_number),
                destination=destination,
                src_transform=dataset.transform,
                src_crs=dataset.crs,
                src_nodata=dataset.nodata,
                dst_transform=preview_transform,
                dst_crs="EPSG:3857",
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
            bands.append(destination)

        valid = np.logical_and.reduce([np.isfinite(band) for band in bands])
        if not valid.any():
            raise ValueError("栅格没有可显示的有效像元。")
        rgba = np.zeros((preview_height, preview_width, 4), dtype=np.uint8)
        if single_band:
            low, high = _render_limits(settings, raster_statistics, sample)
            from matplotlib import colormaps

            cmap = colormaps[settings["colormap"].lower()
                              if settings["colormap"] != "YlGn" else "YlGn"]
            if settings["reversed"]:
                cmap = cmap.reversed()
            normalized = (np.full(bands[0].shape, 0.5, dtype=np.float32)
                          if high == low
                          else np.clip((bands[0] - low) / (high - low), 0, 1))
            rgba[:, :, :3] = cmap(np.nan_to_num(normalized), bytes=True)[:, :, :3]
            settings["display_minimum"] = low
            settings["display_maximum"] = high
        else:
            for index, band in enumerate(bands):
                channel = _stretch(band, valid, dataset.dtypes[index] == "uint8")
                if len(bands) == 1:
                    rgba[:, :, :3] = channel[:, :, None]
                else:
                    rgba[:, :, index] = channel
            settings.update({"colorbar_visible": False, "display_minimum": None,
                             "display_maximum": None})
        rgba[:, :, 3] = valid.astype(np.uint8) * 255

        return {
            "kind": "raster",
            "name": source.name,
            "source_crs": str(dataset.crs),
            "source_size": (dataset.width, dataset.height),
            "preview_size": (preview_width, preview_height),
            "preview_bands": band_numbers,
            "band_count": dataset.count,
            "dtype": dataset.dtypes[0],
            "extent": array_bounds(preview_height, preview_width, preview_transform),
            "rgba": rgba,
            "rendering": settings,
            "statistics": raster_statistics,
            "colorbar_colors": (_colormap_colors(settings["colormap"], settings["reversed"])
                                if single_band else []),
        }
