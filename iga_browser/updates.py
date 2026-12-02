"""Check the official IGA release feed without blocking the desktop UI."""
import json
import re
from urllib.request import Request, urlopen

RELEASES = "https://github.com/AceMedia/iga-browser/releases"
FEED = "https://api.github.com/repos/AceMedia/iga-browser/releases?per_page=10"
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-preview\.(\d+))?")
CURRENT = "v0.1.0-preview.3"


def version(tag):
    match = TAG.fullmatch(tag)
    if match is None:
        return None
    major, minor, patch, preview = match.groups()
    return int(major), int(minor), int(patch), preview is None, int(preview or 0)


def latest(entries, current=CURRENT):
    baseline = version(current)
    releases = []
    for entry in entries:
        tag = entry.get("tag_name", "")
        key = version(tag)
        if not entry.get("draft") and key is not None and key > baseline:
            releases.append((key, tag))
    return max(releases)[1] if releases else None


def check():
    request = Request(FEED, headers={"Accept": "application/vnd.github+json", "User-Agent": "Ace-IGA-update-check"})
    with urlopen(request, timeout=10) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("The release list exceeded the response limit.")
    return latest(json.loads(data))


def add_menu(window, menu, preferences, folder, enabled=True):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from PyQt6.QtCore import QTimer, QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtWidgets import QMessageBox

    help_menu = menu.addMenu("Help")
    manual = help_menu.addAction("Check for updates")
    automatic = help_menu.addAction("Check for updates automatically")
    automatic.setCheckable(True)
    automatic.setChecked(preferences.value("automatic_updates", True, type=bool))
    debug = help_menu.addAction("Local update diagnostics")
    debug.setCheckable(True)
    debug.setChecked(preferences.value("update_diagnostics", False, type=bool))

    for action, key in ((automatic, "automatic_updates"), (debug, "update_diagnostics")):
        action.toggled.connect(lambda value, key=key: preferences.setValue(key, value))

    timer = QTimer(window)
    timer.setInterval(60 * 60 * 1000)
    poll = QTimer(window)
    poll.setInterval(250)
    executor = None
    pending = None
    requested = False
    announced = None

    def start(manual_check=False):
        nonlocal executor, pending, requested
        requested = requested or manual_check
        if pending is not None:
            return
        executor = ThreadPoolExecutor(max_workers=1)
        pending = executor.submit(check)
        poll.start()

    def diagnostics(message):
        if not debug.isChecked():
            return
        try:
            when = datetime.now(timezone.utc).isoformat(timespec="seconds")
            (folder / "update-diagnostics.txt").write_text(f"{when} {CURRENT}: {message}\n", encoding="utf-8")
        except OSError:
            window.say("IGA could not save local update diagnostics.")

    def complete():
        nonlocal executor, pending, requested, announced
        if not pending.done():
            return
        poll.stop()
        completed, pending = pending, None
        executor.shutdown(wait=False)
        executor = None
        show_result, requested = requested, False
        try:
            tag = completed.result()
        except Exception as error:
            diagnostics(type(error).__name__)
            if show_result:
                window.say("Could not check for IGA updates. Try again later.")
            return
        diagnostics(f"Latest offered release {tag}" if tag else "No newer release")
        if not tag:
            if show_result:
                window.say("No newer IGA release is available.")
            return
        if tag == announced and not show_result:
            return
        announced = tag
        result = QMessageBox.question(window, "IGA update available",
                                      f"IGA {tag} is available. Open its release and downloads?")
        if result == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl(f"{RELEASES}/tag/{tag}"))

    def check_if_enabled():
        if automatic.isChecked():
            start()

    manual.triggered.connect(lambda: start(True))
    timer.timeout.connect(check_if_enabled)
    poll.timeout.connect(complete)
    if enabled:
        QTimer.singleShot(15000, check_if_enabled)
        timer.start()
    return help_menu
