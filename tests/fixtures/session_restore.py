"""Tabs are saved on exit and offered back on the next start: reopen loads them lazily, decline starts fresh.

Run with no arguments. It starts IGA three times on one profile, each time as a separate process.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def stage(name, folder, address):
    """One start of IGA. Prints one JSON line of what was seen."""
    from unittest.mock import patch

    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtWidgets import QMessageBox
    from iga_browser import desktop

    folder = Path(folder)
    seen = {"stage": name, "asked": [], "errors": []}
    if name == "save":
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        settings.setValue("restore_tabs", True)
        settings.sync()

    def question(_parent, title, message, *_args, **options):
        seen["asked"].append([title, message, options.get("accept"), options.get("decline")])
        return QMessageBox.StandardButton.Yes if name == "reopen" else QMessageBox.StandardButton.No

    def hits():
        with urlopen(address + "hits", timeout=5) as reply:
            return json.load(reply)

    def ready(app, window):
        page = window.centralWidget()

        def fail(message):
            seen["errors"].append(message)
            window.close()

        def until(label, condition, then, attempts=150):
            try:
                met, problem = condition(), "condition not met"
            except Exception as error:
                met, problem = False, repr(error)
            if met:
                QTimer.singleShot(0, then)
            elif attempts:
                QTimer.singleShot(100, lambda: until(label, condition, then, attempts - 1))
            else:
                fail(f"{label}: {problem}; tabs {page.session_urls()}; hits {hits()}")

        def settle(then):
            """Let the session timer write, then go on."""
            QTimer.singleShot(1200, then)

        def finish():
            seen["tabs"] = list(page.session_urls())
            seen["hits"] = hits()
            window.close()

        if name == "save":
            def second():
                page.key_act("new")
                QTimer.singleShot(300, lambda: (
                    page.agent_navigate(address + "b"),
                    until("both pages are open", lambda: page.session_urls() == (address + "a", address + "b")
                          and hits() == {"a": 1, "b": 1}, lambda: settle(finish))))

            def first():
                if page.agent_view() is None:
                    QTimer.singleShot(100, first)
                    return
                page.agent_navigate(address + "a")
                until("the first page is open",
                      lambda: page.session_urls() == (address + "a",) and hits() == {"a": 1, "b": 0}, second)

            QTimer.singleShot(100, first)
        elif name == "reopen":
            def started():
                seen["tabs_at_start"] = list(page.session_urls())
                seen["hits_at_start"] = hits()
                seen["front_at_start"] = page.agent_view().url().toString()
                page.key_act("next")
                QTimer.singleShot(400, lambda: (page.key_act("next"), until(
                    "every reopened tab loads once it is shown", lambda: hits() == {"a": 1, "b": 1},
                    lambda: settle(finish))))

            # Once the front tab has asked the site for its page, a tab loading eagerly would follow at once.
            until("the tabs are back and the front one loads",
                  lambda: len(page.session_urls()) == 2 and page.agent_view() is not None and sum(hits().values()),
                  lambda: QTimer.singleShot(2500, started))
        else:
            until("IGA has started", lambda: page.agent_view() is not None, lambda: QTimer.singleShot(2500, finish))
        QTimer.singleShot(60000, lambda: fail("timed out"))

    with patch.object(desktop.dialogs, "question", question):
        desktop.main([], folder=folder, on_ready=ready)
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    seen["saved"] = [str(item) for item in settings.value("saved_tabs", [], type=list)]
    print("STAGE " + json.dumps(seen), flush=True)


def main():
    counts = {"a": 0, "b": 0}

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.strip("/")
            body = json.dumps(counts).encode() if name == "hits" else \
                f"<!doctype html><title>Page {name}</title><p>{name}</p>".encode()
            if name in counts:
                counts[name] += 1
            self.send_response(200 if name in (*counts, "hits") else 404)
            self.send_header("Content-Type", "application/json" if name == "hits" else "text/html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    errors = []
    results = {}
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, \
            TemporaryDirectory(prefix="iga-session-", ignore_cleanup_errors=True) as folder:
        Thread(target=server.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}/"
        both = [address + "a", address + "b"]
        for name in ("save", "reopen", "decline"):
            counts.update(a=0, b=0)
            try:
                run = subprocess.run([sys.executable, __file__, name, folder, address], capture_output=True,
                                     encoding="utf-8", errors="replace", timeout=110)
            except subprocess.TimeoutExpired:
                errors.append(f"{name}: IGA did not finish")
                break
            line = next((item for item in run.stdout.splitlines() if item.startswith("STAGE ")), None)
            if line is None:
                errors.append(f"{name}: no result (exit {run.returncode}): {run.stderr[-600:]}")
                break
            seen = results[name] = json.loads(line[6:])
            errors.extend(f"{name}: {message}" for message in seen["errors"])
            if run.returncode:
                errors.append(f"{name}: IGA ended with exit code {run.returncode}: {run.stderr[-600:]}")
            if errors:
                break
        server.shutdown()

    def expect(label, condition, detail):
        if not condition:
            errors.append(f"{label}: {detail!r}")

    if not errors:
        save, reopen, decline = results["save"], results["reopen"], results["decline"]
        prompt = ["Reopen previous tabs?", "Reopen 2 regular tabs from your previous IGA session?",
                  "Reopen tabs", "Start fresh"]
        expect("the first start has nothing to offer", save["asked"] == [], save["asked"])
        expect("closing saves the open tabs in order", save["saved"] == both, save["saved"])
        expect("the next start offers them back", reopen["asked"] == [prompt], reopen["asked"])
        expect("reopening brings both tabs back", reopen["tabs_at_start"] == both, reopen["tabs_at_start"])
        front = reopen["front_at_start"][-1:]
        expect("only the tab in front loads at first",
               front in ("a", "b") and reopen["hits_at_start"] == {**{"a": 0, "b": 0}, front: 1},
               [reopen["front_at_start"], reopen["hits_at_start"]])
        expect("the reopened session is saved again", reopen["saved"] == both, reopen["saved"])
        expect("the third start offers them too", decline["asked"] == [prompt], decline["asked"])
        expect("declining opens none of them", decline["tabs"] == [] and decline["hits"] == {"a": 0, "b": 0},
               [decline["tabs"], decline["hits"]])
        expect("and the declined session is not kept", decline["saved"] == [], decline["saved"])
    print(json.dumps({"results": results, "errors": errors}), flush=True)
    if errors:
        raise SystemExit("FAIL session restore")
    print("PASS session restore: save on exit, reopen lazily, decline starts fresh")


if __name__ == "__main__":
    if len(sys.argv) == 4:
        stage(*sys.argv[1:])
    else:
        main()
