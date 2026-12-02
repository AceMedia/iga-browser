"""Exercise IGA's Windows caption and address-row geometry with real Qt widgets."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows custom caption")
class DesktopChromeTests(unittest.TestCase):
    def test_address_editing_and_blank_caption_drag(self):
        from PyQt6.QtCore import QPoint, QTimer, Qt
        from PyQt6.QtGui import QWindow
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QLineEdit, QPushButton, QTabBar

        from iga_browser import desktop

        outcome = []

        def ready(app, window):
            def check():
                try:
                    page = window.centralWidget()
                    caption = window.findChild(QTabBar, "igaCaptionTabs")
                    address = page.findChild(QTabBar, "igaAddressTabs")
                    editor = page.findChild(QLineEdit, "tabfield")
                    controls = page.findChildren(QPushButton, "igaNavigationButton")
                    self.assertEqual(len(controls), 6)
                    geometry = [button.geometry() for button in controls]
                    window_width = window.width()
                    address_width = address.tabRect(address.currentIndex()).width()
                    page.key_act("address")
                    QTest.qWait(100)
                    self.assertTrue(editor.isVisible() and editor.hasFocus())
                    self.assertEqual(window.width(), window_width)
                    self.assertEqual(address.tabRect(address.currentIndex()).width(), address_width)
                    self.assertEqual([button.geometry() for button in controls], geometry)
                    self.assertTrue(all(button.isVisible() for button in controls))
                    with patch.object(QWindow, "startSystemMove", return_value=True) as move:
                        blank = QPoint(caption.width() - 5, caption.height() // 2)
                        self.assertEqual(caption.tabAt(blank), -1)
                        QTest.mouseClick(caption, Qt.MouseButton.LeftButton, pos=blank)
                        move.assert_called_once()
                        QTest.mouseClick(caption, Qt.MouseButton.LeftButton, pos=caption.tabRect(0).center())
                        move.assert_called_once()
                    outcome.append(None)
                except Exception as error:
                    outcome.append(error)
                finally:
                    window.close()

            def when_ready():
                if window.centralWidget().findChild(QLineEdit, "tabfield") is None:
                    QTimer.singleShot(100, when_ready)
                else:
                    check()

            QTimer.singleShot(100, when_ready)
            QTimer.singleShot(10000, app.quit)

        with tempfile.TemporaryDirectory() as folder:
            desktop.main([], folder=Path(folder), on_ready=ready)
        self.assertTrue(outcome, "IGA address row did not open")
        if outcome[0] is not None:
            raise outcome[0]
