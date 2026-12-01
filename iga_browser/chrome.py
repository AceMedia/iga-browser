"""IGA's own title bar for the Windows desktop edition."""
import sys


def build_menu_bar(window):
    if sys.platform != "win32":
        return window.menuBar()
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenuBar, QPushButton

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
    menu = QMenuBar(header)
    menu.setNativeMenuBar(False)
    row.addWidget(menu)
    title = Caption("IGA BROWSER", header)
    title.setObjectName("igaCaptionTitle")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    row.addWidget(title, 1)
    for label, name, action in (("−", "Minimise", window.showMinimized),
                                ("□", "Maximise or restore", toggle_maximised),
                                ("×", "Close", window.close)):
        button = QPushButton(label, header)
        button.setFixedSize(34, 27)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.clicked.connect(action)
        row.addWidget(button)
    window.setMenuWidget(header)
    return menu
