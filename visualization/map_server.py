"""只在本机回环地址提供地图静态资源。"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QFile


class LocalMapServer:
    def __init__(self) -> None:
        resource_dir = Path(__file__).resolve().parents[1] / "resources" / "map"
        channel_file = QFile(":/qtwebchannel/qwebchannel.js")
        if not channel_file.open(QFile.ReadOnly):
            raise RuntimeError("无法读取 Qt WebChannel 脚本。")
        channel_script = bytes(channel_file.readAll())
        channel_file.close()

        assets = {
            "/": ("text/html; charset=utf-8", (resource_dir / "index.html").read_bytes()),
            "/map.js": ("text/javascript; charset=utf-8", (resource_dir / "map.js").read_bytes()),
            "/map.css": ("text/css; charset=utf-8", (resource_dir / "map.css").read_bytes()),
            "/qwebchannel.js": ("text/javascript; charset=utf-8", channel_script),
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - HTTP 标准方法名称
                asset = assets.get(self.path.split("?", 1)[0])
                if asset is None:
                    self.send_error(404)
                    return
                content_type, body = asset
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format: str, *_args) -> None:
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = Thread(target=self._http.serve_forever, daemon=True)
        self._thread.start()
        self.url = f"http://127.0.0.1:{self._http.server_port}/"

    def stop(self) -> None:
        self._http.shutdown()
        self._http.server_close()
        self._thread.join(timeout=2)
