"""Open Nord Account sign-in from the original NordVPN extension in IGA."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


NORDVPN_ID = "fjoaledfpmneenckfbpdfhkmimnjocfa"

POPUP_CHECK = r"""
(() => {
    if (document.readyState === "loading") return null;
    const buttons = [...document.querySelectorAll("button, a, [role=button]")];
    const signIn = buttons.find(button =>
        !button.disabled && button.getClientRects().length &&
        /^(logs*in|signs*in)(?:s+tos+nordvpn)?$/i.test(
            (button.getAttribute("aria-label") || button.textContent).trim()
        )
    );
    if (!signIn) return null;
    if (typeof chrome.windows?.getCurrent !== "function" ||
        typeof chrome.tabs?.create !== "function" ||
        typeof chrome.webNavigation?.onCommitted?.addListener !== "function" ||
        typeof chrome.proxy?.settings?.get !== "function" ||
        typeof chrome.privacy?.network?.webRTCIPHandlingPolicy?.get !== "function") {
        return "required-browser-apis-unavailable";
    }
    signIn.click();
    return "sign-in-requested";
})()
"""


def manifest_id(manifest):
    key = base64.b64decode(manifest["key"], validate=True)
    return hashlib.sha256(key).hexdigest()[:32].translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))


def run(addon, profile):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from PyQt6.QtCore import QSettings, QStandardPaths, QTimer, QUrl
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from iga_browser import desktop, extensions
    from iga_browser.extension_tabs import TAB_ID_PROPERTY

    QStandardPaths.setTestModeEnabled(True)
    prefs = QSettings(str(profile / "settings.ini"), QSettings.Format.IniFormat)
    prefs.setValue("browser_setup_seen", True)
    prefs.setValue("iga_keep_site_data", True)
    prefs.setValue(extensions.PROFILE_SETTING, True)
    prefs.sync()
    result = {"sign_in_requested": False, "nord_account_tab": False}

    def ready(app, window):
        browser = window.centralWidget()
        timeout = QTimer(window, singleShot=True)

        def finish(error=None):
            if error:
                result["error"] = error
            timeout.stop()
            window.close()
            app.quit()

        def find_account_tab():
            host = browser.chrome_extensions.tab_host
            for row in host.tabs():
                address = QUrl(row["url"])
                domain = address.host().casefold().rstrip(".")
                if address.scheme() == "https" and (
                    domain == "nordaccount.com" or domain.endswith(".nordaccount.com")
                ):
                    if row["status"] != "complete":
                        break
                    view = next((view for view in browser.findChildren(QWebEngineView)
                                 if view.page().property(TAB_ID_PROPERTY) == row["id"]), None)
                    if view is not None:
                        view.page().runJavaScript(r"""
                            location.protocol === "https:" &&
                            /(^|\.)nordaccount\.com$/i.test(location.hostname) &&
                            document.readyState === "complete" &&
                            !document.querySelector("#main-frame-error")
                        """, verified_account_page)
                        return
            QTimer.singleShot(100, find_account_tab)

        def verified_account_page(loaded):
            if loaded:
                result["nord_account_tab"] = True
                finish()
            else:
                QTimer.singleShot(100, find_account_tab)

        def inspect_popup(view):
            if view.url().scheme() != "chrome-extension":
                QTimer.singleShot(100, lambda: inspect_popup(view))
                return

            def checked(value):
                if value == "sign-in-requested":
                    result["sign_in_requested"] = True
                    find_account_tab()
                elif value:
                    finish(value)
                else:
                    QTimer.singleShot(100, lambda: inspect_popup(view))

            view.page().runJavaScript(POPUP_CHECK, checked)

        def start():
            if not browser.session_ready():
                QTimer.singleShot(50, start)
                return
            controller = browser.chrome_extensions
            if controller is None or controller.tab_host is None:
                finish("IGA's native extension tab host did not start")
                return
            manager = controller.manager

            def enabled():
                info = next((item for item in manager.extensions() if item.id() == NORDVPN_ID), None)
                if info is None or not info.isLoaded():
                    finish("The NordVPN extension is absent from the IGA profile")
                    return
                manager.setExtensionEnabled(info, True)
                controller.open_controls(window, info, browser.open_external)
                popup = controller.control_dialogs.get(NORDVPN_ID)
                view = popup.findChild(QWebEngineView) if popup is not None else None
                if view is None:
                    finish("IGA could not open the NordVPN controls")
                    return
                QTimer.singleShot(250, lambda: inspect_popup(view))

            def loaded(info):
                manager.loadFinished.disconnect(loaded)
                if not info.isLoaded() or info.id() != NORDVPN_ID:
                    finish("IGA did not load the expected NordVPN extension")
                    return
                QTimer.singleShot(0, enabled)

            manager.loadFinished.connect(loaded)
            manager.loadExtension(str(addon))

        timeout.timeout.connect(lambda: finish("Timed out before a Nord Account tab finished loading"))
        timeout.start(45000)
        QTimer.singleShot(100, start)

    desktop.main([], folder=profile, on_ready=ready)
    print(json.dumps(result), flush=True)
    return result["sign_in_requested"] and result["nord_account_tab"] and "error" not in result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addon", type=Path, help="Unpacked NordVPN extension from the verified vendor CRX")
    args = parser.parse_args()
    addon = args.addon.resolve()
    manifest = json.loads((addon / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("manifest_version") != 3 or manifest_id(manifest) != NORDVPN_ID:
        parser.error("The extension does not declare the pinned NordVPN ID")
    with TemporaryDirectory(prefix="iga-nordvpn-preflight-", ignore_cleanup_errors=True) as root:
        passed = run(addon, Path(root))
    raise SystemExit(0 if passed else 1)
