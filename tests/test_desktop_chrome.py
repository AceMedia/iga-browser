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
        from PyQt6.QtCore import QAbstractAnimation, QPoint, QSettings, QTimer, Qt
        from PyQt6.QtGui import QFontMetrics, QPalette, QWindow
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QLabel, QLineEdit, QListWidget, QMenu, QPushButton, QTabBar, QToolButton, QWidget
        from PyQt6.QtWebEngineWidgets import QWebEngineView

        from iga_browser import desktop
        from iga_browser.navigation import ReloadButton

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
                    close_slot = caption.tabButton(0, QTabBar.ButtonPosition.RightSide)
                    close = close_slot.findChild(QToolButton, "igaTabClose")
                    self.assertIsNotNone(close)
                    self.assertEqual((close.width(), close.height()), (16, 16))
                    close_pos = close.mapTo(caption, QPoint(0, 0))
                    tab_rect = caption.tabRect(0)
                    self.assertEqual(tab_rect.right() - (close_pos.x() + close.width() - 1), 10)
                    self.assertEqual(close_pos.y() - tab_rect.top(), 10)
                    QTest.mouseMove(caption, QPoint(0, 0))
                    QTest.qWait(30)
                    normal_image = close.grab().toImage()
                    ratio = normal_image.devicePixelRatio()
                    normal = normal_image.pixelColor(round(9 * ratio), round(2 * ratio)).name()
                    close.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
                    close.style().unpolish(close)
                    close.style().polish(close)
                    QTest.qWait(60)
                    hover_image = close.grab().toImage()
                    hovered = hover_image.pixelColor(round(9 * ratio), round(2 * ratio)).name()
                    self.assertNotEqual(normal, "#777980")
                    self.assertNotEqual(normal, hovered)
                    self.assertEqual(hovered, "#d84550")
                    close.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
                    controls = [button for button in page.findChildren(QPushButton, "igaNavigationButton")
                                if button.isVisible()]
                    profile = page.findChild(QWebEngineView).page().profile()
                    self.assertTrue(window.settings["iga_keep_site_data"])
                    self.assertTrue(profile.isOffTheRecord())
                    self.assertEqual(len(controls), 5)
                    reload_button = next(button for button in controls if isinstance(button, ReloadButton))
                    for _ in range(120):
                        if reload_button.accessibleName() == "Reload (Ctrl+R)":
                            break
                        QTest.qWait(50)
                    self.assertEqual(reload_button.accessibleName(), "Reload (Ctrl+R)")
                    ready_icon = reload_button.grab().toImage()
                    reload_button.click()
                    self.assertEqual(reload_button.spin.state(), QAbstractAnimation.State.Running)
                    reload_button.spin.setCurrentTime(reload_button.spin.duration() // 3)
                    self.assertNotEqual(reload_button.grab().toImage(), ready_icon)
                    reload_button.spin.setCurrentTime(reload_button.spin.duration())
                    window.reduce_motion = True
                    reload_button.click()
                    self.assertEqual(reload_button.spin.state(), QAbstractAnimation.State.Stopped)
                    window.reduce_motion = False
                    geometry = [button.geometry() for button in controls]
                    window_width = window.width()
                    address_width = address.tabRect(address.currentIndex()).width()
                    page.key_act("address")
                    QTest.qWait(100)
                    self.assertTrue(editor.isVisible() and editor.hasFocus())
                    address_text = page.findChild(QLabel, "igaAddressText")
                    self.assertEqual(editor.font().pixelSize(), address_text.font().pixelSize())
                    self.assertEqual(editor.selectedText(), "")
                    label_position = address_text.mapTo(address, QPoint(0, 0))
                    self.assertEqual(editor.pos(), label_position - QPoint(2, 1))
                    self.assertEqual(editor.height(), address_text.height())
                    self.assertEqual(editor.width(), address_text.width() + 2)
                    editor.selectAll()
                    QTest.keyClicks(editor, "https://https")
                    self.assertEqual(editor.text(), "https://https")
                    QTest.qWait(40)
                    image = address.grab().toImage()
                    scale = image.devicePixelRatio()
                    origin = editor.mapTo(address, QPoint(0, 0))
                    metrics = QFontMetrics(editor.font())
                    cursor = editor.cursorRect()
                    start = origin.x() + cursor.x() + cursor.width() // 2 - metrics.horizontalAdvance(editor.text())
                    host = start + metrics.horizontalAdvance("https://")
                    width = metrics.horizontalAdvance("h")
                    background = image.pixelColor(round((origin.x() + editor.width() - 3) * scale),
                                                  round((origin.y() + editor.height() - 3) * scale))

                    def ink(x):
                        total = 0
                        for px in range(max(0, round(x * scale)), min(image.width(), round((x + width) * scale))):
                            for py in range(round(origin.y() * scale), round((origin.y() + editor.height()) * scale)):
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
                    self.assertEqual(private.accessibleName(), "New private tab")
                    self.assertFalse(private.icon().isNull())
                    new_tab = next(button for button in window.findChildren(QPushButton)
                                   if button.accessibleName() == "New tab")
                    self.assertFalse(new_tab.icon().isNull())
                    self.assertEqual(new_tab.text(), "")
                    self.assertEqual(new_tab.parentWidget(), private.parentWidget())
                    self.assertEqual(new_tab.geometry().right() + 1, private.geometry().left())
                    private.click()
                    self.assertEqual(caption.count(), 2)
                    self.assertTrue(page.agent_is_private())
                    self.assertTrue(page.agent_view().page().profile().isOffTheRecord())
                    private_view = page.agent_view()
                    caption.moveTab(1, 0)
                    self.assertTrue(page.agent_is_private())
                    self.assertIs(page.agent_view(), private_view)
                    page.close_caption_tab(0)
                    self.assertEqual(caption.count(), 1)
                    self.assertFalse(page.agent_is_private())
                    for name in ("igaMinimiseButton", "igaWindowButton"):
                        for button in window.findChildren(QPushButton, name):
                            self.assertEqual(button.width(), button.height())
                    self.assertEqual(page.geometry().bottom(), window.contentsRect().bottom())
                    settings_button = window.caption_globe
                    with patch.object(QWindow, "startSystemMove", return_value=True) as move:
                        QTest.mouseMove(settings_button, settings_button.rect().center())
                        QTest.qWait(100)
                        QTest.mouseClick(settings_button, Qt.MouseButton.LeftButton,
                                         pos=settings_button.rect().center())
                        self.assertIs(app.activePopupWidget(), window.settings_menu)
                        move.assert_not_called()
                    window.settings_menu.close()
                    QTest.keyClick(settings_button, Qt.Key.Key_Space)
                    self.assertIs(app.activePopupWidget(), window.settings_menu)
                    window.settings_menu.close()
                    globe = window.caption_globe.grab().toImage()
                    divider = globe.pixelColor(globe.width() - 1, 2)
                    self.assertNotEqual(divider, globe.pixelColor(globe.width() - 1 - math.ceil(globe.devicePixelRatio()), 2))
                    menus = [button.accessibleName() for button in window.findChildren(QToolButton, "igaMenuButton")]
                    self.assertNotIn("Privacy", menus)
                    self.assertIn("Help", menus)
                    self.assertTrue(any(action.text() == "Open private window" for action in window.privacy_menu.actions()))
                    self.assertTrue(any(action.text() == "Tor settings…" for action in window.privacy_menu.actions()))
                    for title in ("Minimise", "Maximise or restore", "Close"):
                        button = next((item for item in window.findChildren(QPushButton)
                                       if item.accessibleName() == title), None)
                        if button is not None:
                            self.assertEqual(button.text(), "")
                            icon = button.grab().toImage()
                            background = icon.pixelColor(2, 2)
                            self.assertTrue(any(icon.pixelColor(x, y) != background
                                                for x in range(icon.width() // 3, icon.width() * 2 // 3)
                                                for y in range(icon.height() // 3, icon.height() * 2 // 3)))
                    maximise = next((item for item in window.findChildren(QPushButton)
                                     if item.accessibleName() == "Maximise or restore"), None)
                    if maximise is not None:
                        before = maximise.grab().toImage()
                        maximise.click()
                        app.processEvents()
                        self.assertTrue(window.isMaximized())
                        self.assertNotEqual(before, maximise.grab().toImage())
                        maximise.click()
                        app.processEvents()
                        self.assertFalse(window.isMaximized())
                    minimise = window.findChild(QPushButton, "igaMinimiseButton")
                    if minimise is not None:
                        control_divider = window.findChild(QWidget, "igaCaptionControlDivider")
                        self.assertEqual(control_divider.width(), 1)
                        self.assertEqual(control_divider.geometry().right() + 1, minimise.geometry().left())
                        image = control_divider.grab().toImage()
                        self.assertEqual(image.pixelColor(0, 2), divider)
                    progress = window.findChild(QWidget, "igaTransferProgress")
                    self.assertFalse(progress.isVisible())
                    window.set_transfer_progress("downloads", 25, 100)
                    self.assertTrue(progress.isVisible())
                    indicator = window.findChild(QLabel, "igaTransferLabel")
                    self.assertTrue(indicator.isVisible())
                    self.assertEqual(indicator.accessibleName(), "Download and update progress")
                    indicator_image = indicator.grab().toImage()
                    indicator_scale = indicator_image.devicePixelRatio()
                    border_pixel = indicator_image.pixelColor(0, round(2 * indicator_scale))
                    self.assertEqual(border_pixel.name(), window.caption_divider)
                    icon_x = round(14 * indicator_scale)
                    icon_y = round(((indicator.height() - 16) // 2) * indicator_scale)
                    icon_pixel = indicator_image.pixelColor(icon_x, icon_y)
                    self.assertNotEqual(icon_pixel, indicator_image.pixelColor(round(4 * indicator_scale), icon_y))
                    self.assertEqual(progress.height(), 1)
                    self.assertEqual(progress.geometry().bottom(), progress.parentWidget().height() - 1)
                    self.assertIn("25%", progress.toolTip())
                    window.set_transfer_progress("update", 50, 100)
                    self.assertIn("37%", progress.toolTip())
                    window.set_transfer_progress("update")
                    self.assertIn("25%", progress.toolTip())
                    window.set_transfer_progress("downloads")
                    self.assertFalse(progress.isVisible())
                    window.set_transfer_progress("update", 25, 100)
                    self.assertTrue(indicator.isVisible())
                    self.assertEqual(indicator.grab().toImage().pixelColor(icon_x, icon_y), icon_pixel)
                    window.set_transfer_progress("update")
                    self.assertFalse(indicator.isVisible())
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
                    live_view = page.agent_view()
                    drag_start = caption.tabRect(3).center()
                    drag_end = caption.tabRect(0).center()
                    QTest.mousePress(caption, Qt.MouseButton.LeftButton, pos=drag_start)
                    QTest.mouseMove(caption, drag_end, delay=80)
                    QTest.mouseRelease(caption, Qt.MouseButton.LeftButton, pos=drag_end)
                    QTest.qWait(100)
                    self.assertEqual(caption.currentIndex(), 0)
                    self.assertIs(page.agent_view(), live_view)
                    page.select_caption_tab(0)
                    self.assertIs(page.agent_view(), live_view)
                    caption.moveTab(0, 3)
                    self.assertEqual(caption.currentIndex(), 3)
                    self.assertIs(page.agent_view(), live_view)
                    for index in range(caption.count() - 1):
                        self.assertEqual(caption.tabRect(index).right() + 1, caption.tabRect(index + 1).left())
                    caption.customContextMenuRequested.emit(caption.tabRect(1).center())
                    popup = app.activePopupWidget()
                    self.assertIsInstance(popup, QMenu)
                    self.assertIn("Close other tabs", [action.text() for action in popup.actions()])
                    popup.close()
                    window.set_tab_location("left")
                    QTest.qWait(100)
                    side = window.findChild(QListWidget, "igaSideTabs")
                    self.assertTrue(side.isVisible())
                    self.assertEqual(new_tab.parentWidget(), private.parentWidget())
                    self.assertEqual(new_tab.geometry().right() + 1, private.geometry().left())
                    self.assertEqual(side.count(), 4)
                    side_row = side.itemWidget(side.item(1))
                    QTest.mouseClick(side_row, Qt.MouseButton.LeftButton, pos=QPoint(30, 15))
                    self.assertEqual(side.currentRow(), 1)
                    side_row = side.itemWidget(side.item(1))
                    side_close = side_row.findChild(QToolButton, "igaTabClose")
                    self.assertIsNotNone(side_close)
                    self.assertEqual((side_close.width(), side_close.height()), (16, 16))
                    self.assertEqual(side_row.width() - side_close.geometry().right() - 1, 10)
                    self.assertEqual(side_close.y(), 10)
                    side_close.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
                    side_close.style().unpolish(side_close)
                    side_close.style().polish(side_close)
                    side_image = side_close.grab().toImage()
                    side_ratio = side_image.devicePixelRatio()
                    self.assertEqual(side_image.pixelColor(round(9 * side_ratio), round(2 * side_ratio)).name(), "#d84550")
                    side_close.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
                    side_close.click()
                    QTest.qWait(100)
                    self.assertEqual(side.count(), 3)
                    window.set_tab_location("top")
                    QTest.qWait(100)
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
                    print("Desktop chrome assertion:", repr(error), flush=True)
                    outcome.append(error)
                finally:
                    watchdog.stop()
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
            watchdog = QTimer(window)
            watchdog.setSingleShot(True)
            watchdog.timeout.connect(app.quit)
            watchdog.start(45000)

        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
            settings.setValue("iga_clear_on_close", True)
            settings.sync()
            desktop.main([], folder=Path(folder), on_ready=ready)
        self.assertTrue(outcome, "IGA address row did not open")
        if outcome[0] is not None:
            raise outcome[0]
