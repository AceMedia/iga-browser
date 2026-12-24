"""A page's full-screen request, Escape and F11 change the IGA window, and everything comes back afterwards."""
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

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtTest import QTest
from iga_browser import desktop

PAGE = b"""<!doctype html><title>Full screen</title><body style="margin:0">
<div id="box" style="width:400px;height:300px;background:#a00"
     onclick="this.requestFullscreen().then(() => window.asked = 'entered', e => window.asked = 'refused:' + e.name)">
box</div>"""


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
        TemporaryDirectory(prefix="iga-fullscreen-", ignore_cleanup_errors=True) as folder:
    Thread(target=server.serve_forever, daemon=True).start()

    def ready(app, window):
        page = window.centralWidget()
        header = window.menuWidget()

        def fail(message):
            errors.append(f"after {steps[-1] if steps else 'start'}: {message}")
            window.close()

        def state():
            return {"window_full": window.isFullScreen(), "state": window.iga_fs, "tabs": not header.isHidden()}

        def page_state(then):
            page.agent_view().page().runJavaScript(
                "[window.asked || null, document.fullscreenElement ? document.fullscreenElement.id : null]", then)

        def until(label, wanted, wanted_page, then, attempts=80):
            """Wait until the window and the page both report the wanted state."""
            def read(seen):
                if state() == wanted and (wanted_page is None or seen == wanted_page):
                    steps.append(label)
                    QTimer.singleShot(0, then)
                elif attempts:
                    QTimer.singleShot(100, lambda: until(label, wanted, wanted_page, then, attempts - 1))
                else:
                    fail(f"{label}: window {state()}, page {seen}")
            page_state(read)

        normal = {"window_full": False, "state": 0, "tabs": True}
        page_full = {"window_full": True, "state": 2, "tabs": False}
        browser_full = {"window_full": True, "state": 1, "tabs": False}

        def f11():
            key = next(item for item in window.findChildren(QShortcut) if item.key() == QKeySequence(Qt.Key.Key_F11))
            key.activated.emit()

        def click_page():
            QTest.mouseClick(page.agent_view().focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(60, 60))

        def ask():
            click_page()
            until("a page request makes the window full screen and hides the tabs", page_full, ["entered", "box"],
                  escape)

        def escape():
            page.escape_do(page.escape_plan())
            until("Escape restores the window and ends the page's full screen", normal, ["entered", None], page_ends)

        def page_ends():
            click_page()
            until("the page can ask again", page_full, ["entered", "box"], lambda: (
                page.agent_view().page().runJavaScript("document.exitFullscreen()"),
                until("the page leaving full screen restores the window", normal, ["entered", None], press_f11)))

        def press_f11():
            f11()
            until("F11 makes the browser full screen", browser_full, None, from_browser_full)

        def from_browser_full():
            click_page()
            until("a page request from browser full screen hides IGA's row too", page_full, ["entered", "box"],
                  lambda: (page.agent_view().page().runJavaScript("document.exitFullscreen()"),
                           until("the page leaving returns to browser full screen", browser_full, ["entered", None],
                                 lambda: (f11(), until("F11 leaves full screen", normal, None, window.close)))))

        def start():
            view = page.agent_view()
            if view is None:
                QTimer.singleShot(100, start)
                return

            def loaded(ok):
                view.loadFinished.disconnect(loaded)
                if not ok or state() != normal:
                    fail(f"the test page did not load normally: {ok}, {state()}")
                    return
                QTimer.singleShot(300, ask)

            view.loadFinished.connect(loaded)
            page.agent_navigate(f"http://127.0.0.1:{server.server_port}/")

        QTimer.singleShot(100, start)
        QTimer.singleShot(90000, lambda: fail("timed out"))

    desktop.main([], folder=Path(folder), on_ready=ready)
    server.shutdown()

print(json.dumps({"steps": steps, "errors": errors}), flush=True)
if errors or len(steps) != 8:
    raise SystemExit("FAIL page full screen")
print("PASS page full screen: page request, Escape, the page leaving, and F11")
