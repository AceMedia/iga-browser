"""Install a compatible extension through IGA and verify native tab scope."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from socketserver import TCPServer
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class LoopbackServer(ThreadingHTTPServer):
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/sign-in":
            self.send_response(302)
            self.send_header("Location", "/signed-in")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>IGA extension test</title><p>Native IGA tab</p>")

    def log_message(self, *_args):
        pass


if len(sys.argv) == 1:
    with TemporaryDirectory(prefix="iga-extensions-test-", ignore_cleanup_errors=True) as root, \
         LoopbackServer(("127.0.0.1", 0), Fixture) as server:
        root = Path(root)
        (root / "addon").mkdir()
        (root / "addon" / "manifest.json").write_text("""
        {
          "manifest_version": 3, "name": "IGA native scope test", "version": "1.0",
          "content_scripts": [{"matches": ["http://127.0.0.1/*"], "js": ["mark.js"], "run_at": "document_end"}],
          "permissions": ["storage"],
          "action": {"default_popup": "controls.html"}
        }
        """, encoding="utf-8")
        (root / "addon" / "mark.js").write_text("document.documentElement.dataset.igaAddon = 'enabled';",
                                               encoding="utf-8")
        (root / "addon" / "controls.html").write_text(
            '<title>Extension controls</title><script src="storage.js" defer></script>', encoding="utf-8")
        (root / "addon" / "storage.js").write_text("""
            chrome.storage.local.get('test').then(async ({test}) => {
                if (test === 'saved-config') {
                    document.title = 'saved-config';
                } else {
                    await chrome.storage.local.set({test: 'saved-config'});
                    document.title = 'initialized';
                }
            }).catch(error => { document.title = String(error); });
        """, encoding="utf-8")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for mode in ("install", "reopen", "off", "reopen"):
                subprocess.run([sys.executable, __file__, str(root), str(server.server_port), mode],
                               check=True, timeout=90)
        finally:
            server.shutdown()
            thread.join()
    raise SystemExit(0)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
if sys.platform.startswith("linux"):
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PyQt6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QSettings, QStandardPaths, QTimer, Qt, QUrl
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QFileDialog, QListWidget, QMessageBox, QPushButton

from iga_browser import desktop, dialogs, extensions
from iga_browser.extension_toolbar import ExtensionToolbar

root = Path(sys.argv[1])
origin = "http://127.0.0.1:" + sys.argv[2]
mode = sys.argv[3]
profile = root / "profile"
profile.mkdir(exist_ok=True)
prefs = QSettings(str(profile / "settings.ini"), QSettings.Format.IniFormat)
prefs.setValue("iga_keep_site_data", True)
prefs.setValue(extensions.PROFILE_SETTING, mode != "off")
prefs.sync()
QStandardPaths.setTestModeEnabled(True)
results = {}
errors = []


def ready(app, window):
    page = window.centralWidget()

    def finish():
        timer.stop()
        window.close()
        app.quit()

    def start():
        if not page.session_ready():
            QTimer.singleShot(50, start)
            return
        if mode == "install":
            def interact():
                dialog = app.activeModalWidget()
                if dialog is None:
                    return
                try:
                    buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
                    listing = dialog.findChild(QListWidget)
                    if listing.count() and not getattr(dialog, "opened_controls", False):
                        dialog.opened_controls = True
                        listing.setCurrentRow(0)
                        buttons["Enable"].click()
                        assert "Enabled" in listing.item(0).text()
                        buttons["Open controls"].click()
                    elif not getattr(dialog, "requested", False):
                        dialog.requested = True
                        buttons["Install unpacked…"].click()
                except Exception as error:
                    errors.append(repr(error))
                    dialog.reject()
                    QTimer.singleShot(0, finish)

            timer.timeout.connect(interact)
            timer.start(50)
            action = next(action for item in window.iga_settings_menu.actions() if item.text() == "Chrome extensions"
                          for action in item.menu().actions() if action.text() == "Manage extensions…")
            with (patch.object(QFileDialog, "getExistingDirectory", return_value=str(root / "addon")),
                  patch.object(dialogs, "question", return_value=QMessageBox.StandardButton.Yes)):
                action.trigger()
            timer.stop()
            if errors:
                return

            verify_controls()
        elif mode == "reopen":
            controller = page.chrome_extensions
            extension = next((item for item in controller.installed().values() if item.isEnabled()), None)
            if extension is None:
                QTimer.singleShot(50, start)
                return
            page.open_extension_tab()
            controller.open_controls(window, extension, page.open_extension_tab)
            verify_controls()
        else:
            assert page.chrome_extensions is None
            verify_tabs()

    def verify_controls():
        def verify():
            popup = next((dialog for dialog in app.topLevelWidgets()
                          if dialog.windowTitle() == "IGA native scope test"), None)
            if popup is None:
                errors.append("Extension controls did not open in IGA")
                finish()
                return
            controls_view = popup.findChild(QWebEngineView)
            title = controls_view.title()
            if (title in ("", "Extension controls", controls_view.url().toString())
                    or controls_view.url().scheme() != "chrome-extension"):
                QTimer.singleShot(50, verify)
                return
            expected = "initialized" if mode == "install" else "saved-config"
            if title != expected:
                errors.append(f"Extension storage returned {title!r}, expected {expected!r}")
                finish()
                return
            popup.close()
            verify_tabs()

        QTimer.singleShot(50, verify)

    def verify_tabs():
        def verify_host():
            controller = page.chrome_extensions
            host = controller.tab_host
            extension = next(item for item in controller.installed().values() if item.isEnabled())

            def command(method, arguments, can_read=True):
                request = json.dumps({"extension": extension.id(), "method": method,
                                      "arguments": arguments, "canReadTabs": can_read})
                return json.loads(QMetaObject.invokeMethod(
                    host, "dispatchExtensionBrowserCommand", Qt.ConnectionType.DirectConnection,
                    Q_RETURN_ARG(str), Q_ARG(str, request),
                ))

            current = command("windows.getCurrent", [{"populate": True}])["result"]
            assert current["type"] == "normal"
            focused = command("windows.update", [current["id"], {"focused": True}])
            assert focused.get("result", {}).get("id") == current["id"], focused
            assert {tab["url"] for tab in current["tabs"]} == {origin + "/first", origin + "/second"}
            assert all("url" not in tab for tab in command("tabs.query", [{}], False)["result"])
            assert page.agent_view().page().profile().isOffTheRecord()
            login = command("tabs.create", [{"url": origin + "/sign-in", "active": False}])["result"]
            assert not login["active"]
            assert page.agent_view().page().profile().isOffTheRecord()
            assert "error" in command("tabs.create", [{"url": "file:///private.txt"}])

            def check_redirect():
                try:
                    tab = command("tabs.get", [login["id"]])["result"]
                    if tab.get("url") != origin + "/signed-in" or tab["status"] != "complete":
                        QTimer.singleShot(30, check_redirect)
                        return
                    assert not tab["active"]
                    assert page.agent_view().page().profile().isOffTheRecord()
                    assert command("tabs.remove", [login["id"]]) == {"result": None}
                    assert "error" in command("tabs.get", [login["id"]])
                except Exception as error:
                    errors.append(repr(error))
                # Close the window on its own event after completing the extension command.
                QTimer.singleShot(0, finish)

            check_redirect()

        def check(view, label, *, navigate=True):
            url = QUrl(origin + "/" + label)

            def loaded(ok):
                if view.url() != url:
                    return
                view.loadFinished.disconnect(loaded)

                def read_marker():
                    view.page().runJavaScript("document.documentElement.dataset.igaAddon || null", marker_read)

                def marker_read(value):
                    if ok and mode != "off" and label in ("first", "second") and value is None:
                        # The renderer can deliver loadFinished before running the document_end script.
                        QTimer.singleShot(30, read_marker)
                        return
                    store(label, value, ok)

                read_marker()

            view.loadFinished.connect(loaded)
            if navigate:
                view.setUrl(url)

        def store(label, value, ok):
            results[label] = value
            if not ok:
                errors.append(f"{label} failed to load")
            if len(results) == 4:
                if mode != "off":
                    try:
                        verify_host()
                        return
                    except Exception as error:
                        errors.append(repr(error))
                QTimer.singleShot(0, finish)

        toolbar = window.findChild(ExtensionToolbar)
        if mode != "off":
            assert page.agent_is_extension() and toolbar.isVisible()
            assert page.agent_view().page().profile() is page.chrome_extensions.profile
        check(page.agent_view(), "first")
        open_second = page.open_external if mode == "off" else page.open_extension_tab
        open_second(origin + "/second")
        check(page.agent_view(), "second", navigate=False)
        page.open_external(origin + "/ordinary")
        check(page.agent_view(), "ordinary", navigate=False)
        assert not page.agent_is_extension() and (toolbar is None or not toolbar.isVisible())
        page.open_private_tab()
        assert not page.agent_is_extension() and (toolbar is None or not toolbar.isVisible())
        check(page.agent_view(), "private")

    def timeout():
        errors.append(f"Timed out in {mode}: {results!r}")
        if dialog := app.activeModalWidget():
            dialog.reject()
        finish()

    timer = QTimer(window)
    QTimer.singleShot(100, start)
    QTimer.singleShot(75000, timeout)


desktop.main([], folder=profile, on_ready=ready)
expected = "enabled" if mode != "off" else None
assert not errors, errors
assert results == {"first": expected, "second": expected, "ordinary": None, "private": None}, results
print(f"{mode}: {results}", flush=True)
