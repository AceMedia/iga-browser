"""Check the native add-on host against the IGA dialog UI."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QLineEdit, QMainWindow

from iga_browser.addon_tab import AddonTab


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        content = b"""<!doctype html><title>Testing</title><script>
        alert('<b>Plain text</b>');
        const answers = [confirm('Continue?'), confirm('Accept?'), prompt('Name?', 'Original'), prompt('Cancel?', 'x')];
        document.title = JSON.stringify(answers);
        </script>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_args):
        pass


with TemporaryDirectory(ignore_cleanup_errors=True) as folder, ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    app = QApplication([])
    window = QMainWindow()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.settings = {}
    pane = AddonTab(window, Path(sys.argv[1]).resolve(), Path(folder))
    window.setCentralWidget(pane)
    window.show()
    expected = [
        ("<b>Plain text</b>", QDialogButtonBox.StandardButton.Ok),
        ("Continue?", None),
        ("Accept?", QDialogButtonBox.StandardButton.Yes),
        ("Name?", QDialogButtonBox.StandardButton.Ok),
        ("Cancel?", None),
    ]
    results = []
    failures = []

    def event(message):
        if message["kind"] == "ready":
            pane.navigate(origin + "/dialogs")
        if message["kind"] == "error":
            failures.append(message["message"])
            app.quit()
        if message["kind"] == "page" and message["title"].startswith("["):
            results.append(json.loads(message["title"]))
            app.quit()

    def inspect():
        dialog = app.activeModalWidget()
        if dialog is None:
            return
        try:
            message, button = expected.pop(0)
            assert dialog.objectName() == "igaModal"
            assert dialog.findChild(QLabel, "igaModalOrigin").text() == origin
            label = dialog.findChild(QLabel, "igaModalMessage")
            assert label.text() == message and label.textFormat() == Qt.TextFormat.PlainText
            if message == "Name?":
                field = dialog.findChild(QLineEdit)
                assert field.text() == "Original"
                field.setText("IGA ✓")
            if button is None:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            else:
                dialog.findChild(QDialogButtonBox).button(button).click()
        except Exception as error:
            failures.append(error)
            dialog.reject()
            app.quit()

    pane.state_changed.connect(event)
    timer = QTimer(window)
    timer.timeout.connect(inspect)
    timer.start(60)
    QTimer.singleShot(15000, app.quit)
    try:
        app.exec()
    finally:
        timer.stop()
        pane.stop()
        server.shutdown()
        server_thread.join()
    assert not failures, failures
    assert not expected, expected
    assert results and all(answer == [False, True, "IGA ✓", None] for answer in results), results
    print("PASS WebView2 alerts, confirms and prompts returned through the themed IGA dialog")
