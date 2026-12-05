"""Embed the optional NordVPN browser in an IGA Windows tab."""
import ctypes
from ctypes import wintypes
from pathlib import Path
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from threading import Thread
import time

from PyQt6.QtCore import QProcess, QTimer, Qt
from PyQt6.QtGui import QWindow
from PyQt6.QtWidgets import QLabel, QMessageBox, QVBoxLayout, QWidget

from . import nordvpn_host


def _process_windows(pid):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    matches = []

    @callback_type
    def collect(handle, _context):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid:
            window_class = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(handle, window_class, len(window_class))
            if window_class.value != "Chrome_WidgetWin_1":
                return True
            title = ctypes.create_unicode_buffer(512)
            if user32.GetWindowTextW(handle, title, len(title)):
                matches.append((handle, title.value))
        return True

    user32.EnumWindows(collect, 0)
    return matches


def _hide(handle):
    show = ctypes.WinDLL("user32").ShowWindow
    show.argtypes = (wintypes.HWND, ctypes.c_int)
    show(handle, 0)


def _close(handle):
    post = ctypes.WinDLL("user32").PostMessageW
    post.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    post(handle, 0x10, 0, 0)  # WM_CLOSE delivers a normal Chromium shutdown.


def _is_window(handle):
    check = ctypes.WinDLL("user32").IsWindow
    check.argtypes = (wintypes.HWND,)
    return bool(check(handle))


class NordVpnTab(QWidget):
    is_addon_tab = True
    is_nordvpn_tab = True
    tab_title = "NordVPN"

    def __init__(self, parent, root, profile):
        super().__init__(parent)
        self.container = None
        self.foreign = None
        self.browser_handle = None
        self.closing = False
        self.temporary = None
        if not parent.settings.get("iga_keep_site_data", True) or parent.settings.get("iga_clear_on_close"):
            self.temporary = TemporaryDirectory(prefix="iga-nordvpn-", ignore_cleanup_errors=True)
            profile = Path(self.temporary.name)
        nordvpn_host.seed_profile(profile)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel("Starting the NordVPN browser…", self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.layout_.addWidget(self.status)

        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(root))
        self.process.setProgram(str(root / "Release" / "cefclient.exe"))
        self.process.setArguments([
            "--use-views", "--no-first-run", "--no-default-browser-check", "--disable-breakpad",
            "--disable-session-crashed-bubble", "--disable-background-mode",
            f"--root-cache-path={profile}", f"--cache-path={profile}",
            f"--load-extension={root / 'helper'},{root / 'nordvpn'}",
            f"--url=chrome-extension://{nordvpn_host.HELPER_ID}/setup.html",
        ])
        self.process.setStandardOutputFile(QProcess.nullDevice())
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.errorOccurred.connect(self._failed)
        self.process.finished.connect(self._finished)
        self.timer = QTimer(self, interval=75)
        self.timer.timeout.connect(self._find_browser)
        self.deadline = time.monotonic() + 30
        self.process.start()
        self.timer.start()

    def _message(self, message):
        self.status.setText(message)
        self.status.show()

    def _failed(self, _error):
        if not self.closing:
            self.timer.stop()
            self._message("The NordVPN browser could not start. Close this tab and try again.")

    def _finished(self, _exit_code, _status):
        self.timer.stop()
        if self.container is not None:
            self.container.hide()
        if not self.closing:
            self._message("The NordVPN browser closed. Reopen this tab to try again.")

    def _find_browser(self):
        pid = self.process.processId()
        if pid:
            for handle, title in _process_windows(pid):
                if title.startswith(nordvpn_host.SETUP_TITLE):
                    _hide(handle)
                elif self.container is None and title.startswith(nordvpn_host.TAB_TITLE):
                    foreign = QWindow.fromWinId(handle)
                    if foreign is None:
                        continue
                    self.browser_handle = handle
                    self.foreign = foreign
                    self.container = QWidget.createWindowContainer(foreign, self)
                    self.layout_.addWidget(self.container, 1)
                    self.status.hide()
            if self.container is not None:
                self.timer.stop()
                return
        if time.monotonic() >= self.deadline:
            self.timer.stop()
            self._message("The NordVPN browser did not open a usable window. Close this tab and try again.")

    def stop(self):
        self.closing = True
        self.timer.stop()
        if self.container is not None:
            self.container.hide()
        if self.foreign is not None:
            self.foreign.setParent(None)
            if _is_window(self.browser_handle):
                _hide(self.browser_handle)
        pid = self.process.processId()
        if pid:
            windows = _process_windows(pid)
            setup = {handle for handle, title in windows if title.startswith(nordvpn_host.SETUP_TITLE)}
            browser = ({self.browser_handle, *(handle for handle, _title in windows)} - {None}) - setup
            for handle in browser:
                _close(handle)
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline and any(_is_window(handle) for handle in browser):
                self.process.waitForFinished(50)
            for handle in setup:
                _close(handle)
            if not self.process.waitForFinished(3000):
                self.process.kill()
                self.process.waitForFinished(1000)
        if self.temporary is not None:
            self.temporary.cleanup()


def add_action(window, menu, folder, tabs, show_tab, add_tab):
    action = menu.addAction("New NordVPN tab")
    events = SimpleQueue()
    timer = QTimer(window, interval=100)

    def finish():
        while True:
            try:
                kind, value = events.get_nowait()
            except Empty:
                return
            if kind == "progress":
                window.set_transfer_progress("nordvpn", *value)
                continue
            timer.stop()
            action.setEnabled(True)
            window.set_transfer_progress("nordvpn")
            if kind == "error":
                QMessageBox.warning(window, "Could not open NordVPN", value)
            else:
                try:
                    add_tab(NordVpnTab(window, value, folder / "nordvpn-profile"))
                except OSError as error:
                    QMessageBox.warning(window, "Could not open NordVPN", str(error))

    def start():
        for index, pane in enumerate(tabs):
            if getattr(pane, "is_nordvpn_tab", False):
                show_tab(index)
                return
        cached = nordvpn_host.cache_path(folder)
        if not nordvpn_host.installed(cached) and QMessageBox.question(
            window, "Download NordVPN support?",
            "Download the optional browser runtime (about 180 MB) and the official NordVPN add-on. "
            "NordVPN covers only pages opened in its separate browser profile.",
        ) != QMessageBox.StandardButton.Yes:
            return

        def prepare():
            try:
                root = nordvpn_host.prepare(folder, lambda done, size: events.put(("progress", (done, size))))
            except (OSError, ValueError) as error:
                events.put(("error", str(error)))
            else:
                events.put(("ready", root))

        action.setEnabled(False)
        timer.start()
        Thread(target=prepare, daemon=True).start()

    timer.timeout.connect(finish)
    action.triggered.connect(start)
