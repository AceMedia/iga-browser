"""Exercise IGA's caption, address row and pop-up menus with real Qt widgets."""
import os
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class DesktopChromeTests(unittest.TestCase):
    def test_address_editing_and_blank_caption_drag(self):
        if sys.platform.startswith("linux"):
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import PyQt6.QtWebEngineWidgets
        except ModuleNotFoundError as error:
            if error.name == "PyQt6":
                self.skipTest(str(error))
            raise
        from PyQt6.QtCore import QPoint, QSettings, QTimer, Qt
        from PyQt6.QtGui import QFontMetrics, QPalette, QWindow
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QLabel, QLineEdit, QMenu, QPushButton, QTabBar, QToolButton, QWidget
        from PyQt6.QtWebEngineWidgets import QWebEngineView

        from iga_browser import desktop

        outcome = []

        def ready(app, window):
            def check():
                try:
                    page = window.centralWidget()
                    caption = window.findChild(QTabBar, "igaCaptionTabs")
                    address = page.findChild(QTabBar, "igaAddressTabs")
                    editor = page.findChild(QLineEdit, "tabfield")
                    mark = window.findChild(QToolButton, "igaSiteInfo")
                    self.assertEqual(mark.iconSize().width(), 16)
                    self.assertEqual(mark.iconSize().height(), 16)
                    controls = [button for button in page.findChildren(QPushButton, "igaNavigationButton")
                                if button.isVisible()]
                    profile = page.findChild(QWebEngineView).page().profile()
                    self.assertTrue(window.settings["iga_keep_site_data"])
                    self.assertTrue(profile.isOffTheRecord())
                    self.assertEqual(len(controls), 5)
                    geometry = [button.geometry() for button in controls]
                    window_width = window.width()
                    address_width = address.tabRect(address.currentIndex()).width()
                    page.key_act("address")
                    QTest.qWait(100)
                    self.assertTrue(editor.isVisible() and editor.hasFocus())
                    address_text = page.findChild(QLabel, "igaAddressText")
                    self.assertEqual(editor.font().pixelSize(), address_text.font().pixelSize())
                    editor.selectAll()
                    QTest.keyClicks(editor, "https://https")
                    self.assertEqual(editor.text(), "https://https")
                    QTest.qWait(40)
                    image = editor.grab().toImage()
                    scale = image.devicePixelRatio()
                    metrics = QFontMetrics(editor.font())
                    cursor = editor.cursorRect()
                    start = cursor.x() + cursor.width() // 2 - metrics.horizontalAdvance(editor.text())
                    host = start + metrics.horizontalAdvance("https://")
                    width = metrics.horizontalAdvance("h")
                    background = editor.palette().color(QPalette.ColorRole.Base)

                    def ink(x):
                        total = 0
                        for px in range(max(0, round(x * scale)), min(image.width(), round((x + width) * scale))):
                            for py in range(image.height()):
                                colour = image.pixelColor(px, py)
                                total += sum(abs(a - b) for a, b in zip(colour.getRgb()[:3], background.getRgb()[:3]))
                        return total

                    faded, normal = ink(start), ink(host)
                    self.assertGreater(normal, 0)
                    self.assertLess(faded, normal * 0.8)
                    self.assertGreater(faded, normal * 0.2)
                    self.assertEqual(window.width(), window_width)
                    self.assertEqual(address.tabRect(address.currentIndex()).width(), address_width)
                    self.assertEqual([button.geometry() for button in controls], geometry)
                    self.assertTrue(all(button.isVisible() for button in controls))
                    self.assertTrue(all(button.width() == button.height() for button in controls))
                    private = window.findChild(QPushButton, "igaPrivateButton")
                    self.assertEqual(private.text(), "Private tab")
                    private.click()
                    self.assertEqual(caption.count(), 2)
                    self.assertTrue(page.agent_is_private())
                    self.assertTrue(page.agent_view().page().profile().isOffTheRecord())
                    page.close_caption_tab(1)
                    self.assertEqual(caption.count(), 1)
                    self.assertFalse(page.agent_is_private())
                    routed = []
                    window.route_onion = routed.append
                    page.agent_navigate("first.onion/path")
                    QTest.qWait(50)
                    self.assertEqual(routed, ["http://first.onion/path"])
                    self.assertFalse(any(".onion" in url for url in page.session_urls()))
                    for name in ("igaMinimiseButton", "igaWindowButton"):
                        for button in window.findChildren(QPushButton, name):
                            self.assertEqual(button.width(), button.height())
                    self.assertEqual(page.geometry().bottom(), window.contentsRect().bottom())
                    globe = window.caption_globe.grab().toImage()
                    divider = globe.pixelColor(globe.width() - 1, 2)
                    self.assertNotEqual(divider, globe.pixelColor(globe.width() - 1 - math.ceil(globe.devicePixelRatio()), 2))
                    minimise = window.findChild(QPushButton, "igaMinimiseButton")
                    if minimise is not None:
                        image = minimise.grab().toImage()
                        self.assertEqual(image.pixelColor(0, 2), divider)
                    progress = window.findChild(QWidget, "igaTransferProgress")
                    self.assertFalse(progress.isVisible())
                    window.set_transfer_progress("downloads", 25, 100)
                    self.assertTrue(progress.isVisible())
                    self.assertEqual(progress.height(), 1)
                    self.assertEqual(progress.geometry().bottom(), progress.parentWidget().height() - 1)
                    self.assertIn("25%", progress.toolTip())
                    window.set_transfer_progress("update", 50, 100)
                    self.assertIn("37%", progress.toolTip())
                    window.set_transfer_progress("update")
                    self.assertIn("25%", progress.toolTip())
                    window.set_transfer_progress("downloads")
                    self.assertFalse(progress.isVisible())
                    row = address.parentWidget()
                    segments = [*controls[:3], address, *controls[3:]]
                    for left, right in zip(segments, segments[1:]):
                        self.assertEqual(left.mapTo(row, QPoint(left.width(), 0)).x(),
                                         right.mapTo(row, QPoint(0, 0)).x())
                    for count in range(2, 5):
                        page.key_act("new")
                        QTest.qWait(80)
                        self.assertEqual(caption.count(), count)
                        self.assertEqual(window.width(), window_width)
                        self.assertEqual(address.tabRect(address.currentIndex()).width(), address_width)
                    for index in range(caption.count() - 1):
                        self.assertEqual(caption.tabRect(index).right() + 1, caption.tabRect(index + 1).left())
                    caption.customContextMenuRequested.emit(caption.tabRect(1).center())
                    popup = app.activePopupWidget()
                    self.assertIsInstance(popup, QMenu)
                    self.assertIn("Close other tabs", [action.text() for action in popup.actions()])
                    popup.close()
                    address.setFocus()
                    controls[-1].click()
                    popup = app.activePopupWidget()
                    self.assertIsInstance(popup, QMenu)
                    self.assertTrue(popup.actions())
                    popup.close()
                    site_info = page.findChild(QToolButton, "igaSiteInfo")
                    site_info.click()
                    popup = app.activePopupWidget()
                    self.assertIsInstance(popup, QMenu)
                    self.assertTrue(popup.actions())
                    popup.close()
                    if sys.platform == "win32":
                        check_caption_drag(caption, QWindow)
                    if sys.platform != "darwin":
                        grips = window.findChildren(QWidget, "igaResizeGrip")
                        self.assertEqual(len(grips), 8)
                        for width, height in ((window.width(), window.height()), (720, 480)):
                            window.resize(width, height)
                            QTest.qWait(40)
                            with patch.object(QWindow, "startSystemResize", return_value=True) as resize:
                                for x, h in ((1, Qt.Edge.LeftEdge), (width // 2, Qt.Edge(0)),
                                             (width - 2, Qt.Edge.RightEdge)):
                                    for y, v in ((1, Qt.Edge.TopEdge), (height // 2, Qt.Edge(0)),
                                                 (height - 2, Qt.Edge.BottomEdge)):
                                        if not (h or v):
                                            continue
                                        point = QPoint(x, y)
                                        grip = window.childAt(point)
                                        self.assertIn(grip, grips)
                                        QTest.mouseClick(grip, Qt.MouseButton.LeftButton,
                                                         pos=grip.mapFrom(window, point))
                                        self.assertEqual(resize.call_args.args, (h | v,))
                                self.assertEqual(resize.call_count, 8)
                    outcome.append(None)
                except Exception as error:
                    outcome.append(error)
                finally:
                    window.close()

            def check_caption_drag(caption, handle_type):
                with patch.object(handle_type, "startSystemMove", return_value=True) as move:
                    header = caption.parentWidget()
                    blank = QPoint(header.width() // 2, header.height() // 2)
                    QTest.mouseClick(header, Qt.MouseButton.LeftButton, pos=blank)
                    move.assert_called_once()
                    QTest.mouseClick(caption, Qt.MouseButton.LeftButton, pos=caption.tabRect(0).center())
                    move.assert_called_once()

            def when_ready():
                if window.centralWidget().findChild(QLineEdit, "tabfield") is None:
                    QTimer.singleShot(100, when_ready)
                else:
                    check()

            QTimer.singleShot(100, when_ready)
            QTimer.singleShot(10000, app.quit)

        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
            settings.setValue("iga_clear_on_close", True)
            settings.sync()
            desktop.main([], folder=Path(folder), on_ready=ready)
        self.assertTrue(outcome, "IGA address row did not open")
        if outcome[0] is not None:
            raise outcome[0]
