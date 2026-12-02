"""IGA's desktop caption, tab strip and drop-down menus."""
import sys
from pathlib import Path

from .browser import CHROME_CONTROL_SIZE, CHROME_ICON_SIZE, ROW_HEIGHT
from .pixelicon import bitmap_icon


MENU_GLYPHS = {
    "Settings": ("..##..","######","##..##","##..##","######","..##.."),
    "Developer": ("..#..#..", ".#..#.#.", "#...#..#", ".#.#..#.", "..#..#.."),
    "WSL": ("########","#......#","#.#....#","#..#...#","#.#.##.#","########"),
    "Privacy": ("########","##....##","##....##",".##..##.","..####..","...##..."),
    "Help": (".####.","##..##","...##.","..##..","......","..##.."),
}

def apply_native_frame(window):
    """Ask Windows 11 to draw its frame around the custom title bar."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Margins(ctypes.Structure):
        _fields_ = [(side, ctypes.c_int) for side in ("left", "right", "top", "bottom")]

    dwm = ctypes.WinDLL("dwmapi")
    handle = wintypes.HWND(int(window.winId()))
    extend = dwm.DwmExtendFrameIntoClientArea
    extend.argtypes = (wintypes.HWND, ctypes.POINTER(Margins))
    extend(handle, ctypes.byref(Margins(1, 1, 1, 1)))
    set_attribute = dwm.DwmSetWindowAttribute
    set_attribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    for attribute, value in ((33, 2), (34, 0xFFFFFFFF)):  # rounded corners, system border colour
        raw = wintypes.DWORD(value)
        set_attribute(handle, attribute, ctypes.byref(raw), ctypes.sizeof(raw))


def build_menu_bar(window, browser_view):
    from PyQt6.QtCore import QSignalBlocker, QSize, Qt
    from PyQt6.QtGui import QColor, QPixmap
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QTabBar, QToolButton, QWidget

    custom_frame = sys.platform != "darwin"
    if custom_frame:
        window.setWindowFlag(Qt.WindowType.FramelessWindowHint)

    def toggle_maximised():
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()

    def caption_press(event):
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        handle = window.windowHandle()
        if handle is None or not handle.startSystemMove():
            return False
        event.accept()
        return True

    def caption_double_click(event):
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        toggle_maximised()
        event.accept()
        return True

    class Caption(QFrame):
        def mousePressEvent(self, event):
            if not caption_press(event):
                super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event):
            if not caption_double_click(event):
                super().mouseDoubleClickEvent(event)

    header = Caption(window)
    header.setObjectName("igaCaption")
    header.setFixedHeight(ROW_HEIGHT + 1)
    row = QHBoxLayout(header)
    row.setContentsMargins(0, 0, 0, 1)
    row.setSpacing(0)

    class MenuStrip(QWidget):
        def __init__(self, parent):
            super().__init__(parent)
            self.buttons = []
            self.row = QHBoxLayout(self)
            self.row.setContentsMargins(0, 0, 0, 0)
            self.row.setSpacing(0)

        def addMenu(self, name):
            button = QToolButton(self)
            button.setObjectName("igaMenuButton")
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setIconSize(QSize(CHROME_ICON_SIZE, CHROME_ICON_SIZE))
            button.setFixedSize(*CHROME_CONTROL_SIZE)
            menu = QMenu(name, button)
            button.setMenu(menu)
            self.row.addWidget(button)
            self.buttons.append((button, name))
            return menu

        def recolour(self, accent):
            for button, name in self.buttons:
                button.setIcon(bitmap_icon(MENU_GLYPHS[name], QColor(accent), scale=2))

    menu = MenuStrip(header)
    title = QLabel(header)
    title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    title.setAccessibleName("IGA")
    title.setObjectName("igaCaptionTitle")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    logo = QPixmap(str(Path(__file__).resolve().parent / "art" / "iga-icon.png"))
    if logo.isNull():
        title.setText("IGA")
    else:
        title.setPixmap(logo.scaledToHeight(CHROME_ICON_SIZE, Qt.TransformationMode.FastTransformation))
    title.setFixedSize(*CHROME_CONTROL_SIZE)
    row.addWidget(title)
    row.addWidget(menu)

    class CaptionTabs(QTabBar):
        def minimumSizeHint(self):
            return QSize(0, super().minimumSizeHint().height())

        def mousePressEvent(self, event):
            if self.tabAt(event.position().toPoint()) >= 0 or not caption_press(event):
                super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event):
            if self.tabAt(event.position().toPoint()) >= 0 or not caption_double_click(event):
                super().mouseDoubleClickEvent(event)

    tabs = CaptionTabs(header)
    tabs.setObjectName("igaCaptionTabs")
    tabs.setAccessibleName("Open pages")
    tabs.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    tabs.setFixedHeight(ROW_HEIGHT)
    tabs.setDrawBase(False)
    tabs.setExpanding(False)
    tabs.setElideMode(Qt.TextElideMode.ElideRight)
    tabs.setUsesScrollButtons(True)
    new_tab = QPushButton("+", header)
    new_tab.setObjectName("igaWindowButton")
    new_tab.setFixedSize(*CHROME_CONTROL_SIZE)
    new_tab.setAccessibleName("New tab")
    new_tab.setToolTip("New tab (Ctrl+T)")
    new_tab.clicked.connect(lambda: browser_view.key_act("new"))
    row.addWidget(new_tab)
    row.addWidget(tabs, 1)

    close_side = QTabBar.ButtonPosition.RightSide

    def close_tab(button):
        for index in range(tabs.count()):
            if tabs.tabButton(index, close_side) is button:
                browser_view.close_caption_tab(index)
                break

    def sync_tabs(titles, selected):
        with QSignalBlocker(tabs):
            while tabs.count() > len(titles):
                tabs.removeTab(tabs.count() - 1)
            for index, title in enumerate(titles):
                if index >= tabs.count():
                    tabs.addTab(title)
                    close = QToolButton(tabs)
                    close.setObjectName("igaTabClose")
                    close.setText("×")
                    close.setFixedSize(17, 18)
                    close.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                    close.clicked.connect(lambda _checked=False, button=close: close_tab(button))
                    tabs.setTabButton(index, close_side, close)
                else:
                    if tabs.tabText(index) != title:
                        tabs.setTabText(index, title)
                close = tabs.tabButton(index, close_side)
                close.setAccessibleName(f"Close {title}")
                close.setToolTip(f"Close {title}")
                tabs.setTabToolTip(index, title)
            tabs.setCurrentIndex(selected)

    def open_tab_menu(position):
        index = tabs.tabAt(position)
        actions = browser_view.caption_tab_actions(index)
        if actions:
            popup = QMenu(tabs)
            for label, callback, enabled in actions:
                action = popup.addAction(label)
                action.triggered.connect(lambda _checked=False, callback=callback: callback())
                action.setEnabled(enabled)
            popup.aboutToHide.connect(popup.deleteLater)
            popup.popup(tabs.mapToGlobal(position))

    tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    tabs.customContextMenuRequested.connect(open_tab_menu)
    window.uses_caption_tabs = True
    browser_view.caption_tabs_changed.connect(sync_tabs)
    tabs.currentChanged.connect(lambda index: browser_view.select_caption_tab(index))
    window.recolour_caption = menu.recolour
    for label, name, action in (("−", "Minimise", window.showMinimized),
                                ("□", "Maximise or restore", toggle_maximised),
                                ("×", "Close", window.close)):
        if not custom_frame:
            break
        button = QPushButton(label, header)
        button.setObjectName("igaWindowButton")
        button.setFixedSize(*CHROME_CONTROL_SIZE)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.clicked.connect(action)
        row.addWidget(button)
    window.setMenuWidget(header)
    return menu
