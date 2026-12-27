"""Step 5 的光子、波形和基础统计图视图。"""

import numpy as np
import pyqtgraph as pg
from matplotlib import font_manager
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from data.spaceborne import GediWaveform, PhotonProfile


class MeterAxis(pg.AxisItem):
    """始终以米显示沿轨坐标，避免自动转换成 Mm。"""

    def tickStrings(self, values, _scale, spacing) -> list[str]:  # noqa: N802
        decimals = 0 if spacing <= 0 or spacing >= 1 else min(6, int(np.ceil(-np.log10(spacing))))
        return [f"{value:,.{decimals}f}" for value in values]


class PhotonWidget(QWidget):
    import_requested = Signal()
    beam_changed = Signal(str)
    cleared = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.profile: PhotonProfile | None = None
        self.path: str | None = None
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        button = QPushButton("导入 ATL03…")
        button.clicked.connect(self.import_requested)
        controls.addWidget(button)
        controls.addWidget(QLabel("光束"))
        self.beam_combo = QComboBox()
        self.beam_combo.currentIndexChanged.connect(self._beam_changed)
        controls.addWidget(self.beam_combo)
        reset_button = QPushButton("定位全部")
        reset_button.clicked.connect(self.reset_view)
        controls.addWidget(reset_button)
        clear_button = QPushButton("清空视图")
        clear_button.clicked.connect(self.clear_view)
        controls.addWidget(clear_button)
        controls.addStretch()
        layout.addLayout(controls)
        self.plot = pg.PlotWidget(background="w", axisItems={"bottom": MeterAxis("bottom")})
        self.plot.setLabel("bottom", "沿轨距离", units="m")
        self.plot.getAxis("bottom").enableAutoSIPrefix(False)
        self.plot.setLabel("left", "WGS84 椭球高", units="m")
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.getPlotItem().hideButtons()
        layout.addWidget(self.plot)
        self.info = QLabel("尚未导入 ATL03。仅显示原始光子，不做分类或滤波。")
        layout.addWidget(self.info)

    def set_beams(self, path: str, beams: list[tuple[str, int]]) -> None:
        self.path = path
        self.beam_combo.blockSignals(True)
        self.beam_combo.clear()
        for name, count in beams:
            self.beam_combo.addItem(f"{name}（{count:,} 光子）", name)
        self.beam_combo.blockSignals(False)

    def current_beam(self) -> str:
        return self.beam_combo.currentData() or ""

    def _beam_changed(self, _index: int) -> None:
        if self.path is not None and self.current_beam():
            self.beam_changed.emit(self.current_beam())

    def show_profile(self, profile: PhotonProfile) -> None:
        self.profile = profile
        self.plot.clear()
        # 仅显示抽样；统计图仍使用本次读取范围的全部有效光子。
        step = max(1, int(np.ceil(len(profile.height_m) / 100_000)))
        self.plot.plot(
            profile.distance_m[::step], profile.height_m[::step],
            pen=None, symbol="o", symbolSize=3,
            symbolBrush=pg.mkBrush("#176b9a"), symbolPen=None,
        )
        self.reset_view()
        self.info.setText(
            f"{profile.path.name} · {profile.beam} · 文件共 {profile.source_count:,} 光子；"
            f"读取前 {profile.loaded_count:,} 个，其中 {profile.invalid_count:,} 个坐标无效未绘制；"
            f"屏幕显示 {len(profile.height_m[::step]):,} 个。"
        )

    def reset_view(self) -> None:
        if self.profile is not None:
            self.plot.getViewBox().autoRange()

    def clear_view(self) -> None:
        self.profile = None
        self.path = None
        self.beam_combo.blockSignals(True)
        self.beam_combo.clear()
        self.beam_combo.blockSignals(False)
        self.plot.clear()
        self.plot.setXRange(0, 1, padding=0)
        self.plot.setYRange(0, 1, padding=0)
        self.info.setText("尚未导入 ATL03。仅显示原始光子，不做分类或滤波。")
        self.cleared.emit()


class WaveformWidget(QWidget):
    import_requested = Signal()
    selection_changed = Signal(str, int)
    cleared = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.waveform: GediWaveform | None = None
        self.path: str | None = None
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        button = QPushButton("导入 GEDI L1B…")
        button.clicked.connect(self.import_requested)
        controls.addWidget(button)
        controls.addWidget(QLabel("波束"))
        self.beam_combo = QComboBox()
        self.beam_combo.currentIndexChanged.connect(self._selection_changed)
        controls.addWidget(self.beam_combo)
        controls.addWidget(QLabel("足印序号"))
        self.shot_spin = QSpinBox()
        self.shot_spin.setMinimum(0)
        self.shot_spin.valueChanged.connect(self._selection_changed)
        controls.addWidget(self.shot_spin)
        reset_button = QPushButton("定位全部")
        reset_button.clicked.connect(self.reset_view)
        controls.addWidget(reset_button)
        clear_button = QPushButton("清空视图")
        clear_button.clicked.connect(self.clear_view)
        controls.addWidget(clear_button)
        controls.addStretch()
        layout.addLayout(controls)
        self.plot = pg.PlotWidget(background="w")
        self.plot.setLabel("bottom", "相对采样时间", units="ns")
        self.plot.getAxis("bottom").enableAutoSIPrefix(False)
        self.plot.setLabel("left", "幅度值")
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.getPlotItem().hideButtons()
        layout.addWidget(self.plot)
        self.info = QLabel("尚未导入 GEDI L1B。显示产品中的校正后接收波形，不做额外处理。")
        layout.addWidget(self.info)

    def set_beams(self, path: str, beams: list[tuple[str, int]]) -> None:
        self.path = path
        self.beam_combo.blockSignals(True)
        self.shot_spin.blockSignals(True)
        self.beam_combo.clear()
        for name, count in beams:
            self.beam_combo.addItem(f"{name}（{count:,} 足印）", (name, count))
        self.beam_combo.blockSignals(False)
        self.shot_spin.setMaximum(max(0, beams[0][1] - 1))
        self.shot_spin.setValue(0)
        self.shot_spin.blockSignals(False)

    def current_beam(self) -> str:
        data = self.beam_combo.currentData()
        return data[0] if data else ""

    def _selection_changed(self, *_args) -> None:
        data = self.beam_combo.currentData()
        if data is None or self.path is None:
            return
        self.shot_spin.blockSignals(True)
        self.shot_spin.setMaximum(max(0, data[1] - 1))
        self.shot_spin.blockSignals(False)
        self.selection_changed.emit(data[0], self.shot_spin.value())

    def show_waveform(self, waveform: GediWaveform) -> None:
        self.waveform = waveform
        self.plot.clear()
        self.plot.plot(waveform.time_ns, waveform.amplitude, pen=pg.mkPen("#176b9a", width=2))
        self.reset_view()
        self.info.setText(
            f"{waveform.path.name} · {waveform.beam} · 第 {waveform.shot_index:,} 个足印"
            f"（shot_number {waveform.shot_number}）· {len(waveform.amplitude):,} 个采样；"
            f"间隔约 {waveform.time_ns[-1] / max(1, len(waveform.time_ns) - 1):.3g} ns。"
        )

    def reset_view(self) -> None:
        if self.waveform is not None:
            self.plot.getViewBox().autoRange()

    def clear_view(self) -> None:
        self.waveform = None
        self.path = None
        self.beam_combo.blockSignals(True)
        self.beam_combo.clear()
        self.beam_combo.blockSignals(False)
        self.shot_spin.blockSignals(True)
        self.shot_spin.setValue(0)
        self.shot_spin.setMaximum(0)
        self.shot_spin.blockSignals(False)
        self.plot.clear()
        self.plot.setXRange(0, 1, padding=0)
        self.plot.setYRange(0, 1, padding=0)
        self.info.setText("尚未导入 GEDI L1B。显示产品中的校正后接收波形，不做额外处理。")
        self.cleared.emit()


class StatisticsWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.profile: PhotonProfile | None = None
        self.figure = Figure(figsize=(7, 5), facecolor="white")
        self.canvas = FigureCanvasQTAgg(self.figure)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.export_svg = QPushButton("导出 SVG…")
        self.export_pdf = QPushButton("导出 PDF…")
        self.export_svg.clicked.connect(lambda: self.export_figure("svg"))
        self.export_pdf.clicked.connect(lambda: self.export_figure("pdf"))
        controls.addWidget(self.export_svg)
        controls.addWidget(self.export_pdf)
        controls.addStretch()
        layout.addLayout(controls)
        layout.addWidget(self.canvas)
        self.info = QLabel("导入 ATL03 后显示本次读取光子的高程分布。")
        layout.addWidget(self.info)
        self._set_export_enabled(False)

    def _set_export_enabled(self, enabled: bool) -> None:
        self.export_svg.setEnabled(enabled)
        self.export_pdf.setEnabled(enabled)

    def show_photon_statistics(self, profile: PhotonProfile) -> None:
        self.profile = profile
        fonts = {font.name for font in font_manager.fontManager.ttflist}
        chinese_font = "SimSun" if "SimSun" in fonts else "DejaVu Sans"
        english_font = "Times New Roman" if "Times New Roman" in fonts else "DejaVu Sans"
        self.figure.clear()
        axes = self.figure.add_subplot(111)
        axes.hist(profile.height_m, bins=50, color="#176b9a", edgecolor="white")
        axes.set_title(f"{profile.beam} 光子高程分布", fontname=chinese_font)
        axes.set_xlabel("WGS84 椭球高 (m)", fontname=chinese_font)
        axes.set_ylabel("光子数", fontname=chinese_font)
        axes.tick_params(labelsize=10)
        for label in axes.get_xticklabels() + axes.get_yticklabels():
            label.set_fontname(english_font)
        axes.grid(axis="y", alpha=0.2)
        self.figure.tight_layout()
        self.canvas.draw_idle()
        self.info.setText(
            f"统计范围：{profile.path.name} · {profile.beam} 的前 {profile.loaded_count:,} 个光子；"
            f"有效 {len(profile.height_m):,} 个，未按屏幕显示数量抽样。50 个等宽高程区间。"
        )
        self._set_export_enabled(True)

    def clear_view(self) -> None:
        self.profile = None
        self.figure.clear()
        self.canvas.draw_idle()
        self.info.setText("导入 ATL03 后显示本次读取光子的高程分布。")
        self._set_export_enabled(False)

    def export_figure(self, fmt: str) -> None:
        if self.profile is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, f"导出 {fmt.upper()} 图表", "", f"{fmt.upper()} (*.{fmt})"
        )
        if not path:
            return
        if not path.lower().endswith(f".{fmt}"):
            path += f".{fmt}"
        from pathlib import Path
        if Path(path).exists() and QMessageBox.question(
            self, "确认覆盖", f"文件已存在，是否覆盖？\n{path}"
        ) != QMessageBox.Yes:
            return
        try:
            self.figure.savefig(path, format=fmt)
        except Exception as error:
            QMessageBox.warning(self, "导出失败", str(error))
        else:
            self.info.setText(f"已导出：{path}")
