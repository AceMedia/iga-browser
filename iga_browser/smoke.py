"""Load a loopback fixture using a real WebEngine renderer and a disposable private profile."""
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .desktop import main


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        # Windows GUI launchers have no stderr stream.
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>IGA smoke test</title><p>IGA smoke test</p>")


def run():
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtWidgets import QWidget

    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
    if os.environ.get("QTWEBENGINE_DISABLE_SANDBOX") not in (None, "", "0") or "--no-sandbox" in flags:
        return 3
    with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        settings = QSettings(str(Path(directory, "settings.ini")), QSettings.Format.IniFormat)
        settings.setValue("iga_keep_site_data", False)
        settings.sync()
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def setup(app, window):
            def check():
                for view in window.findChildren(QWidget):
                    if view.inherits("QWebEngineView") and view.title() == "IGA smoke test":
                        private = view.page().profile().isOffTheRecord()
                        if private and not Path(directory, "profile").exists():
                            app.exit(0)
                        else:
                            app.exit(2)
                        break

            timer = QTimer(window)
            timer.timeout.connect(check)
            timer.start(50)
            QTimer.singleShot(20000, lambda: app.exit(1))

        try:
            return main([f"http://127.0.0.1:{server.server_port}/"], folder=directory, on_ready=setup)
        finally:
            server.shutdown()


if __name__ == "__main__":
    raise SystemExit(run())
