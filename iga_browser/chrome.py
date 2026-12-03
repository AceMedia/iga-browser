"""IGA's desktop caption, tab strip and drop-down menus."""
import sys

from .browser import CHROME_CONTROL_SIZE, CHROME_ICON_SIZE, ROW_HEIGHT
from .pixelicon import bitmap_icon, bitmap_image


MENU_GLYPHS = {
    "Settings": ("..#..#..", ".######.", "########", ".##..##.", ".##..##.", "########", ".######.", "..#..#.."),
    "Developer": ("..#..#..", ".#..#.#.", "#...#..#", ".#.#..#.", "..#..#.."),
    "WSL": ("########","#......#","#.#....#","#..#...#","#.#.##.#","########"),
    "Privacy": ("########","##....##","##....##",".##..##.","..####..","...##..."),
    "Help": (".####.","##..##","...##.","..##..","......","..##.."),
}

GLOBE = ("..####..", ".#.#..#.", "##.#..##", "########",
         "##..#.##", "##..#.##", ".#..#.#.", "..####..")


def show_notice(window, text, tooltip):
    from PyQt6.QtCore import QPoint
    tooltip.showText(window.mapToGlobal(QPoint(12, max(0, window.height() - 44))), text, window, msecShowTime=4500)


def install_edge_resize(window):
    """Hit targets overlay the page without reserving any layout space."""
    if sys.platform == "darwin":
        return
    from PyQt6.QtCore import QEvent, QObject, Qt
    from PyQt6.QtWidgets import QWidget

    class Grip(QWidget):
        def mousePressEvent(self, event):
            handle = window.windowHandle()
            if (event.button() == Qt.MouseButton.LeftButton and handle is not None
                    and handle.startSystemResize(self.edges)):
                event.accept()
            else:
                super().mousePressEvent(event)

    class GripLayout(QObject):
        def __init__(self):
            super().__init__(window)
            self.grips = []
            for vertical in (-1, 0, 1):
                for horizontal in (-1, 0, 1):
                    if not (vertical or horizontal):
                        continue
                    grip = Grip(window)
                    grip.setObjectName("igaResizeGrip")
                    grip.edges = Qt.Edge(0)
                    if horizontal:
                        grip.edges |= Qt.Edge.LeftEdge if horizontal < 0 else Qt.Edge.RightEdge
                    if vertical:
                        grip.edges |= Qt.Edge.TopEdge if vertical < 0 else Qt.Edge.BottomEdge
                    if vertical and horizontal:
                        cursor = Qt.CursorShape.SizeBDiagCursor if vertical == horizontal else Qt.CursorShape.SizeFDiagCursor
                    else:
                        cursor = Qt.CursorShape.SizeVerCursor if vertical else Qt.CursorShape.SizeHorCursor
                    grip.setCursor(cursor)
                    self.grips.append((horizontal, vertical, grip))
            window.installEventFilter(self)
            self.layout()

        def layout(self):
            edge = 6
            corner = 12
            width, height = window.width(), window.height()
            show = not (window.isMaximized() or window.isFullScreen())
            for h, v, grip in self.grips:
                thickness = corner if h and v else edge
                x = 0 if h < 0 else width - thickness if h > 0 else corner
                y = 0 if v < 0 else height - thickness if v > 0 else corner
                grip.setGeometry(x, y, thickness if h else width - 2 * corner,
                                 thickness if v else height - 2 * corner)
                grip.setVisible(show)
                grip.raise_()

        def eventFilter(self, watched, event):
            if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.WindowStateChange):
                self.layout()
            return False

    window.resize_grips = GripLayout()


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
    from PyQt6.QtCore import QSignalBlocker, QSize, Qt, QTimer
    from PyQt6.QtGui import QColor, QPainter, QPixmap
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
        def resizeEvent(self, event):
            super().resizeEvent(event)
            line.setGeometry(0, self.height() - 1, self.width(), 1)

        def mousePressEvent(self, event):
            if not caption_press(event):
                super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event):
            if not caption_double_click(event):
                super().mouseDoubleClickEvent(event)

    class ProgressLine(QFrame):
        def paintEvent(self, event):
            from PyQt6.QtGui import QPainter
            current = transfers.get("update") or transfers.get("downloads")
            if current is None:
                return
            received, total = current
            painter = QPainter(self)
            if total > 0:
                painter.fillRect(0, 0, round(self.width() * min(1, received / total)), 1, progress_colour)
            else:
                width = max(1, self.width() // 5)
                x = (pulse * 9) % (self.width() + width) - width
                painter.fillRect(x, 0, width, 1, progress_colour)

    header = Caption(window)
    header.setObjectName("igaCaption")
    transfers = {}
    progress_colour = QColor("#ff799e")
    pulse = 0
    line = ProgressLine(header)
    line.setObjectName("igaTransferProgress")
    line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    line.hide()
    phase = QTimer(header)
    phase.setInterval(45)

    def animate():
        nonlocal pulse
        pulse += 1
        line.update()

    phase.timeout.connect(animate)

    def set_transfer(source, received=None, total=0):
        if received is None:
            transfers.pop(source, None)
        else:
            transfers[source] = (received, total)
        current = transfers.get("update") or transfers.get("downloads")
        line.setGeometry(0, header.height() - 1, header.width(), 1)
        line.setVisible(current is not None)
        line.setToolTip("" if current is None else
                        (f"Transfer · {min(100, current[0] * 100 // current[1])}%" if current[1] > 0
                         else "Transfer in progress · size unknown"))
        line.raise_()
        if current is not None and current[1] <= 0:
            if not phase.isActive():
                phase.start()
        else:
            phase.stop()
        line.update()

    window.set_transfer_progress = set_transfer

    def complete_transfer(source):
        set_transfer(source, 1, 1)
        completed = transfers[source]

        def clear():
            if transfers.get(source) is completed:
                set_transfer(source)

        QTimer.singleShot(550, clear)

    window.complete_transfer_progress = complete_transfer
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
    class Globe(QLabel):
        def paintEvent(self, event):
            super().paintEvent(event)
            painter = QPainter(self)
            painter.fillRect(self.width() - 1, 0, 1, self.height(), QColor(window.caption_divider))

    title = Globe(header)
    title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    title.setAccessibleName("IGA")
    title.setObjectName("igaCaptionTitle")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)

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
    private = QPushButton("Tor" if window.tor_mode else "Private" if window.private_mode else "Private…", header)
    private.setObjectName("igaPrivateButton")
    private.setFixedHeight(ROW_HEIGHT)
    private.setCheckable(window.private_mode)
    private.setChecked(window.private_mode)
    private.setToolTip("Return to the regular window" if window.private_mode else "Open a private window")
    private.clicked.connect(lambda: window.toggle_private())
    row.addWidget(private)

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
    def recolour_caption(accent):
        nonlocal progress_colour
        progress_colour = QColor(accent)
        line.update()
        menu.recolour(accent)
        if title.accessibleName() == "IGA":
            title.setPixmap(QPixmap.fromImage(bitmap_image(GLOBE, QColor(accent), scale=2)))

    window.recolour_caption = recolour_caption
    window.caption_globe = title
    window.caption_tabs = tabs
    for label, name, action in (("−", "Minimise", window.showMinimized),
                                ("□", "Maximise or restore", toggle_maximised),
                                ("×", "Close", window.close)):
        if not custom_frame:
            break
        button = QPushButton(label, header)
        button.setObjectName("igaMinimiseButton" if name == "Minimise" else "igaWindowButton")
        button.setFixedSize(*CHROME_CONTROL_SIZE)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.clicked.connect(action)
        row.addWidget(button)
    window.setMenuWidget(header)
    return menu
