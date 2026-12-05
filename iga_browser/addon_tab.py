"""An opt-in WebView2 tab for Windows browser add-ons."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from threading import Thread

from PyQt6.QtCore import QEventLoop, QProcess, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QWindow
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
                             QMessageBox, QPushButton, QVBoxLayout, QWidget)

from . import addon_host, dialogs, updates
from .browser import is_onion_address, search_template, to_url


def _choose_package(window):
    folder = QFileDialog.getExistingDirectory(window, "Choose an unpacked add-on folder")
    if not folder:
        return None
    if not (Path(folder) / "manifest.json").is_file():
        dialogs.warning(window, "Add-on folder", "Choose the folder that contains the add-on’s manifest.json.")
        return None
    if dialogs.question(
        window, "Install this add-on?",
        "The add-on can read or change the pages it has permission to access in the add-on tab.",
        accept="Install add-on", decline="Cancel",
    ) == QMessageBox.StandardButton.Yes:
        return folder
    return None


def add_action(window, menu, folder, tabs, show_tab, add_tab):
    events = SimpleQueue()
    poll = QTimer(window, interval=100)
    action = menu.addAction("New add-on tab")
    install = menu.addAction("Install unpacked add-on…")
    requested_package = None

    def finish():
        nonlocal requested_package
        while True:
            try:
                kind, value = events.get_nowait()
            except Empty:
                return
            if kind == "progress":
                window.set_transfer_progress("addon", *value)
                continue
            poll.stop()
            action.setEnabled(True)
            install.setEnabled(True)
            package, requested_package = requested_package, None
            window.set_transfer_progress("addon")
            if kind == "error":
                dialogs.warning(window, "Could not open add-on tab", value)
                return
            pane = AddonTab(window, value, folder / "addon-browser")
            def update_title(title):
                pane.tab_title = title
                window.refresh_caption_tabs()
            pane.title_changed.connect(update_title)
            add_tab(pane)
            if package is not None:
                pane.send("install", package)

    def start(package=None):
        nonlocal requested_package
        for number, pane in enumerate(tabs):
            if isinstance(pane, AddonTab):
                show_tab(number)
                if package is not None:
                    pane.send("install", package)
                return
        cached = folder / "addon-host" / updates.CURRENT / addon_host.NAME
        if not cached.is_file() and dialogs.question(
            window, "Download add-on support?",
            "IGA will download its optional Windows add-on renderer. Add-on tabs use their own browser profile."
        ) != QMessageBox.StandardButton.Yes:
            return
        requested_package = package
        def prepare():
            try:
                executable = addon_host.prepare(folder, lambda done, size: events.put(("progress", (done, size))))
                events.put(("ready", executable))
            except (OSError, ValueError) as error:
                events.put(("error", str(error)))
        action.setEnabled(False)
        install.setEnabled(False)
        poll.start()
        Thread(target=prepare, daemon=True).start()

    poll.timeout.connect(finish)
    action.triggered.connect(lambda: start())

    def install_package():
        package = _choose_package(window)
        if package is not None:
            start(package)

    install.triggered.connect(install_package)


class AddonTab(QWidget):
    is_addon_tab = True
    tab_title = "Add-ons"
    title_changed = pyqtSignal(str)
    state_changed = pyqtSignal(dict)

    def __init__(self, parent, executable, profile):
        super().__init__(parent)
        self.window = parent
        self.temporary = (None if parent.settings.get("iga_keep_site_data", True)
                          else TemporaryDirectory(prefix="iga-addon-private-", ignore_cleanup_errors=True))
        self.messages = bytearray()
        self.host = QProcess(self)
        self.host.setProgram(str(executable))
        self.host.setArguments([self.temporary.name if self.temporary else str(profile)])
        self.host.readyReadStandardOutput.connect(self._read)
        self.host.errorOccurred.connect(lambda _error: self._show_error("The add-on browser could not start."))
        self.closing = False
        self.host.finished.connect(self._finished)

        self.panel_layout = QVBoxLayout(self)
        self.panel_layout.setContentsMargins(0, 0, 0, 0)
        self.panel_layout.setSpacing(0)
        bar = QWidget(self)
        navigation = QHBoxLayout(bar)
        navigation.setContentsMargins(0, 0, 0, 0)
        navigation.setSpacing(0)
        self.back = QPushButton("‹", bar)
        self.forward = QPushButton("›", bar)
        self.reload = QPushButton("Reload", bar)
        self.address = QLineEdit(bar)
        self.address.setPlaceholderText("Enter an address in this add-on tab")
        self.install = QPushButton("Add-ons", bar)
        self.menu = QMenu(self.install)
        self.install.setMenu(self.menu)
        self._populate_menu(())
        for widget in (self.back, self.forward, self.reload, self.address, self.install):
            navigation.addWidget(widget)
        navigation.setStretchFactor(self.address, 1)
        self.panel_layout.addWidget(bar)
        self.status = QLabel("Starting the add-on browser…", self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.panel_layout.addWidget(self.status)
        self.back.clicked.connect(lambda: self.send("back"))
        self.forward.clicked.connect(lambda: self.send("forward"))
        self.reload.clicked.connect(lambda: self.send("reload"))
        self.address.returnPressed.connect(self.navigate)
        self.host.start()

    def send(self, kind, value=None, **fields):
        data = json.dumps({"kind": kind, "value": value, **fields}).encode("utf-8")
        self.host.write(data + b"\n")

    def navigate(self, address=None):
        prefs = self.window.settings
        try:
            target = to_url(address or self.address.text(),
                            search_template(prefs.get("iga_search", "google"), prefs.get("iga_search_custom", "")))
        except ValueError:
            self._show_error("That address could not be opened.")
            return
        if target:
            kind, value = target
            if kind == "refuse":
                self._show_error(value)
            elif is_onion_address(value):
                self.window.open_onion(value)
            else:
                self.send("navigate", value)

    def _show_error(self, message):
        self.status.setText(message)
        self.status.show()

    def _finished(self, _code, _status):
        if not self.closing:
            self._show_error("The add-on browser closed. Reopen the tab to retry.")

    def _choose_addon(self):
        package = _choose_package(self)
        if package is not None:
            self.send("install", package)

    def _populate_menu(self, entries):
        self.menu.clear()
        self.menu.addAction("Load unpacked add-on…", self._choose_addon)
        for entry in entries:
            submenu = self.menu.addMenu(entry["Name"])
            if entry["IsEnabled"]:
                submenu.addAction("Open", lambda _checked=False, addon=entry["Id"]: self.send("popup", addon))
            submenu.addAction("Disable" if entry["IsEnabled"] else "Enable",
                              lambda _checked=False, addon=entry["Id"]: self.send("toggle", addon))
            submenu.addAction("Remove", lambda _checked=False, addon=entry["Id"]: self.send("remove", addon))

    def _read(self):
        self.messages.extend(bytes(self.host.readAllStandardOutput()))
        while b"\n" in self.messages:
            line, _, self.messages = self.messages.partition(b"\n")
            try:
                message = json.loads(line)
            except ValueError:
                self._show_error("The add-on browser returned an invalid response.")
                self.stop()
                return
            match message["kind"]:
                case "script_dialog":
                    QTimer.singleShot(0, lambda message=message: self._script_dialog(message))
                    continue
                case "ready":
                    self._attach(message["handle"])
                case "page":
                    if not self.address.hasFocus() and str(message["url"]).startswith(("http://", "https://")):
                        self.address.setText(message["url"])
                    self.back.setEnabled(message["back"])
                    self.forward.setEnabled(message["forward"])
                    self.title_changed.emit(message["title"] or "Add-ons")
                case "new_tab" | "onion":
                    self.navigate(message["url"])
                case "extensions":
                    self._populate_menu(message["entries"])
                    names = [entry["Name"] for entry in message["entries"] if entry["IsEnabled"]]
                    self.status.setText(", ".join(names))
                    self.status.setVisible(bool(names))
                case "error":
                    self._show_error(message["message"])
            self.state_changed.emit(message)

    def _script_dialog(self, request):
        if self.closing:
            return
        accepted, value = False, ""
        if self.isVisible() and QApplication.activeModalWidget() is None:
            accepted, value = dialogs.website_request(self, request["type"], QUrl(request["url"]),
                                                       request["message"], request["text"])
        if not self.closing:
            self.send("script_reply", value, dialog=request["dialog"], accepted=accepted)

    def _attach(self, handle):
        owner = wintypes.DWORD()
        get_owner = ctypes.windll.user32.GetWindowThreadProcessId
        get_owner.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        get_owner.restype = wintypes.DWORD
        get_owner(handle, ctypes.byref(owner))
        if owner.value != self.host.processId():
            self.status.setText("The add-on renderer did not provide a browser window.")
            return
        self.foreign = QWindow.fromWinId(handle)
        if self.foreign is not None:
            self.panel_layout.addWidget(QWidget.createWindowContainer(self.foreign, self), 1)
            self.status.hide()
            self.send("extensions")

    def stop(self):
        self.closing = True
        if self.host.state() != QProcess.ProcessState.NotRunning:
            stopped = QEventLoop(self)
            self.host.finished.connect(stopped.quit)
            self.send("close")
            self.host.closeWriteChannel()
            QTimer.singleShot(1500, stopped.quit)
            stopped.exec()
            self.host.finished.disconnect(stopped.quit)
            if self.host.state() != QProcess.ProcessState.NotRunning:
                self.host.kill()
                self.host.waitForFinished(300)
        if self.temporary:
            self.temporary.cleanup()
