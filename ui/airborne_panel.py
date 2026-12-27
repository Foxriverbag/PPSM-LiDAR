"""机载点云处理工具的参数面板。"""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)


class AirbornePanel(QWidget):
    run_requested = Signal(str, object)

    TITLES = {
        "attributes": "点云属性统计",
        "filter": "分类与属性筛选",
        "ground": "已有地面点提取",
        "tiles": "Tile 清单与邻块",
        "dtm": "单 Tile DTM 生成",
        "normalize": "点云归一化",
        "chm": "单 Tile CHM 生成",
        "dsm": "DSM 生成",
        "height_filter": "CHM 高度范围筛选",
        "forest_mask": "CHM 森林掩膜",
        "raster_qc": "CHM 覆盖与尖刺检查",
        "ground_audit": "异常地面点检查",
        "ground_correct": "异常地面点修正 DTM",
        "batch_dtm": "多 Tile DTM 批处理",
        "batch_chm": "多 Tile CHM 批处理",
        "merge": "点云合并",
        "crop": "点云矩形裁剪",
    }

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.mode = "attributes"
        self.paths: list[str] = []
        layout = QVBoxLayout(self)
        self.title = QLabel()
        title_font = self.title.font()
        title_font.setBold(True)
        self.title.setFont(title_font)
        layout.addWidget(self.title)
        form = QFormLayout()
        self.form = form
        self.source = QLineEdit()
        self.source.setReadOnly(True)
        self.source_button = QPushButton("选择 LAS/LAZ…")
        self.source_button.clicked.connect(self._choose_source)
        self.source_row = self._row(self.source, self.source_button)
        form.addRow("输入点云", self.source_row)
        self.files = QLineEdit()
        self.files.setReadOnly(True)
        self.files_button = QPushButton("选择多个…")
        self.files_button.clicked.connect(self._choose_files)
        self.files_row = self._row(self.files, self.files_button)
        form.addRow("Tile 文件", self.files_row)
        self.merge_coordinate_confirmed = QCheckBox("已核对所有输入点云的水平坐标和高程基准一致")
        form.addRow("坐标确认", self.merge_coordinate_confirmed)
        self.center = QComboBox()
        form.addRow("中心 Tile", self.center)
        self.region = QLineEdit()
        self.region.setPlaceholderText("例如 从化；按当前数据填写")
        form.addRow("中心区域名称", self.region)
        self.fallback_regions = QLineEdit()
        self.fallback_regions.setPlaceholderText("跨区域时按优先顺序填目录名，逗号分隔")
        form.addRow("邻区优先顺序", self.fallback_regions)
        self.batch_centers = QLineEdit()
        self.batch_centers.setPlaceholderText("留空处理所有选中 Tile；或填中心文件名，逗号分隔")
        form.addRow("批量中心 Tile", self.batch_centers)
        self.batch_output = QLineEdit()
        self.batch_output.setReadOnly(True)
        self.batch_output_button = QPushButton("选择空目录…")
        self.batch_output_button.clicked.connect(self._choose_batch_output)
        self.batch_output_row = self._row(self.batch_output, self.batch_output_button)
        form.addRow("批量成果目录", self.batch_output_row)
        self.output = QLineEdit()
        self.output_button = QPushButton("选择输出…")
        self.output_button.clicked.connect(self._choose_output)
        self.output_row = self._row(self.output, self.output_button)
        form.addRow("输出文件", self.output_row)
        self.crop_xmin = QLineEdit()
        self.crop_ymin = QLineEdit()
        self.crop_xmax = QLineEdit()
        self.crop_ymax = QLineEdit()
        self.crop_min_row = self._row(self.crop_xmin, self.crop_ymin)
        self.crop_max_row = self._row(self.crop_xmax, self.crop_ymax)
        self.crop_xmin.setPlaceholderText("xmin")
        self.crop_ymin.setPlaceholderText("ymin")
        self.crop_xmax.setPlaceholderText("xmax")
        self.crop_ymax.setPlaceholderText("ymax")
        form.addRow("裁剪左下 X/Y", self.crop_min_row)
        form.addRow("裁剪右上 X/Y", self.crop_max_row)
        self.classes = QLineEdit()
        self.classes.setPlaceholderText("例如 1,2,4；留空表示不按分类筛选")
        form.addRow("分类代码", self.classes)
        self.intensity_min = QLineEdit()
        self.intensity_max = QLineEdit()
        self.intensity_row = self._row(self.intensity_min, self.intensity_max)
        form.addRow("强度最小/最大", self.intensity_row)
        self.return_min = QLineEdit()
        self.return_max = QLineEdit()
        self.return_row = self._row(self.return_min, self.return_max)
        form.addRow("回波序号最小/最大", self.return_row)
        self.exclude_withheld = QCheckBox("排除 withheld 点")
        form.addRow("点标志", self.exclude_withheld)
        self.ground_class = QSpinBox()
        self.ground_class.setRange(0, 255)
        self.ground_class.setValue(2)
        form.addRow("Ground 分类", self.ground_class)
        self.canopy_classes = QLineEdit("1,4")
        form.addRow("冠层分类", self.canopy_classes)
        self.chm_resolution = QDoubleSpinBox()
        self.chm_resolution.setDecimals(2)
        self.chm_resolution.setRange(0.01, 1000)
        self.chm_resolution.setValue(25.0)
        self.chm_resolution.setSuffix(" m")
        form.addRow("CHM 分辨率", self.chm_resolution)
        self.chm_method = QComboBox()
        for label, value in (("P98", 98.0), ("P95", 95.0), ("Max", 100.0)):
            self.chm_method.addItem(label, value)
        form.addRow("像元统计", self.chm_method)
        self.minimum_height = QDoubleSpinBox()
        self.minimum_height.setDecimals(2)
        self.minimum_height.setRange(-10000, 10000)
        self.minimum_height.setValue(0.0)
        self.minimum_height.setSuffix(" m")
        form.addRow("最小点高", self.minimum_height)
        self.minimum_points = QSpinBox()
        self.minimum_points.setRange(1, 1_000_000)
        self.minimum_points.setValue(1)
        form.addRow("每像元最少点", self.minimum_points)
        self.height_min = QDoubleSpinBox()
        self.height_min.setRange(-10000, 10000)
        self.height_min.setValue(3)
        self.height_min.setSuffix(" m")
        form.addRow("高度下限", self.height_min)
        self.height_max = QDoubleSpinBox()
        self.height_max.setRange(-10000, 10000)
        self.height_max.setValue(35)
        self.height_max.setSuffix(" m")
        form.addRow("高度上限", self.height_max)
        self.spike_excess = QDoubleSpinBox()
        self.spike_excess.setRange(0, 10000)
        self.spike_excess.setValue(5)
        self.spike_excess.setSuffix(" m")
        form.addRow("尖刺超高阈值", self.spike_excess)
        self.minimum_neighbors = QSpinBox()
        self.minimum_neighbors.setRange(0, 8)
        self.minimum_neighbors.setValue(5)
        form.addRow("有效邻居下限", self.minimum_neighbors)
        self.reference_resolution = QDoubleSpinBox()
        self.reference_resolution.setRange(0.01, 1000)
        self.reference_resolution.setValue(10)
        self.reference_resolution.setSuffix(" m")
        form.addRow("Ground 参考格", self.reference_resolution)
        self.reference_window = QSpinBox()
        self.reference_window.setRange(1, 99)
        self.reference_window.setValue(3)
        form.addRow("局部窗口格数", self.reference_window)
        self.ground_threshold = QDoubleSpinBox()
        self.ground_threshold.setRange(0, 10000)
        self.ground_threshold.setValue(30)
        self.ground_threshold.setSuffix(" m")
        form.addRow("Ground 残差阈值", self.ground_threshold)
        self.correction_confirmed = QCheckBox("已核实当前数据适用原从化规则：z<0 或绝对局部残差超阈值")
        form.addRow("规则确认", self.correction_confirmed)
        self.dsm_classes = QLineEdit()
        self.dsm_classes.setPlaceholderText("留空表示不按分类筛选")
        form.addRow("DSM 分类", self.dsm_classes)
        self.dsm_resolution = QDoubleSpinBox()
        self.dsm_resolution.setDecimals(2)
        self.dsm_resolution.setRange(0.01, 1000)
        self.dsm_resolution.setValue(1.0)
        self.dsm_resolution.setSuffix(" m")
        form.addRow("DSM 分辨率", self.dsm_resolution)
        self.resolution = QDoubleSpinBox()
        self.resolution.setDecimals(2)
        self.resolution.setRange(0.01, 1000)
        self.resolution.setValue(1.0)
        self.resolution.setSuffix(" m")
        form.addRow("DTM 分辨率", self.resolution)
        self.buffer = QDoubleSpinBox()
        self.buffer.setDecimals(2)
        self.buffer.setRange(0, 1000)
        self.buffer.setValue(50.0)
        self.buffer.setSuffix(" m")
        form.addRow("邻块 Buffer", self.buffer)
        self.reference = QLineEdit()
        self.reference.setReadOnly(True)
        self.reference_button = QPushButton("选择参考栅格…")
        self.reference_button.clicked.connect(self._choose_reference)
        self.reference_row = self._row(self.reference, self.reference_button)
        form.addRow("输出 CRS 参考", self.reference_row)
        self.coordinate_confirmed = QCheckBox("已核对 LAS 与参考栅格的水平坐标和高程基准")
        form.addRow("坐标确认", self.coordinate_confirmed)
        layout.addLayout(form)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.run_button = QPushButton("运行")
        self.run_button.clicked.connect(self._request_run)
        layout.addWidget(self.run_button)
        layout.addWidget(QLabel("本次结果"))
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        layout.addWidget(self.result)
        self.set_mode("attributes")

    @staticmethod
    def _row(first: QWidget, second: QWidget) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(first)
        layout.addWidget(second)
        return row

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.title.setText(self.TITLES[mode])
        batch = mode in {"batch_dtm", "batch_chm"}
        multi = mode in {"tiles", "dtm", "ground_audit", "ground_correct"} or batch
        raster_input = mode in {"height_filter", "forest_mask", "raster_qc"}
        self.form.labelForField(self.source_row).setText("输入 CHM" if raster_input else "输入点云")
        self.source_button.setText("选择 GeoTIFF…" if raster_input else "选择 LAS/LAZ…")
        self.form.setRowVisible(self.source_row, not multi and mode != "merge")
        self.form.setRowVisible(self.files_row, multi or mode == "merge")
        self.form.labelForField(self.files_row).setText("合并文件" if mode == "merge" else "Tile 文件")
        self.form.setRowVisible(self.merge_coordinate_confirmed, mode == "merge")
        self.form.setRowVisible(self.center, multi and not batch)
        self.form.setRowVisible(self.region, multi)
        self.form.setRowVisible(self.fallback_regions, multi)
        self.form.setRowVisible(self.batch_centers, batch)
        self.form.setRowVisible(self.batch_output_row, batch)
        self.form.setRowVisible(self.output_row, mode in {"filter", "ground", "dtm", "normalize", "chm", "dsm", "height_filter", "forest_mask", "ground_correct", "merge", "crop"})
        self.form.setRowVisible(self.crop_min_row, mode == "crop")
        self.form.setRowVisible(self.crop_max_row, mode == "crop")
        for field in (self.classes, self.intensity_row, self.return_row, self.exclude_withheld):
            self.form.setRowVisible(field, mode in {"filter", "crop"})
        self.form.setRowVisible(self.ground_class, mode in {"ground", "dtm", "ground_audit", "ground_correct", "batch_dtm"})
        self.form.setRowVisible(self.height_min, mode in {"height_filter", "raster_qc"})
        self.form.labelForField(self.height_min).setText(
            "极高值阈值" if mode == "raster_qc" else "高度下限")
        self.form.setRowVisible(self.height_max, mode == "height_filter")
        self.form.setRowVisible(self.spike_excess, mode == "raster_qc")
        self.form.setRowVisible(self.minimum_neighbors, mode == "raster_qc")
        for field in (self.reference_resolution, self.reference_window, self.ground_threshold,
                      self.correction_confirmed):
            self.form.setRowVisible(field, mode in {"ground_audit", "ground_correct"})
        for field in (self.canopy_classes, self.chm_resolution, self.chm_method,
                      self.minimum_height, self.minimum_points):
            self.form.setRowVisible(field, mode in {"chm", "batch_chm"})
        self.form.setRowVisible(self.dsm_classes, mode == "dsm")
        self.form.setRowVisible(self.dsm_resolution, mode == "dsm")
        self.form.setRowVisible(self.resolution, mode in {"dtm", "ground_correct", "batch_dtm"})
        self.form.setRowVisible(self.buffer, multi and mode != "batch_chm")
        self.form.setRowVisible(self.reference_row, mode in {"dtm", "normalize", "chm", "dsm", "forest_mask", "ground_correct", "batch_dtm", "batch_chm"})
        self.form.labelForField(self.reference_row).setText(
            "输入 DTM" if mode in {"normalize", "chm", "batch_chm"} else
            "森林掩膜" if mode == "forest_mask" else "输出 CRS 参考")
        self.form.setRowVisible(self.coordinate_confirmed, mode in {"dtm", "normalize", "chm", "dsm", "ground_correct", "batch_dtm", "batch_chm"})
        self.note.setText({
            "attributes": "完整扫描原始点云；坐标与属性统计不使用显示抽样。",
            "filter": "按原始分类、强度、回波及 withheld 筛选；输出保留全部点维度。",
            "ground": "沿用原算法：选 Ground 分类并排除 withheld；原始文件只读。",
            "tiles": "可分次追加不同目录的 LAS；文件名须为 Y_km-X_km，重复 Tile 按填写的区域顺序选一个来源。",
            "dtm": "使用选中 Tile 的真实邻块建 TIN；参考栅格只提供水平 CRS，不参与高程计算。",
            "normalize": "按 DTM 双线性采样计算逐点离地高度；原始 XYZ 和属性保留。withheld 与 DTM 无效点高度为 NaN，负高度保留。",
            "chm": "只读取文件名所指核心 Tile 的指定冠层分类，排除 withheld；从 DTM 逐点归一化，默认非负高度按 25 m 网格求 P98。输出 Raw CHM，不进行后处理。",
            "dsm": "按已确认方法：核心 Tile 内非 withheld 点的原始 Z 逐像元取最大值，默认不按分类筛选；参考栅格只提供输出水平 CRS，不参与高程计算。",
            "height_filter": "保留高度下限至上限（含端点）的 Raw CHM 像元；原始栅格不改写。",
            "forest_mask": "把二值森林掩膜以最近邻对齐到 CHM 网格，只保留掩膜值为 1 的原始高度。可另用高度筛选工具生成交集。",
            "raster_qc": "只读统计无覆盖像元、极高值和 3×3 八邻域尖刺；不自动删改像元。",
            "ground_audit": "按原从化规则检查所选 Tile 的 Ground；仅报告计数，不写修正 DTM。请先确认该规则适用于当前数据。",
            "ground_correct": "按原从化规则排除 Ground 后重建 Buffer TIN，另存修正 DTM 与异常点 CSV。须提供真实邻块并确认规则适用。",
            "batch_dtm": "复用单 Tile Buffer TIN；可只填写部分中心 Tile，其余所选文件仅供邻块支撑。空目录下输出逐 Tile DTM、镶嵌、进度及接缝表。",
            "batch_chm": "复用单 Tile 逐点 P98/P95/Max；使用外部 DTM，不重采样旧 CHM。空目录下输出逐 Tile CHM、镶嵌、覆盖掩膜、进度及接缝表。",
            "merge": "至少选择 2 个 LAS/LAZ；按文件清单顺序保留全部点记录，不重投影或去重。须先确认水平和高程基准一致。",
            "crop": "按输入点云原有 XY 坐标裁剪矩形（四边含端点）；可同时按分类、强度、回波和 withheld 筛选。",
        }[mode])

    def _choose_source(self) -> None:
        raster_input = self.mode in {"height_filter", "forest_mask", "raster_qc"}
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 CHM GeoTIFF" if raster_input else "选择 LAS/LAZ", "",
            "GeoTIFF (*.tif *.tiff)" if raster_input else "点云 (*.las *.laz)")
        if path:
            self.source.setText(path)

    def _choose_files(self) -> None:
        title = "选择要合并的 LAS/LAZ" if self.mode == "merge" else "选择中心及邻块 LAS/LAZ"
        paths, _ = QFileDialog.getOpenFileNames(self, title, "", "点云 (*.las *.laz)")
        if paths:
            selected = self.center.currentData()
            self.paths = sorted(set(self.paths).union(paths))
            self.files.setText(f"已选 {len(self.paths)} 个文件")
            self.center.clear()
            for path in self.paths:
                self.center.addItem(Path(path).name, path)
            if selected in self.paths:
                self.center.setCurrentIndex(self.paths.index(selected))

    def _choose_output(self) -> None:
        suffix = "GeoTIFF (*.tif)" if self.mode in {"dtm", "chm", "dsm", "height_filter", "forest_mask", "ground_correct"} else "点云 (*.las *.laz)"
        path, _ = QFileDialog.getSaveFileName(self, "选择新成果路径", "", suffix)
        if path:
            self.output.setText(path)

    def _choose_batch_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择空的批量成果目录")
        if path:
            self.batch_output.setText(path)

    def _choose_reference(self) -> None:
        title = ("选择输入 DTM GeoTIFF" if self.mode in {"normalize", "chm", "batch_chm"} else
                 "选择森林掩膜 GeoTIFF" if self.mode == "forest_mask" else "选择提供水平 CRS 的 GeoTIFF")
        path, _ = QFileDialog.getOpenFileName(self, title, "", "GeoTIFF (*.tif *.tiff)")
        if path:
            self.reference.setText(path)

    def _request_run(self) -> None:
        self.run_requested.emit(self.mode, {
            "source": self.source.text().strip(), "paths": self.paths.copy(),
            "center": self.center.currentData(), "region": self.region.text().strip(),
            "fallback_regions": self.fallback_regions.text().strip(),
            "batch_centers": self.batch_centers.text().strip(),
            "batch_output": self.batch_output.text().strip(),
            "output": self.output.text().strip(), "classes": self.classes.text().strip(),
            "crop_xmin": self.crop_xmin.text().strip(), "crop_ymin": self.crop_ymin.text().strip(),
            "crop_xmax": self.crop_xmax.text().strip(), "crop_ymax": self.crop_ymax.text().strip(),
            "merge_coordinate_confirmed": self.merge_coordinate_confirmed.isChecked(),
            "intensity_min": self.intensity_min.text().strip(),
            "intensity_max": self.intensity_max.text().strip(),
            "return_min": self.return_min.text().strip(),
            "return_max": self.return_max.text().strip(),
            "exclude_withheld": self.exclude_withheld.isChecked(),
            "ground_class": self.ground_class.value(),
            "canopy_classes": self.canopy_classes.text().strip(),
            "chm_resolution": self.chm_resolution.value(),
            "chm_percentile": self.chm_method.currentData(),
            "minimum_height": self.minimum_height.value(),
            "minimum_points": self.minimum_points.value(),
            "height_min": self.height_min.value(), "height_max": self.height_max.value(),
            "spike_excess": self.spike_excess.value(),
            "minimum_neighbors": self.minimum_neighbors.value(),
            "reference_resolution": self.reference_resolution.value(),
            "reference_window": self.reference_window.value(),
            "ground_threshold": self.ground_threshold.value(),
            "correction_confirmed": self.correction_confirmed.isChecked(),
            "dsm_classes": self.dsm_classes.text().strip(),
            "dsm_resolution": self.dsm_resolution.value(),
            "resolution": self.resolution.value(), "buffer": self.buffer.value(),
            "reference": self.reference.text().strip(),
            "coordinate_confirmed": self.coordinate_confirmed.isChecked(),
        })
