"""Makros bearbeiten: Befehle anlegen, aendern, ordnen und Makros an Ereignisse haengen.

Befehle und Ereignisse mit den Namen, unter denen sie in der .jop stehen, dazu eigene Titel fuer die Oberflaeche."""
from __future__ import annotations

import html
import math
import re
from collections import Counter
from dataclasses import dataclass

from . import attributes, structure
from .fields import DIRECTIONS, FIELDS, EditError, Field, pairs, parse_points, points_text
from .generator import FONT_SIZES
from .language import tr
from .palette import PALETTE, color_index
from .relations import CHILDREN, COMMANDS, EVENTS, TRIGGERS

MACRO = 28
# Ereignis: Name im Projekt und Titel
EVENT_NAMES = {
    1: ("OnActivate", "Aktiviert"), 2: ("OnDeactivate", "Deaktiviert"), 3: ("OnShow", "Eingeblendet"), 4: ("OnHide", "Ausgeblendet"),
    5: ("OnEnable", "Freigegeben"), 6: ("OnDisable", "Gesperrt"), 7: ("OnChangeActiveMask", "Maske gewechselt"),
    8: ("OnChangeSoftkeyMask", "Soft Key Mask gewechselt"), 9: ("OnChangeAttribute", "Attribut geändert"),
    10: ("OnChangeBackgroundColor", "Hintergrundfarbe geändert"), 11: ("OnChangeFontAttributes", "Schrift geändert"),
    12: ("OnChangeLineAttributes", "Linienart geändert"), 13: ("OnChangeFillAttributes", "Füllung geändert"),
    14: ("OnChangeChildLocation", "Kind verschoben"), 15: ("OnChangeSize", "Größe geändert"), 16: ("OnChangeValue", "Wert geändert"),
    17: ("OnChangePriority", "Priorität geändert"), 18: ("OnChangeEndPoint", "Endpunkt geändert"),
    19: ("OnInputFieldSelection", "Ausgewählt"), 20: ("OnInputFieldDeselection", "Auswahl verlassen"), 21: ("OnESC", "Eingabe abgebrochen"),
    22: ("OnEntryOfValue", "Wert eingegeben"), 23: ("OnEntryOfNewValue", "Neuer Wert eingegeben"), 24: ("OnKeyPress", "Taste gedrückt"),
    25: ("OnKeyRelease", "Taste losgelassen"), 26: ("OnChangeChildPosition", "Kind neu platziert"),
    27: ("OnPointingEventPress", "Maske berührt"), 28: ("OnPointingEventRelease", "Berührung beendet"),
}
NOT_OFFERED = (27, 28)  # im Projektformat nicht vorgesehen, darum hier nicht angeboten
NO_MACRO, NEW_MACRO, NONE = "keines", "neues Makro anlegen", "keine"
REMOVE, UP, DOWN, ADD = "Befehl entfernen", "eins nach oben", "eins nach unten", "auswählen ..."


def event_title(event: int) -> str:
    return tr(EVENT_NAMES[event][1]) if event in EVENT_NAMES else tr("Ereignis {event}", event=event)


@dataclass(frozen=True)
class Param:
    name: str     # im Projekt
    type: int     # Art der Eingabe im Projekt
    title: str    # deutsch, angezeigt wird label
    kind: str = "int"  # int, bool, color, choice, text, points, float, ref, hidden
    limits: tuple = (0, 65535)
    choices: tuple = ()
    objects: object = ()  # bei ref: Objekttypen oder eine Funktion (document, params, oid) -> IDs
    empty: bool = False   # bei ref: darf fehlen
    default: str = "0"

    @property
    def label(self) -> str:
        return tr(self.title)


@dataclass(frozen=True)
class Command:
    name: str  # deutsch, angezeigt wird title
    params: tuple[Param, ...]

    @property
    def title(self) -> str:
        return tr(self.name)


def _triggered(command: int, more=(), less=()) -> tuple:
    """Objekttypen, an denen der Befehl sein Ereignis ausloest, dazu (more) welche ohne eigene Makros.
    less: im Projektformat nicht vorgesehen."""
    return tuple(sorted({kind for kind, events in EVENTS.items() if TRIGGERS[command] in events} - set(less) | set(more)))


def _number(name, label, low=0, high=65535, default="0"):
    return Param(name, 1, label, limits=(low, high), default=default)


def _object(objects, name="Object ID", kind=3, label="Objekt", empty=False):
    return Param(name, kind, label, "ref", objects=objects, empty=empty, default="-1")


def _color(name="Color", label="Farbe"):
    return Param(name, 12, label, "color")


def _children_of(document, params, _):
    """Die Kinder des gewaehlten Elternobjekts."""
    parent = document.objects.get(_id(params["Parent Object ID"]))
    return [child[0] for child in parent.values.get("children", ())] if parent else []


def _list_items(document, params, _):
    parent = document.objects.get(_id(params["Object ID"]))
    allowed = CHILDREN.get(parent.type if parent else 10, CHILDREN[10])
    return [oid for oid, obj in document.objects.items() if allowed.get(obj.type, 99) <= document.vt and oid != (parent and parent.id)]


def _value_range(document, params) -> tuple[int, int]:
    """Was der Befehl "Zahlenwert aendern" dem gewaehlten Objekt geben kann. Bei Zeigern ist es eine Objekt-ID."""
    target = document.objects.get(_id(params["Object ID"]))
    return {7: (0, 1), 10: (0, 255), **dict.fromkeys((17, 18, 19, 27, 48), (0, 65535))}.get(target and target.type, (-2**31, 2**32 - 1))


def _macros(document, _, oid):
    return [i for i, obj in document.objects.items() if obj.type == MACRO and i != oid]


def _short_macros(document, params, oid):
    return [i for i in _macros(document, params, oid) if i <= 255]


_SIZE = (_number("Width", "Breite"), _number("Height", "Höhe"))
_PARENT = _object(_triggered(180), "Parent Object ID", 5, "Elternobjekt")
_CHILD = _object(_children_of, "Child Object ID", 4, "Kind")
_POLYGON = _object((16,), kind=22, label="Polygon")
_CANVAS = _object((36,), label="Graphics Context")
_XY = (-32767, 32767)
_DRAWN = (*range(3, 21), 27, 31, 32, 33, 37, 43, 44, 48)
_PICTURE = _object((20,), "PictureObject ID", 6, "Bild")
_YES = "1"

COMMAND_TABLE: dict[tuple[int, int], Command] = {
    (173, -1): Command("Maske wechseln", (_object((0,), "Workingset", 7, "Working Set"), _object((1, 2), "New active Mask", 8, "Neue Maske"))),
    (174, -1): Command("Soft Key Mask wechseln", (
        Param("Type", 0, "", "hidden", default="1"), _object((1, 2), "Mask ID", 8, "Maske"),
        _object((4,), "New Soft Key Mask", 9, "Soft Key Mask", empty=True))),
    (168, -1): Command("Zahlenwert ändern", (_object(_triggered(168, (21, 27), (8, 11, 26, 37, 44))),
                                             Param("New Value", 18, "Neuer Wert", limits=(-2**31, 2**32 - 1)))),
    (179, -1): Command("Textwert ändern", (_object((8, 11, 22, 26)), Param("New Value", 13, "Neuer Text", "text", (0, 65535), default=""))),
    (160, -1): Command("Ein- oder ausblenden", (_object((3,), label="Container"), Param("Show", 14, "Einblenden", "bool", default=_YES))),
    (161, -1): Command("Freigeben oder sperren", (_object((6, 7, 8, 9, 10, 44)), Param("Enabled", 14, "Freigeben", "bool", default=_YES))),
    (162, -1): Command("Eingabeobjekt auswählen", (_object(_triggered(162, less=(5, 6))),)),
    (167, -1): Command("Hintergrundfarbe ändern", (_object(_triggered(167)), _color())),
    (166, -1): Command("Größe ändern", (_object(_triggered(166)), *_SIZE)),
    (165, -1): Command("Kind verschieben", (
        _object(_triggered(165, less=(0, 5, 6)), "Parent Object ID", 5, "Elternobjekt"), _CHILD, _number("Change X", "Um X", -127, 127), _number("Change Y", "Um Y", -127, 127))),
    (180, -1): Command("Kind neu platzieren", (_PARENT, _CHILD, _number("New X", "X", -32768, 32767), _number("New Y", "Y", -32768, 32767))),
    (169, -1): Command("Endpunkt einer Linie ändern", (
        _object((13,), label="Linie"), _number("New Width", "Breite"), _number("New Height", "Höhe"),
        Param("Line Direction", 2, "Richtung", "choice", choices=DIRECTIONS))),
    (175, -1): Command("Attribut ändern", (_object(_triggered(175, (41, 42, 43, 45))), Param("Attribute ID", 1, "Attribut", "attribute", (1, 255), default="1"),
                                           Param("New Value", 1, "Neuer Wert", "attribute value", (0, 2**32 - 1)))),
    (170, -1): Command("Schrift ändern", (
        _object((23,), label="Schrift"), _color(),
        Param("Size", 15, "Größe", "choice", choices=tuple((str(i), f"{w}x{h}") for i, (w, h) in enumerate(FONT_SIZES))),
        Param("Style", 16, "Stil (Bits)", limits=(0, 127)),
        Param("Type", 31, "Zeichensatz", "choice", choices=(("0", "Latin 1"), ("1", "Latin 9"), ("2", "Latin 2"), ("4", "Latin 4"),
                                                            ("5", "Kyrillisch"), ("7", "Griechisch"))))),
    (171, -1): Command("Linienart ändern", (_object((24,), label="Linienart"), _color(), _number("Width", "Dicke", 0, 255, "1"),
                                            Param("Line Art", 17, "Muster (16 Bits)", default="65535"))),
    (172, -1): Command("Füllung ändern", (
        _object((25,), label="Füllung"),
        Param("Type", 2, "Art", "choice", choices=(("0", "keine"), ("1", "Farbe der Linie"), ("2", "eigene Farbe"), ("3", "Muster"))),
        _color(), _object((20,), "Pattern", 6, "Bild als Muster", empty=True))),
    (177, -1): Command("Listeneintrag ändern", (
        _object((10, 37, 41), kind=11, label="Liste"), _number("List Index", "Platz (ab 0)", 0, 255),
        _object(_list_items, "New Object ID", 20, "Neuer Eintrag", empty=True))),
    (176, -1): Command("Priorität einer Alarmmaske ändern", (
        _object((2,), "Mask ID", 10, "Alarmmaske"), Param("Priority", 2, "Priorität", "choice", choices=(("0", "hoch"), ("1", "mittel"), ("2", "niedrig"))))),
    (163, -1): Command("Signalton ausgeben", (_number("Number of repetitions", "Wiederholungen", 0, 255, "1"), _number("Frequency in hz", "Frequenz in Hz", default="1000"),
                                              _number("On-time duration in ms", "Ton an in ms", default="200"), _number("Off-time duration in ms", "Ton aus in ms", default="200"))),
    (164, -1): Command("Lautstärke setzen", (_number("Volume (0-100%)", "Lautstärke in %", 0, 100, "50"),)),
    (181, -1): Command("Beschriftung ändern", (
        _object(tuple(kind for kind in range(49) if kind != MACRO)), _object((22,), "StringVariable", 23, "Text", empty=True),
        Param("FontType", 2, "", "hidden"), _object(_DRAWN, "Graphic Representation", 30, "Grafik", empty=True))),
    (182, -1): Command("Punkt eines Polygons ändern", (_POLYGON, _number("Point Index", "Punkt (ab 0)", 0, 255),
                                                       _number("Change X", "X", *_XY), _number("Change Y", "Y", *_XY))),
    (183, -1): Command("Polygon skalieren", (_POLYGON, _number("Change Width", "Breite"), _number("Change Height", "Höhe"))),
    (186, -1): Command("Farbtabelle wählen", (_object((39, 45), "Color Map or Palette ID", 3, "Farbtabelle", empty=True),)),
    (189, -1): Command("Maske sperren oder freigeben", (Param("Lock", 14, "Sperren", "bool", default=_YES), _object((1, 34), "Data Mask ID", 3, "Maske"),
                                                        _number("Lock timeout", "Längstens in ms"))),
    (190, -1): Command("Makro ausführen", (_object(_short_macros, kind=21, label="Makro"),)),
    (188, -1): Command("Erweitertes Makro ausführen", (_object(_macros, kind=21, label="Makro"),)),
    **{(184, sub): Command(f"Zeichnen: {title}", (_CANVAS, *params)) for sub, title, params in (
        (0, "Cursor setzen", (_number("X", "X", *_XY), _number("Y", "Y", *_XY))),
        (1, "Cursor bewegen", (_number("X Offset", "Um X", *_XY), _number("Y Offset", "Um Y", *_XY))),
        (2, "Vordergrundfarbe", (_color(),)),
        (3, "Hintergrundfarbe", (_color(),)),
        (4, "Linienart wählen", (_object((24,), "Line Object ID", 27, "Linienart", empty=True),)),
        (5, "Füllung wählen", (_object((25,), "Fill Object ID", 28, "Füllung", empty=True),)),
        (6, "Schrift wählen", (_object((23,), "Font Object ID", 26, "Schrift", empty=True),)),
        (7, "Rechteck löschen", _SIZE),
        (8, "Punkt", (_number("X offset to cursor", "X ab Cursor", *_XY), _number("Y offset to cursor", "Y ab Cursor", *_XY))),
        (9, "Linie", (_number("X offset to cursor", "X ab Cursor", *_XY), _number("Y offset to cursor", "Y ab Cursor", *_XY))),
        (10, "Rechteck", _SIZE),
        (11, "Ellipse", _SIZE),
        (12, "Polygon", (Param("Points", 24, "Punkte", "points", default="(10,0)(10,10)"),)),
        (13, "Text", (Param("Transparent", 14, "Durchsichtig", "bool"), Param("Text", 13, "Text", "text", (0, 255), default="Text"))),
        (14, "Ausschnitt verschieben", (_number("X offset", "X", *_XY), _number("Y offset", "Y", *_XY))),
        (15, "Ausschnitt vergrößern", (Param("Zoom", 29, "Faktor", "float", (-32, 32)),)),
        (16, "Ausschnitt verschieben und vergrößern", (_number("X offset", "X", *_XY), _number("Y offset", "Y", *_XY),
                                                      Param("Zoom", 29, "Faktor", "float", (-32, 32)))),
        (17, "Größe des Ausschnitts", _SIZE),
        (18, "Objekt zeichnen", (_object(_DRAWN, "Draw Object ID", 25),)),
        (19, "Zeichenfläche als Bild speichern", (_PICTURE,)),
        (20, "Ausschnitt als Bild speichern", (_PICTURE,)))},
}


def _key(command: int, sub: int) -> tuple[int, int]:
    return command, sub if command == 184 else -1


def _id(value: str) -> int:
    """Objekt-ID aus "1000 - DataMask_M1"."""
    return int(value.split(" - ")[0] or -1)


def available(document) -> dict[str, tuple[int, int]]:
    """Titel aller Befehle, die es in der VT-Version des Projekts gibt."""
    return {command.title: key for key, command in COMMAND_TABLE.items() if COMMANDS[key[0]][0] <= document.vt}


def _targets(document, param: Param, params: dict, oid: int) -> list[int]:
    if callable(param.objects):
        return list(dict.fromkeys(i for i in param.objects(document, params, oid) if i in document.objects))
    return [i for i, obj in document.objects.items() if obj.type in param.objects]


def _named(document, targets) -> tuple:
    names = Counter(document.name(i) for i in targets)
    pairs = [(str(i), document.name(i) if names[document.name(i)] == 1 else f"{document.name(i)} ({i})") for i in targets]
    return tuple(sorted(pairs, key=lambda pair: pair[1].lower()))


# --- Attribut aendern ----------------------------------------------------
def _attribute(document, params: dict) -> tuple[int, str] | None:
    """Objekttyp und Feld, um die es geht. None: noch kein Ziel gewaehlt oder unbekannte Nummer."""
    obj = document.objects.get(_id(params["Object ID"]))
    key = attributes.key_of(obj.type, int(params["Attribute ID"] or 0)) if obj else None
    return (obj.type, key) if key else None


def _attribute_choices(document, params: dict) -> tuple:
    from .document import FIELDS as labels
    names = {(16, "kind"): tr("Art"), (33, "target"): tr("Ziel"), (43, "target"): tr("Objekt-ID im anderen Pool"), "options": tr("Optionen (Bits)"),
             "name_0": tr("NAME, untere Hälfte"), "name_1": tr("NAME, obere Hälfte"), "interval": tr("Bildwechsel in ms"), "first": tr("Erstes Bild"),
             "last": tr("Letztes Bild"), "style": tr("Stil (Bits)"), "justification": tr("Ausrichtung (Bits)"), "start": tr("Startwinkel in Grad"),
             "suppression": tr("Seiten ohne Linie (Bits)"), "end": tr("Endwinkel in Grad")}
    obj = document.objects.get(_id(params["Object ID"]))
    result = []
    for number, key in attributes.writable(obj.type, document.vt) if obj else ():
        text = names.get((obj.type, key)) or (tr("Vorgabebild") if obj.type == 44 and key == "default" else names.get(key))
        result.append((str(number), text or tr(labels.get(key, key))))
    return tuple(result)


def _attribute_value(document, params: dict) -> tuple[str, tuple, tuple, object]:
    """Wie der neue Wert eingegeben wird: Art, Auswahl, Grenzen und der jetzige Wert."""
    raw, about = int(params["New Value"] or 0) & 0xFFFFFFFF, _attribute(document, params)
    if about is None:
        return "int", (), (0, 2**32 - 1), str(raw)
    kind, key = about
    value, limits = attributes.decode(kind, key, raw), attributes.limits(kind, key, document.vt)
    ref = attributes.reference(kind, key)
    if ref:
        types, empty = ref
        own = _id(params["Object ID"])
        targets = [i for i, obj in document.objects.items() if i != own and (types is None or obj.type in types)]
        choices = (((str(attributes.NULL), tr(NONE)),) if empty else ()) + _named(document, targets)
        return "ref", choices, limits, dict(choices).get(str(value)) or (document.name(value) if value in document.objects else tr("fehlt noch"))
    if attributes.is_color(kind, key):
        return "color", (), limits, str(value)
    if key == "enabled":
        return "bool", (), limits, value != 0
    if key in ("start", "end"):
        return "angle", (), limits, str(2 * value)
    choices = ()
    if kind == 23 and key == "size" and not document.objects[_id(params["Object ID"])]["style"] & 128:
        choices = tuple((str(i), f"{w}x{h}") for i, (w, h) in enumerate(FONT_SIZES))
    else:
        same = [field for field in FIELDS.get(document.sources[_id(params["Object ID"])].cls, ()) if field.key == key]
        if len(same) == 1 and same[0].kind == "choice":
            choices = pairs(same[0])
    if choices:
        return "choice", choices, limits, dict(choices).get(str(value), str(value))
    return ("float", (), limits, f"{value:g}") if isinstance(value, float) else ("int", (), limits, str(value))


def _attribute_raw(document, params: dict, field: Field, value) -> str:
    """Der eingegebene Wert als Zahl, wie sie im Projekt steht."""
    if field.kind == "bool":
        number = int(bool(value))
    elif field.kind in ("ref", "choice"):
        number = next((int(raw) for raw, text in field.choices if text == value), None)
        if number is None:
            raise EditError(tr("{label}: \"{value}\" gibt es nicht", label=field.label, value=value))
    else:
        try:
            number = float(str(value).replace(",", ".")) if field.kind == "float" else int(value)
        except ValueError:
            raise EditError(tr("{label}: \"{value}\" ist keine Zahl", label=field.label, value=value) if field.kind == "float" else tr("{label}: \"{value}\" ist keine "
                                                                                                          "ganze Zahl", label=field.label,
                                                                                                          value=value)) from None
        low, high = field.limits
        if field.kind == "angle":
            if number % 2:
                raise EditError(tr("{label}: Es gehen nur gerade Zahlen, der Pool kennt Winkel in Schritten von 2 Grad", label=field.label))
            number //= 2
        if not low <= number <= high:  # auch nan
            step = 2 if field.kind == "angle" else 1
            raise EditError(tr("{label}: {value}, erlaubt ist {value2:g} bis {value3:g}", label=field.label, value=value, value2=step * low,
                               value3=step * high) if field.kind != "int"
                            else tr("{label}: {value}, erlaubt ist {low} bis {high}", label=field.label, value=value, low=low, high=high))
    about = _attribute(document, params)
    return str(attributes.encode(*about, number) if about else number)


def _attribute_start(document, params: dict) -> dict:
    """Neues Ziel oder Attribut: Der Wert faengt mit dem an, was jetzt im Pool steht."""
    possible = [int(raw) for raw, _ in _attribute_choices(document, params)]
    if possible and int(params["Attribute ID"] or 0) not in possible:
        params["Attribute ID"] = str(possible[0])
    about = _attribute(document, params)
    if about:
        kind, key = about
        obj = document.objects[_id(params["Object ID"])]
        now = int.from_bytes(obj["name"][4 * int(key[-1]):][:4], "little") if key in ("name_0", "name_1") else obj[key]
        params["New Value"] = str(attributes.encode(kind, key, now))
    return params


# --- Anzeigen -----------------------------------------------------------
def command_rows(document, oid: int) -> list[tuple]:
    """Zeilen eines Makros: (Feld, Titel, Text, Wert, Sprungziel, Farbe)."""
    src, rows = document.sources[oid], []
    titles = tuple((title, title) for title in available(document))
    count = len(src.commands)
    for index, (number, sub, params) in enumerate(src.commands):
        command = COMMAND_TABLE.get(_key(number, sub))
        title = command.title if command else tr("Befehl {number}", number=number)
        moves = [tr(text) for text, possible in ((REMOVE, True), (UP, index > 0), (DOWN, index < count - 1)) if possible]
        field = Field("data", tr("Befehl {value}", value=index + 1), "", "ref", choices=(*((m, m) for m in moves), *titles), part=("command", index))
        rows.append((field, field.label, title, title, None, None))
        for param in command.params if command else ():
            if param.kind != "hidden":
                rows.append(_param_row(document, oid, index, param, params))
    field = Field("data", tr("Neuer Befehl"), "", "ref", choices=titles, part=("command", count))
    return [*rows, (field, field.label, tr(ADD), tr(ADD), None, None)]


def _param_row(document, oid: int, index: int, param: Param, params: dict) -> tuple:
    raw, target, color, choices = params.get(param.name, param.default), None, None, param.choices
    if param.kind == "ref":
        number = _id(raw)
        choices = ((("-1", tr(NONE)),) if param.empty else ()) + _named(document, _targets(document, param, params, oid))
        target = number if number in document.objects else None
        value = dict(choices).get(str(number)) or (document.name(number) if number >= 0 else tr(NONE) if param.empty else tr("fehlt noch"))
        text = value
    elif param.kind == "color":
        color = color_index(int(raw))
        value = text = str(color)
    elif param.kind == "bool":
        value = int(raw or 0) != 0
        text = tr("ja") if value else tr("nein")
    elif param.kind == "choice":
        choices = tuple((key, tr(title)) for key, title in choices)
        value = text = dict(choices).get(raw.partition(":")[0], raw)
    else:
        value = text = raw
    limits = _value_range(document, params) if param.name == "New Value" and param.type == 18 else param.limits
    if param.kind == "attribute":
        choices = _attribute_choices(document, params)
        value = text = dict(choices).get(raw) or tr("Nummer {raw}, nicht änderbar", raw=raw)
        if not choices:
            value = text = tr("erst das Objekt wählen")
        return (Field("data", param.label, param.name, "choice", choices=choices, part=("param", index, param.name)) if choices else None,
                f"    {param.label}", text, value, None, None)
    if param.kind == "attribute value":
        kind, choices, limits, value = _attribute_value(document, params)
        text = (tr("ja") if value else tr("nein")) if kind == "bool" else value
        color = int(value) if kind == "color" and int(value) < 256 else None
        shown = int(raw or 0) if kind == "ref" and int(raw or 0) in document.objects else None
        return Field("data", param.label, param.name, kind, choices=choices, limits=limits, part=("param", index, param.name)), \
            f"    {param.label}", text, value, shown, color
    kind = {"points": "text"}.get(param.kind, param.kind)
    field = Field("data", param.label, param.name, kind, choices=choices, limits=limits, part=("param", index, param.name))
    return field, f"    {param.label}", text, value, target, color


def event_rows(document, oid: int) -> list[tuple]:
    """Je moeglichem Ereignis seine Makros, dazu eine Zeile fuer das naechste."""
    src, rows = document.sources[oid], []
    macros = _named(document, [i for i, obj in document.objects.items() if obj.type == MACRO and (i <= 255 or document.vt >= 5)])
    used = {}
    for event, macro in src.events:
        used.setdefault(event, []).append(macro)
    offered = [event for event in EVENTS.get(document.objects[oid].type, ()) if event not in NOT_OFFERED]
    for event in dict.fromkeys([*used, *offered]):
        mine = used.get(event, [])
        for index in range(len(mine) + 1):
            title = event_title(event) + (tr(", danach") if index else "")
            value = tr(NO_MACRO)
            if index < len(mine):
                value = dict(macros).get(str(mine[index]), document.name(mine[index]))
            field = Field("macros", title, "", "ref", choices=(("-1", tr(NO_MACRO)), ("0", tr(NEW_MACRO)), *macros), part=("event", event, index))
            rows.append((field, title, value, value, mine[index] if index < len(mine) and mine[index] in document.objects else None, None))
    return rows


# --- Aendern ------------------------------------------------------------
def change(document, oid: int, field: Field, value) -> tuple[dict, int | None]:
    """Neue Dateien und, wenn eines entstand, das neue Makro."""
    what, *where = field.part
    if what == "event":
        return _set_event(document, oid, *where, field, value)
    jop = document.path.with_suffix(".jop")
    data = document.files[jop]
    commands = structure.commands(data, oid)
    if what == "command":
        _change_command(document, oid, commands, where[0], value)
    else:
        _change_param(document, oid, commands, where[0], where[1], field, value)
    return {**document.files, jop: structure.set_commands(data, oid, commands)}, None


def _change_command(document, oid: int, commands: list[str], index: int, value: str):
    if value == tr(REMOVE):
        del commands[index]
    elif value in (tr(UP), tr(DOWN)):
        other = index + (1 if value == tr(DOWN) else -1)
        commands[index], commands[other] = commands[other], commands[index]
    elif value in available(document):
        key = available(document)[value]
        old = document.sources[oid].commands[index][2] if index < len(commands) else {}
        commands[index:index + 1] = [_xml(document, key, _start_values(document, key, old, oid))]
    elif value != tr(ADD):
        raise EditError(tr("Den Befehl \"{value}\" gibt es nicht", value=value))


def _start_values(document, key: tuple[int, int], old: dict, oid: int) -> dict:
    """Vorgaben. Vom alten Befehl bleibt, was auch hier passt; gibt es nur ein passendes Objekt, ist es gleich gewaehlt."""
    params = {}
    for param in COMMAND_TABLE[key].params:
        params[param.name] = param.default
        if param.kind == "ref":
            targets = _targets(document, param, params, oid)
            if _id(old.get(param.name, "-1")) in targets:
                params[param.name] = old[param.name]
            elif targets and not param.empty and (len(targets) == 1 or key[0] == 190):  # 190 kann "keines" nicht ausdruecken
                params[param.name] = str(targets[0])
            elif key[0] == 190:
                raise EditError(tr("Es gibt noch kein anderes Makro mit einer ID bis 255"))
    return _attribute_start(document, params) if key[0] == 175 else _linked(document, key, params)


def _linked(document, key: tuple[int, int], params: dict) -> dict:
    """Zieht nach, was von einem anderen Wert abhaengt."""
    if key[0] == 174:
        mask = document.objects.get(_id(params["Mask ID"]))
        params["Type"] = "2" if mask and mask.type == 2 else "1"
    if key[0] in (165, 180):
        children = _children_of(document, params, None)
        if _id(params["Child Object ID"]) not in children:
            params["Child Object ID"] = str(children[0]) if len(set(children)) == 1 else "-1"
    return params


def _change_param(document, oid: int, commands: list[str], index: int, name: str, field: Field, value):
    number, sub, old = document.sources[oid].commands[index]
    key = _key(number, sub)
    param = next(p for p in COMMAND_TABLE[key].params if p.name == name)
    params = {p.name: old.get(p.name, p.default) for p in COMMAND_TABLE[key].params}
    params[name] = _attribute_raw(document, params, field, value) if param.kind == "attribute value" else _raw(param, field, value)
    if number == 175 and name != "New Value" and params[name] != old.get(name):
        _attribute_start(document, params)
    if number == 168:
        low, high = _value_range(document, params)
        if not low <= int(params["New Value"] or 0) <= high:  # passte nur zum vorigen Ziel
            params["New Value"] = "0"
    commands[index] = _xml(document, key, _linked(document, key, params))


def _raw(param: Param, field: Field, value) -> str:
    """Projektwert zu einer Eingabe."""
    if param.kind == "bool":
        return "1" if value else "0"
    if param.kind in ("ref", "choice", "attribute"):
        found = [raw for raw, text in field.choices if text == value]
        if not found:
            raise EditError(tr("{label}: \"{value}\" gibt es nicht", label=param.label, value=value))
        return found[0]
    if param.kind == "text":
        try:
            size = len(value.encode("latin-1"))
        except UnicodeEncodeError as err:
            raise EditError(tr("Das Zeichen \"{value}\" gibt es im Zeichensatz Latin-1 nicht", value=value[err.start])) from None
        if size > param.limits[1]:
            raise EditError(tr("{size} Zeichen, erlaubt sind {value}", size=size, value=param.limits[1]))
        if value != value.strip() or re.search(r"[\0-\x1f\x7f-\x9f]", value):
            raise EditError(tr("Leerzeichen am Rand und Steuerzeichen gehen in einem Makrotext nicht"))
        return value
    value = str(value).strip()
    if param.kind == "points":
        return points_text(parse_points(param.label, value, (1, 255), _XY))
    low, high = field.limits
    try:
        number = float(value.replace(",", ".")) if param.kind == "float" else int(value)
    except ValueError:
        raise EditError(tr("{label}: \"{value}\" ist keine Zahl", label=param.label, value=value) if param.kind == "float" else tr("{label}: \"{value}\" ist keine ganze "
                                                                                                      "Zahl", label=param.label, value=value)) from None
    if param.kind == "color":
        if not 0 <= number <= 255:
            raise EditError(tr("{label}: {number}, erlaubt ist 0 bis 255", label=param.label, number=number))
        red, green, blue = PALETTE[number]
        return str(red | green << 8 | blue << 16)
    if not math.isfinite(number) or not low <= number <= high:
        raise EditError(tr("{label}: {value}, erlaubt ist {low} bis {high}", label=param.label, value=value, low=low, high=high))
    return f"{number:g}" if param.kind == "float" else str(number)


# So steht die Richtung im Projekt
LINE_DIRECTION = {"0": "0:top left->bottom right", "1": "1:bottom left -> top right"}


def _xml(document, key: tuple[int, int], params: dict) -> str:
    lines = [f'\t\t\t\t<Command id="{key[0]}" subid="{key[1]}">', "\t\t\t\t\t<Params>"]
    for param in COMMAND_TABLE[key].params:
        value = params[param.name]
        if param.kind == "ref":
            number = _id(value)
            value = f"{number} - {document.name(number)}" if number >= 0 else "-1"
        elif param.name == "Line Direction":
            value = LINE_DIRECTION.get(value.partition(":")[0], value)
        lines.append(f'\t\t\t\t\t\t<Param Name="{param.name}" Type="{param.type}">{html.escape(value, quote=False)}</Param>')
    return "\n".join([*lines, "\t\t\t\t\t</Params>", "\t\t\t\t</Command>"])


def _set_event(document, oid: int, event: int, index: int, field: Field, value: str) -> tuple[dict, int | None]:
    from .objects import KINDS, new_object  # objects kennt die Makros nicht, nur umgekehrt
    raw = next((raw for raw, text in field.choices if text == value), None)
    if raw is None:
        raise EditError(tr("Das Makro \"{value}\" gibt es nicht", value=value))
    files, made = dict(document.files), None
    if value == tr(NEW_MACRO):
        raw = made = new_object(document, files, KINDS["CMacro"], [])
    macros = [macro for number, macro in document.sources[oid].events if number == event]
    macros[index:index + 1] = [int(raw)] if value != tr(NO_MACRO) else []
    jop = document.path.with_suffix(".jop")
    files[jop] = structure.set_event(files[jop], oid, event, EVENT_NAMES.get(event, (f"Event{event}",))[0], macros)
    return files, made
