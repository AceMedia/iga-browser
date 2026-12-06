"""Load a loopback fixture using a real WebEngine renderer and a disposable private profile."""
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .desktop import main

PAGE_COLOUR = (29, 109, 177)


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        # Windows GUI launchers have no stderr stream.
        pass

    def do_GET(self):
        self.server.page_requested.set()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(
            b"<title>IGA smoke test</title>"
            b"<body style='background:#1d6db1;color:white'>IGA smoke test</body>"
        )


def run():
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtWidgets import QWidget

    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
    if os.environ.get("QTWEBENGINE_DISABLE_SANDBOX") not in (None, "", "0") or "--no-sandbox" in flags:
        return 3
    check_paint = os.environ.get("IGA_SMOKE_CHECK_PAINT") == "1"
    with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.page_requested = threading.Event()
        settings = QSettings(str(Path(directory, "settings.ini")), QSettings.Format.IniFormat)
        settings.setValue("iga_keep_site_data", False)
        settings.sync()
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def setup(app, window):
            title_seen = False
            sampled_colour = None

            def painted(view):
                nonlocal sampled_colour
                screen = window.screen()
                handle = window.windowHandle()
                if screen is None or handle is None or not handle.isExposed():
                    return False
                # Sample the composited X11 window, since a title can arrive even when the page stays black.
                centre = view.mapTo(window, view.rect().center())
                pixel = screen.grabWindow(window.winId(), centre.x(), centre.y(), 1, 1).toImage()
                if not pixel.isNull():
                    sampled_colour = pixel.pixelColor(0, 0).getRgb()[:3]
                return sampled_colour == PAGE_COLOUR

            def check():
                nonlocal title_seen
                for view in window.findChildren(QWidget):
                    if view.inherits("QWebEngineView") and view.title() == "IGA smoke test":
                        title_seen = True
                        private = view.page().profile().isOffTheRecord()
                        if private and not Path(directory, "profile").exists():
                            if not check_paint or painted(view):
                                print("IGA rendered the loopback page." if check_paint else "IGA loaded the loopback page.",
                                      flush=True)
                                app.exit(0)
                        else:
                            app.exit(2)
                        break

            def timed_out():
                print(f"IGA smoke test timed out (HTTP request: {server.page_requested.is_set()}, "
                      f"page title: {title_seen}, sampled colour: {sampled_colour}).", flush=True)
                app.exit(1)

            timer = QTimer(window)
            timer.timeout.connect(check)
            timer.start(50)
            QTimer.singleShot(20000, timed_out)

        try:
            return main([f"http://127.0.0.1:{server.server_port}/"], folder=directory, on_ready=setup)
        finally:
            server.shutdown()


if __name__ == "__main__":
    raise SystemExit(run())
