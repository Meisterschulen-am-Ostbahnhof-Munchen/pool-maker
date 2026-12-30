"""Aenderbare Eigenschaften je Projektklasse und ihre Schreibweise in .jop und .jvi.

Verweise auf andere Objekte stehen in objects.py, Makros in macros.py.
"""
from __future__ import annotations

import base64
import math
import re
from dataclasses import dataclass

from .generator import FONT_SIZES, half_angle
from .iop import TYPES
from .language import tr
from .palette import PALETTE, color_index
from .project import Source
from .translations import EditError

RANGES = {"B": (0, 255), "H": (0, 65535), "I": (0, 2**32 - 1), "h": (-32768, 32767), "i": (-2**31, 2**31 - 1)}


@dataclass(frozen=True)
class Field:
    key: str    # Feld im Pool, bestimmt auch den erlaubten Bereich
    title: str  # deutsch, angezeigt wird label
    prop: str   # Eigenschaft im Projekt
    kind: str   # color, int, float, bool, choice, text, number, font, ref, name, place, angle, points, bits
    mask: bool = False  # steht in der .jvi statt in der .jop
    choices: tuple = ()  # (Projektwert, Text). Bei bool: Projektwerte fuer ein und aus
    limits: tuple = ()
    colors: int = 256
    part: tuple = ()  # Makros: welcher Befehl, Wert oder welches Ereignis, siehe macros.py
    slot: int = -1  # Platz in einer Liste (Eintraege einer Liste, Inhalt eines Fensters)

    @property
    def label(self) -> str:
        return tr(self.title)

    def range(self, kind: int) -> tuple:
        return self.limits or RANGES.get(dict(TYPES[kind][1]).get(self.key, "H"), RANGES["H"])


def _f(key, label, prop, kind="int", **more):
    return Field(key, label, prop, kind, **more)


def _flags(*pairs, key="options", **more):
    return [_f(key, label, prop, "bool", **more) for label, prop in pairs]


_SIZE = [_f("width", "Breite", "Width"), _f("height", "Höhe", "Height")]
_ALIGN = [_f("justification", "Ausrichtung waagerecht", "AlignH", "choice", choices=(("0", "links"), ("1", "mittig"), ("2", "rechts"))),
          _f("justification", "Ausrichtung senkrecht", "AlignV", "choice", choices=(("0", "oben"), ("4", "mittig"), ("8", "unten")))]
_CLEAR = _f("options", "Durchsichtig", "BackMode", "bool", choices=("1", "2"))
_WRAP = "Zeilenumbruch", "Umbruch am Bindestrich"
_DIGITS = _flags(("Führende Nullen", "LeadingZeros"), ("Null leer anzeigen", "ZeroAsBlank"), ("Abschneiden statt runden", "Truncate"))
_NUMBER = [_f("value", "Startwert", "Value", "number"), _f("offset", "Offset", "Offset"), _f("scale", "Faktor", "Scale", "float"),
           _f("decimals", "Nachkommastellen", "NoOfDecimals", limits=(0, 7)),
           _f("format", "Format", "FormatType", "choice", choices=(("0", "fest"), ("1", "Exponent")))]
_BACK = _f("background", "Hintergrundfarbe", "BackColor", "color")
_MASK_BACK = _f("background", "Hintergrundfarbe", "BackColor", "color", mask=True)
_WINDOW = _flags(("Verfügbar", "Available"), ("Durchsichtig", "Transparent"), mask=True)
_VALIDATION = _f("validation", "Zeichenliste", "ValidationType", "choice",
                 choices=(("0", "erlaubte Zeichen"), ("1", "verbotene Zeichen")))
_ANGLES = [_f("start", "Startwinkel in Grad", "StartAngle", "angle"), _f("end", "Endwinkel in Grad", "EndAngle", "angle")]
DIRECTIONS = (("0", "links oben nach rechts unten"), ("1", "links unten nach rechts oben"))
LINE_STYLES = (("0", "durchgezogen"), ("1", "gestrichelt"), ("2", "gepunktet"), ("3", "Strich-Punkt"), ("4", "Strich-Punkt-Punkt"),
               ("5", "unsichtbar"), ("6", "unsichtbar"), ("7", "eigenes Muster"))
_BAR_LINE = "Nur Strich statt Fläche"
# Freies Fenster: Nummer im Projekt -> Spalten und Zeilen. Eine Zelle ist im Projekt 240 x 80 Pixel gross
CELLS = {n: (2 - n % 2, (n + 1) // 2) for n in range(1, 13)}
_WINDOW_TYPES = ("Zahl mit Einheit", "Zahl", "Text", "Zahleneingabe mit Einheit", "Zahleneingabe", "Texteingabe", "Bargraph", "eine Taste", "zwei Tasten")
WINDOW_TYPES = (("0", "frei"), *((str(i), f"{text}, 1 x 1") for i, text in enumerate(_WINDOW_TYPES, 1)),
                *((str(i), f"{text}, 2 x 1") for i, text in enumerate(_WINDOW_TYPES, 10)))
_LIST = _f("value", "Gewählter Eintrag", "ListIndex")
_TOUCH = [("Bedienbar", "Enabled"), ("Wert schon beim Tippen senden", "RealTimeDataInput")]

FIELDS: dict[str, list[Field]] = {
    "CWorkingSet": [_MASK_BACK, _f("selectable", "Auswählbar", "Selectable", "bool", mask=True)],
    "CDataMask": [_MASK_BACK],
    "CSoftKeyMask": [_MASK_BACK],
    "CAlarmMask": [_MASK_BACK,
                   _f("priority", "Priorität", "AlarmPriority", "choice", mask=True,
                      choices=(("0", "hoch"), ("1", "mittel"), ("2", "niedrig"))),
                   _f("acoustic", "Signalton", "AcusticSignal", "choice", mask=True,
                      choices=(("0", "hoch"), ("1", "mittel"), ("2", "niedrig"), ("3", "keiner")))],
    "CWindowMask": [_f("columns", "Größe in Zellen", "CellFormat", "choice", mask=True, choices=tuple((str(n), f"{w} x {h}") for n, (w, h) in CELLS.items())),
                    _f("window_type", "Fenstertyp", "WindowType", "choice", mask=True, choices=WINDOW_TYPES), _MASK_BACK, *_WINDOW],
    "CKeyGroup": _WINDOW,
    "CGroup": [*_SIZE, _f("hidden", "Versteckt", "Hidden", "bool")],
    "CSoftKey": [_BACK, _f("key_code", "Tastencode", "KeyCode")],
    "CButton": [*_SIZE, _BACK, _f("border", "Rahmenfarbe", "BorderColor", "color"), _f("key_code", "Tastencode", "KeyCode"),
                *_flags(("Rastend", "Latchable"), ("Eingerastet", "Latched"), ("Rand unterdrücken", "SuppressBorder"),
                        ("Durchsichtig", "TransparentBackground"), ("Bedienbar", "Enabled"), ("Ohne Rand", "NoBorder"))],
    "CInputText": [*_SIZE, _BACK, _CLEAR, *_flags((_WRAP[0], "Wordbreak"), (_WRAP[1], "WrapOnHyphen")), *_ALIGN,
                   _f("text", "Text", "Text", "text", limits=(0, 255)), _f("enabled", "Bedienbar", "Enabled", "bool")],
    "CInputNumber": [*_SIZE, _BACK, _CLEAR, *_DIGITS, *_NUMBER, _f("min", "Minimum", "MinValue"), _f("max", "Maximum", "MaxValue"),
                     *_ALIGN, *_flags(*_TOUCH, key="options2")],
    "CInputList": [*_SIZE, _LIST, *_flags(*_TOUCH)],
    "CCheckBox": [_BACK, _f("width", "Breite", "Width"), _f("value", "Startwert", "checked", "bool"),
                  _f("enabled", "Bedienbar", "Enabled", "bool")],
    "COutputText": [*_SIZE, _f("background", "Hintergrundfarbe", "BkColor", "color"),
                    *_flags(("Durchsichtig", "Transparent"), (_WRAP[0], "WordBreak"), (_WRAP[1], "WrapOnHyphen")),
                    *_ALIGN, _f("text", "Text", "Text", "text", limits=(0, 65535))],
    "COutputNumber": [*_SIZE, _f("background", "Hintergrundfarbe", "BkColor", "color"),
                      *_flags(("Durchsichtig", "Transparent")), *_DIGITS, *_NUMBER, *_ALIGN],
    "COutputList": [*_SIZE, _LIST],
    "CEllipse": [*_SIZE, _f("kind", "Art", "Type", "choice", choices=(
        ("0", "geschlossen"), ("1", "offen"), ("3", "Segment"), ("2", "Sektor"))), *_ANGLES],
    # Eine Linie steht im Projekt als zwei Punkte
    "CLine": [_f("width", "Breite", "Points", limits=(1, 65535)), _f("height", "Höhe", "Points", limits=(1, 65535)),
              _f("direction", "Richtung", "Points", "choice", choices=DIRECTIONS)],
    "CPolygon": [_f("points", "Punkte", "Points", "points")],
    "CMeter": [_f("width", "Breite", "Width"), _f("needle", "Zeigerfarbe", "NeedleColor", "color"),
               _f("border", "Rahmenfarbe", "BorderColor", "color"), _f("arc", "Farbe der Skala", "ArcAndTickColor", "color"),
               *_flags(("Bogen zeigen", "DrawArc"), ("Rand zeigen", "DrawBorder"), ("Skalenstriche zeigen", "DrawTicks"),
                       ("Im Uhrzeigersinn", "DeflectionDirection")),
               _f("ticks", "Skalenstriche", "NoOfTicks"), *_ANGLES, _f("min", "Minimum", "MinValue"), _f("max", "Maximum", "MaxValue"),
               _f("value", "Startwert", "Value")],
    "CImage": [_f("width", "Breite", "Width"),
               _f("format", "Farben", "BitPerPixel", "choice", choices=(("1", "2"), ("4", "16"), ("8", "256"))),
               *_flags(("Durchsichtig", "Transparency"), ("Blinkend", "IsFlashing"), ("Gepackt (RLE)", "Encoding")),
               _f("transparency", "Transparenzfarbe", "TransColor", "color", colors=232)],
    "CStringVariable": [_f("text", "Text", "Value", "text", limits=(0, 65535))],
    "CNumberVariable": [_f("value", "Startwert", "Value")],
    "CFontStyle": [_f("color", "Farbe", "Color", "color"), _f("size", "Größe", "Width", "font"),
                   _f("style", "Fett", "Weight", "bool", choices=("700", "400")),
                   *_flags(("Durchgestrichen", "Strikeout"), ("Unterstrichen", "Underline"), ("Kursiv", "Italic"),
                           ("Invertiert", "Inverted"), ("Blinkend invertiert", "FlashInverted"),
                           ("Blinkend versteckt", "FlashHidden"), ("Proportional", "Proportional"), key="style")],
    "CLineStyle": [_f("color", "Farbe", "Color", "color"), _f("width", "Breite", "Width"),
                   _f("art", "Linienart", "Style", "choice", choices=LINE_STYLES), _f("art", "Eigenes Muster, 16 Pixel", "LineArtBits", "bits")],
    "CFillStyle": [_f("type", "Füllung", "FillType", "choice", choices=(
        ("0", "keine"), ("1", "Linienfarbe"), ("2", "Füllfarbe"), ("3", "Muster"))), _f("color", "Farbe", "BackColor", "color")],
    "CInputAttribute": [_VALIDATION, _f("text", "Zeichen", "ValidationString", "text", limits=(0, 255))],
    "CExtendedInputAttribute": [_VALIDATION],
    "CScaledGraphic": [*_SIZE, *_flags(("Blinkend", "Flashing"))],
    "CAnimation": [*_SIZE, _f("interval", "Bildwechsel in ms", "RefreshInterval"), _f("value", "Gezeigtes Bild", "IndexShown"),
                   _f("enabled", "Läuft", "Enabled", "bool"),
                   *(_f(key, label, prop, limits=(0, 254)) for key, label, prop in (
                       ("first", "Erstes Bild", "IndexFirstChild"), ("last", "Letztes Bild", "IndexLastChild"),
                       ("default", "Standardbild", "IndexDefaultChild"))),
                   _f("options", "Endlos wiederholen", "SequenceType", "bool"),
                   _f("options", "Zeigt angehalten", "DisableBehaviour", "choice", choices=(
                       ("0", "das letzte Bild weiter"), ("1", "das erste Bild"), ("2", "das Standardbild"), ("3", "nichts")))],
    "CAuxPointer": [_f("kind", "Zeigt", "PointerType", "choice", choices=(
        ("0", "das Ziel selbst"), ("1", "den zugewiesenen Partner des Ziels"), ("2", "das eigene Working Set, ohne Ziel"),
        ("3", "das Working Set des Partners")))],
    "CAuxFunction": [_BACK],
    "CAuxInput": [_BACK],
}
_BAR = [*_SIZE, _f("color", "Farbe", "Bargraph.Color", "color")]
FIELDS["Bargraph"] = [
    *_BAR, _f("target_color", "Farbe des Zielwerts", "Bargraph.TargetLineColor", "color"),
    *_flags(("Rand zeigen", "Bargraph.ShowBorder"), ("Zielwert zeigen", "Bargraph.ShowTargetLine"),
            ("Skalenstriche zeigen", "Bargraph.ShowTicks"), (_BAR_LINE, "Bargraph.FillType")),
    _f("options", "Wächst", "Bargraph.Type", "choice", choices=(("2", "nach unten"), ("1", "nach oben"), ("3", "nach rechts"), ("4", "nach links"))),
    _f("ticks", "Skalenstriche", "Bargraph.NoOfTicks"), _f("min", "Minimum", "Bargraph.Min"), _f("max", "Maximum", "Bargraph.Max"),
    _f("value", "Startwert", "Bargraph.PosVal"), _f("target_value", "Zielwert", "Bargraph.TargetVal")]
FIELDS["CArc"] = [
    *_BAR, _f("target_color", "Farbe des Zielwerts", "TargetLineColor", "color"),
    *_flags(("Rand zeigen", "ShowBorder"), ("Zielwert zeigen", "ShowTargetLine"), (_BAR_LINE, "Bargraph.FillType")),
    *_ANGLES, _f("bar_width", "Balkenbreite", "ArcWidth"),
    _f("min", "Minimum", "Min"), _f("max", "Maximum", "Max"), _f("value", "Startwert", "PosVal"), _f("target_value", "Zielwert", "TargetVal")]


# Gibt es erst ab VT4. Bis VT3 sind die Bits reserviert, eine Aenderung kaeme im Pool nicht an.
SINCE_VT4 = {"AlignV", "WrapOnHyphen", "Truncate", "RealTimeDataInput", "Proportional", "SuppressBorder",
             "TransparentBackground", "NoBorder", "CButton.Enabled"}


def fields_of(src: Source, objects: dict[int, Source], vt: int) -> list[Field]:
    """Was an diesem Objekt aenderbar ist und im Pool auch ankommt."""
    name = src.cls
    if name == "CRectangle":
        found = FIELDS["Bargraph"] if "Bargraph.Type" in src.props else _SIZE
    else:
        found = FIELDS.get(name, [])
    values = {True: src.mask, False: src.props}
    linked = any(ref in objects and objects[ref].cls == "CStringVariable" for ref in src.refs)
    return [f for f in found if f.prop in values[f.mask] and not (f.kind == "text" and linked)
            and not (src.resource and (f.kind == "text" or f.prop == "ISOFontType"))  # der Wert steht je Sprache in der Ressource
            and not (f.prop == "Latched" and not src.flag("Latchable"))  # nur eine rastende Taste kann eingerastet sein
            and not (f.prop == "LineArtBits" and src.props["Style"] != "7")
            and not (f.prop == "CellFormat" and src.mask["WindowType"] != "0")  # sonst legt der Typ die Groesse fest
            and not (vt < 4 and SINCE_VT4 & {f.prop, f"{name}.{f.prop}"})]


PLACE = Field("place", "Lage", "", "place")
PLACED = {0, 1, 2, 3, 5, 6, 29, 30, 31, 32, 34, 44}  # Objekttypen, deren Kinder eine Lage haben


def place_values(src: Source, x: int, y: int, prefix: str) -> dict[str, str]:
    """Neue Lage eines Kindes im Projekt. x und y wie im Pool."""
    for name, value in (("X", x), ("Y", y)):
        if not -32768 <= value <= 32767:
            raise EditError(tr("{name} = {value}, erlaubt ist -32768 bis 32767", name=name, value=value))
    edge = 4 if src.cls == "CButton" else 0  # das Projekt zaehlt ab Aussenkante, siehe Generator
    left, top = x + edge, y + edge
    one, zero = "(1.0000000000000000)", "(0.0000000000000000)"
    return {f"{prefix}.Left": str(left), f"{prefix}.Top": str(top),
            f"{prefix}.Transform": f"{one}{zero}({left}.0000000000000000){zero}{one}({top}.0000000000000000)"}


def escape(text: str) -> str:
    """Zeilenumbrueche in einer Zeile darstellen."""
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def unescape(text: str) -> str:
    out, i = "", 0
    while i < len(text):
        pair = text[i:i + 2]
        found = {"\\\\": "\\", "\\r": "\r", "\\n": "\n"}.get(pair)
        if pair[0] == "\\" and found is None:
            raise EditError(tr("Nach \\ ist nur r, n oder \\ erlaubt"))
        out += found or pair[0]
        i += 2 if found else 1
    return out


def decode_text(value: str) -> str:
    return base64.b64decode(value).decode("utf-16le").split("\0")[0]


def encode_text(text: str) -> str:
    return base64.b64encode((text + "\0").encode("utf-16le")).decode("ascii")


def current(field: Field, src: Source, pool: dict):
    """Wert zum Anzeigen und Aendern. bool bei bool, sonst Text."""
    raw = (src.mask if field.mask else src.props)[field.prop]
    if field.kind == "angle":
        return str(2 * pool[field.key])
    if field.kind == "points":
        return points_text(pool["points"])
    if field.key == "direction":
        return dict(pairs(field))[str(pool["direction"])]
    if field.kind == "color":
        return str(color_index(int(raw), field.colors))
    if field.kind == "bool":
        return raw != field.choices[1] if field.prop == "BackMode" else float(raw or 0) > 400 if field.prop == "Weight" else float(raw or 0) != 0
    if field.kind == "choice":
        return dict(pairs(field)).get(raw, pairs(field)[0][1])
    if field.kind == "text":
        return escape(decode_text(raw))
    if field.kind == "bits":
        return raw
    if field.kind == "font":
        return "{}x{}".format(*(int(float(src.props[key])) for key in ("Width", "Height")))
    if field.kind == "float":
        return f"{float(raw or 0):.10g}"
    return str(pool[field.key])


def pairs(field: Field) -> tuple:
    """Die Auswahl mit den Texten zum Anzeigen. Bei Verweisen sind es Namen, die bleiben, wie sie sind."""
    return tuple((raw, tr(text)) for raw, text in field.choices) if field.kind == "choice" else field.choices


def options(field: Field) -> list[str]:
    if field.kind == "font":
        return [f"{w}x{h}" for w, h in FONT_SIZES]
    return list(dict.fromkeys(text for _, text in pairs(field))) if field.kind in ("choice", "ref") else []


def points_text(points) -> str:
    return "".join(f"({x},{y})" for x, y in points)


def parse_points(label: str, text: str, count: tuple, limits: tuple) -> list[tuple[int, int]]:
    """Punkte aus der Schreibweise (x,y)(x,y). Leerzeichen, Kommas und Strichpunkte dazwischen stoeren nicht."""
    one = r"\(\s*(-?\d+)\s*[,;]\s*(-?\d+)\s*\)"
    points = [(int(x), int(y)) for x, y in re.findall(one, text)]
    if re.sub(one, "", text).strip(" ,;\t") or not count[0] <= len(points) <= count[1]:
        raise EditError(tr("{label}: bitte {count} bis {count2} Punkte in der Form (x,y)(x,y)", label=label, count=count[0], count2=count[1]))
    if any(not limits[0] <= number <= limits[1] for point in points for number in point):
        raise EditError(tr("{label}: erlaubt ist je Koordinate {limits} bis {limits2}", label=label, limits=limits[0], limits2=limits[1]))
    return points


def _outline(props: dict, points) -> dict[str, str]:
    """Punkte im Projekt. Der Faktor vom Ziehen mit der Maus faellt dabei weg."""
    one, zero = "(1.0000000000000000)", "(0.0000000000000000)"
    text = points_text(points)
    new = {"Points": text, "OriginalPoints": text, "Transform": one + zero * 3 + one + zero}
    return {key: value for key, value in new.items() if props.get(key)}


def _line(field: Field, src: Source, value) -> dict[str, str]:
    (x1, y1), (x2, y2) = [(float(x), float(y)) for x, y in re.findall(r"\(([^,()]+),([^,()]+)\)", src.props["Points"])]
    size = {"width": math.floor(abs(x2 - x1) + .5), "height": math.floor(abs(y2 - y1) + .5), "direction": int((x2 - x1) * (y2 - y1) < 0)}
    size[field.key] = value
    w, h = size["width"], size["height"]
    if field.key == "direction" and not (w and h):
        raise EditError(tr("Eine Linie ohne Breite oder Höhe hat keine Richtung"))
    return _outline(src.props, ((w, 0), (0, h)) if size["direction"] else ((0, 0), (w, h)))


def _turn(field: Field, src: Source, degrees: int) -> dict[str, str]:
    """Im Projekt liegt das Ende immer hinter dem Anfang und darf deshalb ueber 360 gehen."""
    if not 0 <= degrees <= 360:
        raise EditError(tr("{label}: {degrees}, erlaubt ist 0 bis 360", label=field.label, degrees=degrees))
    if degrees % 2:
        raise EditError(tr("{label}: Es gehen nur gerade Zahlen, der Pool kennt Winkel in Schritten von 2 Grad", label=field.label))
    if src.cls == "CEllipse":
        return {field.prop: str(degrees)}
    start, end = (2 * half_angle(src.num(key)) for key in ("StartAngle", "EndAngle"))
    start, end = (degrees, end) if field.key == "start" else (start, degrees)
    new = {"StartAngle": str(start - 360 if start > end and start < 360 else start), "EndAngle": str(end)}
    return new | {f"Bargraph.{key}": value for key, value in new.items() if f"Bargraph.{key}" in src.props}  # dort noch einmal


def _plain(value: float) -> str:
    return str(int(value)) if value == int(value) else repr(value)


def changes(field: Field, src: Source, kind: int, value) -> dict[str, str]:
    """Neue Projektwerte fuer eine Eingabe, samt der Eigenschaften, die im Projekt mitlaufen."""
    props = src.mask if field.mask else src.props
    if field.kind == "bool":
        on, off = field.choices or ("1", "0")
        return {field.prop: on if value else off}
    value = str(value) if field.kind == "text" else str(value).strip()
    if field.kind == "choice":
        found = [raw for raw, text in pairs(field) if text == value]
        if not found:
            raise EditError(tr("{label}: \"{value}\" gibt es nicht", label=field.label, value=value))
        if field.prop in ("CellFormat", "WindowType"):
            cells = int(found[0]) if field.prop == "CellFormat" else 1 if int(found[0]) < 10 else 2
            columns, rows = CELLS[cells]
            return {"CellFormat": str(cells), field.prop: found[0], "Width": str(240 * columns), "Height": str(80 * rows)}
        return _line(field, src, int(found[0])) if src.cls == "CLine" else {field.prop: found[0]}
    if field.kind == "bits":
        if not re.fullmatch("[01]{16}", value):
            raise EditError(tr("{label}: bitte genau 16 Ziffern, 1 für einen Pixel Linie, 0 für eine Lücke", label=field.label))
        return {field.prop: value}
    if field.kind == "points":
        return _outline(props, parse_points(field.label, value, (3, 255), (0, 65535)))
    if field.kind == "font":
        if value not in options(field):
            raise EditError(tr("Schriftgröße {value} gibt es nicht", value=value))
        width, height = FONT_SIZES[options(field).index(value)]
        new = {"Width": width, "Height": height, "Size": height * 3 // 4, "PointWidth": width * 3 // 4}
        return {key: str(number) for key, number in new.items() if key in props}
    if field.kind == "text":
        text = unescape(value)
        try:
            size = len(text.encode("latin-1"))
        except UnicodeEncodeError as err:
            raise EditError(tr("Das Zeichen \"{text}\" gibt es im Zeichensatz Latin-1 nicht", text=text[err.start])) from None
        if "\0" in text:
            raise EditError(tr("Das Zeichen mit Code 0 ist nicht erlaubt"))
        if size > field.limits[1]:
            raise EditError(tr("{size} Zeichen, erlaubt sind {value}", size=size, value=field.limits[1]))
        new = {field.prop: encode_text(text)}
        if field.prop == "Text":  # Texte stehen im Projekt doppelt, gebaut wird aus Value
            new["Value"] = new["Text"]
        if src.cls == "CStringVariable" and "Length" in props:
            new["Length"] = str(size)
        return new
    if field.kind == "float":
        try:
            number = float(value.replace(",", "."))
        except ValueError:
            raise EditError(tr("{label}: \"{value}\" ist keine Zahl", label=field.label, value=value)) from None
        if not math.isfinite(number) or abs(number) > 3.4e38:
            raise EditError(tr("{label}: {value} ist zu gross", label=field.label, value=value))
        return _with_text(field, src, {field.prop: _plain(number)})
    try:
        number = int(value)
    except ValueError:
        raise EditError(tr("{label}: \"{value}\" ist keine ganze Zahl", label=field.label, value=value)) from None
    if field.kind == "angle":
        return _turn(field, src, number)
    if field.kind == "color":
        if not 0 <= number < field.colors:
            raise EditError(tr("{label}: {number}, erlaubt ist 0 bis {value}", label=field.label, number=number, value=field.colors - 1))
        red, green, blue = PALETTE[number]
        new = {field.prop: str(red | green << 8 | blue << 16)}
        return {**new, "ForeColor": new[field.prop]} if src.cls == "CFillStyle" else new
    low, high = field.range(kind)
    if not low <= number <= high:
        raise EditError(tr("{label}: {number}, erlaubt ist {low} bis {high}", label=field.label, number=number, low=low, high=high))
    if field.kind == "number":
        return _with_text(field, src, {field.prop: encode_text(str(number))})
    if src.cls == "CLine":
        return _line(field, src, number)
    if field.key == "bar_width":  # im Projekt doppelt so gross
        return {field.prop: str(2 * number)}
    if src.cls == "CMeter" and field.key == "value" and "NeedlePos" in props:
        return {field.prop: str(number), "NeedlePos": str(number)}
    return _with_text(field, src, {field.prop: str(number), **_shape(field, src, number)})


def _with_text(field: Field, src: Source, new: dict) -> dict:
    """Zahlenfelder fuehren im Projekt den angezeigten Text mit."""
    if src.cls not in ("COutputNumber", "CInputNumber") or "Text" not in src.props or field.key not in ("value", "offset", "scale", "decimals"):
        return new
    props = {**src.props, **new}
    raw = int(decode_text(props["Value"]).strip() or 0) if field.kind == "number" else None
    if src.cls == "CInputNumber":  # dort steht der rohe Wert
        return {**new, "Text": props["Value"]} if raw is not None else new
    if raw is None:
        try:
            raw = int(decode_text(props["Value"]))
        except ValueError:
            return new
    shown = (raw + float(props["Offset"] or 0)) * float(props["Scale"] or 0)
    return {**new, "Text": encode_text(f"{shown:.{int(float(props['NoOfDecimals'] or 0))}f}")}


def _shape(field: Field, src: Source, number: int) -> dict:
    """Groessen, die im Projekt mehrfach stehen."""
    if field.key not in ("width", "height"):
        return {}
    props = src.props
    if src.cls in ("CCheckBox", "CMeter") and "Height" in props:  # immer quadratisch
        return {"Height": str(number)}
    if src.cls == "CImage" and float(props.get("RealImageWidth") or 0) and props.get("Retain Aspect Ratio") == "1":
        return {"Height": _plain(round(number * float(props["RealImageHeight"]) / float(props["RealImageWidth"]), 6))}
    if src.cls == "CRectangle" and "Points" in props:
        size = {"width": props["Width"], "height": props["Height"], field.key: str(number)}
        w, h = size["width"], size["height"]
        return _outline(props, ((0, 0), (w, 0), (w, h), (0, h)))
    return {}
