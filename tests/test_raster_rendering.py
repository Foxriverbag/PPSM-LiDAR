"""栅格色带、NoData 与项目参数持久化回归测试。"""

import hashlib
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from data.map_data import RASTER_COLORMAPS, format_legend_value, load_raster
from data.project_store import load_project, new_project, save_project


class RasterRenderingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "chm.tif"
        values = np.arange(100, dtype=np.float32).reshape(10, 10)
        values[0, 0] = -9999
        with rasterio.open(
            self.path, "w", driver="GTiff", width=10, height=10, count=1,
            dtype="float32", crs="EPSG:4326", transform=from_origin(110, 25, 0.001, 0.001),
            nodata=-9999,
        ) as dataset:
            dataset.write(values, 1)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_legend_number_format(self) -> None:
        expected = {
            29.99927: "30",
            0.0000009536743: "0",
            15.23456: "15.23",
            18.56789: "18.57",
            12.50000: "12.5",
        }
        for value, label in expected.items():
            self.assertEqual(format_legend_value(value), label)
        self.assertEqual(format_legend_value(0.0000009536743, 8), "0.00000095")
        self.assertEqual(
            format_legend_value(0.0000009536743, 2, True), "9.54e-7",
        )
        with self.assertRaises(ValueError):
            format_legend_value(1, 9)

    def test_colormaps_ranges_nodata_and_source_unchanged(self) -> None:
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        initial = load_raster(str(self.path))
        self.assertEqual(initial["statistics"]["minimum"], 1)
        self.assertEqual(initial["statistics"]["maximum"], 99)
        self.assertTrue((initial["rgba"][:, :, 3] == 0).any())
        self.assertEqual(initial["rendering"]["stretch"], "automatic")

        previews = []
        for colormap in RASTER_COLORMAPS:
            settings = {
                **initial["rendering"], "colormap": colormap,
                "stretch": "manual", "manual_minimum": 10, "manual_maximum": 90,
            }
            result = load_raster(str(self.path), settings, initial["statistics"])
            self.assertEqual(result["rendering"]["display_minimum"], 10)
            self.assertEqual(result["rendering"]["display_maximum"], 90)
            self.assertEqual(len(result["colorbar_colors"]), 32)
            previews.append(result["rgba"][:, :, :3])
        self.assertFalse(np.array_equal(previews[0], previews[1]))

        normal = load_raster(str(self.path), {
            **initial["rendering"], "colormap": "Viridis", "stretch": "automatic",
            "reversed": False,
        }, initial["statistics"])
        reversed_ = load_raster(str(self.path), {
            **initial["rendering"], "colormap": "Viridis", "stretch": "automatic",
            "reversed": True,
        }, initial["statistics"])
        self.assertNotEqual(normal["colorbar_colors"][0], reversed_["colorbar_colors"][0])
        self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_rendering_settings_round_trip_in_project(self) -> None:
        result = load_raster(str(self.path), {
            "colormap": "Terrain", "reversed": True, "stretch": "manual",
            "percentile_low": 2.0, "percentile_high": 98.0,
            "manual_minimum": 3.0, "manual_maximum": 35.0,
            "colorbar_visible": True, "colorbar_title": "CHM", "colorbar_unit": "m",
        })
        result["rendering"].update({
            "legend_decimal_places": 4,
            "legend_scientific_notation": True,
        })
        project = new_project("test")
        self.assertEqual(
            project["basemap"], {"type": "tianditu", "tianditu_labels": True},
        )
        project["basemap"] = {"type": "tianditu", "tianditu_labels": False}
        project["layers"].append({
            "kind": "raster", "path": str(self.path), "visible": True,
            "opacity": 80, "color": "#0c74a6", "source_crs": "EPSG:4326",
            "rendering": result["rendering"],
        })
        project_path = Path(self.temporary.name) / "project.json"
        save_project(str(project_path), project)
        restored = load_project(str(project_path))["layers"][0]
        self.assertEqual(restored["rendering"]["colormap"], "Terrain")
        self.assertEqual(restored["rendering"]["manual_minimum"], 3.0)
        self.assertEqual(restored["rendering"]["colorbar_unit"], "m")
        self.assertEqual(restored["rendering"]["legend_decimal_places"], 4)
        self.assertTrue(restored["rendering"]["legend_scientific_notation"])
        self.assertEqual(
            load_project(str(project_path))["basemap"],
            {"type": "tianditu", "tianditu_labels": False},
        )

    def test_constant_and_rgb_rasters_keep_existing_display_support(self) -> None:
        constant = Path(self.temporary.name) / "constant.tif"
        with rasterio.open(
            constant, "w", driver="GTiff", width=3, height=3, count=1,
            dtype="float32", crs="EPSG:3857", transform=from_origin(0, 3, 1, 1),
        ) as dataset:
            dataset.write(np.full((3, 3), 5, dtype=np.float32), 1)
        constant_result = load_raster(str(constant))
        self.assertEqual(constant_result["rendering"]["display_minimum"], 5)
        self.assertEqual(constant_result["rendering"]["display_maximum"], 5)
        self.assertTrue((constant_result["rgba"][:, :, 3] == 255).all())

        rgb = Path(self.temporary.name) / "rgb.tif"
        values = np.empty((3, 3, 3), dtype=np.uint8)
        values[0].fill(20)
        values[1].fill(100)
        values[2].fill(220)
        with rasterio.open(
            rgb, "w", driver="GTiff", width=3, height=3, count=3,
            dtype="uint8", crs="EPSG:3857", transform=from_origin(0, 3, 1, 1),
        ) as dataset:
            dataset.write(values)
        rgb_result = load_raster(str(rgb))
        self.assertEqual(rgb_result["colorbar_colors"], [])
        self.assertFalse(rgb_result["rendering"]["colorbar_visible"])
        self.assertEqual(tuple(rgb_result["rgba"][1, 1, :3]), (20, 100, 220))


if __name__ == "__main__":
    unittest.main()
