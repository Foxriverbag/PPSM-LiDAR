"""单波段数值栅格的可视化设置窗口。"""

import math

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QSpinBox, QVBoxLayout, QWidget,
)

from data.map_data import RASTER_COLORMAPS


STRETCH_METHODS = (
    ("自动最小值–最大值", "automatic"),
    ("百分位拉伸", "percentile"),
    ("手动范围", "manual"),
)


class RasterRenderDialog(QDialog):
    """编辑显示参数；不修改源栅格或科学计算结果。"""

    legend_format_changed = Signal(int, bool)

    def __init__(self, rendering: dict, statistics: dict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("栅格渲染设置")
        self.setMinimumWidth(430)
        self._statistics = statistics
        layout = QVBoxLayout(self)

        render_group = QGroupBox("渲染方式")
        render_form = QFormLayout(render_group)
        self.colormap = QComboBox()
        self.colormap.addItems(RASTER_COLORMAPS)
        self.colormap.setCurrentText(rendering.get("colormap", "Gray"))
        self.reversed = QCheckBox("反转色带")
        self.reversed.setChecked(bool(rendering.get("reversed", False)))
        self.stretch = QComboBox()
        for label, value in STRETCH_METHODS:
            self.stretch.addItem(label, value)
        method = rendering.get("stretch", "automatic")
        self.stretch.setCurrentIndex(max(0, self.stretch.findData(method)))
        render_form.addRow("色带", self.colormap)
        render_form.addRow("", self.reversed)
        render_form.addRow("显示范围", self.stretch)

        percentile_widget = QWidget()
        percentile_layout = QHBoxLayout(percentile_widget)
        percentile_layout.setContentsMargins(0, 0, 0, 0)
        self.percentile_low = self._spin(0, 100, 2)
        self.percentile_high = self._spin(0, 100, 98)
        self.percentile_low.setValue(float(rendering.get("percentile_low", 2)))
        self.percentile_high.setValue(float(rendering.get("percentile_high", 98)))
        percentile_layout.addWidget(QLabel("P"))
        percentile_layout.addWidget(self.percentile_low)
        percentile_layout.addWidget(QLabel("– P"))
        percentile_layout.addWidget(self.percentile_high)
        render_form.addRow("百分位", percentile_widget)

        manual_widget = QWidget()
        manual_layout = QHBoxLayout(manual_widget)
        manual_layout.setContentsMargins(0, 0, 0, 0)
        minimum = float(statistics["minimum"])
        maximum = float(statistics["maximum"])
        self.manual_minimum = self._spin(-1e30, 1e30, minimum, 6)
        self.manual_maximum = self._spin(-1e30, 1e30, maximum, 6)
        if rendering.get("manual_minimum") is not None:
            self.manual_minimum.setValue(float(rendering["manual_minimum"]))
        if rendering.get("manual_maximum") is not None:
            self.manual_maximum.setValue(float(rendering["manual_maximum"]))
        manual_layout.addWidget(self.manual_minimum)
        manual_layout.addWidget(QLabel("至"))
        manual_layout.addWidget(self.manual_maximum)
        render_form.addRow("手动范围", manual_widget)
        self.source_range = QLabel(f"有效像元范围：{minimum:.6g} – {maximum:.6g}")
        self.source_range.setWordWrap(True)
        render_form.addRow("源数据", self.source_range)
        layout.addWidget(render_group)

        legend_group = QGroupBox("Colorbar")
        legend_form = QFormLayout(legend_group)
        self.colorbar_visible = QCheckBox("显示 Colorbar")
        self.colorbar_visible.setChecked(bool(rendering.get("colorbar_visible", True)))
        self.colorbar_title = QLineEdit(str(rendering.get("colorbar_title", "")))
        self.colorbar_unit = QLineEdit(str(rendering.get("colorbar_unit", "")))
        self.legend_decimal_places = QSpinBox()
        self.legend_decimal_places.setRange(0, 8)
        self.legend_decimal_places.setValue(int(rendering.get("legend_decimal_places", 2)))
        self.legend_scientific_notation = QCheckBox("使用科学计数法")
        self.legend_scientific_notation.setChecked(
            bool(rendering.get("legend_scientific_notation", False))
        )
        legend_form.addRow("", self.colorbar_visible)
        legend_form.addRow("标题", self.colorbar_title)
        legend_form.addRow("单位", self.colorbar_unit)
        legend_form.addRow("小数位数", self.legend_decimal_places)
        legend_form.addRow("", self.legend_scientific_notation)
        layout.addWidget(legend_group)

        note = QLabel("设置仅改变二维地图显示，不修改原始 GeoTIFF。")
        note.setStyleSheet("color: #666666;")
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.stretch.currentIndexChanged.connect(self._update_enabled)
        self.colorbar_visible.toggled.connect(self._update_enabled)
        self.legend_decimal_places.valueChanged.connect(self._emit_legend_format)
        self.legend_scientific_notation.toggled.connect(self._emit_legend_format)
        self._update_enabled()

    @staticmethod
    def _spin(minimum: float, maximum: float, value: float, decimals: int = 2):
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setValue(value)
        spin.setKeyboardTracking(False)
        return spin

    def _update_enabled(self) -> None:
        method = self.stretch.currentData()
        for widget in (self.percentile_low, self.percentile_high):
            widget.setEnabled(method == "percentile")
        for widget in (self.manual_minimum, self.manual_maximum):
            widget.setEnabled(method == "manual")
        enabled = self.colorbar_visible.isChecked()
        self.colorbar_title.setEnabled(enabled)
        self.colorbar_unit.setEnabled(enabled)
        self.legend_decimal_places.setEnabled(enabled)
        self.legend_scientific_notation.setEnabled(enabled)

    def _emit_legend_format(self) -> None:
        self.legend_format_changed.emit(
            self.legend_decimal_places.value(),
            self.legend_scientific_notation.isChecked(),
        )

    def _accept_if_valid(self) -> None:
        if self.percentile_low.value() >= self.percentile_high.value():
            QMessageBox.warning(self, "参数无效", "百分位下限必须小于上限。")
            return
        if self.manual_minimum.value() >= self.manual_maximum.value():
            QMessageBox.warning(self, "参数无效", "手动最小值必须小于最大值。")
            return
        if not all(math.isfinite(value) for value in (
            self.manual_minimum.value(), self.manual_maximum.value(),
        )):
            QMessageBox.warning(self, "参数无效", "手动范围必须是有限数值。")
            return
        self.accept()

    def rendering(self) -> dict:
        """返回可以直接写入项目 JSON 的渲染参数。"""
        return {
            "colormap": self.colormap.currentText(),
            "reversed": self.reversed.isChecked(),
            "stretch": self.stretch.currentData(),
            "percentile_low": self.percentile_low.value(),
            "percentile_high": self.percentile_high.value(),
            "manual_minimum": self.manual_minimum.value(),
            "manual_maximum": self.manual_maximum.value(),
            "colorbar_visible": self.colorbar_visible.isChecked(),
            "colorbar_title": self.colorbar_title.text().strip(),
            "colorbar_unit": self.colorbar_unit.text().strip(),
            "legend_decimal_places": self.legend_decimal_places.value(),
            "legend_scientific_notation": self.legend_scientific_notation.isChecked(),
        }
