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

from PyQt6.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QImageReader, QKeySequence, QPainter, QShortcut
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

from . import browser, dialogs, tor_browser
from .chrome import TOR_GLYPH
from .navigation import ReloadButton
from .pixelicon import bitmap_icon
from .tor_tab_worker import MAX_COMMAND, MAX_DIALOG_TEXT, MAX_FRAME, MAX_SIDE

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
        self.resize_timer = QTimer(self, interval=33, singleShot=True)
        self.resize_timer.timeout.connect(self.send_size)
        self.pointer_timer = QTimer(self, interval=20, singleShot=True)
        self.pointer_timer.timeout.connect(self.send_pointer)

    def send_size(self):
        self.send("resize", width=min(MAX_SIDE, self.width()), height=min(MAX_SIDE, self.height()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.resize_timer.isActive():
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


class TorAddressFrame(QFrame):
    def paintEvent(self, event):
        super().paintEvent(event)
        browser.paint_address_inset(self)


class TorAddressField(QLineEdit):
    def __init__(self, colours, parent):
        super().__init__(parent)
        self.colours = colours

    def paintEvent(self, event):
        super().paintEvent(event)
        browser.paint_address_scheme(self, self.colours, self.colours["tor_address"])


class TorTab(QWidget):
    is_tor_tab = True
    title_changed = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, parent, colours, initial_address=None):
        super().__init__(parent)
        self.setAccessibleName("Tor tab")
        self.colours = colours
        self.diagnostics = getattr(parent, "diagnostics", None)
        self.loading = False
        address_panel = TorAddressFrame(self)
        address_panel.setObjectName("igaTorAddress")
        address_layout = QHBoxLayout(address_panel)
        address_layout.setContentsMargins(0, 0, 0, 0)
        address_layout.setSpacing(0)
        self.identity = QLabel(address_panel)
        self.identity.setObjectName("igaTorIdentity")
        self.identity.setFixedWidth(34)
        self.identity.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.identity.setAccessibleName("Tor connection")
        self.status = QLabel(address_panel)
        self.status.setObjectName("igaTorStatus")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.set_status("Connecting to Tor…")
        self.address = TorAddressField(colours, address_panel)
        self.address.setObjectName("tabfield")
        font = QFont()
        font.setPixelSize(14)
        self.address.setFont(font)
        self.address.setTextMargins(0, 0, 8, 0)
        self.address.setAccessibleName("Tor address")
        self.address.setPlaceholderText("Search or enter a Tor address")
        self.address.returnPressed.connect(self.submit_address)
        self.canvas = Canvas(self.send, self)
        self.toolbar = QFrame(self)
        self.toolbar.setObjectName("igaTorToolbar")
        self.toolbar.setFixedHeight(browser.ROW_HEIGHT + 1)
        toolbar = QHBoxLayout(self.toolbar)
        toolbar.setContentsMargins(0, 0, 0, 1)
        toolbar.setSpacing(0)
        self.navigation_buttons = {}
        for command in ("back", "forward", "reload"):
            name = browser.ICON_WORDS[command]
            button = ReloadButton(self.toolbar) if command == "reload" else QPushButton(self.toolbar)
            button.setObjectName("igaNavigationButton")
            button.setIconSize(QSize(browser.CHROME_ICON_SIZE, browser.CHROME_ICON_SIZE))
            button.setFixedSize(*browser.CHROME_CONTROL_SIZE)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setEnabled(False)
            button.clicked.connect(lambda _checked=False, value=command: self.navigation_action(value))
            self.navigation_buttons[command] = button
            toolbar.addWidget(button)
        for sequence, action in (
            ("Ctrl+L", self.focus_address),
            ("Ctrl+W", self.close_requested.emit),
            ("Ctrl+R", self.reload_page),
            ("Escape", self.stop_loading),
            ("Alt+Left", self.navigation_buttons["back"].click),
            ("Alt+Right", self.navigation_buttons["forward"].click),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.apply_theme(colours)
        address_layout.addWidget(self.identity)
        address_layout.addWidget(self.address, 1)
        address_layout.addWidget(self.status)
        toolbar.addWidget(address_panel, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.toolbar)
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
            self.record_connection("failed")
            raise
        self.record_connection("opening")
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

    def record_connection(self, state):
        if self.diagnostics is not None:
            self.diagnostics.record("tor", state=state)

    def connection_status(self):
        if self.closed.is_set():
            return "Tor is disconnected." if self.ready else "Tor could not connect."
        if self.ready:
            return "Tor is connected."
        return tor_browser.connection_status(self.status_directory.name)

    def send(self, kind, **fields):
        if self.closed.is_set():
            return
        payload = json.dumps({"type": kind, **fields}, ensure_ascii=False).encode("utf-8") + b"\n"
        if len(payload) <= MAX_COMMAND:
            try:
                self.outgoing.put_nowait(payload)
            except Full:
                self.closed.set()

    def set_status(self, text):
        self.status.setToolTip(text)
        self.status.setAccessibleName(text)
        self.fit_status()
        self.identity.setToolTip(text)
        self.identity.setAccessibleDescription(text)

    def fit_status(self):
        available = max(0, min(225, self.width() - 365))
        self.status.setVisible(available > 0)
        self.status.setText(self.status.fontMetrics().elidedText(
            self.status.toolTip(), Qt.TextElideMode.ElideRight, available))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_status()

    def apply_theme(self, colours):
        self.colours = colours
        for command, button in self.navigation_buttons.items():
            self.update_navigation_icon(command, button)
        self.identity.setPixmap(bitmap_icon(TOR_GLYPH, QColor(colours["accent"]), scale=2).pixmap(16, 16))
        self.address.update()

    def update_navigation_icon(self, command, button):
        glyph = "stop" if command == "reload" and self.loading else command
        foreground = QColor(self.colours["accent"])
        muted = browser.disabled_icon_colour(QColor(self.colours["bg"]), foreground)
        button.setIcon(bitmap_icon(browser.ICONS[glyph], foreground, scale=browser.ICON_SCALE, disabled=muted))
        button.setToolTip(browser.ICON_WORDS[glyph])
        button.setAccessibleName(browser.ICON_WORDS[glyph])

    def navigation_action(self, command):
        if command != "reload":
            self.send(command)
        elif self.loading:
            self.stop_loading()
        else:
            self.reload_page()

    def reload_page(self):
        if not self.loading:
            self.navigation_buttons["reload"].start_spin()
        self.send("reload")

    def stop_loading(self):
        if self.loading:
            self.navigation_buttons["reload"].cancel_spin()
            self.send("stop")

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
            self.set_status(result[1])
            return False
        address = browser.external_address(result[1])
        if address is None:
            self.set_status("Enter an HTTP or HTTPS address without credentials.")
            return False
        self.send("navigate", address=address)
        return True

    def poll_worker(self):
        if not self.ready:
            self.set_status(self.connection_status())
        while not self.incoming.empty():
            message = self.incoming.get_nowait()
            kind = message.get("type")
            if kind == "script_dialog":
                QTimer.singleShot(0, lambda message=message: self.script_dialog(message))
            elif kind == "ready":
                self.ready = True
                self.record_connection("ready")
                self.navigation_buttons["reload"].setEnabled(True)
                self.set_status("Connected through Tor")
                self.send("visible", value=self.isVisible())
                self.canvas.send_size()
                if self.initial_address:
                    self.navigate(self.initial_address)
                    self.initial_address = None
            elif kind == "navigation":
                for key in ("back", "forward"):
                    self.navigation_buttons[key].setEnabled(message.get(key) is True)
                self.loading = message.get("loading") is True
                self.update_navigation_icon("reload", self.navigation_buttons["reload"])
                address, title = message.get("address"), message.get("title")
                if isinstance(address, str) and not self.address.hasFocus():
                    self.address.setText(address[:4096])
                if isinstance(title, str):
                    self.title_changed.emit(title[:128])
                if message.get("ok") is False:
                    self.set_status("Tor could not load this page")
                elif message.get("ok") is True:
                    self.set_status("Connected through Tor")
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
            self.record_connection("disconnected" if self.ready else "failed")
            self.poll.stop()
            self.canvas.image = QImage()
            self.canvas.update()
            self.address.setEnabled(False)
            for button in self.navigation_buttons.values():
                button.setEnabled(False)
            self.set_status("Tor disconnected" if self.ready else "Tor could not connect")

    def script_dialog(self, request):
        sequence = request.get("dialog")
        kind, origin, message, text = (request.get(key) for key in ("kind", "origin", "message", "text"))
        if (self.closed.is_set() or type(sequence) is not int
                or not all(isinstance(value, str) for value in (kind, origin, message, text))):
            return
        accepted, reply = False, ""
        if self.isVisible() and QApplication.activeModalWidget() is None:
            accepted, reply = dialogs.website_request(self, kind, QUrl(origin), message, text,
                                                       max_length=MAX_DIALOG_TEXT)
        self.send("script_reply", dialog=sequence, accepted=accepted, text=reply)

    def showEvent(self, event):
        super().showEvent(event)
        self.send("visible", value=True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.send("visible", value=False)

    def stop(self):
        if not self.closed.is_set():
            self.record_connection("closed")
        self.closed.set()
        self.poll.stop()
