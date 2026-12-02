"""Launch an installed Tor Browser in a separate process."""
import os
from pathlib import Path
from shutil import which
from subprocess import Popen
import sys

DOWNLOADS = "https://www.torproject.org/download/"


def command():
    if sys.platform == "darwin":
        for directory in (Path("/Applications"), Path.home() / "Applications"):
            app = directory / "Tor Browser.app"
            if app.is_dir():
                return ["/usr/bin/open", "-a", str(app)]
    elif sys.platform == "win32":
        desktop = Path.home() / "Desktop"
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        for directory in (desktop, local, local / "Programs"):
            browser = directory / "Tor Browser" / "Browser"
            launcher = browser / "firefox.exe"
            if launcher.is_file() and (browser / "TorBrowser").is_dir():
                return [str(launcher)]
    else:
        launcher = which("torbrowser-launcher") or which("start-tor-browser")
        if launcher:
            return [launcher]
    return None


def open_browser():
    args = command()
    if args is None:
        return False
    Popen(args)
    return True


def add_menu(window, menu):
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtWidgets import QMessageBox

    privacy = menu.addMenu("Privacy")
    action = privacy.addAction("Open Tor Browser")

    def launch():
        try:
            if open_browser():
                return
        except OSError:
            QMessageBox.warning(window, "Tor Browser", "Could not start the installed Tor Browser.")
            return
        answer = QMessageBox.question(window, "Tor Browser",
                                      "IGA could not find Tor Browser. Open the official download page?")
        if answer == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl(DOWNLOADS))

    action.triggered.connect(launch)
