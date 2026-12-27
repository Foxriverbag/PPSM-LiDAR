"""将本地 OpenLayers 页面嵌入 Qt，并与 Python 界面通信。"""

import json
from pathlib import Path

from PySide6.QtCore import (
    QByteArray, QBuffer, QIODevice, QObject, QStandardPaths, QUrl, Signal, Slot,
)
from PySide6.QtGui import QImage
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from app_info import APP_ID, APP_VERSION
from visualization.map_server import LocalMapServer


class MapBridge(QObject):
    ready = Signal()
    coordinate_changed = Signal(float, float)
    basemap_changed = Signal(str, bool)
    basemap_config_requested = Signal()
    basemap_error = Signal(str)

    @Slot()
    def mapReady(self) -> None:  # noqa: N802 - JavaScript 调用的接口名称
        self.ready.emit()

    @Slot(float, float)
    def coordinateMoved(self, longitude: float, latitude: float) -> None:  # noqa: N802
        self.coordinate_changed.emit(longitude, latitude)

    @Slot(str, bool)
    def basemapChanged(self, basemap_type: str, labels: bool) -> None:  # noqa: N802
        self.basemap_changed.emit(basemap_type, labels)

    @Slot()
    def requestBasemapConfig(self) -> None:  # noqa: N802
        self.basemap_config_requested.emit()

    @Slot(str)
    def basemapError(self, message: str) -> None:  # noqa: N802
        self.basemap_error.emit(message)


class MapWidget(QWebEngineView):
    ready = Signal()
    error = Signal(str)
    coordinate_changed = Signal(float, float)
    basemap_changed = Signal(str, bool)
    basemap_config_requested = Signal()
    basemap_error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("map_view")
        self._ready = False
        self._pending = []
        self._server = LocalMapServer()
        self._bridge = MapBridge(self)
        self._bridge.ready.connect(self._on_ready)
        self._bridge.coordinate_changed.connect(self.coordinate_changed)
        self._bridge.basemap_changed.connect(self.basemap_changed)
        self._bridge.basemap_config_requested.connect(self.basemap_config_requested)
        self._bridge.basemap_error.connect(self.basemap_error)

        # 在线瓦片缓存交给 Chromium 管理；源科研文件不经过网络。
        self._profile = QWebEngineProfile("ppsm_lidar_map", self)
        cache_dir = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "map"
        cache_dir.mkdir(parents=True, exist_ok=True)
        self._profile.setCachePath(str(cache_dir))
        self._profile.setHttpCacheType(QWebEngineProfile.DiskHttpCache)
        # 保留 Chromium 浏览器标识以兼容浏览器端地图密钥，同时追加软件身份。
        self._profile.setHttpUserAgent(
            f"{self._profile.httpUserAgent()} {APP_ID}/{APP_VERSION}"
        )
        self._page = QWebEnginePage(self._profile, self)
        self.setPage(self._page)
        self._channel = QWebChannel(self.page())
        self._channel.registerObject("mapBridge", self._bridge)
        self.page().setWebChannel(self._channel)
        self.loadFinished.connect(self._on_load_finished)
        self.load(QUrl(self._server.url))
        from PySide6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self._server.stop)

    def _on_load_finished(self, success: bool) -> None:
        if not success:
            self.error.emit("本地地图页面加载失败。")

    def _on_ready(self) -> None:
        self._ready = True
        for method, arguments, callback in self._pending:
            self._run(method, arguments, callback)
        self._pending.clear()
        self.ready.emit()

    def _run(self, method: str, arguments: tuple, callback=None) -> None:
        args = ", ".join(json.dumps(value, ensure_ascii=True, allow_nan=False) for value in arguments)
        script = f"window.mapApi.{method}({args})"
        if callback is None:
            self.page().runJavaScript(script)
        else:
            self.page().runJavaScript(script, callback)

    def call(self, method: str, *arguments, callback=None) -> None:
        if self._ready:
            self._run(method, arguments, callback)
        else:
            self._pending.append((method, arguments, callback))

    def add_vector(self, layer_id: str, geojson: str, color: str) -> None:
        self.call("addVector", {
            "id": layer_id,
            "geojson": json.loads(geojson),
            "color": color,
        })

    def add_raster(self, layer_id: str, rgba, extent) -> None:
        url = self._raster_url(rgba)
        self.call("addRaster", {
            "id": layer_id,
            "url": url,
            "extent": list(extent),
        })

    @staticmethod
    def _raster_url(rgba) -> str:
        height, width, _ = rgba.shape
        image = QImage(
            rgba.data, width, height, rgba.strides[0], QImage.Format_RGBA8888
        ).copy()
        png = QByteArray()
        buffer = QBuffer(png)
        buffer.open(QIODevice.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise ValueError("无法生成栅格显示预览。")
        buffer.close()
        return "data:image/png;base64," + bytes(png.toBase64()).decode("ascii")

    def update_raster(self, layer_id: str, rgba, extent) -> None:
        self.call("updateRaster", {
            "id": layer_id,
            "url": self._raster_url(rgba),
            "extent": list(extent),
        })

    def set_colorbar(self, payload: dict | None) -> None:
        self.call("setColorbar", payload)

    def configure_basemaps(self, tianditu_key: str, esri_token: str) -> None:
        self.call("configureBasemaps", {
            "tiandituKey": tianditu_key,
            "esriToken": esri_token,
        })

    def set_basemap(self, basemap_type: str, labels: bool) -> None:
        self.call("setBasemap", {"type": basemap_type, "labels": labels})
