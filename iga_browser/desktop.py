"""Desktop launcher for Windows, macOS and Linux."""
import sys
from pathlib import Path
from types import SimpleNamespace

from . import browser, chrome, pixelicon, tor_browser, tour, updates, wsl


def main(argv=None, folder=None, on_ready=None):
    from PyQt6.QtCore import QEvent, QLockFile, QSettings, QSize, QStandardPaths, Qt, QTimer
    from PyQt6.QtGui import QAction, QActionGroup, QFont, QFontDatabase, QIcon, QKeySequence, QShortcut
    from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox, QTabBar

    args = list(sys.argv[1:] if argv is None else argv)
    address = browser.external_address(args[0]) if len(args) == 1 else None
    if args and address is None:
        print("Usage: iga-browser [http-or-https-address]", file=sys.stderr)
        return 2

    browser.prepare_app()
    app = QApplication([sys.argv[0]])
    app.setOrganizationName("AceMedia")
    app.setApplicationName("IGA Browser")
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "art" / "iga-icon.png")))
    app.setDesktopFileName("ninja.acemedia.iga")
    fonts = Path(__file__).resolve().parent / "fonts"
    for name in ("BricolageGrotesque.ttf", "PressStart2P-Regular.ttf"):
        QFontDatabase.addApplicationFont(str(fonts / name))
    app.setFont(QFont("Bricolage Grotesque", 11))
    if folder is None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(folder / "browser.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        print("IGA is already using this profile.", file=sys.stderr)
        return 1

    if on_ready is None and updates.update_in_progress(folder):
        QMessageBox.information(None, "IGA update", "IGA is applying an update. Open it again when setup finishes.")
        return 0

    preferences = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)

    def load_settings():
        defaults = {**browser.DEFAULTS, "iga_keep_site_data": True}
        return {key: preferences.value(key, default, type=type(default))
                for key, default in defaults.items()}

    class NativeTabBar(QTabBar):
        def minimumSizeHint(self):
            return QSize(0, super().minimumSizeHint().height())

        def inset(self):
            return 0

    class Window(QMainWindow):
        def changeEvent(self, event):
            super().changeEvent(event)
            if self.resize_border and event.type() == QEvent.Type.WindowStateChange:
                border = 0 if self.isMaximized() or self.isFullScreen() else self.resize_border
                self.setContentsMargins(border, border, border, border)

        def mousePressEvent(self, event):
            if self.resize_border and event.button() == Qt.MouseButton.LeftButton:
                border = self.resize_border
                x, y = event.position().x(), event.position().y()
                edges = Qt.Edge(0)
                if not self.isMaximized() and not self.isFullScreen():
                    if x < border:
                        edges |= Qt.Edge.LeftEdge
                    elif x >= self.width() - border:
                        edges |= Qt.Edge.RightEdge
                    if y < border:
                        edges |= Qt.Edge.TopEdge
                    elif y >= self.height() - border:
                        edges |= Qt.Edge.BottomEdge
                if edges and self.windowHandle().startSystemResize(edges):
                    event.accept()
                    return
            super().mousePressEvent(event)

        resize_border = 4 if sys.platform.startswith("linux") else 0

        def closeEvent(self, event):
            if not self.apply_update_on_close():
                event.ignore()
                return
            view.stop()
            super().closeEvent(event)

    window = Window()
    border = window.resize_border
    window.setContentsMargins(border, border, border, border)
    window.setWindowTitle("IGA Browser")
    window.settings = load_settings()
    palettes = {
        "dark": {"bg": "#1c1a20", "card": "#24212a", "text": "#f0ebf1", "muted": "#b0a9b6",
                 "border": "#3a3540", "accent": "#ff799e"},
        "light": {"bg": "#f6eff4", "card": "#ffffff", "text": "#26212a", "muted": "#625b68",
                  "border": "#cfc3ce", "accent": "#9c1444"},
    }
    palette = palettes["dark"].copy()

    def apply_theme(choice):
        hints = app.styleHints()
        if hasattr(hints, "setColorScheme"):
            schemes = {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light,
                       "system": Qt.ColorScheme.Unknown}
            hints.setColorScheme(schemes[choice])
        dark = choice == "dark" or (choice == "system" and hints.colorScheme() != Qt.ColorScheme.Light)
        palette.update(palettes["dark" if dark else "light"])
        accent = preferences.value("accent", "rose")
        if accent in ("amber", "cyan"):
            palette["accent"] = {"amber": ("#ffc37b", "#8d4800"),
                                 "cyan": ("#75dfeb", "#006a79")}[accent][0 if dark else 1]
        if hasattr(window, "recolour_caption"):
            window.recolour_caption(palette["accent"])
        app.setStyleSheet("""
            QMainWindow, QMenuBar, QMenu, QStatusBar, QDialog, QWizard {
                background: $bg; color: $text;
            }
            QMenu { border: 1px solid $border; padding: 4px; }
            QMenu::item { padding: 6px 22px 6px 12px; }
            QMenu::item:selected, QMenuBar::item:selected { background: $panel; color: $accent; }
            QWizard QLabel, QDialog QLabel { color: $text; }
            QWizard QPushButton { padding: 5px 13px; border-bottom-width: 3px; }
            QWidget#igatabs, QFrame#igapanel, QTabBar::tab { background: $panel; color: $text; }
            QTabBar::tab:selected, QPushButton:hover { background: $border; }
            QPushButton { background: $panel; color: $text; border: 1px solid $border; }
            QFrame#igaCaption { background: $bg; border-bottom: 1px solid $border; }
            QLabel#igaCaptionTitle { color: $accent; border-right: 1px solid $border; }
            QTabBar#igaCaptionTabs::tab, QTabBar#igaAddressTabs::tab,
            QToolButton#igaMenuButton, QPushButton#igaWindowButton, QPushButton#igaNavigationButton {
                color: $text; background: $bg; border: none; border-right: 1px solid $border;
            }
            QTabBar#igaCaptionTabs::tab { padding: 0 8px; height: 36px; min-width: 38px; max-width: 105px; }
            QTabBar#igaCaptionTabs::tab:selected, QTabBar#igaAddressTabs::tab:selected { background: $panel; }
            QTabBar#igaCaptionTabs::tab:hover { color: $accent; }
            QToolButton#igaTabClose { background: transparent; color: $text; border: none; }
            QToolButton#igaTabClose:hover, QToolButton#igaTabClose:focus { color: $accent; }
            QToolButton#igaMenuButton::menu-indicator { image: none; width: 0; }
            QToolButton#igaMenuButton:hover, QToolButton#igaMenuButton:focus,
            QPushButton#igaWindowButton:hover, QPushButton#igaWindowButton:focus,
            QPushButton#igaNavigationButton:hover, QPushButton#igaNavigationButton:focus {
                background: $border; color: $accent;
            }
            QToolButton#igaMenuButton:pressed, QPushButton#igaWindowButton:pressed, QPushButton#igaNavigationButton:pressed {
                background: $panel;
            }
            QPushButton:focus, QLineEdit:focus { border: 1px solid $accent; }
            QLineEdit#tabfield, QLineEdit#tabfield:focus { border: none; }
            QToolButton#igaSiteInfo { background: transparent; border: none; }
            QToolButton#igaSiteInfo:hover, QToolButton#igaSiteInfo:focus { background: $border; }
            QTabBar#igaAddressTabs::tab { padding: 0; }
            QTabBar#igaCaptionTabs::tab:focus, QTabBar#igaAddressTabs::tab:focus,
            QPushButton#igaWindowButton:focus, QPushButton#igaNavigationButton:focus {
                border: none; border-right: 1px solid $border;
            }
            QLineEdit, QListWidget { background: $bg; color: $text; }
        """.replace("$bg", palette["bg"]).replace("$text", palette["text"])
            .replace("$panel", palette["card"]).replace("$border", palette["border"])
            .replace("$accent", palette["accent"]))

    choice = preferences.value("theme", "dark")
    if choice not in ("system", "dark", "light"):
        choice = "dark"
    apply_theme(choice)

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
        compact_navigation=True,
        window_shortcuts=True,
        chrome_ink=lambda: palette["accent"],
        lock_profile=lambda _app: None,  # QLockFile spans the entire desktop session.
    )
    view = browser.build(window, host, initial_url=address)
    window.setCentralWidget(view)
    app.aboutToQuit.connect(lambda: view.shutdown_engine())
    escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), window)
    escape.activated.connect(lambda: view.escape_do(view.escape_plan()))
    window.say = lambda text: window.statusBar().showMessage(text, 4500)
    menu = chrome.build_menu_bar(window, view)
    window.statusBar().setSizeGripEnabled(True)
    settings = menu.addMenu("Settings")

    def save(key, checked):
        preferences.setValue(key, checked)
        preferences.sync()
        window.say("Restart IGA to apply this setting.")

    for key, label in (("iga_keep_site_data", "Keep site logins and data"),
                       ("iga_clear_on_close", "Clear the session on exit"),
                       ("iga_history", "Remember visited pages"),
                       ("iga_allow_tracking", "Allow third-party cookies and trackers"),
                       ("iga_load_images", "Load page images")):
        action = QAction(label, settings)
        action.setCheckable(True)
        action.setChecked(window.settings[key])
        action.toggled.connect(lambda checked, key=key: save(key, checked))
        settings.addAction(action)
    themes = settings.addMenu("Appearance")

    def appearance_option(parent, key, options, selected):
        group = QActionGroup(parent)
        group.setExclusive(True)

        def change(value):
            preferences.setValue(key, value)
            preferences.sync()
            apply_theme(preferences.value("theme", choice))
            view.recolour()

        for value, label in options:
            action = parent.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == selected)
            group.addAction(action)
            action.triggered.connect(lambda _checked, value=value: change(value))

    appearance_option(themes, "theme", (("system", "Follow system"), ("dark", "Dark"), ("light", "Light")), choice)
    appearance_option(themes.addMenu("Accent colour"), "accent",
                      (("rose", "Ace pink"), ("amber", "Amber"), ("cyan", "Cyan")),
                      preferences.value("accent", "rose"))
    tools_menu = menu.addMenu("Developer")
    inspect_action = tools_menu.addAction("Developer Tools")
    inspect_action.setShortcut(QKeySequence("Ctrl+Shift+I"))
    inspect_action.triggered.connect(lambda: view.open_devtools())
    window.addAction(inspect_action)
    graphics_action = tools_menu.addAction("Browser graphics")
    graphics_action.triggered.connect(lambda: view.open_graphics())
    wsl.add_menu(window, menu)
    tor_browser.add_menu(window, menu)
    help_menu = updates.add_menu(window, menu, preferences, folder, enabled=on_ready is None)
    if on_ready is None:
        notice = updates.release_notice(preferences, folder)
        if notice == "updated":
            changelog_timeout = QTimer(window)
            changelog_timeout.setSingleShot(True)

            def changelog_loaded(ok):
                if changelog_timeout.isActive():
                    changelog_timeout.stop()
                    updates.log_update(folder, "Changelog loaded in IGA." if ok else "Changelog did not load.")

            changelog_timeout.timeout.connect(
                lambda: updates.log_update(folder, "Changelog load timed out."))
            changelog_timeout.start(30000)
            view.open_external(updates.CHANGELOG, on_load=changelog_loaded)
            QTimer.singleShot(0, lambda: window.say(f"Updated to IGA {updates.CURRENT}."))
        elif notice == "failed":
            QTimer.singleShot(0, lambda: QMessageBox.warning(
                window, "IGA update", "IGA could not finish the update. Check for updates to try again."))

    def show_about():
        about = QMessageBox(window)
        about.setWindowTitle("About IGA")
        about.setText(f"IGA {updates.CURRENT}")
        about.setInformativeText("See what changed in this release.")
        changelog = about.addButton("Open changelog", QMessageBox.ButtonRole.ActionRole)
        about.addButton(QMessageBox.StandardButton.Close)
        about.exec()
        if about.clickedButton() is changelog:
            view.open_external(updates.CHANGELOG)

    def show_update_log():
        lines = updates.read_update_log(folder)
        dialog = QMessageBox(window)
        dialog.setWindowTitle("IGA update log")
        dialog.setText(lines[-1] if lines else "No updates have been recorded yet.")
        if lines:
            dialog.setDetailedText("\n".join(lines))
        dialog.exec()

    update_log = help_menu.addAction("Update log")
    update_log.triggered.connect(show_update_log)
    about_action = help_menu.addAction("About IGA")
    about_action.triggered.connect(show_about)
    tour_action = help_menu.addAction("Browser tour")
    tour_action.triggered.connect(lambda: tour.open_tour(window))
    apply_theme(choice)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    window.resize(880, 620)
    window.show()
    QTimer.singleShot(0, lambda: chrome.apply_native_frame(window))
    if on_ready:
        on_ready(app, window)
    return app.exec()
