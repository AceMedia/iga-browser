"""Exercise same-window group operations on real Qt browser widgets."""
import os
import sys
import tempfile
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = '--disable-gpu --no-sandbox'
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QLineEdit, QMenu, QTabBar
from iga_browser import desktop

outcome = []
with tempfile.TemporaryDirectory(prefix='iga-groups-fixture-', ignore_cleanup_errors=True) as folder:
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
                page.rename_caption_group(group, 'Reading')
                assert 'Reading' in tabs.tabToolTip(0)
                page.move_caption_tab(1, 2)
                assert [item.key if item else None for item in page.caption_groups()] == [group, None, None]
                page.select_caption_tab(0)
                page.open_private_tab()
                assert page.agent_is_private()
                assert page.agent_view().page().profile().isOffTheRecord()
                assert any(item and item.key == group for item in page.caption_groups())
                page.dissolve_caption_group(group)
                assert all(item is None for item in page.caption_groups())
                outcome.append('PASS: group, reorder, ungroup and private-tab lifecycle')
            except Exception as error:
                outcome.append('FAIL: ' + repr(error))
            finally:
                window.close()
        QTimer.singleShot(300, check)
        QTimer.singleShot(15000, app.quit)

    desktop.main([], folder=Path(folder), on_ready=ready)
if not outcome or not outcome[0].startswith('PASS:'):
    raise SystemExit(outcome[0] if outcome else 'FAIL: browser did not initialise')
print(outcome[0])
