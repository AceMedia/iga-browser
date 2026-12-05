"""Paint terminal output in the same fixed cells reported to the pseudoterminal."""
import math

from PyQt6.QtCore import QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget
from wcwidth import wcswidth


_DARK = (
    "#11141c", "#ec636c", "#77c991", "#e4b567", "#7aabff", "#dc8eff", "#77d8dc", "#dce2ed",
    "#778296", "#ff8890", "#a1e8b1", "#f8dc98", "#a5c5ff", "#edb0ff", "#a1f2f3", "#ffffff",
)
_LIGHT = (
    "#11141c", "#a83241", "#236a36", "#795616", "#2456a2", "#79357e", "#176473", "#485268",
    "#5c6674", "#be2f45", "#276934", "#795616", "#2456a2", "#87358e", "#176473", "#263447",
)
_COLOURS = (
    "black red green brown blue magenta cyan white "
    "brightblack brightred brightgreen brightyellow brightblue brightmagenta brightcyan brightwhite"
).split()

# Horizontal, vertical and junction strokes drawn to the grid edges. Heavy strokes
# use the same endpoints so a light line can connect to a heavy border.
_LINES = dict(zip("─│┌┐└┘├┤┬┴┼━┃┏┓┗┛┣┫┳┻╋╭╮╰╯",
                  ("lr", "ud", "rd", "ld", "ru", "lu", "urd", "uld", "lrd", "lru", "lrud") * 2
                  + ("rd", "ld", "ru", "lu")))
_HEAVY = "━┃┏┓┗┛┣┫┳┻╋"


class TerminalGrid(QWidget):
    padding = 4

    def __init__(self, parent, screen):
        super().__init__(parent)
        self.screen = screen
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setObjectName("igaSshTerminal")
        self.setAccessibleName("Terminal")
        self.start = self.end = None
        self.selecting = False
        self.setCursor(Qt.CursorShape.IBeamCursor)

    def configure_grid(self, values, dark):
        font = (QFont(values["font"]) if values["font"]
                else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        font.setFixedPitch(True)
        font.setPointSize(values["size"])
        self.setFont(font)
        metrics = QFontMetricsF(font, self)
        self.cell_width = math.ceil(metrics.horizontalAdvance("M"))
        self.cell_height = math.ceil(metrics.lineSpacing())
        self.baseline = (self.cell_height - metrics.height()) / 2 + metrics.ascent()
        self.foreground = QColor("#e9edf7" if dark else "#172231")
        self.background = QColor("#0b0f17" if dark else "#eaf0f6")
        self.opacity = values["opacity"]
        self.opaque_fullscreen = values.get("opaque_fullscreen", True)
        self.colours = dict(zip(_COLOURS, map(QColor, _DARK if dark else _LIGHT)))
        self.colours["yellow"] = self.colours["brown"]
        self.styles = {}

    def dimensions(self):
        return (
            max(2, (self.height() - 2 * self.padding) // self.cell_height),
            max(2, (self.width() - 2 * self.padding) // self.cell_width),
        )

    def colours_for(self, cell):
        def colour(name, default):
            return self.colours.get(name) or (
                QColor("#" + name) if len(name) == 6 and name != "default" else default)

        foreground = colour(cell.fg, self.foreground)
        background = colour(cell.bg, self.background)
        return (background, foreground) if cell.reverse else (foreground, background)

    def background_colour(self):
        colour = QColor(self.background)
        if not (self.opaque_fullscreen and self.screen.primary is not None):
            colour.setAlpha(round(self.opacity * 255 / 100))
        return colour

    def cell_rect(self, row, column):
        return QRect(self.padding + column * self.cell_width, self.padding + row * self.cell_height,
                     self.cell_width, self.cell_height)

    def paintEvent(self, event):
        painter = QPainter(self)
        damage = event.rect()
        painter.fillRect(damage, self.background_colour())
        first = max(0, (damage.top() - self.padding) // self.cell_height)
        last = min(self.screen.lines, (damage.bottom() - self.padding) // self.cell_height + 1)
        selected = self.selection()
        cursor = self.screen.cursor
        for row in range(first, last):
            line = self.screen.buffer[row]
            # Explicit backgrounds and selection are painted before text, including wide characters.
            background_cells = (range(self.screen.columns) if selected is not None
                                else (column for column in line if column < self.screen.columns))
            for column in background_cells:
                cell = line.get(column, self.screen.default_char)
                marked = selected is not None and selected[0] <= (row, column) <= selected[1]
                if marked:
                    painter.fillRect(self.cell_rect(row, column), self.palette().highlight())
                elif cell.reverse or cell.bg != "default":
                    painter.fillRect(self.cell_rect(row, column), self.colours_for(cell)[1])
            for column, cell in line.items():
                if column >= self.screen.columns or not cell.data or cell.data.isspace():
                    continue
                marked = selected is not None and selected[0] <= (row, column) <= selected[1]
                foreground = self.palette().highlightedText().color() if marked else self.colours_for(cell)[0]
                self.draw_cell(painter, cell, self.cell_rect(row, column), foreground)
            if row == cursor.y and self.hasFocus() and not cursor.hidden:
                rect = self.cell_rect(row, min(cursor.x, self.screen.columns - 1))
                painter.fillRect(rect.x(), rect.bottom() - 1, rect.width(), 2, self.foreground)

    def draw_cell(self, painter, cell, rect, colour):
        glyph = cell.data
        painter.setPen(colour)
        if glyph in _LINES:
            point = QPointF(rect.x() + rect.width() // 2, rect.y() + rect.height() // 2)
            ends = {"l": QPointF(rect.left(), point.y()), "r": QPointF(rect.right(), point.y()),
                    "u": QPointF(point.x(), rect.top()), "d": QPointF(point.x(), rect.bottom())}
            pen = QPen(colour, 2 if glyph in _HEAVY else 1)
            painter.setPen(pen)
            for side in _LINES[glyph]:
                painter.drawLine(point, ends[side])
            return
        code = ord(glyph) if len(glyph) == 1 else 0
        if 0x2800 <= code <= 0x28ff:
            radius = max(0.65, min(rect.width() / 7, rect.height() / 12))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            for bit, (x, y) in enumerate(((0, 0), (0, 1), (0, 2), (1, 0),
                                           (1, 1), (1, 2), (0, 3), (1, 3))):
                if (code - 0x2800) & (1 << bit):
                    centre = QPointF(rect.x() + (x + .5) * rect.width() / 2,
                                     rect.y() + (y + .5) * rect.height() / 4)
                    painter.drawEllipse(centre, radius, radius)
            return
        key = cell.bold, cell.italics, cell.underscore, cell.strikethrough
        if key not in self.styles:
            font = self.font()
            font.setBold(key[0])
            font.setItalic(key[1])
            font.setUnderline(key[2])
            font.setStrikeOut(key[3])
            self.styles[key] = font
        painter.setFont(self.styles[key])
        span = max(1, wcswidth(glyph))
        painter.save()
        painter.setClipRect(QRect(rect.x(), rect.y(), rect.width() * span, rect.height()))
        painter.drawText(QPointF(rect.x(), rect.y() + self.baseline), glyph)
        painter.restore()

    def selection(self):
        return tuple(sorted((self.start, self.end))) if self.start != self.end else None

    def cell_at(self, point):
        return (min(self.screen.lines - 1, max(0, int(point.y() - self.padding) // self.cell_height)),
                min(self.screen.columns - 1, max(0, int(point.x() - self.padding) // self.cell_width)))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self.setFocus()
        self.start = self.end = self.cell_at(event.position())
        self.selecting = True
        self.update()

    def mouseMoveEvent(self, event):
        if self.selecting:
            self.end = self.cell_at(event.position())
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.selecting = False

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def selected_text(self):
        selected = self.selection()
        if not selected:
            return ""
        (top, first), (bottom, last) = selected
        rows = []
        for row in range(top, bottom + 1):
            line = self.screen.buffer[row]
            start = first if row == top else 0
            end = last + 1 if row == bottom else self.screen.columns
            rows.append("".join(line.get(col, self.screen.default_char).data for col in range(start, end)).rstrip())
        return "\n".join(rows)

    def copy(self):
        if text := self.selected_text():
            QApplication.clipboard().setText(text)
