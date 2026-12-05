"""One-time browser setup for fresh profiles and existing users."""
from .browser import SEARCH_CHOICES


def open_setup(parent, settings):
    from PyQt6.QtWidgets import (QCheckBox, QComboBox, QLabel, QRadioButton,
                                 QVBoxLayout, QWizard, QWizardPage)

    wizard = QWizard(parent)
    wizard.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
    wizard.setWindowTitle("Set up IGA")
    wizard.setObjectName("igaOnboarding")
    wizard.setMinimumWidth(490)
    wizard.setButtonText(QWizard.WizardButton.CancelButton, "Keep my settings")
    wizard.setButtonText(QWizard.WizardButton.FinishButton, "Save setup")
    modes = {}

    choice = QWizardPage(wizard)
    choice.setTitle("Choose how IGA should browse")
    layout = QVBoxLayout(choice)
    for key, title, description in (
        ("private", "Private-focused browsing", "Use temporary site data and keep history and tab restoration off."),
        ("regular", "Regular browsing", "Keep site logins and remember visited pages for address suggestions."),
        ("custom", "Custom setup", "Choose the site data, history and search settings yourself."),
    ):
        button = QRadioButton(title, choice)
        modes[key] = button
        hint = QLabel(description, choice)
        hint.setWordWrap(True)
        layout.addWidget(button)
        layout.addWidget(hint)
    modes["custom"].setChecked(True)
    wizard.setPage(0, choice)

    class Storage(QWizardPage):
        def initializePage(self):
            custom = modes["custom"].isChecked()
            for control in toggles.values():
                control.setVisible(custom)
            summary.setVisible(not custom)
            summary.setText("Regular tabs will use temporary site data and leave history and tab restoration off."
                            if modes["private"].isChecked()
                            else "IGA will keep site logins and use local browsing history for address suggestions.")
            self.setTitle("Site data and history" if custom else "Confirm your setup")

        def nextId(self):
            return 2 if modes["custom"].isChecked() else -1

    storage = Storage(wizard)
    storage.setTitle("Site data and history")
    storage_layout = QVBoxLayout(storage)
    summary = QLabel(storage)
    summary.setWordWrap(True)
    storage_layout.addWidget(summary)
    toggles = {}
    for key, title, default in (
        ("iga_keep_site_data", "Keep site logins and data", True),
        ("iga_history", "Save regular browsing history for suggestions", False),
        ("restore_tabs", "Remember regular tabs for the next launch", False),
        ("iga_allow_tracking", "Allow third-party cookies and known trackers", False),
    ):
        control = QCheckBox(title, storage)
        control.setChecked(settings.value(key, default, type=bool))
        storage_layout.addWidget(control)
        toggles[key] = control
    wizard.setPage(1, storage)

    search = QWizardPage(wizard)
    search.setTitle("Address bar search")
    search_layout = QVBoxLayout(search)
    engine = QComboBox(search)
    for key, name in SEARCH_CHOICES:
        if key != "custom" or settings.value("iga_search_custom", ""):
            engine.addItem(name, key)
    position = engine.findData(settings.value("iga_search", "google"))
    engine.setCurrentIndex(max(position, 0))
    explanation = QLabel("Choose which service receives searches typed into the address bar.", search)
    explanation.setWordWrap(True)
    search_layout.addWidget(explanation)
    search_layout.addWidget(engine)
    wizard.setPage(2, search)

    accepted = bool(wizard.exec())
    if accepted:
        if modes["custom"].isChecked():
            changes = {key: control.isChecked() for key, control in toggles.items()}
            changes["iga_search"] = engine.currentData()
            if changes["iga_keep_site_data"]:
                changes["iga_clear_on_close"] = False
        elif modes["private"].isChecked():
            changes = {"iga_keep_site_data": False, "iga_clear_on_close": False,
                       "iga_history": False, "restore_tabs": False,
                       "iga_allow_tracking": False}
        else:
            changes = {"iga_keep_site_data": True, "iga_clear_on_close": False, "iga_history": True}
        for key, value in changes.items():
            settings.setValue(key, value)
    settings.setValue("browser_setup_seen", True)
    settings.sync()
    return accepted
