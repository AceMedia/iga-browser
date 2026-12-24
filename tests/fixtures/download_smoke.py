"""Download a real file from a loopback site through IGA's own save prompt, then cancel a second one."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QLabel, QPushButton
from iga_browser import browser, desktop

CONTENT = b"IGA download check\n" * 4096
slow_closed = Event()
stop_slow = Event()


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/report":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="report.txt"')
            self.send_header("Content-Length", str(len(CONTENT)))
            self.end_headers()
            self.wfile.write(CONTENT)
        elif self.path == "/slow":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="never.bin"')
            self.send_header("Content-Length", str(64 * 1024 * 1024))
            self.end_headers()
            try:
                while not stop_slow.is_set():
                    self.wfile.write(b"x" * 1024)
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                slow_closed.set()  # IGA dropped the connection.
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<!doctype html><title>Download page</title><a href='/report'>report</a>")

    def log_message(self, *_args):
        pass


steps = []
errors = []
with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, \
        TemporaryDirectory(prefix="iga-download-", ignore_cleanup_errors=True) as folder:
    Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"
    profile = Path(folder) / "profile"
    target = Path(folder) / "Downloads"  # Stands in for the person's Downloads folder; IGA creates it.
    profile.mkdir()

    def ready(app, window):
        page = window.centralWidget()

        def fail(message):
            errors.append(f"after {steps[-1] if steps else 'start'}: {message}")
            window.close()

        def until(label, condition, then, attempts=200):
            try:
                met, problem = condition(), "condition not met"
            except Exception as error:  # A widget that is not there yet.
                met, problem = False, repr(error)
            if met:
                steps.append(label)
                QTimer.singleShot(0, then)
            elif attempts:
                QTimer.singleShot(100, lambda: until(label, condition, then, attempts - 1))
            else:
                fail(f"{label}: {problem}; saved {saved()}; prompts {prompts()}")

        def prompts():
            return [item.text() for item in page.findChildren(QLabel)
                    if item.isVisible() and item.text().startswith("Save ")]

        def press(text):
            next(item for item in page.findChildren(QPushButton) if item.text() == text and item.isVisible()).click()

        def saved():
            return sorted(item.name for item in target.iterdir()) if target.is_dir() else None

        def staged():
            """Files IGA still holds for downloads it has not been told where to put."""
            return [str(item) for item in profile.rglob("*") if item.is_file() and item.parent.name.startswith("download-")]

        def ask_for_report():
            page.agent_view().page().runJavaScript("document.querySelector('a').click()")
            until("IGA asks where to save the file",
                  lambda: prompts() == [f"Save report.txt to {target}?"] and saved() is None, save)

        def save():
            press("Save")
            until("the file is saved complete in the chosen folder",
                  lambda: saved() == ["report.txt"] and (target / "report.txt").read_bytes() == CONTENT
                  and not prompts(), ask_for_slow)

        def ask_for_slow():
            page.agent_view().page().runJavaScript("location.href = '/slow'")
            until("a second download asks too", lambda: prompts() == [f"Save never.bin to {target}?"], cancel)

        def cancel():
            press("Cancel")
            until("Cancel stops the transfer and keeps nothing",
                  lambda: slow_closed.is_set() and saved() == ["report.txt"] and not prompts() and not staged(),
                  window.close)

        def start():
            view = page.agent_view()
            if view is None:
                QTimer.singleShot(100, start)
                return

            def loaded(ok):
                if view.url().toString() != address:
                    return  # The start page finishing, not the test page.
                view.loadFinished.disconnect(loaded)
                if ok:
                    QTimer.singleShot(200, ask_for_report)
                else:
                    fail("the test page did not load")

            view.loadFinished.connect(loaded)
            page.agent_navigate(address)

        QTimer.singleShot(100, start)
        QTimer.singleShot(100000, lambda: fail("timed out"))

    with patch.object(browser, "downloads_folder", lambda home=None: str(target)):
        desktop.main([], folder=profile, on_ready=ready)
    stop_slow.set()
    server.shutdown()

print(json.dumps({"steps": steps, "errors": errors}), flush=True)
if errors or len(steps) != 4:
    raise SystemExit("FAIL download")
print("PASS download: save prompt, saved file, and cancel")
