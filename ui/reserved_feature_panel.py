"""尚未实现功能的统一参数预留面板。"""

from PySide6.QtWidgets import (
    QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)


class ReservedFeaturePanel(QWidget):
    """显示明确的待开发状态，不注册或执行任何处理任务。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 1)
        self.title.setFont(font)
        layout.addWidget(self.title)

        self.status = QLabel("待开发")
        self.status.setStyleSheet(
            "color: #9a6700; background: #fff4ce; border: 1px solid #e5c365; "
            "padding: 5px; font-weight: bold;"
        )
        layout.addWidget(self.status)

        form = QFormLayout()
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.input_info = QLabel()
        self.input_info.setWordWrap(True)
        self.output_info = QLabel()
        self.output_info.setWordWrap(True)
        self.parameter_info = QLabel("算法与参数待后续开发确认")
        self.parameter_info.setWordWrap(True)
        form.addRow("菜单路径", self.path)
        form.addRow("功能说明", self.description)
        form.addRow("拟输入", self.input_info)
        form.addRow("拟输出", self.output_info)
        form.addRow("参数区域", self.parameter_info)
        layout.addLayout(form)

        self.run_button = QPushButton("运行（待开发）")
        self.run_button.setEnabled(False)
        layout.addWidget(self.run_button)
        layout.addStretch()

    def set_feature(self, path: tuple[str, ...], details: dict) -> None:
        self.title.setText(path[-1])
        self.path.setText(" → ".join(path))
        self.description.setText(details["description"])
        self.input_info.setText(details["input"])
        self.output_info.setText(details["output"])
        self.parameter_info.setText(details.get("parameters", "算法与参数待后续开发确认"))
        self.run_button.setVisible(details.get("show_run", True))
        self.run_button.setText(details.get("button_text", "运行（待开发）"))
