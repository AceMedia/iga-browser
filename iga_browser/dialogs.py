"""IGA message, confirmation and input dialogs."""


def style_sheet(palette, highlight):
    return """
        QDialog#igaModal { background: $bg; border: 1px solid $border; }
        QFrame#igaModalHeader { background: $card; border-top: 2px solid $highlight; border-bottom: 1px solid $border; }
        QLabel#igaModalTitle { color: $text; background: transparent; font-weight: bold; font-size: 15px; }
        QLabel#igaModalOrigin { color: $muted; background: transparent; }
        QLabel#igaModalMessage { color: $text; }
        QFrame#igaModalActions { background: $card; border-top: 1px solid $border; }
        QDialog#igaModal QPushButton { background: $bg; color: $text; border: 1px solid $border; padding: 6px 13px; }
        QDialog#igaModal QPushButton:hover { background: $border; }
        QDialog#igaModal QPushButton:default, QDialog#igaModal QPushButton:focus { border: 1px solid $accent; }
        QDialog#igaModal QPlainTextEdit, QDialog#igaModal QLineEdit, QDialog#igaModal QComboBox {
            background: $bg; color: $text; border: 1px solid $border; padding: 5px;
            selection-background-color: $accent; selection-color: $bg;
        }
        QDialog#igaModal QComboBox QAbstractItemView {
            selection-background-color: $accent; selection-color: $bg;
        }
        QDialog#igaModal QLineEdit:focus, QDialog#igaModal QComboBox:focus { border: 1px solid $accent; }
        QDialog#igaModal QToolButton { background: transparent; color: $text; border: 1px solid transparent; }
        QDialog#igaModal QToolButton:hover, QDialog#igaModal QToolButton:focus { border-color: $accent; }
    """.replace("$highlight", highlight).replace("$bg", palette["bg"]).replace("$card", palette["card"]).replace(
        "$text", palette["text"]).replace("$muted", palette["muted"]).replace("$border", palette["border"]).replace(
        "$accent", palette["accent"])


def _show(parent, title, message, choices, default, *, origin=None, text=None, items=None,
          current=0, details=None, labels=(), max_length=None):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QGuiApplication, QPalette, QTextOption
    from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFrame,
                                 QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QToolButton, QVBoxLayout)

    class Header(QFrame):
        def mousePressEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                handle = self.window().windowHandle()
                if handle is not None and handle.startSystemMove():
                    event.accept()
                    return
            super().mousePressEvent(event)

    dialog = QDialog(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
    dialog.setObjectName("igaModal")
    dialog.setWindowTitle(title)
    dialog.setAccessibleName(title)
    if parent is not None:
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
    screen = parent.screen() if parent is not None else QGuiApplication.primaryScreen()
    dialog.setFixedWidth(min(500, screen.availableGeometry().width() - 32) if screen else 480)
    if not QApplication.instance().styleSheet():
        palette = dialog.palette()
        role = QPalette.ColorRole
        colors = {key: palette.color(value).name() for key, value in (
            ("bg", role.Window), ("card", role.Base), ("text", role.WindowText),
            ("muted", role.WindowText), ("border", role.Mid), ("accent", role.Highlight),
        )}
        dialog.setStyleSheet(style_sheet(colors, colors["accent"]))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(1, 1, 1, 1)
    layout.setSpacing(0)
    header = Header(dialog)
    header.setObjectName("igaModalHeader")
    heading = QHBoxLayout(header)
    heading.setContentsMargins(14, 6, 7, 6)
    name = QLabel(title, header)
    name.setObjectName("igaModalTitle")
    name.setTextFormat(Qt.TextFormat.PlainText)
    name.setWordWrap(True)
    heading.addWidget(name, 1)
    close = QToolButton(header)
    close.setText("×")
    close.setAccessibleName("Close dialog")
    close.setFixedSize(30, 28)
    close.clicked.connect(dialog.reject)
    heading.addWidget(close)
    layout.addWidget(header)

    body = QVBoxLayout()
    body.setContentsMargins(15, 13, 15, 14)
    body.setSpacing(8)
    layout.addLayout(body)
    if origin is not None:
        source = QLabel(origin, dialog)
        source.setObjectName("igaModalOrigin")
        source.setTextFormat(Qt.TextFormat.PlainText)
        source.setWordWrap(True)
        source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(source)

    def read_only(value, height, name):
        field = QPlainTextEdit(dialog)
        field.setPlainText(value)
        field.setReadOnly(True)
        field.setAccessibleName(name)
        field.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        field.setFixedHeight(height)
        return field

    if len(message) > 300 or message.count("\n") > 4 or any(len(word) > 32 for word in message.split()):
        body.addWidget(read_only(message, 140, "Message"))
    else:
        description = QLabel(message, dialog)
        description.setObjectName("igaModalMessage")
        description.setTextFormat(Qt.TextFormat.PlainText)
        description.setWordWrap(True)
        description.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(description)

    field = None
    if text is not None:
        field = QLineEdit(dialog)
        if max_length is not None:
            field.setMaxLength(max_length)
        field.setText(text)
        field.setAccessibleName("Response")
        field.selectAll()
    elif items is not None:
        field = QComboBox(dialog)
        field.addItems(items)
        field.setCurrentIndex(current)
        field.setAccessibleName(message)
    if field is not None:
        body.addWidget(field)

    if details:
        toggle = QToolButton(dialog)
        toggle.setText("Show details")
        toggle.setCheckable(True)
        box = read_only(details, 150, "Details")
        box.hide()
        toggle.toggled.connect(box.setVisible)
        toggle.toggled.connect(lambda visible: toggle.setText("Hide details" if visible else "Show details"))
        body.addWidget(toggle, 0, Qt.AlignmentFlag.AlignLeft)
        body.addWidget(box)

    footer = QFrame(dialog)
    footer.setObjectName("igaModalActions")
    actions = QHBoxLayout(footer)
    actions.setContentsMargins(12, 8, 12, 8)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton(choices.value), parent=footer)
    actions.addWidget(buttons)
    layout.addWidget(footer)
    for button, label in labels:
        buttons.button(QDialogButtonBox.StandardButton(button.value)).setText(label)
    main = buttons.button(QDialogButtonBox.StandardButton(default.value))
    for button in buttons.buttons():
        button.setAutoDefault(False)
    main.setDefault(True)
    buttons.clicked.connect(lambda button: dialog.done(buttons.standardButton(button).value))
    (field or main).setFocus()
    result = dialog.exec()
    value = field.currentText() if items is not None else field.text() if field is not None else ""
    dialog.deleteLater()
    return result, value


def information(parent, title, message, *, details=None):
    from PyQt6.QtWidgets import QMessageBox

    button = QMessageBox.StandardButton.Ok
    _show(parent, title, message, button, button, details=details)


def warning(parent, title, message):
    information(parent, title, message)


def question(parent, title, message, buttons=None, default=None, *, accept=None, decline=None, origin=None):
    from PyQt6.QtWidgets import QMessageBox

    button = QMessageBox.StandardButton
    labels = tuple((choice, label) for choice, label in ((button.Yes, accept), (button.No, decline)) if label)
    result, _value = _show(parent, title, message, buttons or (button.Yes | button.No),
                           default or button.No, labels=labels, origin=origin)
    return button(result) if result else button.No


def get_text(parent, title, message, *, text="", origin=None, max_length=None):
    from PyQt6.QtWidgets import QMessageBox

    button = QMessageBox.StandardButton
    result, value = _show(parent, title, message, button.Ok | button.Cancel, button.Ok,
                          text=text, origin=origin, max_length=max_length)
    return (value, True) if result == button.Ok.value else ("", False)


def get_item(parent, title, message, items, current):
    from PyQt6.QtWidgets import QMessageBox

    button = QMessageBox.StandardButton
    result, value = _show(parent, title, message, button.Ok | button.Cancel, button.Ok, items=items, current=current)
    return (value, True) if result == button.Ok.value else ("", False)


def website_origin(url):
    from PyQt6.QtCore import QUrl

    host = url.host()
    if not host:
        return "Local file" if url.isLocalFile() else "Unknown website origin"
    host = f"[{host}]" if ":" in host else bytes(QUrl.toAce(host)).decode("ascii") or host
    port = f":{url.port()}" if url.port() >= 0 else ""
    return f"{url.scheme()}://{host}{port}"


def website_alert(parent, message, origin):
    from PyQt6.QtWidgets import QMessageBox

    button = QMessageBox.StandardButton.Ok
    _show(parent, "Website message", message, button, button, origin=website_origin(origin))


def website_confirm(parent, message, origin, *, leaving=False):
    from PyQt6.QtWidgets import QMessageBox

    return question(parent, "Leave this page?" if leaving else "Website confirmation",
                    "Changes you made may not be saved." if leaving else message,
                    origin=website_origin(origin),
                    accept="Leave page" if leaving else "OK",
                    decline="Stay" if leaving else "Cancel") == QMessageBox.StandardButton.Yes


def website_prompt(parent, message, origin, text, *, max_length=None):
    return get_text(parent, "Website prompt", message, text=text, origin=website_origin(origin), max_length=max_length)


def website_request(parent, kind, origin, message, text="", *, max_length=None):
    """Return an accepted flag and input for a request from a website."""
    if kind == "Alert":
        website_alert(parent, message, origin)
        return True, ""
    if kind in ("Confirm", "Beforeunload"):
        return website_confirm(parent, message, origin, leaving=kind == "Beforeunload"), ""
    if kind == "Prompt":
        value, accepted = website_prompt(parent, message, origin, text, max_length=max_length)
        return accepted, value
    return False, ""
