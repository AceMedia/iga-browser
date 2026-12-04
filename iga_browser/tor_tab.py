"""Display and interact with an isolated Tor renderer."""

import base64
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread

from PyQt6.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QImageReader, QKeySequence, QPainter, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QToolButton, QVBoxLayout, QWidget

from . import browser, tor_browser
from .pixelicon import bitmap_icon
from .tor_tab_worker import MAX_COMMAND, MAX_FRAME, MAX_SIDE

MAX_MESSAGE = 4 * ((MAX_FRAME + 2) // 3) + 4096


def worker_command():
    executable = Path(sys.executable)
    if sys.platform == "win32" and (executable.parent.parent / "IGA.exe").is_file():
        return [str(executable.with_name("python.exe")), str(executable.parent / "launcher.py"), "--tor-tab-worker"]
    if getattr(sys, "frozen", False):
        return [str(executable), "--tor-tab-worker"]
    return [str(executable), "-m", "iga_browser", "--tor-tab-worker"]


def decode_frame(message):
    """Limit dimensions before handing compressed data to the image decoder."""
    width, height = message.get("width"), message.get("height")
    if not all(type(value) is int and 1 <= value <= MAX_SIDE for value in (width, height)):
        raise ValueError("Invalid image dimensions")
    encoded = message.get("png")
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_FRAME + 2) // 3):
        raise ValueError("Invalid frame payload")
    pixels = base64.b64decode(encoded, validate=True)
    if len(pixels) > MAX_FRAME:
        raise ValueError("Frame is too large")
    buffer = QBuffer()
    buffer.setData(pixels)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"png")
    dimensions = reader.size()
    if dimensions.width() != width or dimensions.height() != height:
        raise ValueError("Image does not match its frame dimensions")
    image = reader.read()
    if image.isNull():
        raise ValueError("Image could not be decoded")
    return image


class Canvas(QWidget):
    def __init__(self, send, parent):
        super().__init__(parent)
        self.send = send
        self.image = QImage()
        self.position = None
        self.left_pressed = False
        self.setAccessibleName("Tor page")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.resize_timer = QTimer(self, interval=80, singleShot=True)
        self.resize_timer.timeout.connect(self.send_size)
        self.pointer_timer = QTimer(self, interval=20, singleShot=True)
        self.pointer_timer.timeout.connect(self.send_pointer)

    def send_size(self):
        self.send("resize", width=min(MAX_SIDE, self.width()), height=min(MAX_SIDE, self.height()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_timer.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if not self.image.isNull():
            painter.drawImage(self.rect(), self.image)

    def coordinates(self, event):
        if self.image.isNull() or not self.rect().contains(event.position().toPoint()):
            return None
        return {
            "x": int(event.position().x() * self.image.width() / self.width()),
            "y": int(event.position().y() * self.image.height() / self.height()),
        }

    def send_pointer(self):
        if self.position is not None:
            self.send("move", **self.position)
            self.position = None

    def mouseMoveEvent(self, event):
        self.position = self.coordinates(event)
        if not self.pointer_timer.isActive():
            self.pointer_timer.start()

    def mousePressEvent(self, event):
        position = self.coordinates(event)
        if position is not None and event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self.left_pressed = True
            self.send("press", **position)

    def mouseReleaseEvent(self, event):
        position = self.coordinates(event)
        if event.button() == Qt.MouseButton.LeftButton and self.left_pressed:
            self.left_pressed = False
            self.send_pointer()
            if position is None and not self.image.isNull():
                position = {
                    "x": min(self.image.width() - 1, max(0, int(event.position().x() * self.image.width() / self.width()))),
                    "y": min(self.image.height() - 1, max(0, int(event.position().y() * self.image.height() / self.height()))),
                }
            if position is not None:
                self.send("release", **position)

    def wheelEvent(self, event):
        position = self.coordinates(event)
        if position is not None:
            pixels = event.pixelDelta()
            if pixels.isNull():
                angle = event.angleDelta()
                dx, dy = round(angle.x() * 0.6), round(angle.y() * 0.6)
            else:
                dx, dy = pixels.x(), pixels.y()
            self.send("wheel", **position, delta_x=max(-960, min(960, -dx)),
                      delta_y=max(-960, min(960, -dy)))
            event.accept()

    def keyPressEvent(self, event):
        self.send("key-press", key=event.key(), text=event.text()[:32], modifiers=event.modifiers().value)

    def keyReleaseEvent(self, event):
        self.send("key-release", key=event.key(), text=event.text()[:32], modifiers=event.modifiers().value)


class TorTab(QWidget):
    is_tor_tab = True
    title_changed = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, parent, initial_address=None):
        super().__init__(parent)
        self.setAccessibleName("Tor tab")
        self.status = QLabel("Connecting to Tor…", self)
        self.address = QLineEdit(self)
        self.address.setAccessibleName("Tor address")
        self.address.setPlaceholderText("Search or enter a Tor address")
        self.address.returnPressed.connect(self.submit_address)
        self.canvas = Canvas(self.send, self)
        for sequence, action in (
            ("Ctrl+L", self.focus_address),
            ("Ctrl+W", self.close_requested.emit),
            ("Ctrl+R", lambda: self.send("reload")),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        self.navigation_buttons = {}
        for name, command in (("Tor back", "back"), ("Tor forward", "forward"), ("Reload Tor page", "reload")):
            button = QToolButton(self)
            button.setObjectName("igaMenuButton")
            button.setIconSize(QSize(browser.CHROME_ICON_SIZE, browser.CHROME_ICON_SIZE))
            button.setFixedSize(*browser.CHROME_CONTROL_SIZE)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.clicked.connect(lambda _checked=False, value=command: self.send(value))
            self.navigation_buttons[command] = button
            toolbar.addWidget(button)
        self.recolour_controls(getattr(parent, "caption_accent", "#a775df"))
        toolbar.addWidget(self.address, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status)
        layout.addLayout(toolbar)
        layout.addWidget(self.canvas, 1)
        self.closed = Event()
        self.outgoing = Queue(48)
        self.incoming = Queue(16)
        self.initial_address = initial_address
        self.frame_address = ""
        self.ready = False

        self.status_directory = TemporaryDirectory(prefix="iga-tor-tab-status-")
        env = os.environ.copy()
        env.pop("IGA_UPDATE_RESTART_TAG", None)
        env["IGA_TOR_STATUS_DIR"] = self.status_directory.name
        try:
            self.process = subprocess.Popen(
                worker_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except OSError:
            self.status_directory.cleanup()
            raise
        Thread(target=self.read_worker, daemon=True).start()
        Thread(target=self.write_worker, daemon=True).start()
        self.poll = QTimer(self, interval=25)
        self.poll.timeout.connect(self.poll_worker)
        self.poll.start()

    def read_worker(self):
        try:
            while not self.closed.is_set():
                line = self.process.stdout.readline(MAX_MESSAGE + 1)
                if not line or len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                    break
                message = json.loads(line)
                if not isinstance(message, dict):
                    break
                self.incoming.put_nowait(message)
        except (OSError, ValueError, Full):
            pass
        finally:
            self.closed.set()

    def write_worker(self):
        try:
            while not self.closed.is_set():
                try:
                    message = self.outgoing.get(timeout=0.1)
                except Empty:
                    continue
                self.process.stdin.write(message)
                self.process.stdin.flush()
        except OSError:
            self.closed.set()
        finally:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.status_directory.cleanup()

    def connection_status(self):
        if self.closed.is_set():
            return "Tor is disconnected." if self.ready else "Tor could not connect."
        if self.ready:
            return "Tor is connected."
        return tor_browser.connection_status(self.status_directory.name)

    def send(self, kind, **fields):
        if self.closed.is_set():
            return
        payload = json.dumps({"type": kind, **fields}, ensure_ascii=True).encode("ascii") + b"\n"
        if len(payload) <= MAX_COMMAND:
            try:
                self.outgoing.put_nowait(payload)
            except Full:
                self.closed.set()

    def recolour_controls(self, accent):
        for command, button in self.navigation_buttons.items():
            button.setIcon(bitmap_icon(browser.ICONS[command], QColor(accent), scale=1))

    def focus_address(self):
        self.address.setFocus()
        self.address.selectAll()

    def submit_address(self):
        if self.navigate(self.address.text()):
            self.canvas.setFocus()

    def navigate(self, value):
        preferences = browser.settings_from(getattr(self.window(), "settings", None))
        search = browser.search_template(preferences["iga_search"], preferences["iga_search_custom"])
        result = browser.to_url(value, search)
        if result is None:
            return False
        if result[0] == "refuse":
            self.status.setText(result[1])
            return False
        address = browser.external_address(result[1])
        if address is None:
            self.status.setText("Enter an HTTP or HTTPS address without credentials.")
            return False
        self.send("navigate", address=address)
        return True

    def poll_worker(self):
        if not self.ready:
            self.status.setText(self.connection_status())
        while not self.incoming.empty():
            message = self.incoming.get_nowait()
            kind = message.get("type")
            if kind == "ready":
                self.ready = True
                self.status.setText("Connected through Tor")
                self.send("visible", value=self.isVisible())
                self.canvas.send_size()
                if self.initial_address:
                    self.navigate(self.initial_address)
                    self.initial_address = None
            elif kind == "navigation":
                address, title = message.get("address"), message.get("title")
                if isinstance(address, str) and not self.address.hasFocus():
                    self.address.setText(address[:4096])
                if isinstance(title, str):
                    self.title_changed.emit(title[:128])
                if message.get("ok") is False:
                    self.status.setText("Tor could not load this page")
                elif message.get("ok") is True:
                    self.status.setText("Connected through Tor")
            elif kind == "frame":
                try:
                    self.canvas.image = decode_frame(message)
                except ValueError:
                    self.closed.set()
                    break
                address = message.get("address")
                self.frame_address = address[:4096] if isinstance(address, str) else ""
                self.canvas.update()
                self.send("ack-frame")
        if self.closed.is_set():
            self.poll.stop()
            self.canvas.image = QImage()
            self.canvas.update()
            self.address.setEnabled(False)
            self.status.setText("Tor disconnected" if self.ready else "Tor could not connect")

    def showEvent(self, event):
        super().showEvent(event)
        self.send("visible", value=True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.send("visible", value=False)

    def stop(self):
        self.closed.set()
        self.poll.stop()
