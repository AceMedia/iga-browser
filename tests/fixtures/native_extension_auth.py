"""Exercise a late callback to an extension worker using only a loopback site."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch


@contextmanager
def login_site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            data = b"<title>IGA extension sign-in fixture</title>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def run():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from PyQt6.QtCore import QSettings, QTimer, QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from iga_browser import desktop, extensions, extension_tabs

    passed = []
    with login_site() as site, TemporaryDirectory(prefix="iga-extension-auth-", ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        addon = root / "addon"
        addon.mkdir()
        login = site + "/login"
        callback = site + "/success"
        (addon / "manifest.json").write_text(json.dumps({
            "manifest_version": 3, "name": "IGA sign-in fixture", "version": "1.0",
            "permissions": ["tabs"], "background": {"service_worker": "worker.js"},
        }), encoding="utf-8")
        (addon / "launch.html").write_text("<title>Fixture launcher</title>", encoding="utf-8")
        (addon / "worker.js").write_text(f"""
            let pending = null;
            chrome.runtime.onMessage.addListener((message, sender, respond) => {{
                if (message !== 'start') return false;
                chrome.tabs.onUpdated.addListener((tabId, change) => {{
                    if (pending === tabId && change.url === {json.dumps(callback)}) {{
                        chrome.tabs.remove(tabId);
                    }}
                }});
                chrome.tabs.create({{url: {json.dumps(login)}}}).then(tab => {{
                    pending = tab.id;
                    respond(true);
                }});
                return true;
            }});
        """, encoding="utf-8")
        prefs = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
        prefs.setValue("iga_keep_site_data", True)
        prefs.setValue(extensions.PROFILE_SETTING, True)
        prefs.sync()

        def ready(app, window):
            browser = window.centralWidget()
            QTimer.singleShot(65000, app.quit)

            def install():
                if not browser.session_ready():
                    QTimer.singleShot(100, install)
                    return
                manager = browser.chrome_extensions.manager
                manager.installFinished.connect(installed)
                manager.installExtension(str(addon))

            def installed(info):
                assert not info.error(), info.error()
                controller = browser.chrome_extensions
                controller.set_enabled(info, True)
                extension_tabs.NORDVPN_ID = info.id()  # Stand in for the signed vendor ID in this profile only.
                launcher = QWebEnginePage(controller.profile, browser)
                controller.tab_host.bind(launcher)

                def loaded(ok):
                    assert ok
                    launcher.runJavaScript("chrome.runtime.sendMessage('start').then(ok => "
                                          "document.title = ok ? 'started' : 'failed')")

                def title_changed(title):
                    if title == "started":
                        launcher.deleteLater()
                        # Chromium can suspend an idle MV3 worker after 30 seconds.
                        QTimer.singleShot(43000, finish_sign_in)

                launcher.titleChanged.connect(title_changed)
                launcher.loadFinished.connect(loaded)
                launcher.load(QUrl(f"chrome-extension://{info.id()}/launch.html"))

            def finish_sign_in():
                view = browser.agent_view()
                assert view.url() == QUrl(login)
                page = view.page()
                assert page.property(extension_tabs.AUTH_WORKER_PROPERTY) == extension_tabs.NORDVPN_ID
                assert not page.acceptNavigationRequest(
                    QUrl("nordvpn://fixture"), page.NavigationType.NavigationTypeLinkClicked, True)
                view.setUrl(QUrl(callback))
                QTimer.singleShot(3000, verify)

            def verify():
                passed.append(window.caption_tabs.count() == 1 and callback not in browser.session_urls())
                window.close()

            QTimer.singleShot(100, install)

        with patch.object(extension_tabs, "is_nord_account", side_effect=lambda url: url == QUrl(login)):
            desktop.main([], folder=root, on_ready=ready)
    assert passed == [True], "The delayed callback did not reach the original extension worker."
    print("PASS: delayed sign-in callback reached the original worker and closed its IGA tab.")


if __name__ == "__main__":
    run()
