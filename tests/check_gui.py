"""Bedient die Oberflaeche ohne sichtbares Fenster und prueft das Verhalten.

    .venv/Scripts/python tests/check_gui.py [Ordner mit Projekten] [--bilder Ordner]
"""
import argparse
import shutil
import sys
import tempfile
import tomllib
import traceback
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QIcon, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from poolmaker import __version__, copying, gui, macros, objects  # noqa: E402
from poolmaker.gui import ID, ColorDialog, CopyDialog, SeriesDialog, SettingsDialog, Window, qt_texts  # noqa: E402
from poolmaker.iop import serialize  # noqa: E402
from poolmaker.render import BACK, NEXT  # noqa: E402
from poolmaker.settings import Settings  # noqa: E402
from tests.lab import lab  # noqa: E402
from tests.paths import PROJECTS  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path, nargs="?",
                    default=PROJECTS)
parser.add_argument("--bilder", type=Path)
args = parser.parse_args()
failed = []
# Fehler in Signalen beenden Qt-Programme nicht, hier sollen sie auffallen
sys.excepthook = lambda *err: (failed.append("Ausnahme"), traceback.print_exception(*err))


def check(name, good):
    if not good:
        failed.append(name)
        print("FEHLER", name)


temp = Path(tempfile.mkdtemp())
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(temp))  # nicht die echten Einstellungen
app = QApplication([])
qt_texts(app)
window = Window()
window.settings = QSettings(str(temp / "test.ini"), QSettings.Format.IniFormat)
reports = []
window.report = lambda title, text: reports.append(text)
window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
window.show()
check("Programmsymbol", {16, 32, 256} <= {size.width() for size in QIcon(str(gui.ICON)).availableSizes()})


def picture(name):
    if args.bilder:
        args.bilder.mkdir(parents=True, exist_ok=True)
        app.processEvents()
        window.grab().save(str(args.bilder / f"{name}.png"))


projects = sorted(args.folder.glob("*/*/*.jvp"))
before = {file: file.stat().st_mtime_ns for path in projects for file in path.parent.rglob("*") if file.is_file()}
for path in projects:
    name = path.parts[-3]
    check(f"{name}: oeffnen", window.open(path))
    document = window.document
    for oid in document.objects:
        window.select(oid)
        check(f"{name}: {oid} gewaehlt", window.selected == oid and window.canvas.selected == oid)
        item = window.tree.currentItem()
        check(f"{name}: {oid} im Baum", item is not None and item.data(0, ID) == oid)
        check(f"{name}: {oid} in der Liste", window.table.currentIndex().siblingAtColumn(0).data(ID) == oid)
        shown = any(area.path[-1] == oid for area in window.canvas.areas)
        hidden = any(document.objects[i].type == 3 and document.objects[i]["hidden"] for i in document.objects)
        # Listen und Animationen zeigen immer nur einen Eintrag
        hidden |= any(document.objects[user].type in (10, 37, 44) for user, _ in document.users.get(oid, ()) if user in document.objects)
        if document.masks_with(oid) and window.canvas.areas and not hidden and document.objects[oid].type in range(5, 20):
            check(f"{name}: {oid} in der Maske zu sehen", shown)
    for index in range(window.masks.count()):
        window.masks.setCurrentIndex(index)
        check(f"{name}: Maske gewechselt", window.mask == window.masks.itemData(index) == window.preview.mask)
        for real in (5, 6, 12):
            document.settings = replace(document.settings, real=real)
            window.preview.refresh()
            for _ in range(window.preview.pages):
                window.preview.turn(1)
    window.hidden.toggle()
    window.hidden.toggle()
print(f"{len(projects)} Projekte, alle Objekte und Masken angewaehlt")

# Einstellungen werden gespeichert, deshalb ab hier mit einer Kopie
copy = temp / "Workspace" / "DefaultPool"
shutil.copytree(args.folder / "Workspace" / "DefaultPool", copy, ignore=shutil.ignore_patterns("Output"))
window.open(copy / "DefaultPool.jvp")
app.processEvents()


def click(oid, canvas=window.canvas):
    area = next(a for a in canvas.areas if a.path[-1] == oid)
    canvas.centerOn(area.x, area.y)
    at = canvas.mapFromScene(QPointF(area.x + area.width - 3, area.y + 3))
    QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at)


names = {name: oid for oid, name in window.document.names.items()}
window.show_mask(1000)
window.select(1000)
click(names["Button_A1"])
first = window.selected
check("Klick waehlt ein Objekt im Knopf", first == names["Button_A1"] or names["Button_A1"] in window.canvas.path)
picture("maske")
click(names["Button_A1"])
check("Zweiter Klick waehlt das umgebende Objekt", window.selected in window.canvas.path[:-1])
spots = {window.document.names[a.path[0]]: (a.x, a.y) for a in window.canvas.areas if len(a.path) == 1}
check("F1 rechts aussen, F7 links daneben",
      spots["SoftKey_F1"] == (560, 0) and spots["SoftKey_F7"] == (480, 0) and spots["SoftKey_F6"] == (560, 400))

preview = window.preview


def configure(**values):
    """Bedient den Einstellungsdialog und bestaetigt ihn."""
    dialog = SettingsDialog(window, window.document)
    for key, value in values.items():
        widget = getattr(dialog, key)
        (widget.setText if key == "file" else widget.setCurrentText if key == "place" else widget.setValue)(value)
    dialog.accept()
    if dialog.result():
        window.settings_changed()
    return dialog


check("Vorgabe aus dem Projekt", window.document.settings == Settings(12, 64, "zwei Spalten rechts", 6))
window.tabs.setCurrentIndex(1)
app.processEvents()
check("Alles auf einer Seite: kein Blaettern zu sehen", not preview.pager.isVisible())
dialog = SettingsDialog(window, window.document)
check("Ab VT4 sind die virtuellen fest", not dialog.virtual.isEnabled() and dialog.virtual.value() == 64)
if args.bilder:
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    app.processEvents()
    dialog.grab().save(str(args.bilder / "einstellungen.png"))
    dialog.close()
configure(real=6)
app.processEvents()


def shown():
    """Tasten und Blaettertasten der Vorschau mit ihrer Lage."""
    return {a.path[0]: (a.x, a.y) for a in preview.canvas.areas if len(a.path) == 1 and a.path[0] != preview.mask
            and getattr(window.document.objects.get(a.path[0]), "type", None) != 4}  # ohne die Flaeche der Soft Key Mask


def f(first, last):
    return {names[f"SoftKey_F{i}"] for i in range(first, last + 1)}


check("6 reale: Seite 1 zeigt F1 bis F4 und nur Weiter", set(shown()) == f(1, 4) | {NEXT} and preview.pages == 3)
check("Weiter liegt auf dem letzten Platz", shown()[NEXT] == (480, 400) and not preview.next.isVisible())
window.select(names["SoftKey_F1"])
click(NEXT, preview.canvas)
check("Seite 2 zeigt F5 bis F8 und beide", set(shown()) == f(5, 8) | {BACK, NEXT} and shown()[BACK] == (480, 320))
check("Blaettern aendert die Auswahl nicht", window.selected == names["SoftKey_F1"])
picture("vorschau")
click(NEXT, preview.canvas)
check("Seite 3 zeigt F9 bis F12 und nur Zurueck", set(shown()) == f(9, 12) | {BACK})
same = next(o.id for o in window.document.pool if o.type == 1 and o.id != window.mask
            and o["soft_key_mask"] == window.document.objects[window.mask]["soft_key_mask"])
window.show_mask(same)
check("Gleiche Soft Key Mask behaelt die Seite", preview.page == 2)
window.show_mask(1000)
click(BACK, preview.canvas)
check("Zurueck", preview.page == 1)
configure(navigation=1)
check("Eine Blaettertaste: 5 + 5 + 2", preview.pages == 3 and set(shown()) == f(1, 5) | {NEXT})
for _ in range(3):
    click(NEXT, preview.canvas)
check("Eine Blaettertaste beginnt von vorn", preview.page == 0)
configure(navigation=0)
app.processEvents()
check("Eigene Tasten: 6 + 6", preview.pages == 2 and set(shown()) == f(1, 6) and preview.next.isVisible())
preview.next.click()
check("Eigene Tasten: Seite 2", set(shown()) == f(7, 12))
configure(navigation=2)
window.reload()
check("Einstellungen bleiben nach dem Neuladen", window.document.settings.real == 6)
configure(real=12, place="links und rechts")
check("Anordnung gilt auch in der Maske", any(len(a.path) == 1 and a.x == 0 for a in window.canvas.areas if a.path[0] == names["SoftKey_F7"]))
configure(place="zwei Spalten rechts")

window.tabs.setCurrentIndex(2)
window.search.setText("softkey_f1")
check("Suche", window.proxy.rowCount() == 8)
window.search.clear()
picture("liste")
window.tabs.setCurrentIndex(0)

(copy / "klein.txt").write_text("vt_version=3\ndesignator_area_max_x_dots=60\ndesignator_area_max_y_dots=32\nfont_size=7FFF\n"
                                "font_style=7F\ngraphic_type=1\nnumber_virtual_softkeys_max=6\nnumber_physical_softkeys=6")
dialog = configure(file="klein.txt")
check("Terminal: Tastenzahlen gesperrt", not dialog.real.isEnabled() and not dialog.virtual.isEnabled())
check("Terminal: Meldungen", window.messages.rowCount() > 5 and window.messages.item(0, 0).text() == "Fehler")
check("Terminal: Baum behaelt die Auswahl", window.tree.currentItem().data(0, ID) == window.selected)
check("6 reale, 6 virtuelle: kein Blaettern", preview.pages == 1 and set(shown()) == f(1, 6) and "6 nicht erreichbar" in preview.info.text())
window.messages.setCurrentCell(0, 0)
check("Meldung springt zum Objekt", window.selected == window.document.findings[0].object_id)
picture("terminal")
count = len(reports)
check("Fehlende Terminaldatei wird abgelehnt", not configure(file="fehlt.txt").result() and len(reports) == count + 1)
check("Einstellungen dabei unveraendert", window.document.settings.terminal == "klein.txt")
configure(file="")
check("Ohne Terminal keine Meldungen", window.messages.rowCount() == 0)

toml = copy / "poolmaker.toml"
for newline in ("\n", "\r\n"):
    rest = newline.join(("# Kommentar mit Ä", "[[4diac]]", 'folder = "a [b]"', "", "[[4diac]]  # zwei", 'folder = "c"'))
    toml.write_bytes((rest + newline * 2 + "[softkeys]" + newline + "real = 5" + newline).encode())
    window.reload()
    check("5 reale Tasten", window.document.settings.real == 5)
    configure(real=8)
    text = toml.read_bytes().decode()
    check("Rest der poolmaker.toml bleibt", text.startswith(rest + newline * 2 + "[softkeys]") and text.count("[softkeys]") == 1
          and (newline == "\r\n") == ("\r\n" in text) and tomllib.loads(text)["softkeys"]["real"] == 8)
for text in ("[softkeys]\nreal = 99", "[softkeys]\nplace = 'oben'", "[softkeys]\nnavigation = 3", "[softkeys]\nreal = 2", "[softkeys]\nfalsch = 1", "kaputt [", "[terminal]\nfile = 'fehlt.txt'",
             "softkeys = 3"):
    toml.write_text(text)
    window.reload()
    check(f"Falsche Einstellung gemeldet: {text!r}", "Einstellungen" in window.messages.item(0, 2).text())
toml.write_text("kaputt [")
check("Kaputte Datei wird nicht ueberschrieben", not configure(real=6).result() and toml.read_text() == "kaputt [")
toml.unlink()

# --- Eigenschaften aendern, weiter mit der Kopie ---
window.tabs.setCurrentIndex(0)
answers, asked = [], []
window.ask = lambda text: (asked.append(text), answers.pop(0))[1]
jop = copy / "DefaultPool.jop"
original = jop.read_bytes()


def line_of(label):
    return next(i for i in range(window.details.rowCount()) if window.details.item(i, 0).text() == label)


def click_value(label):
    item = window.details.item(line_of(label), 1)
    window.details.scrollToItem(item)
    QTest.mouseClick(window.details.viewport(), Qt.MouseButton.LeftButton, pos=window.details.visualItemRect(item).center())
    app.processEvents()


def value(label):
    return window.details.item(line_of(label), 1).text()


def enter(label, text, key=Qt.Key.Key_Return):
    click_value(label)
    editor = window.delegate.editor
    editor.setText(text)
    QTest.keyClick(editor, key)
    app.processEvents()
    app.processEvents()


button = names["Button_A1"]
window.select(button)
enter("Breite", "120")
check("Breite geaendert und gezeichnet", value("Breite") == "120" and window.document.objects[button]["width"] == 120
      and next(a for a in window.canvas.areas if a.path[-1] == button).width == 120)
check("Version im Titel", window.windowTitle().endswith(f" - Pool Maker {__version__}"))
check("Stern im Titel, Auswahl bleibt", window.windowTitle().startswith("*") and window.selected == button
      and window.tree.currentItem().data(0, ID) == button)
check("Platte noch unveraendert", jop.read_bytes() == original)
enter("Höhe", "55", Qt.Key.Key_Escape)
check("Esc bricht ab", value("Höhe") == "80")
count = len(reports)
enter("Höhe", "99999")
check("Zu grosse Zahl wird abgelehnt", len(reports) == count + 1 and value("Höhe") == "80")
click_value("Rastend")
check("Klick schaltet um", value("Rastend") == "ja" and window.document.objects[button]["options"] == 1)
click_value("Eingerastet")
check("Eingerastet erscheint und wirkt", window.document.objects[button]["options"] == 3)


def with_dialog(act):
    """Bedient den Farbdialog, sobald er offen ist."""
    def go():
        dialog = app.activeModalWidget()
        act(dialog)
    QTimer.singleShot(0, go)


def press(index):
    def act(dialog):
        if args.bilder:
            dialog.grab().save(str(args.bilder / "farben.png"))
        QTest.mouseClick(dialog.table, Qt.MouseButton.LeftButton, pos=dialog.table.cell(index).center())
        if dialog.isVisible():
            dialog.reject()
    return act


real_init = ColorDialog.__init__


def quiet(self, *values):
    real_init(self, *values)
    self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)


ColorDialog.__init__ = quiet
with_dialog(press(44))
click_value("Hintergrundfarbe")
check("Farbe gewaehlt", value("Hintergrundfarbe") == "44" and window.document.objects[button]["background"] == 44)
with_dialog(press(196))
click_value("Hintergrundfarbe")
check("Doppelte Farbe waehlt die kleinere Nummer", value("Hintergrundfarbe") == "12")
window.undo.trigger()
check("Farbe zurueck", value("Hintergrundfarbe") == "44")
table = ColorDialog(window, "", window.document.renderer().colors, 1, 256, 16).table
check("16-Farben-Terminal: 0 bis 15 und ihre Doppelten", [i for i in range(256) if not table.blocked(i)]
      == [*range(16), 16, 19, 21, 34, 37, 46, 51, 124, 127, 142, 145, 188, 196, 201, 226, 231])
picture("aendern")

text = names["OutputString_Button_A1"]
window.select(text)
enter("Text", "Grüß\\r\\nGott")
check("Text mit Umbruch", window.document.objects[text]["text"] == "Grüß\r\nGott".encode("latin-1") and value("Text") == "Grüß\\r\\nGott")
click_value("Ausrichtung waagerecht")
box = window.delegate.editor
box.setCurrentText("rechts")
box.activated.emit(2)
app.processEvents()
app.processEvents()
check("Auswahlliste", value("Ausrichtung waagerecht") == "rechts" and window.document.objects[text]["justification"] & 3 == 2)

steps = len(window.document.undo_steps)
check("Sechs Schritte", steps == 6)
for _ in range(steps):
    window.undo.trigger()
check("Alles rueckgaengig", not window.document.dirty and not window.undo.isEnabled() and window.document.objects[button]["width"] == 160
      and not window.windowTitle().startswith("*"))
for _ in range(steps):
    window.redo.trigger()
check("Alles wiederholt", window.document.objects[button]["background"] == 44 and not window.redo.isEnabled())

answers.append("cancel")
window.reload()
check("Neu laden abgebrochen", window.document.dirty and asked)
answers.append("cancel")
check("Schliessen abgebrochen", not window.close() and window.isVisible())
click_value("Text")
window.delegate.editor.setText("offen")
window.save()
check("Speichern nimmt die offene Eingabe mit", window.document.objects[text]["text"] == b"offen" and not window.document.dirty)
check("Gespeichert", jop.read_bytes() != original and len(jop.read_bytes().splitlines()) == len(original.splitlines()))
window.reload()
check("Nach dem Neuladen noch da", window.document.objects[button]["width"] == 120 and window.document.objects[text]["text"] == b"offen")
window.select(button)
enter("Breite", "77")
jop.write_bytes(jop.read_bytes() + b"\n")
count = len(reports)
check("Fremde Aenderung verhindert das Speichern", not window.save() and len(reports) == count + 1 and window.document.dirty)
answers.append("discard")
window.reload()
check("Verworfen", window.document.objects[button]["width"] == 120)
jop.write_bytes(original)
window.reload()

# --- Verschieben ---
canvas = window.canvas
window.show_mask(1000)
left, control, shift = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
none = Qt.KeyboardModifier.NoModifier


def area_of(name, index=0):
    return [a for a in canvas.areas if a.path[-1] == names[name]][index]


def drag(start, dx, dy, keys=none, drop=True):
    """Zieht mit der Maus von einem Punkt der Szene."""
    points = [canvas.mapFromScene(QPointF(start[0] + dx * part, start[1] + dy * part)) for part in (0, 0.5, 1)]
    QTest.mousePress(canvas.viewport(), left, keys, points[0])
    for point in points[1:]:
        event = QMouseEvent(QEvent.Type.MouseMove, QPointF(point), canvas.viewport().mapToGlobal(QPointF(point)), Qt.MouseButton.NoButton,
                            left, keys)
        QApplication.sendEvent(canvas.viewport(), event)
    if drop:
        QTest.mouseRelease(canvas.viewport(), left, keys, points[-1])
    app.processEvents()


def corner(area):
    return area.x + 2, area.y + 2


def place(name, parent="DataMask_M1"):
    return next((x, y) for child, x, y in window.document.objects[names[parent]]["children"] if child == names[name])


latch, number_1 = place("Button_L1"), place("OutputNumber_N1")
window.select(1000)
drag(corner(area_of("Button_L1")), 25, 12)
check("Ziehen verschiebt", place("Button_L1") == (latch[0] + 25, latch[1] + 12) and window.selected == names["Button_L1"])
check("Lage steht in den Eigenschaften", value("Lage in DataMask_M1") == f"{latch[0] + 25}, {latch[1] + 12}")
drag(corner(area_of("Button_L1")), 30, 5, shift)
check("Umschalt: nur waagerecht", place("Button_L1") == (latch[0] + 55, latch[1] + 12))
drag(corner(area_of("Button_L1")), -20, -20, drop=False)
QTest.keyClick(canvas, Qt.Key.Key_Escape)
QTest.mouseRelease(canvas.viewport(), left)
check("Esc bricht das Ziehen ab", place("Button_L1") == (latch[0] + 55, latch[1] + 12) and not canvas.ghosts)
steps = len(window.document.undo_steps)
for key, keys in ((Qt.Key.Key_Left, none), (Qt.Key.Key_Left, none), (Qt.Key.Key_Down, shift)):
    QTest.keyClick(canvas, key, keys)
check("Pfeiltasten, ein Schritt", place("Button_L1") == (latch[0] + 53, latch[1] + 22) and len(window.document.undo_steps) == steps + 1)
enter("Lage in DataMask_M1", f"{latch[0]}; {latch[1]}")
check("Lage eingetippt", place("Button_L1") == latch)
count = len(reports)
enter("Lage in DataMask_M1", "links")
check("Falsche Lage abgelehnt", len(reports) == count + 1 and place("Button_L1") == latch)

window.select(1000)
click(names["Button_L1"])
other = area_of("OutputNumber_N1")
QTest.mouseClick(canvas.viewport(), left, control, canvas.mapFromScene(QPointF(*corner(other))))
check("Strg+Klick waehlt zwei", len(canvas.group) == 2 and "2 Objekte in DataMask_M1" == value("Auswahl"))
picture("mehrfach")
steps = len(window.document.undo_steps)
drag(corner(area_of("OutputNumber_N1")), 10, 20)
check("Beide verschoben, ein Schritt", place("Button_L1") == (latch[0] + 10, latch[1] + 20) and len(canvas.group) == 2
      and place("OutputNumber_N1") == (number_1[0] + 10, number_1[1] + 20) and len(window.document.undo_steps) == steps + 1)
QTest.keyClick(canvas, Qt.Key.Key_Up)
check("Pfeiltaste fuer beide", place("Button_L1")[1] == latch[1] + 19 and place("OutputNumber_N1")[1] == number_1[1] + 19)
QTest.mouseClick(canvas.viewport(), left, control, canvas.mapFromScene(QPointF(*corner(area_of("OutputNumber_N1")))))
check("Strg+Klick nimmt wieder heraus", not canvas.group and window.selected == names["Button_L1"])
text_in = next(a for a in canvas.areas if a.path[-2:] == (names["Button_A1"], names["OutputString_Button_A1"]))
QTest.mouseClick(canvas.viewport(), left, control, canvas.mapFromScene(QPointF(*corner(text_in))))
check("Strg+Klick in einen Container nimmt den Container", {a.path[-1] for a in canvas.group} == {names["Button_L1"], names["Container_B"]})
click(names["OutputNumber_N2"])
check("Normaler Klick hebt die Mehrfachauswahl auf", not canvas.group)
while window.document.undo_steps:
    window.undo.trigger()
check("Verschieben rueckgaengig", place("Button_L1") == latch and jop.read_bytes() == original and not window.document.dirty)

window.select(1000)
drag((245, 270), 225, 110)
check("Rahmen waehlt, was ganz darin liegt", canvas.group == [] and window.selected == names["Button_L1"])
drag((-10, -10), 252, 175)
inside = {a.path[-1] for a in canvas.group}
check(f"Rahmen waehlt mehrere: {len(inside)}", names["OutputNumber_N1"] in inside and names["Button_L1"] not in inside and len(inside) >= 4)
QTest.keyClick(canvas, Qt.Key.Key_A, control)
direct = window.document.objects[1000]["children"]
check("Strg+A waehlt alle in der Maske", {a.slot for a in canvas.group} == set(range(len(direct))) - {
    i for i, (child, *_) in enumerate(direct) if not any(a.slot == i and a.parent == 1000 for a in canvas.areas)})
lines = [a for a in canvas.areas if a.path[-1] == names["Line_W"]]
window.select(names["Line_W"])
check("Mehrfach verwendetes Objekt: eine Stelle aktiv", len(lines) == 5 and canvas.active in canvas.areas and not canvas.group)
first_children = list(window.document.objects[1000]["children"])
QTest.keyClick(canvas, Qt.Key.Key_Down)
then = window.document.objects[1000]["children"]
check("Nur diese eine Stelle wandert", sum(a != b for a, b in zip(first_children, then)) == 1)
window.undo.trigger()

# --- Anlegen und Loeschen ---
def insert(title):
    next(a for a in window.insert_menu.actions() if a.text() == title).trigger()
    app.processEvents()


def click_at(x, y):
    QTest.mouseClick(canvas.viewport(), left, none, canvas.mapFromScene(QPointF(x, y)))
    app.processEvents()


def fresh_name(start):
    return next((n for n in window.document.names.values() if n.startswith(start) and n not in names), None)


def shown_in_tree(oid):
    return window._find(oid) is not None


window.select(1000)
window.tree.expandItem(window._find(names["Container_B"]))
count = len(window.document.pool)
insert("Text")
check("Wartet auf den Klick", canvas.placing and len(window.document.pool) == count and window.cancel.isEnabled())
window.cancel.trigger()
check("Einfuegen abgebrochen", not canvas.placing and len(window.document.pool) == count)
insert("Text")
click_at(250, 400)
new = window.selected
check("Text in der Maske", window.document.objects[1000]["children"][-1] == (new, 250, 400) and window.document.objects[new].type == 11
      and not canvas.placing and shown_in_tree(new))
check("Zweig bleibt offen", window._find(names["Container_B"]).isExpanded())
enter("Name", "Mein_Text")
check("Umbenannt", window.document.name(new) == "Mein_Text")
count_reports = len(reports)
enter("Name", "Button_L1")
check("Doppelter Name abgelehnt", len(reports) == count_reports + 1 and window.document.name(new) == "Mein_Text")
enter("Name", "Käse")
check("Umlaut im Namen abgelehnt", len(reports) == count_reports + 2)
insert("Textvariable")
variable = window.selected
check("Variable sofort angelegt", window.document.objects[variable].type == 22)
window.select(new)
field = next(f for f in objects.references(window.document, new) if f.key == "variable")
window.change(new, window.details.item(line_of("Variable"), 1).data(gui.ROW), window.document.name(variable))
check("Variable zugewiesen", window.document.objects[new]["variable"] == variable and value("Variable") == window.document.name(variable))
button = area_of("Button_L1")
insert("Zahl")
click_at(button.x + 24, button.y + 34)
number = window.selected
check("Klick in eine Taste legt in die Taste", window.document.objects[names["Button_L1"]]["children"][-1] == (number, 20, 30))
insert("Taste (Button)")
click_at(button.x + 60, button.y + 40)
check("Taste in Taste geht in die Maske", window.document.objects[1000]["children"][-1][0] == window.selected)
picture("angelegt")
window.delete.trigger()
check("Entf loescht", window.document.objects[1000]["children"][-1][0] == new and window.selected == 1000)
keys = window.document.objects[1000]["soft_key_mask"]
old_keys = window.document.objects[keys]["children"]
insert("Softkey")
check("Softkey haengt hinten an", window.document.objects[keys]["children"] == [*old_keys, (window.selected,)])
click(old_keys[2][0])
window.delete.trigger()
check("Softkey geloescht, Rest rueckt nach", window.document.objects[keys]["children"][:3] == [*old_keys[:2], old_keys[3]])
window.undo.trigger()
check("Softkey wieder da", window.document.objects[keys]["children"][:12] == old_keys)
window.select(variable)
count_reports = len(reports)
window.delete.trigger()
check("Verwendete Variable bleibt", len(reports) == count_reports + 1 and "Mein_Text" in reports[-1] and variable in window.document.objects)
window.show_mask(1000)
window.select(1000)
click(names["Container_B"]) if window._find(names["Container_B"]) is None else window.select(names["Container_B"])
window.delete.trigger()
check("Container liegt noch in anderen Masken", names["Container_B"] in window.document.objects
      and "bleibt im Pool" in window.statusBar().currentMessage()
      and all(c[0] != names["Container_B"] for c in window.document.objects[1000]["children"]))
window.undo.trigger()
click(names["Button_L1"])
window.delete.trigger()
check("Taste mit Inhalt geloescht", names["Button_L1"] not in window.document.objects and number not in window.document.objects
      and "mit Inhalt" in window.statusBar().currentMessage())
window.undo.trigger()
window.select(names["Line_W"])
canvas.active = None
window.canvas.areas, saved_areas = [], window.canvas.areas
count_reports = len(reports)
window.delete.trigger()
check("Mehrfach verwendet: erst die Stelle waehlen", len(reports) == count_reports + 1 and names["Line_W"] in window.document.objects)
window.canvas.areas = saved_areas
window.select(1000)
window.select(names["Line_W"])
lines_before = sum(c[0] == names["Line_W"] for c in window.document.objects[1000]["children"])
window.delete.trigger()
check("Nur eine Stelle entfernt", sum(c[0] == names["Line_W"] for c in window.document.objects[1000]["children"]) == lines_before - 1
      and names["Line_W"] in window.document.objects and "bleibt im Pool" in window.statusBar().currentMessage())
window.select(1000)
window.delete.trigger()
check("Maske laesst sich nicht loeschen", 1000 in window.document.objects)
window.select(new)
while window.document.undo_steps:
    window.undo.trigger()
check("Anlegen rueckgaengig, Auswahl springt zur Maske", new not in window.document.objects and window.selected == 1000
      and not window.document.dirty and len(window.document.pool) == count)

# --- Kopieren ---
mouse, asked_copies = [None], []
window._mouse = lambda: mouse[0]
real_ask = window.ask_copy
window.ask_copy = lambda plan: (asked_copies.append(plan), plan)[1]
document = window.document


def last_child(parent=1000):
    return document.objects[parent]["children"][-1]


window.select(1000)
click(names["Button_L1"])
window.copy.trigger()
window.paste.trigger()
twin = window.selected
check("Kopie versetzt daneben", last_child() == (twin, latch[0] + 10, latch[1] + 10) and document.name(twin) == "Button_L2")
check("Inhalt der Taste mitkopiert", len(document.objects[twin]["children"]) == len(document.objects[names["Button_L1"]]["children"])
      and not {c[0] for c in document.objects[twin]["children"]} & {c[0] for c in document.objects[names["Button_L1"]]["children"]})
check("Text zur Taste passend benannt", "OutputString_Button_L2" in document.names.values())
codes = [o["key_code"] for o in document.pool if o.type in (5, 6)]
check("Eigener Tastencode", codes.count(document.objects[twin]["key_code"]) == 1)
check("Keine Rueckfrage ohne Variable und Makro", not asked_copies)
check("Kopie ist gewaehlt", canvas.active and canvas.active.slot == len(document.objects[1000]["children"]) - 1)
window.undo.trigger()
check("Kopieren ist ein Schritt", twin not in document.objects and not document.dirty)
mouse[0] = (area_of("Button_L1").x + 6, area_of("Button_L1").y + 6)
window.paste.trigger()
check("Maus noch auf dem Original: in die Maske", last_child() == (window.selected, int(mouse[0][0]), int(mouse[0][1])))
window.undo.trigger()
window.select(1000)
click(names["OutputNumber_N1"])
window.copy.trigger()
window.paste.trigger()
check("Zahl mit der Maus in die Taste", document.objects[names["Button_L1"]]["children"][-1] == (window.selected, 2, 2))
window.undo.trigger()
mouse[0] = None
window.again.trigger()
check("Nochmal verwendet", last_child()[0] == names["OutputNumber_N1"] and len(document.pool) == count
      and len(document.places(names["OutputNumber_N1"])) == 2)
window.undo.trigger()
window.select(1000)
click(names["OutputNumber_N1"])
QTest.mouseClick(canvas.viewport(), left, control, canvas.mapFromScene(QPointF(*corner(area_of("Button_L1")))))
window.copy.trigger()
other_mask = names["DataMask_M2"]
window.show_mask(other_mask)
window.paste.trigger()
pair = document.objects[other_mask]["children"][-2:]
check("Zwei in eine andere Maske, gleiche Stelle", sorted(c[1:] for c in pair) == sorted([number_1, latch]) and len(canvas.group) == 2)
window.undo.trigger()
window.show_mask(1000)
window.select(1000)
click(old_keys[1][0])
window.copy.trigger()
window.paste.trigger()
check("Softkey kopiert, haengt hinten", document.objects[keys]["children"][-1] == (window.selected,)
      and len(document.objects[keys]["children"]) == len(old_keys) + 1)
window.undo.trigger()
insert("Zahlenvariable")
variable = window.selected
window.select(1000)
click(names["OutputNumber_N1"])
window.change(names["OutputNumber_N1"], window.details.item(line_of("Variable"), 1).data(gui.ROW), document.name(variable))
window.copy.trigger()
window.paste.trigger()
check("Rueckfrage bei Variable, eigene Variable", len(asked_copies) == 1
      and document.objects[window.selected]["variable"] not in (variable, 65535))
window.undo.trigger()
dialog = CopyDialog(window, document, copying.plan(document, window.clip[0]))
dialog.show()
app.processEvents()
if args.bilder:
    dialog.grab().save(str(args.bilder / "kopieren.png"))
box = dialog.table.item(0, 0)
check("Variable steht oben und ist angehakt", box.data(ID) == variable and box.checkState() == Qt.CheckState.Checked)
box.setCheckState(Qt.CheckState.Unchecked)
app.processEvents()
check("Umgeschaltet: Variable bleibt gemeinsam", variable in dialog.plan.shared and variable not in dialog.plan.new)
window.ask_copy = lambda plan: dialog.plan
window.paste.trigger()
check("Kopie mit gemeinsamer Variable", document.objects[window.selected]["variable"] == variable)
window.undo.trigger()
dialog.close()
window.ask_copy = lambda plan: None
size = len(document.pool)
window.paste.trigger()
check("Abbruch in der Rueckfrage", len(document.pool) == size)
window.select(1000)
click(names["Button_L1"])
QTest.mouseClick(canvas.viewport(), left, control, canvas.mapFromScene(QPointF(*corner(area_of("OutputNumber_N1")))))
steps, kids = len(document.undo_steps), document.objects[1000]["children"]
window.group_up.trigger()
box = window.selected
check("Gruppiert und gewaehlt", document.objects[box].type == 3 and len(document.objects[box]["children"]) == 2
      and canvas.active.path[-1] == box and len(document.undo_steps) == steps + 1)
picture("gruppiert")
drag(corner(area_of("Button_L1")), 5, 0)
check("Gruppe wandert zusammen", next(c[1] for c in document.objects[1000]["children"] if c[0] == box) == 5)
window.undo.trigger()
window.split.trigger()
check("Aufgeloest, Inhalt gewaehlt", box not in document.objects and len(canvas.group) == 2
      and sorted(document.objects[1000]["children"]) == sorted(kids) and "Steuergerät" in window.statusBar().currentMessage())
window.undo.trigger()
window.undo.trigger()
count_reports = len(reports)
window.select(1000)
window.select(names["Container_B"])
window.split.trigger()
check("Mehrfach verwendeter Container bleibt", len(reports) == count_reports + 1 and "-mal vor" in reports[-1])
window.select(1000)
click(names["Button_L1"])
window.split.trigger()
check("Taste ist kein Container", len(reports) == count_reports + 2 and document.objects[1000]["children"] == kids)
window.select(1000)
click(names["Button_A1"])
window.change(names["Button_A1"], window.details.item(line_of("Name"), 1).data(gui.ROW), "Button_Q01")
label = document.objects[names["Button_A1"]]["children"][0][0]
window.select(label)
enter("Name", "Text_Q01")
enter("Text", "Q01 12 V")
window.select(1000)
click(names["Button_A1"])
box_id = canvas.active.parent
shown_rows = []


def answer(plan, parent):
    dialog = SeriesDialog(window, document, plan, (160, 80), (160, 160))
    dialog.count.setValue(11)
    dialog.show()
    app.processEvents()
    if args.bilder:
        dialog.grab().save(str(args.bilder / "reihe.png"))
    shown_rows.append((dialog.dy.value(), dialog.texts.isChecked(), dialog.preview.text()))
    dialog.close()
    return dialog


real_series, window.ask_series = window.ask_series, answer
steps = len(document.undo_steps)
window.row.trigger()
row = document.objects[box_id]["children"][-11:]
check("Reihe: Namen und Lage", [document.name(c[0]) for c in row] == [f"Button_Q{n:02d}" for n in range(2, 13)]
      and [c[2] for c in row] == [80 * n for n in range(1, 12)])
made_texts = [document.objects[document.objects[c[0]]["children"][0][0]]["text"].split(b"\0")[0] for c in row]
check(f"Reihe: Texte zaehlen mit, 12 V bleibt: {made_texts[:2]}", made_texts == [f"Q{n:02d} 12 V".encode() for n in range(2, 13)])
check("Reihe: Vorschau und Warnung", shown_rows[0][:2] == (80, True) and "Button_Q12" in shown_rows[0][2]
      and "Achtung: Kopie 2" in shown_rows[0][2])
check("Reihe: ein Schritt", len(document.undo_steps) == steps + 1)
window.undo.trigger()
window.ask_series = lambda *_: None
window.row.trigger()
check("Reihe abgebrochen", len(document.undo_steps) == steps)
window.select(variable)
window.copy.trigger()
check("Variable allein: nochmal verwenden gesperrt", window.paste.isEnabled() and not window.again.isEnabled())
window.paste.trigger()
check("Variable allein kopiert", document.objects[window.selected].type == 21 and window.selected != variable)
while document.undo_steps:
    window.undo.trigger()

# --- Masken ---
def listed():
    return [window.masks.itemData(i) for i in range(window.masks.count())]


insert("Datenmaske")
fresh_mask = window.selected
check("Neue Datenmaske gezeigt", window.mask == fresh_mask and fresh_mask in listed() and document.objects[fresh_mask].type == 1
      and window.masks.currentData() == fresh_mask)
insert("Soft Key Mask")
fresh_keys = window.selected
insert("Softkey")
check("Softkey in die gewaehlte Soft Key Mask", document.objects[fresh_keys]["children"] == [(window.selected,)])
window.select(fresh_mask)
window.change(fresh_mask, window.details.item(line_of("Soft Key Mask"), 1).data(gui.ROW), document.name(fresh_keys))
check("Soft Key Mask zugeordnet", document.objects[fresh_mask]["soft_key_mask"] == fresh_keys)
enter("Name", "Neue_Maske")
check("Maske umbenannt, auch in der Liste", document.name(fresh_mask) == "Neue_Maske" and any(window.masks.itemText(i).startswith("Neue_Maske") for i in range(window.masks.count())))
window.select(1000)
window.ask_copy = lambda plan: plan
window.copy.trigger()
window.paste.trigger()
twin = window.selected
check("Maske kopiert und gezeigt", window.mask == twin != 1000 and len(document.objects[twin]["children"]) == len(document.objects[1000]["children"])
      and document.objects[twin]["soft_key_mask"] == document.objects[1000]["soft_key_mask"])
picture("maske_kopiert")
window.remove()
check("Maske geloescht, Startmaske gezeigt", twin not in document.objects and window.mask == 1000 and twin not in listed())
count_reports = len(reports)
window.select(1000)
window.remove()
check("Startmaske bleibt", 1000 in document.objects and len(reports) == count_reports + 1)
while document.undo_steps:
    window.undo.trigger()
check("Masken rueckgaengig", fresh_mask not in listed() and not document.dirty)

# --- Derselbe leere Object Pointer mehrfach in einer Soft Key Mask ---
soft = document.objects[1000]["soft_key_mask"]
kept = [child for (child,) in document.objects[soft]["children"]]
empty = document.insert("CPointer", None)
for _ in range(3):
    document.reuse([(empty, 0, 0)], soft)
document.reuse([(kept[0], 0, 0)], soft)
document.reuse([(empty, 0, 0)], soft)
window.changed()
window.show_mask(1000)
window.select(1000)


def soft_keys():
    return [child for (child,) in document.objects[soft]["children"]]


def click_key(slot, view=window.canvas):
    area = next(a for a in view.areas if a.key == (soft, slot))
    view.centerOn(area.x, area.y)
    QTest.mouseClick(view.viewport(), left, pos=view.mapFromScene(QPointF(area.x + 40, area.y + 40)))


many, base = soft_keys(), len(kept)
check("Zeiger viermal in der Soft Key Mask", many == [*kept, empty, empty, empty, kept[0], empty])
count_reports = len(reports)
for slot in (base, base + 4, base + 1):  # immer dasselbe Objekt, der Rahmen muss mitgehen
    click_key(slot)
    area = window.canvas.active
    check(f"Platz {slot} gewaehlt und umrahmt", window.selected == empty and area.key == (soft, slot)
          and any(f.pen().widthF() == 2 and (f.rect().x(), f.rect().y()) == (area.x, area.y) for f in window.canvas.frames))
click_key(base + 4)
window.remove()
check("Der angeklickte letzte Platz ist weg", soft_keys() == many[:-1] and empty in document.objects and len(reports) == count_reports)
window.undo.trigger()
check("Rueckgaengig", soft_keys() == many)
window.select(1000)
configure(real=12, navigation=2, virtual=64)
window.tabs.setCurrentIndex(1)
app.processEvents()
preview.turn(1)
click_key(base + 4, preview.canvas)
check("Klick in der Vorschau gilt auch in der Maske", window.canvas.active.key == (soft, base + 4))
window.tabs.setCurrentIndex(0)
window.remove()
check("In der Vorschau gewaehlter Platz ist weg", soft_keys() == many[:-1])
for left_over in (2, 1, 0):  # der letzte nimmt den Zeiger mit, weil ihn dann niemand mehr verwendet
    click_key(soft_keys().index(empty))
    window.remove()
    check(f"noch {left_over} leere", soft_keys().count(empty) == left_over and (empty in document.objects) == bool(left_over))
check("Die Tasten sind geblieben", soft_keys() == [*kept, kept[0]] and len(reports) == count_reports)
while document.undo_steps:
    window.undo.trigger()

# Freier Platz im Tastenbereich: Farbe, Klick und Einfuegen
window.show_mask(1000)
window.select(1000)
window.select(kept[-1])
window.remove()
document.change(soft, next(row.field for row in document.rows(soft) if row.field and row.field.key == "background"), "12")
window.changed()
picture("softkeys_farbe")
free = (520, 440)  # neben F6
pixel = window.canvas.pixmap.toImage().pixelColor(*free)
check("Farbe auch ohne Taste", (pixel.red(), pixel.green(), pixel.blue()) == document.renderer().colors[12])


def click_spot(x, y):
    window.canvas.centerOn(x, y)
    QTest.mouseClick(window.canvas.viewport(), left, pos=window.canvas.mapFromScene(QPointF(x, y)))


click_spot(*free)
check("Klick auf den freien Platz waehlt die Soft Key Mask", window.selected == soft and window.mask == 1000)
many = soft_keys()
window.select(1000)
window.start_insert("CPointer")
click_spot(*free)
pointer = window.selected
check("Object Pointer per Klick in die Soft Key Mask", document.objects[pointer].type == 27 and soft_keys() == [*many, pointer])
window.select(soft)
window.start_insert("CPointer")
check("Object Pointer in die gewaehlte Soft Key Mask", soft_keys()[:-1] == [*many, pointer] and window.adding is None)
window.select(1000)

# Leerer Object Pointer in der Maske, zweimal derselbe
window.start_insert("CPointer")
click_spot(300, 260)
dot = window.selected
document.reuse([(dot, 0, 0)], 1000, 400, 260)
window.changed()
picture("leerer_zeiger")
dots = [a for a in window.canvas.areas if a.path[-1] == dot]
check("Leerer Object Pointer ist zu sehen", [(a.x, a.y) for a in dots] == [(300, 260), (400, 260)])
check("In der Vorschau nicht", not any(a.path[-1] == dot for a in preview.canvas.areas))
window.select(1000)
click_spot(305, 265)
check("Die angeklickte Stelle zaehlt, nicht die letzte", window.selected == dot and window.canvas.active == dots[0])
QTest.keyClick(window.canvas, Qt.Key.Key_Right)
check("Mit den Pfeiltasten verschoben", [(x, y) for oid, x, y in document.objects[1000]["children"] if oid == dot] == [(301, 260), (400, 260)])
window.remove()
check("Nur die angeklickte Stelle ist weg", [(x, y) for oid, x, y in document.objects[1000]["children"] if oid == dot] == [(400, 260)])
while document.undo_steps:
    window.undo.trigger()
window.select(1000)

# --- Bilder ---
from PIL import Image as PilImage, ImageDraw as PilDraw  # noqa: E402

sign = PilImage.new("RGBA", (700, 500))
PilDraw.Draw(sign).ellipse((20, 20, 680, 480), fill=(220, 30, 30, 255), outline=(20, 20, 20, 255), width=30)
dialog = gui.PictureDialog(window, sign, "Schild", 480)
dialog.wide.setValue(120)
check("Bilddialog", dialog.picture.pixels == (120, 86) and dialog.picture.transparent and "120 x 86" in dialog.info.text())
dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
dialog.show()
app.processEvents()
if args.bilder:
    dialog.grab().save(str(args.bilder / "bilddialog.png"))
dialog.colors.setCurrentIndex(2)
check("2 Farben ohne Durchsichtigkeit", not dialog.picture.transparent and not dialog.holes.isEnabled())
dialog.colors.setCurrentIndex(0)
dialog.hide()
window.show_mask(1000)
window.ask_picture = lambda title, width=None, bits=8: dialog.picture
insert("Bild ...")
check("Bild wartet auf den Klick", canvas.placing and window.adding == "CImage")
click_at(250, 330)
image = window.selected
check("Bild in der Maske", document.objects[1000]["children"][-1] == (image, 250, 330) and document.objects[image].type == 20
      and document.name(image) == "Schild")
picture("bild")
dialog.wide.setValue(50)
window.other_picture.trigger()
check("Bild ersetzt", document.objects[image]["width"] == 50 and window.selected == image)
count_reports = len(reports)
window.select(1000)
window.other_picture.trigger()
check("Maske ist kein Bild", len(reports) == count_reports + 1)
while document.undo_steps:
    window.undo.trigger()
check("Bilder rueckgaengig", image not in document.objects and not document.dirty)

# --- Zoom ---
pool = document.pool
window.unzoom.trigger()
check("Zoom auf 100 %, Pool gleich", document.dirty and document.pool == pool and "4 Objekte auf 100 %" in window.statusBar().currentMessage())
window.unzoom.trigger()
check("Zweites Mal nichts zu tun", "schon auf 100 %" in window.statusBar().currentMessage() and len(document.undo_steps) == 1)
window.undo.trigger()

# --- Makros ---
def pick(name, value, nth=0):
    """Waehlt in der n-ten Zeile mit diesem Namen einen Wert ueber die Auswahlliste."""
    rows = [i for i in range(window.details.rowCount()) if window.details.item(i, 0).text().strip() == name]
    window._edit(rows[nth], 1)
    app.processEvents()
    box = window.delegate.editor
    check(f"Auswahl bei {name}", box is not None and box.findText(value) >= 0)
    box.setCurrentText(value)
    box.activated.emit(box.currentIndex())
    for _ in range(3):
        app.processEvents()


window.select(1000)
click(names["Button_L1"])
pick("Taste gedrückt", macros.NEW_MACRO)
made = window.selected
check("Neues Makro angelegt und gewaehlt", document.objects[made].type == 28 and (24, made) in document.objects[names["Button_L1"]]["macros"])
pick("Neuer Befehl", "Maske wechseln")
pick("Neue Maske", "DataMask_M2")
check("Maske wechseln", document.objects[made]["data"][:5] == bytes([173, 0, 0]) + names["DataMask_M2"].to_bytes(2, "little"))
pick("Neuer Befehl", "Hintergrundfarbe ändern")
pick("Objekt", "DataMask_M2")
window.pick_color = lambda row: 12
window._edit(line_of("    Farbe"), 1)
check("Farbe ueber die Farbtafel", document.objects[made]["data"][8:12] == bytes([167]) + names["DataMask_M2"].to_bytes(2, "little") + bytes([12]))
picture("makro")
widest = max(window.details.fontMetrics().horizontalAdvance(window.details.item(i, 0).text()) for i in range(window.details.rowCount()))
check("Namen links ganz zu lesen", window.details.columnWidth(0) >= widest + 12)
pick("Neuer Befehl", "Attribut ändern")
pick("Objekt", "Button_L1", 1)
pick("Attribut", "Höhe")
check("Attribut mit Namen, beginnt mit dem jetzigen Wert", document.objects[made]["data"][16:24]
      == bytes([175, *names["Button_L1"].to_bytes(2, "little"), 2]) + document.objects[names["Button_L1"]]["height"].to_bytes(4, "little"))
enter("    Neuer Wert", "33")
check("Attributwert", document.objects[made]["data"][20:24] == bytes([33, 0, 0, 0]))
picture("attribut")
pick("Befehl 3", macros.REMOVE)
pick("Befehl 2", macros.UP)
check("Reihenfolge geaendert", document.objects[made]["data"][0] == 167 and document.objects[made]["data"][8] == 173)
pick("Befehl 1", macros.REMOVE)
check("Befehl entfernt", len(document.objects[made]["data"]) == 8)
count_reports = len(reports)
window.remove()
check("Verwendetes Makro bleibt", made in document.objects and len(reports) == count_reports + 1)
window.select(names["Button_L1"])
picture("ereignisse")
pick("Taste gedrückt", macros.NO_MACRO)
check("Makro abgehaengt", not document.objects[names["Button_L1"]]["macros"])
window.select(made)
window.remove()
check("Jetzt loeschbar", made not in document.objects)
while document.undo_steps:
    window.undo.trigger()

# --- Punkte und Winkel ---
line = next(i for i, o in document.objects.items() if o.type == 13)
window.select(line)
enter("Breite", "50")
pick("Richtung", "links oben nach rechts unten")
check("Linie", (document.objects[line]["width"], document.objects[line]["direction"]) == (50, 0))
insert("Polygon")
click_at(300, 200)
made = window.selected
check("Polygon eingefuegt", document.objects[made].type == 16)
enter("Punkte", "(0,0)(60,0)(60,30)(0,30)")
check("Punkte geaendert", document.objects[made]["points"] == [(0, 0), (60, 0), (60, 30), (0, 30)])
insert("Meter")
click_at(300, 200)
check("Meter eingefuegt", document.objects[window.selected].type == 17)
insert("Arched Bargraph")
click_at(300, 200)
check("Arched Bargraph eingefuegt", document.objects[window.selected].type == 19)
picture("neue_anzeigen")
titles = {a.text() for a in window.insert_menu.actions() if a.isVisible()}
check("Menue nach VT-Version", document.vt == 4 and "Fenster (Window Mask)" in titles and "Animation" not in titles)
insert("Fenster (Window Mask)")
check("Fenster gewaehlt und gezeigt", document.objects[window.mask].type == 34 and window.selected == window.mask)
document.undo()
window.changed()
made = document.insert("CEllipse")
window.changed()
window.select(made)
enter("Startwinkel in Grad", "90")
count_reports = len(reports)
enter("Endwinkel in Grad", "91")
check("Ungerader Winkel wird abgelehnt", len(reports) == count_reports + 1 and value("Startwinkel in Grad") == "90" and document.objects[made]["start"] == 45)
while document.undo_steps:
    window.undo.trigger()

# --- In ein anderes Projekt kopieren ---
other = temp / "Anderes" / "DefaultPool"
shutil.copytree(args.folder / "Workspace_Empty" / "DefaultPool", other, ignore=shutil.ignore_patterns("Output"))
first, asked = window.document, []


def transfer_answer(plan):
    dialog = gui.TransferDialog(window, window.document, window.origin, plan)
    dialog.show()
    app.processEvents()
    if args.bilder:
        dialog.grab().save(str(args.bilder / f"fremd{len(asked)}.png"))
    asked.append(dialog)
    dialog.close()
    return dialog.plan


real_transfer, window.ask_transfer = window.ask_transfer, transfer_answer
mouse[0] = None
window.select(names["DataMask_M2"])
window.copy.trigger()
window.open(other / "DefaultPool.jvp")
document = window.document
check("Gemerktes bleibt beim Oeffnen", window.paste.isEnabled() and not window.again.isEnabled())
had = set(document.objects)
window.paste.trigger()
twin = window.selected
check("Maske aus anderem Projekt gezeigt", window.mask == twin and twin not in had and document.name(twin) == "DataMask_M2"
      and len(document.objects[twin]["children"]) == len(first.objects[names["DataMask_M2"]]["children"]))
check("Rueckfrage nennt fehlende Ziele rot", asked and asked[-1].plan.missing and "fehlt noch" in asked[-1].text.text()
      and asked[-1].table.item(0, 1).foreground().color().red() == 190)
check("Statuszeile nennt fehlende Ziele", "fehl" in window.statusBar().currentMessage())
picture("fremd_maske")
box = next(asked[-1].table.item(i, 0) for i in range(asked[-1].table.rowCount()) if asked[-1].table.item(i, 0).data(ID) in asked[-1].plan.missing)
wanted = box.data(ID)
box.setCheckState(Qt.CheckState.Checked)
app.processEvents()
check("Fehlende Maske angehakt, kommt mit", wanted in asked[-1].plan.new and wanted not in asked[-1].plan.missing)
window.undo.trigger()
check("Uebernahme ist ein Schritt", set(document.objects) == had and not document.dirty)
window.open(copy / "DefaultPool.jvp")
window.show_mask(1000)
window.select(1000)
click(names["Button_L1"])
window.copy.trigger()
window.open(other / "DefaultPool.jvp")
document = window.document
window.show_mask(1000)
window.paste.trigger()
check("Taste aus anderem Projekt an derselben Stelle", document.objects[1000]["children"][-1] == (window.selected, *latch)
      and document.name(window.selected) == "Button_L1")
window.save()
check("Uebernommenes gespeichert", gui.Document(other / "DefaultPool.jvp").pool == document.pool and not document.dirty)
window.ask_transfer = lambda plan: None
size = len(document.pool)
window.select(1000)
window.open(copy / "DefaultPool.jvp")
window.select(1000)
window.copy.trigger()
window.open(other / "DefaultPool.jvp")
document = window.document
window.paste.trigger()
check("Uebernahme abgebrochen", len(document.pool) == size)
window.ask_transfer = real_transfer
window.open(copy / "DefaultPool.jvp")
document = window.document

# 13 Tasten auf 12 realen: 10 + 3
pool = [replace(o, values=dict(o.values)) for o in window.document.pool]
keys = next(o for o in pool if o.id == names["SoftKeyMask_S1"])
null = replace(next(o for o in pool if o.type == 27), id=60000, values={"target": 65535})
f1 = keys["children"][0]
# letzte: Tasten auf der letzten Seite, None = leerer Platz
F11, F12, F1 = (names[f"SoftKey_F{i}"] for i in (11, 12, 1))
for name, extra, pages, last in (("13", [f1], 2, [F11, F12, F1]), ("12 und eine leere am Ende", [(60000,)], 2, [F11, F12, None]),
                                 ("14, die 13. ist leer", [(60000,), f1], 2, [F11, F12, None, F1])):
    more = [replace(o, values={**o.values, "children": [*o["children"], *extra]}) if o is keys else o for o in pool]
    (temp / "mehr.iop").write_bytes(serialize([*more, null]))
    window.open(temp / "mehr.iop")
    window.show_mask(1000)
    if name == "13":
        window.tabs.setCurrentIndex(1)
        picture("vorschau13")
        check("13 Tasten: 10 auf Seite 1, Weiter links unten", set(shown()) == f(1, 10) | {NEXT} and shown()[NEXT] == (480, 400))
    preview.turn(1)
    check(f"{name}: Seiten", preview.pages == pages)
    want = {oid: (560, 80 * i) for i, oid in enumerate(last) if oid}
    check(f"{name}: letzte Seite", {oid: at for oid, at in shown().items() if oid in names.values()} == want)

# Soft Key Mask nur aus leeren Zeigern: alle Plaetze und ihre Farbe sind trotzdem zu sehen.
# 60001 zeigt auf einen Zeiger ohne Ziel
twice = replace(null, id=60001, values={"target": 60000})
more = [replace(o, values={**o.values, "children": [(60000,)] * 11 + [(60001,)], "background": 12}) if o is keys else o for o in pool]
(temp / "leere.iop").write_bytes(serialize([*more, null, twice]))
window.open(temp / "leere.iop")
window.show_mask(1000)
picture("leere_softkeys")
check("leere Plaetze im Editor", sum(area.path == (60000,) for area in window.canvas.areas) == 11)
check("Zeiger auf leeren Zeiger", sum(area.path == (60001,) for area in window.canvas.areas) == 1)
renderer = window.document.renderer()
check("leere Plaetze zaehlen", len(renderer.keys(1000)) == 12)
for shown_keys in (renderer.keys(1000), []):  # auch Plaetze ohne Taste
    image = renderer.screen(1000, shown_keys, "zwei Spalten rechts", 6, slots=12)
    check("Farbe der Soft Key Mask", all(image.getpixel((x + 40, y * 80 + 40))[:3] == renderer.colors[12] for x in (480, 560) for y in range(6)))
click(60000)
check("leerer Platz gewaehlt", window.selected == 60000)
QTest.keyClick(window.canvas, Qt.Key.Key_Right)
bare = [replace(o, values={**o.values, "soft_key_mask": 65535}) if o.id == 1000 else o for o in pool]
(temp / "ohne.iop").write_bytes(serialize(bare))
window.open(temp / "ohne.iop")
window.show_mask(1000)
check("ohne Soft Key Mask keine Plaetze", window.canvas.pixmap.width() == 480)

(temp / "lab.iop").write_bytes(serialize(lab()))
check("alle 49 Objekttypen", window.open(temp / "lab.iop"))
for oid in window.document.objects:
    window.select(oid)
(temp / "kaputt.iop").write_bytes(b"\1\2\3")
(temp / "kaputt.jvp").write_text("<kein xml")
(temp / "leer.iop").write_bytes(b"")
old = window.document
for name in ("kaputt.iop", "kaputt.jvp", "fehlt.jvp", "falsch.txt"):
    count = len(reports)
    check(f"{name}: Meldung statt Absturz", not window.open(temp / name) and len(reports) == count + 1 and window.document is old)
check("leerer Pool", window.open(temp / "leer.iop"))
after = {file: file.stat().st_mtime_ns for path in projects for file in path.parent.rglob("*") if file.is_file()}
check("Projekte unveraendert", before == after)
print(f"{len(failed)} Fehler" if failed else "alles in Ordnung")
sys.exit(1 if failed else 0)
