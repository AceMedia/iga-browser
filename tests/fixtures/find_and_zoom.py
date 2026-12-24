"""Find in page, zoom, and the new, close and reopen page actions, through IGA's own key actions."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QLineEdit, QPushButton
from iga_browser import browser, desktop

PAGE = b"<!doctype html><title>Find page</title><p>needle one</p><p>hay</p><p>needle two</p><p>Needle three</p>"


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_args):
        pass


steps = []
errors = []
with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, \
        TemporaryDirectory(prefix="iga-find-", ignore_cleanup_errors=True) as folder:
    Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"

    def ready(app, window):
        page = window.centralWidget()
        found = []

        def fail(message):
            errors.append(f"after {steps[-1] if steps else 'start'}: {message}")
            window.close()

        def until(label, condition, then, attempts=100):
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
                fail(f"{label}: {problem}; found {found[-3:]}")

        def field():
            return next(item for item in page.findChildren(QLineEdit)
                        if item.objectName() == "rowfield" and item.isVisible())

        def press(text):
            next(item for item in page.findChildren(QPushButton) if item.text() == text and item.isVisible()).click()

        def find_buttons():
            return [words for _id, words in browser.panel_spec("find")["buttons"]]

        def open_find():
            view.page().findTextFinished.connect(
                lambda result: found.append((result.numberOfMatches(), result.activeMatch())))
            page.key_act("find")
            until("Ctrl+F opens the find panel", lambda: field().text() == "" and page.escape_plan() == "panel", type_it)

        def type_it():
            field().setText("needle")
            until("typing finds every match", lambda: bool(found) and found[-1] == (3, 1), next_match)

        def next_match():
            press(find_buttons()[0])
            until("the first button moves to the next match", lambda: found[-1] == (3, 2), no_match)

        def no_match():
            field().setText("absent")
            until("text that is not there finds nothing", lambda: found[-1][0] == 0, close_find)

        def close_find():
            page.escape_do(page.escape_plan())
            until("Escape closes find", lambda: page.escape_plan() not in ("panel", "find")
                  and not any(item.objectName() == "rowfield" and item.isVisible()
                              for item in page.findChildren(QLineEdit)), zoom_in)

        def zoom_in():
            page.key_act("zoom_in")
            page.key_act("zoom_in")
            until("zooming in steps through the zoom levels", lambda: abs(view.zoomFactor() - 1.25) < 0.001, zoom_out)

        def zoom_out():
            for _ in range(3):
                page.key_act("zoom_out")
            until("zooming out goes below 100%", lambda: abs(view.zoomFactor() - 0.9) < 0.001,
                  lambda: (page.key_act("zoom_reset"),
                           until("Ctrl+0 restores 100%", lambda: abs(view.zoomFactor() - 1.0) < 0.001, new_page)))

        def new_page():
            page.key_act("new")
            until("Ctrl+T opens a second page", lambda: page.agent_view() is not view, close_page)

        def close_page():
            page.key_act("close")
            until("Ctrl+W closes it", lambda: page.agent_view() is view, close_first)

        def close_first():
            page.key_act("new")
            QTimer.singleShot(300, lambda: (page.key_act("previous"), until(
                "Ctrl+Shift+Tab goes back to the first page", lambda: page.agent_view() is view,
                lambda: (page.key_act("close"), until("the first page closes", lambda: page.agent_view() is not view,
                                                      reopen)))))

        def reopen():
            page.key_act("reopen")
            until("Ctrl+Shift+T reopens the closed page",
                  lambda: page.agent_view().url().toString() == address, window.close)

        view = None

        def start():
            nonlocal view
            view = page.agent_view()
            if view is None:
                QTimer.singleShot(100, start)
                return

            def loaded(ok):
                if view.url().toString() != address:
                    return  # The start page finishing, not the test page.
                view.loadFinished.disconnect(loaded)
                if ok:
                    QTimer.singleShot(200, open_find)
                else:
                    fail("the test page did not load")

            view.loadFinished.connect(loaded)
            page.agent_navigate(address)

        QTimer.singleShot(100, start)
        QTimer.singleShot(90000, lambda: fail("timed out"))

    desktop.main([], folder=Path(folder), on_ready=ready)
    server.shutdown()

print(json.dumps({"steps": steps, "errors": errors}), flush=True)
if errors or len(steps) != 13:
    raise SystemExit("FAIL find and zoom")
print("PASS find, zoom and page shortcuts")
