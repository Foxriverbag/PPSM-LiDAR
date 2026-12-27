"""仅保存在本机的在线底图认证配置。"""

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout,
)

from data.credential_store import credential_directory


class BasemapConfigDialog(QDialog):
    def __init__(self, tianditu_key: str, esri_token: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("底图服务配置")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.tianditu_key = QLineEdit(tianditu_key)
        self.esri_token = QLineEdit(esri_token)
        for edit in (self.tianditu_key, self.esri_token):
            edit.setEchoMode(QLineEdit.Password)
            edit.setClearButtonEnabled(True)
        form.addRow("天地图 API Key", self.tianditu_key)
        form.addRow("Esri API Key / Token", self.esri_token)
        layout.addLayout(form)

        self.show_values = QCheckBox("显示密钥")
        self.show_values.toggled.connect(self._set_visible)
        layout.addWidget(self.show_values)
        note = QLabel(
            "密钥仅保存在当前 Windows 用户的专用目录：\n"
            f"{credential_directory()}\n"
            "不会写入项目文件、源代码或日志。留空并保存可清除对应配置。"
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #666666;")
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _set_visible(self, visible: bool) -> None:
        mode = QLineEdit.Normal if visible else QLineEdit.Password
        self.tianditu_key.setEchoMode(mode)
        self.esri_token.setEchoMode(mode)

    def values(self) -> tuple[str, str]:
        return self.tianditu_key.text().strip(), self.esri_token.text().strip()
