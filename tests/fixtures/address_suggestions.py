import os, sys, tempfile, json
from pathlib import Path
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = '--disable-gpu'
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PyQt6.QtCore import QSettings, QTimer, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLineEdit
from iga_browser import desktop, browser

result = []
with tempfile.TemporaryDirectory(prefix='iga-suggest-', ignore_cleanup_errors=True) as folder:
    folder = Path(folder)
    settings = QSettings(str(folder / 'settings.ini'), QSettings.Format.IniFormat)
    settings.setValue('iga_history', True)
    settings.sync()
    browser.add_visit(folder, 'https://example.com/first', 'Example site', 1, True)
    browser.add_visit(folder, 'https://www.google.com/search?q=cats+and+dogs', 'Search', 2, True)
    def ready(app, window):
        def check():
            try:
                view = window.centralWidget()
                if view.agent_view() is None:
                    QTimer.singleShot(100, check)
                    return
                view.key_act('address')
                field = view.findChild(QLineEdit, 'tabfield')
                field.clear()
                QTest.keyClicks(field, 'youtube')
                assert field.text() == 'youtube.com' and field.selectedText() == '.com'
                QTest.keyClicks(field, ' music')
                assert field.text() == 'youtube music'
                field.clear()
                QTest.keyClicks(field, 'cats')
                app.processEvents()
                comp = field.completer()
                assert comp.model().stringList() == ['cats and dogs'], comp.model().stringList()
                assert field.isVisible() and comp.popup().isVisible()
                field.clear()
                QTest.keyClicks(field, 'example')
                app.processEvents()
                assert comp.model().stringList() == ['https://example.com/first']
                index = comp.completionModel().index(0, 0)
                comp.popup().setCurrentIndex(index)
                if '--keyboard' in sys.argv:
                    QTest.keyClick(comp.popup(), Qt.Key.Key_Return)
                else:
                    QTest.mouseClick(comp.popup().viewport(), Qt.MouseButton.LeftButton, pos=comp.popup().visualRect(index).center())
                # WebEngine navigation is asynchronous and can take longer on a busy runner.
                for _ in range(100):
                    if view.agent_view().url().toString().startswith('https://example.com/first'):
                        break
                    QTest.qWait(50)
                assert view.agent_view().url().toString().startswith('https://example.com/first'), (view.agent_view().url().toString()[:100], field.isVisible(), comp.popup().isVisible())
                view.open_private_tab()
                app.processEvents()
                assert not comp.popup().isVisible() and comp.model().stringList() == []
                view.key_act('address')
                field.clear()
                QTest.keyClicks(field, 'example')
                app.processEvents()
                assert comp.model().stringList() == []
                assert browser.to_url('some words', browser.search_template(browser.DEFAULTS['iga_search'])) == ('search', 'https://www.google.com/search?q=some+words')
                result.append('PASS suggestions, private exclusion, Google default')
            except Exception as error:
                import traceback
                traceback.print_exc()
                result.append('FAIL ' + repr(error))
            window.close()
        QTimer.singleShot(400, check)
        QTimer.singleShot(15000, window.close)
    desktop.main([], folder=folder, on_ready=ready)
print(result)
if not result or not result[0].startswith('PASS'):
    raise SystemExit(1)
