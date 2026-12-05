"""Check fixed-cell drawing and verify terminal appearance survives a fresh settings read."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyte
from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from iga_browser import terminal
from iga_browser.terminal_grid import TerminalGrid

app = QApplication([])
with TemporaryDirectory() as folder:
    path = str(Path(folder) / "settings.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    settings.setValue("iga_search", "duckduckgo")
    appearance = {**terminal.APPEARANCE_DEFAULTS, "size": 14, "opacity": 86, "scheme": "dark"}
    assert terminal.save_appearance(settings, appearance)
    settings = QSettings(path, QSettings.Format.IniFormat)
    assert terminal.load_appearance(settings) == appearance
    assert settings.value("iga_search") == "duckduckgo"

screen = pyte.Screen(12, 5)
screen.primary = None
stream = pyte.Stream(screen)
stream.feed("\x1b[38;2;18;171;86m┌──┐\r\n│⣿ │\r\n└──┘\x1b[0m")
grid = TerminalGrid(None, screen)
grid.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
grid.configure_grid(appearance, dark=True)
grid.resize(grid.cell_width * 12 + 8, grid.cell_height * 5 + 8)
assert grid.dimensions() == (5, 12)
assert grid.background_colour().alpha() == 219
screen.primary = object()
assert grid.background_colour().alpha() == 255
grid.show()
app.processEvents()
image = grid.grab().toImage()
scale = image.devicePixelRatio()
colour = QColor("#12ab56")
first = grid.cell_rect(0, 1)
last = grid.cell_rect(0, 2)
y = round((first.y() + grid.cell_height // 2) * scale)
for x in range(round(first.left() * scale), round(last.right() * scale)):
    assert image.pixelColor(x, y) == colour
braille = grid.cell_rect(1, 1)
assert image.pixelColor(round((braille.x() + grid.cell_width / 4) * scale),
                        round((braille.y() + grid.cell_height / 8) * scale)) == colour
grid.start, grid.end = (0, 0), (0, 3)
assert grid.selected_text() == "┌──┐"
stream.feed("\x1bc")
screen.primary = None
assert grid.background_colour().alpha() == 219
print("PASS continuous terminal borders, positioned Braille dots, selection, reset and saved opacity")
