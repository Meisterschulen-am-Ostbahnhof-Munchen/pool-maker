"""Masken anlegen, kopieren und entfernen. Eine Maske steht an drei Stellen: als Objekt in der .jop,
mit Inhalt und Eigenschaften in ihrer eigenen .jvi und als Eintrag in der .jvp."""
from __future__ import annotations

import re
import uuid

from . import structure
from .edit import replace_values
from .fields import EditError, encode_text
from .language import tr
from .project import mask_file

# Projektklasse: Titel im Menue, Objekttyp, MaskType im Projekt
KINDS = {"CDataMask": ("Datenmaske", 1, 1), "CAlarmMask": ("Alarmmaske", 2, 0), "CSoftKeyMask": ("Soft Key Mask", 4, 2),
         "CWindowMask": ("Fenster (Window Mask)", 34, 4), "CKeyGroup": ("Tastengruppe (Key Group)", 35, 5)}
BASES = {"CDataMask": "DataMask", "CAlarmMask": "AlarmMask", "CSoftKeyMask": "SoftKeyMask", "CWindowMask": "WindowMask", "CKeyGroup": "KeyGroup"}
LINKS = {"soft_key_mask": "SoftKeyMask", "active_mask": "ActiveMask"}  # Verweis im Pool -> Eigenschaft in der .jvi
WINDOW_LINKS = {"name": "WindowNameObjectID", "title": "WindowTitleObjectID", "icon": "WindowIconObjectID"}
KEY_LINKS = {"name": "KeyGroupNameObjectID", "icon": "KeyGroupIconObjectID"}


def link_property(cls: str, key: str, slot=-1) -> str:
    if slot >= 0:
        return f"WindowRefObjectID{slot + 1}"
    return {"CWindowMask": WINDOW_LINKS, "CKeyGroup": KEY_LINKS}.get(cls, LINKS)[key]


def _object_xml(cls: str, oid: int, name: str, path: str) -> str:
    values = "".join(f'\t\t\t\t<Property Name="{key}">\n\t\t\t\t\t<Value>{value}</Value>\n\t\t\t\t</Property>\n'
                     for key, value in (("MaskType", KINDS[cls][2]), ("Path", f".\\{path}")))
    return (f'\t\t<Object Class="{cls}" Name="" ObjectName="{name}" Pinned="FALSE" JVS-ID="{oid}">\n'
            f'\t\t\t<PropertySheet Name="Model">\n{values}'
            '\t\t\t\t<Property Name="Comment">\n\t\t\t\t\t<Value>\n\t\t\t\t\t\t<![CDATA[AAA=]]>\n\t\t\t\t\t</Value>\n\t\t\t\t</Property>\n'
            "\t\t\t</PropertySheet>\n\t\t</Object>")


def new_file(document, files: dict, name: str, data: bytes) -> str:
    """Legt die .jvi an und traegt sie in die .jvp ein. Vorhandene Dateien werden nie ueberschrieben."""
    folder, stem, count = document.path.parent, name, 1
    taken = {path.name.lower() for path in files}
    while f"{stem}.jvi".lower() in taken or (folder / f"{stem}.jvi").exists():
        count += 1
        stem = f"{name}_{count}"
    files[folder / f"{stem}.jvi"] = data
    files[document.path] = _add_item(files[document.path], f"{stem}.jvi")
    return f"{stem}.jvi"


def _items(data: bytes) -> list[re.Match]:
    return list(re.finditer(rb'[ \t]*<Item Path="([^"]+\.jvi)"[^>]*/>', data, re.I))


def _add_item(data: bytes, path: str) -> bytes:
    items = _items(data)
    if not items:
        raise EditError(tr("In der .jvp fehlt die Liste der Masken"))
    line = f'<Item Path=".\\{path}" guid="{uuid.uuid4()}" Flags="0" />'.encode()
    last = items[-1]
    pad = last[0][:len(last[0]) - len(last[0].lstrip())]
    return data[:last.end()] + (b"\r\n" if b"\r\n" in data else b"\n") + pad + line + data[last.end():]


def insert(document, cls: str) -> tuple[dict, int]:
    """Leere Maske. Masse, Sprachen und Hintergrund kommen von einer vorhandenen Maske.

    Fenster und Tastengruppe brauchen einen Text als Namen, die Tastengruppe dazu mindestens eine Taste. Beides entsteht mit."""
    from .objects import KINDS as OBJECTS
    from .objects import check_version, free_id, free_name, new_object
    check_version(document, KINDS[cls][1])
    files = dict(document.files)
    start = next(obj["active_mask"] for obj in document.pool if obj.type == 0)
    same = [src for src in document.sources.values() if src.cls == cls]
    others = [src for src in document.sources.values() if src.cls in ("CDataMask", "CAlarmMask", "CSoftKeyMask")]
    model = document.sources[start] if cls == "CDataMask" and start in document.sources else next(iter([*same, *others]), None)
    if model is None:
        raise EditError(tr("Das Projekt hat noch keine Maske als Vorlage"))
    oid = free_id(document, KINDS[cls][1])
    name = free_name(document, f"{BASES[cls]}_{oid}")
    data = structure.clear_components(files[mask_file(document.path.parent, model)])
    values = {"ObjectID": oid, "MaskType": KINDS[cls][2], "SoftKeyMask": -1}
    if cls == "CSoftKeyMask" and model.cls != cls:  # im Projekt liegt darin auch der Platz der Maske
        values["Width"] = document.sizes["mask"][0] + 2 * document.sizes["key"][0]
    elif model.cls != cls:
        values |= {"Width": document.sizes["mask"][0], "Height": document.sizes["mask"][1]}
    jop = document.path.with_suffix(".jop")
    if cls in ("CWindowMask", "CKeyGroup"):
        taken = [oid]
        text = new_object(document, files, OBJECTS["COutputText"], taken)
        shown = encode_text("Window" if cls == "CWindowMask" else "Keys")
        files[jop] = replace_values(files[jop], text, {"Text": shown, "Value": shown})
        links = dict.fromkeys([*WINDOW_LINKS.values(), *KEY_LINKS.values(), "WindowRefObjectID1", "WindowRefObjectID2"], -1)
        values |= links | {link_property(cls, "name"): text, "WindowType": 0, "CellFormat": 1, "Available": 1, "Transparent": 0}
        data = _with_icon(data)
        if cls == "CWindowMask":
            values |= {"Width": 240, "Height": 80}
        else:
            values["Width"] = document.sizes["mask"][0] + 2 * document.sizes["key"][0]
            key = new_object(document, files, OBJECTS["CSoftKey"], taken)
            number = structure.free_component_id(data)
            data = structure.add_component(data, structure.component(number, "CSoftKey", "SoftKey", key, 0, 0, 0, 0))
    data = replace_values(data, None, {f"General.{key}": str(value) for key, value in values.items()})
    path = new_file(document, files, name, data)
    files[jop] = structure.add_object(files[jop], _object_xml(cls, oid, name, path))
    return files, oid


def _with_icon(data: bytes) -> bytes:
    """Aeltere .jvi kennen das Symbol der Tastengruppe noch nicht."""
    if b'"KeyGroupIconObjectID"' in data:
        return data
    found = re.search(rb'[ \t]*<Property Name="KeyGroupNameObjectID">.*?</Property>\r?\n', data, re.S)
    if not found:
        raise EditError(tr("Eigenschaft {missing} fehlt in der Projektdatei", missing="KeyGroupNameObjectID"))
    return data[:found.end()] + found[0].replace(b"KeyGroupName", b"KeyGroupIcon") + data[found.end():]


def copy(document, files: dict, src, ids: dict[int, int], name: str, xml: str) -> str:
    """Eigene .jvi fuer eine kopierte Maske, ihr Inhalt zeigt auf die Kopien. Liefert das XML fuer die .jop."""
    data = files[mask_file(document.path.parent, src)]
    data = re.sub(rb'(<Object JVS-ID=")(\d+)(")', lambda m: m[1] + b"%d" % ids.get(int(m[2]), int(m[2])) + m[3], data)
    path = new_file(document, files, name, replace_values(data, None, {"General.ObjectID": str(ids[src.id])}))
    xml = re.sub(r'\sJVS-RefCount="\d+"', "", xml, count=1)
    return re.sub(r'(<Property Name="Path">\s*<Value>)[^<]*', lambda m: f"{m[1]}.\\{path}", xml, count=1)


def drop(document, files: dict, src):
    """Nimmt die Maske aus dem Projekt. Die .jvi bleibt auf der Platte liegen."""
    path = mask_file(document.path.parent, src)
    del files[path]
    data = files[document.path]
    for item in reversed(_items(data)):
        if item[1].decode("utf-8").lower() == src.props["Model.Path"].lower():
            begin = data.rfind(b"\n", 0, item.start()) + 1
            end = data.find(b"\n", item.end()) + 1
            data = data[:begin] + data[end:]
    files[document.path] = data


def set_link(document, src, prop: str, target: int) -> dict:
    """Verweis, der in der .jvi steht. Die Startmaske des Working Sets steht auch in der .jvp."""
    path = mask_file(document.path.parent, src)
    files = {**document.files, path: replace_values(document.files[path], None, {f"General.{prop}": str(target)})}
    if prop == "ActiveMask":
        page = document.sources[target].props["Model.Path"].encode()
        files[document.path], count = re.subn(rb'(<JetView-Project\b[^>]*\sStartPage=")[^"]*', lambda m: m[1] + page, files[document.path], count=1)
        if not count:
            raise EditError(tr("In der .jvp fehlt die Startmaske"))
    return files
