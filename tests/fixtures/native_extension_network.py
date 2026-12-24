"""Run a native extension network check in IGA tabs using loopback servers."""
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
        "permissions": ["declarativeNetRequest", "offscreen", "scripting", "storage"],
        "host_permissions": ["http://regular.iga.test/*"],
        "action": {"default_popup": "popup.html"},
        "background": {"service_worker": "worker.js"},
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
    (directory / "popup.html").write_text("<body></body>", encoding="utf-8")
    (directory / "offscreen.html").write_text("<body></body>", encoding="utf-8")
    (directory / "registered.js").write_text("document.documentElement.dataset.igaScriptRan = 'yes';",
                                             encoding="utf-8")
    (directory / "worker.js").write_text("""
        async function verifyRestart() {
            if ((await chrome.storage.local.get("offscreenReady")).offscreenReady) {
                await chrome.scripting.registerContentScripts([{
                    id: "iga-probe",
                    matches: ["http://regular.iga.test/*"],
                    js: ["registered.js"],
                    persistAcrossSessions: false,
                }]);
                const scripts = await chrome.scripting.getRegisteredContentScripts({ids: ["iga-probe"]});
                if (!scripts.some(script => script.id === "iga-probe")) {
                    throw new Error("Registered content script is missing after restart.");
                }
                await chrome.declarativeNetRequest.updateSessionRules({
                    addRules: [{
                        id: 3,
                        action: {type: "block"},
                        condition: {urlFilter: "||never.iga.test^", resourceTypes: ["script"]},
                    }],
                });
                const sessionRules = await chrome.declarativeNetRequest.getSessionRules();
                if (!sessionRules.some(rule => rule.id === 3)) {
                    throw new Error("Session request rule is missing after registration.");
                }
                await chrome.declarativeNetRequest.updateSessionRules({removeRuleIds: [3]});
                await chrome.storage.local.set({restartReady: true});
                return;
            }
            await chrome.offscreen.createDocument({
                url: "offscreen.html",
                reasons: ["DOM_PARSER"],
                justification: "Verify an extension's background document can load.",
            });
            await chrome.storage.local.set({offscreenReady: true});
            chrome.runtime.reload();
        }
        verifyRestart().catch(error => chrome.storage.local.set({startupError: String(error)}));
    """, encoding="utf-8")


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


def run(mode, addon, port, check, *, expected_ruleset=None):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    resolver = ("MAP regular.iga.test 127.0.0.1, MAP 101com.com 127.0.0.1, "
                "MAP * ~NOTFOUND, EXCLUDE 127.0.0.1")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f'--disable-gpu --host-resolver-rules="{resolver}"'
    if mode == "dnr":
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] += " --no-proxy-server"

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from time import monotonic
    from PyQt6 import sip
    from PyQt6.QtCore import QSettings, QStandardPaths, QTimer, QUrl
    from PyQt6.QtWebEngineCore import qWebEngineChromiumVersion
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from iga_browser import desktop, extensions

    print(f"Chromium {qWebEngineChromiumVersion()}", flush=True)
    QStandardPaths.setTestModeEnabled(True)
    results = {}
    errors = []
    reopened = []

    def ready(app, window):
        browser = window.centralWidget()
        timeout = QTimer(window, singleShot=True)

        def finish(error=None):
            if error:
                errors.append(error)
            timeout.stop()
            window.close()
            app.quit()

        def visit(view, phase, next_step):
            expected = QUrl(f"http://regular.iga.test:{port}/{phase}")
            expression = ("document.documentElement.dataset.adRan ?? null" if mode == "dnr"
                          else "document.body.textContent.trim()")

            def loaded(success):
                if view.url() != expected:
                    return
                view.loadFinished.disconnect(loaded)
                if success:
                    view.page().runJavaScript(expression, collect)
                else:
                    finish(f"{phase} page did not load")

            def collect(value):
                results[phase] = value
                QTimer.singleShot(0, next_step)

            view.loadFinished.connect(loaded)
            view.setUrl(expected)

        def start():
            if not browser.session_ready():
                QTimer.singleShot(50, start)
                return
            controller = browser.chrome_extensions
            if controller is None:
                finish("IGA's native extension profile did not start")
                return
            manager = controller.manager
            ordinary = browser.agent_view()
            browser.open_extension_tab()
            regular = browser.agent_view()
            browser.open_private_tab()
            private = browser.agent_view()
            if not private.page().profile().isOffTheRecord() or regular.page().profile().isOffTheRecord():
                finish("The fixture did not obtain distinct regular and private IGA tabs")
                return
            browser.select_caption_tab(1)
            extension = None

            def disabled():
                manager.setExtensionEnabled(extension, False)
                QTimer.singleShot(500, lambda: visit(regular, "disabled", finish))

            def enabled():
                visit(regular, "enabled", confirm_script)

            def confirm_script():
                if expected_ruleset != "test":
                    visit(ordinary, "ordinary", lambda: visit(private, "private", disabled))
                    return

                def checked(value):
                    if value == "yes":
                        visit(ordinary, "ordinary", lambda: visit(private, "private", disabled))
                    else:
                        finish("The registered script did not run in the regular IGA tab.")

                regular.page().runJavaScript("document.documentElement.dataset.igaScriptRan", checked)

            key = None
            deadline = 0.0

            def loaded_extension():
                return next((item for item in manager.extensions() if item.isLoaded()
                             and item.id() == key), None)

            def open_controls():
                # An extension that reloads itself while starting closes or orphans its popup.
                # The controls are reopened only after the popup has closed or its page has stopped
                # answering. A popup that is still answering is left open until the deadline.
                nonlocal extension
                extension = loaded_extension()
                dialog = controller.control_dialogs.get(key)
                if (extension is None or not extension.isEnabled()
                        or (dialog is not None and not dialog.isVisible())):
                    if monotonic() > deadline:
                        finish("The extension did not stay loaded and enabled")
                    else:
                        QTimer.singleShot(200, open_controls)
                    return
                controller.open_controls(window, extension, browser.open_extension_tab)
                dialog = controller.control_dialogs.get(key)
                view = dialog.findChild(QWebEngineView) if dialog is not None else None
                if view is None:
                    finish("IGA could not open the extension controls")
                    return
                QTimer.singleShot(100, lambda: poll_controls(view, dialog, None))

            def activate(extension_id):
                nonlocal extension, key, deadline
                key = extension_id
                extension = loaded_extension()
                if extension is None:
                    finish("Loaded extension is absent from the profile")
                    return
                manager.setExtensionEnabled(extension, True)
                deadline = monotonic() + 60
                QTimer.singleShot(700, open_controls)

            def loaded(info):
                manager.loadFinished.disconnect(loaded)
                if not info.isLoaded():
                    finish(info.error() or "Could not load the extension")
                    return
                key = info.id()
                QTimer.singleShot(0, lambda: activate(key))

            manager.loadFinished.connect(loaded)
            visit(regular, "baseline", lambda: manager.loadExtension(str(addon)))

            def current(dialog):
                return not sip.isdeleted(dialog) and controller.control_dialogs.get(key) is dialog

            def poll_controls(view, dialog, silent_since):
                # silent_since is when the popup's page last stopped answering, or None while it answers.
                final = monotonic() > deadline
                stale = not current(dialog)
                silent = silent_since is not None and monotonic() - silent_since > 5
                if not final and (stale or silent):
                    reopened.append(key)
                    if not stale:
                        dialog.close()
                    QTimer.singleShot(200, open_controls)
                    return
                if stale:
                    finish("The extension controls closed before the extension finished starting")
                    return
                if view.url().scheme() != "chrome-extension" and not final:
                    since = silent_since or monotonic()
                    QTimer.singleShot(100, lambda: poll_controls(view, dialog, since))
                    return
                last = json.dumps(final)
                query = 'document.body ? (document.body.textContent.trim() || "waiting") : null'
                if expected_ruleset:
                    rule = json.dumps(expected_ruleset)
                    query = f"""(() => {{
                        const root = document.documentElement;
                        const api = globalThis.chrome?.declarativeNetRequest;
                        if (!root || !api) return {last}
                            ? JSON.stringify({{page: location.protocol, networkAPI: Boolean(api)}})
                            : "waiting";
                        const offscreen = {rule} === "test"
                            ? chrome.storage.local.get(["restartReady", "startupError"])
                            : Promise.resolve({{restartReady: true}});
                        Promise.all([api.getEnabledRulesets(), offscreen]).then(([rulesets, status]) => {{
                            root.dataset.igaRulesets = JSON.stringify({{rulesets, ...status}});
                        }}).catch(error => {{
                            root.dataset.igaRulesets = JSON.stringify({{error: String(error)}});
                        }});
                        const state = JSON.parse(root.dataset.igaRulesets || "null");
                        const ready = state?.rulesets?.includes({rule}) && state.restartReady;
                        return ready || state?.error || state?.startupError || {last}
                            ? root.dataset.igaRulesets : "waiting";
                    }})()"""
                answered = []

                def answer(value):
                    # A page that never calls back counts as silent, so polling cannot stall.
                    if not answered:
                        answered.append(True)
                        report_controls(value, view, dialog, final, silent_since)

                view.page().runJavaScript(query, answer)
                QTimer.singleShot(5000, lambda: answer(None))

            def report_controls(value, view, dialog, final, silent_since):
                if not current(dialog):
                    # The popup closed while this answer was on its way. Only a live popup counts.
                    QTimer.singleShot(100, lambda: poll_controls(view, dialog, silent_since))
                    return
                # A live page answers "waiting". No answer at all means the page is gone.
                silent_since = (silent_since or monotonic()) if value is None else None
                if value == "waiting":
                    value = None
                if value or final:
                    try:
                        controls = json.loads(value) if value else None
                    except ValueError:
                        finish("Extension controls returned invalid fixture output")
                        return
                    if mode == "dnr":
                        if (expected_ruleset not in (controls or {}).get("rulesets", [])
                                or not (controls or {}).get("restartReady")):
                            finish(f"Extension did not finish starting: {controls!r}")
                            return
                        print(f"Active extension rulesets: {controls['rulesets']}", flush=True)
                    else:
                        results["proxy_api"] = controls
                    dialog.close()
                    enabled()
                else:
                    QTimer.singleShot(100, lambda: poll_controls(view, dialog, silent_since))

        timeout.timeout.connect(lambda: finish("Timed out"))
        timeout.start(120000)
        QTimer.singleShot(50, start)

    with TemporaryDirectory(prefix="iga-extension-network-", ignore_cleanup_errors=True) as folder:
        profile = Path(folder)
        prefs = QSettings(str(profile / "settings.ini"), QSettings.Format.IniFormat)
        prefs.setValue("iga_keep_site_data", True)
        prefs.setValue("iga_allow_tracking", True)
        prefs.setValue(extensions.PROFILE_SETTING, True)
        prefs.sync()
        desktop.main([], folder=profile, on_ready=ready)
    print(f"Extension controls reopened after closing or going silent: {len(reopened)}", flush=True)
    print(json.dumps({"pages": results, "errors": errors}), flush=True)
    return check(results) and not errors


def dnr_check(addon, *, expected_ruleset):
    hits = []

    def respond(path, _headers):
        if path.startswith("/ad/"):
            hits.append(path.removeprefix("/ad/"))
            return ok("document.documentElement.dataset.adRan = 'yes';", "application/javascript")
        return ok(f'<script src="http://101com.com:{port}/ad{path}"></script>')

    def check(results):
        print(f"Ad requests reaching loopback: {hits}", flush=True)
        return results == {"baseline": "yes", "enabled": None, "ordinary": "yes", "private": "yes", "disabled": "yes"} and (
            hits == ["baseline", "ordinary", "private", "disabled"]
        )

    with serve(respond) as port:
        return run("dnr", addon, port, check, expected_ruleset=expected_ruleset)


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
        api = results.get("proxy_api")
        return (
            api == {"windows": True, "proxy": True, "privacy": True, "authListener": True,
                    "windowType": "normal", "privacyPolicy": "disable_non_proxied_udp",
                    "control": "controlled_by_this_extension", "proxyChange": "pac_script"}
            and results.get("baseline") == results.get("ordinary") == results.get("private")
            == results.get("disabled") == "direct"
            and results.get("enabled") == "proxied"
            and [auth for target, auth in hits if target == url] == [False, True]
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
            passed = dnr_check(addon, expected_ruleset="test" if args.addon is None else "pgl")
        else:
            passed = proxy_check(directory)
    raise SystemExit(0 if passed else 1)
