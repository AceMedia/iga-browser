from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import traceback

sys.path.insert(0, sys.argv[1])

from PyQt6.QtCore import QEvent, QTimer, Qt
from PyQt6.QtGui import QHelpEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QCheckBox, QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea, QSplitter, QToolTip
from iga_browser import browser, desktop


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>Split fixture</title><input id='focus' value='preserved page'>")


show = QMainWindow.show


def show_hidden(window):
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    show(window)


QMainWindow.show = show_hidden

with TemporaryDirectory(prefix="iga-pages-", ignore_cleanup_errors=True) as directory, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/pane"
    outcome = []

    def ready(app, window):
        def run():
            try:
                view = window.centralWidget()
                assert browser.to_url("IGA://ABOUT") == ("url", "iga:about")
                assert browser.to_url("about:preferences") == ("url", "iga:settings")
                view.agent_navigate(url)
                for _ in range(25):
                    if view.agent_view().title() == "Split fixture":
                        break
                    QTest.qWait(100)
                assert view.agent_view().title() == "Split fixture", (view.agent_view().url().toString(), view.agent_view().title())
                view.agent_navigate("iga://about")
                QTest.qWait(500)
                about = next(child for child in view.findChildren(QScrollArea, "igaInternalPage") if not child.isHidden())
                assert about.accessibleName() == "About IGA"
                assert "Chromium" in {label.text() for label in about.findChildren(QLabel)}
                next(button for button in about.findChildren(QPushButton) if button.text() == "Settings").click()
                QTest.qWait(450)
                settings = next(child for child in view.findChildren(QScrollArea, "igaInternalPage") if not child.isHidden())
                assert settings.accessibleName() == "Settings"
                search = settings.findChild(QLineEdit)
                search.setText("no such setting")
                assert any(label.isVisible() and label.text().startswith("No settings") for label in settings.findChildren(QLabel))
                search.setText("high contrast")
                contrast = next(item for item in settings.findChildren(QCheckBox) if item.text() == "High contrast interface")
                contrast.click()
                assert contrast.isChecked()
                view.key_act("back")
                QTest.qWait(400)
                assert next(child for child in view.findChildren(QScrollArea, "igaInternalPage") if not child.isHidden()).accessibleName() == "About IGA"
                view.key_act("back")
                QTest.qWait(500)
                assert view.agent_view().title() == "Split fixture" and view.agent_view().isVisible()
                web = view.agent_view()
                view.open_private_tab()
                QTest.qWait(200)
                private = view.agent_view()
                assert private.page().profile() is not web.page().profile()

                def action(index, prefix):
                    return next((callback for title, callback, enabled in view.caption_tab_actions(index)
                                 if title.startswith(prefix) and enabled))

                action(0, "Split")()
                QTest.qWait(300)
                assert view.caption_panes() == ("Right pane", "Left pane")
                splitter = view.findChild(QSplitter, "igaSplitPanes")
                assert splitter.isVisible() and all(width > 200 for width in splitter.sizes()), splitter.sizes()
                assert private.isVisible() and web.isVisible()
                assert private.geometry().width() < window.width()
                assert view.caption_status(0)[0] == "127.0.0.1"
                assert view.caption_status(0)[-1].startswith("Renderer PID ")
                tabbar = window.caption_tabs
                point = tabbar.tabRect(0).center()
                app.sendEvent(tabbar, QHelpEvent(QEvent.Type.ToolTip, point, tabbar.mapToGlobal(point)))
                assert "Renderer PID " in QToolTip.text(), QToolTip.text()
                QToolTip.hideText()
                action(0, "Swap")()
                assert view.caption_panes() == ("Left pane", "Right pane")
                assert view.move_caption_tab(0, 1)
                assert view.caption_panes() == ("Right pane", "Left pane")
                view.close_caption_tab(0)
                assert view.caption_panes() == ("",)
                assert web.isVisible() and view.agent_view() is web
                QTest.qWait(300)
                print("PASS internal routing, native settings and actions, history, split sizing, private isolation, status tooltip, reorder, close")
                outcome.append(True)
            except Exception:
                traceback.print_exc()
            finally:
                window.close()
                app.quit()

        QTimer.singleShot(400, run)
        QTimer.singleShot(15000, app.quit)

    desktop.main([], folder=Path(directory), on_ready=ready)
    server.shutdown()
    raise SystemExit(0 if outcome else 1)
