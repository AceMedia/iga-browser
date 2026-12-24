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
from PyQt6.QtWidgets import QAbstractButton, QWidget
from iga_browser import browser, desktop

PAGE = b"""<!doctype html><title>Full screen</title><body style="margin:0">
<div id="box" style="width:400px;height:300px;background:#a00"
     onclick="this.requestFullscreen().then(() => window.asked = 'entered', e => window.asked = 'refused:' + e.name)">
box</div>
<div id="late" style="width:400px;height:200px;background:#00a" onclick="setTimeout(() =>
    this.requestFullscreen().then(() => window.lateAnswer = 'entered', e => window.lateAnswer = 'refused:' + e.name), 1200)">
late</div>"""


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
    address = f"http://127.0.0.1:{server.server_port}/"

    def ready(app, window):
        page = window.centralWidget()
        header = window.menuWidget()
        first = None

        def fail(message):
            errors.append(f"after {steps[-1] if steps else 'start'}: {message}")
            window.close()

        def state():
            row = any(item.isVisible() for item in page.findChildren(QAbstractButton)
                      if item.accessibleName() in (browser.ICON_WORDS["back"], browser.ICON_WORDS["menu"]))
            return {"window_full": window.isFullScreen(), "state": window.iga_fs, "tabs": header.isVisible(),
                    "row": row, "bookmarks": page.findChild(QWidget, "igaBookmarkBar").isVisible()}

        def page_state(then, view=None):
            (view or page.agent_view()).page().runJavaScript(
                "[window.asked || null, document.fullscreenElement ? document.fullscreenElement.id : null]", then)

        def until(label, wanted, wanted_page, then, attempts=80, view=None, again=None):
            """Wait until the window and the page both report the wanted state. `again` repeats a click that a
            window still changing size can swallow."""
            def read(seen):
                if state() == wanted and (wanted_page is None or seen == wanted_page):
                    steps.append(label)
                    QTimer.singleShot(0, then)
                elif attempts:
                    if again is not None and attempts % 20 == 1:
                        again()
                    QTimer.singleShot(100, lambda: until(label, wanted, wanted_page, then, attempts - 1, view, again))
                else:
                    fail(f"{label}: window {state()}, page {seen}")
            page_state(read, view)

        normal = {"window_full": False, "state": 0, "tabs": True, "row": True, "bookmarks": True}
        browser_full = {"window_full": True, "state": 1, "tabs": False, "row": True, "bookmarks": True}
        page_full = {"window_full": True, "state": 2, "tabs": False, "row": False, "bookmarks": False}

        def f11():
            key = next(item for item in window.findChildren(QShortcut) if item.key() == QKeySequence(Qt.Key.Key_F11))
            key.activated.emit()

        def click_page(view=None):
            QTest.mouseClick((view or page.agent_view()).focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(60, 60))

        def ask():
            click_page()
            until("a page request makes the window full screen and hides every bar", page_full, ["entered", "box"],
                  escape, again=click_page)

        def escape():
            # Escape first closes a panel, folds the address field or stops a load that is still going, as it does
            # for a person, so it is pressed until it reaches full screen.
            plans = []

            def press_escape(left=5):
                if window.iga_fs == 2 and left:
                    plans.append(page.escape_plan())
                    page.escape_do(plans[-1])
                    QTimer.singleShot(400, lambda: press_escape(left - 1))
                elif window.iga_fs == 2:
                    fail(f"Escape never left full screen: {plans}")

            press_escape()
            until("Escape restores the window and ends the page's full screen", normal, ["entered", None], page_ends)

        def page_ends():
            click_page()
            until("the page can ask again", page_full, ["entered", "box"], again=click_page, then=lambda: (
                page.agent_view().page().runJavaScript("document.exitFullscreen()"),
                until("the page leaving full screen restores the window", normal, ["entered", None], press_f11)))

        def press_f11():
            f11()
            until("F11 makes the browser full screen", browser_full, None, from_browser_full)

        def from_browser_full():
            click_page()
            until("a page request from browser full screen hides IGA's row too", page_full, ["entered", "box"],
                  again=click_page, then=lambda: (page.agent_view().page().runJavaScript("document.exitFullscreen()"),
                           until("the page leaving returns to browser full screen", browser_full, ["entered", None],
                                 system_leaves)))

        def system_leaves():
            window.showNormal()  # What a window manager does when it takes the window out of full screen.
            until("the system ending full screen brings the bars back", normal, None, background)

        def background():
            # A page that is not in front asks: it is refused and the window stays as it is.
            # It is clicked while in front and asks a moment later, when another page has been opened over it.
            requests = []
            first.page().fullScreenRequested.connect(lambda request: requests.append(request.toggleOn()))
            QTest.mouseClick(first.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(60, 400))
            page.key_act("new")

            def asked(attempts=80):
                if not requests and attempts:
                    QTimer.singleShot(150, lambda: asked(attempts - 1))
                elif requests != [True] or state() != normal:
                    fail(f"background page: requests {requests}, window {state()}")
                else:
                    steps.append("a page in the background reaches IGA and the window stays as it was")
                    QTimer.singleShot(500, lambda: (page.key_act("previous"), QTimer.singleShot(1500, answered)))

            def answered():
                # The engine leaves the page's promise open after a refusal, so only the outcome is checked.
                def read(seen):
                    if seen[0] != "entered" and seen[1] is None and state() == normal:
                        steps.append("and it is not full screen when it comes back to the front")
                        window.close()
                    else:
                        fail(f"background page: answer {seen}, window {state()}")
                first.page().runJavaScript("[window.lateAnswer || null, document.fullscreenElement"
                                           " ? document.fullscreenElement.id : null]", read)

            QTimer.singleShot(1000, asked)

        def start():
            nonlocal first
            first = page.agent_view()
            if first is None:
                QTimer.singleShot(100, start)
                return

            def loaded(ok):
                if first.url().toString() != address:
                    return  # The start page finishing, not the test page.
                first.loadFinished.disconnect(loaded)
                window.toggle_bookmark_bar()
                if not ok or state() != normal:
                    fail(f"the test page did not load normally: {ok}, {state()}")
                    return
                page.key_act("address")  # The address field is open when the page asks: it must fold away.
                QTimer.singleShot(300, ask)

            first.loadFinished.connect(loaded)
            page.agent_navigate(address)

        QTimer.singleShot(100, start)
        QTimer.singleShot(100000, lambda: fail("timed out"))

    desktop.main([], folder=Path(folder), on_ready=ready)
    server.shutdown()

print(json.dumps({"steps": steps, "errors": errors}), flush=True)
if errors or len(steps) != 10:
    raise SystemExit("FAIL page full screen")
print("PASS page full screen: page request, Escape, the page leaving, F11, the system leaving, background pages")
