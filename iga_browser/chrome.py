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


def build_menu_bar(window):
    if sys.platform != "win32":
        return window.menuBar()
    from PyQt6.QtCore import QSize, Qt
    from PyQt6.QtGui import QColor, QPixmap
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QWidget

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
    row.addWidget(menu)
    title = Caption(header)
    title.setAccessibleName("IGA")
    title.setObjectName("igaCaptionTitle")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    logo = QPixmap(str(Path(__file__).resolve().parent / "art" / "iga-icon.png"))
    if logo.isNull():
        title.setText("IGA")
    else:
        title.setPixmap(logo.scaledToHeight(24, Qt.TransformationMode.FastTransformation))
    row.addWidget(title, 1)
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
