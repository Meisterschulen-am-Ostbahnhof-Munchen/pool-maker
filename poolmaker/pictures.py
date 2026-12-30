"""Bilder einfuegen und ersetzen.

Das Bild wird auf die Zielgroesse und die Farben der VT-Palette umgerechnet und als .bmp in den Ordner Images
des Projekts gelegt. Damit steht darin genau, was spaeter im Pool ist."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PureWindowsPath

from PIL import Image, ImageOps

from .edit import replace_values
from .fields import EditError
from .image import COLORS, encode_bytes
from .language import tr
from .objects import Kind, check_parent, free_name, new_object, place
from .palette import PALETTE, nearest

KIND = Kind("CImage", "Bild", 20, 20000, "Image")
SEE_THROUGH = (255, 0, 255)  # so machen es auch die vorhandenen Projekte
FILTER = "Bilder (*.png *.bmp *.jpg *.jpeg *.gif)"


@dataclass(frozen=True)
class Picture:
    """Ein fertig umgerechnetes Bild. width, height: angezeigte Groesse, die Pixel koennen weniger sein."""
    name: str
    data: bytes  # .bmp
    pixels: tuple[int, int]
    width: int
    bits: int
    transparent: bool
    packed: bool
    size: int    # Bytes im Pool

    @property
    def height(self) -> int:
        return max(1, round(self.width * self.pixels[1] / self.pixels[0]))


def read(path: Path) -> Image.Image:
    """Das erste Bild der Datei als RGBA, Kamerafotos aufrecht."""
    try:
        with Image.open(path) as image:
            return ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as err:
        raise EditError(tr("{name} ist nicht als Bild lesbar: {err}", name=path.name, err=err)) from err


def has_holes(image: Image.Image) -> bool:
    return image.getchannel("A").getextrema()[0] < 128


@lru_cache(maxsize=1)
def _palette() -> Image.Image:
    table = Image.new("P", (1, 1))
    colors = PALETTE[:COLORS[8]]
    table.putpalette([part for color in colors + [colors[0]] * (256 - len(colors)) for part in color])
    return table


def prepare(image: Image.Image, name: str, width: int, bits: int = 8, transparent: bool = False) -> Picture:
    """Rechnet um. Vergroessert wird nie, das macht das Terminal beim Anzeigen."""
    if not 1 <= width <= 65535:
        raise EditError(tr("Breite: erlaubt ist 1 bis 65535"))
    transparent = transparent and bits > 1  # mit 2 Farben bliebe keine fuer den Hintergrund
    if width < image.width:
        image = image.resize((width, max(1, round(width * image.height / image.width))), Image.Resampling.LANCZOS)
    alpha = image.getchannel("A")
    if transparent:
        solid = image.convert("RGB")
    else:
        solid = Image.new("RGB", image.size, (255, 255, 255))
        solid.paste(image, mask=alpha)
    solid = solid.quantize(palette=_palette(), dither=Image.Dither.NONE).convert("RGB")
    if transparent:
        hole = nearest(SEE_THROUGH, COLORS[bits])
        pixels = [(153, 0, 153) if nearest(color, COLORS[bits]) == hole else color for color in _colors(solid)]
        solid.putdata(pixels)
        solid.paste(SEE_THROUGH, mask=alpha.point(lambda value: 255 if value < 128 else 0))
    out = io.BytesIO()
    solid.save(out, "BMP")
    plain, small = (len(encode_bytes(out.getvalue(), bits, packed)[2]) for packed in (False, True))
    return Picture(name, out.getvalue(), solid.size, width, bits, transparent, small < plain, min(plain, small))


def _colors(image: Image.Image):
    raw = image.tobytes()
    return zip(raw[0::3], raw[1::3], raw[2::3])


def show(picture: Picture) -> Image.Image:
    """So sieht es auf dem Terminal aus, Durchsichtiges mit Alpha 0."""
    width, height, _, _ = encode_bytes(picture.data, 8, False)
    with Image.open(io.BytesIO(picture.data)) as image:
        table = [PALETTE[nearest(color, COLORS[picture.bits])] for color in _colors(image.convert("RGB"))]
    shown = Image.new("RGBA", (width, height))
    shown.putdata([(*color, 0 if picture.transparent and color == SEE_THROUGH else 255) for color in table])
    return shown


def clean_name(text: str) -> str:
    for old, new in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
        text = text.replace(old, new)
    text = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")[:60]
    return text if re.match(r"[A-Za-z]", text) else f"Image_{text}".rstrip("_")


def _store(document, files: dict, picture: Picture) -> str:
    """Neue Datei im Ordner Images. Vorhandene werden nie ueberschrieben. Liefert den Pfad fuers Projekt."""
    folder = document.path.parent / "Images"
    taken = {str(path).lower() for path in (*files, *document.loaded)}
    base = clean_name(picture.name)
    stem, count = base, 1
    while str(folder / f"{stem}.bmp").lower() in taken or (folder / f"{stem}.bmp").exists():
        count += 1
        stem = f"{base}_{count}"
    files[folder / f"{stem}.bmp"] = picture.data
    return f".\\Images\\{stem}.bmp"


def _values(picture: Picture, path: str) -> dict[str, str]:
    return {"Path": path, "BitPerPixel": str(picture.bits), "Encoding": str(int(picture.packed)),
            "Transparency": str(int(picture.transparent)), "TransColor": str(0xFF00FF if picture.bits > 1 else 0xFFFFFF),
            "RealImageWidth": str(picture.pixels[0]), "RealImageHeight": str(picture.pixels[1]),
            "Width": str(picture.width), "Height": str(picture.height)}


def insert(document, picture: Picture, parent: int | None, x=0, y=0) -> tuple[dict, int]:
    """Neues Bild, mit parent gleich als dessen Kind."""
    files, jop = dict(document.files), document.path.with_suffix(".jop")
    if parent is not None:
        check_parent(document, parent, [KIND.type])
    oid = new_object(document, files, KIND, [])
    old = f'ObjectName="{free_name(document, f"{KIND.base}_{oid}")}"'.encode()
    files[jop] = files[jop].replace(old, f'ObjectName="{free_name(document, clean_name(picture.name))}"'.encode(), 1)
    files[jop] = replace_values(files[jop], oid, _values(picture, _store(document, files, picture)))
    if parent is not None:
        place(document, files, "CImage", "Image", oid, parent, x, y)
    return files, oid


def replace(document, oid: int, picture: Picture) -> dict:
    """Dasselbe Objekt mit einem anderen Bild. Die bisherige Datei bleibt liegen."""
    if document.sources[oid].resource:
        raise EditError(tr("Das Bild kommt je Sprache aus der Ressource {key} und lässt sich hier nicht ersetzen", key=document.sources[oid].resource))
    files, jop = dict(document.files), document.path.with_suffix(".jop")
    drop_file(document, files, [oid])
    files[jop] = replace_values(files[jop], oid, _values(picture, _store(document, files, picture)))
    return files


def drop_file(document, files: dict, dead: list[int]):
    """Noch nicht gespeicherte Bilddateien, die mit diesen Objekten niemand mehr braucht."""
    def path(oid):
        return document.path.parent.joinpath(*PureWindowsPath(document.sources[oid].props["Path"]).parts)

    images = [oid for oid, src in document.sources.items() if src.cls == "CImage"]
    kept = {path(oid) for oid in images if oid not in dead}
    for oid in images:
        if oid in dead and path(oid) not in kept and path(oid) not in document.loaded:
            files.pop(path(oid), None)
