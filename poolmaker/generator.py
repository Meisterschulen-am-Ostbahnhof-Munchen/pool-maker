"""Uebersetzt ein gelesenes Projekt in VT-Objekte."""
from __future__ import annotations

import base64
import math
import re
import struct

from .iop import VTObject
from .image import encode, encode_bytes
from .language import tr
from .palette import color_index, nearest
from .png import repack
from .project import Project, Source
from .translations import CHARSETS, CODECS
from .validate import RANGES, WINDOW_REFS

NULL = 65535
FONT_SIZES = [(6, 8), (8, 8), (8, 12), (12, 16), (16, 16), (16, 24), (24, 32), (32, 32),
              (32, 48), (48, 64), (64, 64), (64, 96), (96, 128), (128, 128), (128, 192)]


# Linienart im Projekt -> Muster im Pool, bei jeder Breite dasselbe. 7 = eigenes Muster aus LineArtBits
LINE_ART = {0: 0xFFFF, 1: 0x3333, 2: 0x5555, 3: 0x2727, 4: 0x5757, 5: 0, 6: 0}  # Strich, Punkt, Strich-Punkt, Strich-Punkt-Punkt, zwei unsichtbare
_ID = ("id", "Object ID")
_SIZE = [("H", "Width"), ("H", "Height")]
_TO_CURSOR = [("h", "X offset to cursor"), ("h", "Y offset to cursor")]
# Makro-Kommandos: Felder als (Art, Name im Projekt)
COMMANDS = {
    160: [_ID, ("B", "Show")],
    161: [_ID, ("B", "Enabled")],
    162: [_ID],
    163: [("B", "Number of repetitions"), ("H", "Frequency in hz"), ("H", "On-time duration in ms"),
          ("H", "Off-time duration in ms")],
    164: [("B", "Volume (0-100%)")],
    165: [("id", "Parent Object ID"), ("id", "Child Object ID"), ("shift", "Change X"), ("shift", "Change Y")],
    166: [_ID, *_SIZE],
    167: [_ID, ("color", "Color")],
    168: [_ID, ("zero", ""), ("I", "New Value")],
    169: [_ID, ("H", "New Width"), ("H", "New Height"), ("B", "Line Direction")],
    170: [_ID, ("color", "Color"), ("B", "Size"), ("B", "Type"), ("B", "Style")],
    171: [_ID, ("color", "Color"), ("B", "Width"), ("H", "Line Art")],
    172: [_ID, ("B", "Type"), ("color", "Color"), ("id", "Pattern")],
    173: [("id", "Workingset"), ("id", "New active Mask")],
    174: [("B", "Type"), ("id", "Mask ID"), ("id", "New Soft Key Mask")],
    175: [_ID, ("B", "Attribute ID"), ("I", "New Value")],
    176: [("id", "Mask ID"), ("B", "Priority")],
    177: [_ID, ("B", "List Index"), ("id", "New Object ID")],
    179: [_ID, ("len", "New Value"), ("text", "New Value")],
    180: [("id", "Parent Object ID"), ("id", "Child Object ID"), ("h", "New X"), ("h", "New Y")],
    181: [_ID, ("id", "StringVariable"), ("B", "FontType"), ("id", "Graphic Representation")],
    182: [_ID, ("B", "Point Index"), ("h", "Change X"), ("h", "Change Y")],
    183: [_ID, ("H", "Change Width"), ("H", "Change Height")],
    185: [_ID, ("B", "Attribut ID")],
    186: [("id", "Color Map or Palette ID")],
    188: [_ID],
    189: [("B", "Lock"), ("id", "Data Mask ID"), ("H", "Lock timeout")],
    190: [("B", "Object ID")],
}
# Unterkommandos von 184 (Graphics Context)
GRAPHICS = {
    0: [("h", "X"), ("h", "Y")],
    1: [("h", "X Offset"), ("h", "Y Offset")],
    2: [("color", "Color")],
    3: [("color", "Color")],
    4: [("id", "Line Object ID")],
    5: [("id", "Fill Object ID")],
    6: [("id", "Font Object ID")],
    7: _SIZE,
    8: _TO_CURSOR,
    9: _TO_CURSOR,
    10: _SIZE,
    11: _SIZE,
    12: [("points", "Points")],
    13: [("B", "Transparent"), ("len", "Text"), ("text", "Text")],
    14: [("h", "X offset"), ("h", "Y offset")],
    15: [("f", "Zoom")],
    16: [("h", "X offset"), ("h", "Y offset"), ("f", "Zoom")],
    17: _SIZE,
    18: [("id", "Draw Object ID")],
    19: [("id", "PictureObject ID")],
    20: [("id", "PictureObject ID")],
}


class Unsupported(ValueError):
    """Klasse oder Einstellung, die der Generator noch nicht beherrscht."""


def _int(value: float) -> int:
    return math.floor(value + 0.5)


def half_angle(degrees: float) -> int:
    """Winkel des Projekts als Wert im Pool, 0 bis 180. 360 bleibt 180 und wird nicht 0."""
    half = int(degrees / 2)
    while half < 0:
        half += 180
    while half > 180:
        half -= 180
    return half


def _bits(*flags) -> int:
    return sum(1 << i for i, on in enumerate(flags) if on)


def _ref(value: str) -> int:
    number = int(value or -1)
    return NULL if number < 0 else number


def _text(value: str) -> str:
    return base64.b64decode(value).decode("utf-16le").split("\0")[0]


class Generator:
    def __init__(self, project: Project, language: str | None = None):
        """language: Kuerzel der Sprache fuer Texte aus Ressourcen, sonst gilt die Standardsprache."""
        self.project = project
        self.code = language or project.resources.default
        self.lost: list[tuple[int, str]] | None = None  # als Liste: fehlende Zeichen sammeln statt abzubrechen
        self.objects = project.objects
        self.warnings: list[str] = []
        self.vt4 = project.platform >= 9  # siehe project.PLATFORMS

    # --- Hilfen ---------------------------------------------------------
    def _linked(self, src: Source, *classes: str) -> int:
        for ref in src.refs:
            if ref in self.objects and self.objects[ref].cls in classes:
                return ref
        return NULL

    def _font(self, src: Source) -> int:
        font = self._linked(src, "CFontStyle")
        if font == NULL:
            raise ValueError(tr("{name} ({id}): keine Schrift zugewiesen", name=src.name, id=src.id))
        return font

    @staticmethod
    def _number(src: Source) -> int:
        """Startwert des Objekts selbst, auch wenn eine Variable zugewiesen ist."""
        match = re.match(r"\s*-?\d+", _text(src.props["Value"]))
        return int(match.group()) & 0xFFFFFFFF if match else 0

    def _resource(self, src: Source) -> str | None:
        """Wert aus der Ressource in der gewaehlten Sprache, ohne Ressource None."""
        if not src.resource:
            return None
        resources = self.project.resources
        value, default = (resources.value(src.resource, code) for code in (self.code, resources.default))
        if value is None or not value and default:
            missing = tr("{name} ({id}): Uebersetzung fehlt, {key}", name=src.name, id=src.id, key=src.resource)
            if missing not in self.warnings:  # eine Schrift wird fuer jeden ihrer Texte gefragt
                self.warnings.append(missing)
        return (default if value is None else value) or ""

    def _charset(self, font: Source) -> int:
        name = self._resource(font)
        if name and name not in CHARSETS:
            raise Unsupported(tr("Zeichensatz {name}", name=name))
        return CHARSETS[name] if name else int(font.num("ISOFontType"))

    def _string(self, src: Source, *fonts: int) -> bytes:
        """Text in dem Zeichensatz, in dem ihn die Schrift zeigt."""
        text = self._resource(src)
        text = _text(src.props["Value"]) if text is None else re.sub("\r?\n", "\r\n", text)  # nicht "Text"
        found = []
        for kind in dict.fromkeys(self._charset(self.objects[font]) for font in fonts if font in self.objects) or [0]:
            codec = CODECS.get(kind, "latin-1")
            try:
                found.append(text.encode(codec))
            except UnicodeEncodeError as err:
                lost = (tr("Das Zeichen \"{char}\" in \"{text}\" gibt es im Zeichensatz {kind} ({codec}) der Schrift nicht",
                                    char=text[err.start], text=text, kind=kind, codec=codec))
                if self.lost is None:
                    raise ValueError(lost) from None
                self.lost.append((src.id, lost))
                found.append(text.encode(codec, "replace"))
        if len(set(found)) > 1:
            self.warnings.append(tr("{name} ({id}): Der Text steht in Feldern mit verschiedenen Zeichensaetzen, einer davon zeigt ihn falsch",
                                    name=src.name, id=src.id))
        return found[0]

    def _own_text(self, src: Source, variable: int) -> bytes:
        """Mit zugewiesener Variable bleibt der eigene Text leer."""
        return b"" if variable != NULL else self._string(src, self._font(src))

    def _justification(self, src: Source) -> int:
        """Vertikale Ausrichtung (Bits 2-3) gibt es erst ab VT4."""
        vertical = {4: 1, 8: 2}.get(int(src.props["AlignV"]), 0) if self.vt4 else 0
        return int(src.props["AlignH"]) | vertical << 2

    @staticmethod
    def _points(src: Source) -> list:
        return [(float(x), float(y)) for x, y in re.findall(r"\(([^,()]+),([^,()]+)\)", src.props["Points"])]

    @staticmethod
    def _angles(src: Source) -> dict:
        """In 2-Grad-Schritten gegen den Uhrzeigersinn ab rechts. Das Projekt zaehlt auch unter 0 und ueber 360 weiter."""
        return dict(start=half_angle(src.num("StartAngle")), end=half_angle(src.num("EndAngle")))

    @staticmethod
    def _target(src: Source) -> int:
        targets = [c.target for c in src.children] + src.refs
        return targets[0] if targets else NULL

    @staticmethod
    def _children(src: Source) -> list:
        return [(c.target, _int(c.x), _int(c.y)) for c in src.children]

    @staticmethod
    def _size(src: Source) -> dict:
        return {"width": _int(src.num("Width")), "height": _int(src.num("Height"))}

    # --- Klassen --------------------------------------------------------
    def CWorkingSet(self, s):
        return 0, dict(background=color_index(int(s.mask["BackColor"])), selectable=int(s.mask["Selectable"]),
                       active_mask=_ref(s.mask["ActiveMask"]), children=self._children(s),
                       languages=[(x.encode("ascii"),) for x in s.mask["Languages"].split(";") if x])

    def CDataMask(self, s):
        return 1, dict(background=color_index(int(s.mask["BackColor"])),
                       soft_key_mask=_ref(s.mask["SoftKeyMask"]), children=self._children(s))

    def CGroup(self, s):
        return 3, dict(**self._size(s), hidden=int(s.flag("Hidden")), children=self._children(s))

    def CInputNumber(self, s):
        var = self._linked(s, "CNumberVariable")
        return 9, dict(
            **self._size(s), background=color_index(int(s.props["BackColor"])), font=self._font(s),
            options=_bits(int(s.props["BackMode"]) != 2, s.flag("LeadingZeros"), s.flag("ZeroAsBlank"), s.flag("Truncate")),
            variable=var, value=self._number(s), min=int(s.num("MinValue")), max=int(s.num("MaxValue")),
            offset=int(s.num("Offset")), scale=s.num("Scale"), decimals=int(s.num("NoOfDecimals")),
            format=int(s.num("FormatType")), justification=self._justification(s),
            options2=_bits(s.flag("Enabled"), s.flag("RealTimeDataInput")))

    def COutputText(self, s):
        var = self._linked(s, "CStringVariable")
        return 11, dict(
            **self._size(s), background=color_index(int(s.props["BkColor"])), font=self._font(s),
            options=_bits(s.flag("Transparent"), s.flag("WordBreak"), s.flag("WrapOnHyphen")),
            variable=var, justification=self._justification(s), text=self._own_text(s, var))

    def CPolygon(self, s):
        points = [(_int(x), _int(y)) for x, y in self._points(s)]
        line = self._linked(s, "CLineStyle")
        pen = int(self.objects[line].num("Width")) if line != NULL else 0
        return 16, dict(width=max(x for x, _ in points) + pen, height=max(y for _, y in points) + pen,
                        line=line, fill=self._linked(s, "CFillStyle"),
                        kind=2, points=points)

    def CRectangle(self, s):
        if "Bargraph.Type" not in s.props:
            return 14, dict(line=self._linked(s, "CLineStyle"), **self._size(s),
                            suppression=int(s.props["LineSupression"], 2), fill=self._linked(s, "CFillStyle"))
        bar = lambda key: s.props[f"Bargraph.{key}"]  # noqa: E731
        kind = int(bar("Type"))
        options = _bits(int(bar("ShowBorder")), int(bar("ShowTargetLine")), int(bar("ShowTicks")),
                        int(bar("FillType")) != 0, kind in (3, 4), kind in (1, 3))
        return 18, dict(
            **self._size(s), color=color_index(int(bar("Color"))), target_color=color_index(int(bar("TargetLineColor"))),
            options=options, ticks=int(bar("NoOfTicks")), min=int(bar("Min")), max=int(bar("Max")),
            variable=_ref(bar("PosValVariableObjectID")), value=int(float(bar("PosVal"))),
            target_variable=_ref(bar("TargetValVariableObjectID")), target_value=int(float(bar("TargetVal"))))

    def CAlarmMask(self, s):
        return 2, dict(background=color_index(int(s.mask["BackColor"])), soft_key_mask=_ref(s.mask["SoftKeyMask"]),
                       priority=int(s.mask["AlarmPriority"]), acoustic=int(s.mask["AcusticSignal"]),
                       children=self._children(s))

    def CWindowMask(self, s):
        window_type = int(s.mask["WindowType"])
        refs = [(_ref(s.mask[f"WindowRefObjectID{i + 1}"]),) for i in range(WINDOW_REFS.get(window_type, 0))]
        # Freie Fenster: 1 = 1x1, 2 = 2x1, 3 = 1x2 ... 12 = 2x6 Zellen. Typ 1 bis 9 sind immer 1x1, 10 bis 18 immer 2x1
        cells = int(s.mask["CellFormat"]) if not window_type else 1 if window_type < 10 else 2
        return 34, dict(
            columns=2 - cells % 2, rows=(cells + 1) // 2, window_type=window_type, background=color_index(int(s.mask["BackColor"])),
            options=_bits(int(s.mask["Available"]), int(s.mask["Transparent"])), name=_ref(s.mask["WindowNameObjectID"]),
            title=_ref(s.mask["WindowTitleObjectID"]), icon=_ref(s.mask["WindowIconObjectID"]), refs=refs,
            children=self._children(s))

    def CKeyGroup(self, s):
        return 35, dict(options=_bits(int(s.mask["Available"]), int(s.mask["Transparent"])),
                        name=_ref(s.mask["KeyGroupNameObjectID"]), icon=_ref(s.mask.get("KeyGroupIconObjectID", "")),
                        children=[(c.target,) for c in s.children])

    def CSoftKeyMask(self, s):
        return 4, dict(background=color_index(int(s.mask["BackColor"])), children=[(c.target,) for c in s.children])

    def CSoftKey(self, s):
        return 5, dict(background=color_index(int(s.props["BackColor"])), key_code=int(s.num("KeyCode")),
                       children=self._children(s))

    def CButton(self, s):
        border = 4  # Projekt zaehlt ab Aussenkante, Pool ab Innenkante, auch bei NoBorder
        return 6, dict(**self._size(s), background=color_index(int(s.props["BackColor"])),
                       border=color_index(int(s.props["BorderColor"])), key_code=int(s.num("KeyCode")),
                       options=_bits(s.flag("Latchable"), s.flag("Latchable") and s.flag("Latched"), s.flag("SuppressBorder"),
                                     s.flag("TransparentBackground"), not s.flag("Enabled"), s.flag("NoBorder")),
                       children=[(c.target, _int(c.x - border), _int(c.y - border)) for c in s.children])

    def CInputText(self, s):
        var = self._linked(s, "CStringVariable")
        return 8, dict(
            **self._size(s), background=color_index(int(s.props["BackColor"])), font=self._font(s),
            input_attributes=self._linked(s, "CInputAttribute", "CExtendedInputAttribute"),
            options=_bits(int(s.props["BackMode"]) != 2, s.flag("Wordbreak"), s.flag("WrapOnHyphen")),
            variable=var, justification=self._justification(s),
            text=self._own_text(s, var), enabled=int(s.flag("Enabled")))

    def CInputList(self, s):
        return 10, dict(**self._size(s), variable=self._linked(s, "CNumberVariable"), value=int(s.num("ListIndex")),
                        options=_bits(s.flag("Enabled"), s.flag("RealTimeDataInput")),
                        items=[(c.target,) for c in s.children])

    def CCheckBox(self, s):
        side = min(s.num(key) for key in ("Width", "Height") if key in s.props)  # im Pool immer quadratisch
        return 7, dict(background=color_index(int(s.props["BackColor"])), width=_int(side),
                       foreground=self._font(s), variable=self._linked(s, "CNumberVariable"),
                       value=int(s.flag("checked")), enabled=int(s.flag("Enabled")))

    def COutputNumber(self, s):
        return 12, dict(
            **self._size(s), background=color_index(int(s.props["BkColor"])), font=self._font(s),
            options=_bits(s.flag("Transparent"), s.flag("LeadingZeros"), s.flag("ZeroAsBlank"), s.flag("Truncate")),
            variable=self._linked(s, "CNumberVariable"), value=self._number(s), offset=int(s.num("Offset")),
            scale=s.num("Scale"), decimals=int(s.num("NoOfDecimals")), format=int(s.num("FormatType")),
            justification=self._justification(s))

    def CLine(self, s):
        (x1, y1), (x2, y2) = self._points(s)
        return 13, dict(line=self._linked(s, "CLineStyle"), width=_int(abs(x2 - x1)), height=_int(abs(y2 - y1)),
                        direction=int((x2 - x1) * (y2 - y1) < 0))

    def CEllipse(self, s):
        return 15, dict(line=self._linked(s, "CLineStyle"), **self._size(s), kind={2: 3, 3: 2}.get(int(s.num("Type")), int(s.num("Type"))), **self._angles(s),
                        fill=self._linked(s, "CFillStyle"))

    def CMeter(self, s):
        return 17, dict(
            width=_int(s.num("Width")), needle=color_index(int(s.props["NeedleColor"])),
            border=color_index(int(s.props["BorderColor"])), arc=color_index(int(s.props["ArcAndTickColor"])),
            options=_bits(*(s.flag(k) for k in ("DrawArc", "DrawBorder", "DrawTicks", "DeflectionDirection"))),
            ticks=int(s.num("NoOfTicks")), **self._angles(s), min=int(s.num("MinValue")), max=int(s.num("MaxValue")),
            variable=self._linked(s, "CNumberVariable"), value=int(s.num("Value")))  # nicht "NeedlePos"

    def CArc(self, s):
        return 19, dict(
            **self._size(s), color=color_index(int(s.props["Bargraph.Color"])),
            target_color=color_index(int(s.props["TargetLineColor"])),
            options=_bits(s.flag("ShowBorder"), s.flag("ShowTargetLine"), False, int(s.props["Bargraph.FillType"]) != 0,
                          int(s.props["Bargraph.Type"]) == 7), **self._angles(s),
            bar_width=int(s.num("ArcWidth")) // 2, min=int(s.num("Min")), max=int(s.num("Max")),
            variable=_ref(s.props["PosValVariableObjectID"]), value=int(s.num("PosVal")),
            target_variable=_ref(s.props["TargetValVariableObjectID"]), target_value=int(s.num("TargetVal")))

    def CImage(self, s):
        path = self.project.path(self._resource(s) or s.props["Path"])
        bits, packed, fresh = int(s.num("BitPerPixel")), s.flag("Encoding"), self.project.files.get(path)
        if fresh is None and not path.is_file():
            raise ValueError(tr("Bilddatei fehlt: {path}", path=path))
        width, height, data, colors = encode_bytes(fresh, bits, packed) if fresh else encode(path, bits, packed)
        if colors > 256:
            self.warnings.append(tr("{name} ({id}): Bild hat {colors} Farben. Ab 257 Farben koennen einzelne Farbtoene leicht abweichen",
                                    name=s.name, id=s.id, colors=colors))
        return 20, dict(width=_int(s.num("Width")), actual_width=width, actual_height=height,
                        format={1: 0, 4: 1, 8: 2}[bits],
                        options=_bits(s.flag("Transparency"), s.flag("IsFlashing"), packed),
                        transparency=color_index(int(s.props["TransColor"]), 232), data=data)

    def CStringVariable(self, s):
        fonts = [self._font(user) for user in self.objects.values() if user.cls in ("COutputText", "CInputText") and s.id in user.refs]
        return 22, dict(text=self._string(s, *fonts))

    def CPointer(self, s):
        return 27, dict(target=self._target(s))

    def CMacro(self, s):
        return 28, dict(data=b"".join(self._command(*c) for c in s.commands))

    @staticmethod
    def _command(command: int, sub: int, params: dict) -> bytes:
        """Ein Kommando: Felder laut Tabelle, mit FF auf mindestens 8 Bytes aufgefuellt."""
        def number(key):
            value = {"True": "1", "False": "0"}.get(params[key], params[key])
            return int(re.split(" - |:", value)[0])  # auch "1000 - DataMask_1000" und "1:bottom left -> top right"

        def field(kind, key):
            if kind == "text":
                return params[key].encode("latin-1")
            if kind == "len":
                return struct.pack("<H" if command == 179 else "<B", len(params[key].encode("latin-1")))
            if kind == "points":
                points = [(int(x), int(y)) for x, y in re.findall(r"\((-?\d+),(-?\d+)\)", params[key])]
                return struct.pack("<B", len(points)) + b"".join(struct.pack("<hh", *p) for p in points)
            if kind == "f":
                return struct.pack("<f", float(params[key]))
            value = number(key)
            if kind == "color":
                return struct.pack("<B", color_index(value))
            if kind == "id":
                return struct.pack("<H", NULL if value < 0 else value)
            if kind == "shift":    # relative Bewegung, 127 = keine
                return struct.pack("<B", value + 127)
            if kind == "I":
                value &= 0xFFFFFFFF
            return struct.pack("<" + kind, value)

        table = GRAPHICS.get(sub) if command == 184 else COMMANDS.get(command)
        if table is None:
            raise Unsupported(tr("Makro-Kommando {command}", command=command) + (f"/{sub}" if command == 184 else ""))
        data = struct.pack("<B", command)
        if command == 184:
            data += field("id", "Object ID") + struct.pack("<B", sub)
        for kind, key in table:
            data += b"\0" if kind == "zero" else field(kind, key)
        return data.ljust(8, b"\xff")

    def CInputAttribute(self, s):
        return 26, dict(validation=int(s.num("ValidationType")), text=_text(s.props["ValidationString"]).encode("latin-1"))

    def CExtendedInputAttribute(self, s):
        return 38, dict(validation=int(s.num("ValidationType")), planes=s.planes)

    def CGraphicsContext(self, s):
        zoom = s.num("ViewPortZoom")  # 0 -> 1, 2 -> 3, 5 -> 6, -1 -> 1/2, -3 -> 1/4
        return 36, dict(
            **self._size(s), viewport_x=int(s.num("ViewPortX")), viewport_y=int(s.num("ViewPortY")), canvas_width=int(s.num("CanvasWidth")),
            canvas_height=int(s.num("CanvasHeight")), zoom=zoom + 1 if zoom >= 0 else 1 / (1 - zoom),
            cursor_x=int(s.num("GraphicsCursorX")), cursor_y=int(s.num("GraphicsCursorY")),
            foreground=color_index(int(s.props["ForeColor"])), background=color_index(int(s.props["BackColor"])),
            font=self._linked(s, "CFontStyle"), line=self._linked(s, "CLineStyle"), fill=self._linked(s, "CFillStyle"),
            format=int(s.num("Format")), options=_bits(s.flag("Transparent"), s.flag("UseColors")),
            transparency=color_index(int(s.props["TransparentColor"])))

    def COutputList(self, s):
        return 37, dict(**self._size(s), variable=self._linked(s, "CNumberVariable"), value=int(s.num("ListIndex")),
                        items=[(c.target,) for c in s.children])

    def CColorMap(self, s):
        sheet = {"256": "256Colors", "16": "16Colors", "2": "MonoChrome"}.get(s.props["ColorType"])
        if sheet is None:
            raise Unsupported(tr("Colour Map mit ColorType {colortype}", colortype=s.props['ColorType']))
        colors = s.props[sheet].split("|")
        return 39, dict(colors=bytes(nearest(tuple(bytes.fromhex(c[1:]))) for c in colors))

    def CObjectLabelReferenceList(self, s):
        return 40, dict(labels=[(int(x["ObjectID"]), _ref(x["StringVariableObjectID"]), int(x["FontType"]),
                                 _ref(x["GraphicsReferenceObjectID"])) for x in s.labels])

    @staticmethod
    def _name(value: str) -> bytes:
        name = value.encode("latin-1")
        if len(name) != 8:
            raise Unsupported(tr("NAME mit {count} statt 8 Zeichen", count=len(name)))
        return name

    def CExternalObjectDefinition(self, s):
        return 41, dict(options=int(s.flag("Enable")), name=self._name(s.props["ExternalWSName"]),
                        children=[(int(x),) for x in s.props["ObjectIDList"].split(";") if x])

    def CExternalReferenceName(self, s):
        return 42, dict(options=int(s.flag("Enable")), name=self._name(s.props["NameID"]))

    def CExternalObjectPointer(self, s):
        return 43, dict(default=_ref(s.props["DefaultObjectID"]), reference=_ref(s.props["ExternalReferenceNameID"]),
                        target=_ref(s.props["ExternalObjectID"]))

    def CAnimation(self, s):
        return 44, dict(
            **self._size(s), interval=int(s.num("RefreshInterval")), value=int(s.num("IndexShown")),
            enabled=int(s.flag("Enabled")), first=int(s.num("IndexFirstChild")), last=int(s.num("IndexLastChild")),
            default=int(s.num("IndexDefaultChild")),
            options=int(s.flag("SequenceType")) | int(s.num("DisableBehaviour")) << 1, children=self._children(s))

    def CColorPalette(self, s):  # Projekt: #AARRGGBB, Pool: B, G, R, A
        return 45, dict(options=0, colors=[(bytes.fromhex(c[1:])[::-1],) for c in s.props["Colors"].split("|")])

    def CGraphicData(self, s):
        path = self.project.path(s.props["Path"])
        fresh = self.project.files.get(path)
        if fresh is None and not path.is_file():
            raise ValueError(tr("Bilddatei fehlt: {path}", path=path))
        data, proven = repack(path, fresh)
        if not proven:
            self.warnings.append(tr("{name} ({id}): PNG ist nicht 8 Bit RGBA und wird unveraendert uebernommen", name=s.name, id=s.id))
        return 46, dict(format=0, data=data)

    def CWorkingSetSpecialControls(self, s):
        return 47, dict(colour_map=_ref(s.props["ColorMap"]), colour_palette=_ref(s.props["ColorPalette"]),
                        locales=[(x.replace("-", "").encode("ascii"),) for x in s.props["Languages"].split(";") if x])

    def CScaledGraphic(self, s):
        scale = int(s.num("ScalingType")) | int(s.num("Horizontal")) << 3 | int(s.num("Vertical")) << 5
        return 48, dict(**self._size(s), scale=scale, options=int(s.flag("Flashing")), value=self._target(s))

    def _aux(self, s, kind):
        """AUX-N (Typ 31 und 32, ab VT3) oder AUX-O (Typ 29 und 30, VT2). Das legt die ISO-Version am Objekt fest."""
        version = s.props.get("ISO-Version", "ISO_2010")
        if version in ("ISO_2001", "ISO_2004"):
            old = dict(background=color_index(int(s.props["BackColor"])), function=int(s.num("FunctionType")), children=self._children(s))
            return kind - 2, old | ({"input": int(s.num("InputID"))} if kind == 32 else {})
        if version not in ("ISO_2009", "ISO_2010"):
            raise Unsupported(tr("Aux-Objekt nach {version}", version=version))
        return kind, dict(background=color_index(int(s.props["BackColor"])), children=self._children(s),
                    function=int(s.num("FunctionType2")) | s.flag("CriticalControl") << 5
                    | ("AssignmentLock" in s.props and s.flag("AssignmentLock")) << 6 | s.flag("SingleAssignment") << 7)

    def CAuxFunction(self, s):
        return self._aux(s, 31)

    def CAuxInput(self, s):
        return self._aux(s, 32)

    def CAuxPointer(self, s):
        return 33, dict(kind=int(s.num("PointerType")), target=self._target(s))

    def CNumberVariable(self, s):
        return 21, dict(value=int(s.num("Value")))

    def CFontStyle(self, s):
        size = (int(s.num("Width")), int(s.num("Height")))
        if size not in FONT_SIZES:
            raise ValueError(tr("{name} ({id}): Schriftgroesse {size}x{size2} gibt es nicht", name=s.name, id=s.id, size=size[0], size2=size[1]))
        proportional = self.vt4 and s.flag("Proportional")  # dann zaehlt die Hoehe in Pixeln (Table B.46)
        return 23, dict(color=color_index(int(s.props["Color"])), size=size[1] if proportional else FONT_SIZES.index(size),
                        type=self._charset(s),
                        style=_bits(s.num("Weight") > 400, *(s.flag(k) for k in (
                            "Strikeout", "Underline", "Italic", "Inverted", "FlashInverted", "FlashHidden", "Proportional"))))

    def CLineStyle(self, s):
        style = int(s.num("Style"))
        if style != 7 and style not in LINE_ART:
            raise Unsupported(tr("Linienart {style}", style=style))
        return 24, dict(color=color_index(int(s.props["Color"])), width=int(s.num("Width")),
                        art=int(s.props["LineArtBits"], 2) if style == 7 else LINE_ART[style])

    def CFillStyle(self, s):
        # Es gilt BackColor, ForeColor hat in den Projekten immer denselben Wert
        return 25, dict(type=int(s.num("FillType")), color=color_index(int(s.props["BackColor"])),
                        pattern=_ref(s.props["FillPatternObjectID"]))

    # --- Ablauf ---------------------------------------------------------
    def convert(self, src: Source) -> VTObject:
        handler = getattr(self, src.cls, None)
        if handler is None:
            raise Unsupported(src.cls)
        kind, values = handler(src)
        if not self.vt4:  # Bits, die es erst ab VT4 gibt, sind bis VT3 reserviert und bleiben 0
            for key in ("options", "options2", "style"):
                allowed = RANGES.get(kind, {}).get(key)
                if allowed and isinstance(allowed[0], tuple):
                    values[key] &= allowed[1][1]
        # Alle Makros in der Reihenfolge des Projekts, das VT fuehrt sie so aus (4.6.22.1).
        values["macros"] = macros = []
        for event, macro in src.events:
            if macro <= 255:
                macros.append((event, macro))
            elif self.project.platform >= 14:  # erweiterte Referenz ab VT5 (4.6.22.3)
                macros += [(255, macro & 255), (event, macro >> 8)]
            else:
                raise ValueError(tr("Makro {macro} am Ereignis {event}: IDs ueber 255 gibt es erst ab VT-Version 5", macro=macro, event=event))
        if len(macros) > 255:
            raise ValueError(tr("{count} Makro-Eintraege, erlaubt sind 255", count=len(macros)))
        return VTObject(src.id, kind, values)

    def check(self) -> list[str]:
        errors = list(self.project.resources.problems)
        sets = [s for s in self.objects.values() if s.cls == "CWorkingSet"]
        if len(sets) != 1:
            errors.append(tr("Genau ein Working Set erwartet, gefunden: {count}", count=len(sets)))
        errors += [tr("{name} ({id}): Working Set braucht mindestens ein Objekt", name=s.name, id=s.id) for s in sets if not s.children]
        for s in self.objects.values():
            for ref in [*s.refs, *(c.target for c in s.children)]:
                if ref not in self.objects:
                    errors.append(tr("{name} ({id}): verweist auf fehlendes Objekt {ref}", name=s.name, id=s.id, ref=ref))
        return errors

    def build(self) -> tuple[list[VTObject], list[str]]:
        pool, errors = [], self.check()
        for oid in sorted(self.objects):
            src = self.objects[oid]
            try:
                pool.append(self.convert(src))
            except Unsupported as err:
                errors.append(tr("{name} ({oid}): noch nicht unterstuetzt: {err}", name=src.name, oid=oid, err=err))
            except (ValueError, KeyError) as err:
                errors.append(f"{src.name} ({oid}): {err}")
        return pool, errors
