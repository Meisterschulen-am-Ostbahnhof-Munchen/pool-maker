"""Lesen und Schreiben binaerer VT Object Pools (.iop).

Jeder Objekttyp ist eine Liste von Feldern. Zaehler und Laengen werden beim
Schreiben aus dem Inhalt neu berechnet und nie aus der Vorlage uebernommen.

Feldarten:
    B H I i h f      Zahl (struct, Little Endian)
    #B:x #H:x #I:x   Anzahl der Elemente von Feld x
    *xy              Kindobjekte (ID, x, y)
    *id              Objekt-IDs
    *macro           Makro-Referenzen (Ereignis, Makro)
    *point           Punkte (x, y)
    *lang            Sprachkuerzel, 2 Zeichen
    *bytes           Rohdaten
    *label           Objekt, String Variable, Schriftart, Grafik
    *argb            Farbe als Bytes B, G, R, A
    *locale          Sprache und Land, 4 Zeichen
    *plane           Unicode-Ebene mit Liste von Zeichenbereichen
    ~H               Anzahl der Bytes, die im Objekt noch folgen

TYPES beschreibt die Form nach ISO 11783-6. Mit layouts geben parse und serialize
eine andere Feldtabelle vor, im Programm selbst wird das nicht benutzt.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .language import tr

ITEMS = {"xy": "<Hhh", "id": "<H", "macro": "<BB", "point": "<HH", "lang": "<2s",
         "label": "<HHBH", "argb": "<4s", "locale": "<4s"}


def _layout(text: str) -> list[tuple[str, str]]:
    return [tuple(part.split("=")) for part in text.split()]


_OBJ = "n_obj=#B:children n_mac=#B:macros"
_OBJ_DATA = "children=*xy macros=*macro"
_MAC = "n_mac=#B:macros macros=*macro"

TYPES: dict[int, tuple[str, list[tuple[str, str]]]] = {
    num: (name, _layout(text)) for num, name, text in [
        (0, "WorkingSet", f"background=B selectable=B active_mask=H {_OBJ} n_lang=#B:languages {_OBJ_DATA} languages=*lang"),
        (1, "DataMask", f"background=B soft_key_mask=H {_OBJ} {_OBJ_DATA}"),
        (2, "AlarmMask", f"background=B soft_key_mask=H priority=B acoustic=B {_OBJ} {_OBJ_DATA}"),
        (3, "Container", f"width=H height=H hidden=B {_OBJ} {_OBJ_DATA}"),
        (4, "SoftKeyMask", f"background=B {_OBJ} children=*id macros=*macro"),
        (5, "Key", f"background=B key_code=B {_OBJ} {_OBJ_DATA}"),
        (6, "Button", f"width=H height=H background=B border=B key_code=B options=B {_OBJ} {_OBJ_DATA}"),
        (7, "InputBoolean", f"background=B width=H foreground=H variable=H value=B enabled=B {_MAC}"),
        (8, "InputString", f"width=H height=H background=B font=H input_attributes=H options=B variable=H justification=B n_text=#B:text text=*bytes enabled=B {_MAC}"),
        (9, "InputNumber", f"width=H height=H background=B font=H options=B variable=H value=I min=I max=I offset=i scale=f decimals=B format=B justification=B options2=B {_MAC}"),
        (10, "InputList", "width=H height=H variable=H value=B n_items=#B:items options=B n_mac=#B:macros items=*id macros=*macro"),
        (11, "OutputString", f"width=H height=H background=B font=H options=B variable=H justification=B n_text=#H:text text=*bytes {_MAC}"),
        (12, "OutputNumber", f"width=H height=H background=B font=H options=B variable=H value=I offset=i scale=f decimals=B format=B justification=B {_MAC}"),
        (13, "Line", f"line=H width=H height=H direction=B {_MAC}"),
        (14, "Rectangle", f"line=H width=H height=H suppression=B fill=H {_MAC}"),
        (15, "Ellipse", f"line=H width=H height=H kind=B start=B end=B fill=H {_MAC}"),
        (16, "Polygon", "width=H height=H line=H fill=H kind=B n_points=#B:points n_mac=#B:macros points=*point macros=*macro"),
        (17, "Meter", f"width=H needle=B border=B arc=B options=B ticks=B start=B end=B min=H max=H variable=H value=H {_MAC}"),
        (18, "LinearBargraph", f"width=H height=H color=B target_color=B options=B ticks=B min=H max=H variable=H value=H target_variable=H target_value=H {_MAC}"),
        (19, "ArchedBargraph", f"width=H height=H color=B target_color=B options=B start=B end=B bar_width=H min=H max=H variable=H value=H target_variable=H target_value=H {_MAC}"),
        (20, "PictureGraphic", "width=H actual_width=H actual_height=H format=B options=B transparency=B n_data=#I:data n_mac=#B:macros data=*bytes macros=*macro"),
        (21, "NumberVariable", "value=I"),
        (22, "StringVariable", "n_text=#H:text text=*bytes"),
        (23, "FontAttributes", f"color=B size=B type=B style=B {_MAC}"),
        (24, "LineAttributes", f"color=B width=B art=H {_MAC}"),
        (25, "FillAttributes", f"type=B color=B pattern=H {_MAC}"),
        (26, "InputAttributes", f"validation=B n_text=#B:text text=*bytes {_MAC}"),
        (27, "ObjectPointer", "target=H"),
        (28, "Macro", "n_data=#H:data data=*bytes"),
        (29, "AuxFunction1", "background=B function=B n_obj=#B:children children=*xy"),
        (30, "AuxInput1", "background=B function=B input=B n_obj=#B:children children=*xy"),
        (31, "AuxFunction2", "background=B function=B n_obj=#B:children children=*xy"),
        (32, "AuxInput2", "background=B function=B n_obj=#B:children children=*xy"),
        (33, "AuxObjectPointer", "kind=B target=H"),
        (34, "WindowMask", "columns=B rows=B window_type=B background=B options=B name=H title=H icon=H n_refs=#B:refs "
                           "n_obj=#B:children n_mac=#B:macros refs=*id children=*xy macros=*macro"),
        (35, "KeyGroup", "options=B name=H icon=H n_obj=#B:children n_mac=#B:macros children=*id macros=*macro"),
        (36, "GraphicsContext", "width=H height=H viewport_x=h viewport_y=h canvas_width=H canvas_height=H zoom=f "
                                "cursor_x=h cursor_y=h foreground=B background=B font=H line=H fill=H "
                                "format=B options=B transparency=B"),
        (37, "OutputList", "width=H height=H variable=H value=B n_items=#B:items n_mac=#B:macros items=*id macros=*macro"),
        (38, "ExtendedInputAttributes", "validation=B n_planes=#B:planes planes=*plane"),
        (39, "ColourMap", "n_colors=#H:colors colors=*bytes"),
        (40, "ObjectLabelReferenceList", "n_labels=#H:labels labels=*label"),
        (41, "ExternalObjectDefinition", "options=B name=8s n_obj=#B:children children=*id"),
        (42, "ExternalReferenceName", "options=B name=8s"),
        (43, "ExternalObjectPointer", "default=H reference=H target=H"),
        (44, "Animation", f"width=H height=H interval=H value=B enabled=B first=B last=B default=B options=B {_OBJ} {_OBJ_DATA}"),
        (45, "ColourPalette", "options=B n_colors=#H:colors colors=*argb"),
        (46, "GraphicData", "format=B n_data=#I:data data=*bytes"),
        (47, "WorkingSetSpecialControls", "n_bytes=~H colour_map=H colour_palette=H n_locales=#B:locales locales=*locale"),
        (48, "ScaledGraphic", f"width=H height=H scale=B options=B value=H {_MAC}"),
    ]
}

# Ab welcher VT-Version es einen Objekttyp gibt. Nicht genannt: ab Version 2.
SINCE = {**dict.fromkeys((31, 32, 33), 3), **dict.fromkeys(range(34, 41), 4),
         **dict.fromkeys(range(41, 45), 5), **dict.fromkeys(range(45, 49), 6)}


class PoolError(ValueError):
    pass


@dataclass
class VTObject:
    id: int
    type: int
    values: dict = field(default_factory=dict)

    @property
    def type_name(self) -> str:
        return TYPES[self.type][0]

    def __getitem__(self, key):
        return self.values[key]


def parse(data: bytes, layouts=TYPES) -> list[VTObject]:
    pos, pool = 0, []

    def take(fmt: str, what: str):
        nonlocal pos
        size = struct.calcsize(fmt)
        if pos + size > len(data):
            raise PoolError(tr("Dateiende in {what} bei Offset {pos}", what=what, pos=pos))
        value = struct.unpack_from(fmt, data, pos)
        pos += size
        return value

    while pos < len(data):
        start = pos
        oid, kind = take("<HB", "Objektkopf")
        if kind not in layouts:
            raise PoolError(tr("Unbekannter Objekttyp {kind} (ID {oid}) bei Offset {start}", kind=kind, oid=oid, start=start))
        name, layout = layouts[kind]
        where = f"{name} {oid}"
        obj, counts, end = VTObject(oid, kind), {}, None
        for key, spec in layout:
            if spec[0] == "#":
                size, target = spec[1:].split(":")
                counts[target] = take("<" + size, where)[0]
            elif spec[0] == "~":
                end = take("<" + spec[1:], where)[0] + pos
            elif spec == "*bytes":
                obj.values[key] = take(f"<{counts[key]}s", where)[0]
            elif spec == "*plane":
                obj.values[key] = planes = []
                for _ in range(counts[key]):
                    number, n = take("<BB", where)
                    planes.append((number, [take("<HH", where) for _ in range(n)]))
            elif spec[0] == "*":
                obj.values[key] = [take(ITEMS[spec[1:]], where) for _ in range(counts[key])]
            else:
                obj.values[key] = take("<" + spec, where)[0]
        if end not in (None, pos):
            raise PoolError(tr("{where}: Laengenfeld passt nicht zum Inhalt", where=where))
        pool.append(obj)
    return pool


def serialize(pool: list[VTObject], layouts=TYPES) -> bytes:
    out = bytearray()
    for obj in pool:
        length_at = None
        out += struct.pack("<HB", obj.id, obj.type)
        for key, spec in layouts[obj.type][1]:
            if spec[0] == "#":
                size, target = spec[1:].split(":")
                out += struct.pack("<" + size, len(obj[target]))
            elif spec[0] == "~":
                length_at, length_fmt = len(out), "<" + spec[1:]
                out += bytes(struct.calcsize(length_fmt))
            elif spec == "*bytes":
                out += obj[key]
            elif spec == "*plane":
                for number, ranges in obj[key]:
                    out += struct.pack("<BB", number, len(ranges))
                    out += b"".join(struct.pack("<HH", *r) for r in ranges)
            elif spec[0] == "*":
                for item in obj[key]:
                    out += struct.pack(ITEMS[spec[1:]], *item)
            else:
                try:
                    out += struct.pack("<" + spec, obj[key])
                except struct.error as err:
                    raise PoolError(tr("{type_name} {id}: {key} = {obj!r} passt nicht ins Feld ({err})", type_name=obj.type_name, id=obj.id, key=key,
                                       obj=obj[key], err=err)) from err
        if length_at is not None:
            size = struct.calcsize(length_fmt)
            struct.pack_into(length_fmt, out, length_at, len(out) - length_at - size)
    return bytes(out)
