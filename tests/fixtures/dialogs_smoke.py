"""Exercise IGA message boxes and live JavaScript dialogs through the browser."""
import faulthandler
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
import sys
from tempfile import TemporaryDirectory
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QLineEdit, QMessageBox

from iga_browser import desktop, dialogs

faulthandler.dump_traceback_later(15)

class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<title>Dialog fixture</title>")

    def log_message(self, *_args):
        pass


class LoopbackServer(ThreadingHTTPServer):
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


with LoopbackServer(("127.0.0.1", 0), Page) as server:
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    expectations = [
        ("Website message", "<b>Plain text</b>", QDialogButtonBox.StandardButton.Ok),
        ("Website confirmation", "Continue?", None),
        ("Website confirmation", "Accept?", QDialogButtonBox.StandardButton.Yes),
        ("Website prompt", "Name?", QDialogButtonBox.StandardButton.Ok),
        ("Website prompt", "Cancel?", None),
    ]
    outcome = []
    errors = []

    def ready(app, window):
        def inspect():
            dialog = QApplication.activeModalWidget()
            if dialog is None:
                return
            try:
                assert isinstance(dialog, QDialog)
                assert dialog.objectName() == "igaModal"
                if dialog.windowTitle() == "IGA update available":
                    box = dialog.findChild(QDialogButtonBox)
                    assert box.button(QDialogButtonBox.StandardButton.Yes).text() == "Download update"
                    assert box.button(QDialogButtonBox.StandardButton.No).isDefault()
                    QTest.keyClick(dialog, Qt.Key.Key_Escape)
                    return
                title, message, answer = expectations.pop(0)
                assert dialog.windowTitle() == title
                assert dialog.findChild(QLabel, "igaModalOrigin").text() == origin
                label = dialog.findChild(QLabel, "igaModalMessage")
                assert label.text() == message and label.textFormat() == Qt.TextFormat.PlainText
                if message == "Name?":
                    field = dialog.findChild(QLineEdit)
                    assert field.text() == "Shane" and field.selectedText() == "Shane"
                    field.setText("IGA")
                    QTest.keyClick(field, Qt.Key.Key_Return)
                    return
                if answer is None:
                    QTest.keyClick(dialog, Qt.Key.Key_Escape)
                else:
                    dialog.findChild(QDialogButtonBox).button(answer).click()
            except Exception as error:
                errors.append(error)
                dialog.reject()

        def completed(result):
            faulthandler.cancel_dump_traceback_later()
            outcome.append(result)
            timer.stop()
            window.close()
            app.quit()

        def browse():
            if window.centralWidget().agent_view() is None:
                QTimer.singleShot(50, browse)
                return
            answer = dialogs.question(window, "IGA update available", "Preview is ready.",
                                      accept="Download update", decline="Later")
            assert answer == QMessageBox.StandardButton.No
            window.centralWidget().open_external(origin + "/dialog", on_load=loaded)

        def loaded(ok):
            if not ok:
                errors.append("The local dialog fixture could not load")
                app.quit()
                return
            view = next(view for view in window.findChildren(QWebEngineView)
                        if view.url().host() == "127.0.0.1")
            view.page().runJavaScript("""
                alert('<b>Plain text</b>');
                [confirm('Continue?'), confirm('Accept?'), prompt('Name?', 'Shane'), prompt('Cancel?', 'x')];
            """, completed)

        def timeout():
            dialog = QApplication.activeModalWidget()
            title = dialog.windowTitle() if dialog is not None else "no active modal"
            errors.append(f"Timed out with {title!r}, waiting for {expectations!r}")
            if dialog is not None:
                dialog.reject()
            app.quit()

        timer = QTimer(window)
        timer.timeout.connect(inspect)
        timer.start(50)
        QTimer.singleShot(0, browse)
        QTimer.singleShot(18000, timeout)

    try:
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            desktop.main([], folder=Path(folder), on_ready=ready)
    finally:
        server.shutdown()
        thread.join()
    assert not errors, errors
    assert not expectations, expectations
    assert outcome == [[False, True, "IGA", None]], outcome
print("PASS app update dialog and JavaScript alert, confirm and prompt")
