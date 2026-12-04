"""Exercise the packaged local terminal and its rendered colours on macOS."""
import tempfile
from pathlib import Path

from . import desktop


def run():
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtGui import QTextCursor

    outcome = []
    with tempfile.TemporaryDirectory(prefix="iga-terminal-smoke-", ignore_cleanup_errors=True) as folder:
        settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
        settings.setValue("iga_keep_site_data", False)
        settings.setValue("restore_tabs", False)
        settings.sync()

        def ready(app, window):
            attempts = [0]
            pane = [None]

            def finish(success):
                outcome.append(success)
                if pane[0] is not None:
                    pane[0].disconnect()
                app.exit(0 if success else 1)

            def check():
                attempts[0] += 1
                if attempts[0] == 1:
                    window.open_terminal()
                    if len(window.terminal_tabs) != 1:
                        return finish(False)
                    title, pane[0] = window.terminal_tabs[0]
                    if title != "Local terminal" or pane[0].appearance["opacity"] != 50:
                        return finish(False)
                    pane[0].write("printf '\\033[38;2;18;171;86mIGA_COLOUR_FIXTURE\\033[0m\\n'\r")
                document = pane[0].document()
                cursor = document.find("IGA_COLOUR_FIXTURE")
                while not cursor.isNull():
                    found_end = cursor.selectionEnd()
                    probe = QTextCursor(document)
                    probe.setPosition(cursor.selectionStart() + 1)
                    if probe.charFormat().foreground().color().name() == "#12ab56":
                        return finish(True)
                    cursor.setPosition(found_end)
                    cursor = document.find("IGA_COLOUR_FIXTURE", cursor)
                if attempts[0] >= 150:
                    finish(False)

            timer = QTimer(window)
            timer.timeout.connect(check)
            timer.start(100)

        desktop.main([], folder=Path(folder), on_ready=ready)
    return 0 if outcome == [True] else 1
