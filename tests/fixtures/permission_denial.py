"""Ask for notifications, location, camera and microphone in ordinary and private tabs."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Fake devices make the camera and microphone request reach the permission decision on a
# machine with no hardware. Nothing here answers the request on the user's behalf.
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu --use-fake-device-for-media-stream"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QTimer
from iga_browser import desktop

PAGE = b"""<!doctype html><title>Permission requests</title><script>
(async () => {
  const out = {};
  out.notification = await Notification.requestPermission().catch(error => "error:" + error.name);
  out.location = await new Promise(resolve => navigator.geolocation.getCurrentPosition(
      () => resolve("granted"), error => resolve("refused:" + error.code), {timeout: 10000}));
  out.media = await navigator.mediaDevices.getUserMedia({audio: true, video: true})
      .then(stream => { stream.getTracks().forEach(track => track.stop()); return "granted"; },
            error => "refused:" + error.name);
  window.result = JSON.stringify(out);
})();
</script>"""
# GeolocationPositionError.PERMISSION_DENIED is 1. A missing device would be NotFoundError.
EXPECTED = {"notification": "denied", "location": "refused:1", "media": "refused:NotAllowedError"}
# The refusals count only if each request reached IGA's own permission handler.
REQUESTS = {"Notifications", "Geolocation", "MediaAudioVideoCapture"}
# On macOS a camera or microphone request makes the engine write into the installed Qt framework, which breaks an
# app bundle built from it afterwards. The camera and microphone part runs on Windows and Linux only.
if sys.platform == "darwin":
    PAGE = PAGE.replace(b"await navigator.mediaDevices.getUserMedia({audio: true, video: true})",
                        b"await Promise.reject({name: 'NotAllowedError'})")
    REQUESTS = REQUESTS - {"MediaAudioVideoCapture"}


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_args):
        pass


results = {}
asked = {}
errors = []
with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, \
        TemporaryDirectory(prefix="iga-permissions-", ignore_cleanup_errors=True) as folder:
    Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"

    def ready(app, window):
        page = window.centralWidget()

        def ask(label, then):
            view = page.agent_view()
            # Record which requests reached IGA, so a refusal is known to be IGA's own answer.
            if hasattr(view.page(), "permissionRequested"):
                view.page().permissionRequested.connect(
                    lambda request: asked.setdefault(label, []).append(request.permissionType().name))
            else:
                view.page().featurePermissionRequested.connect(
                    lambda _url, feature: asked.setdefault(label, []).append(feature.name))

            def poll(attempts):
                def read(value):
                    if value:
                        results[label] = json.loads(value)
                        then()
                    elif attempts:
                        QTimer.singleShot(300, lambda: poll(attempts - 1))
                    else:
                        errors.append(f"{label} tab did not answer")
                        window.close()

                view.page().runJavaScript("window.result || null", read)

            def loaded(ok):
                if view.url().toString() != address + label:
                    return  # The start page finishing, not the test page.
                view.loadFinished.disconnect(loaded)
                if ok:
                    poll(100)
                else:
                    errors.append(f"{label} tab did not load")
                    window.close()

            view.loadFinished.connect(loaded)
            page.agent_navigate(address + label)

        def private():
            page.open_private_tab()
            if not page.agent_is_private():
                errors.append("IGA did not open a private tab")
                window.close()
                return
            ask("private", window.close)

        def start():
            if page.agent_view() is None:
                QTimer.singleShot(100, start)
                return
            ask("ordinary", private)

        QTimer.singleShot(100, start)
        QTimer.singleShot(70000, window.close)

    desktop.main([], folder=Path(folder), on_ready=ready)
    server.shutdown()

print(json.dumps({"results": results, "asked": asked, "errors": errors}), flush=True)
for tab in ("ordinary", "private"):
    answers = dict(results.get(tab, {}))
    # Qt reports a refused camera and microphone request to the page as either of these.
    if answers.get("media") == "refused:AbortError":
        answers["media"] = EXPECTED["media"]
    if answers != EXPECTED:
        errors.append(f"{tab} tab: a request was not refused: {results.get(tab)}")
    if set(asked.get(tab, [])) != REQUESTS:
        errors.append(f"{tab} tab: IGA was asked for {asked.get(tab)}, expected {sorted(REQUESTS)}")
if errors:
    raise SystemExit("FAIL " + "; ".join(errors))
print("PASS " + ("notifications and location" if sys.platform == "darwin"
                else "notifications, location, camera and microphone") + " were refused in ordinary and private tabs")
