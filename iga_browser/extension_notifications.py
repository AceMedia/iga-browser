"""In-window notifications from enabled browser extensions."""

from uuid import uuid4

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout


class ExtensionNotifications:
    def __init__(self, window, dispatch):
        self.window = window
        self.dispatch = dispatch
        self.current = {}

    def run(self, method, args, extension, name):
        if method == "notifications.getPermissionLevel":
            return "granted"
        if method == "notifications.getAll":
            return {key[1]: True for key in self.current if key[0] == extension}
        if method == "notifications.create" and args and isinstance(args[0], dict):
            args = [uuid4().hex, *args]
        if not args or not isinstance(args[0], str):
            raise ValueError("An extension notification ID is required.")
        key = (extension, args[0] or uuid4().hex)
        previous = self.current.get(key)
        if method == "notifications.clear":
            if previous:
                self.close(key)
            return previous is not None
        if method == "notifications.update" and previous is None:
            return False
        if method not in ("notifications.create", "notifications.update") or len(args) != 2:
            raise ValueError("Invalid extension notification request.")
        if not isinstance(args[1], dict):
            raise ValueError("Invalid extension notification options.")
        options = dict(previous[1], **args[1]) if previous else args[1]
        if previous:
            self.close(key, notify=False)
        self.show(key, name, options)
        return True if method == "notifications.update" else key[1]

    def close(self, key, *, notify=True):
        dialog, _ = self.current.pop(key)
        dialog.close()
        if notify:
            self.dispatch(key[0], "notifications.onClosed", key[1], False)

    def show(self, key, name, options):
        extension, notification = key
        dialog = QDialog(self.window)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        dialog.setWindowTitle("Extension notification")
        layout = QVBoxLayout(dialog)
        for value in (name, options.get("title", ""), options.get("message", "")):
            # Text only: anything else an extension sends is shown as nothing.
            label = QLabel(value[:2000] if isinstance(value, str) else "", dialog)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.close)

        def select(event, *details):
            self.dispatch(extension, event, notification, *details)
            dialog.close()

        action = QDialogButtonBox.ButtonRole.ActionRole
        open_notification = buttons.addButton("Open", action)
        open_notification.clicked.connect(lambda: select("notifications.onClicked"))
        choices = options.get("buttons", [])
        if isinstance(choices, list):
            for index, choice in enumerate(choices[:2]):
                title = choice.get("title") if isinstance(choice, dict) else None
                if isinstance(title, str) and title.strip():
                    button = buttons.addButton(title[:80], action)
                    button.clicked.connect(
                        lambda _, index=index: select("notifications.onButtonClicked", index),
                    )

        def closed():
            if self.current.get(key, (None,))[0] is dialog:
                self.current.pop(key)
                self.dispatch(extension, "notifications.onClosed", notification, True)

        dialog.finished.connect(closed)
        self.current[key] = (dialog, options)
        dialog.show()
