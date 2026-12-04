"""Desktop SSH tabs using the native OpenSSH client and a pseudoterminal."""
import ipaddress
import os
from pathlib import Path
import queue
import re
from shutil import which
import subprocess
import sys
from threading import Event, Thread
import time



class CleanupTracker:
    """Wait for cleanup of the terminal processes this browser started."""
    def __init__(self):
        self._workers = []

    def close(self, process):
        self._workers = [worker for worker in self._workers if worker.is_alive()]

        def finish():
            try:
                process.terminate(force=True)
            except (EOFError, OSError, RuntimeError):
                pass
            try:
                process.close(force=True)
            except (EOFError, OSError, RuntimeError):
                pass

        worker = Thread(target=finish, daemon=True)
        self._workers.append(worker)
        worker.start()

    def wait(self, timeout):
        deadline = time.monotonic() + timeout
        for worker in self._workers:
            worker.join(max(0, deadline - time.monotonic()))
        self._workers = [worker for worker in self._workers if worker.is_alive()]
        return not self._workers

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


def local_shell():
    """Prefer the current platform's shell. Unconfigured WSL leaves SSH as the fallback."""
    if sys.platform == "win32":
        executable = which("wsl.exe")
        if not executable:
            return None
        try:
            result = subprocess.run([executable, "--list", "--quiet"], capture_output=True,
                                    timeout=4, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return None
        data = result.stdout
        encoding = "utf-16-le" if data.startswith(b"\xff\xfe") or b"\0" in data else "utf-8"
        distributions = data.decode(encoding, errors="replace").strip("\ufeff\x00\r\n ")
        if result.returncode == 0 and distributions:
            return [executable], "WSL"
        return None
    shell = os.environ.get("SHELL") or "/bin/sh"
    if not os.path.isabs(shell) or not os.access(shell, os.X_OK):
        shell = "/bin/sh"
    return [shell, "-l"], "Local terminal"


def appearance_dialog(window, appearance):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontDatabase
    from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFontComboBox, QFormLayout, QLabel,
                                 QSlider, QSpinBox, QVBoxLayout)

    dialog = QDialog(window)
    dialog.setWindowTitle("Terminal appearance")
    form = QFormLayout()
    family = QFontComboBox()
    family.setFontFilters(QFontComboBox.FontFilter.MonospacedFonts)
    family.setCurrentFont(QFont(appearance["font"]) if appearance["font"]
                          else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    size = QSpinBox()
    size.setRange(8, 28)
    size.setValue(appearance["size"])
    opacity = QSlider(Qt.Orientation.Horizontal)
    opacity.setRange(0, 100)
    opacity.setValue(appearance["opacity"])
    opacity.setAccessibleName("Terminal background opacity")
    percentage = QLabel(f'{appearance["opacity"]}%')
    opacity.valueChanged.connect(lambda value: percentage.setText(f"{value}%"))
    scheme = QComboBox()
    for name, value in (("Follow IGA", "system"), ("Dark", "dark"), ("Light", "light")):
        scheme.addItem(name, value)
    scheme.setCurrentIndex(max(0, scheme.findData(appearance["scheme"])))
    form.addRow("Colour scheme", scheme)
    form.addRow("Monospace font", family)
    form.addRow("Font size", size)
    form.addRow("Background opacity", opacity)
    form.addRow("", percentage)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout = QVBoxLayout(dialog)
    layout.addLayout(form)
    layout.addWidget(buttons)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return {"font": family.currentFont().family(), "size": size.value(),
                "opacity": opacity.value(), "scheme": scheme.currentData()}
    return None


def spawn_pty(args, rows, cols):
    env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original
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


def build(window, args, appearance=None, cleanup=None):
    cleanup = cleanup or CleanupTracker()
    import pyte
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QColor, QFont, QFontDatabase, QKeySequence, QTextCharFormat, QTextCursor
    from PyQt6.QtWidgets import QApplication, QPlainTextEdit

    process = spawn_pty(args, 24, 80)
    output = queue.Queue(maxsize=128)
    stopped = Event()
    class Screen(pyte.Screen):
        primary = None
        fields = ("buffer", "cursor", "margins", "mode", "savepoints", "tabstops")

        def set_mode(self, *modes, **options):
            if options.get("private") and {47, 1047, 1049}.intersection(modes) and self.primary is None:
                self.primary = tuple(getattr(self, key) for key in self.fields), self.lines, self.columns
                alternate = pyte.Screen(self.columns, self.lines)
                for key in self.fields:
                    setattr(self, key, getattr(alternate, key))
                self.dirty.update(range(self.lines))
            super().set_mode(*modes, **options)

        def reset_mode(self, *modes, **options):
            super().reset_mode(*modes, **options)
            if options.get("private") and {47, 1047, 1049}.intersection(modes) and self.primary is not None:
                values, lines, columns = self.primary
                self.primary = None
                target_lines, target_columns = self.lines, self.columns
                for key, value in zip(self.fields, values):
                    setattr(self, key, value)
                self.lines, self.columns = lines, columns
                self.resize(lines=target_lines, columns=target_columns)
                self.dirty.update(range(self.lines))

        def write_process_input(self, data):
            try:
                process.write(data)
            except (EOFError, OSError):
                pass

    screen = Screen(80, 24)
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
            self.setAccessibleName("Terminal")
            self.setReadOnly(True)
            self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setUndoRedoEnabled(False)
            self.formats = {}
            self.appearance = appearance or {"font": "", "size": 11, "opacity": 50, "scheme": "system"}
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.refresh)
            self.apply_appearance(self.appearance)
            if self.connected:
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
            text = key_text.get(event.key(), event.text())
            if 1 << 5 in screen.mode and text in ("\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D"):
                text = "\x1bO" + text[-1]
            self.write(text)

        def resizeEvent(self, event):
            super().resizeEvent(event)
            self.sync_size()

        def sync_size(self):
            metrics = self.fontMetrics()
            viewport = self.viewport().size()
            rows = max(4, viewport.height() // metrics.lineSpacing())
            cols = max(12, (viewport.width() - 8) // metrics.horizontalAdvance("M"))
            if (rows, cols) != (screen.lines, screen.columns):
                screen.resize(lines=rows, columns=cols)
                QTimer.singleShot(0, self.render_screen)
                if self.connected:
                    try:
                        process.setwinsize(rows, cols)
                    except (EOFError, OSError):
                        self.disconnect()

        def apply_appearance(self, values):
            self.appearance = values
            font = (QFont(values["font"]) if values["font"]
                    else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            font.setPointSize(values["size"])
            self.setFont(font)
            self.formats.clear()
            scheme = values.get("scheme", "system")
            self.dark = getattr(window, "terminal_dark", True) if scheme == "system" else scheme == "dark"
            self.default_foreground = "#e9edf7" if self.dark else "#172231"
            self.default_background = "#0b0f17" if self.dark else "#eaf0f6"
            tint = QColor(self.default_background)
            alpha = round(values["opacity"] * 255 / 100)
            self.setStyleSheet(f"QPlainTextEdit {{ background-color: rgba({tint.red()}, {tint.green()}, "
                               f"{tint.blue()}, {alpha}); color: {self.default_foreground}; border: 0; }}")
            self.sync_size()
            self.render_screen(reset=True)

        def cell_format(self, cell):
            key = tuple(cell)[1:]
            if key in self.formats:
                return self.formats[key]
            colours = {
                "black": "#11141c", "red": "#ec636c", "green": "#77c991", "brown": "#e4b567",
                "yellow": "#e4b567", "blue": "#7aabff", "magenta": "#dc8eff",
                "cyan": "#77d8dc", "white": "#dce2ed", "brightblack": "#778296",
                "brightred": "#ff8890", "brightgreen": "#a1e8b1", "brightyellow": "#f8dc98",
                "brightblue": "#a5c5ff", "brightmagenta": "#edb0ff", "brightcyan": "#a1f2f3",
                "brightwhite": "#ffffff",
            }

            def colour(name, fallback):
                if len(name) == 6 and all(char in "0123456789abcdefABCDEF" for char in name):
                    return QColor("#" + name)
                return QColor(colours.get(name, fallback))

            if not self.dark:
                colours.update(red="#a83241", green="#236a36", brown="#795616", yellow="#795616",
                               blue="#2456a2", magenta="#79357e", cyan="#176473", white="#485268",
                               brightblack="#5c6674", brightred="#be2f45", brightgreen="#276934",
                               brightyellow="#795616", brightblue="#2456a2", brightmagenta="#87358e",
                               brightcyan="#176473", brightwhite="#263447")
            foreground = colour(cell.fg, self.default_foreground)
            background = colour(cell.bg, self.default_background)
            if cell.reverse:
                foreground, background = background, foreground
            fmt = QTextCharFormat()
            fmt.setForeground(foreground)
            if cell.bg != "default" or cell.reverse:
                fmt.setBackground(background)
            fmt.setFontWeight(QFont.Weight.Bold if cell.bold else QFont.Weight.Normal)
            fmt.setFontItalic(cell.italics)
            fmt.setFontUnderline(cell.underscore)
            fmt.setFontStrikeOut(cell.strikethrough)
            if len(self.formats) > 4096:
                self.formats.clear()
            self.formats[key] = fmt
            return fmt

        def render_screen(self, reset=False):
            if reset or self.document().blockCount() != screen.lines:
                self.setPlainText("\n" * (screen.lines - 1))
                screen.dirty.update(range(screen.lines))
            selection = self.textCursor()
            position, anchor = selection.position(), selection.anchor()
            cursor = QTextCursor(self.document())
            cursor.beginEditBlock()
            for row in sorted(screen.dirty):
                block = self.document().findBlockByNumber(row)
                if not block.isValid():
                    continue
                cursor.setPosition(block.position())
                cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                cells = screen.buffer[row]
                end = max((column + 1 for column, cell in cells.items()
                           if cell.data.strip() or cell.bg != "default" or cell.reverse), default=0)
                span, previous = [], None
                for column in range(min(screen.columns, end)):
                    cell = cells[column]
                    if not cell.data:
                        continue
                    fmt = self.cell_format(cell)
                    if span and fmt != previous:
                        cursor.insertText("".join(span), previous)
                        span.clear()
                    span.append(cell.data)
                    previous = fmt
                if span:
                    cursor.insertText("".join(span), previous)
            cursor.endEditBlock()
            screen.dirty.clear()
            if selection.hasSelection():
                limit = max(0, self.document().characterCount() - 1)
                selection.setPosition(min(anchor, limit))
                selection.setPosition(min(position, limit), QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(selection)
            else:
                line = self.document().findBlockByNumber(screen.cursor.y)
                if line.isValid():
                    selection.setPosition(line.position() + min(screen.cursor.x, line.length() - 1))
                    self.setTextCursor(selection)
                    self.ensureCursorVisible()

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
                    stream.feed("\r\n\r\nTerminal session ended.")
                    changed = True
                    break
                stream.feed(chunk)
                changed = True
            if changed:
                self.render_screen()

        def disconnect(self):
            self.connected = False
            if stopped.is_set():
                return
            stopped.set()
            self.timer.stop()

            cleanup.close(process)

    return Pane()
