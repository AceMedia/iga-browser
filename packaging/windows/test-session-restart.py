"""Run normal IGA close and reopen through the installed Windows Python runtime."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from PyQt6.QtCore import QSettings, QTimer
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMessageBox
from iga_browser import dialogs, desktop, updates


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<title>Regular tab restart fixture</title>")


if len(sys.argv) == 1:
    with TemporaryDirectory(prefix="iga-win-restart-") as folder, ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/regular-tab"
        try:
            for phase in ("enable", "restore", "lazy", "decline"):
                subprocess.run([sys.executable, __file__, phase, folder, url], check=True, timeout=20)
        finally:
            server.shutdown()
    sys.exit(0)

phase, folder, address = sys.argv[1:]
folder = Path(folder)
prefs = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
second = address + "-second"
if phase == "lazy":
    prefs.setValue("saved_tabs", [address, second])
    prefs.sync()
expected = (address, second) if phase == "lazy" else (address,)
results = []

def ready(app, window):
    view = window.centralWidget()

    def check():
        try:
            if phase == "decline":
                assert not view.session_urls()
                assert window.caption_tabs.tabText(0) == "Start"
            else:
                assert view.session_urls() == expected, "Regular tab URL did not restore"
                assert window.caption_tabs.tabText(0) == "Regular tab restart fixture"
            if phase == "enable":
                action = next(item for item in window.findChildren(QAction)
                              if item.text().startswith("Reopen tabs on startup"))
                assert not action.isChecked()
                with patch.object(dialogs, "question", return_value=QMessageBox.StandardButton.Yes) as confirm:
                    action.trigger()
                    assert confirm.called
                assert action.isChecked()
                prefs.sync()
                assert prefs.value("restore_tabs", False, type=bool), "Setting did not persist"
                assert prefs.value("saved_tabs", [], type=list) == [address], "Tab was not saved before closing"
            elif phase == "restore":
                assert window.caption_tabs.count() == 1
                assert "Restored 1 regular tab." in (folder / "update-log.txt").read_text()
            elif phase == "lazy":
                assert window.caption_tabs.count() == 2
                assert "Loads when selected" in view.caption_status(1)
                view.select_caption_tab(1)
                active = view.agent_view()
                active.loadFinished.connect(check_second)
                return
            results.append(True)
        except Exception as error:
            results.append(error)
        window.close()

    def check_second(ok):
        if ok and view.agent_view().url().toString() == second:
            results.append(True)
            window.close()

    def wait():
        if ((phase == "decline" and window.caption_tabs.tabText(0) == "Start")
                or (view.session_urls() == expected
                    and window.caption_tabs.tabText(0) == "Regular tab restart fixture")):
            check()
        else:
            QTimer.singleShot(75, wait)

    QTimer.singleShot(80, wait)
    QTimer.singleShot(7000, window.close)

if phase == "enable":
    assert desktop.main([address], folder=folder, on_ready=ready) == 0
else:
    answer = QMessageBox.StandardButton.No if phase == "decline" else QMessageBox.StandardButton.Yes
    with patch.object(dialogs, "question", return_value=answer) as prompt, patch.dict(
        os.environ, {"IGA_UPDATE_RESTART_TAG": updates.CURRENT} if phase != "restore" else {},
    ):
        assert desktop.main([], folder=folder, on_ready=ready) == 0
        prompt.assert_called_once()
        count = "1 regular tab" if phase == "restore" else "2 regular tabs"
        assert f"Reopen {count} " in prompt.call_args.args[2]
if results and isinstance(results[0], Exception):
    raise results[0]
assert results == [True], f"{phase} never reached the expected regular tab"
prefs.sync()
assert prefs.value("restore_tabs", False, type=bool)
expected_tabs = [] if phase == "decline" else list(expected)
assert prefs.value("saved_tabs", [], type=list) == expected_tabs
print(f"PASS Windows {phase}: verified the regular session and the expected saved-tab count.", flush=True)
