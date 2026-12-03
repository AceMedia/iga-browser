"""Desktop SSH tabs using the native OpenSSH client and a pseudoterminal."""
import ipaddress
import os
from pathlib import Path
import queue
import re
from shutil import which
import sys
from threading import Event, Thread


def ssh_arguments(host, port, username, identity=""):
    host, username = host.strip(), username.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        host = host.encode("idna").decode("ascii")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", host):
            raise ValueError("Enter an SSH host name or IP address.")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", username):
        raise ValueError("Enter a valid SSH username.")
    if not 1 <= port <= 65535:
        raise ValueError("Enter a port from 1 to 65535.")
    command = which("ssh")
    if command is None:
        raise OSError("OpenSSH is not installed or is not on PATH.")
    args = [command, "-tt", "-o", "StrictHostKeyChecking=ask", "-o", "ForwardAgent=no",
            "-o", "ClearAllForwardings=yes", "-o", "PermitLocalCommand=no", "-o", "ControlPath=none",
            "-p", str(port), "-l", username]
    if identity:
        key = Path(identity).expanduser().absolute()
        if not key.is_file():
            raise ValueError("The selected identity file is unavailable.")
        args.extend(["-i", str(key)])
    return [*args, "--", host]


def spawn_pty(args, rows, cols):
    env = {**os.environ, "TERM": "xterm-256color"}
    if sys.platform == "win32":
        from winpty import Backend, PtyProcess
        return PtyProcess.spawn(args, env=env, dimensions=(rows, cols), backend=str(Backend.ConPTY))
    from ptyprocess import PtyProcessUnicode
    return PtyProcessUnicode.spawn(args, env=env, dimensions=(rows, cols))


def connect_dialog(window):
    from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QSpinBox,
                                 QVBoxLayout)

    dialog = QDialog(window)
    dialog.setWindowTitle("New SSH tab")
    form = QFormLayout()
    host, username, identity = QLineEdit(), QLineEdit(), QLineEdit()
    port = QSpinBox()
    port.setRange(1, 65535)
    port.setValue(22)
    identity.setPlaceholderText("Optional private key path")
    form.addRow("Host", host)
    form.addRow("Username", username)
    form.addRow("Port", port)
    form.addRow("Identity file", identity)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Connect")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout = QVBoxLayout(dialog)
    layout.addLayout(form)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return host.text(), port.value(), username.text(), identity.text()


def build(window, args):
    import pyte
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFontDatabase, QKeySequence, QTextCursor
    from PyQt6.QtWidgets import QApplication, QPlainTextEdit

    process = spawn_pty(args, 24, 80)
    output = queue.Queue(maxsize=128)
    stopped = Event()
    screen = pyte.Screen(80, 24)
    stream = pyte.Stream(screen)

    def queue_output(chunk):
        while not stopped.is_set():
            try:
                output.put(chunk, timeout=0.1)
                return
            except queue.Full:
                pass

    def read_output():
        try:
            while not stopped.is_set():
                chunk = process.read(4096)
                if not chunk:
                    break
                queue_output(chunk)
        except (EOFError, OSError):
            pass
        queue_output(None)

    Thread(target=read_output, daemon=True).start()
    key_text = {
        Qt.Key.Key_Return: "\r", Qt.Key.Key_Enter: "\r", Qt.Key.Key_Backspace: "\x7f",
        Qt.Key.Key_Tab: "\t", Qt.Key.Key_Escape: "\x1b", Qt.Key.Key_Delete: "\x1b[3~",
        Qt.Key.Key_Up: "\x1b[A", Qt.Key.Key_Down: "\x1b[B", Qt.Key.Key_Right: "\x1b[C",
        Qt.Key.Key_Left: "\x1b[D", Qt.Key.Key_Home: "\x1b[H", Qt.Key.Key_End: "\x1b[F",
        Qt.Key.Key_PageUp: "\x1b[5~", Qt.Key.Key_PageDown: "\x1b[6~",
    }

    class Pane(QPlainTextEdit):
        connected = True

        def __init__(self):
            super().__init__(window)
            self.setObjectName("igaSshTerminal")
            self.setAccessibleName("SSH terminal")
            self.setReadOnly(True)
            self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.refresh)
            self.timer.start(30)

        def write(self, data):
            if data and self.connected:
                try:
                    process.write(data)
                except (EOFError, OSError):
                    self.disconnect()

        def keyPressEvent(self, event):
            if event.matches(QKeySequence.StandardKey.Copy) and self.textCursor().hasSelection():
                self.copy()
                return
            if event.matches(QKeySequence.StandardKey.Paste) or (
                event.key() == Qt.Key.Key_V and event.modifiers() ==
                (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            ):
                text = QApplication.clipboard().text()
                if "\n" not in text and "\r" not in text:
                    self.write(text)
                else:
                    from PyQt6.QtWidgets import QMessageBox
                    if QMessageBox.question(self, "Paste into SSH terminal?",
                                             "This paste contains multiple lines and may run commands.") == QMessageBox.StandardButton.Yes:
                        self.write(text.replace("\r\n", "\r").replace("\n", "\r"))
                return
            self.write(key_text.get(event.key(), event.text()))

        def resizeEvent(self, event):
            super().resizeEvent(event)
            metrics = self.fontMetrics()
            viewport = self.viewport().size()
            rows = max(4, viewport.height() // metrics.lineSpacing())
            cols = max(12, (viewport.width() - 8) // metrics.horizontalAdvance("M"))
            if (rows, cols) != (screen.lines, screen.columns):
                screen.resize(lines=rows, columns=cols)
                if self.connected:
                    try:
                        process.setwinsize(rows, cols)
                    except (EOFError, OSError):
                        self.disconnect()

        def refresh(self):
            changed = False
            for _ in range(32):
                try:
                    chunk = output.get_nowait()
                except queue.Empty:
                    break
                if chunk is None:
                    self.connected = False
                    self.timer.stop()
                    changed = True
                    break
                stream.feed(chunk)
                changed = True
            if changed:
                text = "\n".join(line.rstrip() for line in screen.display)
                if not self.connected:
                    text = text.rstrip() + "\n\nSSH session ended."
                cursor = self.textCursor()
                position, anchor = cursor.position(), cursor.anchor()
                selecting = cursor.hasSelection()
                self.setPlainText(text)
                if selecting:
                    end = max(0, self.document().characterCount() - 1)
                    cursor.setPosition(min(anchor, end))
                    cursor.setPosition(min(position, end), QTextCursor.MoveMode.KeepAnchor)
                    self.setTextCursor(cursor)
                else:
                    line = self.document().findBlockByNumber(screen.cursor.y)
                    if line.isValid():
                        cursor.setPosition(line.position() + min(screen.cursor.x, line.length() - 1))
                        self.setTextCursor(cursor)
                        self.ensureCursorVisible()

        def disconnect(self):
            self.connected = False
            stopped.set()
            self.timer.stop()
            try:
                process.close(force=True)
            except (EOFError, OSError):
                pass

    return Pane()
