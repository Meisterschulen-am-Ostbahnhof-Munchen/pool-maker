"""Zeichnet Masken, Tasten und einzelne Objekte eines Pools als Bild.

Unabhaengig von der Oberflaeche. Die Darstellung ist eine Naeherung: Schrift und
Rahmen zeichnet jedes Terminal etwas anders. Gezeigt werden die Startwerte des
Pools. Was Makros oder das Steuergeraet spaeter aendern, ist hier nicht zu sehen.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageFont

from .iop import VTObject
from .language import tr
from .palette import PALETTE
from .terminal import FONTS

NULL = 65535
CODECS = {0: "latin-1", 1: "iso8859-15", 2: "iso8859-2", 4: "iso8859-4", 5: "iso8859-5", 7: "iso8859-7"}
BUTTON_EDGE = 4  # Rand je Seite, die Tastenflaeche ist 8 Pixel kleiner


@dataclass(frozen=True)
class Area:
    """Wo ein Objekt im Bild liegt. path sind die IDs vom aeussersten Objekt bis zu ihm."""
    path: tuple[int, ...]
    x: int
    y: int
    width: int
    height: int
    parent: int | None = None  # Objekt, in dessen Kinderliste die Lage steht
    slot: int = 0              # Platz in dieser Liste
    key: tuple[int, int] | None = None  # bei einer Softkey-Taste (Soft Key Mask, Platz), ziehen laesst sie sich nicht


EMPTY = 13  # so gross ist das Zeichen fuer einen Object Pointer ohne Ziel


@lru_cache(maxsize=64)
def _face(size: int, bold: bool, italic: bool):
    names = {(0, 0): "consola.ttf", (1, 0): "consolab.ttf", (0, 1): "consolai.ttf", (1, 1): "consolaz.ttf"}
    for name in (names[bold, italic], "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def decode(data: bytes, font_type: int = 0) -> str:
    if data[:2] == b"\xff\xfe":
        return data[2:].decode("utf-16-le", "replace")
    return data.decode(CODECS.get(font_type, "latin-1"), "replace")


def number_text(raw: int, obj: VTObject) -> str:
    """Rohwert mit Offset, Faktor und Nachkommastellen (B.9.3)."""
    value = Decimal(raw + obj["offset"]) * Decimal(repr(round(obj["scale"], 9)))
    if obj["options"] & 4 and value == 0:
        return ""
    if obj["format"]:
        return f"{value:.{obj['decimals']}E}"
    step = Decimal(1).scaleb(-obj["decimals"])
    text = str(value.quantize(step, ROUND_DOWN if obj["options"] & 8 else ROUND_HALF_UP))
    return text[1:] if text.startswith("-") and not any(c in "123456789" for c in text) else text


def picture(obj: VTObject, colors) -> Image.Image | None:
    """Picture Graphic in Originalgroesse, None bei fehlerhaften Daten."""
    width, height, data, form = obj["actual_width"], obj["actual_height"], obj["data"], obj["format"]
    if not width or not height or form > 2:
        return None
    if obj["options"] & 4:
        data = b"".join(data[i + 1:i + 2] * data[i] for i in range(0, len(data) - 1, 2))
    bits = (1, 4, 8)[form]
    row = -(-width * bits // 8)
    if len(data) < row * height:
        return None
    if bits == 8:
        index = Image.frombytes("L", (width, height), data[:row * height])
    else:
        per, mask = 8 // bits, (1 << bits) - 1
        pixels = bytes(data[y * row + x // per] >> (8 - bits - x % per * bits) & mask for y in range(height) for x in range(width))
        index = Image.frombytes("L", (width, height), pixels)
    image = index.convert("P")
    image.putpalette([part for color in colors for part in color])
    image = image.convert("RGBA")
    if obj["options"] & 1:
        image.putalpha(index.point([0 if i == obj["transparency"] else 255 for i in range(256)]))
    return image


PLACES = ("eine Spalte rechts", "zwei Spalten rechts", "links und rechts", "unten")


def key_positions(count: int, place: str, per_line: int, key_size, mask_size):
    """Lage der Tasten und der Maske: (Positionen, Lage der Maske, Gesamtgroesse).

    Bei zwei Spalten liegt die erste aussen: F1 bis F6 ganz rechts, F7 bis F12 links daneben."""
    (kw, kh), (mw, mh), per_line = key_size, mask_size, max(1, per_line)
    if place == "unten":
        columns = max(1, mw // kw)
        rows = -(-count // columns)
        return [(i % columns * kw, mh + i // columns * kh) for i in range(count)], (0, 0), (mw, mh + rows * kh)
    if place == "eine Spalte rechts":
        return [(mw, i * kh) for i in range(count)], (0, 0), (mw + (kw if count else 0), max(mh, count * kh))
    lines = -(-count // per_line)
    if place == "links und rechts":
        left = kw if lines > 1 else 0
        spots = [((left + mw + (i // per_line // 2) * kw) if i // per_line % 2 == 0 else -(i // per_line // 2) * kw,
                  i % per_line * kh) for i in range(count)]
        shift = max(0, -min((x for x, _ in spots), default=0))
        spots = [(x + shift, y) for x, y in spots]
        width = max([left + shift + mw, *(x + kw for x, _ in spots)])
        return spots, (left + shift, 0), (width, max(mh, min(count, per_line) * kh))
    return ([(mw + (lines - 1 - i // per_line) * kw, i % per_line * kh) for i in range(count)], (0, 0),
            (mw + lines * kw, max(mh, min(count, per_line) * kh)))


def key_strips(spots, place: str, key_size, total) -> list[tuple[int, int, int, int]]:
    """Der Bereich der Soft Key Mask als Streifen (x, y, Breite, Hoehe), auch dort, wo keine Taste liegt."""
    axis, step = (1, key_size[1]) if place == "unten" else (0, key_size[0])
    runs = []
    for start in sorted({spot[axis] for spot in spots}):  # Spalten nebeneinander sind ein Streifen
        if runs and runs[-1][1] == start:
            runs[-1][1] += step
        else:
            runs.append([start, start + step])
    return [(0, a, total[0], b - a) if axis else (a, 0, b - a, total[1]) for a, b in runs]


BACK, NEXT = -1, -2  # stehen in areas anstelle einer Objekt-ID


def key_pages(count: int, real: int, navigation: int) -> tuple[int, int]:
    """(Seiten, Tasten je Seite) nach ISO 11783-6, 4.5.3.5.

    Passt alles, wird nicht geblaettert. Sonst fehlen auf jeder Seite die Plaetze der Blaettertasten:
    13 Tasten, 12 reale, davon 2 zum Blaettern, ergeben 10 + 3."""
    if count <= real:
        return 1, real
    size = real - navigation
    return -(-count // size), size


def navigation_keys(page: int, pages: int, real: int, navigation: int) -> dict[int, tuple[int, bool]]:
    """Platz: (Richtung, bedienbar). Sie liegen auf jeder Seite auf den letzten Plaetzen.

    Mit zwei Tasten ist an beiden Enden Schluss. Eine einzelne muss von vorn beginnen."""
    if pages == 1 or not navigation:
        return {}
    if navigation == 1:
        return {real - 1: (NEXT, True)}
    return {real - 2: (BACK, page > 0), real - 1: (NEXT, page < pages - 1)}


class Renderer:
    """Zeichnet Objekte eines Pools. show_hidden zeigt auch versteckte Container."""

    def __init__(self, pool: list[VTObject], mask_size=(480, 480), key_size=(80, 80), show_hidden=False):
        self.objects = {obj.id: obj for obj in pool}
        self.mask_size, self.key_size, self.show_hidden = mask_size, key_size, show_hidden
        self.mark_empty = False  # Zeiger ohne Ziel mit einem Zeichen zeigen, setzt screen
        self.areas: list[Area] = []
        self.colors = self._colors(pool)

    def _colors(self, pool):
        colors = list(PALETTE)
        control = next((obj for obj in pool if obj.type == 47), None)
        chosen = self.objects.get(control["colour_palette"]) if control else None
        if chosen and chosen.type == 45:
            for i, (argb,) in enumerate(chosen["colors"][:256]):
                colors[i] = (argb[2], argb[1], argb[0])
        chosen = self.objects.get(control["colour_map"]) if control else None
        if chosen and chosen.type == 39 and len(chosen["colors"]) == 256:
            colors = [colors[i] for i in chosen["colors"]]
        return colors

    # --- Einstieg -------------------------------------------------------
    def draw(self, oid: int, size=None) -> Image.Image:
        """Bild eines Objekts samt Kindern. Danach stehen die Lagen in areas."""
        self.areas = []
        obj = self.objects[oid]
        width, height = size or self.size(obj)
        image = Image.new("RGBA", (max(1, min(width, 4096)), max(1, min(height, 4096))), (0, 0, 0, 0))
        self._paint(image, obj, 0, 0, (oid,))
        return image

    def keys(self, mask_id: int) -> list[int]:
        """Objekt-IDs der Softkeys einer Maske. Leere Plaetze zaehlen mit, auch am Ende: Sie fuellt oft erst die Steuerung."""
        keys = self.objects.get(self.objects[mask_id].values.get("soft_key_mask"))
        return [oid for (oid,) in keys["children"]] if keys and keys.type == 4 else []

    def screen(self, mask_id: int, keys: list[int], place: str, per_line: int, slots: int | None = None,
               navigation=None, mark_empty=False, first=0):
        """Maske mit Softkeys. slots: so viele Plaetze zeigen, auch wenn weniger Tasten da sind.
        navigation: Blaettertasten, siehe navigation_keys. mark_empty: Zeiger ohne Ziel bekommen ein Zeichen, leere Plaetze einen Rahmen.
        first: Platz der ersten Taste in der Soft Key Mask."""
        self.mark_empty = mark_empty
        if self.objects[mask_id].type == 34:  # ein Fenster steht fuer sich, Softkeys gibt es dort nicht
            return self.draw(mask_id)
        spots, corner, total = key_positions(slots or len(keys), place, per_line, self.key_size, self.mask_size)
        image = Image.new("RGBA", total, (70, 74, 82, 255))
        areas, empty, strips = [], [], []
        softkeys = self.objects.get(self.objects[mask_id].values.get("soft_key_mask"))
        if softkeys and softkeys.type == 4:  # ihre Farbe fuellt alle Plaetze, auch die leeren
            for x, y, width, height in key_strips(spots, place, self.key_size, total):
                image.paste(self._color(softkeys["background"]), (x, y, x + width, y + height))
                strips.append(Area((softkeys.id,), x, y, width, height))
        for index, (oid, spot, size) in enumerate([(mask_id, corner, self.mask_size), *((k, s, self.key_size) for k, s in zip(keys, spots))], first - 1):
            if oid not in self.objects:
                continue
            part = self.draw(oid, size)
            image.alpha_composite(part, spot)
            place = (softkeys.id, index) if index >= first and softkeys else None
            areas += [Area(a.path, a.x + spot[0], a.y + spot[1], a.width, a.height, a.parent, a.slot, place if a.path == (oid,) else None)
                      for a in self.areas]
            if index < first:
                areas += strips  # hinter den Tasten, aber nach der Maske: die steht immer vorn in der Liste
            if not self.areas:  # ein Zeiger ohne Ziel zeichnet nichts, soll sich aber anklicken lassen
                areas.append(Area((oid,), *spot, *size, key=place))
                empty.append(spot)
        draw = ImageDraw.Draw(image)
        for x, y in spots:
            draw.rectangle((x, y, x + self.key_size[0] - 1, y + self.key_size[1] - 1), outline=(70, 74, 82, 255))
        for x, y in empty if mark_empty else ():
            w, h = self.key_size
            draw.rectangle((x + w // 4, y + h // 4, x + w * 3 // 4, y + h * 3 // 4), outline=(128, 128, 128, 255))
        for slot, (way, active) in (navigation or {}).items():
            (x, y), (w, h) = spots[slot], self.key_size
            draw.rectangle((x + 1, y + 1, x + w - 2, y + h - 2), fill=(225, 228, 233, 255))
            tip, base = (y + h // 3, y + h * 2 // 3) if way == BACK else (y + h * 2 // 3, y + h // 3)
            draw.polygon(((x + w // 2, tip), (x + w // 4, base), (x + w * 3 // 4, base)),
                         fill=(30, 60, 110, 255) if active else (185, 189, 196, 255))
            if active:
                areas.append(Area((way,), x, y, w, h))
        self.areas = areas
        return image

    def size(self, obj: VTObject) -> tuple[int, int]:
        if obj.type in (1, 2):
            return self.mask_size
        if obj.type == 34:  # die Maske hat 2 x 6 Zellen
            return self.mask_size[0] // 2 * obj["columns"], self.mask_size[1] // 6 * obj["rows"]
        if obj.type in (0, 5, 29, 30, 31, 32):
            return self.key_size
        if obj.type in (7, 17):
            return obj["width"], obj["width"]
        if obj.type == 20:
            return obj["width"], round(obj["width"] * obj["actual_height"] / obj["actual_width"]) if obj["actual_width"] else 0
        if "width" in obj.values and "height" in obj.values:
            return obj["width"], obj["height"]
        target = self.target(obj) if obj.type in (27, 33, 43) else None
        return self.size(target) if target else (0, 0)

    def target(self, obj: VTObject) -> VTObject | None:
        """Folgt Zeigern bis zu einem darstellbaren Objekt."""
        seen = set()
        while obj and obj.type in (27, 33, 43) and obj.id not in seen:
            seen.add(obj.id)
            obj = self.objects.get(obj["default" if obj.type == 43 else "target"])
        return obj if obj and obj.type not in (27, 33, 43) else None

    def value(self, obj: VTObject, key="value", variable="variable") -> int:
        number = self.objects.get(obj[variable])
        return number["value"] if number and number.type == 21 else obj[key]

    # --- Zusammensetzen -------------------------------------------------
    def _paint(self, image, obj, x, y, path, left=0, top=0, parent=None, slot=0):
        """Zeichnet obj an x, y in image. left und top: Lage von image im Gesamtbild."""
        if len(path) > 40:
            return
        if obj.type in (27, 33, 43):
            target = self.target(obj)
            if target and target.id not in path:
                self._paint(image, target, x, y, (*path, target.id), left, top, parent, slot)
            elif not target and self.mark_empty and parent is not None:  # als Softkey bekommt er den ganzen Platz, siehe screen
                draw, end, half = ImageDraw.Draw(image), EMPTY - 1, EMPTY // 2
                draw.ellipse((x, y, x + end, y + end), fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
                draw.line((x + 3, y + half, x + end - 3, y + half), fill=(0, 0, 0, 255))
                draw.line((x + half, y + 3, x + half, y + end - 3), fill=(0, 0, 0, 255))
                self.areas.append(Area(path, left + x, top + y, EMPTY, EMPTY, parent, slot))
            return
        if obj.type == 3 and obj["hidden"] and not self.show_hidden:
            return
        width, height = self.size(obj)
        width, height = min(width, 4096), min(height, 4096)
        if not width or not height:
            return
        self.areas.append(Area(path, left + x, top + y, width, height, parent, slot))
        tile = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        painter = getattr(self, f"_type_{obj.type}", None)
        if painter:
            painter(tile, obj)
        dx = dy = 0
        if obj.type == 6 and not obj["options"] & 32:
            dx = dy = BUTTON_EDGE
        first = obj["value"] if obj.type == 44 else 0  # die Animation zeigt nur ein Kind
        for index, (child, cx, cy) in enumerate(self._children(obj), first):
            if child in self.objects and child not in path:
                self._paint(tile, self.objects[child], cx + dx, cy + dy, (*path, child), left + x, top + y,
                            None if obj.type in (10, 37) else obj.id, index)
        if obj.type == 6 and not obj["options"] & 32:
            self._button_edge(tile, obj)
        # paste mit Maske schneidet am Rand ab und mischt richtig
        part = Image.new("RGBA", image.size, (0, 0, 0, 0))
        part.paste(tile, (x, y))
        image.alpha_composite(part)

    def _children(self, obj):
        if obj.type in (10, 37):
            index = self.value(obj)
            return [(obj["items"][index][0], 0, 0)] if index < len(obj["items"]) else []
        if obj.type == 44:
            return obj["children"][obj["value"]:obj["value"] + 1]
        return obj["children"] if obj.type in (0, 1, 2, 3, 5, 6, 29, 30, 31, 32, 34) else []

    def _color(self, index):
        return (*self.colors[index], 255)

    def _background(self, tile, obj):
        tile.paste(self._color(obj["background"]), (0, 0, *tile.size))

    _type_0 = _type_1 = _type_2 = _type_5 = _type_29 = _type_30 = _type_31 = _type_32 = _type_34 = _background

    def _type_6(self, tile, obj):
        if not obj["options"] & 8:
            self._background(tile, obj)

    def _button_edge(self, tile, obj):
        if obj["options"] & 4:
            return
        draw, (w, h) = ImageDraw.Draw(tile), tile.size
        pressed = obj["options"] & 3 == 3
        color = self._color(obj["border"])
        # Licht und Schatten kommen von der Rahmenfarbe: bei Schwarz gibt es keinen Schatten, bei Weiss kein Licht
        light, dark = (tuple(min(255, max(0, part + step)) for part in color[:3]) + (255,) for step in (40, -40))
        if pressed:
            light, dark = dark, light
        for i in range(BUTTON_EDGE):
            if i >= BUTTON_EDGE // 2:
                draw.rectangle((i, i, w - 1 - i, h - 1 - i), outline=color)
                continue
            draw.line((i, h - 1 - i, i, i, w - 1 - i, i), fill=light)
            draw.line((i, h - 1 - i, w - 1 - i, h - 1 - i, w - 1 - i, i), fill=dark)

    # --- Text -----------------------------------------------------------
    def _text(self, tile, obj, text, wrap=False):
        font = self.objects.get(obj["font"])
        if not font or font.type != 23:
            return
        style, size = font["style"], font["size"]
        color, back = self._color(font["color"]), None
        if not obj["options"] & 1:
            back = self._color(obj["background"])
        if style & 16:
            color, back = self._color(obj["background"]), color
        if back:
            tile.paste(back, (0, 0, *tile.size))
        proportional = bool(style & 128)
        if proportional:
            cell_w, cell_h = 0, max(size, 8)
        elif size < len(FONTS):
            cell_w, cell_h = map(int, FONTS[size].split("x"))
        else:
            return
        face = _face(max(5, round(cell_h * 0.95)), bool(style & 1), bool(style & 8))

        def width(part):
            return round(face.getlength(part)) if proportional else cell_w * len(part)

        lines = []
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            while wrap and width(line) > tile.width and len(line) > 1:
                count = next((n for n in range(len(line), 0, -1) if width(line[:n]) <= tile.width), 1)
                space = line.rfind(" ", 0, count + 1)
                cut = space if space > 0 else count
                lines.append(line[:cut])
                line = line[cut:].lstrip(" ") if space > 0 else line[cut:]
            lines.append(line)
        horizontal, vertical = obj["justification"] & 3, obj["justification"] >> 2 & 3
        y = (0, (tile.height - cell_h * len(lines)) // 2, tile.height - cell_h * len(lines), 0)[vertical]
        draw = ImageDraw.Draw(tile)
        for line in lines:
            total = width(line)
            x = (0, (tile.width - total) // 2, tile.width - total, 0)[horizontal]
            if total:
                # Zeile zeichnen und auf die Zellenbreite strecken, wie es die festen VT-Schriften tun
                glyphs = Image.new("L", (max(1, round(face.getlength(line))), cell_h), 0)
                ImageDraw.Draw(glyphs).text((0, round(cell_h * 0.8)), line, fill=255, font=face, anchor="ls")
                shape = Image.new("L", tile.size, 0)
                shape.paste(glyphs.resize((total, cell_h), Image.Resampling.BICUBIC), (x, y))
                layer = Image.new("RGBA", tile.size, color)
                layer.putalpha(shape)
                tile.alpha_composite(layer)
            thick = max(1, cell_h // 14)
            for bit, at in ((2, y + cell_h // 2), (4, y + cell_h - thick)):
                if style & bit and total:
                    draw.rectangle((x, at, x + total - 1, at + thick - 1), fill=color)
            y += cell_h

    def _string(self, tile, obj):
        variable, font = self.objects.get(obj["variable"]), self.objects.get(obj["font"])
        data = variable["text"] if variable and variable.type == 22 else obj["text"]
        text = decode(data, font["type"] if font and font.type == 23 else 0).split("\0")[0]
        self._text(tile, obj, text, bool(obj["options"] & 2))

    _type_8 = _type_11 = _string

    def _number(self, tile, obj):
        text, font = number_text(self.value(obj), obj), self.objects.get(obj["font"])
        if obj["options"] & 2 and text and font and font.type == 23 and font["size"] < len(FONTS) and not font["style"] & 128:
            text = text.zfill(tile.width // int(FONTS[font["size"]].split("x")[0]))
        self._text(tile, obj, text)

    _type_9 = _type_12 = _number

    def _type_7(self, tile, obj):
        self._background(tile, obj)
        if self.value(obj):
            font = self.objects.get(obj["foreground"])
            color = self._color(font["color"] if font and font.type == 23 else 0)
            w = tile.width
            ImageDraw.Draw(tile).line((w * .2, w * .55, w * .42, w * .78, w * .82, w * .22), fill=color, width=max(1, w // 8))

    # --- Formen ---------------------------------------------------------
    def _pen(self, obj):
        line = self.objects.get(obj["line"])
        return (self._color(line["color"]), line["width"], line["art"]) if line and line.type == 24 else (None, 0, 0)

    def _filled(self, tile, obj, area: Image.Image):
        """Fuellt die weissen Stellen von area nach dem Fill-Attributes-Objekt."""
        fill = self.objects.get(obj["fill"])
        if not fill or fill.type != 25 or not fill["type"]:
            return
        layer = Image.new("RGBA", tile.size, (0, 0, 0, 0))
        if fill["type"] == 3:
            pattern = self.objects.get(fill["pattern"])
            image = picture(pattern, self.colors) if pattern and pattern.type == 20 else None
            if image is None:
                return
            for y in range(0, tile.height, image.height):
                for x in range(0, tile.width, image.width):
                    layer.paste(image, (x, y))
        else:
            color = self._color(fill["color"]) if fill["type"] == 2 else self._pen(obj)[0]
            if color:
                layer.paste(color, (0, 0, *tile.size))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), area))
        tile.alpha_composite(layer)

    @staticmethod
    def _stroke(tile, points, color, width, art=0xFFFF):
        """Linienzug. art ist das 16-Bit-Muster, hoechstes Bit zuerst."""
        if not color or not width or not art:
            return
        draw, step = ImageDraw.Draw(tile), 0
        if art == 0xFFFF and width == 1:
            draw.line(points, fill=color)
            return
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            count = max(abs(x2 - x1), abs(y2 - y1), 1)
            for i in range(round(count) + 1):
                if art >> (15 - step // width % 16) & 1:
                    x, y = round(x1 + (x2 - x1) * i / count), round(y1 + (y2 - y1) * i / count)
                    draw.rectangle((x, y, x + width - 1, y + width - 1), fill=color)
                step += 1

    def _type_13(self, tile, obj):
        color, width, art = self._pen(obj)
        right, bottom = max(0, tile.width - width), max(0, tile.height - width)
        self._stroke(tile, [(0, bottom), (right, 0)] if obj["direction"] else [(0, 0), (right, bottom)], color, width, art)

    def _type_14(self, tile, obj):
        self._filled(tile, obj, Image.new("L", tile.size, 255))
        color, width, art = self._pen(obj)
        right, bottom = max(0, tile.width - width), max(0, tile.height - width)
        corners = [(0, 0), (right, 0), (right, bottom), (0, bottom), (0, 0)]
        for bit in range(4):
            if not obj["suppression"] >> bit & 1:
                self._stroke(tile, corners[bit:bit + 2], color, width, art)

    def _type_15(self, tile, obj):
        color, width, _ = self._pen(obj)
        box, kind = (0, 0, tile.width - 1, tile.height - 1), obj["kind"]
        start, end = -2 * obj["end"], -2 * obj["start"]  # Pillow zaehlt im Uhrzeigersinn
        whole = kind == 0 or obj["start"] == obj["end"]
        if end <= start:
            end += 360
        area = Image.new("L", tile.size, 0)
        shape = ImageDraw.Draw(area)
        if whole:
            shape.ellipse(box, fill=255)
        elif kind == 2:
            shape.chord(box, start, end, fill=255)
        elif kind == 3:
            shape.pieslice(box, start, end, fill=255)
        if whole or kind != 1:
            self._filled(tile, obj, area)
        if not color or not width:
            return
        draw = ImageDraw.Draw(tile)
        if whole:
            draw.ellipse(box, outline=color, width=width)
        elif kind == 1:
            draw.arc(box, start, end, fill=color, width=width)
        else:
            (draw.chord if kind == 2 else draw.pieslice)(box, start, end, outline=color, width=width)

    def _type_16(self, tile, obj):
        points = [tuple(p) for p in obj["points"]]
        if len(points) < 2:
            return
        if obj["kind"] != 3 and len(points) > 2:
            area = Image.new("L", tile.size, 0)
            ImageDraw.Draw(area).polygon(points, fill=255)
            self._filled(tile, obj, area)
            points.append(points[0])
        self._stroke(tile, points, *self._pen(obj))

    # --- Anzeigen -------------------------------------------------------
    def _share(self, obj, key="value", variable="variable"):
        span = obj["max"] - obj["min"]
        return min(1.0, max(0.0, (self.value(obj, key, variable) - obj["min"]) / span)) if span > 0 else 0.0

    @staticmethod
    def _span(obj):
        start, end = 2 * obj["start"], 2 * obj["end"]
        return start, end if end > start else end + 360

    def _type_17(self, tile, obj):
        draw, w = ImageDraw.Draw(tile), tile.width
        middle, radius = (w - 1) / 2, (w - 1) / 2
        start, end = self._span(obj)
        color, options = self._color(obj["arc"]), obj["options"]

        def ray(angle, inner, outer, fill, width=1):
            c, s = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
            draw.line((middle + c * inner, middle + s * inner, middle + c * outer, middle + s * outer), fill=fill, width=width)

        if options & 2:
            draw.ellipse((0, 0, w - 1, w - 1), outline=self._color(obj["border"]))
        if options & 1:
            draw.arc((0, 0, w - 1, w - 1), -end, -start, fill=color)
        if options & 4 and obj["ticks"]:
            for i in range(obj["ticks"]):
                ray(start + (end - start) * (i / (obj["ticks"] - 1) if obj["ticks"] > 1 else 0.5), radius * .8, radius, color)  # 10 % der Breite (B.11.2)
        share = self._share(obj)
        ray(end - (end - start) * share if options & 8 else start + (end - start) * share, 0, radius * .8,
            self._color(obj["needle"]), max(1, w // 60))

    def _type_18(self, tile, obj):
        draw, options, (w, h) = ImageDraw.Draw(tile), obj["options"], tile.size
        color = self._color(obj["color"])
        horizontal, positive = options & 16, options & 32
        length = w if horizontal else h

        def at(share):  # Lage entlang der Achse in Pixeln
            pos = round(share * (length - 1))
            return pos if bool(positive) == bool(horizontal) else length - 1 - pos

        def across(pos, fill, width=1):
            pos = min(max(pos - width // 2, 0), length - width)
            draw.rectangle((pos, 0, pos + width - 1, h - 1) if horizontal else (0, pos, w - 1, pos + width - 1), fill=fill)

        share = self._share(obj)
        if options & 8:
            across(at(share), color, 3)
        elif share > 0:
            low, high = sorted((at(0), at(share)))
            draw.rectangle((low, 0, high, h - 1) if horizontal else (0, low, w - 1, high), fill=color)
        if options & 1:
            draw.rectangle((0, 0, w - 1, h - 1), outline=color)
        if options & 4:
            for i in range(obj["ticks"]):
                pos = at(i / (obj["ticks"] - 1) if obj["ticks"] > 1 else .5)
                draw.line((pos, 0, pos, h // 4) if horizontal else (0, pos, w // 4, pos), fill=color)
        if options & 2:
            across(at(self._share(obj, "target_value", "target_variable")), self._color(obj["target_color"]), 3)

    def _type_19(self, tile, obj):
        draw, options = ImageDraw.Draw(tile), obj["options"]
        box, color = (0, 0, tile.width - 1, tile.height - 1), self._color(obj["color"])
        start, end = self._span(obj)
        thick = max(1, min(obj["bar_width"], min(tile.size) // 2))

        def angle(share):
            return end - (end - start) * share if options & 16 else start + (end - start) * share

        def mark(share, fill):
            draw.arc(box, -angle(share) - 1.5, -angle(share) + 1.5, fill=fill, width=thick)

        share = self._share(obj)
        if options & 8:
            mark(share, color)
        elif share > 0:
            low, high = sorted((angle(0), angle(share)))
            draw.arc(box, -high, -low, fill=color, width=thick)
        if options & 1:
            draw.arc(box, -end, -start, fill=color)
            draw.arc((thick, thick, tile.width - 1 - thick, tile.height - 1 - thick), -end, -start, fill=color)
            middle, down = (tile.width - 1) / 2, (tile.height - 1) / 2
            for turn in (start, end):  # Anfangs- und Endlinie gehoeren immer zum Rand (Tabelle B.39)
                c, s = math.cos(math.radians(turn)), -math.sin(math.radians(turn))
                draw.line((middle + c * (middle - thick), down + s * (down - thick), middle + c * middle, down + s * down), fill=color)
        if options & 2:
            mark(self._share(obj, "target_value", "target_variable"), self._color(obj["target_color"]))

    # --- Bilder ---------------------------------------------------------
    def _broken(self, tile):
        draw, (w, h) = ImageDraw.Draw(tile), tile.size
        draw.rectangle((0, 0, w - 1, h - 1), outline=(255, 0, 0, 255))
        draw.line((0, 0, w - 1, h - 1), fill=(255, 0, 0, 255))
        draw.line((0, h - 1, w - 1, 0), fill=(255, 0, 0, 255))

    def _type_20(self, tile, obj):
        image = picture(obj, self.colors)
        if image is None:
            self._broken(tile)
        else:
            tile.alpha_composite(image.resize(tile.size, Image.Resampling.NEAREST))

    def _type_36(self, tile, obj):
        if not obj["options"] & 1:
            self._background(tile, obj)

    def _type_48(self, tile, obj):
        source = self.target(self.objects.get(obj["value"]))
        if not source:
            return
        image = None
        if source.type == 46:
            try:
                image = Image.open(BytesIO(source["data"])).convert("RGBA")
            except (OSError, ValueError, SyntaxError):
                image = None
        elif source.type == 20:
            image = picture(source, self.colors)
        if image is None:
            self._broken(tile)
            return
        factor = min(tile.width / image.width, tile.height / image.height)
        image = image.resize((max(1, round(image.width * factor)), max(1, round(image.height * factor))))
        tile.alpha_composite(image, ((tile.width - image.width) // 2, (tile.height - image.height) // 2))
