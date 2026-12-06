"""Chrome extension controls beside the desktop browser's address field."""
from pathlib import Path

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from .extensions import load_manifest


def extension_icon(info):
    root = Path(info.path()).resolve()
    try:
        manifest = load_manifest(root)
        action = manifest.get("action")
        icons = action.get("default_icon") if isinstance(action, dict) else None
        icons = icons or manifest.get("icons")
        if isinstance(icons, dict):
            sizes = [size for size in icons if size.isascii() and size.isdecimal() and len(size) <= 4]
            icons = icons[min(sizes, key=lambda size: abs(int(size) - 32))] if sizes else None
        if isinstance(icons, str):
            path = (root / icons).resolve()
            if path.is_relative_to(root) and path.is_file() and path.stat().st_size <= 1024 * 1024:
                return QIcon(str(path))
    except (OSError, ValueError):
        pass
    return QIcon()


class ExtensionToolbar(QWidget):
    def __init__(self, window, controller, open_address, ensure_tab, button_size, icon_size, parent):
        super().__init__(parent)
        self.setObjectName("igaExtensionToolbar")
        self.host_window = window
        self.controller = controller
        self.open_address = open_address
        self.ensure_tab = ensure_tab
        self.button_size = button_size
        self.icon_size = icon_size
        self.buttons = {}
        self.capacity = 0
        self.in_scope = False
        self.strip = QHBoxLayout(self)
        self.strip.setContentsMargins(0, 0, 0, 0)
        self.strip.setSpacing(0)
        self.more = self.button("More extensions")
        self.more.setText("…")
        self.more.clicked.connect(self.show_more)
        self.strip.addWidget(self.more)
        self.controller.changes.changed.connect(self.refresh)
        self.refresh()

    def button(self, name):
        button = QToolButton(self)
        button.setObjectName("igaExtensionButton")
        button.setFixedSize(*self.button_size)
        button.setIconSize(QSize(self.icon_size, self.icon_size))
        button.setToolTip(name)
        button.setAccessibleName(name)
        return button

    def refresh(self):
        enabled = sorted((info for info in self.controller.installed().values() if info.isEnabled()),
                         key=lambda info: (info.name().casefold(), info.id()))
        for button in self.buttons.values():
            self.strip.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons.clear()
        for info in enabled:
            key = info.id()
            button = self.button(info.name())
            button.setProperty("igaExtensionId", key)
            icon = extension_icon(info)
            if icon.isNull():
                button.setText(info.name()[:1] or "…")
            else:
                button.setIcon(icon)
            self.strip.insertWidget(self.strip.count() - 1, button)
            self.buttons[key] = button
            button.clicked.connect(lambda _checked=False, k=key, b=button: self.open(k, b))
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda point, k=key, b=button: self.show_context(k, b.mapToGlobal(point)))
        self.show_scope(self.in_scope, self.capacity)

    def show_scope(self, in_scope, capacity):
        self.in_scope, self.capacity = in_scope, capacity
        overflow = len(self.buttons) > capacity
        visible = max(0, capacity - int(overflow))
        for index, button in enumerate(self.buttons.values()):
            button.setVisible(in_scope and index < visible)
        self.more.setVisible(in_scope and overflow)
        self.setVisible(in_scope and bool(self.buttons))

    def open(self, key, anchor):
        info = self.controller.installed().get(key)
        if not self.in_scope or info is None or not info.isEnabled():
            return
        if not info.actionPopupUrl().isEmpty():
            self.controller.open_controls(self.host_window, info, self.open_address, anchor=anchor)
        elif not self.controller.settings_url(info).isEmpty():
            self.controller.open_controls(self.host_window, info, self.open_address, show_options=True)
        else:
            self.controller.show(self.host_window, self.open_address, ensure_tab=self.ensure_tab, selection=key)

    def show_context(self, key, point):
        info = self.controller.installed().get(key)
        if not self.in_scope or info is None or not info.isEnabled():
            return
        menu = QMenu(self)
        menu.addAction("Open controls", lambda: self.open(key, self.buttons[key]))
        options = menu.addAction("Extension options",
                                 lambda: self.controller.open_controls(
                                     self.host_window, info, self.open_address, show_options=True))
        options.setEnabled(not self.controller.settings_url(info).isEmpty())
        menu.addAction("Manage extensions…",
                       lambda: self.controller.show(self.host_window, self.open_address, ensure_tab=self.ensure_tab, selection=key))
        menu.addSeparator()
        menu.addAction("Disable extension", lambda: self.controller.set_enabled(info, False))
        menu.exec(point)
        menu.deleteLater()

    def show_more(self):
        menu = QMenu(self)
        for key, button in list(self.buttons.items())[max(0, self.capacity - 1):]:
            menu.addAction(button.icon(), button.accessibleName(), lambda _checked=False, k=key: self.open(k, self.more))
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))
        menu.deleteLater()
