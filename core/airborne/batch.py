"""复用单 Tile DTM/CHM，执行少量或多 Tile 批处理与无重叠镶嵌。"""

import csv
import shutil
from pathlib import Path
from uuid import uuid4

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window

from core.airborne.chm import process_chm_tile, write_chm_geotiff
from core.airborne.dtm import process_dtm_tile, write_dtm_geotiff


def _finite_metrics(values: np.ndarray) -> tuple[int, float | None, float | None, float | None]:
    finite = values[np.isfinite(values)]
    if not finite.size:
        return 0, None, None, None
    return (int(finite.size), float(finite.mean()),
            float(np.sqrt(np.mean(finite ** 2))), float(np.percentile(finite, 95)))


def _write_mosaic(tiles: list[tuple[dict, Path]], path: Path,
                  coverage_path: Path | None = None) -> dict:
    """逐核心 Tile 写入统一网格；相邻 Tile 不重叠也不重采样。"""
    xmin = min(tile["tile_xmin"] for tile, _ in tiles)
    ymin = min(tile["tile_ymin"] for tile, _ in tiles)
    xmax = max(tile["tile_xmin"] + tile["tile_size"] for tile, _ in tiles)
    ymax = max(tile["tile_ymin"] + tile["tile_size"] for tile, _ in tiles)
    with rasterio.open(tiles[0][1]) as first:
        resolution = first.res[0]
        crs = first.crs
        nodata = first.nodata
    width = int(round((xmax - xmin) / resolution))
    height = int(round((ymax - ymin) / resolution))
    transform = from_origin(xmin, ymax, resolution, resolution)
    profile = {"driver": "GTiff", "height": height, "width": width, "count": 1,
               "dtype": "float32", "crs": crs, "transform": transform,
               "nodata": nodata, "tiled": True, "compress": "deflate", "predictor": 3,
               "bigtiff": "IF_SAFER"}
    seam_inputs = {}
    valid_pixels = 0
    with rasterio.open(path, "w", **profile) as mosaic:
        for _, window in mosaic.block_windows(1):
            mosaic.write(np.full((int(window.height), int(window.width)), nodata,
                                 dtype=np.float32), 1, window=window)
        for tile, tile_path in tiles:
            with rasterio.open(tile_path) as source:
                size = int(round(tile["tile_size"] / resolution))
                expected = from_origin(tile["tile_xmin"], tile["tile_ymin"] + tile["tile_size"],
                                       resolution, resolution)
                if (source.shape != (size, size) or source.transform != expected or
                        source.crs != crs or source.nodata != nodata or source.dtypes[0] != "float32"):
                    raise ValueError(f"Tile 栅格网格或属性不一致：{tile_path.name}")
                array = source.read(1)
            row = int(round((ymax - tile["tile_ymin"] - tile["tile_size"]) / resolution))
            col = int(round((tile["tile_xmin"] - xmin) / resolution))
            mosaic.write(array, 1, window=Window(col, row, size, size))
            valid_pixels += int(np.count_nonzero(np.isfinite(array) & (array != nodata)))
            seam_inputs[(tile["tile_xmin"], tile["tile_ymin"])] = (tile["file_name"], tile_path)
    if coverage_path is not None:
        with rasterio.open(path) as mosaic, rasterio.open(
                coverage_path, "w", driver="GTiff", height=height, width=width,
                count=1, dtype="uint8", crs=crs, transform=transform, nodata=0,
                tiled=True, compress="deflate") as coverage:
            for _, window in mosaic.block_windows(1):
                values = mosaic.read(1, window=window)
                coverage.write((np.isfinite(values) & (values != nodata)).astype(np.uint8),
                               1, window=window)
    return {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax,
            "resolution": resolution, "width": width, "height": height,
            "valid_pixels": valid_pixels, "nodata_pixels": width * height - valid_pixels,
            "seam_inputs": seam_inputs}


def _write_seam_qc(inputs: dict, tile_size: float, path: Path) -> list[dict]:
    """沿用 Notebook Step 14C 的接缝与两侧内部像元绝对差统计。"""
    rows = []
    for (x, y), (name, tile_path) in sorted(inputs.items()):
        for neighbor_key, orientation in (((x + tile_size, y), "E-W"),
                                          ((x, y + tile_size), "N-S")):
            if neighbor_key not in inputs:
                continue
            other_name, other_path = inputs[neighbor_key]
            with rasterio.open(tile_path) as left, rasterio.open(other_path) as right:
                size = left.width
                if orientation == "E-W":
                    a = left.read(1, window=Window(size - 2, 0, 2, size)).astype(float)
                    b = right.read(1, window=Window(0, 0, 2, size)).astype(float)
                    seam_x, seam_y = x + tile_size, y + tile_size / 2
                else:
                    a = left.read(1, window=Window(0, 0, size, 2)).astype(float)
                    b = right.read(1, window=Window(0, size - 2, size, 2)).astype(float)
                    seam_x, seam_y = x + tile_size / 2, y + tile_size
                a[~np.isfinite(a) | (a == left.nodata)] = np.nan
                b[~np.isfinite(b) | (b == right.nodata)] = np.nan
            if orientation == "E-W":
                seam = np.abs(a[:, 1] - b[:, 0])
                internal = np.concatenate((np.abs(a[:, 0] - a[:, 1]),
                                           np.abs(b[:, 0] - b[:, 1])))
            else:
                seam = np.abs(a[0, :] - b[1, :])
                internal = np.concatenate((np.abs(a[0, :] - a[1, :]),
                                           np.abs(b[0, :] - b[1, :])))
            seam_n, seam_mae, seam_rmse, seam_p95 = _finite_metrics(seam)
            inner_n, inner_mae, _, _ = _finite_metrics(internal)
            rows.append({"tile_a": name, "tile_b": other_name,
                         "orientation": orientation, "seam_x": seam_x, "seam_y": seam_y,
                         "valid_pairs": seam_n, "seam_mae_m": seam_mae,
                         "seam_rmse_m": seam_rmse, "seam_abs_p95_m": seam_p95,
                         "internal_pairs": inner_n, "internal_mae_m": inner_mae,
                         "excess_mae_m": (seam_mae - inner_mae if seam_mae is not None
                                          and inner_mae is not None else None)})
    fields = ["tile_a", "tile_b", "orientation", "seam_x", "seam_y", "valid_pairs",
              "seam_mae_m", "seam_rmse_m", "seam_abs_p95_m", "internal_pairs",
              "internal_mae_m", "excess_mae_m"]
    with path.open("x", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def run_tile_batch(mode: str, inventory: list[dict], center_paths: list[str],
                   output_dir: str, reference_path: str, resolution: float,
                   buffer_m: float = 50.0, ground_class: int = 2,
                   percentile: float = 98.0, canopy_classes: tuple[int, ...] = (1, 4),
                   minimum_height: float = 0.0, minimum_points: int = 1,
                   cancelled=None, progress=None) -> dict | None:
    """逐 Tile 复用 Step 3/5 算法，记录失败并拼接成功的核心 Tile。"""
    if mode not in {"dtm", "chm"}:
        raise ValueError("批处理类型仅支持 DTM 或 CHM。")
    output = Path(output_dir).resolve()
    if not output.is_dir() or any(output.iterdir()):
        raise ValueError("请选择已存在且为空的批处理输出目录。")
    if output in {Path(row["path"]).parent for row in inventory}:
        raise ValueError("批处理输出目录不能是原始 LAS 目录。")
    lookup = {row["path"]: row for row in inventory}
    centers = [lookup[str(Path(path).resolve())] for path in center_paths]
    if not centers or len({row["path"] for row in centers}) != len(centers):
        raise ValueError("请选择不重复的中心 Tile。")
    if len(centers) > 1 and round(centers[0]["tile_size"] / resolution) < 2:
        raise ValueError("相邻 Tile 接缝检查要求每个 Tile 至少有 2 个像元。")
    with rasterio.open(reference_path) as reference:
        if reference.crs is None:
            raise ValueError("参考栅格没有水平 CRS。")
        crs = reference.crs.to_wkt()
    stage = output / f".batch_{uuid4().hex}"
    stage.mkdir()
    finished = False
    try:
        tile_dir = stage / "tiles"
        tile_dir.mkdir()
        records = []
        rasters = []
        for index, tile in enumerate(centers):
            if cancelled is not None and cancelled():
                return None
            name = tile["file_name"]
            path = tile_dir / f"{Path(name).stem}_{mode.upper()}.tif"
            try:
                if not tile["inside_named_tile"]:
                    raise ValueError("LAS 范围超出文件名指定 Tile。")
                if mode == "dtm":
                    result = process_dtm_tile(tile, inventory, resolution, buffer_m, ground_class)
                    write_dtm_geotiff(str(path), result, crs)
                else:
                    result = process_chm_tile(tile["path"], reference_path, resolution,
                                              percentile, canopy_classes, minimum_height,
                                              minimum_points, cancelled=cancelled)
                    if result is None:
                        return None
                    write_chm_geotiff(str(path), result)
                rasters.append((tile, path))
                records.append({"file_name": name, "status": "success", "error": "",
                                "support_files": ",".join(result.get("support_files", [])),
                                "valid_pixels": result["valid_pixels"]})
            except Exception as error:
                records.append({"file_name": name, "status": "failed", "error": str(error),
                                "support_files": "", "valid_pixels": ""})
            if progress is not None:
                progress(int(20 + 70 * (index + 1) / len(centers)))
        with (stage / "tile_progress.csv").open("x", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
        if not rasters:
            raise ValueError("全部 Tile 均失败；未生成镶嵌成果。")
        if cancelled is not None and cancelled():
            return None
        mosaic_path = stage / f"mosaic_{mode.upper()}.tif"
        coverage_path = stage / "valid_coverage.tif" if mode == "chm" else None
        mosaic = _write_mosaic(rasters, mosaic_path, coverage_path)
        seams = _write_seam_qc(mosaic["seam_inputs"], centers[0]["tile_size"], stage / "seam_qc.csv")
        if cancelled is not None and cancelled():
            return None
        if progress is not None:
            progress(95)
        final = output / "results"
        if final.exists():
            raise FileExistsError(f"成果目录已存在：{final}")
        stage.rename(final)
        finished = True
        return {"mode": mode, "output_path": str(final / mosaic_path.name),
                "result_dir": str(final), "progress_csv": str(final / "tile_progress.csv"),
                "seam_csv": str(final / "seam_qc.csv"),
                "coverage_path": str(final / coverage_path.name) if coverage_path else None,
                "requested_tiles": len(centers), "completed_tiles": len(rasters),
                "failed_tiles": len(centers) - len(rasters), "tile_records": records,
                "seam_count": len(seams), "seams": seams,
                **{key: value for key, value in mosaic.items() if key != "seam_inputs"}}
    finally:
        if not finished and stage.exists():
            # 仅清理本次在用户指定空目录中创建的暂存目录。
            if stage.resolve().parent != output or not stage.name.startswith(".batch_"):
                raise RuntimeError("批处理暂存目录位置异常，停止清理。")
            shutil.rmtree(stage)
