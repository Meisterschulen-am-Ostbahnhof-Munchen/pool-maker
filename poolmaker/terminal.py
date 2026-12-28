"""Faehigkeiten eines Terminals und die Pruefung eines Pools dagegen (Stufe 3).

Eine Textdatei mit einer Angabe je Zeile:

    vt_version=4
    designator_area_max_x_dots=60
    designator_area_max_y_dots=32   Tastenfeld, mindestens 60x32, ab VT6 60x60
    font_size=7FFF                  Hexadezimal, Bit 0 = 8x8 bis Bit 6 = 32x32, Bit 8 = 32x48 bis Bit 14 = 128x192
    font_style=7F                   Hexadezimal, Bits wie im Schriftstil
    graphic_type=2                  0 = Schwarzweiss, 1 = 16 Farben, 2 = 256 Farben
    number_virtual_softkeys_max=64  Tasten je Maske, ab VT4 immer 64
    number_physical_softkeys=6      freiwillig: gleichzeitig sichtbare Tasten
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .iop import SINCE, TYPES
from .language import tr

NULL = 65535
FONTS = ("6x8", "8x8", "8x12", "12x16", "16x16", "16x24", "24x32", "32x32", "32x48", "48x64", "64x64", "64x96",
         "96x128", "128x128", "128x192")
STYLES = ("fett", "durchgestrichen", "unterstrichen", "kursiv", "invertiert", "blinkend", "blinkender Hintergrund",
          "proportional")
COLORS = (2, 16, 256)
POINTER = 27
# Objekte mit eigener Groesse, die in einem Tastenfeld stehen koennen
SIZED = {3, *range(11, 21), 36, 37, 44, 48}
# Farbfelder je Objekttyp. Bei den Auxiliary-Objekten (29 bis 32) gibt es nur eine Warnung.
COLOR_FIELDS = {kind: [name for name, _ in layout if name in (
    "background", "border", "color", "target_color", "needle", "arc", "transparency", "foreground")]
    for kind, (_, layout) in TYPES.items() if kind != 7}
COLOR_FIELDS[7] = ["background"]  # foreground ist hier ein Verweis auf die Schriftart
COLOR_LABELS = {"background": "Hintergrundfarbe", "border": "Rahmenfarbe", "color": "Farbe",
                "target_color": "Farbe des Zielwerts", "needle": "Zeigerfarbe", "arc": "Farbe der Skala",
                "transparency": "Transparenzfarbe", "foreground": "Vordergrundfarbe"}


class TerminalError(ValueError):
    pass


@dataclass(frozen=True)
class Terminal:
    vt: int
    width: int = 60  # Tastenfeld (Soft Key Designator)
    height: int = 60
    font_sizes: int = 0x7FFF
    font_styles: int = 0xFF
    graphic_type: int = 2
    softkeys: int = 64  # virtuelle: so viele darf eine Maske haben
    physical: int | None = None  # reale: so viele sind gleichzeitig zu sehen

    def __post_init__(self):
        for text, value, low, high in (
                ("vt_version", self.vt, 2, 6), ("designator_area_max_x_dots", self.width, 60, 65535),
                ("designator_area_max_y_dots", self.height, 60 if self.vt >= 6 else 32, 65535), ("font_size", self.font_sizes, 0, 0x7FFF),
                ("font_style", self.font_styles, 0, 0xFF), ("graphic_type", self.graphic_type, 0, 2),
                ("number_virtual_softkeys_max", self.softkeys, 64 if self.vt >= 4 else 6, 64)):
            if not low <= value <= high:
                raise TerminalError(tr("{text} = {value}, erlaubt ist {low} bis {high}", text=text, value=value, low=low, high=high))
        if self.physical is not None and not 1 <= self.physical <= self.softkeys:
            raise TerminalError(tr("number_physical_softkeys = {physical}, erlaubt ist 1 bis {softkeys} (Anzahl der virtuellen)",
                                   physical=self.physical, softkeys=self.softkeys))

    @property
    def colors(self) -> int:
        return COLORS[self.graphic_type]

    def has_size(self, size: int) -> bool:
        """6x8 kann jedes VT und hat kein Bit, Bit 7 ist frei (D.7)."""
        return size == 0 or bool(self.font_sizes >> (size - 1 if size < 8 else size) & 1)

    @property
    def max_font_height(self) -> int:
        return max(int(name.split("x")[1]) for i, name in enumerate(FONTS) if self.has_size(i))


_KEYS = {"vt_version": ("vt", 10), "designator_area_max_x_dots": ("width", 10),
         "designator_area_max_y_dots": ("height", 10), "font_size": ("font_sizes", 16),
         "font_style": ("font_styles", 16), "graphic_type": ("graphic_type", 10),
         "number_virtual_softkeys_max": ("softkeys", 10), "number_physical_softkeys": ("physical", 10)}
_OPTIONAL = {"physical"}


def load_terminal(path: Path) -> Terminal:
    """Liest die Datei. Fehlt eine Pflichtangabe, gibt es einen Fehler, geraten wird nichts."""
    values = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.split("#")[0].strip()
        if not line:
            continue
        key, _, value = (part.strip() for part in line.partition("="))
        if key not in _KEYS:
            raise TerminalError(tr("{name}, Zeile {number}: \"{key}\" ist unbekannt", name=path.name, number=number, key=key))
        name, base = _KEYS[key]
        if name in values:
            raise TerminalError(tr("{name}, Zeile {number}: {key} steht doppelt da", name=path.name, number=number, key=key))
        try:
            values[name] = int(value, base)
        except ValueError:
            raise TerminalError(tr("{name}, Zeile {number}: \"{value}\" ist keine Zahl", name=path.name, number=number, value=value)) from None
    missing = [key for key, (name, _) in _KEYS.items() if name not in values and name not in _OPTIONAL]
    if missing:
        raise TerminalError(tr("{name}: Es fehlt {join}", name=path.name, join=', '.join(missing)))
    return Terminal(**values)


def check_terminal(checker, terminal: Terminal) -> None:
    """Prueft jedes Objekt und meldet ueber den Validator."""
    for obj in checker.pool:
        if SINCE.get(obj.type, 2) > terminal.vt:
            continue  # ist schon als zu neu gemeldet
        _colors(checker, terminal, obj)
        if obj.type in (0, 5, 29, 30, 31, 32):
            _designator(checker, terminal, obj)
        if obj.type == 4:
            _softkeys(checker, terminal, obj)
        elif obj.type == 40:
            for oid, _, _, graphic in obj["labels"]:
                width, height = _size(checker, graphic)
                if width > terminal.width or height > terminal.height:
                    checker.warn(obj, tr("Grafik zu {label} ist {width}x{height} gross und wird abgeschnitten, das Tastenfeld hat "
                                         "{width2}x{height2}", label=checker.label(oid), width=width, height=height, width2=terminal.width,
                                         height2=terminal.height))
        elif obj.type == 23:
            _font(checker, terminal, obj)
        elif obj.type in (20, 36) and terminal.graphic_type < obj["format"] <= 2:
            checker.error(obj, 9, tr("Bild mit {colors} Farben, das Terminal kann {colors2}", colors=COLORS[obj['format']], colors2=terminal.colors))
        elif obj.type == 39:
            _colour_map(checker, terminal, obj)


def _colors(checker, terminal, obj):
    for key in COLOR_FIELDS[obj.type]:
        if obj[key] < terminal.colors:
            continue
        text = tr("{field} = {obj}, das Terminal kann nur 0 bis {value}", field=tr(COLOR_LABELS[key]), obj=obj[key],
                  value=terminal.colors - 1)
        if key == "transparency" and not obj["options"] & 1:
            if obj.type == 20:  # beim Graphics Context wird sie laut B.59 ignoriert
                checker.warn(obj, text + tr(". Das Bild ist nicht transparent, die Farbe wird nicht benutzt"))
        elif obj.type in (29, 30, 31, 32):
            checker.warn(obj, text)
        else:
            checker.error(obj, 9, text)


def _softkeys(checker, terminal, obj):
    keys = [oid for (oid,) in obj["children"]]
    total = len(keys)
    while keys and _resolve(checker, keys[-1]) == NULL:  # am Ende belegen sie keinen Platz (B.5)
        keys.pop()
    if len(keys) > terminal.softkeys:
        checker.error(obj, 33, tr("{count} Tasten, das Terminal kann {softkeys} virtuelle Softkeys. Die uebrigen sind auch durch Blaettern "
                                  "nicht erreichbar", count=len(keys), softkeys=terminal.softkeys))
        return
    if total > terminal.softkeys:
        checker.warn(obj, tr("{total} Tasten mit den leeren Object Pointern am Ende, das Terminal kann {softkeys} virtuelle Softkeys. "
                             "Werden die Pointer spaeter belegt, sind es zu viele", total=total, softkeys=terminal.softkeys))
    if terminal.physical and len(keys) > terminal.physical:
        checker.hint(obj, tr("{count} Tasten, {physical} reale Softkeys: Es muss geblaettert werden", count=len(keys), physical=terminal.physical))


def _resolve(checker, oid):
    """Folgt Object Pointern. Kreise meldet schon Stufe 2."""
    seen = set()
    while oid in checker.objects and checker.objects[oid].type == POINTER and oid not in seen:
        seen.add(oid)
        oid = checker.objects[oid]["target"]
    return oid


def _size(checker, oid) -> tuple[int, int]:
    obj = checker.objects.get(_resolve(checker, oid))
    if obj is None or obj.type not in SIZED:
        return 0, 0
    if obj.type == 17:  # das Meter ist quadratisch
        return obj["width"], obj["width"]
    if obj.type == 20:  # die Hoehe folgt aus dem Seitenverhaeltnis
        return obj["width"], round(obj["width"] * obj["actual_height"] / obj["actual_width"]) if obj["actual_width"] else 0
    return obj["width"], obj["height"]


def _designator(checker, terminal, obj):
    """Was uebersteht, schneidet das Terminal ab. Der Pool bleibt gueltig, daher nur eine Warnung."""
    for oid, x, y in obj["children"]:
        width, height = _size(checker, oid)
        if width and height and (x < 0 or y < 0 or x + width > terminal.width or y + height > terminal.height):
            checker.warn(obj, tr("{label} ({width}x{height} an Position {x},{y}) wird abgeschnitten, das Tastenfeld hat {width2}x{height2}",
                                 label=checker.label(oid), width=width, height=height, x=x, y=y, width2=terminal.width, height2=terminal.height))


def _font(checker, terminal, obj):
    size, style = obj["size"], obj["style"]
    for bit, name in enumerate(STYLES):
        # Bit 7 gibt es erst ab VT4, vorher meldet es schon die Bereichspruefung
        if style >> bit & 1 and not terminal.font_styles >> bit & 1 and (bit < 7 or terminal.vt >= 4):
            checker.error(obj, 9, tr("Schriftstil \"{name}\" kann das Terminal nicht", name=name))
    if style & 128:
        if terminal.vt >= 4 and size > terminal.max_font_height:
            checker.error(obj, 1, tr("Proportionale Schrift: Hoehe {size}, das Terminal kann bis {max_font_height}", size=size,
                                     max_font_height=terminal.max_font_height))
    elif size < len(FONTS) and not terminal.has_size(size):
        checker.error(obj, 9, tr("Schriftgroesse {fonts} kann das Terminal nicht", fonts=FONTS[size]))


def _colour_map(checker, terminal, obj):
    colors = obj["colors"]
    if len(colors) not in COLORS:
        return
    if len(colors) < terminal.colors:
        checker.error(obj, 9, tr("{count} Farben, das Terminal braucht {colors}", count=len(colors), colors=terminal.colors))
    wrong = [c for c in colors[:terminal.colors] if c >= terminal.colors]
    if wrong:
        checker.error(obj, 9, tr("Farbe {wrong} zugeordnet, das Terminal kann nur 0 bis {value}", wrong=wrong[0], value=terminal.colors - 1))
