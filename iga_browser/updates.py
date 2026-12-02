"""Check official IGA releases without blocking the desktop UI."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

RELEASES = "https://github.com/AceMedia/iga-browser/releases"
FEED = "https://api.github.com/repos/AceMedia/iga-browser/releases?per_page=10"
WINDOWS_FEED = "https://iga.acemedia.ninja/updates.json"
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-preview\.(\d+))?")
CURRENT = "v0.1.0-preview.7"
WINDOWS_SETUP = "IGA-Setup-windows-x64.exe"
MAX_SETUP_BYTES = 500 * 1024 * 1024


def version(tag):
    match = TAG.fullmatch(tag) if isinstance(tag, str) else None
    if match is None:
        return None
    major, minor, patch, preview = match.groups()
    return int(major), int(minor), int(patch), preview is None, int(preview or 0)


def latest(entries, current=CURRENT, windows=False):
    baseline = version(current)
    releases = []
    for entry in entries:
        tag = entry.get("tag_name", "")
        key = version(tag)
        if not entry.get("draft") and key is not None and key > baseline:
            setup = windows_asset(entry) if windows else None
            if not windows or setup:
                releases.append((key, tag, setup))
    return max(releases, key=lambda release: release[0])[1:] if releases else None


def windows_asset(entry):
    tag = entry["tag_name"]
    url = f"{RELEASES}/download/{tag}/{WINDOWS_SETUP}"
    for asset in entry.get("assets", ()):
        if asset.get("name") != WINDOWS_SETUP or asset.get("browser_download_url") != url:
            continue
        digest = asset.get("digest") or ""
        size = asset.get("size")
        if re.fullmatch(r"sha256:[a-f0-9]{64}", digest) and type(size) is int and 2 <= size <= MAX_SETUP_BYTES:
            return url, digest.removeprefix("sha256:"), size
    return None


def download_setup(asset):
    url, digest, size = asset
    directory = Path(tempfile.mkdtemp(prefix="iga-update-"))
    installer = directory / WINDOWS_SETUP
    hasher = hashlib.sha256()
    total = 0
    try:
        with urlopen(url, timeout=30) as response, installer.open("xb") as output:
            for block in iter(lambda: response.read(256 * 1024), b""):
                total += len(block)
                if total > size:
                    raise ValueError("The installer exceeded the release size.")
                hasher.update(block)
                output.write(block)
        if total != size or hasher.hexdigest() != digest:
            raise ValueError("The installer did not match the release digest.")
        with installer.open("rb") as output:
            if output.read(2) != b"MZ":
                raise ValueError("The installer is not a Windows executable.")
        return installer
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def read_feed(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Ace-IGA-update-check"})
    with urlopen(request, timeout=10) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("The release list exceeded the response limit.")
    entries = json.loads(data)
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("The update feed must be a list of releases.")
    return entries


def check(current=CURRENT, windows=False):
    if windows:
        try:
            return latest(read_feed(WINDOWS_FEED), current, windows=True)
        except (OSError, ValueError):
            pass
    return latest(read_feed(FEED), current, windows)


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
    downloading = False
    native_setup = sys.platform == "win32" and (Path(sys.executable).parent.parent / "IGA.exe").is_file()

    def submit(callback, *args):
        nonlocal executor, pending
        executor = ThreadPoolExecutor(max_workers=1)
        pending = executor.submit(callback, *args)
        poll.start()

    def start(manual_check=False):
        nonlocal requested
        if downloading:
            if manual_check:
                window.say("IGA is downloading the update.")
            return
        requested = requested or manual_check
        if pending is not None:
            return
        submit(check, CURRENT, native_setup)

    def diagnostics(message):
        if not debug.isChecked():
            return
        try:
            when = datetime.now(timezone.utc).isoformat(timespec="seconds")
            (folder / "update-diagnostics.txt").write_text(f"{when} {CURRENT}: {message}\n", encoding="utf-8")
        except OSError:
            window.say("IGA could not save local update diagnostics.")

    def complete():
        nonlocal executor, pending, requested, announced, downloading
        if not pending.done():
            return
        poll.stop()
        completed, pending = pending, None
        executor.shutdown(wait=False)
        executor = None
        if downloading:
            downloading = False
            try:
                installer = completed.result()
            except Exception as error:
                diagnostics(type(error).__name__)
                QMessageBox.warning(window, "IGA update", "The installer could not be downloaded or verified.")
                return
            result = QMessageBox.question(
                window, "IGA update ready",
                "The installer matches the official release digest. Run it now and close IGA? "
                "Windows may display a publisher warning for an unsigned preview.",
            )
            if result != QMessageBox.StandardButton.Yes:
                shutil.rmtree(installer.parent, ignore_errors=True)
                return
            try:
                subprocess.Popen([str(installer)], cwd=installer.parent)
            except OSError:
                shutil.rmtree(installer.parent, ignore_errors=True)
                QMessageBox.warning(window, "IGA update", "Could not open the verified installer.")
            else:
                window.close()
            return
        show_result, requested = requested, False
        try:
            release = completed.result()
        except Exception as error:
            diagnostics(type(error).__name__)
            if show_result:
                window.say("Could not check for IGA updates. Try again later.")
            return
        diagnostics(f"Latest offered release {release[0]}" if release else "No newer release")
        if not release:
            if show_result:
                window.say("No newer IGA release is available.")
            return
        tag, setup = release
        if tag == announced and not show_result:
            return
        announced = tag
        action = "Download its Windows installer?" if setup else "Open its release and downloads?"
        result = QMessageBox.question(window, "IGA update available", f"IGA {tag} is available. {action}")
        if result == QMessageBox.StandardButton.Yes:
            if setup:
                downloading = True
                window.say("Downloading IGA in the background.")
                submit(download_setup, setup)
            else:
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
