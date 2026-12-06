"""Exercise the original uBlock Origin Lite popup on a regular test page."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QSettings, QTimer, QUrl
from PyQt6.QtWebEngineWidgets import QWebEngineView
from iga_browser import desktop, extensions
from iga_browser.extension_downloads import UBLOCK_LITE_ID
from iga_browser.extension_toolbar import ExtensionToolbar


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>Regular test page</title>")

    def log_message(self, *_args):
        pass


def check_popup(folder, address, addon, screenshot=None):
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("iga_keep_site_data", True)
    settings.setValue(extensions.PROFILE_SETTING, True)
    settings.sync()
    result = []

    def ready(app, window):
        browser = window.centralWidget()
        QTimer.singleShot(27000, window.close)

        def start():
            if not browser.session_ready():
                QTimer.singleShot(80, start)
                return
            controller = browser.chrome_extensions
            controller.manager.installFinished.connect(installed)
            controller.manager.installExtension(str(addon))

        def installed(info):
            if info.error() or info.id() != UBLOCK_LITE_ID:
                result.append(info.error() or "Unexpected extension ID")
                window.close()
                return
            browser.chrome_extensions.set_enabled(info, True)
            browser.open_extension_tab()
            regular = browser.agent_view()
            regular.loadFinished.connect(lambda ok: QTimer.singleShot(350, open_popup)
                                         if ok and regular.url().toString() == address else None)
            regular.setUrl(QUrl(address))

        def open_popup():
            toolbar = window.findChild(ExtensionToolbar)
            toolbar.buttons[UBLOCK_LITE_ID].click()
            dialog = browser.chrome_extensions.control_dialogs[UBLOCK_LITE_ID]
            web = dialog.findChild(QWebEngineView)

            def capture(attempts):
                def inspected(fields):
                    if fields and fields.get("ready"):
                        result.append(fields)
                        if screenshot:
                            def save_screenshot():
                                dialog.grab().save(str(screenshot))
                                window.close()

                            QTimer.singleShot(650, save_screenshot)
                        else:
                            window.close()
                    elif attempts:
                        QTimer.singleShot(200, lambda: capture(attempts - 1))
                    else:
                        result.append(fields or "Popup did not load")
                        window.close()

                web.page().runJavaScript('''(() => {
                    const label = document.querySelector('#filteringModeText label')?.textContent.trim();
                    const hostname = document.querySelector('#hostname')?.textContent.trim();
                    const localized = chrome.i18n?.getMessage('popupFilteringModeLabel');
                    const slider = document.querySelector('.filteringModeSlider');
                    return {hostname, label, localized, ready:
                        document.documentElement.classList.contains('isHTTP') &&
                        hostname === '127.0.0.1' && !!localized && label === localized &&
                        slider && getComputedStyle(slider).visibility === 'visible'};
                })()''', inspected)

            QTimer.singleShot(400, lambda: capture(65))

        QTimer.singleShot(80, start)

    desktop.main([], folder=folder, on_ready=ready)
    return bool(result and isinstance(result[0], dict) and result[0].get("ready")), result


if __name__ == "__main__":
    addon = Path(sys.argv[1]).resolve()
    screenshot = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    with TemporaryDirectory(prefix="iga-ublock-popup-", ignore_cleanup_errors=True) as folder, \
            ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            ok, result = check_popup(Path(folder), f"http://127.0.0.1:{server.server_port}/", addon, screenshot)
        finally:
            server.shutdown()
    assert ok, result
    print("PASS uBlock Origin Lite displayed the site and localized filtering controls.")
