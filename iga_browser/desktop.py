"""Desktop launcher for Windows, macOS and Linux."""
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from . import agent, browser, chrome, diagnostics, dialogs, extensions, onboarding, passwords, pixelicon, restart, single_instance, terminal, tor_browser, tour, updates, wsl


def process_has_visible_window(pid):
    """On Windows, detect visible windows without reading their titles or contents."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
        found = [False]

        @callback_type
        def inspect(handle, _context):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
            if owner.value == pid and user32.IsWindowVisible(handle):
                found[0] = True
                return False
            return True

        complete = user32.EnumWindows(inspect, 0)
        return found[0] if complete or found[0] else True  # Fail closed if enumeration itself failed.
    except (OSError, AttributeError):
        return True


def session_blocks_update(process, started, now=None):
    if process is None or process.poll() is not None:
        return False
    elapsed = (time.monotonic() if now is None else now) - started
    return not (sys.platform == "win32" and elapsed >= 120 and not process_has_visible_window(process.pid))


def main(argv=None, folder=None, on_ready=None, tor_worker_cancelled=None):
    from PyQt6.QtCore import QLockFile, QSettings, QSize, QStandardPaths, Qt, QTimer
    from PyQt6.QtGui import QAction, QActionGroup, QColor, QFont, QFontDatabase, QIcon, QKeySequence, QPalette, QShortcut
    from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStackedWidget, QTabBar, QToolTip

    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--tor-tab-worker"]:
        from .tor_tab_worker import run
        return run(folder)
    tor_mode = bool(args and args[0] == "--tor")
    private_mode = bool(tor_mode or args and args[0] == "--private")
    if private_mode:
        args.pop(0)
    address = browser.external_address(args[0]) if len(args) == 1 else None
    if args and address is None:
        print("Usage: iga-browser [http-or-https-address]", file=sys.stderr)
        return 2

    previous_process = restart.previous_process()
    reopen_extensions = os.environ.pop(restart.EXTENSIONS_ENV, "") == "1"
    previous_exited = not previous_process or restart.wait_for_exit(previous_process)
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
    if not previous_exited:
        dialogs.warning(None, "Restart IGA", "IGA is still closing. Open it again after the existing window has closed.")
        return 1
    if folder is None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    folder = Path(folder)
    first_launch = not folder.exists()
    regular_folder = folder
    temporary = TemporaryDirectory(prefix="iga-private-") if private_mode else None
    if temporary is not None:
        folder = Path(temporary.name)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(folder / "browser.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        single_instance.allow_foreground(lock)
        activated = single_instance.activate_existing(folder)
        if not activated:
            dialogs.information(None, "IGA is already open",
                "IGA is already using this profile. Find its existing window or update warning and close it before trying again.")
        elif address:
            dialogs.information(None, "IGA is already open",
                "IGA is already open. Enter the address in its existing window.")
        return 1

    if on_ready is None and updates.update_in_progress(folder):
        dialogs.information(None, "IGA update", "IGA is applying an update. Open it again when setup finishes.")
        return 0

    preferences = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    regular_preferences = (QSettings(str(regular_folder / "settings.ini"), QSettings.Format.IniFormat)
                           if private_mode else preferences)
    vulkan_graphics = sys.platform == "win32" and not tor_mode
    if vulkan_graphics and regular_preferences.value("webgl_vulkan", False, type=bool):
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = browser.vulkan_graphics_flags(flags)
    setup_offered = (on_ready is None and not private_mode
                     and not preferences.value("browser_setup_seen", False, type=bool))

    def restore_urls():
        if private_mode or not preferences.value("restore_tabs", False, type=bool):
            return ()
        values = preferences.value("saved_tabs", [], type=list)
        enabled = preferences.value(extensions.PROFILE_SETTING, False, type=bool)
        key = "saved_extension_tab_positions"
        positions = (set(preferences.value(key, [], type=list)) if preferences.contains(key)
                     else {str(index) for index in range(len(values))} if enabled else set())
        records = ((browser.external_address(item), str(index) in positions)
                   for index, item in enumerate(values) if isinstance(item, str))
        return tuple((url, extension) for url, extension in records
                     if url and (enabled or not extension))[:browser.DESKTOP_PAGES]

    def save_session():
        if (not private_mode and view.session_ready()
                and preferences.value("restore_tabs", False, type=bool)):
            records = view.session_records()
            preferences.setValue("saved_tabs", [url for url, _extension in records])
            preferences.setValue("saved_extension_tab_positions",
                                 [str(index) for index, (_url, extension) in enumerate(records) if extension])
            preferences.sync()

    def load_settings():
        defaults = {**browser.DEFAULTS, "iga_keep_site_data": True}
        values = {key: regular_preferences.value(key, default, type=type(default))
                  for key, default in defaults.items()}
        if private_mode:
            values.update(iga_keep_site_data=False, iga_history=False, iga_clear_on_close=True)
        return values

    class NativeTabBar(QTabBar):
        def minimumSizeHint(self):
            return QSize(0, super().minimumSizeHint().height())

        def inset(self):
            return 0

    terminal_cleanup = terminal.CleanupTracker()
    extension_restart = None

    def apply_extension_restart():
        enabled = extension_restart
        key = extensions.PROFILE_SETTING
        previous = preferences.value(key) if preferences.contains(key) else None
        preferences.setValue(key, enabled)
        preferences.sync()
        try:
            if preferences.status() != QSettings.Status.NoError:
                raise OSError("Could not save the extension profile setting")
            if window.update_ready():
                if window.apply_update_on_close(relaunch_requested=True, open_extensions=enabled):
                    return True
            else:
                restart.launch(open_extensions=enabled)
                return True
        except OSError:
            dialogs.warning(window, "Restart IGA", "IGA could not restart. Your extension profile setting was kept.")
        if previous is None:
            preferences.remove(key)
        else:
            preferences.setValue(key, previous)
        preferences.sync()
        return False

    class Window(QMainWindow):
        def changeEvent(self, event):
            from PyQt6.QtCore import QEvent

            super().changeEvent(event)
            if event.type() == QEvent.Type.WindowStateChange:
                getattr(self, "iga_window_state_changed", lambda: None)()

        def closeEvent(self, event):
            if extension_restart is None and any(pane.connected for _title, pane in terminal_tabs) and dialogs.question(
                self, "Close terminal sessions?", "Closing IGA will close active terminal sessions."
            ) != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            can_close = self.apply_update_on_close() if extension_restart is None else apply_extension_restart()
            if not can_close:
                event.ignore()
                return
            for _title, pane in terminal_tabs:
                pane.disconnect()
            for pane in auxiliary_tabs:
                if getattr(pane, 'is_tor_tab', False):
                    pane.stop()
            terminal_cleanup.wait(5)
            save_session()
            view.extension_window_closed()
            view.stop()
            super().closeEvent(event)

    terminal_tabs = []
    auxiliary_tabs = []
    tor_tab_workers = []
    terminal_appearance = terminal.load_appearance(regular_preferences)
    terminal_stack = None
    window = Window()
    window.devtools_placement = regular_preferences.value("devtools_placement", "bottom")
    if window.devtools_placement not in ("left", "right", "bottom", "window"):
        window.devtools_placement = "bottom"

    def save_devtools_placement(placement):
        regular_preferences.setValue("devtools_placement", placement)
        regular_preferences.sync()

    window.save_devtools_placement = save_devtools_placement
    def activate_window():
        target = app.activeModalWidget() or window
        if target.isMinimized():
            target.showNormal()
        target.raise_()
        target.activateWindow()

    activation_server = single_instance.listen(folder, window, activate_window)
    window.terminal_glass = sys.platform != "darwin"
    if window.terminal_glass:
        window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    window.private_mode = private_mode
    window.diagnostics = None if private_mode else diagnostics.Recorder(
        folder, preferences.value("local_diagnostics", False, type=bool))
    window.tor_mode = tor_mode
    window.setWindowTitle("IGA Browser · Tor" if tor_mode else "IGA Browser · Private" if private_mode else "IGA Browser")
    private_sessions = []
    tor_sessions = {}

    def tor_session_states():
        states = []
        for process, status in tuple(tor_sessions.items()):
            if process.poll() is not None:
                status.cleanup()
                del tor_sessions[process]
            else:
                states.append(tor_browser.connection_status(status.name))
        states.extend(pane.connection_status() for pane in auxiliary_tabs if getattr(pane, "is_tor_tab", False))
        return states
    window.tor_session_states = tor_session_states
    tor_status_timer = QTimer(window)
    tor_status_timer.timeout.connect(tor_session_states)
    tor_status_timer.start(1000)

    def separate_private_window_open():
        private_sessions[:] = [(process, started) for process, started in private_sessions if process.poll() is None]
        return any(session_blocks_update(process, started) for process, started in private_sessions)

    def active_tor_workers():
        tor_tab_workers[:] = [process for process in tor_tab_workers if process.poll() is None]
        return tor_tab_workers

    def private_window_open():
        return bool(active_tor_workers()) or separate_private_window_open()

    def close_tor_tabs_for_update():
        for pane in auxiliary_tabs:
            if getattr(pane, "is_tor_tab", False):
                pane.stop()
        # Closed tabs can still be finishing their worker cleanup.
        deadline = time.monotonic() + 17
        for process in active_tor_workers():
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                return False
        return True

    def toggle_private(mode="--private", address=None):
        if private_mode and address is None:
            window.close()
            return
        executable = Path(sys.executable)
        native = executable.parent.parent / "IGA.exe"
        if sys.platform == "win32" and native.is_file():
            command = [str(executable), str(executable.parent / "launcher.py")]
        elif getattr(sys, "frozen", False):
            command = [str(executable)]
        else:
            command = [str(executable), "-m", "iga_browser"]
        status = None
        try:
            options = {}
            if mode == "--tor":
                status = TemporaryDirectory(prefix="iga-tor-status-")
                options["env"] = {**os.environ, "IGA_TOR_STATUS_DIR": status.name}
            process = subprocess.Popen([*command, mode, *([address] if address else [])], **options)
            private_sessions.append((process, time.monotonic()))
            if status is not None:
                tor_sessions[process] = status
        except OSError:
            if status is not None:
                status.cleanup()
            window.say("Could not open a private window.")

    window.toggle_private = toggle_private
    window.open_tor_window = lambda address=None: toggle_private("--tor", address)
    def open_onion(address):
        if not browser.is_onion_address(address) or browser.external_address(address) is None:
            return
        if not regular_preferences.value("tor_windows", False, type=bool):
            if not private_mode:
                window.show_tor_settings(address)
            else:
                dialogs.information(window, "Tor required", "Enable Tor in the regular window under Settings → Tor.")
            return
        if private_mode:
            window.say("Opening this .onion address in an isolated Tor window.")
            window.open_tor_window(address)
        else:
            window.open_tor_tab(address)
    window.open_onion = open_onion
    window.private_window_open = private_window_open
    window.separate_private_window_open = separate_private_window_open
    window.close_tor_tabs_for_update = close_tor_tabs_for_update
    window.settings = load_settings()
    if not private_mode and preferences.value(extensions.PROFILE_SETTING, False, type=bool):
        window.chrome_extension_settings = preferences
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
        high_contrast = regular_preferences.value("high_contrast", False, type=bool)
        if high_contrast:
            palette.update({"bg": "#000000", "card": "#101010", "text": "#ffffff", "muted": "#eeeeee", "border": "#ffffff"}
                           if dark else {"bg": "#ffffff", "card": "#ffffff", "text": "#000000", "muted": "#222222", "border": "#222222"})
        window.terminal_dark = dark
        palette["tor_address"] = palette["card"] if high_contrast else ("#2c2636" if dark else "#fbf5ff")
        accent = regular_preferences.value("accent", "rose")
        if accent == "system":
            palette["accent"] = ("#ffdd00" if dark else "#7a0030") if high_contrast else app.palette().color(QPalette.ColorRole.Highlight).name()
        elif accent in ("amber", "cyan"):
            palette["accent"] = {"amber": ("#ffc37b", "#8d4800"),
                                 "cyan": ("#75dfeb", "#006a79")}[accent][0 if dark else 1]
        icon = pixelicon.themed_app_icon(Path(__file__).resolve().parent / "art" / "iga-icon.png", palette["accent"])
        app.setWindowIcon(icon)
        window.setWindowIcon(icon)
        window.caption_accent = palette["accent"]
        window.caption_divider = palette["border"]
        window.caption_text = palette["text"]
        if hasattr(window, "recolour_caption"):
            window.recolour_caption(palette["accent"])
        menu_highlight = "#5a525f" if dark else "#ffffff"
        app.setStyleSheet("""
            QMainWindow, QMenuBar, QMenu, QStatusBar, QDialog, QWizard {
                background: $bg; color: $text;
            }
            QMainWindow[terminalVisible="true"] { background: transparent; }
            QScrollArea#igaInternalPage, QScrollArea#igaInternalPage QWidget#igaInternalBody {
                background: $bg; color: $text;
            }
            QScrollArea#igaInternalPage QLabel, QScrollArea#igaInternalPage QRadioButton,
            QScrollArea#igaInternalPage QCheckBox { color: $text; }
            QScrollArea#igaInternalPage QRadioButton:disabled,
            QScrollArea#igaInternalPage QCheckBox:disabled { color: $muted; }
            QSplitter#igaSplitPanes::handle { background: $border; }
            QMenu, QToolTip { background: $panel; color: $text; border: 1px solid $border; padding: 5px; }
            QMenu { border-top: 2px solid $menuHighlight; }
            QFrame#igaTourCard { background: $panel; color: $text; border: 1px solid $accent; }
            QLabel#igaTourCounter { color: $muted; }
            QLabel#igaTourHeading { color: $text; font-weight: bold; font-size: 15px; }
            QScrollArea#igaTourScroll { background: transparent; border: none; }
            QScrollArea#igaTourScroll QLabel { background: $panel; color: $text; }
            QMenu::item { padding: 7px 22px 7px 12px; border-radius: 3px; }
            QAbstractItemView#igaAddressSuggestions { background: $panel; color: $text; border: 1px solid $border; padding: 4px; outline: none; }
            QAbstractItemView#igaAddressSuggestions::item { padding: 5px 8px; }
            QAbstractItemView#igaAddressSuggestions::item:selected { background: $border; color: $accent; }
            QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
            QMenu::item:selected, QMenuBar::item:selected { background: $panel; color: $accent; }
            QWizard QLabel, QDialog QLabel, QDialog QCheckBox, QDialog QRadioButton,
            QWizard#igaOnboarding QRadioButton, QWizard#igaOnboarding QCheckBox { color: $text; }
            QWizard#igaOnboarding QRadioButton::indicator {
                width: 13px; height: 13px; border-radius: 7px;
                background: $panel; border: 1px solid $muted;
            }
            QWizard#igaOnboarding QRadioButton::indicator:checked {
                background: $accent; border-color: $accent;
            }
            QWizard#igaOnboarding QComboBox {
                background: $panel; color: $text; border: 1px solid $border; padding: 5px;
            }
            QWizard#igaOnboarding QComboBox QAbstractItemView {
                background: $panel; color: $text; border: 1px solid $border;
                selection-background-color: $accent; selection-color: $bg;
            }
            QWizard#igaOnboarding QPushButton:focus { border-color: $accent; }
            QWizard QPushButton { padding: 5px 13px; border-bottom-width: 3px; }
            QWidget#igatabs, QFrame#igapanel, QTabBar::tab { background: $panel; color: $text; }
            QTabBar::tab:selected, QPushButton:hover { background: $border; }
            QPushButton { background: $panel; color: $text; border: 1px solid $border; }
            QFrame#igaCaption { background: $bg; border-bottom: 1px solid $border; }
            QWidget#igatabs, QFrame#igaTorToolbar { background: $panel; border-bottom: 1px solid $border; }
            QFrame#igaTorAddress { background: $torAddress; }
            QLabel#igaTorStatus { background: transparent; color: $muted; border-left: 1px solid $border; padding: 0 10px; }
            QLabel#igaTorIdentity { background: transparent; }
            QProgressBar#igaPageProgress { border: none; background: $border; }
            QProgressBar#igaPageProgress::chunk { background: $accent; }
            QTabBar#igaCaptionTabs::tab, QTabBar#igaAddressTabs::tab,
            QToolButton#igaMenuButton, QPushButton#igaWindowButton, QPushButton#igaMinimiseButton, QPushButton#igaNavigationButton {
                color: $text; background: $bg; border: none; border-right: 1px solid $border;
            }
            QTabBar#igaCaptionTabs::tab { padding: 0 8px; height: 36px; min-width: 38px; max-width: 105px; }
            QTabBar#igaCaptionTabs::tab:selected, QTabBar#igaAddressTabs::tab:selected { background: $panel; }
            QTabBar#igaCaptionTabs::tab:hover { color: $accent; }
            QToolButton#igaMediaButton { background: transparent; border: none; padding: 0; }
            QToolButton#igaExtensionButton {
                color: $text; background: $bg; border: none; border-right: 1px solid $border; border-radius: 0;
            }
            QToolButton#igaExtensionButton:hover, QToolButton#igaExtensionButton:focus {
                color: $accent; background: $panel;
            }
            QDialog#igaExtensionPanel { background: $bg; border: 1px solid $border; }
            QLabel#igaExtensionPanelTitle { background: $bg; color: $text; font-weight: bold; }
            QToolButton#igaExtensionClose { background: $panel; color: $text; border: 1px solid $border; padding: 1px 5px; }
            QToolButton#igaExtensionClose:hover { color: $accent; border-color: $accent; }
            QToolButton#igaMediaButton:hover, QToolButton#igaMediaButton:focus { background: $border; }
            QToolButton#igaTabClose { background: rgba(128, 128, 128, 32); color: $muted; border: none; border-radius: 4px; }
            QToolButton#igaTabClose:hover { background: #d84550; color: #ffffff; }
            QToolButton#igaTabClose:pressed { background: #ac2938; }
            QToolButton#igaTabClose:focus { border: 1px solid $text; }
            QToolButton#igaMenuButton::menu-indicator { image: none; width: 0; }
            QToolButton#igaMenuButton:hover, QToolButton#igaMenuButton:focus,
            QPushButton#igaWindowButton:hover, QPushButton#igaWindowButton:focus,
            QPushButton#igaMinimiseButton:hover, QPushButton#igaMinimiseButton:focus,
            QPushButton#igaNavigationButton:hover, QPushButton#igaNavigationButton:focus {
                background: $border; color: $accent;
            }
            QToolButton#igaMenuButton:pressed, QPushButton#igaWindowButton:pressed, QPushButton#igaNavigationButton:pressed {
                background: $panel;
            }
            QPushButton:focus, QLineEdit:focus { border: 1px solid $accent; }
            QDialog QDialogButtonBox QPushButton { padding: 6px 13px; }
            QDialog QDialogButtonBox QPushButton:default { border: 1px solid $accent; }
            QDialog QLineEdit, QDialog QComboBox, QDialog QPlainTextEdit,
            QDialog QSpinBox, QDialog QFontComboBox {
                background: $panel; color: $text; border: 1px solid $border; padding: 4px;
            }
            QDialog QComboBox QAbstractItemView {
                background: $panel; color: $text; border: 1px solid $border;
                selection-background-color: $accent; selection-color: $bg;
            }
            QLineEdit#tabfield, QLineEdit#tabfield:focus { color: $text; border: none; padding: 0; background: transparent; }
            QWidget#igaBookmarkBar { background: $bg; border-bottom: 1px solid $border; }
            QPushButton#igaBookmarkTab { background: $bg; color: $text; border: none; border-right: 1px solid $border; padding: 0 10px; }
            QPushButton#igaBookmarkTab:hover, QPushButton#igaBookmarkTab:focus { background: $panel; color: $accent; }
            QWidget#igaSideContent { background: $bg; border: none; margin: 0; padding: 0; }
            QDockWidget#igaTabSidebar, QListWidget#igaSideTabs {
                border: none; border-radius: 0; margin: 0; padding: 0;
            }
            QListWidget#igaSideTabs::item:selected { background: $panel; color: $text; }
            QListWidget#igaSideTabs::item:hover { background: $border; }
            QMainWindow::separator { background: $border; width: 1px; height: 1px; }
            QDockWidget#igaDevToolsDock { background: $bg; color: $text; border: none; }
            QDockWidget#igaDevToolsDock::title { background: $panel; color: $text; border-bottom: 1px solid $border; padding: 4px; }
            QLabel#igaTransferLabel { color: $accent; font-size: 11px; border-left: 1px solid $border; }
            QPushButton#igaPrivateButton { background: $bg; border: none; border-right: 1px solid $border; padding: 0; }
            QFrame#igaCaptionControlDivider { background: $border; }
            QPushButton#igaPrivateButton:checked, QPushButton#igaPrivateButton:hover,
            QPushButton#igaPrivateButton:focus { color: $accent; }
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
            .replace("$accent", palette["accent"]).replace("$muted", palette["muted"])
            .replace("$torAddress", palette["tor_address"])
            .replace("$menuHighlight", menu_highlight) + dialogs.style_sheet(palette, menu_highlight))
        for _label, pane in terminal_tabs:
            pane.apply_appearance(terminal_appearance)
        for pane in auxiliary_tabs:
            if getattr(pane, "is_tor_tab", False):
                pane.apply_theme(palette)
        if window.isVisible() and hasattr(window, "refresh_caption_tabs"):
            window.refresh_caption_tabs()

    window.refresh_caption = lambda: window.recolour_caption(palette["accent"])
    choice = regular_preferences.value("theme", "system")
    if choice not in ("system", "dark", "light"):
        choice = "dark"
    apply_theme(choice)
    if setup_offered:
        onboarding.open_setup(window, preferences)
        window.settings = load_settings()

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
    daemon = None
    if tor_mode:
        try:
            managed = tor_browser.tor_install.installed(regular_folder / "tor-bundles")
            status_folder = os.environ.pop("IGA_TOR_STATUS_DIR", None)
            connected = tor_browser.bootstrap(
                window, folder, executable=managed[1] if managed else None, status_folder=status_folder,
                worker_cancelled=tor_worker_cancelled,
            )
        except OSError as error:
            if on_ready is not None:
                lock.unlock()
                temporary.cleanup()
                raise
            dialogs.warning(window, "Tor could not connect", str(error))
            connected = None
        if connected is None:
            lock.unlock()
            temporary.cleanup()
            return 1
        daemon, port = connected
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = tor_browser.tor_environment(port)
        if tor_worker_cancelled is not None:
            os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] += " --disable-gpu"
        os.environ.pop("QTWEBENGINE_REMOTE_DEBUGGING", None)
        app.aboutToQuit.connect(lambda: tor_browser.stop_daemon(daemon))
        tor_watch = QTimer(window)
        def check_tor():
            if daemon.poll() is not None:
                if status_folder is not None:
                    tor_browser.publish_status(status_folder, "disconnected")
                window.close()
        tor_watch.timeout.connect(check_tor)
        tor_watch.start(1000)

    saved_urls = restore_urls()[:browser.DESKTOP_PAGES - int(bool(address))]
    if saved_urls:
        count = len(saved_urls)
        noun = "tab" if count == 1 else "tabs"
        reopen_answer = dialogs.question(
            window, "Reopen previous tabs?", f"Reopen {count} regular {noun} from your previous IGA session?",
            accept="Reopen tabs", decline="Start fresh")
        if reopen_answer != QMessageBox.StandardButton.Yes:
            saved_urls = ()
    view = browser.build(window, host, initial_url=address, restore_urls=saved_urls)
    session_timer = QTimer(window)
    session_timer.setSingleShot(True)
    session_timer.setInterval(300)
    session_timer.timeout.connect(save_session)
    if not private_mode:
        def schedule_session_save():
            if preferences.value("restore_tabs", False, type=bool):
                session_timer.start()

        def log_restored(count):
            noun = "tab" if count == 1 else "tabs"
            updates.log_update(folder, f"Restored {count} web {noun}.")

        view.session_changed.connect(schedule_session_save)
        view.session_restored.connect(log_restored)
        app.aboutToQuit.connect(save_session)
    if not private_mode:
        window.open_passwords = lambda: passwords.open_manager(window, str(folder))
    window.show_bookmark_bar = preferences.value("show_bookmark_bar", False, type=bool) and not private_mode
    window.pause_background_tabs = regular_preferences.value("pause_background_tabs", False, type=bool)
    window.compact_browser_menu = regular_preferences.value("compact_browser_menu", False, type=bool)
    window.setCentralWidget(view)
    app.aboutToQuit.connect(lambda: view.shutdown_engine())
    escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), window)
    escape.activated.connect(lambda: view.escape_do(view.escape_plan()))
    window.say = lambda text: chrome.show_notice(window, text, QToolTip)
    menu = chrome.build_menu_bar(window, view)
    chrome.install_edge_resize(window)

    # Full screen: the browser asks through window.iga_fullscreen and reads window.iga_fs (browser.next_fullscreen).
    window.iga_fs = 0
    fullscreen_memory = {"before": 0, "page_asked": False, "maximised": False, "hidden": []}

    def iga_fullscreen(action):
        from PyQt6.QtWidgets import QDockWidget

        old = window.iga_fs
        if action == "page_on":
            if not fullscreen_memory["page_asked"]:
                fullscreen_memory["before"] = old if old in (0, 1) else 0
            fullscreen_memory["page_asked"] = True
        elif action == "page_off":
            if not fullscreen_memory["page_asked"]:
                return  # The page's full screen was already ended from here.
            fullscreen_memory["page_asked"] = False
        elif fullscreen_memory["page_asked"]:
            # Escape, F11 or the strip while a page holds full screen: end the page's request as well. Escape and
            # F11 go back to where the window was before the page asked, as page_off would.
            fullscreen_memory["page_asked"] = False
            if action == "back":
                action = "page_off"
            view.exit_page_fullscreen()
        new = browser.next_fullscreen(old, action, fullscreen_memory["before"])
        if new == old:
            return
        if old == 0 and terminal_stack is not None and terminal_stack.currentWidget() is not view:
            return  # A terminal or Tor tab is in front: its controls stay on screen.
        shows = browser.chrome_view(True, new)
        if old == 0:
            fullscreen_memory["maximised"] = window.isMaximized()
            fullscreen_memory["hidden"] = [part for part in (window.menuWidget(), *window.findChildren(QDockWidget))
                                           if part is not None and not part.isHidden()]
        window.iga_fs = new
        for part in fullscreen_memory["hidden"]:
            part.setVisible(shows["app_tabs"])
        view.set_row_hidden(not shows["iga_row"])
        view.refresh_bookmark_bar()
        fullscreen_memory["changing"] = True
        try:
            if shows["window_full"]:
                window.showFullScreen()
            elif fullscreen_memory["maximised"]:
                window.showMaximized()
            else:
                window.showNormal()
        finally:
            fullscreen_memory["changing"] = False

    def window_state_changed():
        """The system took the window out of full screen (a window manager, or the macOS green button)."""
        if window.iga_fs and not window.isFullScreen() and not fullscreen_memory.get("changing"):
            fullscreen_memory["page_asked"] = False
            view.exit_page_fullscreen()
            window.iga_fs = 0
            for part in fullscreen_memory["hidden"]:
                part.setVisible(True)
            view.set_row_hidden(False)
            view.refresh_bookmark_bar()

    window.iga_fullscreen = iga_fullscreen
    window.iga_window_state_changed = window_state_changed
    fullscreen_key = QShortcut(QKeySequence(Qt.Key.Key_F11), window)
    fullscreen_key.activated.connect(lambda: iga_fullscreen(browser.f11_action(window.iga_fs)))

    def set_tab_location(where):
        regular_preferences.setValue("tab_location", where)
        regular_preferences.sync()
        window.place_tabs(where)

    def toggle_bookmark_bar():
        if private_mode:
            return
        window.show_bookmark_bar = not window.show_bookmark_bar
        preferences.setValue("show_bookmark_bar", window.show_bookmark_bar)
        preferences.sync()
        view.refresh_bookmark_bar()

    window.set_tab_location = set_tab_location
    window.toggle_bookmark_bar = toggle_bookmark_bar
    window.place_tabs(regular_preferences.value("tab_location", "top"))
    def active_auxiliary():
        return auxiliary_tabs.index(terminal_stack.currentWidget()) if (
            terminal_stack is not None and terminal_stack.currentWidget() in auxiliary_tabs
        ) else -1

    def select_auxiliary(index):
        if terminal_stack is None:
            return
        pane = auxiliary_tabs[index] if 0 <= index < len(auxiliary_tabs) else view
        terminal_stack.setCurrentWidget(pane)
        terminal_visible = any(item is pane for _title, item in terminal_tabs)
        window.setProperty("terminalVisible", terminal_visible and window.terminal_glass)
        window.style().unpolish(window)
        window.style().polish(window)
        window.update()
        escape.setEnabled(pane is view)
        if pane is not view:
            if view.chrome_extensions is not None:
                view.chrome_extensions.dismiss_action_controls()
            pane.setFocus()

    def auxiliary_details():
        terminal_names = {pane: title for title, pane in terminal_tabs}
        return [(terminal_names[pane] if pane in terminal_names else pane.tab_title,
                 getattr(pane, "is_tor_tab", False)) for pane in auxiliary_tabs]

    def close_auxiliary(index):
        if not 0 <= index < len(auxiliary_tabs):
            return
        pane = auxiliary_tabs[index]
        is_tor = getattr(pane, "is_tor_tab", False)
        is_terminal = not is_tor
        if is_terminal and pane.connected and dialogs.question(
            window, "Close terminal?", "Close this terminal and end its session?"
        ) != QMessageBox.StandardButton.Yes:
            return
        if active_auxiliary() == index:
            select_auxiliary(-1)
        auxiliary_tabs.pop(index)
        if not is_terminal:
            pane.stop()
        else:
            terminal_tabs[:] = [(title, item) for title, item in terminal_tabs if item is not pane]
            pane.disconnect()
        terminal_stack.removeWidget(pane)
        pane.deleteLater()
        window.refresh_caption_tabs()

    def add_auxiliary(pane):
        nonlocal terminal_stack
        if terminal_stack is None:
            window.takeCentralWidget()
            terminal_stack = QStackedWidget(window)
            terminal_stack.addWidget(view)
            window.setCentralWidget(terminal_stack)
        auxiliary_tabs.append(pane)
        terminal_stack.addWidget(pane)
        select_auxiliary(len(auxiliary_tabs) - 1)
        window.refresh_caption_tabs()

    def new_tor_tab(address=None):
        from shutil import which
        from .tor_tab import TorTab

        if not regular_preferences.value("tor_windows", False, type=bool):
            window.show_tor_settings(address, open_tab=True)
            return
        if tor_browser.tor_install.installed(regular_folder / "tor-bundles") is None and not which("tor"):
            window.show_tor_settings(address, open_tab=True)
            return
        if sum(getattr(pane, "is_tor_tab", False) for pane in auxiliary_tabs) >= 4:
            window.say("Close a Tor tab before opening another.")
            return
        try:
            pane = TorTab(window, palette, address)
        except OSError:
            window.say("Could not start the Tor tab.")
            return
        tor_tab_workers.append(pane.process)
        pane.tab_title = "Tor"
        def update_title(title):
            pane.tab_title = title or "Tor"
            window.refresh_caption_tabs()
        pane.title_changed.connect(update_title)
        pane.close_requested.connect(lambda: close_auxiliary(auxiliary_tabs.index(pane)))
        add_auxiliary(pane)

    def new_terminal(remote=False, *, command=None, cwd=None, environment=None):
        if len(terminal_tabs) >= 4:
            window.say("Close a terminal tab before opening another.")
            return
        try:
            local = command if command is not None else (None if remote else terminal.local_shell())
            if local is None:
                connection = terminal.connect_dialog(window)
                if connection is None:
                    return
                args = terminal.ssh_arguments(*connection)
                title = "SSH · " + args[-1]
            else:
                args, title = local
            pane = terminal.build(window, args, terminal_appearance, cleanup=terminal_cleanup,
                                  cwd=cwd, environment=environment)
        except (ImportError, ValueError, OSError) as error:
            dialogs.warning(window, "Could not open terminal", str(error))
            return
        terminal_tabs.append((title, pane))
        add_auxiliary(pane)

    def change_terminal_appearance():
        chosen = terminal.appearance_dialog(window, terminal_appearance)
        if chosen is not None:
            if not terminal.save_appearance(regular_preferences, chosen):
                dialogs.warning(window, "Terminal appearance", "IGA could not save the terminal appearance.")
                return
            terminal_appearance.update(chosen)
            for _title, pane in terminal_tabs:
                pane.apply_appearance(terminal_appearance)

    window.terminal_tabs = terminal_tabs
    window.active_auxiliary = active_auxiliary
    window.select_auxiliary = select_auxiliary
    window.close_auxiliary = close_auxiliary
    window.auxiliary_details = auxiliary_details
    if not private_mode:
        window.open_tor_tab = new_tor_tab
        window.open_terminal = new_terminal
        window.open_ssh_terminal = lambda: new_terminal(remote=True)
    settings = menu.addMenu("Settings")
    window.iga_settings_menu = settings
    settings_page = settings.addAction("Open Settings", lambda: view.open_external("iga:settings"))
    settings_page.setProperty("iga_internal_settings", True)
    settings.addSeparator()
    if not private_mode:
        private_key = "Ctrl+Alt+T" if sys.platform in ("win32", "darwin") else "Ctrl+Shift+P"
        private_shortcut = QShortcut(QKeySequence(private_key), window)
        private_shortcut.activated.connect(lambda: getattr(view, "open_private_tab", lambda: None)())
        window.privacy_menu.addAction(
            "New private tab	" + QKeySequence(private_key).toString(QKeySequence.SequenceFormat.NativeText),
            lambda: getattr(view, "open_private_tab", lambda: None)())

        def configure_browser():
            if onboarding.open_setup(window, preferences):
                window.say("Restart IGA to apply your browser setup.")

        settings.addAction("Browser setup…", configure_browser)
    if not private_mode:
        settings.addAction("Terminal appearance…", change_terminal_appearance)
        addons = settings.addMenu("Chrome extensions")

        def manage_extensions():
            if view.chrome_extensions is not None:
                view.chrome_extensions.show(window, view.open_extension_tab,
                                            ensure_tab=view.ensure_extension_tab)
            elif not browser.use_disk_profile(window.settings):
                dialogs.information(window, "Chrome extensions",
                                    "Chrome extensions require a regular profile that keeps site data.")
            elif not view.session_ready():
                window.say("IGA is still starting. Open Manage extensions in a moment.")
            elif extensions_mode.isChecked():
                dialogs.information(window, "Chrome extensions",
                                    "This IGA build could not open the extension profile.")
            else:
                change_extension_mode(True)

        extensions_mode = addons.addAction("Enable extension tabs")
        extensions_mode.setCheckable(True)
        extensions_mode.setChecked(preferences.value(extensions.PROFILE_SETTING, False, type=bool))

        def change_extension_mode(enabled):
            nonlocal extension_restart
            previous = preferences.value(extensions.PROFILE_SETTING, False, type=bool)
            extensions_mode.setChecked(previous)
            if enabled == previous:
                return
            if enabled and not browser.use_disk_profile(window.settings):
                dialogs.information(window, "Chrome extensions",
                                    "Turn on Keep site logins and data in Settings before using an extension profile.")
                return
            message = ("You can open extension tabs with their own site logins, extensions and settings."
                       if enabled else "Extension tabs will close. IGA will keep your installed extensions and their settings.")
            if preferences.value("restore_tabs", False, type=bool):
                message += " IGA will ask whether to reopen eligible web tabs."
            else:
                message += " Tabs will close when IGA restarts."
            if (preferences.value("restore_tabs", False, type=bool)
                    and (any(private for _icon, private in view.caption_details())
                         or any(getattr(pane, "is_tor_tab", False) for pane in auxiliary_tabs))):
                message += " Private and Tor tabs will close."
            if any(pane.connected for _title, pane in terminal_tabs):
                message += " Active terminal sessions will close."
            if dialogs.question(window, "Restart IGA to switch profiles?", message,
                                accept="Restart now", decline="Cancel") != QMessageBox.StandardButton.Yes:
                return
            extension_restart = enabled
            try:
                window.close()
            finally:
                extension_restart = None

        extensions_mode.triggered.connect(change_extension_mode)
        def new_extension_tab():
            if view.chrome_extensions is not None:
                view.open_extension_tab()
            else:
                manage_extensions()

        window.open_extension_tab = new_extension_tab
        addons.addAction("New extension tab", new_extension_tab)
        addons.addAction("Manage extensions…", manage_extensions)

        def check_current_tab():
            controller = view.chrome_extensions
            current = view.agent_view()
            if controller is None or not controller.network_apis:
                dialogs.information(window, "Check current tab",
                                    "Start IGA with the extension profile on a build that supports native network extensions.")
            elif (window.active_auxiliary() >= 0 or current is None
                  or current.page().profile() is not controller.profile):
                dialogs.information(window, "Check current tab",
                                    "Select an extension tab to check uBlock Origin Lite and NordVPN.")
            else:
                from . import extension_checks

                extension_checks.show(window, current.page().profile(), controller.installed, updates.CURRENT)

        addons.addAction("Check current tab…", check_current_tab)
    tab_settings = settings.addMenu("Tabs and menus")
    placement = QActionGroup(tab_settings)
    placement.setExclusive(True)
    for label, value in (("Tabs at top", "top"), ("Tabs on left", "left"), ("Tabs on right", "right")):
        action = tab_settings.addAction(label)
        action.setCheckable(True)
        action.setChecked(regular_preferences.value("tab_location", "top") == value)
        action.triggered.connect(lambda _checked, where=value: set_tab_location(where))
        placement.addAction(action)
    tab_settings.addAction("Toggle bookmarks bar", toggle_bookmark_bar)

    def option(label, key, attribute):
        action = tab_settings.addAction(label)
        action.setCheckable(True)
        action.setChecked(getattr(window, attribute))

        def save_option(checked):
            setattr(window, attribute, checked)
            regular_preferences.setValue(key, checked)
            regular_preferences.sync()

        action.toggled.connect(save_option)

    option("Compact address-bar menu", "compact_browser_menu", "compact_browser_menu")
    option("Pause inactive tabs when idle", "pause_background_tabs", "pause_background_tabs")
    restore = settings.addAction("Reopen tabs on startup…")
    restore.setCheckable(True)
    restore.setEnabled(not private_mode)
    restore.setChecked(not private_mode and preferences.value("restore_tabs", False, type=bool))

    def change_restore(checked):
        if checked and dialogs.question(
            window, "Reopen tabs on startup?",
            "IGA will save regular tab addresses on this device so it can reopen them. "
            "Anyone who can access your profile can read those addresses. Private-window tabs are excluded.",
        ) != QMessageBox.StandardButton.Yes:
            restore.setChecked(False)
            return
        preferences.setValue("restore_tabs", checked)
        if checked:
            save_session()
        else:
            session_timer.stop()
            preferences.remove("saved_tabs")
            preferences.remove("saved_extension_tab_positions")
        preferences.sync()
        if preferences.status() != QSettings.Status.NoError:
            restore.setChecked(preferences.value("restore_tabs", False, type=bool))
            dialogs.warning(window, "Tab restoration", "IGA could not save the tab restore setting.")

    restore.triggered.connect(change_restore)

    def save(key, checked):
        preferences.setValue(key, checked)
        preferences.sync()
        window.say("Restart IGA to apply this setting.")

    for key, label in (("iga_keep_site_data", "Keep site logins and data"),
                       ("iga_clear_on_close", "Clear site data on exit"),
                       ("iga_history", "Remember visited pages"),
                       ("iga_allow_tracking", "Allow third-party cookies and trackers"),
                       ("iga_load_images", "Load page images")):
        action = QAction(label, settings)
        action.setCheckable(True)
        action.setChecked(window.settings[key])
        action.setEnabled(not private_mode)
        action.toggled.connect(lambda checked, key=key: save(key, checked))
        settings.addAction(action)
    search_menu = settings.addMenu("Address bar search")
    search_group = QActionGroup(search_menu)
    search_group.setExclusive(True)
    for search_key, label in (("google", "Google"), ("duckduckgo", "DuckDuckGo"), ("none", "Addresses only")):
        action = search_menu.addAction(label)
        action.setCheckable(True)
        action.setChecked(window.settings["iga_search"] == search_key)
        search_group.addAction(action)
        def select_search(_checked=False, value=search_key):
            regular_preferences.setValue("iga_search", value)
            regular_preferences.sync()
            window.settings["iga_search"] = value
        action.triggered.connect(select_search)
    themes = settings.addMenu("Appearance")

    def appearance_option(parent, key, options, selected):
        group = QActionGroup(parent)
        group.setExclusive(True)

        def change(value):
            regular_preferences.setValue(key, value)
            regular_preferences.sync()
            apply_theme(regular_preferences.value("theme", choice))
            view.recolour()

        for value, label in options:
            action = parent.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == selected)
            group.addAction(action)
            action.triggered.connect(lambda _checked, value=value: change(value))

    appearance_option(themes, "theme", (("system", "Follow system"), ("dark", "Dark"), ("light", "Light")), choice)
    appearance_option(themes.addMenu("Accent colour"), "accent",
                      (("system", "Follow system"), ("rose", "Ace pink"), ("amber", "Amber"), ("cyan", "Cyan")),
                      regular_preferences.value("accent", "rose"))
    accessibility = settings.addMenu("Accessibility")
    contrast_action = accessibility.addAction("High contrast interface")
    contrast_action.setCheckable(True)
    contrast_action.setChecked(regular_preferences.value("high_contrast", False, type=bool))
    def set_high_contrast(enabled):
        regular_preferences.setValue("high_contrast", enabled)
        regular_preferences.sync()
        apply_theme(regular_preferences.value("theme", choice))
        view.recolour()
    contrast_action.toggled.connect(set_high_contrast)
    motion_action = accessibility.addAction("Reduce motion")
    motion_action.setCheckable(True)
    motion_action.setChecked(regular_preferences.value("reduce_motion", False, type=bool))
    def set_reduced_motion(enabled):
        regular_preferences.setValue("reduce_motion", enabled)
        regular_preferences.sync()
        window.reduce_motion = enabled
        if hasattr(window, "set_reduce_motion"):
            window.set_reduce_motion(enabled)
        if hasattr(view, "set_reduce_motion"):
            view.set_reduce_motion(enabled)
    motion_action.toggled.connect(set_reduced_motion)
    set_reduced_motion(motion_action.isChecked())
    if vulkan_graphics and not private_mode:
        graphics_settings = settings.addMenu("Graphics")
        compatibility = graphics_settings.addAction("Use Vulkan for WebGL (restart required)")
        compatibility.setCheckable(True)
        compatibility.setChecked(regular_preferences.value("webgl_vulkan", False, type=bool))
        compatibility.setToolTip("Try Vulkan if a 3D site stalls while loading. Restart IGA after changing this setting.")

        def set_vulkan_graphics(enabled):
            regular_preferences.setValue("webgl_vulkan", enabled)
            regular_preferences.sync()
            window.say("Restart IGA to apply the graphics setting.")

        compatibility.toggled.connect(set_vulkan_graphics)
        graphics_settings.addAction("Browser graphics", lambda: view.open_graphics())
    tools_menu = menu.addMenu("Developer")
    if not private_mode:
        tools_menu.addAction("New terminal tab", lambda: new_terminal())
        tools_menu.addAction("New SSH tab…", window.open_ssh_terminal)
        from . import terminal_environments

        def open_environment_terminal(args, title, **options):
            new_terminal(command=(args, title), **options)

        terminal_environments.add_menu(window, tools_menu, regular_preferences,
                                       open_environment_terminal, view.open_external)
        agent.attach(window, tools_menu, view)
    inspect_action = tools_menu.addAction("Developer Tools")
    inspect_action.setShortcut(QKeySequence("Ctrl+Shift+I"))
    inspect_action.triggered.connect(lambda: view.open_devtools())
    window.addAction(inspect_action)
    placement_menu = tools_menu.addMenu("Developer Tools placement")
    for label, placement in (("Dock left", "left"), ("Dock right", "right"),
                             ("Dock bottom", "bottom"), ("Pop out", "window")):
        placement_menu.addAction(label, lambda _checked=False, value=placement: view.place_devtools(value))
    graphics_action = tools_menu.addAction("Browser graphics")
    graphics_action.triggered.connect(lambda: view.open_graphics())
    if not tor_mode:
        wsl.add_menu(window, menu)
    if window.diagnostics is not None:
        diagnostics.add_settings(window, settings, preferences, window.diagnostics, updates.CURRENT)
    tor_browser.add_settings(window, settings, regular_preferences, regular_folder)
    tor_browser.add_menu(window, menu, regular_preferences)
    settings.addMenu(window.privacy_menu)
    help_menu = updates.add_menu(window, menu, preferences, folder, enabled=on_ready is None and not private_mode)
    if on_ready is None and not private_mode:
        notice = updates.release_notice(preferences, folder, window.diagnostics)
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
            view.open_external(updates.CHANGELOG, on_load=changelog_loaded, release_note=True)
            QTimer.singleShot(0, lambda: window.say(f"Updated to IGA {updates.CURRENT}."))
        elif notice == "failed":
            QTimer.singleShot(0, lambda: dialogs.warning(
                window, "IGA update", preferences.value("last_update_failure", "IGA could not finish the update. Check for updates to try again.")))

    def show_about():
        view.open_external("iga:about")

    def show_update_log():
        lines = updates.read_update_log(folder)
        dialogs.information(window, "IGA update log", lines[-1] if lines else "No updates have been recorded yet.",
                            details="\n".join(lines))

    update_log = help_menu.addAction("Update log")
    update_log.triggered.connect(show_update_log)
    window.iga_about_actions += (update_log,)
    about_action = help_menu.addAction("About IGA")
    about_action.triggered.connect(show_about)
    tour_action = help_menu.addAction("Browser tour")
    tour_action.triggered.connect(lambda: tour.open_tour(window))
    apply_theme(choice)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    window.resize(880, 620)
    if tor_worker_cancelled is not None:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    if tor_worker_cancelled is None:
        QTimer.singleShot(0, lambda: chrome.apply_native_frame(window))
    # Setup, when it is offered, has already been answered by this point, so the tour follows it.
    if first_launch and on_ready is None and not private_mode and address is None:
        QTimer.singleShot(1800, lambda: tour.open_tour(window) if QApplication.activeModalWidget() is None else None)
    if reopen_extensions and not private_mode:
        def open_restarted_manager(attempts=30):
            if view.session_ready():
                manage_extensions()
            elif attempts:
                QTimer.singleShot(100, lambda: open_restarted_manager(attempts - 1))

        QTimer.singleShot(0, open_restarted_manager)
    if on_ready:
        on_ready(app, window)
    result = app.exec()
    if on_ready is not None:
        lock.unlock()  # Disposable test profiles must not wait for Python's cyclic garbage collector.
    if temporary is not None:
        lock.unlock()
        temporary.cleanup()
    return result
