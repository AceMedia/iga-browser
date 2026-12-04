"""A replayable tour of the desktop browser."""

STEPS = (
    ("Get around", "Press Ctrl+L to type an address. Use Ctrl+T to open a page, Ctrl+W to close it "
     "and Ctrl+Tab to switch between pages. Ctrl+Shift+T reopens the last closed web page in this session. "
     "IGA keeps up to 12 desktop web tabs open."),
    ("Make the start page yours", "Use the bookmark icon to keep a useful page. Your bookmarks "
     "appear on the local start page and stay available between sessions."),
    ("Choose what stays", "Use Settings to decide whether to keep site logins and history. "
     "IGA keeps site logins on this device by default. It blocks third-party storage and known trackers. "
     "Use the shield beside the new-tab button to open a temporary private tab."),
    ("Find the desktop tools", "Use Settings → Appearance for the colour theme, Developer → Developer Tools "
     "to inspect your current page, or Help → Browser tour to replay this guide."),
)


def open_tour(window):
    from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWizard, QWizardPage

    tour = QWizard(window)
    tour.setWindowTitle("IGA Browser tour")
    tour.setWizardStyle(QWizard.WizardStyle.ModernStyle)
    tour.setButtonText(QWizard.WizardButton.FinishButton, "Done")
    tour.resize(490, 300)
    for title, body in STEPS:
        page = QWizardPage()
        page.setTitle(title)
        layout = QVBoxLayout(page)
        label = QLabel(body)
        label.setWordWrap(True)
        layout.addWidget(label)
        layout.addStretch()
        tour.addPage(page)
    tour.exec()
