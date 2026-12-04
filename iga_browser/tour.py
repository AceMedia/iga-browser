"""A replayable spotlight tour of the desktop browser."""

STEPS = (
    ("Navigate", "Use Back, Forward and Reload to move through pages. Unavailable directions fade until there is history.", "Back"),
    ("Address and search", "Click here or press Ctrl+L to enter a web address or search.", "Address"),
    ("Your tabs", "Switch pages here, drag tabs to reorder them, or right-click a tab to organise it into a group.", "Tabs"),
    ("Open a tab", "Use + or Ctrl+T to open another page.", "New tab"),
    ("Browse privately", "The shield opens a private tab. Right-click it for privacy and Tor options.", "Private"),
    ("Save a page", "Use the bookmark control to save a page. The optional bookmarks bar is in Settings.", "Bookmark"),
    ("Make IGA yours", "Settings contains appearance, privacy and tab options.", "Settings"),
    ("Developer tools", "Open Developer Tools or a terminal from here. You can dock the inspector or pop it out.", "Developer"),
    ("Help and updates", "Check for updates and replay this tour from Help whenever you need it.", "Help"),
)


def open_tour(window):
    from PyQt6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer
    from PyQt6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
    from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QScrollArea,
                                 QTabBar, QToolButton, QVBoxLayout, QWidget)

    existing = getattr(window, "iga_tour", None)
    if existing is not None:
        existing.raise_()
        return existing

    class Spotlight(QWidget):
        def __init__(self):
            super().__init__(window)
            self.setObjectName("igaTourOverlay")
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.index = 0
            self.target_rect = None
            self.card = QFrame(self)
            self.card.setObjectName("igaTourCard")
            layout = QVBoxLayout(self.card)
            layout.setContentsMargins(16, 14, 16, 14)
            layout.setSpacing(8)
            self.counter = QLabel(self.card)
            self.counter.setObjectName("igaTourCounter")
            self.heading = QLabel(self.card)
            self.heading.setObjectName("igaTourHeading")
            self.heading.setWordWrap(True)
            self.scroll = QScrollArea(self.card)
            self.scroll.setObjectName("igaTourScroll")
            self.scroll.setFrameShape(QFrame.Shape.NoFrame)
            self.scroll.setWidgetResizable(True)
            self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.description = QLabel()
            self.description.setWordWrap(True)
            self.description.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            self.scroll.setWidget(self.description)
            self.skip = QPushButton("Skip tour", self.card)
            self.back = QPushButton("Back", self.card)
            self.next = QPushButton("Next", self.card)
            actions = QHBoxLayout()
            actions.addWidget(self.skip)
            actions.addStretch(1)
            actions.addWidget(self.back)
            actions.addWidget(self.next)
            layout.addWidget(self.counter)
            layout.addWidget(self.heading)
            layout.addWidget(self.scroll, 1)
            layout.addLayout(actions)
            self.skip.clicked.connect(self.finish)
            self.back.clicked.connect(lambda: self.advance(-1))
            self.next.clicked.connect(lambda: self.advance(1))
            shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(self.finish)
            self.shortcut = shortcut
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.position)
            self.timer.start(250)
            window.installEventFilter(self)
            self.setGeometry(window.rect())
            self.show()
            self.raise_()
            self.show_step()
            self.next.setFocus()

        def eventFilter(self, watched, event):
            if watched is window and event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.WindowStateChange):
                QTimer.singleShot(0, self.position)
            return False

        def target(self, key):
            if key == "Settings":
                return getattr(window, "caption_globe", None)
            if key == "Tabs":
                bar = getattr(window, "caption_tabs", None)
                if bar is not None and bar.isVisible():
                    return bar
                side = window.findChild(QListWidget, "igaSideTabs")
                return side if side is not None and side.isVisible() else None
            if key == "Address":
                return window.findChild(QTabBar, "igaAddressTabs")
            if key == "Private":
                return window.findChild(QPushButton, "igaPrivateButton")
            for kind in (QToolButton, QPushButton):
                for item in window.findChildren(kind):
                    if item.isVisible() and item.accessibleName().startswith(key):
                        return item
            return None

        def show_step(self):
            title, text, _target = STEPS[self.index]
            self.counter.setText(f"{self.index + 1} / {len(STEPS)}")
            self.heading.setText(title)
            self.description.setText(text)
            self.description.setAccessibleName(text)
            self.back.setEnabled(self.index > 0)
            self.next.setText("Done" if self.index == len(STEPS) - 1 else "Next")
            self.position()

        def position(self):
            if not self.isVisible():
                return
            self.setGeometry(window.rect())
            target = self.target(STEPS[self.index][2])
            if target is not None and target.isVisible():
                point = target.mapTo(window, QPoint(0, 0))
                self.target_rect = QRectF(point.x(), point.y(), target.width(), target.height()).adjusted(-2, -2, 2, 2)
            else:
                self.target_rect = None
            margin = 12
            width = max(1, min(370, self.width() - margin * 2))
            self.card.setFixedWidth(width)
            self.description.setMinimumHeight(max(44, self.description.heightForWidth(max(1, width - 40))))
            wanted = max(150, self.card.sizeHint().height())
            height = max(1, min(wanted, self.height() - margin * 2))
            self.card.resize(width, height)
            if self.target_rect is None:
                x, y = (self.width() - width) // 2, (self.height() - height) // 2
            else:
                x = round(self.target_rect.center().x() - width / 2)
                below = round(self.target_rect.bottom()) + 12
                above = round(self.target_rect.top()) - height - 12
                y = below if below + height <= self.height() - margin else above
            x = max(margin, min(x, max(margin, self.width() - width - margin)))
            y = max(margin, min(y, max(margin, self.height() - height - margin)))
            self.card.move(x, y)
            self.card.raise_()
            self.update()

        def paintEvent(self, event):
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            shade = QPainterPath()
            shade.addRect(QRectF(self.rect()))
            if self.target_rect is not None:
                shade.addRoundedRect(self.target_rect, 3, 3)
            shade.setFillRule(Qt.FillRule.OddEvenFill)
            painter.fillPath(shade, QColor(0, 0, 0, 155))
            if self.target_rect is not None:
                painter.setPen(QPen(QColor(getattr(window, "caption_accent", "#ff799e")), 2))
                painter.drawRoundedRect(self.target_rect, 3, 3)
                card_rect = self.card.geometry()
                start = self.target_rect.center()
                end = QPoint(max(card_rect.left() + 16, min(round(start.x()), card_rect.right() - 16)),
                             card_rect.top() if card_rect.center().y() > start.y() else card_rect.bottom())
                painter.drawLine(QPoint(round(start.x()), round(self.target_rect.bottom() if end.y() > start.y() else self.target_rect.top())), end)

        def advance(self, amount):
            if self.index + amount >= len(STEPS):
                self.finish()
                return
            self.index = max(0, self.index + amount)
            self.show_step()

        def finish(self):
            self.timer.stop()
            window.removeEventFilter(self)
            if getattr(window, "iga_tour", None) is self:
                window.iga_tour = None
            self.hide()
            self.deleteLater()

    window.iga_tour = Spotlight()
    return window.iga_tour
