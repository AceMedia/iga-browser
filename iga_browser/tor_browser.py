"""A separate IGA window with a dedicated Tor daemon and no direct proxy route."""
import os
import json
from pathlib import Path
import queue
import re
from shutil import which
import socket
import subprocess
import sys
import tempfile
import threading
import time

from . import dialogs, tor_install


def proxy_flags(port):
    return [
        f"--proxy-server=socks5://127.0.0.1:{port}",
        "--proxy-bypass-list=<-loopback>",
        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--disable-quic",
    ]


def tor_environment(port):
    """Start from known flags. An inherited proxy or resolver override could bypass isolation."""
    return " ".join(f'"{flag}"' if " " in flag else flag for flag in proxy_flags(port))


def daemon_environment(managed_executable=None):
    if not sys.platform.startswith("linux"):
        return None
    environment = os.environ.copy()
    if managed_executable is not None:
        # The Tor Project Linux bundle places its shared libraries beside the daemon.
        environment["LD_LIBRARY_PATH"] = str(Path(managed_executable).resolve().parent)
    elif getattr(sys, "frozen", False):
        # PyInstaller prepends its own library directory, which is for IGA only.
        original = environment.get("LD_LIBRARY_PATH_ORIG")
        if original is None:
            environment.pop("LD_LIBRARY_PATH", None)
        else:
            environment["LD_LIBRARY_PATH"] = original
    return environment


def start_daemon(folder, cancelled, timeout=90, executable=None, progress=None):
    environment = daemon_environment(executable)
    executable = executable or which("tor")
    if not executable:
        raise OSError("IGA needs the Tor daemon installed and available on PATH.")
    data = Path(folder) / "tor-data"
    data.mkdir(mode=0o700)
    config = data / "torrc"
    config.touch(mode=0o600)
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    command = [executable, "-f", str(config), "--DataDirectory", str(data),
               "--SocksPort", f"127.0.0.1:{port}", "--SafeSocks", "1",
               "--Log", "notice stdout", "--__OwningControllerProcess", str(os.getpid())]
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               errors="replace", env=environment, **kwargs)
    events = queue.Queue()

    def read_status():
        for line in process.stdout:
            match = re.search(r'Bootstrapped (\d{1,3})%', line)
            if match and progress is not None:
                progress(min(100, int(match.group(1))))
            if "Bootstrapped 100%" in line:
                events.put(True)
        events.put(False)

    threading.Thread(target=read_status, daemon=True).start()
    try:
        deadline = time.monotonic() + timeout
        while not cancelled.is_set() and time.monotonic() < deadline:
            try:
                ready = events.get(timeout=0.2)
            except queue.Empty:
                continue
            if not ready or process.poll() is not None:
                raise OSError("Tor could not start its private SOCKS listener.")
            return process, port
        raise OSError("Tor connection was cancelled or timed out.")
    except BaseException:
        stop_daemon(process)
        raise


def stop_daemon(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def publish_status(folder, state, percent=0):
    """Publish only connection state, never a URL or browsing data."""
    folder = Path(folder)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder,
                                         prefix="tor-status-", delete=False) as output:
            name = output.name
            json.dump({"state": state, "percent": percent}, output)
        os.replace(name, folder / "tor-status.json")
    except OSError:
        if name:
            try:
                os.unlink(name)
            except OSError:
                pass


def connection_status(folder):
    try:
        data = json.loads((Path(folder) / "tor-status.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return "Tor is starting."
        if data.get("state") == "connecting" and type(data.get("percent")) is int:
            return f'Tor is connecting: {max(0, min(100, data["percent"]))}%.'
        if data.get("state") == "connected":
            return "Tor is connected."
        if data.get("state") == "disconnected":
            return "Tor is disconnected."
    except (OSError, ValueError, TypeError):
        pass
    return "Tor is starting."


def bootstrap(window, folder, executable=None, status_folder=None, worker_cancelled=None):
    """Keep the Qt UI responsive and allow cancelling before WebEngine starts."""
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import QDialog, QLabel, QProgressBar, QVBoxLayout

    result = queue.Queue()
    latest = [0]
    cancelled = threading.Event()
    dialog = QDialog(window)
    if worker_cancelled is not None:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.setWindowTitle("Connect to Tor")
    layout = QVBoxLayout(dialog)
    label = QLabel("Connecting this IGA window to Tor…")
    layout.addWidget(label)
    progress = QProgressBar()
    progress.setRange(0, 100)
    layout.addWidget(progress)

    def report(percent):
        latest[0] = percent
        if status_folder is not None:
            publish_status(status_folder, "connecting", percent)

    report(0)

    def connect():
        try:
            result.put(start_daemon(folder, cancelled, executable=executable, progress=report))
        except OSError as error:
            result.put(error)

    def poll():
        progress.setValue(latest[0])
        label.setText(f"Connecting this IGA window to Tor… {latest[0]}%")
        if worker_cancelled is not None and worker_cancelled.is_set():
            dialog.reject()
        elif not result.empty():
            dialog.accept()

    timer = QTimer(dialog)
    timer.timeout.connect(poll)
    timer.start(100)
    worker = threading.Thread(target=connect, daemon=True)
    worker.start()
    if not dialog.exec():
        cancelled.set()
        worker.join(timeout=5)
        if not result.empty() and isinstance(completed := result.get(), tuple):
            stop_daemon(completed[0])
        if status_folder is not None:
            publish_status(status_folder, "disconnected")
        return None
    completed = result.get()
    if isinstance(completed, Exception):
        if status_folder is not None:
            publish_status(status_folder, "disconnected")
        raise completed
    if status_folder is not None:
        publish_status(status_folder, "connected", 100)
    return completed


def add_settings(window, settings, preferences, folder):
    """Offer a managed Tor daemon without blocking the desktop during download."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QLabel,
                                 QMessageBox, QPushButton, QVBoxLayout)
    from .chrome import TOR_GLYPH
    from .pixelicon import bitmap_icon

    def show(address=None, *, open_tab=False):
        guided = bool(address or open_tab)
        running = [False]
        recorder = getattr(window, "diagnostics", None)

        def record(state):
            if recorder is not None:
                recorder.record("tor", state=state)

        class SettingsDialog(QDialog):
            def reject(self):
                if not running[0]:
                    super().reject()

            def closeEvent(self, event):
                if running[0]:
                    event.ignore()
                else:
                    super().closeEvent(event)

        dialog = SettingsDialog(window)
        dialog.setObjectName("igaTorSettings")
        dialog.setWindowTitle("Set up Tor" if guided else "Tor settings")
        dialog.setMinimumWidth(400)
        layout = QVBoxLayout(dialog)
        layout.setSpacing(8)
        if guided:
            guidance = QLabel("Open the requested onion address in a Tor tab." if address
                              else "Set up an isolated Tor tab in IGA.")
            guidance.setWordWrap(True)
            layout.addWidget(guidance)
        enabled = QCheckBox("Enable Tor browsing")
        enabled.setChecked(preferences.value("tor_windows", False, type=bool))
        layout.addWidget(enabled)
        enabled.setVisible(not guided)
        note = QLabel("IGA routes Tor browsing through a separate process. It does not provide "
                      "Tor Browser’s fingerprinting protections.")
        note.setWordWrap(True)
        layout.addWidget(note)
        status = QLabel()
        status.setWordWrap(True)
        layout.addWidget(status)
        connection = QLabel()
        connection.setWordWrap(True)
        layout.addWidget(connection)
        install = QPushButton("Install or update Tor…")
        layout.addWidget(install)
        install.setVisible(not guided)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        tab = buttons.addButton("Open Tor tab", QDialogButtonBox.ButtonRole.ActionRole)
        tab.setIcon(bitmap_icon(TOR_GLYPH, QColor("#a775df")))
        window_button = buttons.addButton("Open Tor window", QDialogButtonBox.ButtonRole.ActionRole)
        selected = [None]
        open_after_install = False

        def choose(action):
            selected[0] = action
            dialog.accept()

        window_button.clicked.connect(lambda: choose(window.open_tor_window))
        window_button.setVisible(not guided)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        root = Path(folder) / "tor-bundles"
        result = queue.Queue()
        progress = [0]

        def refresh():
            managed = tor_install.installed(root)
            path = which("tor")
            can_open = bool((managed or path) and enabled.isChecked() and not running[0])
            tab.setEnabled(can_open and hasattr(window, "open_tor_tab"))
            window_button.setEnabled(can_open)
            installable = True
            try:
                tor_install.platform_names()
            except ValueError as error:
                installable = False
                status.setText(str(error) if not (managed or path) else "Tor is available.")
            else:
                status.setText(f"Tor Project bundle {managed[0]} is installed." if managed else
                               "A Tor daemon is available on PATH." if path else
                               "IGA will download and verify the Tor Project bundle." if guided else
                               "Tor is not installed.")
            install.setEnabled(installable and not running[0])
            if guided:
                tab.setEnabled(hasattr(window, "open_tor_tab") and bool(managed or path or installable) and not running[0])
                tab.setText("Open Tor tab" if can_open else "Enable Tor and open tab" if (managed or path)
                            else "Install Tor and open tab")

        def toggle(checked):
            if checked and dialogs.question(
                dialog, "Enable Tor browsing?",
                "IGA does not provide Tor Browser’s fingerprinting protections. Enable isolated Tor browsing?",
            ) != QMessageBox.StandardButton.Yes:
                enabled.setChecked(False)
                return
            preferences.setValue("tor_windows", checked)
            preferences.sync()
            refresh()

        def work():
            try:
                result.put(tor_install.stage(root, lambda size: progress.__setitem__(0, size)))
            except Exception as error:
                result.put(error)

        def start(follow_through=False):
            nonlocal open_after_install
            if not follow_through and dialogs.question(dialog, "Install Tor?",
                    "Download and verify the Tor Project expert bundle for this device?") != QMessageBox.StandardButton.Yes:
                return
            open_after_install = follow_through
            running[0] = True
            record("install_started")
            install.setEnabled(False)
            buttons.setEnabled(False)
            enabled.setEnabled(False)
            threading.Thread(target=work, daemon=True).start()
            timer.start(150)

        def complete_guided():
            preferences.setValue("tor_windows", True)
            preferences.sync()
            choose(window.open_tor_tab)

        def open_guided():
            if tor_install.installed(root) or which("tor"):
                complete_guided()
            else:
                start(follow_through=True)

        tab.clicked.connect(open_guided if guided else lambda: choose(window.open_tor_tab))

        def poll():
            if result.empty():
                status.setText(f"Verifying and downloading Tor… {progress[0] // 1048576} MB received")
                return
            completed = result.get()
            timer.stop()
            running[0] = False
            install.setEnabled(True)
            buttons.setEnabled(True)
            enabled.setEnabled(True)
            if open_after_install and (not isinstance(completed, Exception) or isinstance(completed, FileExistsError)):
                if tor_install.installed(root) or which("tor"):
                    record("installed")
                    complete_guided()
                    return
                completed = OSError("The verified Tor bundle could not be found.")
            record("install_failed" if isinstance(completed, Exception) and not isinstance(completed, FileExistsError)
                   else "installed")
            if isinstance(completed, FileExistsError):
                refresh()
                dialogs.information(dialog, "Tor", "The current Tor Project bundle is already installed.")
            elif isinstance(completed, Exception):
                refresh()
                dialogs.warning(dialog, "Tor installation", f"Tor could not be installed: {completed}")
            else:
                refresh()
                dialogs.information(dialog, "Tor", "The verified Tor Project bundle is installed.")

        timer = QTimer(dialog)
        timer.timeout.connect(poll)
        enabled.toggled.connect(toggle)
        install.clicked.connect(lambda: start())
        status_timer = QTimer(dialog)
        def refresh_connection():
            states = window.tor_session_states()
            connection.setText("\n".join(states) if states else "No Tor session is open.")

        status_timer.timeout.connect(refresh_connection)
        status_timer.start(400)
        status_timer.timeout.emit()
        refresh()
        if dialog.exec() and selected[0] is not None:
            selected[0](address)

    window.show_tor_settings = show
    action = settings.addAction("Tor…", lambda: show())
    action.setEnabled(not window.private_mode)


def add_menu(window, menu, preferences):
    privacy = getattr(window, "privacy_menu", None) or menu.addMenu("Privacy")
    private = privacy.addAction("Open private window", lambda: window.toggle_private())
    private.setEnabled(not window.private_mode)
    settings = privacy.addAction("Tor settings…", lambda: window.show_tor_settings())
    settings.setEnabled(not window.private_mode)
    open_tab = (privacy.addAction("New Tor tab", lambda: window.open_tor_tab())
                if hasattr(window, "open_tor_tab") else None)
    open_window = privacy.addAction("Open Tor window", window.open_tor_window)

    def refresh():
        enabled = not window.private_mode and preferences.value("tor_windows", False, type=bool)
        if open_tab is not None:
            open_tab.setEnabled(not window.private_mode)
        open_window.setEnabled(enabled)

    privacy.aboutToShow.connect(refresh)
    refresh()
