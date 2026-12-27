"""在项目仓库之外保存在线底图认证信息。"""

import os
import stat
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings

from app_info import APP_ID, ORGANIZATION_NAME


SERVICE_FILES = {
    "tianditu": "tianditu.key",
    "esri": "esri.key",
}


def credential_directory() -> Path:
    """返回当前 Windows 用户的本地凭据目录。"""
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / ORGANIZATION_NAME / APP_ID / "credentials"


def _read(service: str) -> str:
    path = credential_directory() / SERVICE_FILES[service]
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


def _write(service: str, value: str) -> None:
    folder = credential_directory()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
    except OSError:
        pass
    target = folder / SERVICE_FILES[service]
    if not value:
        if target.exists():
            target.unlink()
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=folder,
            prefix=f".{service}-", suffix=".tmp", delete=False,
        ) as file:
            temporary = Path(file.name)
            file.write(value.strip())
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, stat.S_IREAD | stat.S_IWRITE)
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def save_credentials(tianditu_key: str, esri_token: str) -> None:
    _write("tianditu", tianditu_key)
    _write("esri", esri_token)


def load_credentials() -> tuple[str, str]:
    """读取专用文件；首次使用时迁移旧版 QSettings 配置。"""
    tianditu_key, esri_token = _read("tianditu"), _read("esri")
    settings = QSettings(ORGANIZATION_NAME, APP_ID)
    legacy_tianditu = settings.value("services/tianditu_api_key", "", str)
    legacy_esri = settings.value("services/esri_access_token", "", str)
    if not tianditu_key and legacy_tianditu:
        tianditu_key = legacy_tianditu
    if not esri_token and legacy_esri:
        esri_token = legacy_esri
    if legacy_tianditu or legacy_esri:
        save_credentials(tianditu_key, esri_token)
        settings.remove("services/tianditu_api_key")
        settings.remove("services/esri_access_token")
        settings.sync()
    return tianditu_key, esri_token
