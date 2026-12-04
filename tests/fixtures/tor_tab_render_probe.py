"""Probe a separate offscreen IGA/Tor process supplying frames and receiving input."""
import base64
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "windows" if sys.platform == "win32" else "offscreen"

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, QPoint, QTimer, Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QTabWidget
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from iga_browser import desktop, tor_browser, tor_install

show_original = QMainWindow.show


def show_hidden(self):
    self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    show_original(self)


QMainWindow.show = show_hidden


def enqueue(stream, inbox):
    for line in stream:
        inbox.put(json.loads(line))
    inbox.put({"type": "eof"})


def send(event, stream=sys.stdout):
    stream.write(json.dumps(event) + "\n")
    stream.flush()


def worker(binary):
    commands = queue.Queue()
    threading.Thread(target=enqueue, args=(sys.stdin, commands), daemon=True).start()
    flags = tor_browser.tor_environment

    def ready(app, window):
        def setup():
            contents = window.centralWidget().agent_view()
            if contents is None or contents.page().isLoading():
                QTimer.singleShot(100, setup)
                return
            assert window.tor_mode and contents.page().profile().isOffTheRecord()

            def capture():
                data = QByteArray()
                buffer = QBuffer(data)
                buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                assert contents.grab().save(buffer, "PNG")
                send({"type": "frame", "png": base64.b64encode(bytes(data)).decode(),
                      "logical_size": [contents.width(), contents.height()]})

            def poll():
                while not commands.empty():
                    event = commands.get_nowait()
                    if event["type"] in {"quit", "eof"}:
                        window.close()
                        return
                    if event["type"] == "click":
                        QTest.mouseClick(contents.focusProxy() or contents, Qt.MouseButton.LeftButton,
                                         pos=QPoint(event["x"], event["y"]))
                        QTimer.singleShot(500, capture)
                    if event["type"] == "type":
                        QTest.keyClicks(contents.focusProxy() or contents, event["text"])
                        QTimer.singleShot(500, capture)
                    if event["type"] == "resize":
                        window.resize(event["width"], event["height"])
                        QTimer.singleShot(500, capture)

            def loaded(ok):
                assert ok
                contents.loadFinished.disconnect(loaded)
                QTimer.singleShot(500, capture)

            timer = QTimer(window)
            timer.timeout.connect(poll)
            timer.start(30)
            contents.loadFinished.connect(loaded)
            contents.setHtml("""<!doctype html><style>body{background:#12ab56}button{width:160px;height:40px}</style>
                <button onclick="document.body.style.background='#ae4172';document.querySelector('input').focus()">Change colour</button>
                <input oninput="if(this.value==='iga')document.body.style.background='#2468ac'">""")
        QTimer.singleShot(300, setup)
        QTimer.singleShot(45000, window.close)

    def fixture_daemon(*args, **kwargs):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                   creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        return process, 1

    from contextlib import ExitStack
    with ExitStack() as resources:
        folder = resources.enter_context(tempfile.TemporaryDirectory(prefix="iga-tor-ipc-",
                                                                      ignore_cleanup_errors=True))
        resources.enter_context(patch.object(tor_install, "installed", return_value=("16.0.3", binary)))
        resources.enter_context(patch.object(tor_browser, "tor_environment",
                                             side_effect=lambda port: flags(port) + " --disable-gpu"))
        if binary is None:
            # No local SOCKS server listens here. This isolates the rendering test from the public network.
            resources.enter_context(patch.object(tor_browser, "start_daemon", side_effect=fixture_daemon))
        return desktop.main(["--tor"], folder=Path(folder), on_ready=ready)


def shell(binary):
    app = QApplication([])
    window = QMainWindow()
    tabs = QTabWidget(window)
    window.setCentralWidget(tabs)
    tabs.addTab(QLabel("Regular browsing fixture"), "Regular")
    display = QLabel()
    tabs.addTab(display, "Tor")
    tabs.setCurrentIndex(1)
    window.show()
    events = queue.Queue()
    command = [sys.executable, __file__, str(binary) if binary else "-", "--worker"]
    colours = []
    sizes = []
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                          creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0) as process:
        threading.Thread(target=enqueue, args=(process.stdout, events), daemon=True).start()

        def poll():
            while not events.empty():
                event = events.get_nowait()
                if event["type"] == "eof":
                    app.exit(1)
                    return
                frame = QPixmap()
                assert frame.loadFromData(base64.b64decode(event["png"]), "PNG")
                display.setPixmap(frame)
                image = display.pixmap().toImage()
                colours.append(image.pixelColor(image.width() // 2, image.height() // 2).name())
                sizes.append(event["logical_size"])
                step = len(colours)
                if step == 1:
                    send({"type": "click", "x": 50, "y": 25}, process.stdin)
                elif step == 2:
                    send({"type": "type", "text": "iga"}, process.stdin)
                elif step == 3:
                    send({"type": "resize", "width": sizes[-1][0] + 80, "height": sizes[-1][1] + 120}, process.stdin)
                else:
                    expected = ["#12ab56", "#ae4172", "#2468ac", "#2468ac"]
                    app.exit(0 if colours == expected and sizes[-1] != sizes[-2] else 1)

        timer = QTimer(window)
        timer.timeout.connect(poll)
        timer.start(30)
        QTimer.singleShot(105000, lambda: app.exit(1))
        try:
            result = app.exec()
        finally:
            if process.poll() is None:
                send({"type": "quit"}, process.stdin)
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        print("Frames presented in the parent tab:", colours, sizes, "worker exit:", process.returncode, flush=True)
        return result or int(process.returncode != 0)


if __name__ == "__main__":
    binary_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 and sys.argv[1] != "-" else None
    raise SystemExit(worker(binary_path) if "--worker" in sys.argv else shell(binary_path))


