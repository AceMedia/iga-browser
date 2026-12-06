"""Exercise an isolated Tor tab through a SOCKS fixture with no external network."""
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

from PyQt6.QtCore import QAbstractAnimation, QPoint, QPointF, QSettings, QTimer, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QLineEdit, QMainWindow, QMenu, QPushButton

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from iga_browser import desktop, tor_tab, tor_browser, updates

HOST = "iga-tab-fixture.onion"
HOME = f"http://{HOST}/"
requests = []
direct_requests = []

if len(sys.argv) > 1 and sys.argv[1] == "--worker":
    folder, port = Path(sys.argv[2]), int(sys.argv[3])
    def start(_folder, _cancelled, timeout=90, executable=None, progress=None):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=flags)
        return process, port
    with patch.object(tor_browser, "start_daemon", side_effect=start):
        raise SystemExit(desktop.main(["--tor-tab-worker"], folder=folder))


class Proxy(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            version, methods = self.rfile.read(2)
            assert version == 5 and b"\0" in self.rfile.read(methods)
            self.wfile.write(b"\x05\x00")
            request = self.rfile.read(4)
            if request != b"\x05\x01\x00\x03":
                return
            host = self.rfile.read(self.rfile.read(1)[0]).decode("ascii")
            port = int.from_bytes(self.rfile.read(2), "big")
            if host != HOST or port != 80:
                self.wfile.write(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")
                return
            self.wfile.write(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
            path = self.rfile.readline(8192).decode("ascii").split()[1]
            for _ in range(40):
                if self.rfile.readline(8192) == b"\r\n":
                    break
            requests.append(path)
            if path == "/second":
                body = '<title>Second fixture</title><style>body{background:#2468ac}</style>'
            elif path == "/dialogs":
                body = r"""
                    <title>Waiting for dialogs</title><body><script>
                    alert('<b>Tor fixture</b>');
                    const choice = confirm('Continue?');
                    const reply = prompt('Name?', 'Original');
                    if (!choice && reply === 'IGA \u2713') {
                        document.title = 'Tor prompt passed';
                        document.body.style.background = '#153786';
                    }
                    </script>
                """
            else:
                body = (
                    '<title>First fixture</title><style>body{background:#12ab56;height:2500px}</style>'
                    '<script>addEventListener("scroll",()=>document.body.style.background="#ae4172")</script>'
                )
            raw = body.encode("ascii")
            self.wfile.write(f"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nCache-Control: no-store\r\n"
                             f"Content-Length: {len(raw)}\r\nConnection: close\r\n\r\n".encode() + raw)
        except (OSError, ValueError, IndexError):
            return


os.environ["QT_QPA_PLATFORM"] = "windows" if os.name == "nt" else "offscreen"
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
original_show = QMainWindow.show
def show_hidden(window):
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    original_show(window)
QMainWindow.show = show_hidden
outcomes = []
class Direct(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        direct_requests.append(self.path)
        self.send_response(204)
        self.end_headers()


def restart_with_tor_tab(window, pane, folder, settings):
    runtime = folder / "fixture-install" / "runtime"
    runtime.mkdir(parents=True)
    (runtime.parent / "IGA.exe").touch()
    menu = QMenu(window)
    candidate = ("v0.1.0-preview.99", "1" * 64, 64)
    with (
        patch.object(sys, "executable", str(runtime / "python.exe")),
        patch.object(updates, "pending_update", return_value=candidate),
    ):
        help_menu = updates.add_menu(window, menu, settings, folder)
    restart = next(action for action in help_menu.actions() if action.text() == "Restart to update")
    assert restart.isVisible()
    with patch.object(updates, "start_install") as start_install:
        with patch.object(window, "separate_private_window_open", return_value=True):
            restart.trigger()
        start_install.assert_not_called()
        assert not pane.closed.is_set()

        def check_worker(*args, **kwargs):
            assert pane.process.poll() == 0, "Installer started before the Tor worker exited"

        start_install.side_effect = check_worker
        restart.trigger()
        start_install.assert_called_once_with(folder, candidate, True, open_extensions=False)
    assert not window.private_window_open()
    assert not window.isVisible()
    print("PASS: Restart to update shuts down an open Tor tab before starting setup", flush=True)


with (
    tempfile.TemporaryDirectory(prefix="iga-tor-controls-", ignore_cleanup_errors=True) as directory,
    socketserver.ThreadingTCPServer(("127.0.0.1", 0), Proxy) as proxy,
    ThreadingHTTPServer(("127.0.0.1", 0), Direct) as direct,
):
    proxy.daemon_threads = True
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    threading.Thread(target=direct.serve_forever, daemon=True).start()
    target = f"http://127.0.0.1:{direct.server_port}"
    folder = Path(directory)
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("tor_windows", True)
    settings.setValue("restore_tabs", True)
    settings.sync()
    address = [sys.executable, __file__, "--worker", str(folder), str(proxy.server_address[1])]

    def ready(app, window):
        regular = window.centralWidget()
        stage = -1
        previous_requests = 0
        pane = None
        buttons = {}
        deadline = time.monotonic() + 27
        expected_dialogs = ["<b>Tor fixture</b>", "Continue?", "Name?"]

        def inspect_dialog():
            dialog = app.activeModalWidget()
            if dialog is None:
                return
            try:
                message = expected_dialogs.pop(0)
                assert dialog.objectName() == "igaModal"
                assert dialog.findChild(QLabel, "igaModalOrigin").text() == HOME.rstrip("/")
                label = dialog.findChild(QLabel, "igaModalMessage")
                assert label.text() == message and label.textFormat() == Qt.TextFormat.PlainText
                if message == "Continue?":
                    QTest.keyClick(dialog, Qt.Key.Key_Escape)
                else:
                    if message == "Name?":
                        field = dialog.findChild(QLineEdit)
                        assert field.text() == "Original"
                        field.setText("IGA ✓")
                    dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            except Exception as error:
                outcomes.append(repr(error))
                dialog.reject()
                window.close()

        dialog_timer = QTimer(window, interval=40)
        dialog_timer.timeout.connect(inspect_dialog)
        dialog_timer.start()

        def poll():
            nonlocal stage, pane, buttons, previous_requests
            try:
                if time.monotonic() > deadline:
                    raise AssertionError((stage, pane.status.text() if pane else "", list(requests)))
                assert "/tor-must-not-reach" not in direct_requests
                if stage == -1 and regular.agent_view() is not None:
                    regular.agent_navigate(target + "/ordinary-control")
                    stage = 0
                if stage == 0 and pane is None and "/ordinary-control" in direct_requests:
                    window.open_onion(HOME)
                    pane = window.centralWidget().currentWidget()
                    assert isinstance(pane, tor_tab.TorTab)
                    assert window.caption_tabs.accessibleTabName(1).startswith("Tor tab")
                    assert window.active_auxiliary() == 0
                    assert regular.agent_view().url().host() != HOST
                    buttons = pane.navigation_buttons
                    assert len(pane.toolbar.findChildren(QPushButton, "igaNavigationButton")) == 3
                    assert not buttons["back"].isEnabled()
                    assert not buttons["forward"].isEnabled()
                if pane is not None and not pane.canvas.image.isNull():
                    image = pane.canvas.image
                    colour = image.pixelColor(image.width() // 2, image.height() // 2).name()
                    if stage == 0 and colour == "#12ab56" and pane.address.text() == HOME:
                        position = QPointF(150, 130)
                        wheel = QWheelEvent(position, position, QPoint(), QPoint(0, -720), Qt.MouseButton.NoButton,
                                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
                        QApplication.sendEvent(pane.canvas, wheel)
                        stage = 1
                    elif stage == 1 and colour == "#ae4172":
                        pane.address.setText(HOME + "second")
                        pane.address.returnPressed.emit()
                        stage = 2
                    elif stage == 2 and not pane.loading and colour == "#2468ac" and pane.address.text() == HOME + "second":
                        assert buttons["back"].isEnabled()
                        assert not buttons["forward"].isEnabled()
                        buttons["back"].click()
                        stage = 3
                    elif stage == 3 and not pane.loading and colour in {"#ae4172", "#12ab56"} and pane.address.text() == HOME:
                        assert buttons["forward"].isEnabled()
                        buttons["forward"].click()
                        stage = 4
                    elif stage == 4 and not pane.loading and colour == "#2468ac" and pane.address.text() == HOME + "second":
                        previous_requests = requests.count("/second")
                        assert not buttons["forward"].isEnabled()
                        buttons["reload"].click()
                        assert buttons["reload"].spin.state() == QAbstractAnimation.State.Running
                        stage = 5
                    elif stage == 5 and requests.count("/second") > previous_requests:
                        pane.navigate(HOME + "dialogs")
                        stage = 6
                    elif stage == 6 and colour == "#153786":
                        assert not expected_dialogs
                        proxy.shutdown()
                        proxy.server_close()
                        pane.navigate(target + "/tor-must-not-reach")
                        stage = 7
                    elif stage == 7 and pane.status.text() == "Tor could not load this page":
                        assert "/tor-must-not-reach" not in direct_requests
                        assert window.private_window_open()
                        if os.name == "nt":
                            restart_with_tor_tab(window, pane, folder, settings)
                        else:
                            window.close_auxiliary(0)
                            assert window.caption_tabs.count() == 1
                            assert pane.process.wait(timeout=10) == 0
                            assert not window.private_window_open()
                        outcomes.append("PASS: Tor tab routing, controls, website dialogs, no direct fallback and clean close")
                        if os.name == "nt":
                            app.quit()
                        else:
                            window.close()
                        return
                QTimer.singleShot(90, poll)
            except Exception as error:
                outcomes.append(repr(error))
                window.close()
        QTimer.singleShot(100, poll)
        QTimer.singleShot(40000, window.close)

    with (
        patch.object(tor_tab, "worker_command", return_value=address),
        patch.object(tor_browser.tor_install, "installed", return_value=("fixture", Path(sys.executable))),
    ):
        desktop.main([], folder=folder, on_ready=ready)
    settings.sync()
    assert not any(HOST in url for url in settings.value("saved_tabs", [], type=list))
    proxy.shutdown()
    direct.shutdown()

print(outcomes)
if not outcomes or not outcomes[0].startswith("PASS:"):
    raise SystemExit(1)
