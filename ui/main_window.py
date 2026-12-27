"""V0.1 主界面与二维地图入口。"""

import json
import logging
import math
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from PySide6.QtCore import Qt, QSettings, QThread, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QStackedWidget,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from pyproj import CRS

from app_info import APP_AUTHOR, APP_COPYRIGHT, APP_NAME, APP_VERSION
from data.credential_store import load_credentials, save_credentials
from data.map_data import format_legend_value, load_raster, load_vector
from data.point_cloud import PointCloudPreview, read_point_cloud
from data.project_store import load_project, new_project, save_project
from data.spaceborne import GediWaveform, PhotonProfile, inspect_beams, read_atl03, read_gedi_l1b
from tasks.airborne_task import AirborneTask
from tasks.point_cloud_task import PointCloudStatisticsTask
from ui.airborne_panel import AirbornePanel
from ui.app_icon import app_icon
from ui.basemap_config_dialog import BasemapConfigDialog
from ui.raster_render_dialog import RasterRenderDialog
from ui.reserved_feature_panel import ReservedFeaturePanel
from visualization.map_widget import MapWidget
from visualization.point_cloud_widget import PointCloudWidget
from visualization.science_widgets import PhotonWidget, StatisticsWidget, WaveformWidget


AIRBORNE_TITLES = {"stats": "点云基础统计", **AirbornePanel.TITLES}
AIRBORNE_TOOLS = (
    ("点云管理", ("stats", "attributes", "filter", "merge", "crop", "tiles")),
    ("地面点处理", ("ground", "ground_audit")),
    ("DTM 生成", ("dtm", "batch_dtm", "ground_correct")),
    (None, "dsm"),
    (None, "normalize"),
    ("CHM 生成", ("chm", "batch_chm", "height_filter", "forest_mask", "raster_qc")),
)

# V0.2.1 已确认的处理类菜单。叶子使用唯一 ID，避免同名任务误连。
FEATURE_MENUS = (
    ("ICESat-2", (
        ("原始数据下载", (("ATL03数据", "icesat2_download_atl03"), ("ATL08数据", "icesat2_download_atl08"))),
        ("ATL03 数据处理", (
            ("原始数据读取", "icesat2_atl03_read"), ("点云可视化", "icesat2_atl03_view"),
            ("光子点云滤波", (("MEHSV", "icesat2_mehsv"), ("WLDS", "icesat2_wlds"), ("RNR-DCM", "icesat2_rnr_dcm"))),
            ("地形控制点生成", (("坡度校正算法", "icesat2_terrain_slope"), ("双尺度算法", "icesat2_terrain_dual"), ("CP-STDPC", "icesat2_terrain_cp_stdpc"))),
            ("树高控制点生成", (("固定窗口", "icesat2_height_fixed"), ("滑动窗口", "icesat2_height_sliding"), ("CP-STDPC", "icesat2_height_cp_stdpc"))),
        )),
        ("ATL08 数据处理", (
            ("原始数据读取", "icesat2_atl08_read"), ("质量控制", "icesat2_atl08_qc"),
            ("点云可视化", "icesat2_atl08_view"), ("地形控制点生成", "icesat2_atl08_terrain"),
            ("树高控制点生成", "icesat2_atl08_height"), ("坡度控制点生成", "icesat2_atl08_slope"),
        )),
    )),
    ("GEDI", (
        ("原始数据下载", (("L1B数据", "gedi_download_l1b"), ("L2A数据", "gedi_download_l2a"))),
        ("L1B 数据处理", (
            ("原始数据读取", "gedi_l1b_read"), ("质量控制", "gedi_l1b_qc"),
            ("波形可视化", "gedi_l1b_view"), ("高斯分解", "gedi_l1b_gaussian"),
            ("地形点生成", "gedi_l1b_terrain"), ("树高点生成", "gedi_l1b_height"),
        )),
        ("L2A 数据处理", (
            ("原始数据读取", "gedi_l2a_read"), ("质量控制", "gedi_l2a_qc"),
            ("地形点生成", "gedi_l2a_terrain"), ("树高点生成", "gedi_l2a_height"),
        )),
    )),
    ("多源数据", (
        ("原始数据下载", (("Sentinel-1", "multi_download_s1"), ("Sentinel-2", "multi_download_s2"), ("Landsat系列", "multi_download_landsat"))),
        ("Sentinel-1 数据处理", (("后向散射系数提取", "multi_s1_backscatter"), ("指数计算", "multi_s1_index"))),
        ("Sentinel-2 数据处理", (("时序分析", "multi_s2_timeseries"), ("指数计算", (("NDVI", "multi_s2_ndvi"), ("FVC", "multi_s2_fvc"))))),
        ("Landsat 数据处理", (("时序分析", "multi_landsat_timeseries"), ("指数计算", (("NDVI", "multi_landsat_ndvi"), ("FVC", "multi_landsat_fvc"))))),
    )),
    ("森林参数反演", (
        ("多源数据处理", (("多源数据匹配", "forest_match"), ("遥感特征提取", "forest_features"))),
        ("样本构建", (("样本构建", "forest_sample_build"), ("样本划分", "forest_sample_split"))),
        ("模型训练", (("机器学习", "forest_ml"), ("深度学习", "forest_dl"))),
        ("森林高度反演", (("大范围森林高度反演", "forest_large_height"), ("LiDAR + SAR 联合反演", "forest_lidar_sar"))),
        ("成果后处理", (("反演成果后处理", "forest_postprocess"),)),
    )),
    ("精度评价", (
        ("空间匹配", (("点数据空间匹配", "accuracy_point_match"), ("足印数据空间匹配", "accuracy_footprint_match"), ("栅格数据空间匹配", "accuracy_raster_match"))),
        ("精度指标", (("RMSE、MAE、Bias、R² 等指标计算", "accuracy_metrics"),)),
        ("综合评价", (("总体精度评价", "accuracy_overall"), ("分层精度评价", "accuracy_stratified"), ("多算法对比", "accuracy_compare"))),
        ("统计绘图", (("散点图", "accuracy_scatter"), ("箱线图", "accuracy_box"), ("直方图", "accuracy_hist"), ("误差曲线", "accuracy_error_curve"))),
        ("成果导出", (("评价结果导出", "accuracy_result_export"), ("统计图表导出", "accuracy_chart_export"))),
    )),
    ("工具", (
        ("坐标转换", (("坐标系转换", "tool_crs"), ("高程基准转换", "tool_vertical"))),
        ("栅格工具", (("栅格裁剪", "tool_raster_crop"), ("栅格拼接", "tool_raster_merge"), ("栅格重采样", "tool_raster_resample"), ("栅格计算器", "tool_raster_calc"), ("地形因子提取", "tool_terrain"), ("栅格掩膜", "tool_raster_mask"))),
        ("矢量工具", (("矢量裁剪", "tool_vector_crop"), ("缓冲区分析", "tool_buffer"), ("空间连接", "tool_spatial_join"))),
        ("数据管理", (("格式转换", "tool_format"), ("字段计算", "tool_field"), ("批量文件处理", "tool_batch_files"))),
    )),
)


class LayerWorker(QThread):
    """避免读取大型文件时阻塞主界面。"""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, kind: str, path: str, rendering: dict | None = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.path = path
        self.rendering = rendering

    def run(self) -> None:
        try:
            result = (load_raster(self.path, self.rendering)
                      if self.kind == "raster" else load_vector(self.path))
            self.loaded.emit(result)
        except Exception as error:
            logging.getLogger("ppsm_lidar").exception("读取地图数据失败：%s", self.path)
            self.failed.emit(str(error))


class RasterRenderWorker(QThread):
    """按新显示参数后台重建有限尺寸预览。"""

    loaded = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, layer_id: str, path: str, rendering: dict,
                 statistics: dict, parent=None) -> None:
        super().__init__(parent)
        self.layer_id = layer_id
        self.path = path
        self.rendering = rendering
        self.statistics = statistics

    def run(self) -> None:
        try:
            self.loaded.emit(
                self.layer_id,
                load_raster(self.path, self.rendering, self.statistics),
            )
        except Exception as error:
            logging.getLogger("ppsm_lidar").exception("更新栅格显示失败：%s", self.path)
            self.failed.emit(self.layer_id, str(error))


class PointCloudWorker(QThread):
    """在后台分块读取 LAS/LAZ，避免主界面停顿。"""

    loaded = Signal(object, float)
    failed = Signal(str)

    def __init__(
        self, path: str, max_points: int, crs_override: str | None,
        crs_label: str | None, vertical_reference: str | None, parent=None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.max_points = max_points
        self.crs_override = crs_override
        self.crs_label = crs_label
        self.vertical_reference = vertical_reference

    def run(self) -> None:
        try:
            started = perf_counter()
            preview = read_point_cloud(
                self.path, self.max_points, self.crs_override,
                self.crs_label, self.vertical_reference,
            )
            self.loaded.emit(preview, perf_counter() - started)
        except Exception as error:
            logging.getLogger("ppsm_lidar").exception("读取点云失败：%s", self.path)
            self.failed.emit(str(error))


class ScienceWorker(QThread):
    """在后台读取 HDF5 元数据及选定的光子或波形。"""

    loaded = Signal(str, object)
    failed = Signal(str)

    def __init__(
        self, kind: str, path: str, beam: str = "", shot_index: int = 0,
        epoch: int = 0, parent=None,
    ) -> None:
        super().__init__(parent)
        self.kind, self.path, self.beam, self.shot_index = kind, path, beam, shot_index
        self.epoch = epoch

    def run(self) -> None:
        try:
            if self.kind.startswith("inspect_"):
                result = inspect_beams(self.path, self.kind.removeprefix("inspect_"))
            elif self.kind == "atl03":
                result = read_atl03(self.path, self.beam)
            else:
                result = read_gedi_l1b(self.path, self.beam, self.shot_index)
            self.loaded.emit(self.kind, result)
        except Exception as error:
            logging.getLogger("ppsm_lidar").exception("读取星载数据失败：%s", self.path)
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    """提供可调整的工作区，具体数据功能由后续步骤接入。"""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("main_window")
        self.setWindowTitle(f"{APP_NAME} V{APP_VERSION}")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(900, 600)
        self.resize(1400, 850)
        self.setDockNestingEnabled(True)
        self.settings = QSettings()
        self._worker = None
        self._raster_worker = None
        self._cloud_worker = None
        self._science_worker = None
        self._science_next = None
        self._science_epoch = {"atl03": 0, "gedi": 0}
        self._layers = {}
        self._cloud_ids: list[str] = []
        self._chart_ids = {"atl03": None, "gedi": None}
        self.project_path: Path | None = None
        self.project_data = new_project("未命名项目")
        self._dirty = False
        self._restore_queue: list[dict] = []
        self._restore_current: dict | None = None
        self._unresolved_records: list[dict] = []
        self._restoring = False
        self._task: PointCloudStatisticsTask | AirborneTask | None = None
        self._task_record: dict | None = None
        self._task_item: QTreeWidgetItem | None = None
        self._pool = QThreadPool.globalInstance()
        self._log_handler: logging.Handler | None = None
        self._logger = logging.getLogger("ppsm_lidar")
        self._logger.setLevel(logging.INFO)

        self._create_central_tabs()
        self._create_docks()
        self._create_menus_and_toolbar()
        self._create_status_bar()
        self._apply_default_layout()
        self._restore_layout()
        self._apply_basemap_configuration()
        self._apply_basemap_state(mark_dirty=False)
        self._update_project_title()

    def _placeholder(self, title: str, detail: str) -> QWidget:
        page = QFrame()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignCenter)

        heading = QLabel(title)
        heading.setAlignment(Qt.AlignCenter)
        font = heading.font()
        font.setPointSize(font.pointSize() + 2)
        font.setBold(True)
        heading.setFont(font)

        description = QLabel(detail)
        description.setAlignment(Qt.AlignCenter)
        description.setWordWrap(True)
        description.setStyleSheet("color: #666666;")
        layout.addWidget(heading)
        layout.addWidget(description)
        return page

    def _create_central_tabs(self) -> None:
        self.view_tabs = QTabWidget()
        self.view_tabs.setObjectName("central_views")
        self.map_widget = MapWidget()
        self.map_widget.coordinate_changed.connect(self._update_coordinate)
        self.map_widget.error.connect(self._show_map_error)
        self.map_widget.basemap_changed.connect(self._on_map_basemap_changed)
        self.map_widget.basemap_config_requested.connect(self._show_basemap_config)
        self.map_widget.basemap_error.connect(self._show_basemap_error)
        self.view_tabs.addTab(self.map_widget, "二维地图")
        self.cloud_widget = PointCloudWidget()
        self.cloud_widget.import_requested.connect(self._choose_point_cloud_file)
        self.cloud_widget.crs_requested.connect(self._choose_cloud_crs)
        self.cloud_widget.point_picked.connect(self._show_picked_coordinate)
        self.cloud_widget.cleared.connect(self._clear_cloud_layers)
        self.view_tabs.addTab(self.cloud_widget, "三维点云")
        self.photon_widget = PhotonWidget()
        self.photon_widget.import_requested.connect(self._choose_atl03_file)
        self.photon_widget.beam_changed.connect(self._load_atl03_beam)
        self.photon_widget.cleared.connect(self._clear_photon)
        self.view_tabs.addTab(self.photon_widget, "光子剖面")
        self.waveform_widget = WaveformWidget()
        self.waveform_widget.import_requested.connect(self._choose_gedi_file)
        self.waveform_widget.selection_changed.connect(self._load_gedi_shot)
        self.waveform_widget.cleared.connect(self._clear_waveform)
        self.view_tabs.addTab(self.waveform_widget, "波形分析")
        self.statistics_widget = StatisticsWidget()
        self.view_tabs.addTab(self.statistics_widget, "成果图表")
        self.setCentralWidget(self.view_tabs)

    def _dock(self, name: str, title: str, content: QWidget) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(name)
        dock.setWidget(content)
        dock.setFeatures(
            QDockWidget.DockWidgetMovable
            | QDockWidget.DockWidgetFloatable
            | QDockWidget.DockWidgetClosable
        )
        return dock

    def _create_docks(self) -> None:
        layer_panel = QWidget()
        layer_layout = QVBoxLayout(layer_panel)
        layer_layout.setContentsMargins(5, 5, 5, 5)
        layer_layout.addWidget(QLabel("已导入图层（双击定位）"))
        self.layer_tree = QTreeWidget()
        self.layer_tree.setHeaderLabels(["图层", "类型"])
        self.layer_tree.itemChanged.connect(self._layer_visibility_changed)
        self.layer_tree.itemSelectionChanged.connect(self._update_layer_controls)
        self.layer_tree.itemDoubleClicked.connect(lambda *_: self._activate_selected_layer())
        self.layer_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.layer_tree.customContextMenuRequested.connect(self._show_layer_context_menu)
        layer_layout.addWidget(self.layer_tree)
        buttons = QHBoxLayout()
        self.layer_up = QPushButton("上移")
        self.layer_down = QPushButton("下移")
        self.layer_remove = QPushButton("移除")
        self.layer_up.clicked.connect(lambda: self._move_layer(-1))
        self.layer_down.clicked.connect(lambda: self._move_layer(1))
        self.layer_remove.clicked.connect(self._remove_selected_layer)
        for button in (self.layer_up, self.layer_down, self.layer_remove):
            buttons.addWidget(button)
        layer_layout.addLayout(buttons)
        layer_layout.addWidget(QLabel("透明度"))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.valueChanged.connect(self._change_opacity)
        layer_layout.addWidget(self.opacity_slider)
        self.layer_color = QPushButton("矢量颜色…")
        self.layer_color.clicked.connect(self._choose_vector_color)
        layer_layout.addWidget(self.layer_color)
        self.raster_render = QPushButton("栅格渲染设置…")
        self.raster_render.clicked.connect(self._open_raster_rendering)
        layer_layout.addWidget(self.raster_render)
        self._update_layer_controls()

        self.project_dock = self._dock(
            "project_layers", "项目与图层", layer_panel,
        )
        tools_panel = QWidget()
        tools_layout = QVBoxLayout(tools_panel)
        self.processing_tree = QTreeWidget()
        self.processing_tree.setObjectName("processing_tools_tree")
        self.processing_tree.setHeaderHidden(True)
        self.processing_tree.setUniformRowHeights(True)
        self.processing_tree.itemClicked.connect(self._activate_processing_tree_item)
        tools_layout.addWidget(self.processing_tree)
        self.tools_dock = self._dock("processing_tools", "处理工具", tools_panel)
        self.airborne_panel = AirbornePanel()
        self.airborne_panel.run_requested.connect(self._start_airborne_from_panel)
        self.reserved_panel = ReservedFeaturePanel()
        self.parameter_stack = QStackedWidget()
        self.parameter_stack.addWidget(self.airborne_panel)
        self.parameter_stack.addWidget(self.reserved_panel)
        self.parameters_dock = self._dock(
            "parameters", "处理参数", self.parameter_stack,
        )

        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.setObjectName("bottom_tabs")
        self.terminal = QPlainTextEdit()
        self.terminal.setObjectName("run_terminal")
        self.terminal.setReadOnly(True)
        self.bottom_tabs.addTab(self.terminal, "运行终端")
        task_panel = QWidget()
        task_layout = QVBoxLayout(task_panel)
        self.task_tree = QTreeWidget()
        self.task_tree.setHeaderLabels(["任务", "状态", "进度"])
        self.task_tree.setColumnWidth(0, 320)
        self.task_tree.setColumnWidth(1, 110)
        task_layout.addWidget(self.task_tree)
        task_controls = QHBoxLayout()
        self.task_progress = QProgressBar()
        self.task_progress.setRange(0, 100)
        self.cancel_task_button = QPushButton("取消当前任务")
        self.cancel_task_button.setEnabled(False)
        self.cancel_task_button.clicked.connect(self._cancel_task)
        task_controls.addWidget(self.task_progress)
        task_controls.addWidget(self.cancel_task_button)
        task_layout.addLayout(task_controls)
        self.bottom_tabs.addTab(task_panel, "任务管理")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.bottom_tabs.addTab(self.log_view, "日志")
        self.bottom_tabs.addTab(self._placeholder("质量检查", "质量检查功能尚未实现"), "质量检查")
        self.bottom_tabs.addTab(self._placeholder("属性表", "属性表功能尚未实现"), "属性表")
        self.bottom_dock = self._dock("bottom_panel", "运行与信息", self.bottom_tabs)

    def _disabled_action(self, menu: QMenu, title: str) -> QAction:
        action = menu.addAction(f"{title}（未实现）")
        action.setEnabled(False)
        return action

    def _create_menus_and_toolbar(self) -> None:
        menu_bar = self.menuBar()
        project_menu = menu_bar.addMenu("项目")
        toolbar = QToolBar("快捷工具栏", self)
        toolbar.setObjectName("quick_toolbar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        project_management = project_menu.addMenu("项目管理")
        new_action = project_management.addAction("新建项目")
        open_action = project_management.addAction("打开项目")
        save_action = project_management.addAction("保存项目")
        save_as_action = project_management.addAction("另存为")
        close_project_action = project_management.addAction("关闭项目")
        new_action.triggered.connect(self._choose_new_project)
        open_action.triggered.connect(self._choose_open_project)
        save_action.triggered.connect(lambda: self.save_current_project())
        save_as_action.triggered.connect(self._save_project_as)
        close_project_action.triggered.connect(self._close_project)
        for action in (new_action, open_action, save_action):
            toolbar.addAction(action)

        data_import = project_menu.addMenu("数据导入")
        import_cloud = data_import.addAction("导入点云")
        import_spaceborne = data_import.addAction("导入星载 LiDAR")
        import_raster = data_import.addAction("导入栅格")
        import_vector = data_import.addAction("导入矢量")
        import_table = data_import.addAction("导入表格")
        import_raster.triggered.connect(lambda: self._choose_layer_file("raster"))
        import_vector.triggered.connect(lambda: self._choose_layer_file("vector"))
        import_cloud.triggered.connect(self._choose_point_cloud_file)
        import_spaceborne.triggered.connect(self._choose_spaceborne_file)
        import_table.triggered.connect(lambda: self._show_reserved_feature(
            ("项目", "数据导入", "导入表格"), "project_import_table"))
        toolbar.addAction(import_raster)
        toolbar.addAction(import_vector)
        toolbar.addAction(import_cloud)

        project_settings = project_menu.addMenu("项目设置")
        for label, key in (("项目属性", "project_properties"),
                           ("项目坐标系", "project_crs"),
                           ("输出与缓存路径", "project_paths")):
            action = project_settings.addAction(label)
            action.triggered.connect(
                lambda _checked=False, selected=key, text=label:
                self._show_reserved_feature(("项目", "项目设置", text), selected)
            )

        airborne_menu = menu_bar.addMenu("机载 LiDAR")
        self.airborne_actions = {}
        for group, modes in AIRBORNE_TOOLS:
            if isinstance(modes, str):
                entries = (modes,)
                parent_menu = airborne_menu
            else:
                parent_menu = airborne_menu.addMenu(group)
                entries = modes
            for mode in entries:
                action = parent_menu.addAction(AIRBORNE_TITLES[mode])
                action.setObjectName(f"airborne_{mode}_action")
                if mode == "stats":
                    action.triggered.connect(self._choose_statistics_file)
                else:
                    action.triggered.connect(
                        lambda _checked=False, selected=mode: self._show_airborne_tool(selected)
                    )
                self.airborne_actions[mode] = action

        self.feature_actions = {}
        for menu_name, nodes in FEATURE_MENUS:
            menu = menu_bar.addMenu(menu_name)
            self._add_feature_menu(menu, (menu_name,), nodes)
        self._populate_processing_tree()

        view_menu = menu_bar.addMenu("视图")
        basemap_menu = view_menu.addMenu("底图")
        self.basemap_actions = {}
        group = QActionGroup(self)
        group.setExclusive(True)
        for basemap_type, label in (
            ("osm", "OpenStreetMap"), ("tianditu", "天地图影像"),
            ("esri", "Esri World Imagery"), ("opentopo", "OpenTopoMap"),
            ("none", "无底图"),
        ):
            action = basemap_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, selected=basemap_type: self._set_basemap(selected)
            )
            group.addAction(action)
            self.basemap_actions[basemap_type] = action
        self.osm_action = self.basemap_actions["osm"]
        basemap_menu.addSeparator()
        self.tianditu_labels_action = basemap_menu.addAction("显示天地图中文注记")
        self.tianditu_labels_action.setCheckable(True)
        self.tianditu_labels_action.setChecked(True)
        self.tianditu_labels_action.toggled.connect(self._set_tianditu_labels)
        basemap_menu.addAction("底图服务配置…", self._show_basemap_config)
        windows_menu = view_menu.addMenu("可视化窗口")
        for label, index in (("二维地图", 0), ("三维点云", 1), ("光子剖面", 2),
                             ("波形分析", 3), ("成果图表", 4)):
            windows_menu.addAction(label, lambda _checked=False, tab=index:
                                   self.view_tabs.setCurrentIndex(tab))
        layout_menu = view_menu.addMenu("界面布局")
        for dock in (
            self.project_dock, self.tools_dock,
            self.parameters_dock, self.bottom_dock,
        ):
            layout_menu.addAction(dock.toggleViewAction())
        self.fullscreen_action = layout_menu.addAction("全屏显示")
        self.fullscreen_action.setCheckable(True)
        self.fullscreen_action.setShortcut("F11")
        self.fullscreen_action.setChecked(self.isFullScreen())
        self.fullscreen_action.toggled.connect(self._set_fullscreen)
        self.exit_fullscreen_action = QAction(self)
        self.exit_fullscreen_action.setShortcut("Esc")
        self.exit_fullscreen_action.setEnabled(False)
        self.exit_fullscreen_action.triggered.connect(
            lambda: self.fullscreen_action.setChecked(False)
        )
        self.addAction(self.exit_fullscreen_action)
        layout_menu.addAction("恢复默认布局", self.reset_layout)

        help_menu = menu_bar.addMenu("帮助")
        software_help = help_menu.addMenu("软件帮助")
        for label, key in (("软件使用说明", "help_usage"),
                           ("算法原理", "help_algorithms"),
                           ("版本更新记录", "help_versions")):
            action = software_help.addAction(label)
            action.triggered.connect(
                lambda _checked=False, selected=key, text=label:
                self._show_reserved_feature(("帮助", "软件帮助", text), selected,
                                            show_run=False)
            )
        software_help.addAction("关于软件", self._show_about)

    def _create_status_bar(self) -> None:
        status = QStatusBar()
        status.setObjectName("status_bar")
        status.showMessage("就绪")
        self.coordinate_label = QLabel("经纬度：—")
        self.crs_label = QLabel("显示坐标系：EPSG:3857")
        status.addPermanentWidget(self.coordinate_label)
        status.addPermanentWidget(self.crs_label)
        self.setStatusBar(status)
        self.view_tabs.currentChanged.connect(self._update_view_status)
        self._update_view_status()

    def _update_view_status(self, _index: int = 0) -> None:
        if self.view_tabs.currentWidget() is self.map_widget:
            self.coordinate_label.setText("经纬度：—")
            self.crs_label.setText("显示坐标系：EPSG:3857")
        elif self.view_tabs.currentWidget() is self.cloud_widget:
            self.coordinate_label.setText("原始坐标：—")
            crs = self.cloud_widget.scene_crs_label or "缺失"
            self.crs_label.setText(f"点云源坐标系：{crs}")
        elif self.view_tabs.currentWidget() is self.photon_widget:
            self.coordinate_label.setText("坐标：见图表轴")
            self.crs_label.setText("高程基准：WGS84 椭球高")
        elif self.view_tabs.currentWidget() is self.waveform_widget:
            self.coordinate_label.setText("横轴：相对采样时间")
            self.crs_label.setText("纵轴：幅度值")
        else:
            self.coordinate_label.setText("坐标：—")
            self.crs_label.setText("坐标系：未设置")

    def _update_coordinate(self, longitude: float, latitude: float) -> None:
        self.coordinate_label.setText(f"经纬度：{longitude:.5f}°, {latitude:.5f}°")

    def _show_picked_coordinate(self, text: str) -> None:
        self.coordinate_label.setText(text)
        self.statusBar().showMessage(text, 10000)

    def _show_map_error(self, message: str) -> None:
        self.statusBar().showMessage(message)
        QMessageBox.warning(self, "地图加载失败", message)

    def _basemap_state(self) -> dict:
        return self.project_data.setdefault(
            "basemap", {"type": "tianditu", "tianditu_labels": True},
        )

    def _apply_basemap_configuration(self) -> None:
        self.map_widget.configure_basemaps(*load_credentials())

    def _show_basemap_config(self) -> None:
        dialog = BasemapConfigDialog(*load_credentials(), self)
        if dialog.exec() != QDialog.Accepted:
            return
        tianditu_key, esri_token = dialog.values()
        save_credentials(tianditu_key, esri_token)
        self.map_widget.configure_basemaps(tianditu_key, esri_token)
        self._apply_basemap_state(mark_dirty=False)
        self.statusBar().showMessage("底图服务配置已保存到本机", 5000)

    def _sync_basemap_actions(self) -> None:
        state = self._basemap_state()
        for basemap_type, action in self.basemap_actions.items():
            action.blockSignals(True)
            action.setChecked(basemap_type == state["type"])
            action.blockSignals(False)
        self.tianditu_labels_action.blockSignals(True)
        self.tianditu_labels_action.setChecked(state["tianditu_labels"])
        self.tianditu_labels_action.setEnabled(state["type"] == "tianditu")
        self.tianditu_labels_action.blockSignals(False)

    def _apply_basemap_state(self, mark_dirty: bool = False) -> None:
        state = self._basemap_state()
        self._sync_basemap_actions()
        self.map_widget.set_basemap(state["type"], state["tianditu_labels"])
        if mark_dirty:
            self._mark_dirty()

    def _set_basemap(self, basemap_type: str) -> None:
        state = self._basemap_state()
        if state["type"] == basemap_type:
            return
        state["type"] = basemap_type
        self._apply_basemap_state(mark_dirty=True)

    def _set_tianditu_labels(self, visible: bool) -> None:
        state = self._basemap_state()
        if state["tianditu_labels"] == visible:
            return
        state["tianditu_labels"] = visible
        self._apply_basemap_state(mark_dirty=True)

    def _on_map_basemap_changed(self, basemap_type: str, labels: bool) -> None:
        state = self._basemap_state()
        changed = (state["type"] != basemap_type
                   or state["tianditu_labels"] != labels)
        state.update({"type": basemap_type, "tianditu_labels": labels})
        self._sync_basemap_actions()
        if changed:
            self._mark_dirty()

    def _show_basemap_error(self, message: str) -> None:
        self.statusBar().showMessage(message, 12000)
        self._append_log(message, logging.WARNING)

    def _mark_dirty(self) -> None:
        if not self._restoring:
            self._dirty = True
            self._update_project_title()

    def _update_project_title(self) -> None:
        name = self.project_data.get("name", "未命名项目")
        self.setWindowTitle(f"{APP_NAME} V{APP_VERSION} — {name}{'*' if self._dirty else ''}")

    def _busy(self) -> bool:
        return any(worker is not None for worker in (
            self._worker, self._raster_worker, self._cloud_worker,
            self._science_worker, self._task,
        )) or self._restoring

    def _confirm_leave_project(self) -> bool:
        if self._busy():
            QMessageBox.information(self, "正在处理", "请等待数据读取或任务结束后再切换项目。")
            return False
        if not self._dirty:
            return True
        choice = QMessageBox.question(
            self, "保存项目", "当前项目有未保存的更改，是否先保存？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
        )
        if choice == QMessageBox.Cancel:
            return False
        if choice == QMessageBox.Save:
            return self.save_current_project()
        return True

    def _choose_new_project(self) -> None:
        if not self._confirm_leave_project():
            return
        folder = QFileDialog.getExistingDirectory(self, "选择新项目文件夹")
        if not folder:
            return
        try:
            self.new_project_at(folder)
        except Exception as error:
            QMessageBox.warning(self, "新建项目失败", str(error))

    def new_project_at(self, folder: str) -> None:
        target = Path(folder) / "project.json"
        if target.exists():
            raise FileExistsError("该文件夹已有 project.json，请使用“打开项目”。")
        project = new_project(Path(folder).name)
        save_project(str(target), project)
        self.open_project(str(target))

    def _choose_open_project(self) -> None:
        if not self._confirm_leave_project():
            return
        path, _ = QFileDialog.getOpenFileName(self, "打开项目", "", "项目文件 (project.json)")
        if path:
            try:
                self.open_project(path)
            except Exception as error:
                QMessageBox.warning(self, "打开项目失败", str(error))

    def _close_project(self) -> None:
        if not self._confirm_leave_project():
            return
        self._clear_workspace()
        self.project_path = None
        self.project_data = new_project("未命名项目")
        self._apply_basemap_state(mark_dirty=False)
        self._unresolved_records = []
        self.task_tree.clear()
        self._dirty = False
        self._configure_logging()
        self._update_project_title()
        self._append_log("当前项目已关闭。")

    def _save_project_as(self) -> bool:
        if self._restoring:
            QMessageBox.information(self, "正在恢复", "请等待项目图层恢复完成。")
            return False
        folder = QFileDialog.getExistingDirectory(self, "选择项目保存文件夹")
        if not folder:
            return False
        target = Path(folder) / "project.json"
        if target.exists() and target != self.project_path:
            if QMessageBox.question(
                self, "确认覆盖", f"该文件夹已有 project.json，是否覆盖？\n{target}"
            ) != QMessageBox.Yes:
                return False
        return self.save_current_project(str(target))

    def save_current_project(self, path: str | None = None) -> bool:
        if self._restoring:
            QMessageBox.information(self, "正在恢复", "请等待项目图层恢复完成。")
            return False
        if any(worker is not None for worker in (
            self._worker, self._raster_worker, self._cloud_worker, self._science_worker,
        )):
            QMessageBox.information(self, "正在读取", "请等待当前数据读取完成后再保存项目。")
            return False
        if self._task is not None:
            QMessageBox.information(self, "任务运行中", "请等待处理任务结束后再保存项目。")
            return False
        if path is None and self.project_path is None:
            return self._save_project_as()
        target = Path(path) if path else self.project_path
        try:
            self._capture_project()
            save_project(str(target), self.project_data)
        except Exception as error:
            QMessageBox.warning(self, "保存项目失败", str(error))
            return False
        self.project_path = target
        self._configure_logging()
        self._dirty = False
        self._update_project_title()
        self._append_log(f"项目已保存：{target}")
        return True

    def _capture_project(self) -> None:
        ids = [self.layer_tree.topLevelItem(i).data(0, Qt.UserRole)
               for i in range(self.layer_tree.topLevelItemCount())]
        self.project_data["layers"] = [
            {key: value for key, value in self._layers[layer_id].items()
             if not key.startswith("_")} for layer_id in ids
            if layer_id in self._layers and self._layers[layer_id]["kind"] in ("raster", "vector")
        ] + [record for record in self._unresolved_records
             if record["kind"] in ("raster", "vector")]
        self.project_data["point_clouds"] = [
            {
                "kind": "cloud", "path": str(preview.path.resolve()),
                "max_points": preview.display_count,
                "crs_override": preview.crs_override,
                "crs_label": preview.crs_label,
                "vertical_reference": preview.vertical_reference,
                "visible": self.cloud_widget.actors[index].GetVisibility() == 1,
            }
            for index, preview in enumerate(self.cloud_widget.clouds)
        ] + [record for record in self._unresolved_records if record["kind"] == "cloud"]
        self.project_data["atl03"] = (
            {"kind": "atl03", "path": self.photon_widget.path,
             "beam": self.photon_widget.current_beam()}
            if self.photon_widget.profile is not None else next(
                (record for record in self._unresolved_records if record["kind"] == "atl03"), None
            )
        )
        self.project_data["gedi_l1b"] = (
            {"kind": "gedi", "path": self.waveform_widget.path,
             "beam": self.waveform_widget.current_beam(),
             "shot_index": self.waveform_widget.shot_spin.value()}
            if self.waveform_widget.waveform is not None else next(
                (record for record in self._unresolved_records if record["kind"] == "gedi"), None
            )
        )

    def open_project(self, path: str) -> None:
        if self._busy():
            raise RuntimeError("请等待当前数据读取或任务结束后再打开项目。")
        project = load_project(path)
        self._restoring = True
        self._clear_workspace()
        self._unresolved_records = []
        self.project_path = Path(path).resolve()
        self.project_data = project
        self._apply_basemap_state(mark_dirty=False)
        self._dirty = False
        self._update_project_title()
        self._configure_logging()
        self.task_tree.clear()
        for record in project["processing_history"]:
            QTreeWidgetItem(self.task_tree, [
                record.get("name", "点云基础统计"), record.get("status", "未知"),
                str(record.get("progress", 0)) + "%",
            ])
        self._restore_queue = [*project["layers"], *project["point_clouds"]]
        for field in ("atl03", "gedi_l1b"):
            if project.get(field):
                self._restore_queue.append(project[field])
        self._append_log(f"正在恢复项目：{self.project_path}")
        self._restore_next()

    def _clear_workspace(self) -> None:
        for layer_id, record in self._layers.items():
            if record["kind"] in ("raster", "vector"):
                self.map_widget.call("remove", layer_id)
        self._layers.clear()
        self._cloud_ids.clear()
        self._chart_ids = {"atl03": None, "gedi": None}
        self.layer_tree.clear()
        self.cloud_widget.clear_scene()
        self.photon_widget.clear_view()
        self.waveform_widget.clear_view()
        self.map_widget.set_colorbar(None)

    def _restore_next(self) -> None:
        if not self._restore_queue:
            self._restore_current = None
            self._restoring = False
            self._dirty = False
            self._update_project_title()
            self._append_log("项目图层恢复完成。")
            return
        record = self._restore_queue.pop(0)
        self._restore_current = record
        if not Path(record["path"]).is_file():
            self._unresolved_records.append(record)
            self._append_log(f"源文件缺失，已跳过：{record['path']}", logging.WARNING)
            QTimer.singleShot(0, self._restore_next)
            return
        kind = record["kind"]
        if kind in ("raster", "vector"):
            self.open_layer(record["path"])
        elif kind == "cloud":
            self.open_point_cloud(
                record["path"], record.get("max_points"),
                record.get("crs_override"), record.get("crs_label"),
                record.get("vertical_reference"),
            )
        elif kind == "atl03":
            self.open_atl03(record["path"])
        elif kind == "gedi":
            self.open_gedi_l1b(record["path"])
        else:
            self._append_log(f"不支持的项目图层：{kind}", logging.WARNING)
            QTimer.singleShot(0, self._restore_next)

    def _configure_logging(self) -> None:
        if self._log_handler is not None:
            self._logger.removeHandler(self._log_handler)
            self._log_handler.close()
            self._log_handler = None
        if self.project_path is not None:
            log_dir = self.project_path.parent / "logs"
            log_dir.mkdir(exist_ok=True)
            self._log_handler = logging.FileHandler(log_dir / "session.log", encoding="utf-8")
            self._log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            self._logger.addHandler(self._log_handler)

    def _append_log(self, message: str, level: int = logging.INFO) -> None:
        self._logger.log(level, message)
        self.log_view.appendPlainText(message)
        self.terminal.appendPlainText(message)

    def _show_airborne_tool(self, mode: str) -> None:
        self.airborne_panel.set_mode(mode)
        self.parameter_stack.setCurrentWidget(self.airborne_panel)
        self.parameters_dock.show()
        self.parameters_dock.raise_()

    def _add_feature_menu(self, menu: QMenu, path: tuple[str, ...], nodes: tuple) -> None:
        for label, target in nodes:
            if isinstance(target, tuple):
                self._add_feature_menu(menu.addMenu(label), (*path, label), target)
                continue
            action = menu.addAction(label)
            action.setObjectName(f"feature_{target}_action")
            feature_path = (*path, label)
            if target == "icesat2_atl03_read":
                action.triggered.connect(self._choose_atl03_file)
            elif target == "icesat2_atl03_view":
                action.triggered.connect(lambda: self.view_tabs.setCurrentWidget(self.photon_widget))
            elif target == "gedi_l1b_read":
                action.triggered.connect(self._choose_gedi_file)
            elif target == "gedi_l1b_view":
                action.triggered.connect(lambda: self.view_tabs.setCurrentWidget(self.waveform_widget))
            else:
                action.triggered.connect(
                    lambda _checked=False, selected=target, selected_path=feature_path:
                    self._show_reserved_feature(selected_path, selected)
                )
            self.feature_actions[target] = action

    def _populate_processing_tree(self) -> None:
        self.processing_tree.clear()
        airborne_root = QTreeWidgetItem(self.processing_tree, ["机载 LiDAR"])
        for group, modes in AIRBORNE_TOOLS:
            if isinstance(modes, str):
                item = QTreeWidgetItem(airborne_root, [AIRBORNE_TITLES[modes]])
                item.setData(0, Qt.UserRole, f"airborne:{modes}")
                continue
            parent = QTreeWidgetItem(airborne_root, [group])
            for mode in modes:
                item = QTreeWidgetItem(parent, [AIRBORNE_TITLES[mode]])
                item.setData(0, Qt.UserRole, f"airborne:{mode}")
        airborne_root.setExpanded(True)
        for menu_name, nodes in FEATURE_MENUS:
            root = QTreeWidgetItem(self.processing_tree, [menu_name])
            self._add_processing_tree_nodes(root, nodes)

    def _add_processing_tree_nodes(self, parent: QTreeWidgetItem, nodes: tuple) -> None:
        for label, target in nodes:
            item = QTreeWidgetItem(parent, [label])
            if isinstance(target, tuple):
                self._add_processing_tree_nodes(item, target)
            else:
                item.setData(0, Qt.UserRole, f"feature:{target}")

    def _activate_processing_tree_item(self, item: QTreeWidgetItem, _column: int) -> None:
        target = item.data(0, Qt.UserRole)
        if target is None:
            item.setExpanded(not item.isExpanded())
        elif target.startswith("airborne:"):
            self.airborne_actions[target.removeprefix("airborne:")].trigger()
        else:
            self.feature_actions[target.removeprefix("feature:")].trigger()

    def _show_reserved_feature(self, path: tuple[str, ...], key: str,
                               show_run: bool = True) -> None:
        details = self._reserved_feature_details(path, key)
        details["show_run"] = show_run
        self.reserved_panel.set_feature(path, details)
        self.parameter_stack.setCurrentWidget(self.reserved_panel)
        self.parameters_dock.show()
        self.parameters_dock.raise_()

    @staticmethod
    def _reserved_feature_details(path: tuple[str, ...], key: str) -> dict:
        title = path[-1]
        if "download" in key:
            return {
                "description": f"预留用于下载 {title} 原始数据；当前未接入下载服务。",
                "input": "数据产品、研究区、时间范围及账户信息（待后续确认）",
                "output": f"{title} 原始数据产品（拟输出）",
                "parameters": "数据源、认证方式和下载参数待确认；不会发起网络请求",
                "button_text": "下载（待开发）",
            }
        if key == "gedi_l1b_gaussian":
            return {
                "description": "用于 GEDI L1B 全波形高斯分解。",
                "input": "GEDI L1B 波形数据",
                "output": "高斯组分参数和拟合波形（拟输出）",
                "parameters": "分解方法及参数待后续开发确认",
            }
        if key.endswith("_read") or key == "project_import_table":
            return {
                "description": f"预留用于读取和检查{title}数据。",
                "input": "对应产品或表格文件（格式待确认）",
                "output": "数据内容、元数据及读取摘要（拟输出）",
                "parameters": "文件格式、字段及质量规则待确认",
            }
        if "export" in key:
            return {
                "description": f"预留用于{title}。",
                "input": "已完成的评价结果或统计图表",
                "output": "用户指定格式的成果文件（拟输出）",
                "parameters": "输出格式、字段和版式待确认",
                "button_text": "导出（待开发）",
            }
        if key.startswith("help_"):
            return {
                "description": f"{title}内容将在后续版本补充。",
                "input": "无",
                "output": "软件内说明文档（拟展示）",
                "parameters": "说明内容待整理",
                "show_run": False,
            }
        if key.startswith("project_"):
            return {
                "description": f"预留用于设置{title}。",
                "input": "当前项目信息",
                "output": "项目配置（拟保存）",
                "parameters": "可配置字段及保存规则待确认",
            }
        return {
            "description": f"预留用于{title}；当前仅提供界面入口。",
            "input": "对应的点云、波形、栅格、矢量或表格数据（按功能确定）",
            "output": f"{title}处理成果（拟输出）",
            "parameters": "算法、参数、阈值及数据格式待后续开发确认",
        }

    def _start_airborne_from_panel(self, mode: str, raw: dict) -> None:
        if self._busy():
            QMessageBox.information(self, "正在处理", "请等待当前读取或任务结束。")
            return
        try:
            parameters = self._validate_airborne_parameters(mode, raw)
        except Exception as error:
            QMessageBox.warning(self, "参数无效", str(error))
            return
        name = AirbornePanel.TITLES[mode]
        record = {
            "id": uuid4().hex, "name": name, "source_path": parameters.get("source") or parameters.get("center") or parameters.get("paths", [None])[0],
            "parameters": parameters, "app_version": APP_VERSION,
            "status": "运行中", "progress": 0,
            "started_at": datetime.now(timezone.utc).isoformat(), "output": None,
        }
        self.project_data["processing_history"].append(record)
        self._task_record = record
        self._task_item = QTreeWidgetItem(self.task_tree, [name, "运行中", "0%"])
        self.task_progress.setValue(0)
        self.cancel_task_button.setEnabled(True)
        self.bottom_tabs.setCurrentIndex(1)
        self._task = AirborneTask(mode, parameters)
        self._task.signals.progress.connect(self._on_task_progress)
        self._task.signals.completed.connect(self._on_airborne_completed)
        self._task.signals.failed.connect(self._on_airborne_failed)
        self._task.signals.cancelled.connect(self._on_airborne_cancelled)
        self.airborne_panel.result.setPlainText("运行中…")
        self._append_log(f"开始{name}：{record['source_path']}")
        self._mark_dirty()
        self._pool.start(self._task)

    @staticmethod
    def _validate_airborne_parameters(mode: str, raw: dict) -> dict:
        if mode not in AirbornePanel.TITLES:
            raise ValueError("不支持的机载工具。")
        parameters = {"mode": mode}
        batch = mode in {"batch_dtm", "batch_chm"}
        raster_input = mode in {"height_filter", "forest_mask", "raster_qc"}
        if mode in {"attributes", "filter", "ground", "normalize", "chm", "dsm", "crop"} or raster_input:
            source = Path(raw["source"]).resolve() if raw["source"] else None
            suffixes = {".tif", ".tiff"} if raster_input else {".las", ".laz"}
            if source is None or not source.is_file() or source.suffix.lower() not in suffixes:
                raise ValueError("请选择存在的输入 LAS/LAZ 或 GeoTIFF。")
            parameters["source"] = str(source)
        elif mode == "merge":
            paths = [str(Path(path).resolve()) for path in raw["paths"]]
            if (len(paths) < 2 or len(set(paths)) != len(paths)
                    or any(not Path(path).is_file() or Path(path).suffix.lower() not in {".las", ".laz"} for path in paths)):
                raise ValueError("请选择至少两个不重复的 LAS/LAZ。")
            if not raw["merge_coordinate_confirmed"]:
                raise ValueError("请先核对所有输入点云的水平坐标和高程基准。")
            parameters.update(paths=paths, merge_coordinate_confirmed=True)
        else:
            paths = [str(Path(path).resolve()) for path in raw["paths"]]
            center = str(Path(raw["center"]).resolve()) if raw["center"] else ""
            if batch:
                center = next((path for path in paths if Path(path).parent.name == raw["region"]), center)
            if not paths or center not in paths or any(not Path(path).is_file() for path in paths):
                raise ValueError("请选择中心 Tile 及所需的真实邻块 LAS/LAZ。")
            if not raw["region"]:
                raise ValueError("请输入区域名称。")
            fallback = [name.strip() for name in raw["fallback_regions"].split(",") if name.strip()]
            if raw["region"] in fallback or len(set(fallback)) != len(fallback):
                raise ValueError("邻区优先顺序不能重复中心区域。")
            parameters.update(paths=paths, center=center, region=raw["region"],
                              fallback_regions=fallback, buffer=raw["buffer"])
        if batch:
            folder = Path(raw["batch_output"]).resolve() if raw["batch_output"] else None
            if folder is None or not folder.is_dir() or any(folder.iterdir()):
                raise ValueError("请选择已存在且为空的批量成果目录。")
            if folder in {Path(path).parent for path in parameters["paths"]}:
                raise ValueError("批量成果目录不能是原始 LAS 目录。")
            names = [name.strip() for name in raw["batch_centers"].split(",") if name.strip()]
            if len(names) != len(set(names)) or any(name not in {Path(path).name for path in parameters["paths"]} for name in names):
                raise ValueError("批量中心 Tile 须为已选文件中的不重复文件名。")
            parameters.update(batch_output=str(folder), batch_center_names=names)
        if mode in {"filter", "ground", "dtm", "normalize", "chm", "dsm", "height_filter", "forest_mask", "ground_correct", "merge", "crop"}:
            output = Path(raw["output"]).resolve() if raw["output"] else None
            if output is None or not output.parent.is_dir() or output.exists():
                raise ValueError("请选择尚不存在的成果文件，并确认输出目录已存在。")
            suffixes = ({".tif", ".tiff"} if mode in {"dtm", "chm", "dsm", "height_filter", "forest_mask", "ground_correct"}
                        else {".las", ".laz"})
            if output.suffix.lower() not in suffixes:
                raise ValueError("成果文件扩展名与当前工具不符。")
            source_dirs = ({Path(parameters["source"]).parent} if mode not in {"dtm", "ground_correct", "merge"} else
                           {Path(path).parent for path in parameters["paths"]})
            if output.parent in source_dirs:
                raise ValueError("处理成果须保存到与原始输入不同的目录。")
            parameters["output"] = str(output)
        if mode == "crop":
            try:
                bounds = [float(raw[key]) for key in ("crop_xmin", "crop_ymin", "crop_xmax", "crop_ymax")]
            except ValueError as error:
                raise ValueError("请输入裁剪矩形的四个数字坐标。") from error
            if not all(math.isfinite(value) for value in bounds) or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
                raise ValueError("裁剪范围须为有限坐标，且 xmin < xmax、ymin < ymax。")
            parameters["xy_bounds"] = bounds
        if mode in {"filter", "crop"}:
            try:
                classes = {int(value.strip()) for value in raw["classes"].split(",") if value.strip()}
                if any(not 0 <= code <= 255 for code in classes):
                    raise ValueError("分类代码须在 0–255 之间。")
                ranges = {}
                for name, lower_key, upper_key in (
                    ("intensity", "intensity_min", "intensity_max"),
                    ("return_number", "return_min", "return_max"),
                ):
                    lower = int(raw[lower_key]) if raw[lower_key] else None
                    upper = int(raw[upper_key]) if raw[upper_key] else None
                    if lower is not None or upper is not None:
                        if lower is not None and upper is not None and lower > upper:
                            raise ValueError(f"{name} 的最小值大于最大值。")
                        ranges[name] = (lower, upper)
            except ValueError as error:
                raise ValueError(f"分类或属性筛选参数无效：{error}") from error
            parameters.update(classifications=sorted(classes) if classes else None,
                              attribute_ranges=ranges, exclude_withheld=raw["exclude_withheld"])
        if mode in {"ground", "dtm", "ground_audit", "ground_correct", "batch_dtm"}:
            parameters["ground_class"] = raw["ground_class"]
        if mode in {"dtm", "normalize", "chm", "dsm", "ground_correct", "batch_dtm", "batch_chm"}:
            if not raw["coordinate_confirmed"]:
                raise ValueError("请先核对 LAS 与 DTM/参考栅格的水平坐标和高程基准。")
            reference = Path(raw["reference"]).resolve() if raw["reference"] else None
            if reference is None or not reference.is_file() or reference.suffix.lower() not in {".tif", ".tiff"}:
                raise ValueError("请选择存在的 DTM/参考 GeoTIFF。")
            parameters.update(reference=str(reference), coordinate_confirmed=True)
            if mode in {"dtm", "ground_correct", "batch_dtm"}:
                parameters["resolution"] = raw["resolution"]
        if mode == "forest_mask":
            mask = Path(raw["reference"]).resolve() if raw["reference"] else None
            if mask is None or not mask.is_file() or mask.suffix.lower() not in {".tif", ".tiff"}:
                raise ValueError("请选择二值森林掩膜 GeoTIFF。")
            parameters["reference"] = str(mask)
        if mode == "height_filter":
            if raw["height_min"] > raw["height_max"]:
                raise ValueError("高度下限不能高于上限。")
            parameters["height_bounds"] = [raw["height_min"], raw["height_max"]]
        if mode == "raster_qc":
            parameters.update(extreme_height=raw["height_min"],
                              spike_excess=raw["spike_excess"],
                              minimum_neighbors=raw["minimum_neighbors"])
        if mode in {"ground_audit", "ground_correct"}:
            if not raw["correction_confirmed"]:
                raise ValueError("请先确认当前数据适用原从化 Ground 异常规则。")
            parameters.update(reference_resolution=raw["reference_resolution"],
                              reference_window=raw["reference_window"],
                              ground_threshold=raw["ground_threshold"],
                              correction_confirmed=True)
        if mode in {"chm", "batch_chm"}:
            try:
                classes = [int(value.strip()) for value in raw["canopy_classes"].split(",") if value.strip()]
            except ValueError as error:
                raise ValueError("冠层分类代码须为逗号分隔的整数。") from error
            if not classes or len(classes) != len(set(classes)) or any(not 0 <= value <= 255 for value in classes):
                raise ValueError("请选择不重复的 0–255 冠层分类代码。")
            parameters.update(canopy_classes=classes, resolution=raw["chm_resolution"],
                              percentile=raw["chm_percentile"],
                              minimum_height=raw["minimum_height"],
                              minimum_points=raw["minimum_points"])
        if mode == "dsm":
            try:
                classes = [int(value.strip()) for value in raw["dsm_classes"].split(",") if value.strip()]
            except ValueError as error:
                raise ValueError("DSM 分类代码须为逗号分隔的整数。") from error
            if len(classes) != len(set(classes)) or any(not 0 <= value <= 255 for value in classes):
                raise ValueError("请选择不重复的 0–255 DSM 分类代码。")
            parameters.update(classifications=classes or None, resolution=raw["dsm_resolution"])
        return parameters

    def _on_airborne_completed(self, result: dict) -> None:
        try:
            summary = result["summary"]
            output = result.get("output")
            if self.project_path is not None and output is None:
                target = self.project_path.parent / "outputs" / f"airborne_{self._task_record['id']}.json"
                with target.open("x", encoding="utf-8") as file:
                    json.dump(summary, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                output = str(target)
            self._task_record["output"] = output
            self._task_record["result"] = summary
            self.airborne_panel.result.setPlainText(json.dumps(summary, ensure_ascii=False, indent=2))
        except Exception as error:
            self._on_airborne_failed(f"结果记录失败：{error}")
            return
        name = self._task_record["name"]
        partial = bool(summary.get("failed_tiles"))
        self._finish_task("部分失败" if partial else "已完成")
        self._append_log(f"{name}{'部分失败' if partial else '完成'}；成果：{output or '参数面板中的结果'}",
                         logging.WARNING if partial else logging.INFO)
        if result.get("cancel_after_output"):
            self._append_log("取消请求到达时成果已写完，保留已完成结果。", logging.WARNING)
        if result["kind"] in {"dtm", "chm", "dsm", "height_filter", "forest_mask", "ground_correct", "batch_dtm", "batch_chm"}:
            self.open_layer(result["output"])
        elif result["kind"] in {"filter", "ground", "normalize", "merge", "crop"} and summary.get("selected_count", summary.get("output_count", 1)) > 0:
            if self.cloud_widget.clouds:
                self._append_log("点云成果已保存；三维视图已有点云，请核对坐标系后通过“导入 LAS/LAZ”查看。")
            else:
                self.open_point_cloud(result["output"])

    def _on_airborne_failed(self, message: str) -> None:
        name = self._task_record["name"]
        self._task_record["error"] = message
        self.airborne_panel.result.setPlainText(f"失败：{message}")
        self._finish_task("失败")
        self._append_log(f"{name}失败：{message}", logging.ERROR)

    def _on_airborne_cancelled(self) -> None:
        name = self._task_record["name"]
        self.airborne_panel.result.setPlainText("已取消；没有保存新的成果。")
        self._finish_task("已取消")
        self._append_log(f"{name}已取消。")

    def _choose_statistics_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择待统计点云", "", "点云文件 (*.las *.laz)"
        )
        if path:
            self.start_point_cloud_statistics(path)

    def start_point_cloud_statistics(self, path: str) -> None:
        if self._task is not None:
            QMessageBox.information(self, "任务运行中", "当前已有点云统计任务。")
            return
        record = {
            "id": uuid4().hex,
            "name": "点云基础统计",
            "source_path": str(Path(path).resolve()),
            "parameters": {"chunk_size": 100_000, "use_display_sample": False},
            "app_version": APP_VERSION,
            "status": "运行中", "progress": 0,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "output": None,
        }
        self.project_data["processing_history"].append(record)
        self._task_record = record
        self._task_item = QTreeWidgetItem(self.task_tree, [
            f"点云基础统计：{Path(path).name}", "运行中", "0%",
        ])
        self.task_progress.setValue(0)
        self.cancel_task_button.setEnabled(True)
        self.bottom_tabs.setCurrentIndex(1)
        self._task = PointCloudStatisticsTask(path)
        self._task.signals.progress.connect(self._on_task_progress)
        self._task.signals.completed.connect(self._on_task_completed)
        self._task.signals.failed.connect(self._on_task_failed)
        self._task.signals.cancelled.connect(self._on_task_cancelled)
        self._append_log(f"开始完整点云统计：{path}")
        self._mark_dirty()
        self._pool.start(self._task)

    def _on_task_progress(self, value: int) -> None:
        self.task_progress.setValue(value)
        self._task_item.setText(2, f"{value}%")
        self._task_record["progress"] = value

    def _cancel_task(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task_item.setText(1, "取消中")
            self.cancel_task_button.setEnabled(False)
            self._append_log("已请求取消；将在可取消的处理阶段停止。")

    def _on_task_completed(self, result: dict) -> None:
        try:
            if self.project_path is not None:
                output = self.project_path.parent / "outputs" / f"stats_{self._task_record['id']}.json"
                with output.open("x", encoding="utf-8") as file:
                    json.dump(result, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                self._task_record["output"] = str(output)
            self._task_record["result"] = result
        except Exception as error:
            self._on_task_failed(f"统计已完成，但结果文件保存失败：{error}")
            return
        self._finish_task("已完成")
        self._append_log(
            f"统计完成：{result['point_count']:,} 点；XYZ 均值 {result['xyz_mean']}"
        )
        self.terminal.appendPlainText(json.dumps(result, ensure_ascii=False, indent=2))

    def _on_task_failed(self, message: str) -> None:
        self._task_record["error"] = message
        self._finish_task("失败")
        self._append_log(f"点云统计失败：{message}", logging.ERROR)

    def _on_task_cancelled(self) -> None:
        self._finish_task("已取消")
        self._append_log("点云统计已取消，没有保存统计结果。")

    def _finish_task(self, status: str) -> None:
        self._task_record["status"] = status
        self._task_record["ended_at"] = datetime.now(timezone.utc).isoformat()
        self._task_item.setText(1, status)
        self.cancel_task_button.setEnabled(False)
        self._task = None
        self._mark_dirty()
        if self.project_path is not None:
            self.save_current_project()

    def _choose_layer_file(self, kind: str) -> None:
        if kind == "raster":
            file_filter = "GeoTIFF (*.tif *.tiff)"
            title = "选择 GeoTIFF"
        else:
            file_filter = "矢量数据 (*.shp *.geojson *.json *.gpkg)"
            title = "选择矢量文件"
        path, _ = QFileDialog.getOpenFileName(self, title, "", file_filter)
        if path:
            self.open_layer(path)

    def _choose_point_cloud_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 LAS/LAZ 点云", "", "点云文件 (*.las *.laz)"
        )
        if path:
            self.open_point_cloud(path)

    def _choose_spaceborne_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "导入星载 LiDAR", "", "HDF5 (*.h5 *.hdf5)")
        if not path:
            return
        name = Path(path).name.upper()
        if "ATL03" in name:
            self.open_atl03(path)
        elif "GEDI01_B" in name or "GEDI" in name:
            self.open_gedi_l1b(path)
        else:
            QMessageBox.warning(
                self, "无法识别产品",
                "当前已实现的星载导入仅支持文件名可识别的 ATL03 或 GEDI L1B 产品。",
            )

    def _choose_atl03_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 ATL03 文件", "", "HDF5 (*.h5)")
        if path:
            self.open_atl03(path)

    def _choose_gedi_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 GEDI L1B 文件", "", "HDF5 (*.h5)")
        if path:
            self.open_gedi_l1b(path)

    def _start_science(self, kind: str, path: str, beam: str = "", shot_index: int = 0) -> None:
        if self._science_worker is not None:
            self._science_next = (kind, path, beam, shot_index)
            self.statusBar().showMessage("已记录最新选择，当前读取完成后更新视图。", 4000)
            return
        category = "atl03" if "atl03" in kind else "gedi"
        self._science_worker = ScienceWorker(
            kind, path, beam, shot_index, self._science_epoch[category], self
        )
        self._science_worker.loaded.connect(self._science_loaded)
        self._science_worker.failed.connect(self._show_layer_error)
        self._science_worker.finished.connect(self._science_finished)
        self.statusBar().showMessage(f"正在只读读取：{Path(path).name}")
        self._science_worker.start()

    def open_atl03(self, path: str) -> None:
        self._start_science("inspect_atl03", path)

    def open_gedi_l1b(self, path: str) -> None:
        self._start_science("inspect_gedi", path)

    def _load_atl03_beam(self, beam: str) -> None:
        if self.photon_widget.path:
            self._start_science("atl03", self.photon_widget.path, beam)

    def _load_gedi_shot(self, beam: str, shot_index: int) -> None:
        if self.waveform_widget.path:
            self._start_science("gedi", self.waveform_widget.path, beam, shot_index)

    def _science_loaded(self, kind: str, result: object) -> None:
        category = "atl03" if "atl03" in kind else "gedi"
        if self._science_worker.epoch != self._science_epoch[category]:
            return
        if kind == "inspect_atl03":
            self.photon_widget.set_beams(self._science_worker.path, result)
            beam = self._restore_current.get("beam") if self._restoring and self._restore_current else None
            beam = beam if beam in dict(result) else result[0][0]
            self.photon_widget.beam_combo.blockSignals(True)
            self.photon_widget.beam_combo.setCurrentIndex([name for name, _ in result].index(beam))
            self.photon_widget.beam_combo.blockSignals(False)
            self._science_next = ("atl03", self._science_worker.path, beam, 0)
        elif kind == "inspect_gedi":
            self.waveform_widget.set_beams(self._science_worker.path, result)
            restored = self._restore_current if self._restoring else None
            beam = restored.get("beam") if restored else None
            beam = beam if beam in dict(result) else result[0][0]
            shot = restored.get("shot_index", 0) if restored else 0
            self.waveform_widget.beam_combo.blockSignals(True)
            self.waveform_widget.beam_combo.setCurrentIndex([name for name, _ in result].index(beam))
            self.waveform_widget.beam_combo.blockSignals(False)
            self.waveform_widget.shot_spin.blockSignals(True)
            self.waveform_widget.shot_spin.setMaximum(dict(result)[beam] - 1)
            self.waveform_widget.shot_spin.setValue(shot)
            self.waveform_widget.shot_spin.blockSignals(False)
            self._science_next = ("gedi", self._science_worker.path, beam, shot)
        elif isinstance(result, PhotonProfile):
            self.photon_widget.show_profile(result)
            self.statistics_widget.show_photon_statistics(result)
            self._upsert_chart_layer("atl03", result.path, result.beam)
            self.view_tabs.setCurrentWidget(self.photon_widget)
            self.statusBar().showMessage(f"已显示 {result.beam} 的 {len(result.height_m):,} 个有效光子", 8000)
        elif isinstance(result, GediWaveform):
            self.waveform_widget.show_waveform(result)
            self._upsert_chart_layer("gedi", result.path, result.beam)
            self.view_tabs.setCurrentWidget(self.waveform_widget)
            self.statusBar().showMessage(f"已显示 {result.beam} 的足印 {result.shot_number}", 8000)

    def _clear_photon(self) -> None:
        self._science_epoch["atl03"] += 1
        if self._science_next and "atl03" in self._science_next[0]:
            self._science_next = None
        self.statistics_widget.clear_view()
        self._remove_chart_layer("atl03")
        self.statusBar().showMessage("已清空光子剖面和关联统计图。", 4000)

    def _clear_waveform(self) -> None:
        self._science_epoch["gedi"] += 1
        if self._science_next and "gedi" in self._science_next[0]:
            self._science_next = None
        self._remove_chart_layer("gedi")
        self.statusBar().showMessage("已清空 GEDI 波形视图。", 4000)

    def _science_finished(self) -> None:
        self._science_worker = None
        if self._science_next is not None:
            args = self._science_next
            self._science_next = None
            self._start_science(*args)
            return
        if self._restoring and self._restore_current is not None:
            self._restore_current = None
            QTimer.singleShot(0, self._restore_next)

    def open_point_cloud(
        self, path: str, max_points: int | None = None,
        crs_override: str | None = None, crs_label: str | None = None,
        vertical_reference: str | None = None,
    ) -> None:
        if self._cloud_worker is not None or self._worker is not None:
            QMessageBox.information(self, "正在读取", "请等待当前数据读取完成。")
            return
        key = self._cloud_crs_key(path)
        self._cloud_worker = PointCloudWorker(
            path,
            max_points or self.cloud_widget.current_limit(),
            crs_override or self.settings.value(f"cloud_crs/{key}/definition"),
            crs_label or self.settings.value(f"cloud_crs/{key}/label"),
            vertical_reference or self.settings.value(f"cloud_crs/{key}/vertical"),
            self,
        )
        self._cloud_worker.loaded.connect(self._add_loaded_cloud)
        self._cloud_worker.failed.connect(self._show_layer_error)
        self._cloud_worker.finished.connect(self._cloud_worker_finished)
        self.statusBar().showMessage(f"正在只读分块读取：{Path(path).name}")
        self._cloud_worker.start()

    @staticmethod
    def _cloud_crs_key(path: str) -> str:
        normalized = str(Path(path).resolve()).casefold().encode("utf-8")
        return sha256(normalized).hexdigest()

    def set_cloud_crs_override(
        self, path: str, definition: str, label: str, vertical: str
    ) -> None:
        """保存研究者提供的外部说明，不修改 LAS/LAZ 文件头。"""
        parsed = CRS.from_user_input(definition).to_string()
        for preview in self.cloud_widget.clouds:
            if preview.path.resolve() == Path(path).resolve():
                self.cloud_widget.set_current_crs(parsed, label, vertical)
                self._update_view_status()
                break
        key = self._cloud_crs_key(path)
        self.settings.setValue(f"cloud_crs/{key}/definition", parsed)
        self.settings.setValue(f"cloud_crs/{key}/label", label)
        self.settings.setValue(f"cloud_crs/{key}/vertical", vertical)
        self._mark_dirty()

    def _choose_cloud_crs(self) -> None:
        if len(self.cloud_widget.clouds) != 1:
            QMessageBox.information(self, "源坐标系", "请先单独导入一份点云。")
            return
        preview = self.cloud_widget.clouds[0]
        if preview.source_crs is not None:
            QMessageBox.information(self, "源坐标系", "该文件头已有坐标系信息。")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("为当前点云指定外部坐标系")
        form = QFormLayout(dialog)
        definition = QLineEdit(preview.crs_override or "")
        definition.setPlaceholderText("EPSG 编号、WKT 或 PROJ 字符串")
        label = QLineEdit(preview.crs_label or "")
        label.setPlaceholderText("便于识别的名称")
        vertical = QLineEdit(preview.vertical_reference or "")
        vertical.setPlaceholderText("例如 WGS84 椭球高")
        form.addRow("水平坐标系", definition)
        form.addRow("显示名称", label)
        form.addRow("高程基准", vertical)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.set_cloud_crs_override(
                str(preview.path), definition.text(), label.text(), vertical.text()
            )
        except Exception as error:
            QMessageBox.warning(self, "坐标系无效", str(error))

    def _cloud_worker_finished(self) -> None:
        self._cloud_worker = None
        if self._restoring and self._restore_current is not None:
            self._restore_current = None
            QTimer.singleShot(0, self._restore_next)

    def _add_loaded_cloud(self, preview: PointCloudPreview, read_seconds: float) -> None:
        try:
            self.view_tabs.setCurrentWidget(self.cloud_widget)
            started = perf_counter()
            error = self.cloud_widget.add_cloud(preview)
            render_seconds = perf_counter() - started
        except Exception as exception:
            self._show_layer_error(str(exception))
            return
        if preview.source_crs is None and preview.crs_override:
            crs_note = "；坐标系来自外部说明，未写入源文件"
        elif preview.source_crs is None:
            crs_note = "；源文件未写入坐标系"
        else:
            crs_note = ""
        self.statusBar().showMessage(
            f"已显示 {preview.display_count:,}/{preview.source_count:,} 点"
            f"（读取 {read_seconds:.2f}s，加入视图 {render_seconds:.2f}s）"
            f"；坐标恢复最大误差 {error:.3g}{crs_note}",
            12000,
        )
        self._update_view_status()
        layer_id = uuid4().hex
        self._cloud_ids.append(layer_id)
        visible = self._restore_current.get("visible", True) if self._restoring and self._restore_current else True
        self._layers[layer_id] = {"kind": "cloud", "path": str(preview.path.resolve()), "visible": visible}
        item = QTreeWidgetItem([preview.path.name, "点云"])
        item.setData(0, Qt.UserRole, layer_id)
        self.layer_tree.addTopLevelItem(item)
        item.setCheckState(0, Qt.Checked if visible else Qt.Unchecked)
        self.cloud_widget.set_cloud_visible(len(self._cloud_ids) - 1, visible)
        self._mark_dirty()

    def open_layer(self, path: str) -> None:
        """从文件路径导入一个图层，供文件对话框与测试共用。"""
        suffix = Path(path).suffix.lower()
        if suffix in (".tif", ".tiff"):
            kind = "raster"
        elif suffix in (".shp", ".geojson", ".json", ".gpkg"):
            kind = "vector"
        else:
            QMessageBox.warning(self, "不支持的格式", f"暂不支持该文件格式：{suffix}")
            return
        if self._worker is not None or self._cloud_worker is not None:
            QMessageBox.information(self, "正在读取", "请等待当前图层读取完成。")
            return
        rendering = (self._restore_current.get("rendering")
                     if kind == "raster" and self._restoring and self._restore_current else None)
        self._worker = LayerWorker(kind, path, rendering, self)
        self._worker.loaded.connect(self._add_loaded_layer)
        self._worker.failed.connect(self._show_layer_error)
        self._worker.finished.connect(self._worker_finished)
        self.statusBar().showMessage(f"正在只读加载：{Path(path).name}")
        self._worker.start()

    def _worker_finished(self) -> None:
        self._worker = None
        if self._restoring and self._restore_current is not None:
            self._restore_current = None
            QTimer.singleShot(0, self._restore_next)

    def _show_layer_error(self, message: str) -> None:
        self.statusBar().showMessage("数据导入失败")
        self._append_log(f"数据导入失败：{message}", logging.ERROR)
        QMessageBox.warning(self, "数据导入失败", message)

    def _add_loaded_layer(self, result: dict) -> None:
        layer_id = uuid4().hex
        restored = self._restore_current if self._restoring else None
        color = restored.get("color", "#0c74a6") if restored else "#0c74a6"
        try:
            if result["kind"] == "raster":
                self.map_widget.add_raster(layer_id, result["rgba"], result["extent"])
                layer_type = "栅格"
                details = f"原始尺寸：{result['source_size']}；显示预览：{result['preview_size']}"
            else:
                self.map_widget.add_vector(layer_id, result["geojson"], color)
                layer_type = "矢量"
                details = f"要素数：{result['feature_count']}"
        except Exception as error:
            self._show_layer_error(str(error))
            return

        record = {
            "kind": result["kind"], "path": str(Path(self._worker.path).resolve()),
            "source_crs": result["source_crs"], "color": color,
            "opacity": restored.get("opacity", 100) if restored else 100,
            "visible": restored.get("visible", True) if restored else True,
        }
        if result["kind"] == "raster":
            record.update({
                "rendering": result["rendering"],
                "_raster_statistics": result["statistics"],
                "_colorbar_colors": result["colorbar_colors"],
                "_band_count": result["band_count"],
                "_dtype": result["dtype"],
            })
        self._layers[layer_id] = record
        item = QTreeWidgetItem([result["name"], layer_type])
        item.setData(0, Qt.UserRole, layer_id)
        item.setToolTip(0, f"源坐标系：{result['source_crs']}\n{details}")
        position = self.layer_tree.topLevelItemCount() if restored else 0
        self.layer_tree.insertTopLevelItem(position, item)
        item.setCheckState(0, Qt.Checked if self._layers[layer_id]["visible"] else Qt.Unchecked)
        self.layer_tree.setCurrentItem(item)
        self.map_widget.call("setOpacity", layer_id, self._layers[layer_id]["opacity"] / 100)
        self.map_widget.call("setVisible", layer_id, self._layers[layer_id]["visible"])
        self._sync_layer_order()
        self.view_tabs.setCurrentWidget(self.map_widget)
        self.statusBar().showMessage(f"已加载 {result['name']}；源坐标系：{result['source_crs']}", 8000)
        self._update_colorbar()
        self._mark_dirty()

    def _selected_layer(self):
        item = self.layer_tree.currentItem()
        if item is None:
            return None, None
        return item, item.data(0, Qt.UserRole)

    def _upsert_chart_layer(self, kind: str, path: Path, beam: str) -> None:
        layer_id = self._chart_ids[kind]
        if layer_id is None:
            layer_id = uuid4().hex
            self._chart_ids[kind] = layer_id
            item = QTreeWidgetItem([path.name, "ATL03" if kind == "atl03" else "GEDI L1B"])
            item.setData(0, Qt.UserRole, layer_id)
            self.layer_tree.addTopLevelItem(item)
        else:
            item = self._item_for_layer(layer_id)
            item.setText(0, path.name)
        item.setToolTip(0, f"{path}\n当前光束：{beam}")
        self._layers[layer_id] = {"kind": kind, "path": str(path.resolve())}
        self._mark_dirty()

    def _item_for_layer(self, layer_id: str):
        for index in range(self.layer_tree.topLevelItemCount()):
            item = self.layer_tree.topLevelItem(index)
            if item.data(0, Qt.UserRole) == layer_id:
                return item
        return None

    def _remove_chart_layer(self, kind: str) -> None:
        layer_id = self._chart_ids[kind]
        if layer_id is None:
            return
        item = self._item_for_layer(layer_id)
        if item is not None:
            self.layer_tree.takeTopLevelItem(self.layer_tree.indexOfTopLevelItem(item))
        self._layers.pop(layer_id, None)
        self._chart_ids[kind] = None
        self._mark_dirty()

    def _clear_cloud_layers(self) -> None:
        for layer_id in self._cloud_ids:
            item = self._item_for_layer(layer_id)
            if item is not None:
                self.layer_tree.takeTopLevelItem(self.layer_tree.indexOfTopLevelItem(item))
            self._layers.pop(layer_id, None)
        self._cloud_ids.clear()
        self._mark_dirty()

    def _update_layer_controls(self) -> None:
        _, layer_id = self._selected_layer()
        enabled = layer_id in self._layers
        kind = self._layers[layer_id]["kind"] if enabled else None
        map_layer = kind in ("raster", "vector")
        for button in (self.layer_up, self.layer_down):
            button.setEnabled(map_layer)
        self.layer_remove.setEnabled(enabled)
        self.opacity_slider.setEnabled(map_layer)
        self.layer_color.setEnabled(kind == "vector")
        self.raster_render.setEnabled(
            kind == "raster" and self._layers[layer_id].get("_band_count") == 1
            and self._raster_worker is None
        )
        if map_layer:
            self.opacity_slider.blockSignals(True)
            self.opacity_slider.setValue(self._layers[layer_id]["opacity"])
            self.opacity_slider.blockSignals(False)
        self._update_colorbar()

    def _layer_visibility_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if column == 0:
            layer_id = item.data(0, Qt.UserRole)
            record = self._layers.get(layer_id)
            if record is None:
                return
            visible = item.checkState(0) == Qt.Checked
            record["visible"] = visible
            if record["kind"] in ("raster", "vector"):
                self.map_widget.call("setVisible", layer_id, visible)
            elif record["kind"] == "cloud":
                self.cloud_widget.set_cloud_visible(self._cloud_ids.index(layer_id), visible)
            self._update_colorbar()
            self._mark_dirty()

    def _change_opacity(self, value: int) -> None:
        _, layer_id = self._selected_layer()
        if layer_id in self._layers and self._layers[layer_id]["kind"] in ("raster", "vector"):
            self._layers[layer_id]["opacity"] = value
            self.map_widget.call("setOpacity", layer_id, value / 100)
            self._mark_dirty()

    def _choose_vector_color(self) -> None:
        _, layer_id = self._selected_layer()
        if layer_id not in self._layers:
            return
        from PySide6.QtGui import QColor
        color = QColorDialog.getColor(QColor(self._layers[layer_id]["color"]), self)
        if color.isValid():
            self._layers[layer_id]["color"] = color.name()
            self.map_widget.call("setColor", layer_id, color.name())
            self._mark_dirty()

    def _show_layer_context_menu(self, position) -> None:
        item = self.layer_tree.itemAt(position)
        if item is None:
            return
        self.layer_tree.setCurrentItem(item)
        layer_id = item.data(0, Qt.UserRole)
        record = self._layers.get(layer_id, {})
        if record.get("kind") != "raster":
            return
        menu = QMenu(self.layer_tree)
        action = menu.addAction("栅格渲染设置…")
        action.setEnabled(record.get("_band_count") == 1 and self._raster_worker is None)
        action.triggered.connect(self._open_raster_rendering)
        menu.exec(self.layer_tree.viewport().mapToGlobal(position))

    def _open_raster_rendering(self) -> None:
        _, layer_id = self._selected_layer()
        record = self._layers.get(layer_id)
        if not record or record.get("kind") != "raster":
            return
        if record.get("_band_count") != 1:
            QMessageBox.information(self, "暂不支持", "当前设置仅支持单波段数值型 GeoTIFF。")
            return
        if self._raster_worker is not None:
            QMessageBox.information(self, "正在渲染", "请等待当前栅格显示更新完成。")
            return
        dialog = RasterRenderDialog(
            record["rendering"], record["_raster_statistics"], self,
        )
        dialog.legend_format_changed.connect(
            lambda decimals, scientific: self._preview_colorbar_format(
                layer_id, decimals, scientific,
            )
        )
        if dialog.exec() != QDialog.Accepted:
            self._update_colorbar()
            return
        settings = dialog.rendering()
        current = record["rendering"]
        render_changed = any(
            settings[key] != current.get(key)
            for key in ("colormap", "reversed", "stretch")
        )
        if settings["stretch"] == "percentile":
            render_changed = render_changed or any(
                settings[key] != current.get(key)
                for key in ("percentile_low", "percentile_high")
            )
        elif settings["stretch"] == "manual":
            render_changed = render_changed or any(
                settings[key] != current.get(key)
                for key in ("manual_minimum", "manual_maximum")
            )
        if not render_changed:
            settings["display_minimum"] = record["rendering"]["display_minimum"]
            settings["display_maximum"] = record["rendering"]["display_maximum"]
            record["rendering"] = settings
            self._update_colorbar()
            self._mark_dirty()
            self.statusBar().showMessage("栅格图例设置已更新", 5000)
            return
        self._raster_worker = RasterRenderWorker(
            layer_id, record["path"], settings,
            record["_raster_statistics"], self,
        )
        self._raster_worker.loaded.connect(self._raster_rendered)
        self._raster_worker.failed.connect(self._raster_render_failed)
        self._raster_worker.finished.connect(self._raster_render_finished)
        self.raster_render.setEnabled(False)
        self.statusBar().showMessage("正在更新栅格显示…")
        self._raster_worker.start()

    def _raster_rendered(self, layer_id: str, result: dict) -> None:
        record = self._layers.get(layer_id)
        if record is None:
            return
        self.map_widget.update_raster(layer_id, result["rgba"], result["extent"])
        record["rendering"] = result["rendering"]
        record["_raster_statistics"] = result["statistics"]
        record["_colorbar_colors"] = result["colorbar_colors"]
        self._update_colorbar()
        low = result["rendering"]["display_minimum"]
        high = result["rendering"]["display_maximum"]
        self._append_log(
            f"栅格显示已更新：{Path(record['path']).name}；"
            f"{result['rendering']['colormap']}；范围 {low:.6g}–{high:.6g}"
        )
        self.statusBar().showMessage("栅格显示已更新", 5000)
        self._mark_dirty()

    def _raster_render_failed(self, _layer_id: str, message: str) -> None:
        self._append_log(f"栅格显示更新失败：{message}", logging.ERROR)
        QMessageBox.warning(self, "栅格渲染失败", message)

    def _raster_render_finished(self) -> None:
        self._raster_worker = None
        self._update_layer_controls()

    def _colorbar_payload(self, record: dict, decimal_places: int | None = None,
                          scientific_notation: bool | None = None) -> dict:
        rendering = record["rendering"]
        decimals = (rendering.get("legend_decimal_places", 2)
                    if decimal_places is None else decimal_places)
        scientific = (rendering.get("legend_scientific_notation", False)
                      if scientific_notation is None else scientific_notation)
        minimum = rendering["display_minimum"]
        maximum = rendering["display_maximum"]
        return {
            "title": rendering.get("colorbar_title", ""),
            "unit": rendering.get("colorbar_unit", ""),
            "minimum": minimum,
            "maximum": maximum,
            "minimumLabel": format_legend_value(minimum, decimals, scientific),
            "maximumLabel": format_legend_value(maximum, decimals, scientific),
            "colors": record["_colorbar_colors"],
        }

    def _preview_colorbar_format(self, layer_id: str, decimal_places: int,
                                 scientific_notation: bool) -> None:
        record = self._layers.get(layer_id, {})
        if (record.get("kind") == "raster" and record.get("visible")
                and record.get("rendering", {}).get("colorbar_visible")):
            self.map_widget.set_colorbar(self._colorbar_payload(
                record, decimal_places, scientific_notation,
            ))

    def _update_colorbar(self) -> None:
        """只展示当前选中或最上方可见栅格的一个 Colorbar。"""
        candidates = []
        _, selected_id = self._selected_layer()
        selected = self._layers.get(selected_id, {})
        if (selected.get("kind") == "raster" and selected.get("visible")
                and selected.get("_band_count") == 1):
            if not selected.get("rendering", {}).get("colorbar_visible"):
                self.map_widget.set_colorbar(None)
                return
            candidates.append(selected_id)
        candidates.extend(
            self.layer_tree.topLevelItem(index).data(0, Qt.UserRole)
            for index in range(self.layer_tree.topLevelItemCount())
        )
        seen = set()
        for layer_id in candidates:
            if layer_id in seen:
                continue
            seen.add(layer_id)
            record = self._layers.get(layer_id, {})
            rendering = record.get("rendering", {})
            if (record.get("kind") != "raster" or not record.get("visible")
                    or record.get("_band_count") != 1
                    or not rendering.get("colorbar_visible")):
                continue
            self.map_widget.set_colorbar(self._colorbar_payload(record))
            return
        self.map_widget.set_colorbar(None)

    def _move_layer(self, offset: int) -> None:
        item, _ = self._selected_layer()
        if item is None:
            return
        index = self.layer_tree.indexOfTopLevelItem(item)
        new_index = index + offset
        if new_index < 0 or new_index >= self.layer_tree.topLevelItemCount():
            return
        self.layer_tree.takeTopLevelItem(index)
        self.layer_tree.insertTopLevelItem(new_index, item)
        self.layer_tree.setCurrentItem(item)
        self._sync_layer_order()
        self._mark_dirty()

    def _sync_layer_order(self) -> None:
        ids = [
            self.layer_tree.topLevelItem(index).data(0, Qt.UserRole)
            for index in range(self.layer_tree.topLevelItemCount())
            if self._layers.get(self.layer_tree.topLevelItem(index).data(0, Qt.UserRole), {}).get("kind")
            in ("raster", "vector")
        ]
        self.map_widget.call("setOrder", ids)

    def _remove_selected_layer(self) -> None:
        item, layer_id = self._selected_layer()
        if item is None:
            return
        kind = self._layers[layer_id]["kind"]
        if kind in ("raster", "vector"):
            self.map_widget.call("remove", layer_id)
            self._layers.pop(layer_id, None)
            self.layer_tree.takeTopLevelItem(self.layer_tree.indexOfTopLevelItem(item))
            self._sync_layer_order()
        elif kind == "cloud":
            index = self._cloud_ids.index(layer_id)
            self._cloud_ids.pop(index)
            self._layers.pop(layer_id, None)
            self.layer_tree.takeTopLevelItem(self.layer_tree.indexOfTopLevelItem(item))
            self.cloud_widget.remove_cloud(index)
        else:
            (self.photon_widget if kind == "atl03" else self.waveform_widget).clear_view()
        self._update_layer_controls()
        self._update_colorbar()
        self._mark_dirty()

    def _zoom_to_selected(self) -> None:
        _, layer_id = self._selected_layer()
        if layer_id in self._layers and self._layers[layer_id]["kind"] in ("raster", "vector"):
            self.map_widget.call("zoomTo", layer_id)

    def _activate_selected_layer(self) -> None:
        _, layer_id = self._selected_layer()
        if layer_id not in self._layers:
            return
        kind = self._layers[layer_id]["kind"]
        if kind in ("raster", "vector"):
            self.view_tabs.setCurrentWidget(self.map_widget)
            self._zoom_to_selected()
        elif kind == "cloud":
            self.view_tabs.setCurrentWidget(self.cloud_widget)
            self.cloud_widget.reset_camera()
        elif kind == "atl03":
            self.view_tabs.setCurrentWidget(self.photon_widget)
            self.photon_widget.reset_view()
        elif kind == "gedi":
            self.view_tabs.setCurrentWidget(self.waveform_widget)
            self.waveform_widget.reset_view()

    def _set_fullscreen(self, enabled: bool) -> None:
        if enabled:
            self.showFullScreen()
        else:
            self.showNormal()
        self.exit_fullscreen_action.setEnabled(enabled)

    def _apply_default_layout(self) -> None:
        # 固定初始位置；各面板之后仍可拖动、隐藏和恢复。
        for dock in (
            self.project_dock, self.tools_dock,
            self.parameters_dock, self.bottom_dock,
        ):
            dock.setFloating(False)
            self.removeDockWidget(dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.project_dock)
        self.splitDockWidget(self.project_dock, self.tools_dock, Qt.Vertical)
        self.addDockWidget(Qt.RightDockWidgetArea, self.parameters_dock)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.bottom_dock)
        self.resizeDocks(
            [self.project_dock, self.tools_dock], [300, 270], Qt.Vertical
        )
        self.resizeDocks(
            [self.project_dock, self.parameters_dock], [250, 300], Qt.Horizontal
        )
        self.resizeDocks([self.bottom_dock], [170], Qt.Vertical)
        for dock in (
            self.project_dock, self.tools_dock,
            self.parameters_dock, self.bottom_dock,
        ):
            dock.show()

    def _restore_layout(self) -> None:
        geometry = self.settings.value("window/geometry")
        state = self.settings.value("window/state")
        if geometry is not None:
            self.restoreGeometry(geometry)
        if state is not None:
            self.restoreState(state)

    def reset_layout(self) -> None:
        self.settings.remove("window/geometry")
        self.settings.remove("window/state")
        self.fullscreen_action.setChecked(False)
        self.showNormal()
        self.resize(1400, 850)
        self._apply_default_layout()
        self.statusBar().showMessage("已恢复默认布局", 3000)

    def _show_about(self) -> None:
        self._create_about_dialog().exec()

    def _create_about_dialog(self) -> QMessageBox:
        dialog = QMessageBox(self)
        dialog.setWindowTitle(f"关于 {APP_NAME}")
        dialog.setWindowIcon(app_icon())
        dialog.setIconPixmap(app_icon().pixmap(64, 64))
        dialog.setText(
            f"{APP_NAME} V{APP_VERSION}\n"
            f"作者：{APP_AUTHOR}\n版权：{APP_COPYRIGHT}\n\n"
            "V0.2.1 菜单、预留窗口及二维地图可视化完善已完成并通过验收。"
        )
        dialog.setStandardButtons(QMessageBox.Ok)
        return dialog

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 事件方法名称
        if (
            self._worker is not None and self._worker.isRunning()
        ) or (
            self._raster_worker is not None and self._raster_worker.isRunning()
        ) or (
            self._cloud_worker is not None and self._cloud_worker.isRunning()
        ) or (
            self._science_worker is not None and self._science_worker.isRunning()
        ) or (
            self._task is not None
        ) or self._restoring:
            QMessageBox.information(self, "正在处理", "请等待当前数据读取或任务结束后再关闭。")
            event.ignore()
            return
        if not self._confirm_leave_project():
            event.ignore()
            return
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("window/state", self.saveState())
        if self._log_handler is not None:
            self._logger.removeHandler(self._log_handler)
            self._log_handler.close()
            self._log_handler = None
        # 先释放 VTK 的渲染回调，再由 Qt 销毁 OpenGL 上下文。
        self.cloud_widget.plotter.close()
        super().closeEvent(event)
