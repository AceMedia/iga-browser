"""On-demand Chrome extensions for IGA's regular Qt WebEngine profile."""
import hashlib
import json
import os
from pathlib import Path

from . import dialogs

PROFILE_SETTING = "iga_extension_profile"
ENABLED_SETTING = "iga_enabled_extensions"
NETWORK_APIS = {"declarativeNetRequest", "declarativeNetRequestWithHostAccess", "privacy", "proxy"}
NETWORK_API_PROPERTY = "_igaNativeExtensionNetwork"


def profile_name(folder):
    identity = os.path.normcase(str(Path(folder).resolve()))
    digest = hashlib.sha256(os.fsencode(identity)).hexdigest()[:24]
    return f"iga-extensions-{digest}"


def load_manifest(folder):
    path = Path(folder) / "manifest.json"
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("The extension manifest is too large.")
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != 3:
        raise ValueError("IGA supports compatible Manifest V3 extensions. This package uses a different format.")
    return manifest


def read_manifest(folder, *, network_apis=False):
    manifest = load_manifest(folder)
    name = manifest.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("The extension manifest needs a name.")
    declared = []
    for key in ("permissions", "host_permissions", "optional_permissions", "optional_host_permissions"):
        values = manifest.get(key, [])
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise ValueError("The extension manifest contains an invalid permissions list.")
        declared.extend(values)
    unavailable = sorted(set(declared) & NETWORK_APIS) if not network_apis else []
    if unavailable:
        raise ValueError(f"IGA does not support these requested extension APIs: {', '.join(unavailable)}.")
    return name, tuple(dict.fromkeys(declared))


class Extensions:
    def __init__(self, profile, preferences):
        self.profile = profile
        self.manager = profile.extensionManager()
        self.network_apis = self.manager.property(NETWORK_API_PROPERTY) == 1
        self.preferences = preferences
        self.tab_host = None
        self.control_dialogs = {}
        self.enabled = set(preferences.value(ENABLED_SETTING, [], type=list))
        self.manager.loadFinished.connect(self.restore_enabled)
        self.manager.uninstallFinished.connect(self.forget_uninstalled)

    def installed(self):
        return {info.id(): info for info in self.manager.extensions()
                if info.isLoaded() and info.isInstalled()}

    def restore_enabled(self, info):
        from PyQt6.QtCore import QTimer

        if info.isLoaded() and info.id() in self.enabled:
            key = info.id()
            QTimer.singleShot(0, lambda: self.enable_loaded(key))

    def enable_loaded(self, key):
        if key not in self.enabled:
            return
        info = self.installed().get(key)
        if info is not None and not info.isEnabled():
            self.manager.setExtensionEnabled(info, True)

    def remember(self, key, enabled):
        if enabled:
            self.enabled.add(key)
        else:
            self.enabled.discard(key)
        self.preferences.setValue(ENABLED_SETTING, sorted(self.enabled))
        self.preferences.sync()

    def forget_uninstalled(self, info):
        if not info.error():
            self.remember(info.id(), False)

    def dismiss_controls(self, extension_id):
        from PyQt6.QtCore import QTimer

        dialog = self.control_dialogs.get(extension_id)
        if dialog is not None:
            QTimer.singleShot(0, dialog.close)

    def open_controls(self, window, info, open_address):
        from PyQt6.QtWebEngineCore import QWebEnginePage
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtCore import QTimer, Qt
        from PyQt6.QtWidgets import QDialog, QVBoxLayout
        from .browser import deny_permissions

        popup = info.actionPopupUrl()
        extension_id = info.id()
        if popup.scheme() != "chrome-extension" or popup.host() != extension_id:
            return
        if current := self.control_dialogs.get(extension_id):
            current.raise_()
            current.activateWindow()
            return

        class ControlsPage(QWebEnginePage):
            def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
                if url.scheme() == "chrome-extension" and url.host() == extension_id:
                    return True
                if (is_main_frame and navigation_type == self.NavigationType.NavigationTypeLinkClicked
                        and url.scheme() in ("http", "https")):
                    QTimer.singleShot(0, lambda: open_address(url.toString()))
                return False

        dialog = QDialog(window)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle(info.name())
        dialog.resize(440, 520)
        self.control_dialogs[extension_id] = dialog
        dialog.destroyed.connect(lambda: self.control_dialogs.pop(extension_id, None))
        layout = QVBoxLayout(dialog)
        view = QWebEngineView(dialog)
        page = ControlsPage(self.profile, view)
        if self.tab_host is not None:
            self.tab_host.bind(page)
        deny_permissions(page, QWebEnginePage)
        view.setPage(page)
        layout.addWidget(view)
        view.setUrl(popup)
        dialog.show()

    def commands(self, info):
        if info is None or not info.isEnabled() or self.tab_host is None:
            return {}
        try:
            commands = load_manifest(info.path()).get("commands", {})
        except (OSError, ValueError):
            return {}
        if not isinstance(commands, dict):
            return {}
        return {name: details["description"] for name, details in commands.items()
                if not name.startswith("_") and isinstance(details, dict)
                and isinstance(details.get("description"), str)}

    def show(self, window, open_address):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel, QListWidget,
                                     QListWidgetItem, QMenu, QMessageBox, QVBoxLayout)

        dialog = QDialog(window)
        dialog.setWindowTitle("Chrome extensions")
        dialog.setMinimumWidth(450)
        layout = QVBoxLayout(dialog)
        scope = QLabel("Enabled extensions apply to regular tabs in this profile.")
        scope.setWordWrap(True)
        layout.addWidget(scope)
        items = QListWidget(dialog)
        items.setAccessibleName("Installed extensions")
        layout.addWidget(items)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        action = QDialogButtonBox.ButtonRole.ActionRole
        install = buttons.addButton("Install unpacked…", action)
        toggle = buttons.addButton("Enable", action)
        controls = buttons.addButton("Open controls", action)
        commands = buttons.addButton("Commands", action)
        command_menu = QMenu(commands)
        commands.setMenu(command_menu)
        remove = buttons.addButton("Remove", action)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        pending = False

        def selected():
            item = items.currentItem()
            return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

        def refresh_controls():
            info = self.installed().get(selected())
            install.setEnabled(not pending)
            toggle.setEnabled(info is not None and not pending)
            remove.setEnabled(info is not None and not pending)
            controls.setEnabled(info is not None and info.isEnabled() and not info.actionPopupUrl().isEmpty()
                                and not pending)
            command_menu.clear()
            if not pending and self.network_apis:
                for name, description in self.commands(info).items():
                    item = command_menu.addAction(description)
                    item.triggered.connect(
                        lambda _, extension=info.id(), command=name: run_command(extension, command),
                    )
            commands.setEnabled(bool(command_menu.actions()))
            toggle.setText("Disable" if info is not None and info.isEnabled() else "Enable")

        def run_command(extension, command):
            if self.tab_host.run_command(extension, command):
                dialog.accept()
            else:
                dialogs.warning(dialog, "Extension command unavailable", "Select a regular tab and try again.")

        def refresh():
            current = selected()
            items.clear()
            for key, info in sorted(self.installed().items(), key=lambda entry: entry[1].name().casefold()):
                state = "Enabled" if info.isEnabled() else "Disabled"
                item = QListWidgetItem(f"{info.name()} · {state}", items)
                item.setData(Qt.ItemDataRole.UserRole, key)
                if current == key:
                    items.setCurrentItem(item)
            refresh_controls()

        def install_selected():
            nonlocal pending
            folder = QFileDialog.getExistingDirectory(dialog, "Choose an unpacked Chrome extension")
            if not folder:
                return
            try:
                name, permissions = read_manifest(folder, network_apis=self.network_apis)
            except (OSError, ValueError) as error:
                dialogs.warning(dialog, "Could not install extension", str(error))
                return
            access = ", ".join(permissions) if permissions else "No additional permissions declared"
            if dialogs.question(dialog, "Install Chrome extension?",
                                f"{name}\n\nDeclared permissions\n{access}",
                                accept="Install extension", decline="Cancel") != QMessageBox.StandardButton.Yes:
                return
            pending = True
            refresh_controls()
            self.manager.installExtension(folder)

        def toggle_selected():
            info = self.installed().get(selected())
            if info is not None:
                enabled = not info.isEnabled()
                self.manager.setExtensionEnabled(info, enabled)
                self.remember(info.id(), enabled)
                refresh()

        def remove_selected():
            nonlocal pending
            info = self.installed().get(selected())
            if info is not None and dialogs.question(
                dialog, "Remove Chrome extension?", f"Remove {info.name()} from this IGA profile?",
                accept="Remove extension", decline="Cancel",
            ) == QMessageBox.StandardButton.Yes:
                pending = True
                refresh_controls()
                self.manager.uninstallExtension(info)

        def open_selected():
            info = self.installed().get(selected())
            if info is not None and info.isEnabled():
                dialog.accept()
                self.open_controls(window, info, open_address)

        def changed(info):
            nonlocal pending
            pending = False
            if info.error():
                dialogs.warning(dialog, "Chrome extensions", info.error())
            refresh()

        install.clicked.connect(install_selected)
        toggle.clicked.connect(toggle_selected)
        controls.clicked.connect(open_selected)
        remove.clicked.connect(remove_selected)
        items.currentItemChanged.connect(lambda *_: refresh_controls())
        self.manager.installFinished.connect(changed)
        self.manager.uninstallFinished.connect(changed)
        try:
            refresh()
            dialog.exec()
        finally:
            self.manager.installFinished.disconnect(changed)
            self.manager.uninstallFinished.disconnect(changed)
            dialog.deleteLater()
