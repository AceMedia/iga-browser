"""Bounded diagnostic events with an explicit allowlist and user-controlled export."""
from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import re
import tempfile
from urllib.parse import urlsplit

from . import dialogs

MAX_EVENTS = 250
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
ENGINE_VERSION = re.compile(r"[0-9.]{1,24}")
PROVIDERS = ("youtube", "youtube_music", "spotify", "other")
ROUTING_SAMPLES = ("not_run", "timeout", "received", "load_failed", "invalid_response")
SCHEMA = {
    "runtime": {"iga": re.compile(r"v[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}(?:-preview\.[0-9]{1,8})?"), "qt": ENGINE_VERSION,
                "chromium": ENGINE_VERSION, "os": ("Windows", "Linux", "Darwin", "other"),
                "display": ("windows", "cocoa", "wayland", "xcb", "offscreen", "other"),
                "arch": ("x64", "arm64", "other")},
    "update": {"state": ("check", "available", "current", "check_failed", "download_failed",
                         "staged", "restart_blocked", "setup_started", "setup_ok", "setup_failed")},
    "renderer": {"status": range(0, 8), "exit_code": range(-2147483648, 4294967296)},
    "page": {"provider": PROVIDERS, "state": ("loaded", "failed"), "domain": range(0, 16), "code": range(-100000, 100001)},
    "media": {"provider": PROVIDERS, "state": ("playing", "paused", "buffering", "ended", "error", "missing"),
              "error": range(0, 5), "ready": range(0, 5), "network": range(0, 4),
              "position": range(0, 86401), "duration": range(0, 86401),
              "frames": range(0, 100000001), "dropped": range(0, 100000001)},
    "media_seek": {"provider": PROVIDERS, "position": range(0, 86401),
                   "seeking": bool, "buffered": bool, "source": ("blob", "direct")},
    "tor": {"state": ("opening", "ready", "failed", "disconnected", "closed", "install_started", "installed", "install_failed")},
    "extension_route": {"proxy": ("disabled", "inactive", "unknown", "extension_page_failed", "timeout", "active"),
                        "regular": ROUTING_SAMPLES, "reference": ROUTING_SAMPLES,
                        "comparison": ("same", "different", "unavailable")},
}


def valid_fields(name, fields):
    schema = SCHEMA.get(name)
    if schema is None or fields.keys() != schema.keys():
        return False
    for key, value in fields.items():
        rule = schema[key]
        if rule is bool:
            valid = type(value) is bool
        elif isinstance(rule, re.Pattern):
            valid = isinstance(value, str) and rule.fullmatch(value) is not None
        elif isinstance(rule, range):
            valid = type(value) is int and value in rule
        else:
            valid = isinstance(value, str) and value in rule
        if not valid:
            return False
    return True


def provider(url):
    """Recognise only fixed service names. Other HTTP origins are anonymous."""
    try:
        target = urlsplit(url)
    except ValueError:
        return None
    host = target.hostname or ""
    if target.scheme not in ("http", "https") or not host or host.rstrip(".").endswith(".onion"):
        return None
    if host == "music.youtube.com":
        return "youtube_music"
    if host in ("youtu.be", "youtube.com") or host.endswith(".youtube.com"):
        return "youtube"
    if host in ("spotify.com", "spotify.link") or host.endswith(".spotify.com"):
        return "spotify"
    return "other"


def runtime_fields(app, current):
    from PyQt6.QtCore import qVersion
    from PyQt6 import QtWebEngineCore

    system = platform.system()
    machine = platform.machine().lower()
    display = app.platformName()
    if display.startswith("wayland"):
        display = "wayland"
    return {
        "iga": current,
        "qt": qVersion(),
        "chromium": getattr(QtWebEngineCore, "qWebEngineChromiumVersion", lambda: "0")(),
        "os": system if system in ("Windows", "Linux", "Darwin") else "other",
        "display": display if display in ("windows", "cocoa", "xcb", "wayland", "offscreen") else "other",
        "arch": {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine, "other"),
    }


class Recorder:
    def __init__(self, folder, enabled=False):
        self.path = Path(folder) / "browser-diagnostics.json"
        self.enabled = enabled
        self.generation = 0
        self.events = deque(maxlen=MAX_EVENTS)
        self.write_failed = False
        try:
            with self.path.open(encoding="utf-8") as stream:
                rows = json.loads(stream.read(128 * 1024))["events"]
            for row in rows[-MAX_EVENTS:]:
                if not isinstance(row, dict):
                    continue
                when, name = row.get("time"), row.get("event")
                fields = {key: value for key, value in row.items() if key not in ("time", "event")}
                if isinstance(when, str) and TIMESTAMP.fullmatch(when) and isinstance(name, str) and valid_fields(name, fields):
                    self.events.append(row)
        except (OSError, ValueError, TypeError, KeyError):
            pass

    def set_enabled(self, enabled):
        if self.enabled != enabled:
            self.generation += 1
            self.enabled = enabled

    def text(self):
        return json.dumps({"format": 1, "events": list(self.events)}, ensure_ascii=True, indent=2) + "\n"

    def record(self, name, **fields):
        if not self.enabled or not valid_fields(name, fields):
            return
        when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.events.append({"time": when, "event": name, **fields})
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, encoding="utf-8", mode="w",
                                             prefix=".iga-diagnostics-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(self.text())
            temp.replace(self.path)
            self.write_failed = False
        except OSError:
            self.write_failed = True
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass

    def clear(self):
        self.path.unlink(missing_ok=True)
        self.events.clear()
        self.generation += 1
        self.write_failed = False


def add_settings(window, menu, preferences, recorder, current):
    from PyQt6.QtGui import QTextCursor
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
                                 QLabel, QMessageBox, QPlainTextEdit, QVBoxLayout)

    def record_runtime():
        if recorder.enabled:
            recorder.record("runtime", **runtime_fields(QApplication.instance(), current))

    def show():
        dialog = QDialog(window)
        dialog.setObjectName("igaDiagnostics")
        dialog.setWindowTitle("Browser diagnostics")
        dialog.resize(620, 470)
        layout = QVBoxLayout(dialog)
        enabled = QCheckBox("Record local diagnostics", dialog)
        enabled.setChecked(recorder.enabled)
        welcome = QLabel("Records browser, playback, update, Tor connection and extension routing check outcomes on this device. "
                         "The log excludes page addresses, IP addresses, media titles and activity inside private or Tor pages.", dialog)
        welcome.setWordWrap(True)
        status = QLabel(dialog)
        preview = QPlainTextEdit(dialog)
        preview.setReadOnly(True)
        preview.setAccessibleName("Recorded diagnostic events")
        layout.addWidget(enabled)
        layout.addWidget(welcome)
        layout.addWidget(status)
        layout.addWidget(preview, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        refresh = buttons.addButton("Refresh log", QDialogButtonBox.ButtonRole.ActionRole)
        export = buttons.addButton("Save log…", QDialogButtonBox.ButtonRole.ActionRole)
        clear = buttons.addButton("Clear log", QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(buttons)

        def render():
            preview.setPlainText(recorder.text())
            preview.moveCursor(QTextCursor.MoveOperation.End)
            status.setText("IGA could not write the local log." if recorder.write_failed
                           else f"{len(recorder.events)} events saved · nothing is sent automatically.")
            export.setEnabled(bool(recorder.events))
            clear.setEnabled(bool(recorder.events))

        def toggle(value):
            recorder.set_enabled(value)
            preferences.setValue("local_diagnostics", value)
            preferences.sync()
            record_runtime()
            render()

        def save():
            path, _ = QFileDialog.getSaveFileName(dialog, "Save diagnostic log", "iga-diagnostics.json",
                                                   "JSON files (*.json)")
            if path:
                try:
                    Path(path).write_text(recorder.text(), encoding="utf-8")
                except OSError:
                    dialogs.warning(dialog, "Save diagnostic log", "IGA could not save the file.")

        def erase():
            if dialogs.question(dialog, "Clear diagnostic log?", "Delete the saved diagnostic events?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                try:
                    recorder.clear()
                except OSError:
                    dialogs.warning(dialog, "Clear diagnostic log", "IGA could not clear the saved log.")
                render()

        enabled.toggled.connect(toggle)
        refresh.clicked.connect(render)
        export.clicked.connect(save)
        clear.clicked.connect(erase)
        buttons.rejected.connect(dialog.reject)
        render()
        dialog.exec()

    record_runtime()
    menu.addAction("Diagnostics…", show)
