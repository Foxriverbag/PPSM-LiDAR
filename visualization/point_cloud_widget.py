"""PyVistaQt 三维点云预览，渲染坐标与原始测绘坐标分离。"""

import numpy as np
import pyvista as pv
from pyproj import CRS
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from data.point_cloud import PointCloudPreview


class PointCloudWidget(QWidget):
    import_requested = Signal()
    crs_requested = Signal()
    point_picked = Signal(str)
    cleared = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("point_cloud_view")
        self.origin: np.ndarray | None = None
        self.scene_crs: str | None = None
        self.scene_crs_label: str | None = None
        self.clouds: list[PointCloudPreview] = []
        self.actors = []
        self.last_restoration_error = 0.0

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        import_button = QPushButton("导入 LAS/LAZ…")
        import_button.clicked.connect(self.import_requested)
        controls.addWidget(import_button)
        crs_button = QPushButton("源坐标系…")
        crs_button.clicked.connect(self.crs_requested)
        controls.addWidget(crs_button)
        controls.addWidget(QLabel("最多显示"))
        self.point_limit = QComboBox()
        for label, value in (("20 万点", 200_000), ("50 万点", 500_000), ("100 万点", 1_000_000)):
            self.point_limit.addItem(label, value)
        self.point_limit.setCurrentIndex(1)
        controls.addWidget(self.point_limit)
        controls.addWidget(QLabel("点大小"))
        self.point_size = QSlider(Qt.Horizontal)
        self.point_size.setRange(1, 8)
        self.point_size.setValue(2)
        self.point_size.setFixedWidth(100)
        self.point_size.valueChanged.connect(self._set_point_size)
        controls.addWidget(self.point_size)
        reset_button = QPushButton("定位全部")
        reset_button.clicked.connect(self.reset_camera)
        controls.addWidget(reset_button)
        clear_button = QPushButton("清空视图")
        clear_button.clicked.connect(self.clear_scene)
        controls.addWidget(clear_button)
        controls.addStretch()
        layout.addLayout(controls)

        self.plotter = QtInteractor(self)
        self.plotter.set_background("#f7f9fb")
        self.plotter.add_axes()
        self.plotter.enable_point_picking(
            callback=self._on_pick,
            picker="point",
            use_picker=True,
            show_point=False,
            show_message=False,
        )
        layout.addWidget(self.plotter, stretch=1)
        self.info_label = QLabel("尚未加载点云。右键点击显示点可查看原始坐标。")
        layout.addWidget(self.info_label)

    def current_limit(self) -> int:
        return int(self.point_limit.currentData())

    def add_cloud(self, preview: PointCloudPreview) -> float:
        """加入显示样本；返回局部坐标恢复的最大绝对误差。"""
        if self.clouds:
            if self.scene_crs is None or preview.effective_crs is None:
                raise ValueError("点云坐标系缺失，无法安全叠加。请先指定坐标系。")
            if not CRS.from_user_input(self.scene_crs).equals(
                CRS.from_user_input(preview.effective_crs)
            ):
                raise ValueError("点云坐标系与当前视图不同，暂不自动重投影。")
        if self.origin is None:
            self.origin = (
                preview.source_xyz.min(axis=0) + preview.source_xyz.max(axis=0)
            ) / 2.0
            self.scene_crs = preview.effective_crs
            self.scene_crs_label = preview.crs_label or preview.source_crs

        # 所有点云使用同一局部参考点；科学数据保留在 source_xyz 中。
        local_xyz = preview.source_xyz - self.origin
        restoration_error = float(
            np.max(np.abs(local_xyz + self.origin - preview.source_xyz))
        )
        mesh = pv.PolyData(local_xyz)
        mesh.point_data["Elevation"] = preview.source_xyz[:, 2]
        actor = self.plotter.add_mesh(
            mesh,
            scalars="Elevation",
            cmap="terrain",
            style="points",
            point_size=self.point_size.value(),
            render_points_as_spheres=False,
            show_scalar_bar=True,
            scalar_bar_args={"title": "高程", "vertical": True},
            name=f"cloud_{len(self.clouds)}",
        )
        self.clouds.append(preview)
        self.actors.append(actor)
        self.plotter.reset_camera()
        self.last_restoration_error = restoration_error
        self._show_cloud_info(preview)
        return restoration_error

    def _show_cloud_info(self, preview: PointCloudPreview) -> None:
        if preview.source_crs:
            crs_text = f"文件头：{preview.source_crs}"
        elif preview.crs_override:
            crs_text = f"外部指定：{preview.crs_label or preview.crs_override}"
        else:
            crs_text = "文件头缺失（仅可单独查看）"
        vertical = f"｜高程基准：{preview.vertical_reference}" if preview.vertical_reference else ""
        self.info_label.setText(
            f"{preview.path.name}｜原始 {preview.source_count:,} 点，"
            f"显示 {preview.display_count:,} 点｜源坐标系：{crs_text}{vertical}｜"
            f"局部坐标恢复误差 ≤ {self.last_restoration_error:.6g}"
        )

    def set_current_crs(self, definition: str, label: str, vertical: str) -> None:
        if len(self.clouds) != 1 or self.clouds[0].source_crs is not None:
            raise ValueError("仅可为当前单独显示且文件头缺失坐标系的点云指定坐标系。")
        parsed = CRS.from_user_input(definition).to_string()
        preview = self.clouds[0]
        preview.crs_override = parsed
        preview.crs_label = label or parsed
        preview.vertical_reference = vertical or None
        self.scene_crs = parsed
        self.scene_crs_label = preview.crs_label
        self._show_cloud_info(preview)

    def local_to_source(self, local_xyz: np.ndarray) -> np.ndarray:
        if self.origin is None:
            raise ValueError("当前没有点云局部参考坐标。")
        return np.asarray(local_xyz, dtype=np.float64) + self.origin

    def _on_pick(self, local_point, _picker) -> None:
        if self.origin is None or local_point is None:
            return
        source_point = self.local_to_source(local_point)
        self.point_picked.emit(
            "原始坐标：" + ", ".join(f"{value:.3f}" for value in source_point)
        )

    def _set_point_size(self, value: int) -> None:
        for actor in self.actors:
            actor.GetProperty().SetPointSize(value)
        self.plotter.render()

    def reset_camera(self) -> None:
        if self.clouds:
            self.plotter.reset_camera()

    def clear_scene(self) -> None:
        self.plotter.clear()
        self.plotter.add_axes()
        self.origin = None
        self.scene_crs = None
        self.scene_crs_label = None
        self.clouds.clear()
        self.actors.clear()
        self.info_label.setText("尚未加载点云。右键点击显示点可查看原始坐标。")
        self.cleared.emit()

    def remove_cloud(self, index: int) -> None:
        """移除单个显示图层，保留其他点云的局部坐标参考。"""
        actor = self.actors.pop(index)
        self.plotter.remove_actor(actor)
        self.clouds.pop(index)
        if not self.clouds:
            self.clear_scene()
        else:
            self._show_cloud_info(self.clouds[-1])

    def set_cloud_visible(self, index: int, visible: bool) -> None:
        self.actors[index].SetVisibility(visible)
        self.plotter.render()
