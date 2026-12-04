"""The reload button's short animation, shared by desktop browsing modes."""

from PyQt6.QtCore import QEasingCurve, QRect, Qt, QVariantAnimation
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QPushButton, QStyle, QStyleOptionButton, QStylePainter


class ReloadButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.spin_icon = QIcon()
        self.spin = QVariantAnimation(self)
        self.spin.setDuration(260)
        self.spin.setStartValue(0.0)
        self.spin.setEndValue(360.0)
        self.spin.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self.spin.valueChanged.connect(lambda _angle: self.update())
        self.spin.finished.connect(self.update)

    def start_spin(self):
        if getattr(self.window(), "reduce_motion", False):
            return
        self.cancel_spin()
        self.spin_icon = self.icon()
        self.spin.start()

    def cancel_spin(self):
        self.spin.stop()
        self.update()

    def paintEvent(self, event):
        if (self.spin.state() != QVariantAnimation.State.Running
                or getattr(self.window(), "reduce_motion", False)):
            super().paintEvent(event)
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.icon = QIcon()
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(self.spin.currentValue())
        width, height = self.iconSize().width(), self.iconSize().height()
        icon_rect = QRect(-(width // 2), -(height // 2), width, height)
        self.spin_icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
