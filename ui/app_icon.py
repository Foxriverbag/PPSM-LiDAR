"""集中管理 PPSM LiDAR 的应用图标资源。"""

import ctypes
import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QIcon

from app_info import APP_ID


ICON_DIRECTORY = Path(__file__).resolve().parent.parent / "resources" / "icons"
SVG_ICON_PATH = ICON_DIRECTORY / "PPSM_LiDAR_icon.svg"
PNG_ICON_PATH = ICON_DIRECTORY / "PPSM_LiDAR_icon.png"
ICO_ICON_PATH = ICON_DIRECTORY / "PPSM_LiDAR_icon.ico"


def app_icon_path() -> Path:
    """Windows 使用 ICO，其他平台使用 PNG；路径不依赖当前工作目录。"""
    return ICO_ICON_PATH if sys.platform == "win32" else PNG_ICON_PATH


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """返回全局复用的 Qt 应用图标。"""
    path = app_icon_path()
    if not path.is_file():
        raise FileNotFoundError(f"找不到软件图标：{path}")
    icon = QIcon(str(path))
    if icon.isNull():
        raise ValueError(f"Qt 无法读取软件图标：{path}")
    return icon


def set_windows_app_id() -> None:
    """设置稳定的 Windows 应用标识，便于任务栏和 Alt+Tab 使用窗口图标。"""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
