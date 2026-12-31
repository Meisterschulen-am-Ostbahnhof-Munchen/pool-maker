"""Oberflaeche von Pool Maker: Projekte ansehen und Eigenschaften aendern.

    python -m poolmaker.gui [Projekt.jvp | Pool.iop]
"""
from __future__ import annotations

import html
import os
import sys
from pathlib import Path

from PIL.ImageQt import ImageQt
from PySide6.QtCore import (QEvent, QLibraryInfo, QPoint, QRect, QRectF, QSettings, QSignalBlocker, QSortFilterProxyModel, Qt, QTimer,
                            QTranslator, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QCursor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QStandardItem,
                           QStandardItemModel)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFileDialog,
                               QFormLayout, QGraphicsScene,
                               QGraphicsView, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenuBar, QMessageBox,
                               QPushButton, QSpinBox, QStyledItemDelegate, QTableView, QTableWidget, QTableWidgetItem, QTabWidget, QTreeWidget,
                               QToolTip, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import __version__, copying, masks, pictures, transfer
from .document import Document, DocumentError, Row
from .edit import EditError
from .fields import PLACE, PLACED, escape, options, unescape
from .iop import SINCE, TYPES
from . import language
from .language import shown, tr
from .objects import DRAWN, KINDS, accepts
from .palette import PALETTE, color_index
from .render import BACK, PLACES, key_pages, navigation_keys
from .settings import Settings
from .terminal import TerminalError, load_terminal
from .translations import CHARSETS
from .validate import NULL

ID = Qt.ItemDataRole.UserRole
ROW = ID + 1  # Zeile aus document.rows
ICON = Path(__file__).with_name("icon.ico")
LEVEL_COLORS = {"error": "#c62828", "warning": "#b26a00", "hint": "#1565c0"}


def swatch(rgb, size=14) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(*rgb))
    painter = QPainter(pixmap)
    painter.setPen(QColor("#666"))
    painter.drawRect(0, 0, size - 1, size - 1)
    painter.end()
    return QIcon(pixmap)


class Canvas(QGraphicsView):
    """Zeigt ein Bild. Ein Klick waehlt das vorderste Objekt, ein weiterer das umgebende.

    movable: Auswahl ziehen (Umschalt: nur waagerecht oder senkrecht, Esc bricht ab) oder mit den
    Pfeiltasten verschieben (Umschalt: 10 Pixel). Ohne Auswahl wandert das aeusserste Objekt. Mehrere waehlt Strg+Klick, ein Rahmen ab einer
    freien Stelle oder Strg+A. Sie liegen immer im selben Elternobjekt."""
    picked = Signal(int)
    picked_many = Signal(list)              # Areas
    moved = Signal(list, int, int, bool)    # Areas, dx, dy, mit den Pfeiltasten
    placed = Signal(float, float)           # Klick, waehrend placing gesetzt ist
    KEYS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}

    def __init__(self, movable=False):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor("#2b2e34"))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.movable = movable
        self.placing = False  # der naechste Klick bestimmt nur eine Stelle
        self.areas, self.frames, self.selected, self.path = [], [], None, ()
        self.active = None  # die gewaehlte Stelle, falls das Objekt mehrfach vorkommt
        self.group = []     # Stellen der Mehrfachauswahl, sonst leer
        self.start = None   # Punkt, an dem die Maus gedrueckt wurde
        self.drag, self.ghosts, self.band, self.late_pick, self.pixmap = [], [], None, None, None
        self.below = []     # Stellen unter dem letzten Klick

    def show_image(self, image, areas):
        self.clear(keep=True)
        self.pixmap = QPixmap.fromImage(ImageQt(image).copy())
        self.scene().addPixmap(self.pixmap)
        self.scene().setSceneRect(-20, -20, self.pixmap.width() + 40, self.pixmap.height() + 40)
        self.areas = areas
        self._mark()

    def clear(self, keep=False):
        self.scene().clear()
        self.areas, self.frames, self.ghosts, self.drag, self.band, self.start = [], [], [], [], None, None
        if not keep:
            self.active, self.group = None, []

    @staticmethod
    def spot(area):
        return area and (area.path, area.parent, area.slot, area.key)

    def select(self, oid):
        self.selected, self.group = oid, []
        self._mark()

    def select_many(self, areas):
        self.group, self.active, self.selected = list(areas), areas[-1], areas[-1].path[-1]
        self._mark()

    def _mark(self):
        for frame in self.frames:
            self.scene().removeItem(frame)
        self.frames = []
        if self.group:  # nach dem Neuzeichnen haben die Stellen neue Lagen
            spots = [self.spot(area) for area in self.group]
            found = self.group = [area for area in self.areas if self.spot(area) in spots]
            strong = found
        else:
            found = [area for area in self.areas if area.path[-1] == self.selected]
            strong = [area for area in found if self.spot(area) == self.spot(self.active)][:1] or found[:1]
        self.active = next((area for area in strong if self.spot(area) == self.spot(self.active)), strong[0] if strong else None)
        for area in found:
            styles = (("#ffffff", Qt.PenStyle.SolidLine), ("#e6007e", Qt.PenStyle.DashLine))
            for color, style in styles if area in strong else (("#e6007e", Qt.PenStyle.DotLine),):
                pen = QPen(QColor(color), 2 if area in strong else 1, style)
                pen.setCosmetic(True)
                self.frames.append(self.scene().addRect(area.x, area.y, area.width, area.height, pen))

    def _toggle(self, hits):
        """Strg+Klick: zur Auswahl dazu oder wieder heraus."""
        chosen = self.group or ([self.active] if self.active and self.active.parent is not None else [])
        if chosen:  # nur Geschwister, sonst wuerde ein Kind mit seinem Container doppelt wandern
            hits = [a for a in hits if a.parent == chosen[0].parent and a.path[0] == chosen[0].path[0]]
        hit = next((a for a in reversed(hits) if a.parent is not None), None)
        if not hit:
            return
        rest = [a for a in chosen if a.slot != hit.slot]
        self._choose(rest if len(rest) < len(chosen) else [*chosen, hit])

    def _choose(self, areas):
        if len(areas) > 1:
            self.picked_many.emit(areas)
        elif areas:
            self.active, self.path = areas[0], ()
            self.picked.emit(areas[0].path[-1])

    def hits(self, x, y):
        """Stellen unter einem Punkt, die vorderste zuletzt."""
        return [a for a in self.areas if a.x <= x < a.x + a.width and a.y <= y < a.y + a.height]

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        at = self.mapToScene(event.position().toPoint())
        if self.placing:
            self.placed.emit(at.x(), at.y())
            return None
        hits = self.below = self.hits(at.x(), at.y())
        self.drag, self.late_pick, self.start, self.band = [], None, at, None
        more = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier) and self.movable
        if more and hits and hits[-1].parent is not None:
            self._toggle(hits)
            self.start = None
            return None
        self.adding = list(self.group or [self.active] if self.active and self.active.parent is not None else []) if more else []
        if not hits or more:
            return None
        top = hits[-1].path  # zuletzt gezeichnet liegt vorn
        if self.group and any(a in self.group for a in hits):
            self.late_pick, self.path = top[-1], top
            self.drag = self.group
            return None
        chain = [a for a in hits if a.path == top[:len(a.path)]]
        inside = [a for a in chain if a.path[-1] == self.selected and a.parent is not None and not self.group]
        # Erst beim Loslassen entscheidet sich, ob geklickt oder gezogen wurde
        again = self.selected in top[1:] and self.path[:len(top)] == top
        self.late_pick = top[top.index(self.selected) - 1] if again else top[-1]
        self.path = top
        # Gezogen wird das gewaehlte Objekt, sonst das aeusserste, also die Taste und nicht ihr Text
        self.drag = inside[-1:] or [a for a in chain if a.parent is not None][:1]
        return None

    def _shift(self, event):
        at = self.mapToScene(event.position().toPoint())
        dx, dy = round(at.x() - self.start.x()), round(at.y() - self.start.y())
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.drag:
            dx, dy = (dx, 0) if abs(dx) >= abs(dy) else (0, dy)
        return dx, dy

    def mouseMoveEvent(self, event):
        if self.start is None or not self.movable:
            return
        dx, dy = self._shift(event)
        if not self.ghosts and not self.band and max(abs(dx), abs(dy)) * self.transform().m11() < 4:
            return  # ein Zittern beim Klicken ist noch kein Ziehen
        if not self.drag:
            if not self.band:
                pen = QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine)
                pen.setCosmetic(True)
                self.band = self.scene().addRect(QRectF(), pen, QBrush(QColor(230, 0, 126, 40)))
            self.band.setRect(QRectF(self.start.x(), self.start.y(), dx, dy).normalized())
            return
        if not self.ghosts:
            for area in self.drag:
                ghost = self.scene().addPixmap(self.pixmap.copy(area.x, area.y, area.width, area.height))
                ghost.setOpacity(0.75)
                self.ghosts.append(ghost)
        for ghost, area in zip(self.ghosts, self.drag):
            ghost.setPos(area.x + dx, area.y + dy)
        QToolTip.showText(event.globalPosition().toPoint(), f"{dx:+d}, {dy:+d}", self)

    def _end_drag(self):
        for item in [*self.ghosts, *([self.band] if self.band else [])]:
            self.scene().removeItem(item)
        self.drag, self.ghosts, self.band, self.start, self.late_pick = [], [], None, None, None

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.start is None:
            return super().mouseReleaseEvent(event)
        drag, pick, dragged, (dx, dy) = self.drag, self.late_pick, bool(self.ghosts), self._shift(event)
        band = self.band.rect() if self.band else None
        self._end_drag()
        if band:
            self._choose_in(band)
        elif dragged and (dx or dy):
            if not self.group:
                self.active = drag[0]
                self.picked.emit(drag[0].path[-1])
            self.moved.emit(drag, dx, dy, False)
        elif not dragged and pick is not None:
            self.active = next((a for a in reversed(self.below) if a.path[-1] == pick and a.path == self.path[:len(a.path)]), None)
            if pick == self.selected and not self.group:  # andere Stelle desselben Objekts: der Rahmen geht mit
                self._mark()
            self.picked.emit(pick)
        return None

    def _siblings(self, parent=None):
        """Alle Stellen in einem Elternobjekt, ohne Angabe die direkt in der Maske."""
        root = self.areas[0].path[0] if self.areas else None
        return [a for a in self.areas if a.path[0] == root and a.parent == (root if parent is None else parent)]

    def _choose_in(self, band):
        """Alles, was ganz im Rahmen liegt."""
        old = self.adding
        found = [a for a in self._siblings(old[0].parent if old else None)
                 if band.contains(QRectF(a.x, a.y, a.width, a.height)) and self.spot(a) not in map(self.spot, old)]
        self._choose([*old, *found])

    def keyPressEvent(self, event):
        chosen = self.group or ([self.active] if self.active and self.active.parent is not None else [])
        if event.key() == Qt.Key.Key_Escape and self.start is not None:
            self._end_drag()
        elif self.movable and event.matches(QKeySequence.StandardKey.SelectAll):
            self._choose(self._siblings(chosen[0].parent if chosen else None))
        elif self.movable and event.key() in self.KEYS and chosen and self.start is None:
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            dx, dy = self.KEYS[event.key()]
            self.moved.emit(chosen, dx * step, dy * step, True)
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.25 if event.angleDelta().y() > 0 else 0.8)
        else:
            super().wheelEvent(event)

    def zoom(self, factor):
        if 0.2 < self.transform().m11() * factor < 12:
            self.scale(factor, factor)


class Preview(QWidget):
    """Die Maske, wie ein Terminal mit einer bestimmten Zahl von Tasten sie zeigt."""
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.document = self.mask = self.softkeys = None
        self.page, self.pages = 0, 1
        self.canvas = Canvas()
        self.back, self.next, self.info = QPushButton(tr("Zurück")), QPushButton(tr("Weiter")), QLabel()
        self.pager = QWidget()
        bar = QHBoxLayout(self.pager)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addStretch()
        for widget in (self.back, self.info, self.next):
            bar.addWidget(widget)
        bar.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(self.canvas)
        layout.addWidget(self.pager)
        self.canvas.picked.connect(self._clicked)
        self.back.clicked.connect(lambda: self.turn(-1))
        self.next.clicked.connect(lambda: self.turn(1))

    def _clicked(self, oid):
        if oid < 0:
            self.turn(-1 if oid == BACK else 1)
        else:
            self.picked.emit(oid)

    def turn(self, step):
        self.page += step
        if self.document.settings.navigation == 1:
            self.page %= self.pages
        self.refresh()

    def refresh(self):
        if not self.document or self.mask is None:
            self.canvas.clear()
            self.pager.hide()
            return
        settings, renderer = self.document.settings, self.document.renderer()
        softkeys = self.document.objects[self.mask].values.get("soft_key_mask")
        if softkeys != self.softkeys:  # dieselbe Soft Key Mask behaelt ihre Seite
            self.softkeys, self.page = softkeys, 0
        keys = renderer.keys(self.mask)
        usable = keys[:settings.virtual]
        self.pages, size = key_pages(len(usable), settings.real, settings.navigation)
        self.page = min(max(self.page, 0), self.pages - 1)
        shown = usable[self.page * size:(self.page + 1) * size]
        image = renderer.screen(self.mask, shown, settings.place, settings.per_line, slots=settings.real, first=self.page * size,
                                navigation=navigation_keys(self.page, self.pages, settings.real, settings.navigation))
        self.canvas.show_image(image, renderer.areas)
        self.back.setEnabled(self.page > 0)
        self.next.setEnabled(self.page < self.pages - 1)
        for button in (self.back, self.next):  # nur wenn das Terminal eigene Blaettertasten hat
            button.setVisible(self.pages > 1 and not settings.navigation)
        text = tr("{count} Tasten", count=len(keys))
        if self.pages > 1:
            first = self.page * size + 1
            text = tr("Seite {value} von {pages}, Tasten {first} bis {value2} von {count}", value=self.page + 1, pages=self.pages, first=first,
                      value2=first + len(shown) - 1, count=len(keys))
        if len(keys) > len(usable):
            text += ", <span style='color:#e53935'><b>" + tr("{count} nicht erreichbar", count=len(keys) - len(usable)) + "</b></span>"
        self.info.setText(text)
        self.pager.setVisible(self.pages > 1 or len(keys) > len(usable))


class ColorTable(QWidget):
    """Alle ISOBUS-Farben mit ihrer Nummer: 16 Grundfarben, Farbwuerfel, Herstellerfarben."""
    chosen = Signal(int)
    WIDTH, HEIGHT, COLUMNS = 38, 26, 18

    def __init__(self, colors, now: int, limit: int, terminal: int | None):
        super().__init__()
        self.colors, self.now, self.limit, self.terminal = colors, now, limit, terminal
        self.setMouseTracking(True)
        self.setFixedSize(self.COLUMNS * self.WIDTH + 1, self.cell(255).bottom() + 2)

    def cell(self, index: int) -> QRect:
        if index < 16:
            row, column, gap = 0, index, 0
        elif index < 232:
            row, column, gap = 1 + (index - 16) // self.COLUMNS, (index - 16) % self.COLUMNS, 10
        else:
            row, column, gap = 13 + (index - 232) // 12, (index - 232) % 12, 20
        return QRect(column * self.WIDTH, row * self.HEIGHT + gap, self.WIDTH, self.HEIGHT)

    def blocked(self, index: int) -> str:
        """Warum eine Farbe nicht waehlbar ist, sonst leer."""
        if self.terminal and self.same(index) >= self.terminal:
            return tr("Das Terminal kann nur {terminal} Farben", terminal=self.terminal)
        return tr("Hier nicht erlaubt") if index >= self.limit else ""

    @staticmethod
    def same(index: int) -> int:
        """Die Nummer, die beim Bauen herauskommt. Das Projekt speichert nur RGB, bei Doppelten zaehlt die kleinere."""
        return color_index(PALETTE[index][0] | PALETTE[index][1] << 8 | PALETTE[index][2] << 16)

    def at(self, point: QPoint) -> int | None:
        return next((i for i in range(256) if self.cell(i).contains(point)), None)

    def paintEvent(self, _):
        painter = QPainter(self)
        for index in range(256):
            rect, (red, green, blue) = self.cell(index).adjusted(0, 0, -1, -1), self.colors[index]
            blocked = self.blocked(index)
            painter.fillRect(rect, QColor(red, green, blue))
            bright = red * 299 + green * 587 + blue * 114 > 128000
            painter.setPen(QColor("#000" if bright else "#fff"))
            if blocked:
                painter.drawLine(rect.bottomLeft(), rect.topRight())
            else:
                same = self.same(index)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(index) if same == index else f"={same}")
            if index == self.now:
                for shrink, color in ((0, "#e6007e"), (1, "#e6007e"), (2, "#fff")):
                    painter.setPen(QColor(color))
                    painter.drawRect(rect.adjusted(shrink, shrink, -shrink, -shrink))

    def mousePressEvent(self, event):
        index = self.at(event.position().toPoint())
        if index is not None and not self.blocked(index):
            self.chosen.emit(self.same(index))

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            index = self.at(event.pos())
            if index is None:
                QToolTip.hideText()
            else:
                text = f"{index}: #{bytes(self.colors[index]).hex().upper()}"
                if index >= 232:
                    text += tr("\nHerstellerabhängig, sieht auf jedem Terminal anders aus")
                if self.same(index) != index:
                    text += tr("\nGleicher Farbwert wie {same}, das Projekt kann beide nicht unterscheiden", same=self.same(index))
                QToolTip.showText(event.globalPos(), "\n".join(x for x in (text, self.blocked(index)) if x), self)
            return True
        return super().event(event)


class ColorDialog(QDialog):
    def __init__(self, parent, title: str, colors, now: int, limit: int, terminal: int | None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.color = now
        self.table = ColorTable(colors, now, limit, terminal)
        self.table.chosen.connect(self.choose)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(QLabel(tr("\"=12\" heißt: gleicher Farbwert wie 12, ein Klick wählt die 12. Durchgestrichene sind nicht wählbar. Ab "
                                   "232 legt der Hersteller des Terminals die Farbe fest."), wordWrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose(self, index: int):
        self.color = index
        self.accept()


class ValueDelegate(QStyledItemDelegate):
    """Eingabe direkt in der Zeile: Auswahlliste oder Textfeld."""
    changed = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.editor = None  # die offene Eingabe

    def createEditor(self, parent, option, index):
        row = index.data(ROW)
        choices = options(row.field)
        if not choices:
            self.editor = QLineEdit(parent)
            return self.editor
        self.editor = box = QComboBox(parent)
        box.addItems(choices)
        box.activated.connect(lambda _: (self.commitData.emit(box), self.closeEditor.emit(box)))
        QTimer.singleShot(0, box, box.showPopup)
        return box

    def destroyEditor(self, editor, index):
        if editor is self.editor:
            self.editor = None
        super().destroyEditor(editor, index)

    def setEditorData(self, editor, index):
        if index.data(ROW) is None:  # die Tabelle wird gerade neu gefuellt
            return
        value = str(index.data(ROW).value)
        if isinstance(editor, QComboBox):
            editor.setCurrentText(value)
        else:
            editor.setText(value)
            editor.selectAll()

    def setModelData(self, editor, model, index):
        text = editor.currentText() if isinstance(editor, QComboBox) else editor.text()
        self.changed.emit(index.data(ROW), text)


class SettingsDialog(QDialog):
    """Projekteinstellungen, gespeichert in der poolmaker.toml neben dem Projekt."""

    def __init__(self, parent, document: Document):
        super().__init__(parent)
        self.document = document
        self.setWindowTitle(tr("Projekteinstellungen"))
        self.setMinimumWidth(520)
        self.real, self.navigation, self.virtual, self.per_line = (QSpinBox() for _ in range(4))
        self.place, self.file = QComboBox(), QLineEdit(placeholderText=tr("keine, geprüft wird nur nach VT-Version"))
        for box, low in ((self.real, 1), (self.virtual, 6), (self.per_line, 1)):
            box.setRange(low, 64)
        self.navigation.setRange(0, 2)
        self.navigation.setSpecialValueText(tr("0 (eigene Tasten am Gerät)"))
        self.real.valueChanged.connect(lambda real: self.navigation.setMaximum(min(2, real - 1)))
        for place in PLACES:  # gespeichert wird der deutsche Text
            self.place.addItem(tr(place), place)
        settings = document.settings
        self.place.setCurrentIndex(self.place.findData(settings.place))
        self.per_line.setValue(settings.per_line)
        self.file.setText(settings.terminal)
        self.real.setValue(settings.real)
        self.navigation.setValue(settings.navigation)
        self.virtual.setValue(settings.virtual)
        browse = QPushButton(tr("Wählen ..."))
        browse.clicked.connect(self.browse)
        line = QHBoxLayout()
        line.addWidget(self.file)
        line.addWidget(browse)
        keys = QGroupBox(tr("Softkeys"))
        form = QFormLayout(keys)
        form.addRow(tr("Reale (gleichzeitig zu sehen)"), self.real)
        form.addRow(tr("Davon zum Blättern belegt"), self.navigation)
        form.addRow(tr("Virtuelle (höchstens je Maske)"), self.virtual)
        form.addRow(tr("Anordnung"), self.place)
        form.addRow(tr("Tasten je Spalte"), self.per_line)
        terminal = QGroupBox(tr("Terminal"))
        form = QFormLayout(terminal)
        form.addRow(tr("Terminaldatei"), line)
        self.note = QLabel(wordWrap=True)
        form.addRow(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(keys)
        layout.addWidget(terminal)
        where = tr("Gespeichert in poolmaker.toml neben dem Projekt.") if document.is_project else \
            tr("Bei einer .iop ohne Projekt gelten die Werte nur bis zum Schließen.")
        layout.addWidget(QLabel(where))
        layout.addWidget(buttons)
        self.file.textChanged.connect(self.check_file)
        self.check_file()

    def browse(self):
        folder = self.document.path.parent
        path, _ = QFileDialog.getOpenFileName(self, tr("Terminaldatei wählen"), str(folder), tr("Terminal (*.txt)"))
        if path:
            try:
                path = os.path.relpath(path, folder)
            except ValueError:
                pass  # anderes Laufwerk
            self.file.setText(Path(path).as_posix())

    def check_file(self):
        """Steht eine Tastenzahl in der Terminaldatei, gilt sie und ist hier gesperrt."""
        terminal, note, name = None, "", self.file.text().strip()
        if name:
            try:
                terminal = load_terminal(self.document.path.parent / name)
                note = tr("VT-Version {vt}, {colors} Farben. Die Tastenzahlen kommen aus der Datei.", vt=terminal.vt, colors=terminal.colors)
            except (OSError, UnicodeDecodeError, TerminalError) as err:
                note = f"<span style='color:#c62828'>{html.escape(str(err))}</span>"
        vt = terminal.vt if terminal else self.document.vt
        if terminal:
            self.virtual.setValue(terminal.softkeys)
            if terminal.physical:
                self.real.setValue(terminal.physical)
        elif vt >= 4:
            self.virtual.setValue(64)
        self.virtual.setEnabled(not terminal and vt < 4)
        self.virtual.setToolTip(tr("Ab VT-Version 4 sind es immer 64") if vt >= 4 else "")
        self.real.setEnabled(not (terminal and terminal.physical))
        self.note.setText(note)

    def settings(self) -> Settings:
        return Settings(self.real.value(), self.virtual.value(), self.place.currentData(), self.per_line.value(),
                        self.navigation.value(), self.file.text().strip())

    def accept(self):
        try:
            self.document.use_settings(self.settings(), save=True)
        except (OSError, UnicodeDecodeError, ValueError) as err:
            self.parent().report(tr("Einstellungen nicht gespeichert"), str(err))
            return
        super().accept()


class CopyDialog(QDialog):
    """Zeigt vor dem Einfuegen, was neu entsteht und was gemeinsam bleibt."""

    def __init__(self, parent, document: Document, plan: copying.Plan):
        super().__init__(parent)
        self.setWindowTitle(tr("Kopie einfügen"))
        self.document, self.plan, self.choice = document, plan, {}
        self.text = QLabel(wordWrap=True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("Eigene Kopie"), tr("Objekt"), tr("Typ")])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(2, 150)
        self.table.itemChanged.connect(self._toggled)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Einfügen"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (self.text, self.table, buttons):
            layout.addWidget(widget)
        self.resize(560, 420)
        self._fill()

    def _fill(self):
        document, plan = self.document, self.plan
        order = {21: 0, 22: 0, 28: 1}  # Variablen und Makros zuerst, um sie geht es meistens
        rows = sorted((oid for oid in [*plan.new, *plan.shared] if oid not in plan.fixed),
                      key=lambda oid: (order.get(document.objects[oid].type, 2), document.objects[oid].type, oid))
        self.text.setText(tr("{count} Objekte entstehen neu. Ohne Haken benutzt die Kopie dasselbe Objekt wie das Original, bei Variablen "
                             "zeigt sie dann immer denselben Wert.", count=len(plan.new)))
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(rows))
            for line, oid in enumerate(rows):
                box = QTableWidgetItem()
                box.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                box.setCheckState(Qt.CheckState.Checked if oid in plan.new else Qt.CheckState.Unchecked)
                box.setData(ID, oid)
                for column, item in enumerate((box, QTableWidgetItem(f"{document.name(oid)}  ({oid})"),
                                               QTableWidgetItem(document.objects[oid].type_name))):
                    self.table.setItem(line, column, item)

    def _toggled(self, item):
        if item.column() == 0:
            self.choice[item.data(ID)] = item.checkState() == Qt.CheckState.Checked
            self.plan = copying.plan(self.document, self.plan.roots, self.choice)  # Inhalt und Makros ziehen nach
            QTimer.singleShot(0, self, self._fill)


class TransferDialog(CopyDialog):
    """Einfuegen aus einem anderen Projekt: was neu entsteht, was es hier schon gibt und was fehlt."""

    def __init__(self, parent, document: Document, origin: Document, plan: transfer.Plan):
        self.origin = origin
        super().__init__(parent, document, plan)
        self.setWindowTitle(tr("Aus {name} einfügen", name=origin.path.parent.parent.name))
        self.resize(720, 460)

    def _fill(self):
        origin, document, plan = self.origin, self.document, self.plan
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([tr("Neu anlegen"), tr("Objekt"), tr("Typ"), tr("In diesem Projekt")])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        lines = [tr("{count} Objekte entstehen neu. Ohne Haken wird das genannte Objekt aus diesem Projekt benutzt.", count=len(plan.new))]
        if plan.missing:
            lines.append(tr("Rot: Ein Makro spricht dieses Objekt an, hier gibt es dafür nichts. Der Befehl kommt mit, sein Ziel steht dann "
                            "auf \"fehlt noch\" und muss gewählt werden, sonst lässt sich der Pool nicht bauen."))
        if origin.sizes != document.sizes:
            (a, b), (c, d) = origin.sizes["mask"], document.sizes["mask"]
            lines.append(tr("Die Masken sind verschieden groß ({a}x{b}, hier {c}x{d}). Die Objekte behalten ihre Größe.", a=a, b=b, c=c, d=d))
        self.text.setText("\n".join([*lines, *plan.notes]))
        order = {21: 0, 22: 0, 28: 1}
        rows = sorted({*plan.options, *plan.missing}, key=lambda oid: (
            oid not in plan.missing, order.get(origin.objects[oid].type, 2), origin.objects[oid].type, oid))
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(rows))
            for line, oid in enumerate(rows):
                box, twin = QTableWidgetItem(), plan.options.get(oid)
                if oid in plan.options:
                    box.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                    box.setCheckState(Qt.CheckState.Checked if oid in plan.new else Qt.CheckState.Unchecked)
                box.setData(ID, oid)
                here = tr("neu") if oid in plan.new else document.name(plan.known[oid]) if oid in plan.known else tr("fehlt")
                if oid in plan.new and twin is not None:
                    here += tr(", vorhanden wäre {name}", name=document.name(twin))
                texts = f"{origin.name(oid)}  ({oid})", origin.objects[oid].type_name, here
                for column, item in enumerate((box, *map(QTableWidgetItem, texts))):
                    if oid in plan.missing:
                        item.setForeground(QColor(190, 0, 0))
                    self.table.setItem(line, column, item)

    def _toggled(self, item):
        if item.column() == 0:
            self.choice[item.data(ID)] = item.checkState() == Qt.CheckState.Checked
            self.plan = transfer.plan(self.origin, self.document, self.plan.roots, self.choice)
            QTimer.singleShot(0, self, self._fill)


class SeriesDialog(CopyDialog):
    """Reihe anlegen: Anzahl und Abstand, darunter dieselbe Wahl wie beim Kopieren."""

    def __init__(self, parent, document: Document, plan: copying.Plan, size, room=None):
        """size: Breite und Hoehe der Auswahl, None ohne Lage. room: Groesse des Elternobjekts."""
        super().__init__(parent, document, plan)
        self.setWindowTitle(tr("Reihe anlegen"))
        self.size_of, self.room = size, room
        self.count, self.dx, self.dy = QSpinBox(minimum=1, maximum=200, value=1), QSpinBox(), QSpinBox()
        for box, start in ((self.dx, 0), (self.dy, size[1] if size else 0)):
            box.setRange(-5000, 5000)
            box.setValue(start)
            box.setSuffix(tr(" Pixel"))
            box.setEnabled(size is not None)
        self.texts = QCheckBox(tr("Zahlen in den Texten zählen mit"))
        self.texts.setChecked(copying.matching_texts(document, plan))
        self.preview = QLabel(wordWrap=True)
        form = QFormLayout()
        for title, widget in ((tr("Anzahl neuer Kopien"), self.count), (tr("Abstand nach rechts"), self.dx), (tr("Abstand nach unten"), self.dy),
                              ("", self.texts), (tr("Ergibt"), self.preview)):
            form.addRow(title, widget)
        self.layout().insertLayout(0, form)
        for box in (self.count, self.dx, self.dy):
            box.valueChanged.connect(self._show)
        self.texts.toggled.connect(self._show)
        self.resize(600, 520)
        self._show()

    def _toggled(self, item):
        super()._toggled(item)
        QTimer.singleShot(0, self, self._show)

    def _show(self):
        try:
            rows = copying.preview(self.document, self.plan, self.count.value(), self.texts.isChecked())
        except EditError as err:
            self.preview.setText(str(err))
            return
        lines = rows if len(rows) < 4 else [rows[0], rows[1], "...", rows[-1]]
        if self.size_of and self.room:
            x, y = min(root[1] for root in self.plan.roots), min(root[2] for root in self.plan.roots)
            for index in range(1, self.count.value() + 1):
                left, top = x + index * self.dx.value(), y + index * self.dy.value()
                if left < 0 or top < 0 or left + self.size_of[0] > self.room[0] or top + self.size_of[1] > self.room[1]:
                    lines.append(tr("Achtung: Kopie {index} ragt aus dem Elternobjekt heraus", index=index))
                    break
        self.preview.setText("\n".join(lines))


class PictureDialog(QDialog):
    """Groesse und Farben eines Bildes, mit Vorschau wie auf dem Terminal."""

    def __init__(self, parent, image, name: str, width: int, bits=8, title=None):
        super().__init__(parent)
        self.setWindowTitle(title or tr("Bild einfügen"))
        self.image, self.name, self.picture = image, name, None
        self.shown = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.shown.setMinimumSize(400, 300)
        self.shown.setStyleSheet("background: #7a8a99")
        self.wide, self.colors, self.info = QSpinBox(minimum=1, maximum=2000), QComboBox(), QLabel(wordWrap=True)
        self.wide.setSuffix(tr(" Pixel"))
        self.wide.setValue(width)
        self.wide.setKeyboardTracking(False)
        for text, value in (("256", 8), ("16", 4), ("2", 1)):
            self.colors.addItem(text, value)
        self.colors.setCurrentIndex(self.colors.findData(bits))
        self.holes = QCheckBox(tr("Durchsichtiger Hintergrund bleibt durchsichtig"))
        self.holes.setVisible(pictures.has_holes(image))
        self.holes.setChecked(pictures.has_holes(image))
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QFormLayout()
        for label, widget in ((tr("Breite"), self.wide), (tr("Farben"), self.colors), ("", self.holes), (tr("Ergibt"), self.info)):
            form.addRow(label, widget)
        layout = QVBoxLayout(self)
        layout.addWidget(self.shown, 1)
        layout.addLayout(form)
        layout.addWidget(self.buttons)
        self.wide.valueChanged.connect(self._show)
        self.colors.currentIndexChanged.connect(self._show)
        self.holes.toggled.connect(self._show)
        self._show()

    def _show(self):
        bits = self.colors.currentData()
        self.holes.setEnabled(bits > 1)
        self.picture = picture = pictures.prepare(self.image, self.name, self.wide.value(), bits, self.holes.isChecked())
        view = pictures.show(picture)
        pixmap = QPixmap.fromImage(ImageQt(view))
        if pixmap.width() > 480 or pixmap.height() > 480:
            pixmap = pixmap.scaled(480, 480, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.shown.setPixmap(pixmap)
        text = tr("{width} x {height} Pixel, {value:.1f} KB im Pool", width=picture.width, height=picture.height, value=picture.size / 1024) + (tr(", gepackt (RLE)") if picture.packed else "")
        if picture.width > self.image.width:
            text += tr(". Das Original hat nur {width} Pixel Breite, das Terminal vergrößert es", width=self.image.width)
        self.info.setText(text)


class TranslationDelegate(QStyledItemDelegate):
    """Zeichensaetze zur Auswahl, alles andere als Textfeld."""
    def createEditor(self, parent, option, index):
        if not index.data(ROW):
            return QLineEdit(parent)
        box = QComboBox(parent)
        box.addItems([name for name in CHARSETS if name])
        box.activated.connect(lambda _: (self.commitData.emit(box), self.closeEditor.emit(box)))
        QTimer.singleShot(0, box, box.showPopup)
        return box

    def setEditorData(self, editor, index):
        text = index.data(Qt.ItemDataRole.EditRole)
        editor.setCurrentText(text) if isinstance(editor, QComboBox) else editor.setText(text)

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText() if isinstance(editor, QComboBox) else editor.text())


class TranslationDialog(QDialog):
    """Alle Ressourcen mit einer Spalte je Sprache. Bleibt neben dem Fenster offen, ein Klick zeigt Objekt und Sprache dort."""

    def __init__(self, window):
        super().__init__(window)
        self.window_, self.users, self.codes = window, {}, []
        self.setWindowTitle(tr("Übersetzungen"))
        self.resize(1100, 560)
        self.search = QLineEdit(placeholderText=tr("Suchen in Objekt, Ressource und Texten"))
        self.search.setClearButtonEnabled(True)
        self.wrong, self.unused = QCheckBox(tr("Nur rote und gelbe Zeilen")), QCheckBox(tr("Auch unbenutzte Ressourcen"))
        self.count = QLabel()
        bar = QHBoxLayout()
        for widget in (self.search, self.wrong, self.unused, self.count):
            bar.addWidget(widget)
        self.table = QTableWidget()
        self.table.setItemDelegate(TranslationDelegate(self.table))
        self.table.verticalHeader().hide()
        self.table.setWordWrap(False)
        note = QLabel(tr("Rot: geht so nicht in den Pool. Gelb: Übersetzung fehlt oder passt nicht ins Feld. \\n ist ein Zeilenumbruch. Doppelklick zum Ändern."))
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.table)
        layout.addWidget(note)
        self.search.textChanged.connect(self.sift)
        self.wrong.toggled.connect(self.sift)
        self.unused.toggled.connect(self.fill)
        self.table.itemChanged.connect(self._changed)
        self.table.currentCellChanged.connect(self._chosen)
        self.fill()

    def fill(self):
        """Alles neu eintragen, die Zelle und die Rollposition bleiben."""
        document, table = self.window_.document, self.table
        resources, now = document.resources, (table.currentRow(), table.currentColumn())
        place = table.verticalScrollBar().value(), table.horizontalScrollBar().value()
        now_key = table.item(now[0], 1).text() if now[0] >= 0 else None
        self.users = {}
        for oid, src in document.sources.items():
            if src.resource:
                self.users.setdefault(src.resource, []).append(oid)
        codes = [x.code for x in resources.languages if x.code == resources.default] + [x.code for x in resources.languages if x.code != resources.default]
        problems, doubts = {}, {}
        for code, finding in document.language_findings + [(resources.default, f) for f in document.main_findings]:
            if finding.level != "hint" and finding.object_id in document.sources:
                (problems if finding.level == "error" else doubts).setdefault((document.sources[finding.object_id].resource, code), finding.text)
        keys = [key for key in resources.values if key in self.users or self.unused.isChecked()]
        fresh, self.codes = self.codes != codes, codes
        with QSignalBlocker(table):
            table.setRowCount(len(keys))
            table.setColumnCount(2 + len(codes))
            table.setHorizontalHeaderLabels([tr("Objekt"), tr("Ressource"), *codes])
            for row, key in enumerate(keys):
                users = self.users.get(key, [])
                title = (document.name(users[0]) + (f" (+{len(users) - 1})" if len(users) > 1 else "")) if users else tr("unbenutzt")
                for column, text in enumerate((title, key)):
                    cell = QTableWidgetItem(text)
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    cell.setToolTip("\n".join(document.name(oid) for oid in users[:20]) if column == 0 else text)
                    table.setItem(row, column, cell)
                values, kind = resources.values[key], resources.kinds[key]
                for column, code in enumerate(codes, 2):
                    value = values.get(code)
                    cell = QTableWidgetItem(escape(value or ""))
                    cell.setData(ROW, kind == "CHARACTERSET")
                    cell.setToolTip(cell.text())
                    if kind == "IMAGE":  # Bilder tauscht man als Datei
                        cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    if (key, code) in problems:
                        cell.setBackground(QColor("#ffcdd2"))
                        cell.setToolTip(problems[key, code])
                    elif not value and values.get(resources.default):
                        cell.setBackground(QColor("#fff3c4"))
                        cell.setToolTip(tr("Übersetzung fehlt"))
                    elif (key, code) in doubts:
                        cell.setBackground(QColor("#fff3c4"))
                        cell.setToolTip(doubts[key, code])
                    table.setItem(row, column, cell)
            if now_key in keys:
                table.setCurrentCell(keys.index(now_key), now[1])
        if fresh:
            table.setColumnWidth(0, 230)
            table.setColumnWidth(1, 200)
            for column in range(2, table.columnCount()):
                table.setColumnWidth(column, 150)
        table.verticalScrollBar().setValue(place[0])
        table.horizontalScrollBar().setValue(place[1])
        self.sift()

    def sift(self):
        """Zeilen nach Suchtext und Fehlern ausblenden."""
        table, wanted, shown_rows = self.table, self.search.text().lower(), 0
        for row in range(table.rowCount()):
            cells = [table.item(row, column) for column in range(table.columnCount())]
            hide = wanted not in "\n".join(cell.text() for cell in cells).lower() or \
                self.wrong.isChecked() and all(cell.background().style() == Qt.BrushStyle.NoBrush for cell in cells)
            table.setRowHidden(row, hide)
            shown_rows += not hide
        self.count.setText(tr("{count} von {count2}", count=shown_rows, count2=table.rowCount()))

    def _changed(self, cell):
        key, code, text = self.table.item(cell.row(), 1).text(), self.codes[cell.column() - 2], cell.text()
        QTimer.singleShot(0, self, lambda: self.change(key, code, text))  # erst wenn die Eingabe zu ist, dann wird neu gefuellt

    def change(self, key, code, text):
        window = self.window_
        try:
            changed = window.document.change_translation(key, code, unescape(text))
        except EditError as err:
            window.report(tr("Nicht geändert"), str(err))
            changed = False
        if changed:
            window.changed()  # fuellt auch diese Tabelle
        else:
            self.fill()

    def _chosen(self, row, column, *_):
        if row < 0:
            return
        if column >= 2:
            self.window_.set_view(self.codes[column - 2])
        users = self.users.get(self.table.item(row, 1).text())
        if users:
            self.window_.select(users[0])


class Window(QMainWindow):
    translations: TranslationDialog | None = None

    def __init__(self):
        super().__init__()
        self.settings = QSettings("Pool Maker", "Pool Maker")
        self.document: Document | None = None
        self.mask = self.selected = None
        self.setWindowTitle(f"Pool Maker {__version__}")
        self.resize(1400, 860)
        self._build_center()
        self._build_docks()
        self._build_menu()

    # --- Aufbau ---------------------------------------------------------
    def _build_center(self):
        self.canvas, self.preview = Canvas(movable=True), Preview()
        self.masks, self.hidden = QComboBox(), QCheckBox(tr("Versteckte Container zeigen"))
        self.masks.setMinimumWidth(260)
        self.view, self.view_title = QComboBox(), QLabel(tr("Poolsprache"))
        self.view.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.view.setToolTip(tr("Sprache, in der Texte aus Ressourcen zu sehen sind"))
        plus, minus, full = QPushButton("+"), QPushButton("-"), QPushButton("1:1")
        self.alone = QLabel()
        bar = QHBoxLayout()
        for widget in (QLabel(tr("Maske")), self.masks, self.view_title, self.view, minus, plus, full, self.hidden, self.alone):
            bar.addWidget(widget)
        bar.addStretch()
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(bar)
        layout.addWidget(self.canvas)

        self.table = QTableView()
        self.model = QStandardItemModel(0, 6)
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(ID)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.model.setHorizontalHeaderLabels(["ID", tr("Name"), tr("Typ"), tr("Größe"), tr("Verwendet von"), tr("Meldungen")])
        self.table.setModel(self.proxy)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.setColumnWidth(1, 320)
        self.table.setColumnWidth(2, 170)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.search = QLineEdit(placeholderText=tr("Suchen nach ID, Name oder Typ"))
        self.search.setClearButtonEnabled(True)
        listing = QWidget()
        layout = QVBoxLayout(listing)
        layout.addWidget(self.search)
        layout.addWidget(self.table)

        self.tabs = QTabWidget()
        for widget, title in ((page, tr("Maske")), (self.preview, tr("Vorschau")), (listing, tr("Objektliste"))):
            self.tabs.addTab(widget, title)
        if self.centralWidget() is None:  # fester Rahmen, damit beim Wechsel der Sprache die Aufteilung bleibt
            self.setCentralWidget(QWidget())
            QVBoxLayout(self.centralWidget()).setContentsMargins(0, 0, 0, 0)
        layout = self.centralWidget().layout()
        while layout.count():
            layout.takeAt(0).widget().deleteLater()
        layout.addWidget(self.tabs)
        self.masks.currentIndexChanged.connect(self._mask_chosen)
        self.hidden.toggled.connect(self.draw)
        self.view.activated.connect(lambda _: self.set_view(self.view.currentData()))
        self.view.hide()
        self.view_title.hide()
        plus.clicked.connect(lambda: self.canvas.zoom(1.25))
        minus.clicked.connect(lambda: self.canvas.zoom(0.8))
        full.clicked.connect(self.canvas.resetTransform)
        self.canvas.picked.connect(self.select)
        self.canvas.moved.connect(self.move)
        self.canvas.picked_many.connect(self.select_many)
        self.canvas.placed.connect(self._place)
        self.preview.picked.connect(self._picked_in_preview)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.table.selectionModel().currentRowChanged.connect(
            lambda index, _: index.isValid() and self.select(index.siblingAtColumn(0).data(ID)))

    def _build_docks(self):
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.details, self.uses, self.messages = (QTableWidget(0, 2) for _ in range(3))
        self.messages.setColumnCount(3)
        for table, titles in ((self.details, (tr("Eigenschaft"), tr("Wert"))), (self.uses, (tr("Objekt"), tr("Art"))),
                              (self.messages, (tr("Stufe"), tr("Objekt"), tr("Meldung")))):
            table.setHorizontalHeaderLabels(titles)
            table.horizontalHeader().setSectionResizeMode(len(titles) - 1, QHeaderView.ResizeMode.Stretch)
            table.setWordWrap(False)
            table.verticalHeader().hide()
            table.verticalHeader().setDefaultSectionSize(24)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.delegate, self.waiting = ValueDelegate(self.details), []
        self.details.setItemDelegateForColumn(1, self.delegate)
        self.details.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)
        self.details.cellClicked.connect(self._edit)
        self.delegate.changed.connect(self._input)
        self.uses.cellDoubleClicked.connect(lambda row, _: self._jump(self.uses, row))
        self.details.cellDoubleClicked.connect(self._jump_from_value)
        self.uses.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.uses.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.uses.setColumnWidth(1, 120)
        self.messages.currentCellChanged.connect(lambda row, *_: self._jump(self.messages, row))
        self.tree.currentItemChanged.connect(self._tree_chosen)
        left, right, bottom = (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea,
                               Qt.DockWidgetArea.BottomDockWidgetArea)
        self.setCorner(Qt.Corner.BottomLeftCorner, left)
        self.setCorner(Qt.Corner.BottomRightCorner, right)
        docks = []
        for name, title, widget, area in (("objects", tr("Objekte"), self.tree, left), ("details", tr("Eigenschaften"), self.details, right),
                                          ("uses", tr("Verwendet von"), self.uses, right), ("messages", tr("Meldungen"), self.messages, bottom)):
            dock = self.findChild(QDockWidget, name)
            docks.append(dock or QDockWidget(self))
            if dock:  # Wechsel der Sprache: nur den Inhalt tauschen, dann bleibt die Aufteilung
                dock.widget().deleteLater()
            docks[-1].setWindowTitle(title)
            docks[-1].setObjectName(name)
            docks[-1].setWidget(widget)
            if not dock:
                self.addDockWidget(area, docks[-1])
        self.message_dock = docks[3]
        if dock:
            return
        self.resizeDocks([docks[0], docks[1]], [280, 330], Qt.Orientation.Horizontal)
        self.resizeDocks([docks[1], docks[2]], [480, 200], Qt.Orientation.Vertical)
        self.resizeDocks([docks[3]], [170], Qt.Orientation.Vertical)

    def _build_menu(self):
        menu = self.menuBar().addMenu(tr("&Datei"))
        for title, keys, action in ((tr("Ö&ffnen ..."), QKeySequence.StandardKey.Open, self.choose),
                                    (tr("&Neu laden"), QKeySequence.StandardKey.Refresh, self.reload),
                                    (tr("&Speichern"), QKeySequence.StandardKey.Save, self.save),
                                    (tr("&Beenden"), QKeySequence.StandardKey.Quit, self.close)):
            item = QAction(title, self)
            if keys is not None:
                item.setShortcut(keys)
            item.triggered.connect(lambda _=False, call=action: call())
            menu.addAction(item)
        menu = self.menuBar().addMenu(tr("&Bearbeiten"))
        self.undo, self.redo = QAction(tr("&Rückgängig"), self), QAction(tr("&Wiederholen"), self)
        for item, keys, name in ((self.undo, QKeySequence.StandardKey.Undo, "undo"), (self.redo, QKeySequence.StandardKey.Redo, "redo")):
            item.setShortcut(keys)
            item.setEnabled(False)
            item.triggered.connect(lambda _=False, step=name: self.step(step))
            menu.addAction(item)
        self.delete = QAction(tr("&Löschen"), self, enabled=False)
        self.delete.setShortcut(QKeySequence.StandardKey.Delete)
        self.delete.triggered.connect(lambda: self.remove())
        self.cancel = QAction(tr("Einfügen abbrechen"), self, enabled=False)
        self.cancel.setShortcut(Qt.Key.Key_Escape)
        self.cancel.triggered.connect(lambda: self.start_insert(None))
        self.copy = QAction(tr("&Kopieren"), self, enabled=False)
        self.copy.setShortcut(QKeySequence.StandardKey.Copy)
        self.copy.triggered.connect(lambda: self.copy_chosen())
        self.paste = QAction(tr("&Einfügen"), self, enabled=False)
        self.paste.setShortcut(QKeySequence.StandardKey.Paste)
        self.paste.triggered.connect(lambda: self.paste_copied())
        self.again = QAction(tr("&Nochmal verwenden"), self, enabled=False)
        self.again.setShortcut("Ctrl+Shift+V")
        self.again.triggered.connect(lambda: self.paste_copied(again=True))
        self.row = QAction(tr("&Reihe anlegen ..."), self, enabled=False)
        self.row.setShortcut("Ctrl+R")
        self.row.triggered.connect(lambda: self.make_series())
        self.group_up = QAction(tr("&Gruppieren"), self, enabled=False)
        self.group_up.setShortcut("Ctrl+G")
        self.group_up.triggered.connect(lambda: self.group_chosen())
        self.split = QAction(tr("Gruppierung &auflösen"), self, enabled=False)
        self.split.setShortcut("Ctrl+Shift+G")
        self.split.triggered.connect(lambda: self.ungroup_chosen())
        self.clip = None  # (Objekte mit Lage, Elternobjekt, Maske)
        self.origin = None  # das Projekt dazu, bleibt beim Oeffnen eines anderen erhalten
        menu.addSeparator()
        menu.addActions([self.copy, self.paste, self.again, self.row, self.group_up, self.split, self.delete, self.cancel])
        self.other_picture = QAction(tr("&Bild ersetzen ..."), self, enabled=False)
        self.other_picture.triggered.connect(lambda: self.replace_picture())
        menu.insertAction(self.delete, self.other_picture)
        self.picture = None  # fertiges Bild, das auf den Klick wartet
        self.adding = None  # Vorlage, die auf einen Klick in die Maske wartet
        self.insert_menu = self.menuBar().addMenu(tr("E&infügen"))
        self.insert_menu.setEnabled(False)
        for key, (title, *_) in masks.KINDS.items():
            action = self.insert_menu.addAction(tr(title))
            action.setData(key)
            action.triggered.connect(lambda _=False, k=key: self.start_insert(k))
        self.insert_menu.addSeparator()
        for key, kind in KINDS.items():
            if key in ("CSoftKey", "CNumberVariable", "CMacro"):
                self.insert_menu.addSeparator()
            action = self.insert_menu.addAction(kind.title)
            action.setData(key)
            action.triggered.connect(lambda _=False, k=key: self.start_insert(k))
        self.insert_menu.addSeparator()
        self.insert_menu.addAction(tr("Bild ...")).triggered.connect(lambda: self.start_picture())
        self.translate = QAction(tr("Ü&bersetzungen ..."), self, enabled=False)
        self.translate.setShortcut("Ctrl+T")
        self.translate.triggered.connect(lambda: self.edit_translations())
        self.configure = QAction(tr("&Einstellungen ..."), self, enabled=False)
        self.configure.triggered.connect(self.edit_settings)
        self.unzoom = QAction(tr("&Zoom aller Objekte auf 100 %"), self, enabled=False)
        self.unzoom.triggered.connect(lambda: self.reset_zoom())
        self.menuBar().addMenu(tr("&Projekt")).addActions([self.translate, self.unzoom, self.configure])
        menu = self.menuBar().addMenu(tr("&Ansicht")).addMenu("&Sprache / Language")
        self.languages = QActionGroup(self)
        for code, title in language.LANGUAGES.items():
            item = self.languages.addAction(title)
            item.setCheckable(True)
            item.setChecked(code == language.current())
            # erst wenn das Menue zu ist, denn es wird dabei ersetzt
            item.triggered.connect(lambda _=False, c=code: QTimer.singleShot(0, self, lambda: self.set_language(c)))
            menu.addAction(item)

    def set_language(self, code: str):
        """Baut das Fenster in der anderen Sprache neu auf. Projekt, Aenderungen und Rueckgaengig bleiben."""
        if code == language.current():
            return
        self._finish_input()
        self._close_translations()
        if self.document and self.adding:
            self.start_insert(None)
        kept = self.mask, self.selected, self.clip, self.origin, self.tabs.currentIndex(), self.canvas.transform()
        search, hidden, page = self.search.text(), self.hidden.isChecked(), self.preview.page
        opened = [path for path, item in self._open_branches().items() if item.isExpanded()]
        language.use(code)
        self.settings.setValue("language", code)
        qt_texts(QApplication.instance())
        for item in self.findChildren(QAction, options=Qt.FindChildOption.FindDirectChildrenOnly):
            item.deleteLater()
        self.setMenuBar(QMenuBar())
        self._build_center()
        self._build_docks()
        self._build_menu()
        self.mask, self.selected, self.clip, self.origin, tab, transform = kept
        self.hidden.setChecked(hidden)
        self.search.setText(search)
        if self.document:
            self.document.translate()
            self.preview.document, self.preview.mask, self.preview.page = self.document, self.mask, page
            if self.mask is not None:
                self.preview.softkeys = self.document.objects[self.mask].values.get("soft_key_mask")
            self._fill_all(self.mask, self.selected, opened)
        self.canvas.setTransform(transform)
        self.tabs.setCurrentIndex(tab)

    # --- Oeffnen --------------------------------------------------------
    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Projekt öffnen"), self.settings.value("folder", ""),
                                              tr("Projekte und Pools (*.jvp *.iop)"))
        if path and self.may_leave():
            self.open(Path(path))

    def reload(self):
        if self.document and self.may_leave():
            self.open(self.document.path)

    def ask(self, text) -> str:
        """Antwort: save, discard oder cancel."""
        buttons = QMessageBox.StandardButton
        found = QMessageBox.question(self, "Pool Maker", text, buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
        return {buttons.Save: "save", buttons.Discard: "discard"}.get(found, "cancel")

    def may_leave(self) -> bool:
        self._finish_input()
        if not self.document or not self.document.dirty:
            return True
        answer = self.ask(tr("{name} hat Änderungen, die noch nicht gespeichert sind. Speichern?", name=self.document.path.name))
        return answer == "discard" or answer == "save" and self.save()

    def closeEvent(self, event):
        event.setAccepted(self.may_leave())
        if event.isAccepted():
            self._close_translations()

    def _finish_input(self):
        """Eine offene Eingabe uebernehmen, bevor gespeichert oder gewechselt wird."""
        editor = self.delegate.editor
        if editor is not None:
            self.delegate.commitData.emit(editor)
            self.delegate.closeEditor.emit(editor)
            self._apply_input()

    def _apply_input(self):
        """Uebernimmt, was die Eingabe gemeldet hat."""
        waiting, self.waiting = self.waiting, []
        for oid, row, value in waiting:
            self.change(oid, row, value)

    def _input(self, row, value):
        # erst nach dem Schliessen der Eingabe uebernehmen, denn danach wird die Tabelle neu gefuellt
        self.waiting.append((self.selected, row, value))
        QTimer.singleShot(0, self, self._apply_input)

    def save(self) -> bool:
        self._finish_input()
        if not self.document or not self.document.is_project:
            return False
        try:
            self.document.save()
        except (OSError, EditError) as err:
            self.report(tr("Nicht gespeichert"), str(err))
            return False
        self._state()
        self.statusBar().showMessage(tr("Gespeichert"), 4000)
        return True

    # --- Aendern --------------------------------------------------------
    def _edit(self, line, column):
        """Ein Klick auf den Wert: umschalten, Farbtafel oder Eingabe."""
        item = self.details.item(line, 1)
        row = item.data(ROW) if item and column == 1 else None
        if not row or not row.field:
            return
        if row.field.kind == "bool":
            self.change(self.selected, row, not row.value)
        elif row.field.kind == "color":
            color = self.pick_color(row)
            if color is not None:
                self.change(self.selected, row, str(color))
        else:
            self.details.editItem(item)

    def pick_color(self, row) -> int | None:
        terminal = self.document.terminal
        dialog = ColorDialog(self, tr("{label} von {name}", label=row.field.label, name=self.document.name(self.selected)), self.document.renderer().colors,
                             int(row.value), row.field.colors, terminal.colors if terminal else None)
        return dialog.color if dialog.exec() else None

    def change(self, oid, row, value):
        try:
            if self.document.change_place(*row.place, value) if row.place else self.document.change(oid, row.field, value):
                self.changed()
                made = self.document.made
                if made is not None:
                    self.select(made)  # gleich weiter zum ersten Befehl
                    self.statusBar().showMessage(tr("{name} angelegt. Rechts unter \"Neuer Befehl\" auswählen, was es tun soll",
                                                    name=self.document.name(made)), 12000)
        except EditError as err:
            self.report(tr("Nicht geändert"), str(err))

    def move(self, areas, dx, dy, by_key):
        """In der Maske verschoben, mit der Maus oder den Pfeiltasten."""
        document = self.document
        if not document.is_project:
            return
        parent = areas[0].parent
        children = document.objects[parent]["children"]
        places = [(parent, area.slot, children[area.slot][1] + dx, children[area.slot][2] + dy) for area in areas]
        try:
            document.move(places, merge=by_key)
        except EditError as err:
            self.report(tr("Nicht verschoben"), str(err))
            return
        self.changed()
        text = tr("{count} Objekte in {name} um {dx:+d}, {dy:+d} verschoben", count=len(areas), name=document.name(parent), dx=dx, dy=dy)
        if len(areas) == 1:
            text = tr("{name} liegt jetzt in {name2} an {value}, {value2}", name=document.name(children[areas[0].slot][0]),
                      name2=document.name(parent), value=places[0][2], value2=places[0][3])
        count = len(document.masks_with(parent))
        if document.objects[parent].type not in (1, 2) and count > 1:
            text += tr(". {name} kommt in {count} Masken vor, es gilt in allen", name=document.name(parent), count=count)
        self.statusBar().showMessage(text, 8000)

    def start_insert(self, key):
        """Gezeichnete Objekte kommen dorthin, wo als Naechstes geklickt wird, alles andere sofort."""
        self._finish_input()
        wait = key in DRAWN or key == "CImage"
        chosen = self.document.objects.get(self.selected) if self.document and key == "CPointer" else None
        if chosen and chosen.type in (4, 35):  # in der gewaehlten Soft Key Mask gibt es keine Stelle zu bestimmen
            self._insert(key, chosen.id)
            return
        self.adding = key if wait else None
        self.canvas.placing = wait
        self.canvas.viewport().setCursor(Qt.CursorShape.CrossCursor if wait else Qt.CursorShape.ArrowCursor)
        self.cancel.setEnabled(wait)
        if wait:
            self.tabs.setCurrentIndex(0)
            if self.alone.text() and self.mask is not None:
                self.show_mask(self.mask)
            self.statusBar().showMessage(tr("{title}: In die Maske klicken, wo es hin soll. Esc bricht ab", title=self._kind(key).title))
        elif key is None:
            self._state()
        elif key == "CSoftKey":
            keys = self._key_mask()
            if keys is None:
                self.report(tr("Nicht eingefügt"), tr("Die gezeigte Maske hat keine Soft Key Mask"))
            else:
                self._insert(key, keys)
        else:
            self._insert(key, None)

    @staticmethod
    def _kind(key):
        return pictures.KIND if key == "CImage" else KINDS[key]

    def ask_picture(self, title, width=None, bits=8):
        """Datei und Umrechnung abfragen: ein pictures.Picture oder None."""
        path, _ = QFileDialog.getOpenFileName(self, title, self.settings.value("pictures", ""), tr(pictures.FILTER))
        if not path:
            return None
        self.settings.setValue("pictures", str(Path(path).parent))
        try:
            image = pictures.read(Path(path))
            dialog = PictureDialog(self, image, Path(path).stem, width or min(image.width, self.document.sizes["mask"][0]), bits, title)
        except EditError as err:
            self.report(tr("Bild nicht gelesen"), str(err))
            return None
        return dialog.picture if dialog.exec() else None

    def start_picture(self):
        self.start_insert(None)
        picture = self.ask_picture(tr("Bild einfügen"))
        if picture:
            self.picture = picture
            self.start_insert("CImage")

    def replace_picture(self):
        document, oid = self.document, self.selected
        if not document or not document.is_project:
            return
        if oid not in document.objects or document.objects[oid].type != 20:
            self.report(tr("Nicht ersetzt"), tr("Bitte zuerst ein Bild wählen"))
            return
        self._finish_input()
        obj = document.objects[oid]
        picture = self.ask_picture(tr("Bild ersetzen"), obj["width"], {0: 1, 1: 4, 2: 8}[obj["format"]])
        if picture is None:
            return
        try:
            document.replace_picture(oid, picture)
        except EditError as err:
            self.report(tr("Nicht ersetzt"), str(err))
            return
        self.changed()
        self.statusBar().showMessage(tr("{name} hat ein neues Bild, an allen Stellen", name=document.name(oid)), 8000)

    def _key_mask(self):
        """Wohin neue Softkeys kommen: in die gewaehlte Soft Key Mask, sonst in die der gezeigten Maske."""
        objects = self.document.objects
        if self.selected in objects and objects[self.selected].type in (4, 35):
            return self.selected
        keys = objects[self.mask].values.get("soft_key_mask", NULL) if self.mask is not None else NULL
        return keys if keys in objects and objects[keys].type == 4 else None

    def _place(self, x, y):
        """Das vorderste Objekt unter dem Klick, das so ein Kind haben darf, wird das Elternobjekt."""
        document, kind = self.document, self._kind(self.adding)
        for area in reversed(self.canvas.hits(x, y)):
            parent = document.objects.get(area.path[-1])
            if parent and parent.type == 4 and accepts(document, parent.id, kind):
                self._insert(self.adding, parent.id)
                return
            if parent and parent.type in PLACED and accepts(document, parent.id, kind):
                edge = 4 if parent.type == 6 and not parent["options"] & 32 else 0
                self._insert(self.adding, parent.id, int(x) - area.x - edge, int(y) - area.y - edge)
                return
        self.statusBar().showMessage(tr("{title} ist an dieser Stelle nicht erlaubt. Woanders klicken oder Esc", title=kind.title), 8000)

    def _insert(self, key, parent, x=0, y=0):
        document = self.document
        self.start_insert(None)
        try:
            oid = document.insert_picture(self.picture, parent, x, y) if key == "CImage" else document.insert(key, parent, x, y)
        except EditError as err:
            self.report(tr("Nicht eingefügt"), str(err))
            return
        self.selected = None
        self.canvas.select(None)
        self.changed()
        self.select(oid)
        if key == "CSoftKeyMask":
            self.statusBar().showMessage(tr("{name} angelegt. Zuordnen: Datenmaske wählen und rechts bei \"Soft Key Mask\" eintragen",
                                            name=document.name(oid)), 12000)
            return
        text = tr("{name} angelegt", name=document.name(oid)) + (tr(" in {name}", name=document.name(parent)) if parent is not None else tr(", noch nicht verwendet"))
        if key == "CPointer":
            text += tr(". Sichtbar wird er, wenn rechts ein Ziel gewählt ist")
        if key in ("CInputList", "COutputList"):
            text += tr(". Einträge kommen rechts bei \"Weiterer Eintrag\" dazu")
        if key == "CAnimation":
            text += tr(". Jedes Objekt, das hineinkommt, ist ein Bild")
        if key == "CPolygon":
            text += tr(". Die Form ändert sich rechts bei \"Punkte\"")
        self.statusBar().showMessage(text, 8000)

    def _one_place(self):
        """Die gewaehlte Stelle, None mit Meldung, wenn es keine oder mehrere gibt."""
        places = self._chosen_places()
        if len(places) == 1:
            return places[0]
        name = self.document.name(self.selected)
        self.report(tr("Nicht möglich"), tr("{name} liegt in keinem Objekt", name=name) if not places else
                    tr("{name} kommt {count}-mal vor. Bitte die Stelle in der Maske anklicken.", name=name, count=len(places)))
        return None

    def _restructure(self, title, parent, action):
        """Gruppieren oder Aufloesen. Liefert None bei Fehler, sonst einen Hinweis, falls das Bild anders aussieht."""
        document = self.document

        def picture():
            renderer = document.renderer(True)
            return renderer.draw(parent, renderer.size(document.objects[parent])).tobytes()

        before = picture()
        try:
            action()
        except EditError as err:
            self.report(title, str(err))
            return None
        self.selected = None
        self.canvas.select(None)
        self.changed()
        return "" if picture() == before else tr(". Achtung: Das Bild hat sich geändert, weil sich Objekte überlappen oder abgeschnitten waren")

    def group_chosen(self):
        document = self.document
        if not document or not document.is_project or self.selected is None:
            return
        self._finish_input()
        places = self._chosen_places() if self.canvas.group else [self._one_place()]
        if None in places:
            return
        parent, made = places[0][0], []
        note = self._restructure(tr("Nicht gruppiert"), parent, lambda: made.append(document.group(places)))
        if note is None:
            return
        self.canvas.active = next((a for a in self.canvas.areas if a.path[-1] == made[0]), None)
        self.select(made[0])
        self.statusBar().showMessage(tr("{name} angelegt, darin {count} Objekte{note}", name=document.name(made[0]), count=len(places), note=note), 12000)

    def ungroup_chosen(self):
        document = self.document
        if not document or not document.is_project or self.selected is None:
            return
        self._finish_input()
        if self.canvas.group:
            self.report(tr("Nicht aufgelöst"), tr("Bitte nur einen Container wählen"))
            return
        place = self._one_place()
        if place is None:
            return
        parent, slot = place
        box = document.objects[parent]["children"][slot][0]
        name, count = document.name(box), len(document.objects[box].values.get("children", ()))
        note = self._restructure(tr("Nicht aufgelöst"), parent, lambda: document.ungroup(parent, slot))
        if note is None:
            return
        self._select_slots(parent, range(slot, slot + count))
        self.statusBar().showMessage(tr("{name} aufgelöst. Spricht das Steuergerät den Container {box} an, geht das jetzt ins Leere{note}",
                                        name=name, box=box, note=note), 12000)

    def _chosen_roots(self):
        """Die Auswahl zum Kopieren: Objekte mit Lage und ihr Elternobjekt."""
        document = self.document
        places = self._chosen_places()[:None if self.canvas.group else 1]
        roots = []
        for parent, slot in sorted(places):
            oid, *spot = document.objects[parent]["children"][slot]
            if oid not in (root[0] for root in roots):  # dasselbe Objekt zweimal ergibt eine Kopie
                roots.append((oid, *(spot or (0, 0))))
        return roots or [(self.selected, 0, 0)], places[0][0] if places else None

    def ask_series(self, plan, parent):
        """Fragt Anzahl und Abstand ab: der bestaetigte Dialog oder None."""
        document, renderer, size, room = self.document, self.document.renderer(True), None, None
        if parent is not None and document.objects[parent].type != 4:
            spots = [(x, y, *renderer.size(document.objects[oid])) for oid, x, y in plan.roots]
            size = (max(x + w for x, _, w, _ in spots) - min(s[0] for s in spots), max(y + h for _, y, _, h in spots) - min(s[1] for s in spots))
            room = renderer.size(document.objects[parent])
        dialog = SeriesDialog(self, document, plan, size, room)
        return dialog if dialog.exec() else None

    def make_series(self):
        document = self.document
        if not document or not document.is_project or self.selected is None:
            return
        self._finish_input()
        roots, parent = self._chosen_roots()
        try:
            answer = self.ask_series(copying.plan(document, roots), parent)
            if answer is None:
                return
            made = document.series(answer.plan, parent, answer.count.value(), answer.dx.value(), answer.dy.value(), answer.texts.isChecked())
        except EditError as err:
            self.report(tr("Reihe nicht angelegt"), str(err))
            return
        self.selected = None
        self.canvas.select(None)
        self.changed()
        self._select_made([ids[oid] for ids in made for oid, *_ in roots], parent)
        self.statusBar().showMessage(tr("{count} Kopien angelegt, zusammen {sum} Objekte", count=len(made), sum=sum(map(len, made))), 8000)

    def copy_chosen(self):
        """Merkt sich die Auswahl. Kopiert wird erst beim Einfuegen, nach dem Stand von dann."""
        document = self.document
        if not document or not document.is_project or self.selected is None:
            return
        self._finish_input()
        roots, parent = self._chosen_roots()
        try:
            copying.plan(document, roots)
        except EditError as err:
            self.report(tr("Nicht kopiert"), str(err))
            return
        self.clip, self.origin = (roots, parent, self.mask), document
        self._state()
        what = document.name(roots[0][0]) if len(roots) == 1 else tr("{count} Objekte", count=len(roots))
        self.statusBar().showMessage(tr("{what} gemerkt. Strg+V fügt eine Kopie ein", what=what)
                                     + (tr(", Strg+Umschalt+V verwendet dasselbe nochmal") if parent is not None else "")
                                     + tr(". Geht auch in einem anderen Projekt"), 8000)

    def _mouse(self):
        """Mausposition im Bild, None ausserhalb der Maskenansicht."""
        view = self.canvas.viewport()
        at = view.mapFromGlobal(QCursor.pos())
        if self.tabs.currentIndex() or not view.rect().contains(at) or not self.canvas.isVisible():
            return None
        at = self.canvas.mapToScene(at)
        return at.x(), at.y()

    def _foreign(self) -> bool:
        """Stammt das Gemerkte aus einem anderen Projekt?"""
        return self.origin is not None and self.origin.path != self.document.path

    def _target(self, roots, old_parent, old_mask):
        """Wohin eingefuegt wird: (Elternobjekt, x, y), None wenn es nicht geht."""
        document, foreign = self.document, self._foreign()
        origin = self.origin if foreign else document
        if roots[0][0] in origin.objects and origin.objects[roots[0][0]].type == 5:
            keys = self._key_mask()
            return (keys, 0, 0) if keys is not None and copying.fits(document, keys, roots, origin) else None
        inside, todo = set(), [] if foreign else [oid for oid, *_ in roots]
        while todo:  # nicht in das Original selbst einfuegen, nur weil die Maus noch darauf steht
            oid = todo.pop()
            if oid not in inside:
                inside.add(oid)
                todo += document.children(oid)
        mouse = self._mouse()
        for area in reversed(self.canvas.hits(*mouse)) if mouse else ():
            parent = document.objects.get(area.path[-1])
            if parent and parent.type == 4 and copying.fits(document, parent.id, roots, origin):
                return parent.id, 0, 0
            if parent and parent.type in PLACED and not inside & set(area.path) and copying.fits(document, parent.id, roots, origin):
                edge = 4 if parent.type == 6 and not parent["options"] & 32 else 0
                return parent.id, int(mouse[0]) - area.x - edge, int(mouse[1]) - area.y - edge
        x, y = min(root[1] for root in roots), min(root[2] for root in roots)
        if not foreign and self.mask == old_mask and old_parent in document.objects:
            return old_parent, x + 10, y + 10  # sonst laege die Kopie genau auf dem Original
        return (self.mask, x, y) if self.mask is not None and copying.fits(document, self.mask, roots, origin) else None

    def ask_copy(self, plan):
        """Der Plan nach Rueckfrage, None bei Abbruch."""
        dialog = CopyDialog(self, self.document, plan)
        return dialog.plan if dialog.exec() else None

    def ask_transfer(self, plan):
        """Wie ask_copy, fuer Objekte aus einem anderen Projekt."""
        dialog = TransferDialog(self, self.document, self.origin, plan)
        return dialog.plan if dialog.exec() else None

    def paste_copied(self, again=False):
        document = self.document
        if not self.clip or not document or not document.is_project:
            return
        self._finish_input()
        (roots, old_parent, old_mask), foreign = self.clip, self._foreign()
        try:
            plan = transfer.plan(self.origin, document, roots) if foreign else copying.plan(document, roots)
            spot = self._target(roots, old_parent, old_mask) if old_parent is not None else None
            if old_parent is not None and spot is None:
                self.report(tr("Nicht eingefügt"), tr("In dieser Maske ist das an keiner Stelle erlaubt"))
                return
            if again:
                if spot is None:
                    self.report(tr("Nicht eingefügt"), tr("Dieses Objekt hat keine Lage, es kann nur kopiert werden"))
                    return
                document.reuse(roots, *spot)
                made = [oid for oid, *_ in roots]
            elif foreign:
                plan = self.ask_transfer(plan) if plan.options or plan.missing or plan.notes or self.origin.sizes != document.sizes else plan
                if plan is None:
                    return
                ids = document.transfer(self.origin, plan, *(spot or ()))
                made = [ids[oid] for oid, *_ in roots]
            else:
                plan = self.ask_copy(plan) if plan.needs_question(document) else plan
                if plan is None:
                    return
                ids = document.paste(plan, *(spot or ()))
                made = [ids[oid] for oid, *_ in roots]
        except EditError as err:
            self.report(tr("Nicht eingefügt"), str(err))
            return
        self.selected = None
        self.canvas.select(None)
        self.changed()
        self._select_made(made, spot[0] if spot else None)
        what = document.name(made[0]) if len(made) == 1 else tr("{count} Objekte", count=len(made))
        text = tr("{what} nochmal verwendet, eine Änderung wirkt an allen Stellen", what=what) if again else tr("{what} eingefügt", what=what)
        if not again and len(plan.new) > len(made):
            text += tr(", mit Inhalt {count} Objekte", count=len(plan.new))
        if foreign and plan.missing:
            text += tr(". In den Makros fehlt noch 1 Ziel") if len(plan.missing) == 1 else tr(". In den Makros fehlen noch {count} Ziele",
                                                                                          count=len(plan.missing))
        self.statusBar().showMessage(text + (tr(", in {name}", name=document.name(spot[0])) if spot else ""), 8000)

    def _select_made(self, made, parent):
        """Waehlt das gerade Eingefuegte, damit es sich gleich verschieben laesst."""
        slots = len(self.document.sources[parent].children) if parent is not None else 0
        self._select_slots(parent, range(slots - len(made), slots), made[0])

    def _select_slots(self, parent, slots, fallback=None):
        """Waehlt diese Kinder von parent, soweit sie zu sehen sind."""
        areas = [area for area in self.canvas.areas if parent is not None and area.parent == parent and area.slot in slots]
        first = {area.slot: area for area in reversed(areas)}
        if len(first) > 1:
            self.select_many([first[slot] for slot in sorted(first)])
        else:
            self.canvas.active = next(iter(first.values()), None)
            self.select(self.canvas.active.path[-1] if self.canvas.active else parent if fallback is None else fallback)

    def _chosen_places(self):
        """Was Entf trifft: (Elternobjekt, Platz). Leer, wenn das Objekt nirgends liegt."""
        document, canvas = self.document, self.canvas
        if canvas.group:
            return [(area.parent, area.slot) for area in canvas.group]
        area = canvas.active
        if area and area.path[-1] == self.selected and area.parent is not None:
            return [(area.parent, area.slot)]
        if area and area.path[-1] == self.selected and area.key is not None:
            return [area.key]
        found = [(parent, slot) for parent, slot, *_ in document.places(self.selected)]
        shown = document.objects[self.mask].values.get("soft_key_mask", NULL) if self.mask is not None else NULL
        keys = [(obj.id, slot) for obj in document.pool if obj.type == 4
                for slot, (child,) in enumerate(obj["children"]) if child == self.selected]
        here = [place for place in keys if place[0] == shown]
        return here if len(here) == 1 and not found else found + keys  # die Tasten der gezeigten Maske sieht man

    def remove(self):
        document = self.document
        if not document or not document.is_project or self.selected is None:
            return
        self._finish_input()
        places = self._chosen_places()
        if len(places) > 1 and not self.canvas.group:
            self.report(tr("Nicht gelöscht"), tr("{name} kommt {count}-mal vor. Bitte die Stelle in der Maske anklicken und dann löschen.",
                                             name=document.name(self.selected), count=len(places)))
            return
        names, parent = dict(document.names), places[0][0] if places else None
        targets = [document.sources[p].children[slot].target for p, slot in places] or [self.selected]
        kind = document.objects[self.selected].type
        try:
            dead = document.remove(places) if places else document.remove(oid=self.selected)
        except EditError as err:
            self.report(tr("Nicht gelöscht"), str(err))
            return
        self.selected = None
        self.canvas.select(None)
        self.changed()
        self.select(parent if parent is not None and document.objects[parent].type != 4 else self.mask)
        if parent is None and kind in (1, 2, 4):
            self.statusBar().showMessage(tr("{names} mit Inhalt gelöscht, {count} Objekte. Ihre .jvi bleibt im Projektordner liegen",
                                            names=names[targets[0]], count=len(dead)), 12000)
            return
        text = tr("{names} gelöscht", names=names[targets[0]]) if len(targets) == 1 else tr("{count} Objekte gelöscht", count=len(targets))
        inside, kept = [i for i in dead if i not in targets], sorted({i for i in targets if i not in dead})
        if inside:
            text += tr(", mit Inhalt {count} Objekte", count=len(dead))
        if kept:
            text = tr("Hier entfernt. {names} bleibt im Pool, verwendet von {name}", names=names[kept[0]],
                      name=document.name(document.users[kept[0]][0][0]))
        self.statusBar().showMessage(text, 10000)

    def select_many(self, areas):
        """Mehrere Geschwister in der Maske gewaehlt."""
        self.canvas.select_many(areas)
        self.selected = areas[-1].path[-1]
        self.preview.canvas.select(None)
        self._show_many()

    def _show_many(self):
        document, areas = self.document, self.canvas.group
        parent = areas[0].parent
        rows = [Row(tr("Auswahl"), tr("{count} Objekte in {name}", count=len(areas), name=document.name(parent)), target=parent)]
        for area in areas:
            child, x, y = document.objects[parent]["children"][area.slot]
            rows.append(Row(document.name(child), f"{x}, {y}", field=PLACE if document.is_project else None, value=f"{x}, {y}",
                            place=(parent, area.slot)))
        self._show_rows(rows)
        self._rows(self.uses, [])

    def step(self, name):
        steps = self.document.undo_steps if name == "undo" else self.document.redo_steps
        if steps:
            getattr(self.document, name)()
            self.changed()

    def changed(self):
        """Nach einer Aenderung alles zeigen, ohne Baum und Auswahl zu verlieren."""
        line, scroll = self.details.currentRow(), self.details.verticalScrollBar().value()
        if self.tree_shows != self._tree_state():
            self._fill_tree()
        else:
            self._mark_tree()
        self._fill_masks()
        self._fill_messages()
        self._fill_table()
        self.draw()
        self._refresh_selection()
        self.details.setCurrentCell(line, 1)
        self.details.verticalScrollBar().setValue(scroll)
        self._state()
        if self.translations:
            self.translations.fill()

    def _refresh_selection(self):
        if self.canvas.group:
            self._show_many()
        elif self.selected is not None:
            oid, self.selected = self.selected, None
            self.select(oid if oid in self.document.objects else self.mask)  # Rueckgaengig kann es entfernt haben

    def _state(self):
        document = self.document
        self.insert_menu.setEnabled(document.is_project)
        for action in self.insert_menu.actions():  # was es in dieser VT-Version nicht gibt, fehlt im Menue
            if action.data():
                kind = masks.KINDS[action.data()][1] if action.data() in masks.KINDS else KINDS[action.data()].type
                action.setVisible(SINCE.get(kind, 2) <= document.vt)
        self.delete.setEnabled(document.is_project)
        self.unzoom.setEnabled(document.is_project)
        self.other_picture.setEnabled(document.is_project)
        self.copy.setEnabled(document.is_project)
        for item in (self.row, self.group_up, self.split):
            item.setEnabled(document.is_project)
        self.paste.setEnabled(document.is_project and self.clip is not None)
        self.again.setEnabled(document.is_project and self.clip is not None and self.clip[1] is not None and not self._foreign())
        self.translate.setEnabled(document.multilingual)
        for item in (self.view, self.view_title):
            item.setVisible(document.multilingual)
        languages = [(f"{x.name} ({x.code})", x.code) for x in document.resources.languages]
        if languages != [(self.view.itemText(i), self.view.itemData(i)) for i in range(self.view.count())]:
            self.view.clear()
            for title, code in languages:
                self.view.addItem(title, code)
        self.view.setCurrentIndex(self.view.findData(document.view))
        star = "*" if document.dirty else ""
        self.setWindowTitle(tr("{star}{name} / {name2} - Pool Maker {version}", star=star, name=document.path.parent.parent.name,
                               name2=document.path.name, version=__version__))
        for item, steps, word in ((self.undo, document.undo_steps, tr("&Rückgängig")), (self.redo, document.redo_steps, tr("&Wiederholen"))):
            item.setEnabled(bool(steps))
            item.setText(f"{word}: {steps[-1][0]}" if steps else word)
        text = tr("nur Ansicht, geändert werden können nur Projekte") if not document.is_project else \
            tr("Änderungen noch nicht gespeichert") if document.dirty else tr("keine offenen Änderungen")
        self.statusBar().showMessage(tr("{count} Objekte, {text}", count=len(document.pool), text=text))

    def open(self, path: Path) -> bool:
        try:
            document = Document(path)
        except DocumentError as err:
            self.report(tr("Öffnen nicht möglich"), str(err))
            return False
        same = self.document is not None and self.document.path == path
        view = self.document.view if same else ""
        if view in {x.code for x in document.resources.languages}:
            document.view = view
        self._close_translations()
        old = (self.mask, self.selected) if same else (None, None)
        self.document = document
        self.settings.setValue("folder", str(path.parent))
        if self.adding:
            self.start_insert(None)
        if not same:
            self.tree.clear()  # sonst blieben Zweige des alten Projekts offen
        self.preview.document, self.preview.softkeys = document, None
        self._fill_all(*old)
        return True

    def _fill_all(self, mask, selected, opened=()):
        """Alles neu zeigen. opened: aufgeklappte Zweige eines Baums, den es nicht mehr gibt."""
        document, self.mask, self.selected = self.document, mask, None
        self.configure.setEnabled(True)
        self._fill_tree(opened)
        self._fill_messages()
        self._fill_table()
        self._fill_masks()
        self.draw()
        first = selected if selected in document.objects else self.mask
        if first is None and document.pool:
            first = document.pool[0].id
        if first is not None:
            self.select(first)
        self._state()

    def _fill_masks(self):
        """Liste der Masken. Gibt es die gezeigte nicht mehr, kommt die Startmaske."""
        document = self.document
        every = [obj.id for obj in document.pool if obj.type in (1, 2, 34)]
        start = next((o["active_mask"] for o in document.pool if o.type == 0), None)
        self.mask = self.preview.mask = next((oid for oid in (self.mask, start, *every) if oid in every), None)
        with QSignalBlocker(self.masks):
            self.masks.clear()
            for oid in every:
                self.masks.addItem(f"{document.name(oid)} ({oid})", oid)
            self.masks.setCurrentIndex(self.masks.findData(self.mask))

    def report(self, title, text):
        QMessageBox.warning(self, title, text)

    def reset_zoom(self):
        document = self.document
        if not document or not document.is_project:
            return
        self._finish_input()
        try:
            touched = document.reset_zoom()
        except EditError as err:
            self.report(tr("Zoom nicht geändert"), str(err))
            return
        if not touched:
            self.statusBar().showMessage(tr("Alle Objekte stehen schon auf 100 %"), 8000)
            return
        self.changed()
        names = ", ".join(document.name(oid) for oid in touched[:4]) + (" ..." if len(touched) > 4 else "")
        self.statusBar().showMessage(tr("{count} Objekte auf 100 % gesetzt: {names}. Das Bild bleibt gleich", count=len(touched), names=names), 12000)

    def set_view(self, code: str):
        """Texte, Zeichensaetze und Bilder in dieser Sprache zeigen."""
        if not self.document or code == self.document.view:
            return
        self._finish_input()
        self.document.view = code
        self.view.setCurrentIndex(self.view.findData(code))
        self.draw()
        self._refresh_selection()

    def edit_translations(self):
        self._finish_input()
        if not self.translations:
            self.translations = TranslationDialog(self)
            self.translations.finished.connect(lambda _: self._close_translations())
        self.translations.show()
        self.translations.raise_()

    def _close_translations(self):
        dialog, self.translations = self.translations, None
        if dialog:
            dialog.close()
            dialog.deleteLater()

    def edit_settings(self):
        if SettingsDialog(self, self.document).exec():
            self.settings_changed()

    def settings_changed(self):
        self._fill_tree()
        self._fill_messages()
        self._fill_table()
        self.preview.page = 0
        self.draw()
        self._refresh_selection()
        self._state()

    # --- Fuellen --------------------------------------------------------
    def _item(self, oid, title=None):
        document = self.document
        item = QTreeWidgetItem([title or f"{document.name(oid)}  ({oid})"])
        item.setData(0, ID, oid)
        item.setToolTip(0, document.objects[oid].type_name)
        return item

    def _mark_tree(self):
        """Objekte mit Meldungen einfaerben."""
        worst = {f.object_id: f.level for f in reversed(self.document.findings)}  # schwerste zuerst sortiert

        def walk(item):
            level = worst.get(item.data(0, ID)) if item.data(0, ID) is not None else None
            item.setForeground(0, QBrush(QColor(LEVEL_COLORS[level])) if level else QBrush())
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def _tree_state(self):
        """Alles, was der Baum zeigt."""
        document = self.document
        return [(obj.id, document.name(obj.id), document.children(obj.id)) for obj in document.pool]

    def _open_branches(self):
        """Zweige als Pfade aus IDs, bei Gruppen aus ihrem Schluessel."""
        found = {}

        def walk(item, path):
            oid = item.data(0, ID)
            path = (*path, oid if oid is not None else item.data(0, ROW))
            found.setdefault(path, item)
            for i in range(item.childCount()):
                walk(item.child(i), path)

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i), ())
        return found

    def _fill_tree(self, opened=()):
        document = self.document
        opened = opened or [path for path, item in self._open_branches().items() if item.isExpanded()]
        self.tree_shows = self._tree_state()
        with QSignalBlocker(self.tree):
            self.tree.clear()

            def add(parent, oid, path):
                item = self._item(oid)
                parent.addChild(item)
                if oid not in path and len(path) < 40:
                    for child in document.children(oid):
                        add(item, child, (*path, oid))

            view = QTreeWidgetItem([tr("Aufbau")])
            view.setData(0, ROW, "view")
            self.tree.addTopLevelItem(view)
            for kinds in ((0,), (1, 2), (29, 30, 31, 32, 33), (34, 35)):
                for obj in document.pool:
                    if obj.type in kinds:
                        add(view, obj.id, ())
            view.setExpanded(True)
            every = QTreeWidgetItem([tr("Alle Objekte nach Typ")])
            every.setData(0, ROW, "types")
            self.tree.addTopLevelItem(every)
            for kind, (name, _) in TYPES.items():
                found = [obj.id for obj in document.pool if obj.type == kind]
                if found:
                    group = QTreeWidgetItem([tr("{name}  ({count} Stück)", name=name, count=len(found))])
                    group.setData(0, ROW, name)
                    every.addChild(group)
                    for oid in found:
                        group.addChild(self._item(oid))
            branches = self._open_branches() if opened else {}
            for path in opened:
                if path in branches:
                    branches[path].setExpanded(True)
        self._mark_tree()

    def _fill_messages(self):
        findings, table = self.document.findings, self.messages
        with QSignalBlocker(table):
            table.setRowCount(len(findings))
            for row, item in enumerate(findings):
                name = self.document.name(item.object_id) if item.object_id is not None else ""
                for column, text in enumerate((item.title, name, item.text)):
                    cell = QTableWidgetItem(text)
                    cell.setData(ID, item.object_id)
                    cell.setToolTip(text)
                    if column == 0:
                        cell.setForeground(QColor(LEVEL_COLORS[item.level]))
                    table.setItem(row, column, cell)
            table.setCurrentCell(-1, -1)
        table.setColumnWidth(0, 80)
        table.setColumnWidth(1, 220)
        count = [sum(f.level == level for f in findings) for level in LEVEL_COLORS]
        where = tr("Terminal {stem}", stem=Path(self.document.settings.terminal).stem) if self.document.terminal else tr("VT-Version {vt}", vt=self.document.vt)
        self.message_dock.setWindowTitle(tr("Meldungen: {count} Fehler, {count2} Warnungen, {count3} Hinweise ({where})", count=count[0],
                                            count2=count[1], count3=count[2], where=where))

    def _fill_table(self):
        document, renderer = self.document, self.document.renderer()
        rows = []
        for obj in document.pool:
            width, height = renderer.size(obj)
            users = {user for user, _ in document.users.get(obj.id, ())}
            count = sum(f.object_id == obj.id for f in document.findings)
            rows.append((obj.id, document.name(obj.id), obj.type_name, (width * height, f"{width} x {height}" if width else ""),
                         len(users), count))
        with QSignalBlocker(self.table.selectionModel()):
            self.model.setRowCount(0)
            for values in rows:
                line = []
                for value in values:
                    key, text = value if isinstance(value, tuple) else (value, str(value))
                    cell = QStandardItem(text)
                    cell.setData(key.lower() if isinstance(key, str) else key, ID)
                    line.append(cell)
                self.model.appendRow(line)

    def _rows(self, table, rows):
        table.setRowCount(len(rows))
        for index, (name, text, target, icon) in enumerate(rows):
            for column, value in enumerate((name, text)):
                cell = QTableWidgetItem(value)
                cell.setData(ID, target)
                cell.setToolTip(value)
                if column and icon:
                    cell.setIcon(icon)
                if column and target is not None and table is self.details:
                    cell.setForeground(QColor("#1565c0"))
                table.setItem(index, column, cell)

    # --- Auswahl --------------------------------------------------------
    def _jump(self, table, row):
        cell = table.item(row, 0) if row >= 0 else None
        if cell and cell.data(ID) in (self.document.objects if self.document else ()):
            self.select(cell.data(ID))

    def _jump_from_value(self, row, column):
        """Aenderbare Verweise oeffnen beim Klick auf den Wert die Auswahl, dort springt nur der Name."""
        cell = self.details.item(row, 1)
        if column == 0 or not (cell and cell.data(ROW) and cell.data(ROW).field):
            self._jump(self.details, row)

    def _tree_chosen(self, item, _):
        if item and item.data(0, ID) is not None:
            self.select(item.data(0, ID))

    def _mask_chosen(self):
        if self.masks.currentData() is not None:
            self.show_mask(self.masks.currentData())
            self.select(self.mask)

    def show_mask(self, oid):
        self.mask = self.preview.mask = oid
        with QSignalBlocker(self.masks):
            self.masks.setCurrentIndex(self.masks.findData(oid))
        self.draw()

    def draw(self):
        """Editoransicht: alle Tasten der Maske, unabhaengig vom Terminal."""
        if not self.document:
            return
        self.alone.clear()
        if self.mask is None:
            self.canvas.clear()
        else:
            renderer = self.document.renderer(self.hidden.isChecked())
            image = renderer.screen(self.mask, renderer.keys(self.mask),
                                    self.document.settings.place, self.document.settings.per_line, mark_empty=True)
            self.canvas.show_image(image, renderer.areas)
        self.preview.refresh()

    def _picked_in_preview(self, oid):
        """Die angeklickte Stelle gilt auch in der Maskenansicht, dort setzt Entf an."""
        spot = Canvas.spot(self.preview.canvas.active)
        self.select(oid)
        self.canvas.active = next((area for area in self.canvas.areas if Canvas.spot(area) == spot), self.canvas.active)
        self.canvas._mark()

    def select(self, oid: int):
        document = self.document
        if not document or oid not in document.objects:
            return
        if oid == self.selected and self.canvas.selected == oid and not self.canvas.group:
            return
        self.selected = oid
        obj = document.objects[oid]
        if obj.type in (1, 2, 34):
            if oid != self.mask or self.alone.text():
                self.show_mask(oid)
        elif not any(area.path[-1] == oid for area in self.canvas.areas) or self.alone.text():
            masks = document.masks_with(oid)
            if masks and (self.mask not in masks or self.alone.text()):
                self.show_mask(masks[0])
            if not masks:
                self._show_alone(oid)
        for canvas in (self.canvas, self.preview.canvas):
            canvas.select(oid)
        self._show_rows(document.rows(oid))
        self._rows(self.uses, [(document.name(user), shown(word), user, None) for user, word in document.users.get(oid, ())])
        self._follow(oid)

    def _show_rows(self, rows):
        colors = self.document.renderer().colors
        self._rows(self.details, [(row.name, row.text, row.target, swatch(colors[row.color]) if row.color is not None else None)
                                  for row in rows])
        hints = {"bool": tr("Klick schaltet um"), "color": tr("Klick öffnet die Farbtafel"), "text": tr("Klick zum Ändern, \\n ist ein Zeilenumbruch"),
                 "angle": tr("0 ist rechts, 90 oben, 180 links, 270 unten. Klick zum Ändern, in Schritten von 2 Grad"),
                 "points": tr("Klick zum Ändern als (x,y)(x,y)(x,y), gemessen ab der linken oberen Ecke des Polygons"),
                 "ref": tr("Klick zeigt die Auswahl, Doppelklick auf den Namen links springt zum Objekt"),
                 "place": tr("Klick zum Ändern als x, y. In der Maske geht es auch mit der Maus oder den Pfeiltasten")}
        for line, row in enumerate(rows):
            cell = self.details.item(line, 1)
            cell.setData(ROW, row)
            if row.field:
                if row.field.kind == "bool":
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)  # der Klick geht an _edit
                    cell.setCheckState(Qt.CheckState.Checked if row.value else Qt.CheckState.Unchecked)
                hint = tr("Klick zum Ändern") if row.field.part and row.field.kind == "text" else hints.get(row.field.kind, tr("Klick zum Ändern"))
                cell.setToolTip(f"{row.text}\n{hint}".strip())
                self.details.item(line, 0).setToolTip(row.name)
            else:
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                cell.setBackground(QColor("#f3f3f3"))
                cell.setToolTip(tr("{text}\nDoppelklick springt zum Objekt", text=row.text) if row.target is not None else row.text)
        # resizeColumnToContents laesst eingerueckte Namen zu schmal
        widest = max((self.details.fontMetrics().horizontalAdvance(row.name) for row in rows), default=0)
        self.details.setColumnWidth(0, min(max(widest + 24, 90), 220))

    def _show_alone(self, oid):
        """Objekte, die in keiner Maske vorkommen, einzeln zeigen."""
        renderer = self.document.renderer(True)
        width, height = renderer.size(self.document.objects[oid])
        if width and height:
            self.canvas.show_image(renderer.draw(oid), renderer.areas)
            self.alone.setText(tr("Einzeln gezeigt, kommt in keiner Maske vor"))

    def _follow(self, oid):
        """Baum und Liste zur Auswahl mitfuehren, ohne neue Auswahl auszuloesen."""
        current = self.tree.currentItem()
        if not current or current.data(0, ID) != oid:
            with QSignalBlocker(self.tree):
                item = self._find(oid)
                if item:
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
        with QSignalBlocker(self.table.selectionModel()):
            for row in range(self.proxy.rowCount()):
                index = self.proxy.index(row, 0)
                if index.data(ID) == oid:
                    if self.table.currentIndex().row() != row:
                        self.table.selectRow(row)
                    self.table.scrollTo(index)
                    break
            self.table.viewport().update()

    def _find(self, oid):
        """Bevorzugt die Stelle unter der gezeigten Maske."""
        found = []

        def walk(item, inside):
            inside = inside or item.data(0, ID) == self.mask
            if item.data(0, ID) == oid:
                found.append((not inside, len(found), item))
            for i in range(item.childCount()):
                walk(item.child(i), inside)

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i), False)
        return min(found)[2] if found else None


def qt_texts(app):
    """Knoepfe wie Speichern und Abbrechen in der eingestellten Sprache. Englisch ist in Qt eingebaut."""
    for old in app.findChildren(QTranslator):
        app.removeTranslator(old)
        old.deleteLater()
    translator = QTranslator(app)
    if language.current() == "de" and translator.load("qtbase_de", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)


def set_icon(app: QApplication):
    """Eigenes Symbol in Titelleiste und Taskleiste, unter Linux kommt es aus dem Menueeintrag."""
    if sys.platform == "win32":
        import ctypes
        # Ohne eigene Kennung zeigt die Taskleiste das Symbol von pythonw.exe
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PoolMaker")
        app.setWindowIcon(QIcon(str(ICON)))


def main() -> int:
    # Zuordnung zum Menueeintrag unter Linux, muss vor QApplication stehen: Qt meldet sich dort damit an
    QApplication.setDesktopFileName("poolmaker")
    app = QApplication(sys.argv)
    set_icon(app)
    chosen = QSettings("Pool Maker", "Pool Maker").value("language", "")
    language.use(chosen if chosen in language.LANGUAGES else language.system())
    qt_texts(app)
    window = Window()
    window.show()
    if len(sys.argv) > 1:
        window.open(Path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
