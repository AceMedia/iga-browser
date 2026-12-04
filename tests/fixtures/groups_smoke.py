"""Exercise same-window group operations on real Qt browser widgets."""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from PyQt6.QtCore import QEvent, QPointF, QSettings, QTimer, Qt, QUrl
from PyQt6.QtGui import QDrag, QMouseEvent
from PyQt6.QtWidgets import QLabel, QLineEdit, QListWidget, QMenu, QPushButton, QTabBar
from PyQt6.QtTest import QTest
from iga_browser import desktop

outcome = []
with tempfile.TemporaryDirectory(prefix='iga-groups-fixture-', ignore_cleanup_errors=True) as folder:
    settings = QSettings(str(Path(folder) / 'settings.ini'), QSettings.Format.IniFormat)
    settings.setValue('iga_history', True)
    settings.sync()
    def ready(app, window):
        def check():
            try:
                page = window.centralWidget()
                if page.findChild(QLineEdit, 'tabfield') is None:
                    QTimer.singleShot(100, check)
                    return
                page.key_act('new')
                page.key_act('new')
                assert len(page.caption_groups()) == 3
                page.select_caption_tab(2)
                original = page.agent_view()
                group = page.create_caption_group(0, 'Research', '#72c6e8')
                page.assign_caption_group(2, group)
                memberships = page.caption_groups()
                assert [item.key if item else None for item in memberships] == [group, group, None]
                page.select_caption_tab(1)
                assert page.agent_view() is original
                tabs = window.findChild(QTabBar, 'igaCaptionTabs')
                assert 'Research' in tabs.tabToolTip(0)
                tabs.customContextMenuRequested.emit(tabs.tabRect(0).center())
                menus = tabs.findChildren(QMenu)
                assert any(any(action.text() == 'Tab group' for action in menu.actions()) for menu in menus)
                assert any(any(action.text() == 'Remove tab from group' for action in menu.actions()) for menu in menus)
                for menu in menus:
                    menu.close()
                QTest.qWait(80)
                start, end = tabs.tabRect(2).center(), tabs.tabRect(1).center()
                QTest.mousePress(tabs, Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(tabs, end, delay=80)
                QTest.mouseRelease(tabs, Qt.MouseButton.LeftButton, pos=end)
                QTest.qWait(80)
                assert [item.key if item else None for item in page.caption_groups()] == [group, group, group]
                page.assign_caption_group(tabs.currentIndex(), None)
                assert [item.key if item else None for item in page.caption_groups()] == [group, group, None]
                page.rename_caption_group(group, 'Reading')
                assert 'Reading' in tabs.tabToolTip(0)
                QTest.qWait(80)
                if '--screenshot' in sys.argv:
                    print('Tab widths', tabs.width(), tabs.sizeHint().width(),
                          [tabs.tabRect(i).width() for i in range(tabs.count())], flush=True)
                    window.grab().save(str(Path(__file__).with_name('group-top.png')))
                slot = tabs.tabButton(0, QTabBar.ButtonPosition.LeftSide)
                handle = slot.findChild(QPushButton) if slot else None
                assert handle is not None and handle.accessibleName() == 'Drag group Reading'
                press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(1, 1), Qt.MouseButton.LeftButton,
                                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                move = QMouseEvent(QEvent.Type.MouseMove, QPointF(50, 1), Qt.MouseButton.NoButton,
                                   Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                handle.mousePressEvent(press)
                with patch.object(QDrag, 'exec', return_value=Qt.DropAction.MoveAction) as drag:
                    handle.mouseMoveEvent(move)
                    drag.assert_called_once()
                event = Mock()
                event.source.return_value = handle
                event.mimeData.return_value.hasFormat.return_value = True
                event.position.return_value = QPointF(-5, -5)
                tabs.dropEvent(event)
                event.acceptProposedAction.assert_called_once()
                QTest.qWait(30)
                assert [item.key if item else None for item in page.caption_groups()] == [None, group, group]
                window.set_tab_location('left')
                QTest.qWait(50)
                sidebar = window.findChild(QListWidget, 'igaSideTabs')
                side_handle = next(button for button in sidebar.findChildren(QPushButton)
                                   if button.accessibleName() == 'Drag group Reading')
                appearance = next(menu for menu in window.findChildren(QMenu) if menu.title() == 'Appearance')
                light = next(action for action in appearance.actions() if action.text() == 'Light')
                light.trigger()
                QTest.qWait(30)
                assert window.caption_text == '#26212a'
                assert any('#26212a' in label.styleSheet() for label in sidebar.findChildren(QLabel))
                dark = next(action for action in appearance.actions() if action.text() == 'Dark')
                dark.trigger()
                QTest.qWait(30)
                side_handle = next(button for button in sidebar.findChildren(QPushButton)
                                   if button.accessibleName() == 'Drag group Reading')
                if '--screenshot' in sys.argv:
                    window.grab().save(str(Path(__file__).with_name('group-side.png')))
                side_event = Mock()
                side_event.source.return_value = side_handle
                side_event.mimeData.return_value.hasFormat.return_value = True
                side_event.position.return_value = QPointF(sidebar.visualItemRect(sidebar.item(0)).center())
                sidebar.dropEvent(side_event)
                side_event.acceptProposedAction.assert_called_once()
                QTest.qWait(30)
                assert [item.key if item else None for item in page.caption_groups()] == [group, group, None]
                window.set_tab_location('top')
                QTest.qWait(80)
                start, end = tabs.tabRect(1).center(), tabs.tabRect(2).center()
                QTest.mousePress(tabs, Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(tabs, end, delay=80)
                QTest.mouseRelease(tabs, Qt.MouseButton.LeftButton, pos=end)
                QTest.qWait(80)
                assert [item.key if item else None for item in page.caption_groups()] == [group, None, None]
                page.select_caption_tab(0)
                page.open_private_tab()
                assert page.agent_is_private()
                assert page.agent_view().page().profile().isOffTheRecord()
                page.agent_view().setHtml('<title>Private fixture</title>',
                                          QUrl('http://127.0.0.1:9/iga-private-fixture'))
                deadline = time.monotonic() + 5
                while ('iga-private-fixture' not in page.agent_view().url().toString()
                       and time.monotonic() < deadline):
                    QTest.qWait(50)
                assert window.settings['iga_history']
                assert 'iga-private-fixture' in page.agent_view().url().toString()
                assert all('iga-private-fixture' not in url for url in page.session_urls())
                history = Path(folder) / 'history.json'
                assert not history.exists() or 'iga-private-fixture' not in history.read_text()
                assert any(item and item.key == group for item in page.caption_groups())
                page.dissolve_caption_group(group)
                assert all(item is None for item in page.caption_groups())
                outcome.append('PASS: group, reorder, ungroup and private-tab lifecycle')
            except Exception as error:
                import traceback
                traceback.print_exc()
                outcome.append('FAIL: ' + repr(error))
            finally:
                window.close()
        QTimer.singleShot(300, check)
        QTimer.singleShot(15000, app.quit)

    desktop.main([], folder=Path(folder), on_ready=ready)
if not outcome or not outcome[0].startswith('PASS:'):
    raise SystemExit(outcome[0] if outcome else 'FAIL: browser did not initialise')
print(outcome[0])
