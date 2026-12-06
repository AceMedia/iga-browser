"""Native browser pages and the small, explicit set of public addresses for them."""

PAGES = {
    "iga:about": "About IGA",
    "iga:settings": "Settings",
    "iga:graphics": "Browser graphics",
}
ALIASES = {
    "about:about": "iga:about",
    "about:version": "iga:about",
    "about:settings": "iga:settings",
    "about:preferences": "iga:settings",
    "about:support": "iga:about",
    "about:gpu": "iga:graphics",
}


def address(text):
    key = text.lower().rstrip("/")
    for name in PAGES:
        if key in (name, name.replace(":", "://")):
            return name
    return ALIASES.get(key)


def marker(address):
    return "data:text/html,%3Ctitle%3EIGA%3C%2Ftitle%3E#" + address


def renderer_recovery(reload_page):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

    page = QScrollArea()
    page.setObjectName("igaInternalPage")
    page.setAccessibleName("Page stopped")
    page.setFrameShape(QFrame.Shape.NoFrame)
    page.setWidgetResizable(True)
    body = QWidget()
    body.setObjectName("igaInternalBody")
    page.setWidget(body)
    layout = QVBoxLayout(body)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(12)
    title = QLabel("Page stopped")
    font = title.font()
    font.setBold(True)
    font.setPointSize(20)
    title.setFont(font)
    layout.addWidget(title)
    message = QLabel("Reload this tab to try opening the page again.")
    message.setWordWrap(True)
    layout.addWidget(message)
    retry = QPushButton("Reload page")
    retry.clicked.connect(reload_page)
    layout.addWidget(retry, alignment=Qt.AlignmentFlag.AlignLeft)
    page.setFocusProxy(retry)
    layout.addStretch()
    return page


def create(address, window, browser):
    import platform

    from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR, Qt
    from PyQt6.QtWebEngineCore import qWebEngineChromiumVersion, qWebEngineVersion
    from PyQt6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QLabel, QLineEdit, QPushButton,
                                 QRadioButton, QScrollArea, QVBoxLayout, QWidget)

    from . import updates

    page = QScrollArea()
    page.setObjectName("igaInternalPage")
    page.setAccessibleName(PAGES[address])
    page.setFrameShape(QFrame.Shape.NoFrame)
    page.setWidgetResizable(True)
    body = QWidget()
    body.setObjectName("igaInternalBody")
    page.setWidget(body)
    layout = QVBoxLayout(body)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(14)

    def heading(text, size, parent_layout):
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        font.setPointSize(size)
        label.setFont(font)
        parent_layout.addWidget(label)

    def button(text, callback):
        item = QPushButton(text)
        item.clicked.connect(lambda _checked: callback())
        layout.addWidget(item, alignment=Qt.AlignmentFlag.AlignLeft)

    heading(PAGES[address], 20, layout)
    if address == "iga:about":
        details = (
            ("IGA", updates.CURRENT),
            ("Operating system", f"{platform.system()} {platform.release()} ({platform.machine()})"),
            ("Chromium", qWebEngineChromiumVersion()),
            ("Qt WebEngine", qWebEngineVersion()),
            ("Qt / PyQt", f"{QT_VERSION_STR} / {PYQT_VERSION_STR}"),
            ("Python", platform.python_version()),
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        for index, (name, value) in enumerate(details):
            grid.addWidget(QLabel(name), index, 0)
            field = QLabel(value)
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(field, index, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        for action in getattr(window, "iga_about_actions", ()):
            if action.isEnabled():
                button(action.text(), action.trigger)
        button("Browser graphics", lambda: browser.open_graphics())
        button("Settings", lambda: browser.agent_navigate("iga:settings"))
        button("Release notes", lambda: browser.open_external(updates.CHANGELOG))
    else:
        search = QLineEdit()
        search.setAccessibleName("Search settings")
        search.setPlaceholderText("Search settings")
        layout.addWidget(search)
        sections = []

        def actions(menu, prefix=""):
            for action in menu.actions():
                if action.isSeparator() or not action.isVisible():
                    continue
                label = action.text().replace("&", "").split("\t", 1)[0]
                if action.menu():
                    yield from actions(action.menu(), prefix + label + " / ")
                else:
                    yield action, prefix + label

        menu = window.iga_settings_menu
        root_actions = []
        grouped = [("General and privacy", root_actions)]
        for action in menu.actions():
            if action.menu():
                grouped.append((action.text().replace("&", ""), list(actions(action.menu()))))
            elif action.isVisible() and not action.isSeparator() and not action.property("iga_internal_settings"):
                root_actions.append((action, action.text().replace("&", "")))
        if getattr(window, "iga_update_settings", ()):
            grouped.append(("Updates", [(action, action.text()) for action in window.iga_update_settings]))

        for name, entries in grouped:
            if not entries:
                continue
            section = QWidget()
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(0, 0, 0, 8)
            heading(name, 13, section_layout)
            rows = []
            for action, text in entries:
                if action.isCheckable():
                    if action.actionGroup() and action.actionGroup().isExclusive():
                        control = QRadioButton(text)
                        control.setAutoExclusive(False)
                    else:
                        control = QCheckBox(text)
                else:
                    control = QPushButton(text)

                # Use Qt receiver ownership so deleting this page also disconnects its actions.
                control.setEnabled(action.isEnabled())
                action.enabledChanged.connect(control.setEnabled)
                if action.isCheckable():
                    control.setChecked(action.isChecked())
                    action.toggled.connect(control.setChecked)
                def activate(_checked, command=action, widget=control):
                    command.trigger()
                    if command.isCheckable():
                        widget.setChecked(command.isChecked())

                control.clicked.connect(activate)
                section_layout.addWidget(control, alignment=Qt.AlignmentFlag.AlignLeft)
                rows.append((control, f"{name} {text}".casefold()))
            layout.addWidget(section)
            sections.append((section, rows))
        empty = QLabel("No settings match your search.")
        empty.hide()
        layout.addWidget(empty)

        def filter_settings(text):
            terms = text.casefold().split()
            found = False
            for section, rows in sections:
                section_has_match = False
                for control, keywords in rows:
                    match = all(term in keywords for term in terms)
                    control.setVisible(match)
                    section_has_match |= match
                section.setVisible(section_has_match)
                found |= section_has_match
            empty.setVisible(not found)

        search.textChanged.connect(filter_settings)
    layout.addStretch()
    return page
