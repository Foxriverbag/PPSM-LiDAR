"""PPSM LiDAR 桌面程序入口。"""

import os
import sys

# WebEngine 与 VTK 必须使用兼容的窗口合成后端；须在加载 Qt 前设置。
os.environ["QSG_RHI_BACKEND"] = "opengl"

from PySide6.QtWidgets import QApplication

from app_info import APP_ID, APP_VERSION, ORGANIZATION_NAME
from ui.app_icon import app_icon, set_windows_app_id
from ui.main_window import MainWindow


def main() -> int:
    set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORGANIZATION_NAME)
    app.setWindowIcon(app_icon())

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
