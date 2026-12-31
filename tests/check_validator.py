"""Feste Faelle fuer den Validator: Zu jedem Pool stehen die erwarteten Meldungen dabei.

Kreise zwischen Objekten sind ein Fehler ohne Nummer, mehr als 30 Ebenen eine Warnung.
"""
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from poolmaker.iop import PoolError, VTObject, serialize  # noqa: E402
from poolmaker.terminal import Terminal, TerminalError, load_terminal  # noqa: E402
from poolmaker.update import validate_update  # noqa: E402
from poolmaker.validate import LEVELS, NULL, validate  # noqa: E402
from tests.lab import lab, oid  # noqa: E402

failed = 0


def check(name, want, changes=(), extra=(), vt=6, terminal=None):
    """want: Menge aus (Stufe, Objekt, Nummer)"""
    global failed
    vt = terminal.vt if terminal else vt
    pool = lab(vt)
    for kind, key, value in changes:
        next(o for o in pool if o.type == kind).values[key] = value
    found = {(LEVELS[f.level][0], f.object_id, f.code) for f in validate(serialize(pool + list(extra)), vt, terminal=terminal)}
    failed += found != want
    print(f"{'ok    ' if found == want else 'FEHLER'} {name}" + ("" if found == want else f": {found} statt {want}"))


def macro(number, *commands):
    return VTObject(number, 28, dict(data=b"".join(commands)))


def command(kind, *values, form="B"):
    return struct.pack("<B" + form, kind, *values).ljust(8, b"\xff")


def container(number, *kids):
    return VTObject(number, 3, dict(width=1, height=1, hidden=0, children=[(k, 0, 0) for k in kids], macros=[]))


def pointer(number, target):
    return VTObject(number, 27, dict(target=target))


def chain(count):
    return [container(3000 + i, *([3001 + i] if i < count - 1 else [])) for i in range(count)]


for version in range(2, 7):
    check(f"Laborpool VT{version}", set(), vt=version)

OLD = [o for o in lab(2) if o.type in (29, 30)]
for version in range(3, 7):
    check(f"AUX-O in VT{version}", {("F", oid(29), 14), ("F", oid(30), 14)}, extra=OLD, vt=version)
check("AUX-N in VT2", {("F", oid(31), 14)}, extra=[o for o in lab(3) if o.type == 31], vt=2)
check("Aux-Zeiger auf AUX-O", {("F", oid(33), 50), ("F", oid(29), 14)}, [(33, "target", oid(29))], OLD[:1])

SHOW = command(160, oid(3), 1, form="HB")
HARMLESS = command(163, 1)
LONG = {("W", oid(11), None)}  # Schrift 6x8 im Feld 10x10
check("Text passt genau", set(), [(11, "text", b"A"), (11, "width", 6), (11, "height", 8)])
check("Text zu breit", LONG, [(11, "text", b"AB")])
check("Text zu breit im Eingabefeld", {("W", oid(8), None)}, [(8, "text", b"AB")])
check("Leerzeichen am Ende zaehlen nicht", set(), [(11, "text", b"A   ")])
check("Umbruch: zu viele Zeilen", LONG, [(11, "text", b"AB"), (11, "options", 2)])
check("Umbruch: genug Hoehe", set(), [(11, "text", b"AB"), (11, "options", 2), (11, "height", 16)])
check("Zeilenumbruch im Text", LONG, [(11, "text", b"A\r\nB")])
check("Text ab der Null unsichtbar", set(), [(11, "text", b"A\0BCD")])
check("Text aus Variable", set(), [(11, "text", b"ABC"), (11, "variable", oid(22))])
check("Breite Zeichen in UTF-16", set(), [(11, "text", b"\xff\xfeA\0")])
check("proportionale Schrift", set(), [(11, "text", b"ABC"), (23, "style", 128), (23, "size", 8)])
check("Makro ruft Makro", set(), extra=[macro(50, command(190, 28))])
check("Makro ruft fehlendes Makro", {("F", 50, 7)}, extra=[macro(50, command(190, 99))])
check("Makro ruft sich selbst", {("F", 50, 25)}, extra=[macro(50, command(190, 50))])
check("Zwei Makros im Kreis", {("F", 50, 25)}, extra=[macro(50, command(190, 51)), macro(51, command(190, 50))])
check("Schleife ueber das Ereignis On Show", {("F", 50, 25)}, [(3, "macros", [(3, 50)])], [macro(50, SHOW)])
check("On Hide ist keine Schleife", set(), [(3, "macros", [(4, 50)])], [macro(50, SHOW)])
check("Zwei Makros am selben Ereignis", set(), [(3, "macros", [(3, 50), (3, 51)])], [macro(50, HARMLESS), macro(51, HARMLESS)])
check("Befehl zu kurz", {("F", 50, 27)}, extra=[macro(50, SHOW[:7])])
check("Befehl mit Rest", {("F", 50, 27)}, extra=[macro(50, SHOW + command(160, form="")[:3])])
check("Befehl 185 verboten", {("F", 50, 10)}, extra=[macro(50, command(185, oid(3), 1, form="HB"))])
check("Befehl 181 erst ab VT4", {("F", 50, 10)}, extra=[macro(50, command(181, oid(3), NULL, 0, NULL, form="HHBH"))], vt=3)
check("Ziel des Befehls fehlt", {("F", 50, 3)}, extra=[macro(50, command(160, 999, 1, form="HB"))])
def attribute(kind, number, value):
    return macro(50, command(175, oid(kind), number, value, form="HBI"))


check("Attribut Breite der Taste", set(), extra=[attribute(6, 1, 120)])
check("Attribut 7 gibt es an der Taste nicht", {("F", 50, None)}, extra=[attribute(6, 7, 1)])
check("Attribut 0 ist nie aenderbar", {("F", 50, None)}, extra=[attribute(6, 0, 1)])
check("Wert eines Meters ist nur lesbar", {("F", 50, None)}, extra=[attribute(17, 12, 1)])
check("Wert einer Animation ist aenderbar", set(), extra=[attribute(44, 4, 0)])
check("Optionen der Taste erst ab VT4", {("F", 50, None)}, extra=[attribute(6, 6, 1)], vt=3)
check("Attributwert zu gross", {("F", 50, None)}, extra=[attribute(6, 3, 256)])
check("Faktor als float", set(), extra=[attribute(12, 8, 0x3F000000)])
check("Negativer Offset", set(), extra=[attribute(12, 7, 0xFFFFFFF9)])
check("Schrift als Attributwert", set(), extra=[attribute(11, 4, oid(23))])
check("Falscher Typ als Attributwert", {("F", 50, None)}, extra=[attribute(11, 4, oid(24))])
check("Attributwert fehlt im Pool", {("F", 50, 3)}, extra=[attribute(11, 4, 999)])
check("Schrift darf nicht leer sein", {("F", 50, 3)}, extra=[attribute(11, 4, NULL)])
check("Object Pointer auf fehlendes Objekt", {("F", 50, 3)}, extra=[macro(50, command(168, oid(27), 0, 999, form="HBI"))])
check("Object Pointer leeren", set(), extra=[macro(50, command(168, oid(27), 0, NULL, form="HBI"))])
check("Erweiterte Referenz auf Makro 300", set(), [(3, "macros", [(255, 44), (4, 1)])], [macro(300, HARMLESS)])
check("Erweiterte Referenz ins Leere", {("F", oid(3), 7)}, [(3, "macros", [(255, 99), (3, 0)])])
check("Ereignis 24 am Container", {("F", oid(3), 6)}, [(3, "macros", [(24, 28)])])
check("Zeigerereignis an der Window Mask", set(), [(34, "macros", [(27, 28), (28, 28)])])
check("Zeigerereignis an anderem Fenstertyp", {("W", oid(34), None)}, [(34, "macros", [(27, 28)]), (34, "window_type", 3), (34, "refs", [(oid(11),)]), (34, "children", []), (34, "title", oid(11)), (34, "icon", oid(11))])
check("Auswahl aufheben", set(), extra=[macro(50, command(162, NULL, form="H"))])
check("Auswahl aufheben mit Option 0", {("F", 50, None)}, extra=[macro(50, command(162, NULL, 0, form="HB"))])
check("Ereignis 29", {("F", oid(3), 5)}, [(3, "macros", [(29, 28)])])

check("Key > Button", {("F", oid(5), 4)}, [(5, "children", [(oid(6), 0, 0)])])
check("Key > Container > Button", {("F", oid(5), 4)}, [(5, "children", [(3000, 0, 0)])], [container(3000, oid(6))])
check("Key > Zeiger -> Button", {("F", oid(5), 4)}, [(5, "children", [(3000, 0, 0)])], [pointer(3000, oid(6))])
check("Data Mask > Container > Button", set(), [(1, "children", [(3000, 0, 0)])], [container(3000, oid(6))])
check("Alarm Mask > Container", set(), [(2, "children", [(3000, 0, 0)])], [container(3000)])
check("Container enthaelt sich selbst", {("F", 3000, None)}, extra=[container(3000, 3000)])
check("Container im Kreis", {("F", 3000, None)}, extra=[container(3000, 3001), container(3001, 3000)])
check("Zeiger im Kreis", {("F", 3000, None)}, extra=[pointer(3000, 3001), pointer(3001, 3000)])
check("30 Ebenen", set(), extra=chain(31))
check("31 Ebenen", {("W", None, 11)}, extra=chain(32))
check("5000 Ebenen", {("W", None, 11)}, extra=chain(5000))

MONO, SMALL = Terminal(4, height=32, graphic_type=0), Terminal(3, height=32, font_sizes=5, font_styles=0, softkeys=6)
COLOR = Terminal(4, height=32)
for version in range(2, 7):
    check(f"Laborpool am groessten Terminal VT{version}", set(), terminal=Terminal(version))
FLAT = [(20, "format", 0), (36, "format", 0), (39, "colors", bytes(256))]
check("Schwarzweiss: alles passt", set(), FLAT, terminal=MONO)
check("Schwarzweiss: Bilder und Farbe", {("F", oid(20), 9), ("F", oid(36), 9), ("F", oid(1), 9)}, [(1, "background", 2)], terminal=MONO)
check("Farbtabelle zu klein", {("F", oid(39), 9)}, [(39, "colors", bytes(16))], terminal=Terminal(6))
check("Farbtabelle groesser als noetig", set(), FLAT + [(39, "colors", bytes(255) + b"\xff")], terminal=MONO)
check("Transparenzfarbe ungenutzt", {("W", oid(20), None)}, FLAT + [(20, "transparency", 9), (36, "transparency", 9)], terminal=MONO)
check("Transparenzfarbe benutzt", {("F", oid(20), 9)}, FLAT + [(20, "transparency", 9), (20, "options", 1)], terminal=MONO)
check("Schriftgroesse fehlt", {("F", oid(23), 9)}, [(23, "size", 2)], terminal=SMALL)
for size, bit in ((1, 0), (7, 6), (8, 8), (14, 14)):
    check(f"Groesse {size} ist Bit {bit}", set(), [(23, "size", size)], terminal=Terminal(6, font_sizes=1 << bit))
    check(f"Groesse {size} ohne Bit {bit}", {("F", oid(23), 9)}, [(23, "size", size)], terminal=Terminal(6, font_sizes=0x7FFF ^ 1 << bit))
check("6x8 geht immer", set(), terminal=Terminal(3, font_sizes=0))
check("Fett fehlt", {("F", oid(23), 9)}, [(23, "style", 1)], terminal=SMALL)
check("Proportional bis zur groessten Hoehe", set(), [(23, "style", 128), (23, "size", 64)], terminal=Terminal(6, font_sizes=1 << 9))
check("Proportional zu hoch", {("F", oid(23), 1)}, [(23, "style", 128), (23, "size", 65)], terminal=Terminal(6, font_sizes=1 << 9))
check("Zeichensatz reserviert", {("F", oid(23), 31)}, [(23, "type", 3)])
check("Zeichensatz herstellerspezifisch", {("W", oid(23), None)}, [(23, "type", 255)], vt=3)
check("Label mit reserviertem Zeichensatz", {("F", oid(40), 31)}, [(40, "labels", [(oid(11), oid(22), 3, NULL)])])
check("Label mit WideString", set(), [(40, "labels", [(oid(11), oid(22), 3, NULL)]), (22, "text", b"\xff\xfeA\0")])
KEYS, EMPTY = [(oid(5),)], [pointer(3000, NULL)]
check("6 von 6 Tasten", set(), [(4, "children", KEYS * 6)], terminal=SMALL)
ODD = ("W", oid(4), None)  # ungerade Tastenzahl
check("7 von 6 Tasten", {("F", oid(4), 33), ODD}, [(4, "children", KEYS * 7)], terminal=SMALL)
check("Leere Taste am Ende", {("W", oid(4), None)}, [(4, "children", KEYS * 6 + [(3000,)])], EMPTY, terminal=SMALL)
check("Leere Taste in der Mitte", {("F", oid(4), 33), ODD}, [(4, "children", KEYS * 5 + [(3000,)] + KEYS)], EMPTY, terminal=SMALL)
for count, want in ((1, set()), (2, set()), (3, {ODD}), (4, set()), (5, {ODD})):
    check(f"{count} Tasten ohne Terminal", want, [(4, "children", KEYS * count)])
check("Leere Taste gleicht eine ungerade Zahl aus", set(), [(4, "children", KEYS * 5 + [(3000,)])], EMPTY)

for real, want in ((6, {("H", oid(4), None)}), (8, set()), (None, set())):
    check(f"8 Tasten, {real} reale", want, [(4, "children", KEYS * 8)], terminal=Terminal(4, physical=real))
TIGHT = Terminal(3, height=32, softkeys=6, physical=6)  # Blaettern ist nicht moeglich
check("6 reale, 6 virtuelle: 6 Tasten", set(), [(4, "children", KEYS * 6)], terminal=TIGHT)
check("6 reale, 6 virtuelle: 7 Tasten, kein Hinweis auf Blaettern", {("F", oid(4), 33), ODD}, [(4, "children", KEYS * 7)], terminal=TIGHT)
check("Leere Tasten am Ende muss man nicht blaettern", set(), [(4, "children", KEYS * 6 + [(3000,)] * 2)], EMPTY,
      terminal=Terminal(4, physical=6))


def box(width, height):
    return [VTObject(3000, 3, dict(width=width, height=height, hidden=0, children=[], macros=[])), pointer(3001, 3000)]


for kind in (0, 5, 31, 32):
    check(f"Tastenfeld genau gefuellt ({kind})", set(), [(kind, "children", [(3000, 10, 2)])], box(50, 30), terminal=COLOR)
    for x, y in ((11, 2), (10, 3), (-1, 0)):
        check(f"Tastenfeld ueberragt ({kind}, {x},{y})", {("W", oid(kind), None)}, [(kind, "children", [(3001, x, y)])], box(50, 30),
              terminal=COLOR)
check("Labelgrafik passt", set(), [(40, "labels", [(oid(11), NULL, 0, 3000)])], box(60, 32), terminal=COLOR)
check("Labelgrafik zu gross", {("W", oid(40), None)}, [(40, "labels", [(oid(11), NULL, 0, 3000)])], box(61, 32), terminal=COLOR)

FULL = "vt_version=4\ndesignator_area_max_x_dots=60\ndesignator_area_max_y_dots=32\nfont_size=7F\nfont_style=1F\n" \
       "graphic_type=2\nnumber_virtual_softkeys_max=64"
folder = ROOT / "out"
folder.mkdir(exist_ok=True)
for name, text, fine in (
        ("vollstaendig", FULL, True), ("Angabe fehlt", FULL.replace("font_style=1F\n", ""), False),
        ("Tippfehler", FULL.replace("font_style", "fontstyle"), False), ("doppelt", FULL + "\nvt_version=3", False),
        ("keine Zahl", FULL.replace("=7F", "=xyz"), False), ("30 Tasten bei VT4", FULL.replace("=64", "=30"), False),
        ("0 reale Tasten", FULL + "\nnumber_physical_softkeys=0", False),
        ("mehr reale als virtuelle Tasten", FULL + "\nnumber_physical_softkeys=65", False),
        ("60x32 bei VT6", FULL.replace("version=4", "version=6"), False)):
    path = folder / "check-terminal.txt"
    path.write_text(text)
    try:
        good = load_terminal(path) == Terminal(4, 60, 32, 0x7F, 0x1F, 2, 64)
    except TerminalError:
        good = False
    failed += good != fine
    print(f"{'ok    ' if good == fine else 'FEHLER'} Terminaldatei: {name}")



def check_update(name, before, after, *update, pool=None, terminal=None):
    global failed
    parts = validate_update(serialize(pool or lab(6)), serialize(list(update)), terminal=terminal)[:2]
    found = tuple({(LEVELS[f.level][0], f.object_id, f.code) for f in part} for part in parts)
    failed += found != (before, after)
    print(f"{'ok    ' if found == (before, after) else 'FEHLER'} Update: {name}" + ("" if found == (before, after) else f": {found}"))


def changed(kind, number=None, **values):
    obj = next(o for o in lab(6) if o.type == kind)
    obj.values.update(values)
    obj.id = obj.id if number is None else number
    return obj


NOLINE = [changed(14, line=5001) if o.type == 14 else o for o in lab(6)]
check_update("gleiches Objekt", set(), set(), changed(11))
check_update("Objekt waechst", set(), set(), changed(11, text=b"Hallo Welt", width=60))
check_update("neuer Text passt nicht ins Feld", set(), {("W", oid(11), None)}, changed(11, text=b"Hallo Welt"))
check_update("neues Objekt mit Verweis in den aktiven Pool", set(), set(), changed(14, 5000))
check_update("Verweis innerhalb des Updates", set(), set(), changed(14, 5000, line=5001), changed(24, 5001))
check_update("Verweis fehlt", set(), {("F", 5000, 3)}, changed(14, 5000, line=9999))
check_update("Typwechsel", set(), {("F", oid(14), 21)}, changed(13, oid(14)))
check_update("Window Type geaendert ist erlaubt", set(), set(), changed(34, columns=2, rows=2))
check_update("Working Set ersetzt", set(), set(), changed(0, background=2))
check_update("zweites Working Set", set(), {("F", None, 30)}, changed(0, 7000))
check_update("doppelte ID", set(), {("W", oid(11), None)}, changed(11, width=5), changed(11, width=6))
check_update("leer", set(), {("W", None, None)})
check_update("Aux-Eingang geaendert", set(), {("H", oid(32), None)}, changed(32, background=2))
check_update("Aux-Eingang unveraendert", set(), set(), changed(32))
check_update("aktiver Pool unvollstaendig", {("F", oid(14), 3)}, set(), changed(24, 5001), pool=NOLINE)
check_update("Kreis durch das Update", set(), {("F", oid(3), None)}, changed(3, children=[(5000, 0, 0)]),
             changed(3, 5000, children=[(oid(3), 0, 0)]))
check_update("Farbe zu hoch fuer das Terminal", set(), {("F", oid(11), 9)}, changed(11, background=16),
             pool=[changed(20, format=0) if o.type == 20 else changed(36, format=0) if o.type == 36 else
                   changed(39, colors=bytes(256)) if o.type == 39 else o for o in lab(6)], terminal=Terminal(6, graphic_type=1))

# Zufaellig zerstoerte Dateien duerfen hoechstens "nicht lesbar" ergeben, nie abstuerzen.
rng = random.Random(1)
raw, unreadable = serialize(lab(6)), 0
for number in range(3000):
    data = bytearray(raw)
    for _ in range(rng.randint(1, 4)):
        data[rng.randrange(len(data))] = rng.randrange(256)
    if number % 5 == 0:
        data = data[:rng.randrange(len(data))]
    try:
        validate(bytes(data), rng.randint(2, 6), terminal=rng.choice((None, MONO, SMALL, Terminal(6))))
    except PoolError:
        unreadable += 1
    if number % 3 == 0:
        try:
            validate_update(raw, bytes(data))
        except PoolError:
            pass
print(f"ok     3000 zerstoerte Dateien, davon {unreadable} nicht lesbar, kein Absturz")
sys.exit(1 if failed else 0)
