"""IGA's desktop caption, tab strip and drop-down menus."""
import sys

from . import dialogs

from .browser import CHROME_CONTROL_SIZE, CHROME_ICON_SIZE, ROW_HEIGHT
from .pixelicon import bitmap_icon, bitmap_image


MENU_GLYPHS = {
    "Settings": ("......####......", "......####......", "..###.####.###..", "..############..",
                 "...###....###...", "..###......###..", "####........####", "####........####",
                 "####........####", "####........####", "..###......###..", "...###....###...",
                 "..############..", "..###.####.###..", "......####......", "......####......"),
    "Developer": ("................", "................", ".........##.....", ".........##.....",
                  "....##..##.##...", "...##...##..##..", "..##....##...##.", ".##....##.....##",
                  ".##....##.....##", "..##...##....##.", "...##..##...##..", "....##.##..##...",
                  "......##........", "......##........", "................", "................"),
    "WSL": ("........", ".#......", "..#.....", "...#....", "..#.....", ".#..###.", "....###.", "........"),
    "Privacy": ("########","##....##","##....##",".##..##.","..####..","...##..."),
    "Help": (".####.","##..##","...##.","..##..","......","..##.."),
}

TOR_GLYPH = ("...#....", "...##...", "..####..", ".##..##.",
             "##.##.##", "##.##.##", ".##..##.", "..####..")

TERMINAL_GLYPH = (
    "........", ".#......", "..#.....", "...#....",
    "..#.....", ".#..###.", "....###.", "........",
)

PLUS_GLYPH = (
    "...##...", "...##...", "...##...", "########",
    "########", "...##...", "...##...", "...##...",
)

MEDIA_PLAY = (".#....", ".###..", ".####.", ".####.", ".###..", ".#....")
MEDIA_PAUSE = ("......", ".#..#.", ".#..#.", ".#..#.", ".#..#.", "......")

DOWNLOAD_GLYPH = (
    "...##...", "...##...", "...##...", "#..##..#",
    ".#.##.#.", "..####..", "...##...", ".######.",
)

GLOBE = (
    ".....++++++.....",
    "...++..++..++...",
    "..+...+..+...+..",
    ".+...+....+...+.",
    ".+.##.#..#.##.+.",
    "+....##..##....+",
    "+..##.####.##..+",
    "+++.########.+++",
    "+++#.######.#+++",
    "+...##.##.##...+",
    "+..#..####..#..+",
    ".+.#.+.##.+.#.+.",
    ".+...+....+...+.",
    "..+...+..+...+..",
    "...++..++..++...",
    ".....++++++.....",
)


def show_notice(window, text, tooltip):
    from PyQt6.QtCore import QPoint
    tooltip.showText(window.mapToGlobal(QPoint(12, max(0, window.height() - 44))), text, window, msecShowTime=4500)


def install_edge_resize(window):
    """Hit targets overlay the page without reserving any layout space."""
    if sys.platform == "darwin":
        return
    from PyQt6.QtCore import QEvent, QObject, QRect, Qt, QTimer
    from PyQt6.QtWidgets import QWidget

    class Grip(QWidget):
        def __init__(self, parent, horizontal, vertical):
            super().__init__(parent)
            self.horizontal = horizontal
            self.vertical = vertical
            self.resize_origin = None
            self.resize_position = None
            self.resize_timer = QTimer(self, interval=16, singleShot=True)
            self.resize_timer.timeout.connect(self.apply_resize)

        def mousePressEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                    self.resize_origin = (event.globalPosition(), window.geometry())
                    event.accept()
                    return
                handle = window.windowHandle()
                if handle is not None and handle.startSystemResize(self.edges):
                    event.accept()
                    return
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            if self.resize_origin is None:
                super().mouseMoveEvent(event)
                return
            self.resize_position = event.globalPosition()
            if not self.resize_timer.isActive():
                self.resize_timer.start()
            event.accept()

        def mouseReleaseEvent(self, event):
            if self.resize_origin is None or event.button() != Qt.MouseButton.LeftButton:
                super().mouseReleaseEvent(event)
                return
            self.resize_timer.stop()
            self.resize_position = event.globalPosition()
            self.apply_resize()
            self.resize_origin = None
            event.accept()

        def apply_resize(self):
            origin, rect = self.resize_origin
            delta = self.resize_position - origin
            width = max(window.minimumWidth(), min(window.maximumWidth(),
                        rect.width() + 2 * round(delta.x() * self.horizontal)))
            height = max(window.minimumHeight(), min(window.maximumHeight(),
                         rect.height() + 2 * round(delta.y() * self.vertical)))
            window.setGeometry(QRect(rect.x() + (rect.width() - width) // 2,
                                     rect.y() + (rect.height() - height) // 2, width, height))

    class GripLayout(QObject):
        def __init__(self):
            super().__init__(window)
            self.grips = []
            for vertical in (-1, 0, 1):
                for horizontal in (-1, 0, 1):
                    if not (vertical or horizontal):
                        continue
                    grip = Grip(window, horizontal, vertical)
                    grip.setObjectName("igaResizeGrip")
                    grip.edges = Qt.Edge(0)
                    if horizontal:
                        grip.edges |= Qt.Edge.LeftEdge if horizontal < 0 else Qt.Edge.RightEdge
                    if vertical:
                        grip.edges |= Qt.Edge.TopEdge if vertical < 0 else Qt.Edge.BottomEdge
                    if vertical and horizontal:
                        cursor = Qt.CursorShape.SizeFDiagCursor if vertical == horizontal else Qt.CursorShape.SizeBDiagCursor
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
    from html import escape

    from PyQt6.QtCore import QEvent, QMimeData, QPoint, QSignalBlocker, QSize, Qt, QTimer
    from PyQt6.QtGui import QColor, QDrag, QIcon, QPainter, QPixmap
    from PyQt6.QtWidgets import (QApplication, QDockWidget, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                                 QMenu, QPushButton, QSizePolicy, QTabBar, QToolButton, QToolTip, QVBoxLayout, QWidget)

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

    highlight = None
    class Caption(QFrame):
        def resizeEvent(self, event):
            super().resizeEvent(event)
            line.setGeometry(0, self.height() - 1, self.width(), 1)
            if highlight is not None:
                highlight.setGeometry(0, 0, self.width(), 2)
                highlight.raise_()

        def mousePressEvent(self, event):
            if not caption_press(event):
                super().mousePressEvent(event)

        def mouseDoubleClickEvent(self, event):
            if not caption_double_click(event):
                super().mouseDoubleClickEvent(event)

    def current_transfer():
        if not transfers:
            return None
        received = sum(value[0] for value in transfers.values())
        total = sum(value[1] for value in transfers.values()) if all(value[1] > 0 for value in transfers.values()) else 0
        return received, total

    class ProgressLine(QFrame):
        def paintEvent(self, event):
            from PyQt6.QtGui import QPainter
            current = current_transfer()
            if current is None:
                return
            received, total = current
            painter = QPainter(self)
            if total > 0:
                painter.fillRect(0, 0, round(self.width() * min(1, received / total)), 1, progress_colour)
            else:
                width = max(1, self.width() // 5)
                x = 0 if getattr(window, "reduce_motion", False) else (pulse * 9) % (self.width() + width) - width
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
    class HeaderHighlight(QWidget):
        def paintEvent(self, event):
            painter = QPainter(self)
            painter.fillRect(0, 0, self.width(), 1, QColor(255, 255, 255, 30))
            painter.fillRect(0, 1, self.width(), 1, QColor(255, 255, 255, 12))

    highlight = HeaderHighlight(header)
    highlight.setObjectName("igaHeaderHighlight")
    highlight.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    highlight.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    highlight.setGeometry(0, 0, header.width(), 2)
    highlight.show()
    highlight.raise_()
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
        current = current_transfer()
        line.setGeometry(0, header.height() - 1, header.width(), 1)
        line.setVisible(current is not None)
        line.setToolTip("" if current is None else
                        (f"Transfer · {min(100, current[0] * 100 // current[1])}%" if current[1] > 0
                         else "Transfer in progress · size unknown"))
        line.raise_()
        if current is not None:
            got, size = current
            if size > 0:
                transfer_label.setText(f"{min(100, got * 100 // size)}% · {got / 1e6:.1f} / {size / 1e6:.1f} MB")
            else:
                transfer_label.setText(f"{got / 1e6:.1f} MB · size unknown")
            transfer_label.setToolTip("Combined update and active file downloads")
        transfer_label.setVisible(current is not None)
        if current is not None and current[1] <= 0 and not getattr(window, "reduce_motion", False):
            if not phase.isActive():
                phase.start()
        else:
            phase.stop()
        line.update()

    def set_reduce_motion(reduced):
        window.reduce_motion = reduced
        current = current_transfer()
        if not reduced and current is not None and current[1] <= 0:
            phase.start()
        else:
            phase.stop()
        line.update()

    window.set_reduce_motion = set_reduce_motion
    window.set_transfer_progress = set_transfer

    def complete_transfer(source):
        got, total = transfers.get(source, (0, 0))
        set_transfer(source, total or got, total or got)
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
            if name == "Settings":
                window.settings_menu = menu
                button.hide()
            return menu

        def recolour(self, accent):
            for button, name in self.buttons:
                glyph = MENU_GLYPHS[name]
                button.setIcon(bitmap_icon(glyph, QColor(accent), scale=1 if len(glyph) == 16 else 2))

    menu = MenuStrip(header)
    class Globe(QPushButton):
        def __init__(self, parent):
            super().__init__(parent)
            self.logo = QPixmap()
            self.progress = 0.0
            self.hovering = False
            self.animation = QTimer(self)
            self.animation.setInterval(16)
            self.animation.timeout.connect(self.animate)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Settings")
            self.clicked.connect(self.open_settings)

        def set_logo(self, pixmap):
            self.logo = pixmap
            self.update()

        def animate(self):
            target = 1.0 if self.hovering else 0.0
            self.progress = target if getattr(window, "reduce_motion", False) else max(0.0, min(1.0, self.progress + (0.2 if self.hovering else -0.2)))
            self.update()
            if self.progress == target:
                self.animation.stop()

        def enterEvent(self, event):
            self.hovering = True
            self.animation.start()
            super().enterEvent(event)

        def leaveEvent(self, event):
            self.hovering = False
            self.animation.start()
            super().leaveEvent(event)

        def paintEvent(self, event):
            painter = QPainter(self)
            pixmap = self.logo
            if not pixmap.isNull():
                painter.setOpacity(1.0 - self.progress)
                painter.drawPixmap((self.width() - pixmap.width()) // 2, (self.height() - pixmap.height()) // 2, pixmap)
            painter.setOpacity(self.progress)
            gear = QPixmap.fromImage(bitmap_image(MENU_GLYPHS["Settings"], QColor(window.caption_accent)))
            painter.drawPixmap((self.width() - gear.width()) // 2, (self.height() - gear.height()) // 2, gear)
            painter.setOpacity(1.0)
            painter.fillRect(self.width() - 1, 0, 1, self.height(), QColor(window.caption_divider))

        def open_settings(self):
            target = getattr(window, "settings_menu", None)
            if target is not None:
                target.popup(self.mapToGlobal(self.rect().bottomLeft()))

        def keyPressEvent(self, event):
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.click()
                event.accept()
            else:
                super().keyPressEvent(event)

    title = Globe(header)
    title.setAccessibleName("Settings")
    title.setObjectName("igaCaptionTitle")

    title.setFixedSize(*CHROME_CONTROL_SIZE)
    row.addWidget(title)
    row.addWidget(menu)

    class GroupHandle(QPushButton):
        def __init__(self, group, parent):
            super().__init__(group.name, parent)
            self.group_key = group.key
            self.origin = None
            self.setAccessibleName(f"Drag group {group.name}")
            self.setToolTip(f"Drag group {group.name}")
            self.setStyleSheet(f"background: transparent; border: 0; border-bottom: 1px solid {group.colour}; padding: 0 3px;")

        def mousePressEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                self.origin = event.position().toPoint()
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            if (self.origin is not None and event.buttons() & Qt.MouseButton.LeftButton and
                    (event.position().toPoint() - self.origin).manhattanLength() >= QApplication.startDragDistance()):
                self.origin = None
                drag = QDrag(self)
                data = QMimeData()
                data.setData("application/x-iga-tab-group", self.group_key.encode("ascii"))
                drag.setMimeData(data)
                drag.exec(Qt.DropAction.MoveAction)
                return
            super().mouseMoveEvent(event)

        def mouseReleaseEvent(self, event):
            self.origin = None
            super().mouseReleaseEvent(event)

    def local_group_drag(event):
        source = event.source()
        return (isinstance(source, GroupHandle) and source.window() is window and
                event.mimeData().hasFormat("application/x-iga-tab-group"))
    def paint_media_bands(painter, rect, bands):
        if len(bands) != 8:
            return
        cell = rect.width() / 8
        for index, level in enumerate(bands):
            width = max(0, round((cell - 1) * level / 255))
            if width:
                painter.fillRect(round(rect.x() + index * cell), rect.bottom() - 2, width, 2, progress_colour)

    def show_tab_tip(widget, index, event):
        if not 0 <= index < tabs.count():
            return False
        heading = escape(tabs.accessibleTabName(index))
        details = browser_view.caption_status(index)
        body = "<br>".join(escape(text) for text in details)
        anchor = widget.tabRect(index) if widget is tabs else widget.rect()
        QToolTip.showText(event.globalPos(), f"<b>{heading}</b>" + (f"<br>{body}" if body else ""), widget, anchor)
        return True

    class CaptionTabs(QTabBar):
        def event(self, event):
            if event.type() == QEvent.Type.ToolTip and show_tab_tip(self, self.tabAt(event.pos()), event):
                return True
            return super().event(event)

        def minimumSizeHint(self):
            return QSize(0, super().minimumSizeHint().height())

        def tabSizeHint(self, index):
            size = super().tabSizeHint(index)
            groups = getattr(browser_view, "caption_groups", lambda: ())()
            group = groups[index] if index < len(groups) else None
            previous = groups[index - 1] if 0 < index < len(groups) else None
            if group is not None and (previous is None or previous.key != group.key):
                size.setWidth(max(size.width(), 105 + min(120, self.fontMetrics().horizontalAdvance(group.name))))
            media = browser_view.caption_media()
            if index < len(media) and media[index]:
                size.setWidth(max(195, min(240, size.width() + 70)))
            return size

        def paintEvent(self, event):
            super().paintEvent(event)
            painter = QPainter(self)
            groups = getattr(browser_view, "caption_groups", lambda: ())()
            for index in range(self.count()):
                rect = self.tabRect(index)
                if window.tor_mode or self.tabData(index) == "tor":
                    painter.fillRect(rect.x(), rect.y(), rect.width(), 1, QColor("#a775df"))
                if not window.tor_mode and index < len(groups) and groups[index] is not None:
                    painter.fillRect(rect.x(), rect.y(), rect.width(), 1, QColor(groups[index].colour))
                media = browser_view.caption_media()
                if index < len(media) and media[index]:
                    paint_media_bands(painter, rect, media[index].get("bands", ()))

        def mousePressEvent(self, event):
            index = self.tabAt(event.position().toPoint())
            ids = browser_view.caption_tab_ids()
            self.drag_tab_id = ids[index] if 0 <= index < len(ids) else None
            if index >= 0 or not caption_press(event):
                super().mousePressEvent(event)

        def mouseReleaseEvent(self, event):
            super().mouseReleaseEvent(event)
            self.drag_tab_id = None

        def mouseDoubleClickEvent(self, event):
            if self.tabAt(event.position().toPoint()) >= 0 or not caption_double_click(event):
                super().mouseDoubleClickEvent(event)

        def dragEnterEvent(self, event):
            if local_group_drag(event):
                event.acceptProposedAction()
            else:
                super().dragEnterEvent(event)

        def dragMoveEvent(self, event):
            if local_group_drag(event):
                event.acceptProposedAction()
            else:
                super().dragMoveEvent(event)

        def dropEvent(self, event):
            if not local_group_drag(event):
                return super().dropEvent(event)
            target = self.tabAt(event.position().toPoint())
            target = len(web_titles) if target < 0 else min(target, len(web_titles))
            key = event.source().group_key
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: browser_view.move_caption_group(key, target))

    tabs = CaptionTabs(header)
    tabs.setObjectName("igaCaptionTabs")
    tabs.setAccessibleName("Open pages")
    tabs.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    tabs.setIconSize(QSize(15, 15))
    tabs.setFixedHeight(ROW_HEIGHT)
    tabs.setDrawBase(False)
    tabs.setExpanding(False)
    tabs.setMovable(True)
    tabs.setAcceptDrops(True)
    tabs.setElideMode(Qt.TextElideMode.ElideRight)
    tabs.setUsesScrollButtons(True)
    new_tab = QPushButton(header)
    new_tab.setIconSize(QSize(CHROME_ICON_SIZE, CHROME_ICON_SIZE))
    new_tab.setObjectName("igaWindowButton")
    new_tab.setFixedSize(*CHROME_CONTROL_SIZE)
    new_tab.setAccessibleName("New tab")
    new_tab.setToolTip("New tab (Ctrl+T)")
    def open_web_tab():
        window.select_auxiliary(-1)
        browser_view.key_act("new")

    new_tab.clicked.connect(open_web_tab)
    new_tab.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def new_tab_menu(position):
        callback = getattr(window, "open_extension_tab", None)
        if callback is not None:
            menu = QMenu(new_tab)
            menu.addAction("New tab", open_web_tab)
            menu.addAction("New extension tab", callback)
            menu.aboutToHide.connect(menu.deleteLater)
            menu.popup(new_tab.mapToGlobal(position))

    new_tab.customContextMenuRequested.connect(new_tab_menu)
    row.addWidget(tabs)
    private = QPushButton(header)
    private.setObjectName("igaPrivateButton")
    private.setFixedSize(*CHROME_CONTROL_SIZE)
    private.setIconSize(QSize(CHROME_ICON_SIZE, CHROME_ICON_SIZE))
    private.setCheckable(window.private_mode)
    private.setChecked(window.private_mode)
    private.setAccessibleName("Return to regular window" if window.private_mode else "New private tab")
    private.setToolTip("Return to the regular window" if window.private_mode else
                       "New private tab · right-click for privacy and Tor options")
    window.privacy_menu = QMenu("Privacy", private)
    private.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    private.customContextMenuRequested.connect(lambda pos: window.privacy_menu.popup(private.mapToGlobal(pos)))
    private.clicked.connect(lambda: window.toggle_private() if window.private_mode else
                            getattr(browser_view, "open_private_tab", lambda: window.say("IGA is still starting."))())
    tab_controls = QWidget(header)
    tab_controls.setFixedSize(CHROME_CONTROL_SIZE[0] * 2, CHROME_CONTROL_SIZE[1])
    tab_controls_layout = QHBoxLayout(tab_controls)
    tab_controls_layout.setContentsMargins(0, 0, 0, 0)
    tab_controls_layout.setSpacing(0)
    tab_controls_layout.addWidget(new_tab)
    tab_controls_layout.addWidget(private)
    row.addWidget(tab_controls)
    row.addStretch(1)

    sidebar = QDockWidget("Tabs", window)
    sidebar.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
    sidebar.setTitleBarWidget(QWidget(sidebar))
    sidebar.setMinimumWidth(184)
    sidebar.setMaximumWidth(260)
    side_content = QWidget(sidebar)
    side_layout = QVBoxLayout(side_content)
    side_layout.setContentsMargins(0, 0, 0, 0)
    side_layout.setSpacing(0)
    class GroupSidebar(QListWidget):
        def dragEnterEvent(self, event):
            if local_group_drag(event):
                event.acceptProposedAction()
            else:
                super().dragEnterEvent(event)

        def dragMoveEvent(self, event):
            if local_group_drag(event):
                event.acceptProposedAction()
            else:
                super().dragMoveEvent(event)

        def dropEvent(self, event):
            if not local_group_drag(event):
                return super().dropEvent(event)
            target = self.indexAt(event.position().toPoint()).row()
            target = len(web_titles) if target < 0 else min(target, len(web_titles))
            key = event.source().group_key
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: browser_view.move_caption_group(key, target))

    side_tabs = GroupSidebar(side_content)
    side_tabs.setAcceptDrops(True)
    side_tabs.setObjectName("igaSideTabs")
    side_tabs.setAccessibleName("Open tabs")
    side_layout.addWidget(side_tabs)
    sidebar.setWidget(side_content)
    window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, sidebar)
    sidebar.hide()

    def place_tabs(location):
        moving_to_side = location in ("left", "right")
        if moving_to_side:
            area = Qt.DockWidgetArea.LeftDockWidgetArea if location == "left" else Qt.DockWidgetArea.RightDockWidgetArea
            window.addDockWidget(area, sidebar)
            side_layout.addWidget(tab_controls)
        else:
            row.insertWidget(row.indexOf(tabs) + 1, tab_controls)
        tab_controls.show()
        tabs.setVisible(not moving_to_side)
        sidebar.setVisible(moving_to_side)

    window.place_tabs = place_tabs
    class TransferLabel(QLabel):
        def paintEvent(self, event):
            super().paintEvent(event)
            painter = QPainter(self)
            painter.fillRect(0, 0, 1, self.height(), QColor(window.caption_divider))
            image = bitmap_image(DOWNLOAD_GLYPH, progress_colour, scale=2)
            painter.drawImage(8, (self.height() - image.height()) // 2, image)

    transfer_label = TransferLabel(header)
    transfer_label.setObjectName("igaTransferLabel")
    transfer_label.setFixedWidth(176)
    transfer_label.setContentsMargins(22, 0, 0, 0)
    transfer_label.setAccessibleName("Download and update progress")
    transfer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    transfer_label.hide()
    row.addWidget(transfer_label)

    close_side = QTabBar.ButtonPosition.RightSide

    def close_tab(button):
        for index in range(tabs.count()):
            control = tabs.tabButton(index, close_side)
            if control is button or (control is not None and button.parentWidget() is control):
                close_index(index)
                break

    def make_close(parent):
        close = QToolButton(parent)
        close.setObjectName("igaTabClose")
        close.setText("×")
        close.setFixedSize(16, 16)
        close.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        close.clicked.connect(lambda _checked=False, button=close: close_tab(button))
        return close

    class CloseSlot(QWidget):
        def __init__(self, parent):
            super().__init__(parent)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 9, 0)
            layout.setSpacing(0)
            self.close = make_close(self)
            layout.addWidget(self.close)
            self.setFixedSize(25, 16)

    class MediaCover(QToolButton):
        def __init__(self, parent):
            super().__init__(parent)
            self.setObjectName("igaMediaCover")
            self.setFixedSize(ROW_HEIGHT, ROW_HEIGHT)
            self.art = QIcon()
            self.playing = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        def paintEvent(self, event):
            painter = QPainter(self)
            if not self.art.isNull():
                painter.drawPixmap(self.rect(), self.art.pixmap(ROW_HEIGHT, ROW_HEIGHT))
            else:
                painter.fillRect(self.rect(), QColor(window.caption_divider))
            x = (self.width() - 20) // 2
            y = (self.height() - 20) // 2
            shade = QColor(0, 0, 0, 175)
            painter.fillRect(x + 2, y, 16, 2, shade)
            painter.fillRect(x, y + 2, 20, 16, shade)
            painter.fillRect(x + 2, y + 18, 16, 2, shade)
            icon = bitmap_icon(MEDIA_PAUSE if self.playing else MEDIA_PLAY, QColor("white"), scale=2)
            painter.drawPixmap(x + 4, y + 4, icon.pixmap(12, 12))

    class LeadingSlot(QWidget):
        def __init__(self, parent, group, cover):
            super().__init__(parent)
            self.group_key = group.key if group else None
            self.group_name = group.name if group else None
            self.cover = MediaCover(tabs) if cover else None
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            if self.cover is not None:
                layout.addSpacing(ROW_HEIGHT)
                self.cover.clicked.connect(lambda: toggle_leading_media(self))
                self.destroyed.connect(self.cover.deleteLater)
            group_width = 0
            if group is not None:
                group_handle = GroupHandle(group, self)
                layout.addWidget(group_handle)
                group_width = group_handle.sizeHint().width()
                self.setAccessibleName(group_handle.accessibleName())
            self.setFixedHeight(ROW_HEIGHT)
            self.setFixedWidth((ROW_HEIGHT if cover else 0) + group_width)

    def toggle_leading_media(control):
        for index in range(tabs.count()):
            if tabs.tabButton(index, QTabBar.ButtonPosition.LeftSide) is control:
                browser_view.toggle_caption_media(index)
                return

    def position_media_covers():
        for index in range(tabs.count()):
            control = tabs.tabButton(index, QTabBar.ButtonPosition.LeftSide)
            if not isinstance(control, LeadingSlot) or control.cover is None:
                continue
            rect = tabs.tabRect(index)
            control.cover.setGeometry(rect.x(), rect.y(), ROW_HEIGHT, rect.height())
            control.cover.setVisible(tabs.isVisible() and rect.left() >= 0 and rect.right() < tabs.width())
            control.cover.raise_()

    media_position_timer = QTimer(tabs)
    media_position_timer.setInterval(150)
    media_position_timer.timeout.connect(position_media_covers)
    media_position_timer.start()

    web_titles, web_index = (), 0

    class SideTabRow(QWidget):
        def __init__(self, item, title_text, icon, ink, tip, media_info=None, group=None, first_group=False, art=None):
            super().__init__(side_tabs)
            self.group = group
            self.item = item
            self.press_position = None
            self.dragging = False
            self.setToolTip(tip)
            layout = QHBoxLayout(self)
            has_media = bool(media_info and media_info.get("can_control"))
            layout.setContentsMargins(0 if has_media else 10, 0, 10, 0)
            layout.setSpacing(6)
            symbol = QLabel(self)
            symbol.setFixedSize(16, 16)
            symbol.setPixmap(icon.pixmap(16, 16))
            symbol.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            label = QLabel(title_text, self)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setStyleSheet(f"color: {ink.name()}; background: transparent;")
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            close = QToolButton(self)
            close.setObjectName("igaTabClose")
            close.setText("×")
            close.setFixedSize(16, 16)
            close.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            close.setAccessibleName(f"Close {title_text}")
            close.setToolTip(f"Close {title_text}")
            close.clicked.connect(lambda: close_index(side_tabs.row(self.item)))
            if has_media:
                cover = MediaCover(self)
                cover.art = art or QIcon()
                cover.playing = media_info.get("playback") == "playing"
                cover.setAccessibleName(("Pause " if cover.playing else "Play ") + title_text)
                cover.setToolTip(cover.accessibleName())
                cover.clicked.connect(lambda: browser_view.toggle_caption_media(side_tabs.row(self.item)))
                layout.addWidget(cover)
            if first_group:
                layout.addWidget(GroupHandle(group, self))
            layout.addWidget(symbol)
            layout.addWidget(label, 1)
            layout.addWidget(close)

        def event(self, event):
            if event.type() == QEvent.Type.ToolTip and show_tab_tip(self, side_tabs.row(self.item), event):
                return True
            return super().event(event)

        def paintEvent(self, event):
            super().paintEvent(event)
            if self.group is not None:
                painter = QPainter(self)
                painter.fillRect(0, 0, 1, self.height(), QColor(self.group.colour))
                painter.end()
            index = side_tabs.row(self.item)
            media = browser_view.caption_media()
            if 0 <= index < len(media) and media[index]:
                painter = QPainter(self)
                paint_media_bands(painter, self.rect(), media[index].get("bands", ()))

        def mousePressEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                self.press_position = event.position().toPoint()
                self.dragging = False
                side_tabs.setCurrentItem(self.item)
                event.accept()
            else:
                super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            if (self.press_position is not None and event.buttons() & Qt.MouseButton.LeftButton and
                    (event.position().toPoint() - self.press_position).manhattanLength() >= QApplication.startDragDistance()):
                self.dragging = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
            else:
                super().mouseMoveEvent(event)

        def mouseReleaseEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton and self.dragging:
                old = side_tabs.row(self.item)
                point = side_tabs.viewport().mapFromGlobal(event.globalPosition().toPoint())
                target = side_tabs.indexAt(point).row()
                self.dragging = False
                self.unsetCursor()
                self.press_position = None
                if 0 <= old < len(web_titles) and 0 <= target < len(web_titles):
                    QTimer.singleShot(0, lambda: browser_view.move_caption_tab(old, target))
                event.accept()
                return
            self.press_position = None
            super().mouseReleaseEvent(event)

        def contextMenuEvent(self, event):
            open_tab_menu(self, side_tabs.row(self.item), event.pos())
            event.accept()

    def close_index(index):
        if 0 <= index < len(web_titles):
            browser_view.close_caption_tab(index)
        else:
            window.close_auxiliary(index - len(web_titles))

    def refresh_tabs():
        auxiliary = window.auxiliary_details()
        active = window.active_auxiliary()
        selected = web_index if active < 0 else len(web_titles) + active
        titles = web_titles + tuple(title for title, _is_tor in auxiliary)
        details = browser_view.caption_details()
        groups = getattr(browser_view, "caption_groups", lambda: ())()
        media = browser_view.caption_media()
        media_art = browser_view.caption_media_art()
        panes = browser_view.caption_panes()
        with QSignalBlocker(tabs), QSignalBlocker(side_tabs):
            side_tabs.clear()
            while tabs.count() > len(titles):
                tabs.removeTab(tabs.count() - 1)
            for index, original_title in enumerate(titles):
                media_info = media[index] if index < len(media) else None
                title = (media_info.get("title") or original_title) if media_info else original_title
                pane = panes[index] if index < len(panes) else ""
                label = f'{"L" if pane == "Left pane" else "R"} · {title}' if pane else title
                group = groups[index] if index < len(groups) else None
                previous_group = groups[index - 1] if 0 < index < len(groups) else None
                first_group = group is not None and (previous_group is None or previous_group.key != group.key)
                if index >= tabs.count():
                    tabs.addTab(label)
                    tabs.setTabButton(index, close_side, CloseSlot(tabs))
                elif tabs.tabText(index) != label:
                    tabs.setTabText(index, label)
                left_side = QTabBar.ButtonPosition.LeftSide
                needs_media = bool(media_info and media_info.get("can_control"))
                leading_group = group if first_group else None
                handle = tabs.tabButton(index, left_side)
                wanted_key = leading_group.key if leading_group else None
                wanted_name = leading_group.name if leading_group else None
                if handle is not None and (not isinstance(handle, LeadingSlot) or handle.group_key != wanted_key or
                                           handle.group_name != wanted_name or bool(handle.cover) != needs_media):
                    tabs.setTabButton(index, left_side, None)
                    handle.deleteLater()
                    handle = None
                if (needs_media or leading_group) and handle is None:
                    handle = LeadingSlot(tabs, leading_group, needs_media)
                    tabs.setTabButton(index, left_side, handle)
                if needs_media:
                    playing = media_info.get("playback") == "playing"
                    handle.cover.art = media_art[index] if index < len(media_art) and media_art[index] else QIcon()
                    handle.cover.playing = playing
                    handle.cover.setAccessibleName(("Pause " if playing else "Play ") + title)
                    handle.cover.setToolTip(handle.cover.accessibleName())
                    handle.cover.update()
                control = tabs.tabButton(index, close_side)
                if not isinstance(control, CloseSlot):
                    control = CloseSlot(tabs)
                    tabs.setTabButton(index, close_side, control)
                close = control.close if isinstance(control, CloseSlot) else control
                close.setAccessibleName(f"Close {title}")
                close.setToolTip(f"Close {title}")
                icon, private_tab = details[index] if index < len(details) else (None, False)
                tor_tab = index >= len(web_titles) and auxiliary[index - len(web_titles)][1]
                tabs.setTabData(index, "tor" if tor_tab else None)
                if tor_tab:
                    icon = bitmap_icon(TOR_GLYPH, QColor("#a775df"))
                elif index >= len(web_titles):
                    icon = bitmap_icon(TERMINAL_GLYPH, QColor(progress_colour))
                icon = icon or QIcon()
                if private_tab:
                    badge = QPixmap(15, 15)
                    badge.fill(Qt.GlobalColor.transparent)
                    painter = QPainter(badge)
                    if not icon.isNull():
                        painter.drawPixmap(0, 0, icon.pixmap(15, 15))
                    painter.fillRect(10, 10, 5, 5, QColor("#b38bff"))
                    painter.end()
                    icon = QIcon(badge)
                tabs.setTabIcon(index, icon)
                ink = QColor("#a775df") if tor_tab else QColor("#b38bff") if private_tab else QColor(window.caption_text)
                tabs.setTabTextColor(index, ink)
                tab_tip = (f"Tor tab · {title}" if window.tor_mode or tor_tab else
                           f"Private tab · {title}" if private_tab else title)
                if pane:
                    tab_tip += f" · {pane}"
                if group is not None:
                    tab_tip += f" · Group: {group.name}"
                if media_info:
                    artist = media_info.get("artist")
                    if artist:
                        tab_tip += f" · {artist}"
                    tab_tip += " · Playing" if media_info.get("playback") == "playing" else " · Paused"
                tabs.setTabToolTip(index, tab_tip)
                tabs.setAccessibleTabName(index, tab_tip)
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.AccessibleTextRole, tab_tip)
                item.setToolTip(tab_tip)
                item.setForeground(ink)
                item.setSizeHint(QSize(0, ROW_HEIGHT))
                side_tabs.addItem(item)
                side_tabs.setItemWidget(item, SideTabRow(item, label, icon, ink, tab_tip, media_info, group, first_group, media_art[index] if index < len(media_art) else None))
            tabs.setCurrentIndex(selected)
            side_tabs.setCurrentRow(selected)
        position_media_covers()
        if hasattr(window, "refresh_private_border"):
            window.refresh_private_border()

    def sync_tabs(titles, selected):
        nonlocal web_titles, web_index
        previous = web_titles
        web_titles, web_index = titles, selected
        if titles == previous:
            active = window.active_auxiliary()
            index = web_index if active < 0 else len(web_titles) + active
            with QSignalBlocker(tabs), QSignalBlocker(side_tabs):
                tabs.setCurrentIndex(index)
                side_tabs.setCurrentRow(index)
        else:
            refresh_tabs()

    def select_tab(index):
        if 0 <= index < len(web_titles):
            window.select_auxiliary(-1)
            browser_view.select_caption_tab(index)
        elif index >= len(web_titles):
            window.select_auxiliary(index - len(web_titles))

    window.refresh_caption_tabs = refresh_tabs
    window.web_caption_state = lambda: (web_titles, web_index)

    def move_caption(source, destination):
        pressed = getattr(tabs, "drag_tab_id", None)
        ids = browser_view.caption_tab_ids()
        if pressed in ids:
            actual_source = ids.index(pressed)
            if source != actual_source and destination == actual_source:
                source, destination = actual_source, source
        if (source >= len(web_titles) or destination >= len(web_titles)
                or not browser_view.move_caption_tab(source, destination)):
            with QSignalBlocker(tabs):
                tabs.moveTab(destination, source)
            return
        refresh_tabs()

    tabs.tabMoved.connect(move_caption)

    def open_tab_menu(widget, index, position):
        if index < 0:
            return
        if index >= len(web_titles):
            actions = (("Close terminal tab", lambda: close_index(index), True),)
        else:
            actions = browser_view.caption_tab_actions(index)
        popup = QMenu(widget)
        if index < len(web_titles) and hasattr(browser_view, "caption_groups"):
            group_entries = browser_view.caption_groups()
            group = group_entries[index] if index < len(group_entries) else None
            group_menu = popup.addMenu("Tab group")
            def create_group():
                name, accepted = dialogs.get_text(window, "New tab group", "Group name:")
                if accepted and name.strip():
                    colours = ("#ff799e", "#e5ad59", "#72c6e8", "#a68be0", "#7bc992")
                    existing = {item.key for item in group_entries if item is not None}
                    browser_view.create_caption_group(index, name.strip()[:80], colours[len(existing) % len(colours)])
            group_menu.addAction("New group…", create_group)
            available = {item.key: item for item in group_entries if item is not None}
            for key, item in available.items():
                action = group_menu.addAction(item.name)
                action.setCheckable(True)
                action.setChecked(group is not None and group.key == key)
                action.triggered.connect(lambda _checked=False, key=key: browser_view.assign_caption_group(index, key))
            if group is not None:
                group_menu.addSeparator()
                def rename_group():
                    name, accepted = dialogs.get_text(window, "Rename tab group", "Group name:", text=group.name)
                    if accepted and name.strip():
                        browser_view.rename_caption_group(group.key, name.strip()[:80])
                group_menu.addAction("Rename group…", rename_group)
                group_menu.addAction("Remove tab from group", lambda: browser_view.assign_caption_group(index, None))
                group_menu.addAction("Ungroup all tabs", lambda: browser_view.dissolve_caption_group(group.key))
            popup.addSeparator()
        for label, callback, enabled in actions:
            action = popup.addAction(label)
            action.triggered.connect(lambda _checked=False, callback=callback: callback())
            action.setEnabled(enabled)
        popup.aboutToHide.connect(popup.deleteLater)
        popup.popup(widget.mapToGlobal(position))

    def title_menu(position):
        popup = QMenu(header)
        for label, value in (("Tabs at top", "top"), ("Tabs on left", "left"), ("Tabs on right", "right")):
            popup.addAction(label, lambda where=value: window.set_tab_location(where))
        popup.addSeparator()
        popup.addAction("Toggle bookmarks bar", lambda: window.toggle_bookmark_bar())
        if not window.private_mode:
            popup.addAction("New private tab", lambda: browser_view.open_private_tab())
        popup.aboutToHide.connect(popup.deleteLater)
        popup.popup(header.mapToGlobal(position))

    header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    header.customContextMenuRequested.connect(title_menu)
    side_tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    side_tabs.customContextMenuRequested.connect(
        lambda pos: open_tab_menu(side_tabs, side_tabs.indexAt(pos).row(), pos))
    side_tabs.currentRowChanged.connect(select_tab)

    tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    tabs.customContextMenuRequested.connect(lambda pos: open_tab_menu(tabs, tabs.tabAt(pos), pos))
    window.uses_caption_tabs = True
    browser_view.caption_tabs_changed.connect(sync_tabs)
    browser_view.caption_details_changed.connect(refresh_tabs)
    browser_view.media_details_changed.connect(refresh_tabs)
    def refresh_media_levels():
        tabs.update()
        for index in range(side_tabs.count()):
            widget = side_tabs.itemWidget(side_tabs.item(index))
            if widget is not None:
                widget.update()
    browser_view.media_levels_changed.connect(refresh_media_levels)
    def refresh_media_frames():
        artwork = browser_view.caption_media_art()
        for index in range(min(tabs.count(), len(artwork))):
            icon = artwork[index] or QIcon()
            slot = tabs.tabButton(index, QTabBar.ButtonPosition.LeftSide)
            if isinstance(slot, LeadingSlot) and slot.cover is not None:
                slot.cover.art = icon
                slot.cover.update()
            if index < side_tabs.count():
                row = side_tabs.itemWidget(side_tabs.item(index))
                cover = row.findChild(QToolButton, "igaMediaCover") if row is not None else None
                if cover is not None:
                    cover.art = icon
                    cover.update()
    browser_view.media_frames_changed.connect(refresh_media_frames)
    tabs.currentChanged.connect(select_tab)
    def recolour_caption(accent):
        nonlocal progress_colour
        highlight.raise_()
        progress_colour = QColor(accent)
        line.update()
        transfer_label.update()
        menu.recolour(accent)
        new_tab.setIcon(bitmap_icon(PLUS_GLYPH, QColor(accent), scale=2))
        private.setIcon(bitmap_icon(MENU_GLYPHS["Privacy"], QColor(accent), scale=2))
        refresh_tabs()
        if not getattr(window, "iga_agent_active", False):
            image = bitmap_image(GLOBE, QColor(accent))
            for y, marks in enumerate(GLOBE):
                for x, mark in enumerate(marks):
                    if mark == "+":
                        image.setPixelColor(x, y, QColor("#58a9c5"))
            title.set_logo(QPixmap.fromImage(image))

    class PrivateBorder(QWidget):
        def paintEvent(self, event):
            painter = QPainter(self)
            painter.setPen(QColor(getattr(window, "caption_accent", "#ff799e")))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Resize:
                self.setGeometry(window.rect())
            return False

    private_border = PrivateBorder(window)
    private_border.setObjectName("igaPrivateBorder")
    private_border.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    private_border.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    private_border.hide()
    window.installEventFilter(private_border)
    def refresh_private_border():
        active = (window.private_mode or browser_view.agent_is_private()) and getattr(window, "active_auxiliary", lambda: -1)() < 0
        private_border.setVisible(active)
        if active:
            private_border.setGeometry(window.rect())
            private_border.raise_()
            private_border.update()
    window.refresh_private_border = refresh_private_border
    browser_view.caption_details_changed.connect(refresh_private_border)
    browser_view.caption_tabs_changed.connect(lambda *_: refresh_private_border())
    window.recolour_caption = recolour_caption
    window.caption_globe = title
    window.caption_tabs = tabs
    window_glyphs = {
        "Minimise": ("........", "........", "........", "........", "........", ".######.", "........", "........"),
        "Maximise or restore": ("........", ".######.", ".#....#.", ".#....#.", ".#....#.", ".#....#.", ".######.", "........"),
        "Restore": ("..#####.", "..#...#.", ".#####..", ".#...#..", ".#...#..", ".#...#..", ".#####..", "........"),
        "Close": ("........", ".#....#.", "..#..#..", "...##...", "...##...", "..#..#..", ".#....#.", "........"),
    }

    class WindowGlyphButton(QPushButton):
        def __init__(self, name, parent):
            super().__init__(parent)
            self.glyph_name = name

        def paintEvent(self, event):
            super().paintEvent(event)
            name = "Restore" if self.glyph_name == "Maximise or restore" and window.isMaximized() else self.glyph_name
            image = bitmap_image(window_glyphs[name], progress_colour, scale=2)
            painter = QPainter(self)
            painter.drawImage((self.width() - image.width()) // 2, (self.height() - image.height()) // 2, image)

    if custom_frame:
        divider = QFrame(header)
        divider.setObjectName("igaCaptionControlDivider")
        divider.setFixedWidth(1)
        row.addWidget(divider)

    for name, action in (("Minimise", window.showMinimized),
                         ("Maximise or restore", toggle_maximised),
                         ("Close", window.close)):
        if not custom_frame:
            break
        button = WindowGlyphButton(name, header)
        button.setObjectName("igaMinimiseButton" if name == "Minimise" else "igaWindowButton")
        button.setFixedSize(*CHROME_CONTROL_SIZE)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.clicked.connect(action)
        row.addWidget(button)
    window.setMenuWidget(header)
    return menu
