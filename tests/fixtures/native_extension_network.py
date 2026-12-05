"""Run a native extension network check using only loopback servers."""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from socketserver import TCPServer
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4


@contextmanager
def serve(respond):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, headers, body = respond(self.path, self.headers)
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    class Loopback(ThreadingHTTPServer):
        def server_bind(self):
            TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address

    with Loopback(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def ok(body, content_type="text/html"):
    return 200, {"Content-Type": content_type, "Cache-Control": "no-store"}, body.encode()


def make_dnr_extension(directory):
    manifest = {
        "name": "IGA request rule fixture",
        "version": "1.0",
        "manifest_version": 3,
        "permissions": ["declarativeNetRequest"],
        "declarative_net_request": {
            "rule_resources": [{"id": "test", "enabled": True, "path": "rules.json"}],
        },
    }
    rules = [{
        "id": 1,
        "priority": 1,
        "action": {"type": "block"},
        "condition": {"urlFilter": "||101com.com^", "resourceTypes": ["script"]},
    }]
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "rules.json").write_text(json.dumps(rules), encoding="utf-8")


def make_proxy_extension(directory, port):
    manifest = {
        "name": "IGA proxy API fixture",
        "version": "1.0",
        "manifest_version": 3,
        "permissions": ["privacy", "proxy", "webRequest", "webRequestAuthProvider"],
        "host_permissions": ["http://regular.iga.test/*"],
        "action": {"default_popup": "popup.html"},
        "background": {"service_worker": "background.js"},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "popup.html").write_text('<body><script src="popup.js"></script></body>', encoding="utf-8")
    (directory / "popup.js").write_text(f"""
        async function configure() {{
            const state = {{
                windows: typeof chrome.windows?.getCurrent === "function",
                proxy: typeof chrome.proxy?.settings?.set === "function",
                privacy: typeof chrome.privacy?.network?.webRTCIPHandlingPolicy?.set === "function",
                authListener: typeof chrome.webRequest?.onAuthRequired?.addListener === "function",
            }};
            try {{
                state.windowType = state.windows ? (await chrome.windows.getCurrent()).type : null;
                if (state.privacy) {{
                    const policy = chrome.privacy.network.webRTCIPHandlingPolicy;
                    await policy.set({{value: "disable_non_proxied_udp", scope: "regular_only"}});
                    state.privacyPolicy = (await policy.get({{incognito: false}})).value;
                }}
                if (state.proxy) {{
                    const changed = new Promise(resolve => {{
                        const listener = details => {{
                            chrome.proxy.settings.onChange.removeListener(listener);
                            resolve(details.value?.mode ?? null);
                        }};
                        chrome.proxy.settings.onChange.addListener(listener);
                        setTimeout(() => {{
                            chrome.proxy.settings.onChange.removeListener(listener);
                            resolve(null);
                        }}, 1500);
                    }});
                    const pac = "function FindProxyForURL(url, host) {{ return host === 'regular.iga.test'"
                        + " ? 'PROXY 127.0.0.1:{port}' : 'DIRECT'; }}";
                    await chrome.proxy.settings.set({{value: {{mode: "pac_script",
                        pacScript: {{data: pac, mandatory: true}}}}, scope: "regular_only"}});
                    const settings = await chrome.proxy.settings.get({{incognito: false}});
                    state.control = settings.levelOfControl;
                    state.proxyChange = await changed;
                }}
            }} catch (error) {{
                state.error = String(error);
            }}
            document.body.textContent = JSON.stringify(state);
        }}
        configure();
    """, encoding="utf-8")
    (directory / "background.js").write_text("""
        chrome.webRequest.onAuthRequired.addListener((details, respond) => {
            if (details.isProxy) {
                respond({authCredentials: {username: "iga", password: "fixture"}});
            } else {
                respond({});
            }
        }, {urls: ["http://regular.iga.test/*"]}, ["asyncBlocking"]);
    """, encoding="utf-8")


def run(mode, addon, port, check):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    resolver = 'MAP regular.iga.test 127.0.0.1, MAP 101com.com 127.0.0.1, MAP * ~NOTFOUND'
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f'--disable-gpu --host-resolver-rules="{resolver}"'
    if mode == "dnr":
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] += " --no-proxy-server"

    from PyQt6.QtCore import QCoreApplication, QEvent, QStandardPaths, Qt, QTimer, QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, qWebEngineChromiumVersion
    from PyQt6.QtWidgets import QApplication

    print(f"Chromium {qWebEngineChromiumVersion()}", flush=True)
    QStandardPaths.setTestModeEnabled(True)
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication([sys.argv[0]])
    app.setOrganizationName("IGA network smoke")
    app.setApplicationName("Native extensions")
    regular = QWebEngineProfile(f"network-{uuid4().hex}", app)
    private = QWebEngineProfile(app)
    manager = regular.extensionManager()
    pages = {name: QWebEnginePage(profile, app) for name, profile in (
        ("regular", regular), ("private", private), ("controls", regular)
    )}
    results = {}
    errors = []

    def visit(phase, next_step, scope="regular"):
        page = pages[scope]
        expression = ("document.documentElement.dataset.adRan ?? null" if mode == "dnr"
                      else "document.body.textContent.trim()")

        def loaded(success):
            page.loadFinished.disconnect(loaded)
            if success:
                page.runJavaScript(expression, collect)
            else:
                errors.append(f"{phase} page did not load")
                app.quit()

        def collect(value):
            results[phase] = value
            QTimer.singleShot(0, next_step)

        page.loadFinished.connect(loaded)
        page.load(QUrl(f"http://regular.iga.test:{port}/{phase}"))

    def disabled():
        manager.setExtensionEnabled(extension, False)
        QTimer.singleShot(500, lambda: visit("disabled", app.quit))

    def enabled():
        visit("enabled", lambda: visit("private", disabled, "private"))

    def open_controls():
        controls = pages["controls"]
        controls.load(extension.actionPopupUrl())

        def wait_for_config(attempts=30):
            def poll(value):
                if value or attempts <= 1:
                    results["proxy_api"] = json.loads(value) if value else None
                    enabled()
                else:
                    QTimer.singleShot(100, lambda: wait_for_config(attempts - 1))

            controls.runJavaScript("document.body?.textContent.trim()", poll)

        QTimer.singleShot(100, wait_for_config)

    def activate(key):
        nonlocal extension
        extension = next((item for item in manager.extensions() if item.isLoaded() and item.id() == key), None)
        if extension is None:
            errors.append("Loaded extension is absent from the profile")
            app.quit()
            return
        manager.setExtensionEnabled(extension, True)
        QTimer.singleShot(700, enabled if mode == "dnr" else open_controls)

    def loaded(info):
        if not info.isLoaded():
            errors.append(info.error())
            app.quit()
            return
        key = info.id()
        QTimer.singleShot(0, lambda: activate(key))

    extension = None
    manager.loadFinished.connect(loaded)
    QTimer.singleShot(0, lambda: visit("baseline", lambda: manager.loadExtension(str(addon))))
    timeout = QTimer()
    timeout.setSingleShot(True)

    def timed_out():
        errors.append("Timed out")
        app.quit()

    timeout.timeout.connect(timed_out)
    timeout.start(16000)
    app.exec()
    timeout.stop()
    for page in pages.values():
        page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    print(json.dumps({"pages": results, "errors": errors}), flush=True)
    return not errors and check(results)


def dnr_check(addon):
    hits = []

    def respond(path, _headers):
        if path.startswith("/ad/"):
            hits.append(path.removeprefix("/ad/"))
            return ok("document.documentElement.dataset.adRan = 'yes';", "application/javascript")
        return ok(f'<script src="http://101com.com:{port}/ad{path}"></script>')

    def check(results):
        print(f"Ad requests reaching loopback: {hits}", flush=True)
        return results == {"baseline": "yes", "enabled": None, "private": "yes", "disabled": "yes"} and (
            hits == ["baseline", "private", "disabled"]
        )

    with serve(respond) as port:
        return run("dnr", addon, port, check)


def proxy_check(directory):
    hits = []

    def proxy(path, headers):
        authenticated = headers.get("Proxy-Authorization") == "Basic aWdhOmZpeHR1cmU="
        hits.append((path, authenticated))
        if not authenticated:
            return 407, {"Proxy-Authenticate": 'Basic realm="IGA test"'}, b""
        return ok("proxied")

    def check(results):
        print(f"Requests reaching proxy (URL, authenticated): {hits}", flush=True)
        url = f"http://regular.iga.test:{port}/enabled"
        api = results.get("proxy_api", {})
        return (
            api == {"windows": True, "proxy": True, "privacy": True, "authListener": True,
                    "windowType": "normal", "privacyPolicy": "disable_non_proxied_udp",
                    "control": "controlled_by_this_extension", "proxyChange": "pac_script"}
            and results.get("baseline") == results.get("private") == results.get("disabled") == "direct"
            and results.get("enabled") == "proxied"
            and hits == [(url, False), (url, True)]
        )

    with serve(proxy) as proxy_port, serve(lambda *_: ok("direct")) as port:
        make_proxy_extension(directory, proxy_port)
        return run("proxy", directory, port, check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    probes = parser.add_subparsers(dest="mode", required=True)
    dnr = probes.add_parser("dnr", help="Test a static MV3 rule blocking 101com.com scripts")
    dnr.add_argument("addon", type=Path, nargs="?", help="Use an unpacked extension instead of the fixture")
    probes.add_parser("proxy", help="Test PAC and a 407 challenge without vendor credentials")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="iga-network-fixture-") as directory:
        directory = Path(directory)
        if args.mode == "dnr":
            if args.addon is None:
                make_dnr_extension(directory)
            addon = args.addon.resolve() if args.addon else directory
            passed = dnr_check(addon)
        else:
            passed = proxy_check(directory)
    raise SystemExit(0 if passed else 1)
