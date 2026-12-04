"""A separate IGA window with a dedicated Tor daemon and no direct proxy route."""
import os
from pathlib import Path
import queue
from shutil import which
import socket
import subprocess
import threading
import time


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


def start_daemon(folder, cancelled, timeout=90):
    executable = which("tor")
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
               "--Log", "notice stdout"]
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               errors="replace", **kwargs)
    events = queue.Queue()

    def read_status():
        for line in process.stdout:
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


def bootstrap(window, folder):
    """Keep the Qt UI responsive and allow cancelling before WebEngine starts."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QDialog, QLabel, QProgressBar, QVBoxLayout

    result = queue.Queue()
    cancelled = threading.Event()
    dialog = QDialog(window)
    dialog.setWindowTitle("Connect to Tor")
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Connecting this IGA window to Tor…"))
    progress = QProgressBar()
    progress.setRange(0, 0)
    layout.addWidget(progress)

    def connect():
        try:
            result.put(start_daemon(folder, cancelled))
        except OSError as error:
            result.put(error)

    def poll():
        if not result.empty():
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
        return None
    completed = result.get()
    if isinstance(completed, Exception):
        raise completed
    return completed


def add_menu(window, menu, preferences):
    from PyQt6.QtWidgets import QMessageBox

    privacy = getattr(window, "privacy_menu", None) or menu.addMenu("Privacy")
    private = privacy.addAction("Open private window", lambda: window.toggle_private())
    private.setEnabled(not window.private_mode)
    enabled = privacy.addAction("Enable Tor windows")
    enabled.setCheckable(True)
    enabled.setChecked(preferences.value("tor_windows", False, type=bool))
    enabled.setEnabled(not window.private_mode)
    open_window = privacy.addAction("Open Tor window", window.open_tor_window)
    open_window.setEnabled(enabled.isChecked() and not window.private_mode)

    def toggle(checked):
        if checked and QMessageBox.question(
            window, "Enable Tor windows?",
            "IGA can route an isolated window through the Tor daemon. "
            "IGA does not provide Tor Browser’s fingerprinting protections.",
        ) != QMessageBox.StandardButton.Yes:
            enabled.setChecked(False)
            return
        preferences.setValue("tor_windows", checked)
        preferences.sync()
        open_window.setEnabled(checked)

    enabled.triggered.connect(toggle)
