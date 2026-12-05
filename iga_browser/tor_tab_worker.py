"""Render a Tor tab in a dedicated, off-record desktop process."""

import base64
from collections import deque
import json
import os
from queue import Empty, Full, Queue
import sys
from threading import Event, Thread

MAX_COMMAND = 16384
MAX_FRAME = 8 * 1024 * 1024
MAX_SIDE = 1800
MAX_PENDING = 48
MAX_DIALOG_TEXT = 2048


SCROLL_VIEWPORT = """((x, y, dx, dy) => {
    for (let node = document.elementFromPoint(x, y); node && node !== document.body;
         node = node.parentElement || node.getRootNode().host) {
        const style = getComputedStyle(node);
        const scrollable = value => value === "auto" || value === "scroll" || value === "overlay";
        const canScroll = (delta, position, limit) => delta < 0 ? position > 0 : delta > 0 && position < limit;
        if ((scrollable(style.overflowY) && canScroll(dy, node.scrollTop, node.scrollHeight - node.clientHeight)) ||
            (scrollable(style.overflowX) && canScroll(dx, node.scrollLeft, node.scrollWidth - node.clientWidth))) {
            node.scrollBy({left: dx, top: dy, behavior: "instant"});
            return;
        }
    }
    window.scrollBy({left: dx, top: dy, behavior: "instant"});
})"""


def receive_commands(stream, commands, done):
    """Read a bounded command stream. Closing the parent pipe ends the session."""
    try:
        while not done.is_set():
            line = stream.readline(MAX_COMMAND + 1)
            if not line or len(line) > MAX_COMMAND or not line.endswith(b"\n"):
                return
            event = json.loads(line)
            if not isinstance(event, dict):
                return
            commands.put_nowait(event)
    except (OSError, ValueError, OverflowError, Full):
        return
    finally:
        done.set()


def run(folder=None):
    """Run using inherited pipes only. The normal browser process receives pixels and navigation status."""
    from PyQt6.QtCore import QByteArray, QBuffer, QEvent, QEventLoop, QIODevice, QPointF, QTimer, Qt, QUrl
    from PyQt6.QtGui import QImage, QKeyEvent, QMouseEvent
    from PyQt6.QtWidgets import QApplication
    from . import browser, desktop

    if sys.stdin is None or sys.stdout is None:
        return 2
    commands = Queue(MAX_PENDING)
    messages = Queue(8)
    done = Event()
    Thread(target=receive_commands, args=(sys.stdin.buffer, commands, done), daemon=True).start()

    def write_messages():
        try:
            while not done.is_set():
                try:
                    event = messages.get(timeout=0.1)
                except Empty:
                    continue
                sys.stdout.buffer.write(json.dumps(event, ensure_ascii=True).encode("ascii") + b"\n")
                sys.stdout.buffer.flush()
        except OSError:
            done.set()

    Thread(target=write_messages, daemon=True).start()
    os.environ["QT_QPA_PLATFORM"] = "windows" if sys.platform == "win32" else "offscreen"

    def ready(app, window):
        container = window.centralWidget()
        sizes = deque(maxlen=1)
        visible = True
        frame_outstanding = False
        mouse_down = False
        initialized = False
        last_status = None
        last_image = QImage()
        last_frame_address = ""
        dialog_sequence = 0
        pending_dialog = None
        dialog_reply = (False, "")

        def show_website_dialog(kind, origin, message, text):
            nonlocal dialog_sequence, pending_dialog, dialog_reply
            if done.is_set() or messages.full() or not visible or pending_dialog is not None:
                return False, ""
            dialog_sequence += 1
            loop = QEventLoop(window)
            pending_dialog = (dialog_sequence, loop)
            dialog_reply = (False, "")
            parts = QUrl.UrlFormattingOption
            request_origin = origin.adjusted(parts.RemoveUserInfo | parts.RemovePath | parts.RemoveQuery | parts.RemoveFragment)
            messages.put_nowait({"type": "script_dialog", "dialog": dialog_sequence, "kind": kind,
                                 "origin": request_origin.toString()[:512], "message": message[:4096],
                                 "text": text[:MAX_DIALOG_TEXT]})
            timeout = QTimer(loop, interval=120000, singleShot=True)
            timeout.timeout.connect(loop.quit)
            timeout.start()
            loop.exec()
            timeout.stop()
            pending_dialog = None
            loop.deleteLater()
            return dialog_reply

        window.show_website_dialog = show_website_dialog

        def report_navigation(ok=None, address=None):
            nonlocal last_status
            view = container.agent_view()
            if view is None or messages.full():
                return
            address = address or browser.external_address(view.url().toString())
            start = not address and view.title() == "Start"
            if not address and not start:
                # Local failure documents must not replace the requested address or its error.
                return
            title = "Tor" if start else view.title()[:256]
            status = {
                "type": "navigation",
                "address": (address or "")[:4096],
                "title": title if ok is not False else "Page unavailable",
                "loading": view.page().isLoading() if ok is None else False,
                "back": view.history().canGoBack(),
                "forward": view.history().canGoForward(),
                "ok": ok,
            }
            if status != last_status:
                messages.put_nowait(status)
                last_status = status

        def report_result(result):
            address = browser.external_address(result.url().toString())
            if address and result.status() == result.LoadStatus.LoadFailedStatus:
                report_navigation(False, address)
            elif result.status() == result.LoadStatus.LoadSucceededStatus:
                report_navigation(True, address)

        def capture():
            nonlocal frame_outstanding, last_image, last_frame_address
            view = container.agent_view()
            if not visible or frame_outstanding or view is None or messages.full():
                return
            picture = view.grab()
            if picture.isNull():
                return
            ratio = picture.devicePixelRatio()
            width = round(picture.width() / ratio)
            height = round(picture.height() / ratio)
            if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
                return
            image = picture.toImage()
            if image.devicePixelRatio() != 1:
                image = image.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
                image.setDevicePixelRatio(1)
            address = (browser.external_address(view.url().toString()) or "")[:4096]
            if address == last_frame_address and image == last_image:
                return
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if image.save(buffer, "PNG") and data.size() <= MAX_FRAME:
                last_image = image
                last_frame_address = address
                frame_outstanding = True
                messages.put_nowait({"type": "frame", "width": width, "height": height, "address": address,
                                      "png": base64.b64encode(bytes(data)).decode("ascii")})

        def poll():
            nonlocal visible, frame_outstanding, mouse_down, initialized, dialog_reply
            if done.is_set():
                if pending_dialog is not None:
                    pending_dialog[1].quit()
                window.close()
                return
            view = container.agent_view()
            if view is None:
                return
            if not initialized:
                initialized = True
                if not view.page().profile().isOffTheRecord():
                    window.close()
                    return
                messages.put_nowait({"type": "ready"})
                view.urlChanged.connect(lambda _url: report_navigation())
                view.titleChanged.connect(lambda _title: report_navigation())
                view.loadStarted.connect(report_navigation)
                view.page().loadingChanged.connect(report_result)
            for _ in range(MAX_PENDING):
                try:
                    event = commands.get_nowait()
                except Empty:
                    break
                kind = event.get("type")
                if kind == "quit":
                    if pending_dialog is not None:
                        pending_dialog[1].quit()
                    window.close()
                    return
                if kind == "script_reply":
                    sequence, accepted, text = (event.get(key) for key in ("dialog", "accepted", "text"))
                    if (pending_dialog is not None and type(sequence) is int and sequence == pending_dialog[0]
                            and type(accepted) is bool and isinstance(text, str) and len(text) <= MAX_DIALOG_TEXT):
                        dialog_reply = (accepted, text if accepted else "")
                        pending_dialog[1].quit()
                if kind == "ack-frame":
                    frame_outstanding = False
                elif kind == "visible" and type(event.get("value")) is bool:
                    visible = event["value"]
                elif kind == "navigate":
                    value = event.get("address")
                    address = browser.external_address(value) if isinstance(value, str) else None
                    if address:
                        container.agent_navigate(address)
                elif kind in ("back", "forward", "reload", "stop"):
                    getattr(view, kind)()
                elif kind == "resize":
                    width, height = (event.get(key) for key in ("width", "height"))
                    if all(type(size) is int and 240 <= size <= MAX_SIDE for size in (width, height)):
                        sizes.append((width, height))
                elif kind in ("press", "release", "move"):
                    x, y = (event.get(key) for key in ("x", "y"))
                    if not (type(x) is int and type(y) is int and 0 <= x < view.width() and 0 <= y < view.height()):
                        continue
                    target = view.focusProxy() or view
                    action = {"press": QEvent.Type.MouseButtonPress, "release": QEvent.Type.MouseButtonRelease,
                              "move": QEvent.Type.MouseMove}[kind]
                    button = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
                    if kind != "move":
                        mouse_down = kind == "press"
                    buttons = Qt.MouseButton.LeftButton if mouse_down else Qt.MouseButton.NoButton
                    position = QPointF(x, y)
                    mapped = QPointF(target.mapFrom(view, position.toPoint()))
                    global_position = QPointF(view.mapToGlobal(position.toPoint()))
                    QApplication.sendEvent(target, QMouseEvent(action, mapped, global_position, button, buttons,
                                                              Qt.KeyboardModifier.NoModifier))
                elif kind == "wheel":
                    x, y, delta_x, delta_y = (event.get(key) for key in ("x", "y", "delta_x", "delta_y"))
                    if not (all(type(number) is int for number in (x, y, delta_x, delta_y))
                            and 0 <= x < view.width() and 0 <= y < view.height()
                            and abs(delta_x) <= 960 and abs(delta_y) <= 960):
                        continue
                    # A hidden native window has no platform wheel focus. Scroll its DOM in the isolated world.
                    view.page().runJavaScript(SCROLL_VIEWPORT + f"({x},{y},{delta_x},{delta_y})", 1)
                elif kind in ("key-press", "key-release"):
                    key, text, bits = (event.get(field) for field in ("key", "text", "modifiers"))
                    mask = (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier |
                            Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier |
                            Qt.KeyboardModifier.KeypadModifier).value
                    if (type(key) is int and 0 <= key < 0x02000000 and isinstance(text, str)
                            and len(text) <= 32 and type(bits) is int and bits >= 0 and bits & ~mask == 0):
                        action = QEvent.Type.KeyPress if kind == "key-press" else QEvent.Type.KeyRelease
                        QApplication.sendEvent(view.focusProxy() or view,
                                               QKeyEvent(action, key, Qt.KeyboardModifier(bits), text))
            if sizes:
                width, height = sizes.pop()
                # The worker browser keeps its own chrome hidden behind the captured content.
                window.resize(min(MAX_SIDE, width + window.width() - view.width()),
                              min(MAX_SIDE, height + window.height() - view.height()))

        inputs = QTimer(window)
        inputs.timeout.connect(poll)
        inputs.start(20)
        frames = QTimer(window)
        frames.timeout.connect(capture)
        frames.start(80)

    try:
        return desktop.main(["--tor"], folder=folder, on_ready=ready, tor_worker_cancelled=done)
    finally:
        done.set()
