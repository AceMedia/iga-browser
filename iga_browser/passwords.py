"""Manual credential management backed by an operating-system vault."""
import os
import sys
from urllib.parse import urlsplit

from . import dialogs

from .browser import _read_list, _write_private, external_address

SERVICE = "AceMedia IGA Browser"


def vault():
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        return Keyring()
    from keyring.backends.SecretService import Keyring
    return Keyring()


def site_origin(address):
    valid = external_address(address.strip())
    if not valid:
        return None
    parts = urlsplit(valid)
    if parts.scheme != "https":
        return None
    host = parts.hostname
    return "https://" + (f"[{host}]" if ":" in host else host) + (
        f":{parts.port}" if parts.port not in (None, 443) else "")


def account(site, username):
    return site + "\n" + username


def open_manager(window, folder):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import (QApplication, QDialog, QFormLayout, QHBoxLayout, QLabel,
                                 QLineEdit, QListWidget, QMessageBox, QPushButton, QVBoxLayout)

    path = os.path.join(folder, "password-entries.json")
    try:
        storage = vault()
        if storage.priority <= 0:
            raise RuntimeError("No operating-system vault")
    except Exception:
        dialogs.information(window, "Saved passwords", "No operating-system password vault is available.")
        return
    entries, readable = _read_list(path)
    if not readable:
        dialogs.warning(window, "Saved passwords", "IGA could not read the password directory.")
        return
    entries = [row for row in entries if isinstance(row, dict)
               and isinstance(row.get("site"), str) and isinstance(row.get("user"), str)]
    dialog = QDialog(window)
    dialog.setWindowTitle("Saved passwords")
    dialog.resize(520, 390)
    layout = QVBoxLayout(dialog)
    note = QLabel("Passwords are stored in your operating system’s vault.")
    note.setWordWrap(True)
    layout.addWidget(note)
    listing = QListWidget()
    layout.addWidget(listing)
    form = QFormLayout()
    site = QLineEdit()
    site.setPlaceholderText("https://example.org")
    user = QLineEdit()
    secret = QLineEdit()
    secret.setEchoMode(QLineEdit.EchoMode.Password)
    form.addRow("Website", site)
    form.addRow("Username", user)
    form.addRow("Password", secret)
    layout.addLayout(form)
    controls = QHBoxLayout()
    layout.addLayout(controls)

    def selected():
        row = listing.currentRow()
        return entries[row] if 0 <= row < len(entries) else None

    def refresh():
        listing.clear()
        listing.addItems([f'{row["site"]} · {row["user"]}' for row in entries])

    def populate():
        row = selected()
        if row:
            site.setText(row["site"])
            user.setText(row["user"])
        secret.clear()

    def save():
        origin, username, password = site_origin(site.text()), user.text().strip(), secret.text()
        if not origin or not username or "\n" in username or not password:
            note.setText("Enter a full HTTPS address, username and password.")
            return
        row = {"site": origin, "user": username}
        key = account(origin, username)
        try:
            if row not in entries:
                next_entries = entries + [row]
                _write_private(path, next_entries)
                try:
                    storage.set_password(SERVICE, key, password)
                except Exception:
                    _write_private(path, entries)
                    raise
                entries.append(row)
            else:
                storage.set_password(SERVICE, key, password)
        except Exception:
            note.setText("IGA could not save to your password vault.")
            return
        secret.clear()
        refresh()
        note.setText("Saved in your operating system’s vault.")

    def copy():
        row = selected()
        if not row:
            return
        try:
            password = storage.get_password(SERVICE, account(row["site"], row["user"]))
        except Exception:
            password = None
        if password is None:
            note.setText("IGA could not retrieve that password from the vault.")
            return
        clipboard = QApplication.clipboard()
        clipboard.setText(password)

        def clear():
            if clipboard.text() == password:
                clipboard.clear()

        QTimer.singleShot(30000, clear)
        note.setText("Password copied. IGA clears it after 30 seconds if it is still on the clipboard.")

    def remove():
        row = selected()
        if not row or dialogs.question(dialog, "Delete saved password?",
                                           "Remove this login from your device’s vault?") != QMessageBox.StandardButton.Yes:
            return
        key = account(row["site"], row["user"])
        try:
            if storage.get_password(SERVICE, key) is not None:
                storage.delete_password(SERVICE, key)
            next_entries = [item for item in entries if item != row]
            _write_private(path, next_entries)
        except Exception:
            note.setText("IGA could not remove the saved login.")
            return
        entries[:] = next_entries
        refresh()
        note.setText("Saved login removed.")

    for label, callback in (("Save password", save), ("Copy password", copy), ("Delete", remove),
                            ("Close", dialog.close)):
        button = QPushButton(label)
        button.clicked.connect(lambda _checked=False, callback=callback: callback())
        controls.addWidget(button)
    listing.currentRowChanged.connect(lambda _row: populate())
    refresh()
    dialog.exec()
