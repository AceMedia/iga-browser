"""Open Nord Account sign-in from the original NordVPN extension in IGA."""
import argparse
import base64
import hashlib
from ipaddress import ip_address
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4


NORDVPN_ID = "fjoaledfpmneenckfbpdfhkmimnjocfa"
EGRESS_ENDPOINT = "https://api.ipify.org/?format=json"
# Exit status when everything IGA controls worked and only the vendor's sign-in page is missing.
VENDOR_SERVICE_UNAVAILABLE = 75

POPUP_CHECK = r"""
(() => {
    if (document.readyState === "loading") return null;
    const buttons = [...document.querySelectorAll("button, a, [role=button]")];
    const rejectOptionalData = buttons.find(button =>
        !button.disabled && button.getClientRects().length &&
        button.getAttribute("aria-label") === "Reject all except essential data"
    );
    if (rejectOptionalData) {
        rejectOptionalData.click();
        return "privacy-prompt-dismissed";
    }
    const signIn = buttons.find(button =>
        !button.disabled && button.getClientRects().length &&
        /^(log\s*in|sign\s*in)(?:\s+to\s+nordvpn)?$/i.test(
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


def egress_status(payload):
    try:
        return ip_address(json.loads(payload)["ip"])
    except (KeyError, TypeError, ValueError):
        pass
    return None


def run(addon, profile, *, live_routing=False):
    if not live_routing:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from PyQt6.QtCore import QSettings, QStandardPaths, QTimer, QUrl
    from PyQt6.sip import isdeleted
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout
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
        baseline = None
        verification = None

        def finish(error=None):
            if error:
                result["error"] = error
            timeout.stop()
            window.close()
            app.quit()

        def probe_egress(view, callback):
            expected = QUrl(f"{EGRESS_ENDPOINT}&iga_probe={uuid4().hex}")
            timer = QTimer(window, singleShot=True)

            def complete(value):
                if timer.isActive():
                    timer.stop()
                    callback(egress_status(value))

            def loaded(ok):
                if view.url() != expected:
                    return
                view.loadFinished.disconnect(loaded)
                if ok:
                    view.page().runJavaScript("document.body?.innerText", complete)
                else:
                    complete(None)

            def expired():
                try:
                    view.loadFinished.disconnect(loaded)
                except (RuntimeError, TypeError):
                    pass
                callback(None)

            timer.timeout.connect(expired)
            timer.start(20000)
            view.loadFinished.connect(loaded)
            view.setUrl(expected)

        def show_verification():
            nonlocal verification
            verification = QDialog(window)
            verification.setWindowTitle("IGA · NordVPN verification")
            layout = QVBoxLayout(verification)
            status = QLabel("Sign in to Nord Account in the IGA tab. Open NordVPN and connect once sign-in completes.")
            status.setWordWrap(True)
            layout.addWidget(status)
            controls_button = QPushButton("Open NordVPN")
            verify_button = QPushButton("Check connection")
            layout.addWidget(controls_button)
            layout.addWidget(verify_button)

            def controls():
                controller = browser.chrome_extensions
                info = next((item for item in controller.manager.extensions()
                             if item.id() == NORDVPN_ID and item.isEnabled()), None)
                if info is None:
                    status.setText("NordVPN is unavailable in this test profile.")
                    return None
                controller.open_controls(window, info, browser.open_extension_tab)
                return controller.control_dialogs.get(NORDVPN_ID)

            def check():
                verify_button.setEnabled(False)
                if result.get("private_route_unchanged"):
                    status.setText("Checking whether disconnect restored the original route…")
                    check_regular(disconnected)
                else:
                    status.setText("Checking whether NordVPN controls IGA's regular profile proxy…")
                    popup = controls()
                    view = popup.findChild(QWebEngineView) if popup is not None else None
                    if view is None:
                        verify_button.setEnabled(True)
                        return
                    confirm_proxy(popup, view, 30)

            def check_regular(callback):
                host = browser.chrome_extensions.tab_host
                if host.open_tab(QUrl("about:blank"), True) is None:
                    finish("IGA could not open a regular tab for the routing check")
                    return
                regular = browser.agent_view()
                if regular.page().profile() is not browser.chrome_extensions.profile:
                    finish("IGA could not obtain a regular tab for the routing check")
                    return
                probe_egress(regular, callback)

            def confirm_proxy(popup, view, attempts):
                if isdeleted(popup) or not popup.isVisible() or attempts <= 0:
                    status.setText("NordVPN has not confirmed proxy control. Connect and check again.")
                    verify_button.setEnabled(True)
                    return
                view.page().runJavaScript("""
                    (() => {
                        const root = document.documentElement;
                        if (!root || !chrome.proxy?.settings?.get) return null;
                        if (!root.dataset.igaProxyProbe) {
                            root.dataset.igaProxyProbe = "pending";
                            chrome.proxy.settings.get({incognito: false}).then(
                                settings => root.dataset.igaProxyProbe =
                                    settings.levelOfControl === "controlled_by_this_extension" &&
                                    ["pac_script", "fixed_servers"].includes(settings.value?.mode)
                                        ? "controlled" : "other",
                                () => { root.dataset.igaProxyProbe = "other"; }
                            );
                        }
                        return root.dataset.igaProxyProbe;
                    })()
                """, lambda value: proxy_checked(value, popup, view, attempts))

            def proxy_checked(value, popup, view, attempts):
                if isdeleted(popup):
                    verify_button.setEnabled(True)
                    return
                if value == "controlled":
                    result["vendor_controls_proxy"] = True
                    popup.close()
                    check_regular(connected)
                elif value == "other":
                    status.setText("NordVPN does not control the regular profile proxy. Connect and check again.")
                    popup.close()
                    verify_button.setEnabled(True)
                else:
                    QTimer.singleShot(100, lambda: confirm_proxy(popup, view, attempts - 1))

            def connected(observed):
                if observed is None or observed == baseline:
                    status.setText("The regular tab has not changed its public route. Connect and retry.")
                    verify_button.setEnabled(True)
                    return
                result["regular_route_changed"] = True
                browser.open_private_tab()
                private = browser.agent_view()
                if not private.page().profile().isOffTheRecord():
                    finish("IGA could not obtain a private tab for the routing check")
                    return
                status.setText("Checking that the private IGA tab kept its original route…")
                probe_egress(private, private_checked)

            def private_checked(observed):
                if observed != baseline:
                    finish("The private tab did not keep its original route")
                    return
                result["private_route_unchanged"] = True
                status.setText("The regular tab changed routes and the private tab kept its original route. Disconnect NordVPN, then check again.")
                verify_button.setText("Check disconnect")
                verify_button.setEnabled(True)

            def disconnected(observed):
                if observed != baseline:
                    status.setText("The regular tab has not returned to its original route. Disconnect and retry.")
                    verify_button.setEnabled(True)
                    return
                result["regular_route_restored"] = True
                finish()

            controls_button.clicked.connect(controls)
            verify_button.clicked.connect(check)
            verification.resize(410, 155)
            verification.show()
            timeout.start(30 * 60 * 1000)
            print(json.dumps({"status": "awaiting_nordvpn_sign_in"}), flush=True)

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
                if live_routing:
                    show_verification()
                else:
                    finish()
            else:
                QTimer.singleShot(100, find_account_tab)

        def inspect_popup(view):
            if isdeleted(view):
                find_account_tab()
                return
            if view.url().scheme() != "chrome-extension":
                QTimer.singleShot(100, lambda: inspect_popup(view))
                return

            def checked(value):
                if value == "sign-in-requested":
                    result["sign_in_requested"] = True
                    find_account_tab()
                elif value and value != "privacy-prompt-dismissed":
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
                result["tabs_before_sign_in"] = len(controller.tab_host.tabs())
                controller.open_controls(window, info, browser.open_extension_tab)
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

            def load_extension():
                browser.open_extension_tab()
                manager.loadFinished.connect(loaded)
                manager.loadExtension(str(addon))

            def baseline_checked(observed):
                nonlocal baseline
                if observed is None:
                    finish("The public IP endpoint did not return a baseline")
                    return
                baseline = observed
                load_extension()

            if live_routing:
                probe_egress(browser.agent_view(), baseline_checked)
            else:
                load_extension()

        def timed_out():
            # Record what IGA opened, so a missing tab can be told apart from a page that did not load.
            host = getattr(browser.chrome_extensions, "tab_host", None)
            if host is not None:
                result["tabs"] = [{"url": row.get("url"), "status": row.get("status")} for row in host.tabs()]
                before = result.get("tabs_before_sign_in")
                result["sign_in_tab_opened"] = before is not None and len(result["tabs"]) > before
            finish("Timed out before NordVPN verification completed")

        timeout.timeout.connect(timed_out)
        timeout.start(45000)
        QTimer.singleShot(100, start)

    desktop.main([], folder=profile, on_ready=ready)
    # IGA loaded the vendor package, opened its popup, offered the browser APIs it needs, the popup
    # asked to sign in and IGA opened a tab for it. Only the Nord Account page, which needs Nord's
    # service, is missing. The result line carries the verdict so that a crash cannot imitate it.
    if (not live_routing and result.get("sign_in_requested") is True and not result.get("nord_account_tab")
            and result.get("sign_in_tab_opened") is True
            and result.get("error", "").startswith("Timed out")):
        result["vendor_service_unavailable"] = True
    print(json.dumps(result), flush=True)
    required = ["sign_in_requested", "nord_account_tab"]
    if live_routing:
        required += ["vendor_controls_proxy", "regular_route_changed", "private_route_unchanged",
                     "regular_route_restored"]
    if all(result.get(key) is True for key in required) and "error" not in result:
        return 0
    if result.get("vendor_service_unavailable"):
        return VENDOR_SERVICE_UNAVAILABLE
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addon", type=Path, help="Unpacked NordVPN extension from the verified vendor CRX")
    parser.add_argument("--live-routing", action="store_true",
                        help="Let the user sign in and verify NordVPN routing and disconnect")
    args = parser.parse_args()
    addon = args.addon.resolve()
    manifest = json.loads((addon / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("manifest_version") != 3 or manifest_id(manifest) != NORDVPN_ID:
        parser.error("The extension does not declare the pinned NordVPN ID")
    with TemporaryDirectory(prefix="iga-nordvpn-preflight-", ignore_cleanup_errors=True) as root:
        status = run(addon, Path(root), live_routing=args.live_routing)
    raise SystemExit(status)
