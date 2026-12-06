"""Simulate a stopped renderer and reload a local page from the recovery panel."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

if sys.platform != "darwin":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform.startswith("linux"):
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWidgets import QPushButton
from iga_browser import desktop


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>Renderer recovery fixture</title>")

    def log_message(self, *_args):
        pass


with TemporaryDirectory(prefix="iga-renderer-recovery-", ignore_cleanup_errors=True) as folder, \
        ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    endpoint = QUrl(f"http://127.0.0.1:{server.server_port}/test")
    outcomes = []

    def ready(app, window):
        browser = window.centralWidget()

        def finish():
            window.close()
            app.quit()

        QTimer.singleShot(30000 if sys.platform == "darwin" else 15000, finish)

        def open_page():
            if not browser.session_ready():
                QTimer.singleShot(40, open_page)
                return
            view = browser.agent_view()
            phase = "initial"

            def finished(ok):
                nonlocal phase
                if not ok or view.url() != endpoint:
                    return
                if phase == "initial":
                    phase = "recovering"
                    QTimer.singleShot(0, stopped)
                elif phase == "recovering":
                    outcomes.append(view.isVisible() and "Renderer stopped" not in browser.caption_status(0))
                    QTimer.singleShot(0, finish)

            def stopped():
                kind = QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus
                view.page().renderProcessTerminated.emit(kind, 1)
                retry = next((button for button in window.findChildren(QPushButton)
                              if button.text() == "Reload page" and button.isVisible()), None)
                outcomes.append(retry is not None and view.isHidden())
                if retry:
                    retry.click()
                else:
                    finish()

            view.loadFinished.connect(finished)
            browser.agent_navigate(endpoint.toString())

        QTimer.singleShot(40, open_page)

    try:
        desktop.main([], folder=Path(folder), on_ready=ready)
    finally:
        server.shutdown()

assert outcomes == [True, True], outcomes
print("PASS renderer recovery reloaded the original tab from the native panel.")
