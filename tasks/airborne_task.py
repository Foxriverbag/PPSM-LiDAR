"""在 Qt 线程池中执行机载工具，算法保持 GUI 独立。"""

import logging
from pathlib import Path
from threading import Event

import rasterio
from PySide6.QtCore import QObject, QRunnable, Signal

from core.airborne.dtm import process_dtm_tile, write_dtm_geotiff
from core.airborne.dsm import process_dsm_tile, write_dsm_geotiff
from core.airborne.chm import process_chm_tile, write_chm_geotiff
from core.airborne.batch import run_tile_batch
from core.airborne.ground_correction import (
    correct_ground_tile, inspect_ground_tile, write_ground_correction,
)
from core.airborne.normalization import normalize_point_cloud
from core.airborne.postprocess import process_chm_product
from core.airborne.point_data import extract_ground_points, extract_points, inspect_attributes
from core.airborne.point_tools import crop_point_cloud, merge_point_clouds
from core.airborne.raster_qc import inspect_chm_raster
from core.airborne.tiles import build_tile_inventory, find_support_tiles, select_tile_sources


class AirborneSignals(QObject):
    progress = Signal(int)
    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()


class AirborneTask(QRunnable):
    def __init__(self, mode: str, parameters: dict) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.mode = mode
        self.parameters = parameters
        self.signals = AirborneSignals()
        self._cancel = Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            result = self._execute()
        except Exception as error:
            logging.getLogger("ppsm_lidar").exception("机载工具运行失败：%s", self.mode)
            self.signals.failed.emit(str(error))
        else:
            if self._cancel.is_set() and not result.get("output"):
                self.signals.cancelled.emit()
            else:
                if self._cancel.is_set():
                    result["cancel_after_output"] = True
                self.signals.progress.emit(100)
                self.signals.completed.emit(result)

    def _execute(self) -> dict:
        p = self.parameters
        self.signals.progress.emit(5)
        if self._cancel.is_set():
            return {}
        if self.mode == "attributes":
            result = inspect_attributes(p["source"])
            return {"kind": self.mode, "summary": result}
        if self.mode == "filter":
            result = extract_points(
                p["source"], p["output"], p["classifications"],
                p["attribute_ranges"], p["exclude_withheld"])
            return {"kind": self.mode, "summary": result, "output": result["output_path"]}
        if self.mode == "merge":
            result = merge_point_clouds(
                p["paths"], p["output"], cancelled=self._cancel.is_set,
                progress=self.signals.progress.emit)
            if result is None:
                return {}
            return {"kind": self.mode, "summary": result, "output": result["output_path"]}
        if self.mode == "crop":
            result = crop_point_cloud(
                p["source"], p["output"], tuple(p["xy_bounds"]),
                set(p["classifications"]) if p["classifications"] is not None else None,
                p["attribute_ranges"], p["exclude_withheld"],
                cancelled=self._cancel.is_set, progress=self.signals.progress.emit)
            if result is None:
                return {}
            return {"kind": self.mode, "summary": result, "output": result["output_path"]}
        if self.mode == "ground":
            result = extract_ground_points(p["source"], p["output"], p["ground_class"])
            return {"kind": self.mode, "summary": result, "output": result["output_path"]}
        if self.mode == "normalize":
            result = normalize_point_cloud(
                p["source"], p["reference"], p["output"],
                cancelled=self._cancel.is_set, progress=self.signals.progress.emit)
            if result is None:
                return {}
            return {"kind": self.mode, "summary": result, "output": result["output_path"]}
        if self.mode == "chm":
            result = process_chm_tile(
                p["source"], p["reference"], p["resolution"], p["percentile"],
                tuple(p["canopy_classes"]), p["minimum_height"], p["minimum_points"],
                cancelled=self._cancel.is_set, progress=self.signals.progress.emit)
            if result is None or self._cancel.is_set():
                return {}
            output = write_chm_geotiff(p["output"], result)
            return {"kind": self.mode, "summary": {
                key: value for key, value in result.items() if key != "chm"
            }, "output": output}
        if self.mode == "dsm":
            with rasterio.open(p["reference"]) as reference:
                if reference.crs is None:
                    raise ValueError("参考 GeoTIFF 没有水平 CRS。")
                crs = reference.crs.to_wkt()
            result = process_dsm_tile(
                p["source"], p["resolution"],
                tuple(p["classifications"]) if p["classifications"] is not None else None,
                cancelled=self._cancel.is_set, progress=self.signals.progress.emit)
            if result is None or self._cancel.is_set():
                return {}
            output = write_dsm_geotiff(p["output"], result, crs)
            return {"kind": self.mode, "summary": {
                key: value for key, value in result.items() if key != "dsm"
            }, "output": output, "reference_crs_path": p["reference"]}
        if self.mode in {"height_filter", "forest_mask"}:
            result = process_chm_product(
                p["source"], p["output"],
                height_bounds=tuple(p["height_bounds"]) if self.mode == "height_filter" else None,
                forest_mask_path=p["reference"] if self.mode == "forest_mask" else None)
            return {"kind": self.mode, "summary": result, "output": result["output_path"]}
        if self.mode == "raster_qc":
            result = inspect_chm_raster(
                p["source"], p["extreme_height"], p["spike_excess"], p["minimum_neighbors"])
            return {"kind": self.mode, "summary": result}
        center_dir = Path(p["center"]).parent
        groups = {}
        for path in p["paths"]:
            region = p["region"] if Path(path).parent == center_dir else Path(path).parent.name
            groups.setdefault(region, []).append(path)
        priority = [p["region"], *p["fallback_regions"]]
        if set(groups) - set(priority):
            raise ValueError("存在未列入邻区优先顺序的目录。")
        inventories = [build_tile_inventory(groups[region], region)
                       for region in priority if region in groups]
        rows = select_tile_sources(inventories, priority)
        if self._cancel.is_set():
            return {}
        self.signals.progress.emit(20)
        if self.mode in {"batch_dtm", "batch_chm"}:
            names = set(p["batch_center_names"])
            center_paths = [row["path"] for row in rows
                            if not names or row["file_name"] in names]
            result = run_tile_batch(
                "dtm" if self.mode == "batch_dtm" else "chm", rows, center_paths,
                p["batch_output"], p["reference"], p["resolution"], p["buffer"],
                p.get("ground_class", 2), p.get("percentile", 98.0),
                tuple(p.get("canopy_classes", (1, 4))),
                p.get("minimum_height", 0.0), p.get("minimum_points", 1),
                cancelled=self._cancel.is_set, progress=self.signals.progress.emit)
            if result is None:
                return {}
            return {"kind": self.mode, "summary": result,
                    "output": result["output_path"]}
        tile = next(row for row in rows if row["path"] == str(Path(p["center"]).resolve()))
        support = find_support_tiles(tile, rows, p["buffer"])
        if self.mode == "tiles":
            return {"kind": self.mode, "summary": {
                "tile_count": len(rows), "center": tile["file_name"],
                "center_point_count": tile["point_count"],
                "inside_named_tile": tile["inside_named_tile"],
                "support_files": [row["file_name"] for row in support],
                "support_sources": [{"region": row["region"], "path": row["path"]} for row in support],
                "tiles": rows,
            }}
        if self.mode == "dtm":
            if not tile["inside_named_tile"]:
                raise ValueError("中心 LAS 范围超出文件名指定 Tile，不能继续计算。")
            with rasterio.open(p["reference"]) as reference:
                if reference.crs is None:
                    raise ValueError("参考 GeoTIFF 没有水平 CRS。")
                crs = reference.crs.to_wkt()
            self.signals.progress.emit(30)
            result = process_dtm_tile(tile, rows, p["resolution"], p["buffer"], p["ground_class"])
            if self._cancel.is_set():
                return {}
            self.signals.progress.emit(90)
            output = write_dtm_geotiff(p["output"], result, crs)
            return {"kind": self.mode, "output": output, "summary": {
                key: value for key, value in result.items() if key != "dtm"
            }, "crs": crs, "reference_crs_path": p["reference"]}
        if self.mode in {"ground_audit", "ground_correct"}:
            if not tile["inside_named_tile"]:
                raise ValueError("中心 LAS 范围超出文件名指定 Tile。")
            inspected = inspect_ground_tile(
                tile, rows, p["buffer"], p["reference_resolution"],
                p["reference_window"], p["ground_threshold"], p["ground_class"])
            if self._cancel.is_set():
                return {}
            if self.mode == "ground_audit":
                return {"kind": self.mode, "summary": inspected["summary"]}
            with rasterio.open(p["reference"]) as reference:
                if reference.crs is None:
                    raise ValueError("参考 GeoTIFF 没有水平 CRS。")
                crs = reference.crs.to_wkt()
            self.signals.progress.emit(50)
            corrected = correct_ground_tile(tile, inspected, p["resolution"], p["buffer"])
            if self._cancel.is_set():
                return {}
            self.signals.progress.emit(90)
            output, audit = write_ground_correction(p["output"], tile, inspected, corrected, crs)
            return {"kind": self.mode, "summary": {**inspected["summary"],
                    **{key: value for key, value in corrected.items() if key != "dtm"},
                    "outlier_csv": audit}, "output": output}
        raise ValueError(f"不支持的机载工具：{self.mode}")
