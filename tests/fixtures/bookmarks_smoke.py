"""Add, open, rename and remove a bookmark through IGA's own buttons and panels."""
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
from PyQt6.QtWidgets import QAbstractButton, QLineEdit, QListWidget, QPushButton, QWidget
from iga_browser import browser, desktop


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<!doctype html><title>Bookmark page</title><p>Loopback page</p>")

    def log_message(self, *_args):
        pass


steps = []
errors = []
with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, \
        TemporaryDirectory(prefix="iga-bookmarks-", ignore_cleanup_errors=True) as folder:
    Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"
    folder = Path(folder)

    def saved():
        files = list(folder.rglob("bookmarks.json"))
        return browser.load_bookmarks(str(files[0].parent)) if files else []

    def ready(app, window):
        page = window.centralWidget()

        def fail(message):
            errors.append(f"after {steps[-1] if steps else 'start'}: {message}")
            window.close()

        def until(label, condition, then, attempts=150):
            """Wait for condition, record the step, then continue."""
            try:
                met = condition()
            except Exception as error:  # A widget that is not there yet.
                met, problem = False, repr(error)
            else:
                problem = "condition not met"
            if met:
                steps.append(label)
                QTimer.singleShot(0, then)
            elif attempts:
                QTimer.singleShot(100, lambda: until(label, condition, then, attempts - 1))
            else:
                fail(f"{label}: {problem}")

        def press(text):
            button = next((item for item in page.findChildren(QPushButton)
                           if item.text() == text and item.isVisible()), None)
            if button is None:
                raise LookupError(f"no visible {text!r} button")
            button.click()

        def toolbar(name):
            return next(item for item in page.findChildren(QAbstractButton)
                        if item.accessibleName() == browser.ICON_WORDS[name])

        def field():
            return next(item for item in page.findChildren(QLineEdit)
                        if item.objectName() == "rowfield" and item.isVisible())

        def bar_labels():
            bar = page.findChild(QWidget, "igaBookmarkBar")
            return [item.text() for item in bar.findChildren(QPushButton)] if bar.isVisible() else None

        def view_text(then):
            page.agent_view().page().runJavaScript("document.body ? document.body.innerText : ''", then)

        def add():
            toolbar("bookmark").click()
            until("the name panel opens with the page title", lambda: field().text() == "Bookmark page", name_it)

        def name_it():
            field().setText("  Kept   page ")
            press("Save")
            until("the bookmark is saved with a tidy name",
                  lambda: saved() == [{"title": "Kept page", "url": address}], show_bar)

        def show_bar():
            window.toggle_bookmark_bar()
            until("the bookmarks bar lists it", lambda: bar_labels() == ["Kept page", "Bookmarks…"], new_tab)

        def new_tab():
            page.key_act("new")

            def check(attempts=60):
                def read(text):
                    if "Kept page" in (text or ""):
                        steps.append("the start page lists it")
                        open_from_bar()
                    elif attempts:
                        QTimer.singleShot(150, lambda: check(attempts - 1))
                    else:
                        fail(f"the start page shows {text!r}")
                view_text(read)

            QTimer.singleShot(300, check)

        def open_from_bar():
            bar = page.findChild(QWidget, "igaBookmarkBar")
            next(item for item in bar.findChildren(QPushButton) if item.text() == "Kept page").click()
            until("the bar button opens the page", lambda: page.agent_view().url().toString() == address, rename)

        def rename():
            press("Bookmarks…")
            until("the bookmark list opens",
                  lambda: [page.findChild(QListWidget).item(0).text()] == [f"Kept page  ({address})"],
                  lambda: (press("Rename"), until("the rename panel opens", lambda: field().text() == "Kept page",
                                                  renamed)))

        def renamed():
            field().setText("Renamed")
            press("Save")
            until("the new name is saved and shown",
                  lambda: saved() == [{"title": "Renamed", "url": address}]
                  and bar_labels() == ["Renamed", "Bookmarks…"], remove)

        def remove():
            press("Bookmarks…")
            until("the list opens again", lambda: page.findChild(QListWidget).isVisible(),
                  lambda: (press("Remove"), until("removal asks first", lambda: saved() != [] and bool(press), confirm)))

        def confirm():
            press("Remove")
            until("the bookmark is removed", lambda: saved() == [] and bar_labels() == ["Bookmarks…"], private)

        def private():
            page.open_private_tab()
            until("a private tab cannot be bookmarked and hides the bar",
                  lambda: page.agent_is_private() and not toolbar("bookmark").isEnabled() and bar_labels() is None,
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
                if not ok:
                    fail("the test page did not load")
                    return
                until("the bookmark button is ready",
                      lambda: toolbar("bookmark").isEnabled() and view.title() == "Bookmark page", add)

            view.loadFinished.connect(loaded)
            page.agent_navigate(address)

        QTimer.singleShot(100, start)
        QTimer.singleShot(100000, lambda: fail("timed out"))

    desktop.main([], folder=folder, on_ready=ready)
    server.shutdown()

print(json.dumps({"steps": steps, "errors": errors}), flush=True)
if errors or len(steps) != 13:
    raise SystemExit("FAIL bookmarks")
print("PASS bookmarks: add, bar, start page, open, rename, remove and private tabs")
