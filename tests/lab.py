"""Laborpool: ein gueltiger Pool mit einem Objekt jedes der 49 Typen."""
import copy
import struct
import zlib

from poolmaker.iop import VTObject
from poolmaker.validate import NULL, SINCE


def _png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0" * 5)) + chunk(b"IEND", b""))


def oid(kind):
    """Objekt-ID je Typ. Makros brauchen bis VT4 eine ID unter 256."""
    return 0 if kind == 0 else 28 if kind == 28 else 1000 + kind


def lab(vt=6):
    """Ein gueltiger Pool mit einem Objekt jedes Typs, den es in dieser VT-Version gibt."""
    s = dict(width=10, height=10)
    kid = [(oid(11), 0, 0)]
    none = dict(children=[], macros=[])
    text = dict(background=1, font=oid(23), options=0, variable=NULL, justification=0)
    values = {
        0: dict(background=1, selectable=1, active_mask=oid(1), children=kid, macros=[], languages=[]),
        1: dict(background=1, soft_key_mask=oid(4), **none),
        2: dict(background=1, soft_key_mask=oid(4), priority=0, acoustic=0, **none),
        3: dict(**s, hidden=0, **none),
        4: dict(background=1, **none),
        5: dict(background=1, key_code=1, **none),
        6: dict(**s, background=1, border=1, key_code=1, options=0, **none),
        7: dict(background=1, width=10, foreground=oid(23), variable=NULL, value=0, enabled=1, macros=[]),
        8: dict(**s, **text, input_attributes=NULL, text=b"", enabled=1, macros=[]),
        9: dict(**s, **text, value=0, min=0, max=1, offset=0, scale=1.0, decimals=0, format=0, options2=0, macros=[]),
        10: dict(**s, variable=NULL, value=0, items=[(oid(11),)], options=0, macros=[]),
        11: dict(**s, **text, text=b"", macros=[]),
        12: dict(**s, **text, value=0, offset=0, scale=1.0, decimals=0, format=0, macros=[]),
        13: dict(line=oid(24), **s, direction=0, macros=[]),
        14: dict(line=oid(24), **s, suppression=0, fill=NULL, macros=[]),
        15: dict(line=oid(24), **s, kind=0, start=0, end=0, fill=NULL, macros=[]),
        16: dict(**s, line=oid(24), fill=NULL, kind=0, points=[(0, 0), (1, 0), (1, 1)], macros=[]),
        17: dict(width=10, needle=1, border=1, arc=1, options=0, ticks=0, start=0, end=90, min=0, max=1, variable=NULL,
                 value=0, macros=[]),
        18: dict(**s, color=1, target_color=1, options=0, ticks=0, min=0, max=1, variable=NULL, value=0,
                 target_variable=NULL, target_value=0, macros=[]),
        19: dict(**s, color=1, target_color=1, options=0, start=0, end=90, bar_width=1, min=0, max=1, variable=NULL,
                 value=0, target_variable=NULL, target_value=0, macros=[]),
        20: dict(width=1, actual_width=1, actual_height=1, format=2, options=0, transparency=0, data=b"\1", macros=[]),
        21: dict(value=0),
        22: dict(text=b""),
        23: dict(color=1, size=0, type=0, style=0, macros=[]),
        24: dict(color=1, width=1, art=65535, macros=[]),
        25: dict(type=2, color=1, pattern=NULL, macros=[]),
        26: dict(validation=0, text=b"", macros=[]),
        27: dict(target=NULL),
        28: dict(data=struct.pack("<BHB4x", 160, oid(3), 1)[:4] + b"\xff" * 4),
        29: dict(background=1, function=0, children=kid),
        30: dict(background=1, function=0, input=1, children=kid),
        31: dict(background=1, function=0, children=kid),
        32: dict(background=1, function=0, children=kid),
        33: dict(kind=0, target=NULL),
        34: dict(columns=1, rows=1, window_type=0, background=1, options=1, name=oid(11), title=NULL, icon=NULL, refs=[],
                 **none),
        35: dict(options=1, name=oid(11), icon=NULL, children=[(oid(5),)], macros=[]),
        36: dict(**s, viewport_x=0, viewport_y=0, canvas_width=10, canvas_height=10, zoom=1.0, cursor_x=0, cursor_y=0,
                 foreground=1, background=1, font=NULL, line=NULL, fill=NULL, format=2, options=0, transparency=0),
        37: dict(**s, variable=NULL, value=0, items=[(oid(11),)], macros=[]),
        38: dict(validation=0, planes=[(0, [(32, 64)])]),
        39: dict(colors=bytes(range(256))),
        40: dict(labels=[(oid(11), NULL, 0, NULL)]),
        41: dict(options=0, name=b"\1" * 8, children=[(oid(11),)]),
        42: dict(options=0, name=b"\1" * 8),
        43: dict(default=NULL, reference=NULL, target=NULL),
        44: dict(**s, interval=100, value=0, enabled=0, first=0, last=0, default=0, options=0, children=kid, macros=[]),
        45: dict(options=0, colors=[(b"\0\0\0\xff",)]),
        46: dict(format=0, data=_png()),
        47: dict(colour_map=NULL, colour_palette=NULL, locales=[]),
        48: dict(**s, scale=0, options=0, value=NULL, macros=[]),
    }
    return [VTObject(oid(k), k, copy.deepcopy(v)) for k, v in values.items()
            if SINCE.get(k, 2) <= vt and not (vt > 2 and k in (29, 30))]  # AUX-O nur in VT2
