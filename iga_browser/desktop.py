"""Desktop launcher for Windows, macOS and Linux."""
import sys
from pathlib import Path
from types import SimpleNamespace

from . import browser, pixelicon


def main(argv=None, folder=None, on_ready=None):
    from PyQt6.QtCore import QLockFile, QSettings, QStandardPaths, Qt
    from PyQt6.QtGui import QAction, QFont
    from PyQt6.QtWidgets import QApplication, QMainWindow, QTabBar

    args = list(sys.argv[1:] if argv is None else argv)
    address = browser.external_address(args[0]) if len(args) == 1 else None
    if args and address is None:
        print("Usage: iga-browser [http-or-https-address]", file=sys.stderr)
        return 2

    browser.prepare_app()
    app = QApplication([sys.argv[0]])
    app.setOrganizationName("AceMedia")
    app.setApplicationName("IGA Browser")
    app.setDesktopFileName("ninja.acemedia.iga")
    if folder is None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(folder / "browser.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        print("IGA is already using this profile.", file=sys.stderr)
        return 1

    preferences = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)

    def load_settings():
        return {key: preferences.value(key, default, type=type(default))
                for key, default in browser.DEFAULTS.items()}

    class NativeTabBar(QTabBar):
        def inset(self):
            return 0

    class Window(QMainWindow):
        def closeEvent(self, event):
            view.stop()
            super().closeEvent(event)

    window = Window()
    window.setWindowTitle("IGA Browser")
    window.settings = load_settings()
    palette = {"bg": "#101521", "panel": "#1c2640", "text": "#ffffff", "muted": "#adb8cf",
               "border": "#33446a", "accent": "#ff477e"}
    app.setStyleSheet("""
        QMainWindow, QMenuBar, QMenu, QStatusBar { background: #101521; color: #fff; }
        QWidget#igatabs, QFrame#igapanel, QTabBar::tab { background: #1c2640; color: #fff; }
        QTabBar::tab:selected, QPushButton:hover { background: #33446a; }
        QPushButton { background: #1c2640; color: #fff; border: 1px solid #33446a; }
        QPushButton:focus, QLineEdit:focus { border: 1px solid #ff477e; }
        QLineEdit, QListWidget { background: #101521; color: #fff; }
    """)
    def pixel_font(size):
        font = QFont()
        font.setPixelSize(size)
        return font

    host = SimpleNamespace(
        folder=str(folder),
        tokens=lambda: palette,
        load_settings=load_settings,
        bitmap_icon=pixelicon.bitmap_icon,
        pixel_font=pixel_font,
        tab_bar=NativeTabBar,
        engine_missing_text=lambda error: f"IGA could not load Qt WebEngine ({error}).",
        lock_profile=lambda _app: None,  # QLockFile spans the entire desktop session.
    )
    view = browser.build(window, host, initial_url=address)
    window.setCentralWidget(view)
    window.say = lambda text: window.statusBar().showMessage(text, 4500)
    settings = window.menuBar().addMenu("Settings")

    def save(key, checked):
        preferences.setValue(key, checked)
        preferences.sync()
        window.say("Restart IGA to apply this setting.")

    for key, label in (("iga_keep_site_data", "Keep site logins and data"),
                       ("iga_clear_on_close", "Clear the session on exit"),
                       ("iga_history", "Remember visited pages"),
                       ("iga_load_images", "Load page images")):
        action = QAction(label, settings)
        action.setCheckable(True)
        action.setChecked(window.settings[key])
        action.toggled.connect(lambda checked, key=key: save(key, checked))
        settings.addAction(action)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    window.resize(1060, 690)
    window.show()
    if on_ready:
        on_ready(app, window)
    return app.exec()
