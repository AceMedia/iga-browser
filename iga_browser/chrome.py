"""IGA's own title bar for the Windows desktop edition."""
import sys
from pathlib import Path

from .pixelicon import bitmap_icon


MENU_GLYPHS = {
    "Settings": ("..##..","######","##..##","##..##","######","..##.."),
    "Developer": ("..#..#..", ".#..#.#.", "#...#..#", ".#.#..#.", "..#..#.."),
    "WSL": ("########","#......#","#.#....#","#..#...#","#.#.##.#","########"),
    "Privacy": ("########","##....##","##....##",".##..##.","..####..","...##..."),
    "Help": (".####.","##..##","...##.","..##..","......","..##.."),
}


def build_menu_bar(window, browser_view):
    if sys.platform != "win32":
        return window.menuBar()
    from PyQt6.QtCore import QSignalBlocker, QSize, Qt
    from PyQt6.QtGui import QColor, QPixmap
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QTabBar, QToolButton, QWidget

    window.setWindowFlag(Qt.WindowType.FramelessWindowHint)

    def toggle_maximised():
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()

    class Caption(QLabel):
        def mousePressEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                handle = window.windowHandle()
                if handle is not None:
                    handle.startSystemMove()
            super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                toggle_maximised()
            super().mouseDoubleClickEvent(event)

    header = QFrame(window)
    header.setObjectName("igaCaption")
    row = QHBoxLayout(header)
    row.setContentsMargins(9, 3, 4, 4)
    class MenuStrip(QWidget):
        def __init__(self, parent):
            super().__init__(parent)
            self.buttons = []
            self.row = QHBoxLayout(self)
            self.row.setContentsMargins(0, 0, 0, 0)
            self.row.setSpacing(5)

        def addMenu(self, name):
            button = QToolButton(self)
            button.setObjectName("igaMenuButton")
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setIconSize(QSize(16, 16))
            button.setFixedSize(30, 28)
            menu = QMenu(name, button)
            button.setMenu(menu)
            self.row.addWidget(button)
            self.buttons.append((button, name))
            return menu

        def recolour(self, accent):
            for button, name in self.buttons:
                button.setIcon(bitmap_icon(MENU_GLYPHS[name], QColor(accent), scale=2))

    menu = MenuStrip(header)
    title = Caption(header)
    title.setAccessibleName("IGA")
    title.setObjectName("igaCaptionTitle")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    logo = QPixmap(str(Path(__file__).resolve().parent / "art" / "iga-icon.png"))
    if logo.isNull():
        title.setText("IGA")
    else:
        title.setPixmap(logo.scaledToHeight(24, Qt.TransformationMode.FastTransformation))
    title.setFixedWidth(30)
    row.addWidget(title)
    row.addWidget(menu)

    class CaptionTabs(QTabBar):
        def minimumSizeHint(self):
            return QSize(0, super().minimumSizeHint().height())

    tabs = CaptionTabs(header)
    tabs.setObjectName("igaCaptionTabs")
    tabs.setAccessibleName("Open pages")
    tabs.setDrawBase(False)
    tabs.setExpanding(False)
    tabs.setElideMode(Qt.TextElideMode.ElideRight)
    tabs.setUsesScrollButtons(True)
    new_tab = QPushButton("+", header)
    new_tab.setObjectName("igaWindowButton")
    new_tab.setFixedSize(30, 28)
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
                    tabs.setTabText(index, title)
                close = tabs.tabButton(index, close_side)
                close.setAccessibleName(f"Close {title}")
                close.setToolTip(f"Close {title}")
                tabs.setTabToolTip(index, title)
            tabs.setCurrentIndex(selected)

    window.uses_caption_tabs = True
    browser_view.caption_tabs_changed.connect(sync_tabs)
    tabs.currentChanged.connect(lambda index: browser_view.select_caption_tab(index))
    window.recolour_caption = menu.recolour
    for label, name, action in (("−", "Minimise", window.showMinimized),
                                ("□", "Maximise or restore", toggle_maximised),
                                ("×", "Close", window.close)):
        button = QPushButton(label, header)
        button.setObjectName("igaWindowButton")
        button.setFixedSize(32, 28)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.clicked.connect(action)
        row.addWidget(button)
    window.setMenuWidget(header)
    return menu
