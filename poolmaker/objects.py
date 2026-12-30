"""Objekte anlegen, loeschen, umbenennen und Verweise setzen.

Jede Funktion bekommt das Dokument und liefert die geaenderten Dateien, das Dokument baut daraus neu."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import masks, structure
from .edit import locate, replace_values
from .fields import EditError, Field, place_values
from .iop import SINCE, TYPES
from .language import tr
from .project import mask_file
from .relations import CHILDREN
from .validate import WINDOW_REFS, WINDOW_TYPES
from .templates import label, template


@dataclass(frozen=True)
class Kind:
    """Was sich anlegen laesst. first: erste ID wie in der .jot."""
    key: str     # Name der Vorlage
    name: str    # deutsch, angezeigt wird title
    type: int
    first: int
    base: str    # Anfang des Namens
    needs: tuple = ()  # Projektklassen, ohne die es nicht geht

    @property
    def title(self) -> str:
        return tr(self.name)


KINDS = {kind.key: kind for kind in (
    Kind("CGroup", "Container", 3, 3000, "Container"),
    Kind("CButton", "Taste (Button)", 6, 6000, "Button"),
    Kind("COutputText", "Text", 11, 11000, "OutputString", ("CFontStyle",)),
    Kind("COutputNumber", "Zahl", 12, 12000, "OutputNumber", ("CFontStyle",)),
    Kind("CInputText", "Texteingabe", 8, 8000, "InputString", ("CFontStyle",)),
    Kind("CInputNumber", "Zahleneingabe", 9, 9000, "InputNumber", ("CFontStyle",)),
    Kind("CCheckBox", "Ja/Nein-Eingabe (Input Boolean)", 7, 7000, "InputBoolean", ("CFontStyle",)),
    Kind("CInputList", "Auswahlliste (Input List)", 10, 10000, "InputList"),
    Kind("COutputList", "Ausgabeliste (Output List)", 37, 37000, "OutputList"),
    Kind("CLine", "Linie", 13, 13000, "Line", ("CLineStyle",)),
    Kind("CRectangle", "Rechteck", 14, 14000, "Rectangle", ("CLineStyle",)),
    Kind("CEllipse", "Ellipse", 15, 15000, "Ellipse", ("CLineStyle",)),
    Kind("CPolygon", "Polygon", 16, 16000, "Polygon", ("CLineStyle",)),
    Kind("CMeter", "Meter", 17, 17000, "Meter"),
    Kind("Bargraph", "Bargraph", 18, 18000, "Bargraph"),
    Kind("CArc", "Arched Bargraph", 19, 19000, "ArchedBargraph"),
    Kind("CAnimation", "Animation", 44, 44000, "Animation"),
    Kind("CPointer", "Object Pointer", 27, 27000, "ObjectPointer"),
    Kind("CSoftKey", "Softkey", 5, 5000, "SoftKey"),
    Kind("CNumberVariable", "Zahlenvariable", 21, 21000, "NumberVariable"),
    Kind("CStringVariable", "Textvariable", 22, 22000, "StringVariable"),
    Kind("CFontStyle", "Schrift", 23, 23000, "FontAttributes"),
    Kind("CLineStyle", "Linienart", 24, 24000, "LineAttributes"),
    Kind("CFillStyle", "Füllung", 25, 25000, "FillAttributes"),
    Kind("CMacro", "Makro", 28, 1, "Macro"),
)}
FIRST = {kind.type: kind.first for kind in KINDS.values()} | {20: 20000, 47: 47000}
DRAWN = [key for key, kind in KINDS.items() if kind.type < 21 and kind.type != 5 or kind.type in (27, 37, 44)]

_LINES = ("line", "Linienart", ("CLineStyle",), False)
_FILL = ("fill", "Füllung", ("CFillStyle",), True)
_FONT = ("font", "Schriftart", ("CFontStyle",), False)
_NUMBER = ("variable", "Variable", ("CNumberVariable",), True)
_TARGET = ("target_variable", "Variable für den Zielwert", ("CNumberVariable",), True)
_STRING = ("variable", "Variable", ("CStringVariable",), True)
_KEYS = ("soft_key_mask", "Soft Key Mask", ("CSoftKeyMask",), True)
_NAMED = ("name", "Angezeigter Name", ("COutputText", "CPointer"), False)
_ICON = ("icon", "Symbol", ("CGroup", "COutputText", "COutputNumber", "CLine", "CRectangle", "CEllipse", "CPolygon", "CMeter", "Bargraph", "CArc", "CImage",
                            "CPointer", "CGraphicsContext", "COutputList"), True)
WINDOW_PARTS = {12: "COutputNumber", 11: "COutputText", 9: "CInputNumber", 8: "CInputText", 18: "Bargraph", 6: "CButton"}
# Verweise je Projektklasse: Feld im Pool, Titel, Klassen des Ziels, leer erlaubt
REFERENCES = {
    "COutputText": (_FONT, _STRING), "COutputNumber": (_FONT, _NUMBER), "CInputNumber": (_FONT, _NUMBER),
    "CInputText": (_FONT, _STRING, ("input_attributes", "Eingaberegel", ("CInputAttribute", "CExtendedInputAttribute"), True)),
    "CLine": (_LINES,), "CRectangle": (_LINES, _FILL), "CEllipse": (_LINES, _FILL), "CPolygon": (_LINES, _FILL),
    "CDataMask": (_KEYS,), "CAlarmMask": (_KEYS,),
    "CWorkingSet": (("active_mask", "Startmaske", ("CDataMask", "CAlarmMask"), False),),
    "Bargraph": (_NUMBER, _TARGET), "CArc": (_NUMBER, _TARGET), "CMeter": (_NUMBER,), "CPointer": (("target", "Ziel", (), True),),
    "CCheckBox": (("foreground", "Schriftart", ("CFontStyle",), False), _NUMBER), "CInputList": (_NUMBER,), "COutputList": (_NUMBER,),
    "CWindowMask": (_NAMED, ("title", "Titel", ("COutputText", "CPointer"), True), _ICON), "CKeyGroup": (_NAMED, _ICON),
    "CAuxPointer": (("target", "Ziel", ("CAuxFunction", "CAuxInput"), True),),
}
NONE = "keine"
NAME = Field("name", "Name", "", "name")
MASKS = {"CWorkingSet", "CDataMask", "CAlarmMask", "CSoftKeyMask", "CWindowMask", "CKeyGroup"}  # haben eine eigene Datei


def _jop(document) -> Path:
    return document.path.with_suffix(".jop")


def _kind_of(src) -> str:
    return "Bargraph" if src.cls == "CRectangle" and "Bargraph.Type" in src.props else src.cls


# --- Anlegen ------------------------------------------------------------
def blocker(document, parent: int, kind: int) -> int | None:
    """Das Objekt, das so ein Kind verbietet (Tabelle A.2), sonst None.

    Container und Object Pointer heben die Regeln darum herum nicht auf (NOTE 2 und 3): Liegt ein
    Container im Working Set, darf auch in ihn keine Taste."""
    seen, todo = {parent}, [parent]
    while todo:
        oid = todo.pop()
        obj = document.objects[oid]
        if obj.type != 27 and CHILDREN.get(obj.type, {}).get(kind, 99) > document.vt:
            return oid
        if obj.type in (3, 27):
            above = {user for user, word in document.users.get(oid, ())
                     if word == "Kind" or word == "Ziel" and document.objects[user].type == 27} - seen
            seen |= above
            todo += above
    return None


def accepts(document, parent: int, kind: Kind) -> bool:
    return blocker(document, parent, kind.type) is None


def check_parent(document, parent: int, kinds):
    """Wirft EditError, wenn eines dieser Kinder (Objekttypen) dort nicht erlaubt ist."""
    for kind in kinds:
        refused = blocker(document, parent, kind)
        if refused is not None:
            raise EditError(tr("{value} ist in {name} ({type_name}) nicht erlaubt", value=TYPES[kind][0], name=document.name(refused),
                               type_name=document.objects[refused].type_name))


def check_version(document, kind: int):
    if SINCE.get(kind, 2) > document.vt:
        raise EditError(tr("{type_name} gibt es erst ab VT-Version {since}, das Projekt ist für Version {vt}", type_name=TYPES[kind][0],
                           since=SINCE[kind], vt=document.vt))


def free_id(document, kind: int, taken=()) -> int:
    """Hinter der hoechsten ID dieses Objekttyps, sonst die erste freie."""
    used = {*document.sources, *document.reserved, *taken}
    if kind == 28:  # hoehere IDs kennen Ereignisse erst ab VT5
        found = next((oid for oid in range(1, 256) if oid not in used), None)
        if found is None:
            raise EditError(tr("Für Makros ist keine ID bis 255 mehr frei"))
        return found
    first = FIRST.get(kind, kind * 1000)
    mine = [oid for oid, obj in document.objects.items() if first <= oid < first + 1000 and obj.type == kind]
    for start in (max([*mine, *(i for i in taken if first <= i < first + 1000)], default=first - 1) + 1, first, 1):
        found = next((oid for oid in range(start, 65535) if oid not in used), None)
        if found is not None:
            return found
    raise EditError(tr("Es ist keine Objekt-ID mehr frei"))


def free_name(document, base: str) -> str:
    names = {name.lower() for name in document.names.values()}
    return next(name for name in (base, *(f"{base}_{i}" for i in range(2, 70000))) if name.lower() not in names)


def free_key_code(document, taken=()) -> int:
    used = {*taken} | {obj["key_code"] for obj in document.objects.values() if obj.type in (5, 6)}
    return next((code for code in range(1, 256) if code not in used), 1)


def new_object(document, files: dict, kind: Kind, taken: list[int]) -> int:
    """Haengt das Objekt mit dem, was es braucht, an die .jop an."""
    refs = []
    for cls in kind.needs:
        uses = Counter({oid: len(document.users.get(oid, ())) for oid, src in document.sources.items() if src.cls == cls})
        # die am meisten verwendete Schrift oder Linienart passt am ehesten zum Projekt
        refs.append(uses.most_common(1)[0][0] if uses else new_object(document, files, KINDS[cls], taken))
    oid = free_id(document, kind.type, taken)
    taken.append(oid)
    xml = template(kind.key).replace('JVS-ID="0"', f'JVS-ID="{oid}"', 1)
    xml = xml.replace('ObjectName=""', f'ObjectName="{free_name(document, f"{kind.base}_{oid}")}"', 1)
    jop = _jop(document)
    data = structure.add_object(files[jop], xml)
    if kind.type in (5, 6):
        data = replace_values(data, oid, {"KeyCode": str(free_key_code(document))})
    for ref in refs:
        data = structure.add_ref(data, oid, ref)
    files[jop] = data
    return oid


def label_of(cls: str) -> str:
    """So heissen Kinder dieser Klasse in der Projektdatei."""
    return {"CGroup": "Group", "COutputText": "Text", "COutputNumber": "Text", "CInputText": "Edit", "CInputNumber": "Edit",
            "CCheckBox": "Checkbox"}.get(cls, cls[1:])


def add_proxy(document, data: bytes, parent: int, label: str, oid: int, left: int, top: int) -> bytes:
    data, number = structure.new_proxy(data, label, oid, left, top, document.reserved)
    return structure.add_ref(data, parent, number)


def _count(data: bytes, oid: int) -> int:
    """Kinder eines Objekts nach dem Stand in der .jop."""
    return len(re.findall(r'<Object JVS-ID="\d{7,}"\s*/>', structure.objects_xml(data)[oid]))


def _pictures(data: bytes, oid: int, before: int) -> bytes:
    """Eine Animation nennt ihr erstes und letztes Bild. Lief sie bis zum letzten Kind, tut sie das auch danach."""
    end, spans = max(_count(data, oid) - 1, 0), locate(data, oid)
    now = {key: int(data[slice(*spans[key][:2])]) for key in ("IndexFirstChild", "IndexLastChild", "IndexDefaultChild")}
    new = {key: min(value, end) for key, value in now.items()}
    if now["IndexLastChild"] == max(before - 1, 0):
        new["IndexLastChild"] = end
    return replace_values(data, oid, {key: str(value) for key, value in new.items() if value != now[key]})


def place(document, files: dict, cls: str, label: str, oid: int, parent: int, x: int, y: int):
    """Setzt das Objekt als letztes Kind ein, es liegt also vorn."""
    src = document.sources[parent]
    values = place_values(src, x, y, "Proxy")  # prueft auch die Grenzen
    left, top = int(values["Proxy.Left"]), int(values["Proxy.Top"])
    jop = _jop(document)
    if "Model.Path" not in src.props:
        before = _count(files[jop], parent) if src.cls == "CAnimation" else 0
        files[jop] = add_proxy(document, files[jop], parent, label, oid, left, top)
        if src.cls == "CAnimation":
            files[jop] = _pictures(files[jop], parent, before)
        return
    path = mask_file(document.path.parent, src)
    data = files[path]
    ids = structure.component_ids(data)
    orders = [int(data[slice(*locate(data, key, True)["ZOrder"][:2])]) for key in ids]
    key = structure.free_component_id(data)
    designator = len(ids) if src.cls in ("CSoftKeyMask", "CKeyGroup") else None
    files[path] = structure.add_component(data, structure.component(key, cls, label, oid, left, top, max(orders, default=-1) + 1, designator))


def insert(document, key: str, parent: int | None, x=0, y=0) -> tuple[dict, int]:
    """Neues Objekt, mit parent gleich als dessen Kind. Liefert Dateien und ID."""
    kind, files = KINDS[key], dict(document.files)
    check_version(document, kind.type)
    if parent is not None:
        check_parent(document, parent, [kind.type])
    oid = new_object(document, files, kind, [])
    if parent is not None:
        if document.objects[parent].type in (4, 35):  # dort zaehlt nur die Reihenfolge
            x, y = next_key(document.sources[parent].children, document.sizes)
        place(document, files, *label(kind.key), oid, parent, x, y)
    return files, oid


def next_key(children, sizes) -> tuple[int, int]:
    """Platz der naechsten Taste im Projekt. Im Pool zaehlt nur die Reihenfolge."""
    if not children:
        return 0, 0
    step = int(children[1].y - children[0].y) if len(children) > 1 else sizes["key"][1]
    x, y = int(children[-1].x), int(children[-1].y) + (step if step > 0 else sizes["key"][1])
    return (x, y) if y + sizes["key"][1] <= max(sizes["mask"][1], step * 6) else (max(x - sizes["key"][0], 0), int(children[0].y))


# --- Loeschen -----------------------------------------------------------
def _orphans(document, start: list[int], gone: Counter, without=()) -> list[int]:
    """Was wegfaellt: die Objekte ohne weitere Verwendung und ihr Inhalt, soweit ihn sonst niemand braucht.

    Schriften, Variablen, Bilder und Makros sind kein Inhalt und bleiben. without: zaehlt nicht als Verwendung."""
    dead, todo = [], list(start)
    while todo:
        oid = todo.pop(0)
        if oid in dead or oid not in document.objects:
            continue
        left = Counter(user for user, _ in document.users.get(oid, ()) if user not in dead and user != oid and user not in without)
        left.subtract({user: count for (user, child), count in gone.items() if child == oid and user not in dead})
        if any(count > 0 for count in left.values()):
            continue
        dead.append(oid)
        if document.sources[oid].cls not in ("CPointer", "CAuxPointer"):  # das Ziel eines Zeigers ist kein Inhalt
            todo += [placement.target for placement in document.sources[oid].children]
    return dead


def remove_places(document, places: list[tuple[int, int]]) -> tuple[dict, list[int]]:
    """Nimmt Kinder heraus: (Elternobjekt, Platz). Was danach niemand mehr verwendet, wird geloescht."""
    files, gone, targets = dict(document.files), Counter(), []
    for parent, slot in sorted(set(places), reverse=True):
        src = document.sources[parent]
        placement = src.children[slot]
        gone[parent, placement.target] += 1
        targets.insert(0, placement.target)
        if placement.file is None:
            jop = _jop(document)
            before = _count(files[jop], parent) if src.cls == "CAnimation" else 0
            files[jop] = structure.remove_object(structure.replace_ref(files[jop], parent, int(placement.key), None), int(placement.key))
            if src.cls == "CAnimation":
                files[jop] = _pictures(files[jop], parent, before)
        else:
            if src.cls in ("CSoftKeyMask", "CKeyGroup"):
                files[placement.file] = _close_gap(files[placement.file], slot)
            files[placement.file] = structure.remove_component(files[placement.file], placement.key)
    dead = _orphans(document, targets, gone)
    drop(document, files, dead)
    return files, dead


def _close_gap(data: bytes, slot: int) -> bytes:
    """Softkeys: Die folgenden Tasten ruecken im Projekt um einen Platz vor."""
    names = ("Proxy.Top", "Proxy.Left", "Proxy.Transform", "SoftkeymaskDesignatorNo")
    ids = structure.component_ids(data)
    spans = [locate(data, key, True) for key in ids]
    values = [{name: data[slice(*span[name][:2])].decode("ascii").strip() for name in names if name in span} for span in spans]
    for index in range(slot + 1, len(ids)):
        data = replace_values(data, ids[index], {name: value for name, value in values[index - 1].items() if name in values[index]}, True)
    return data


def drop(document, files: dict, dead: list[int]):
    from . import pictures  # braucht selbst dieses Modul
    jop = _jop(document)
    for oid in dead:
        src = document.sources[oid]
        if src.cls in MASKS:
            masks.drop(document, files, src)
        for key in {placement.key for placement in src.children} if src.cls not in MASKS else ():
            files[jop] = structure.remove_object(files[jop], int(key))
        files[jop] = structure.remove_object(files[jop], oid)
    if dead:
        pictures.drop_file(document, files, dead)
        files[jop] = structure.drop_stray_proxies(files[jop], dead)


def _default_objects(document) -> str:
    """Die .jod nennt Schriften und Linien, die neue Objekte bekommen."""
    path = document.path.with_suffix(".jod")
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def _keep_default(document, oid: int, what: str):
    if f'JVS-ID="{oid}"' in _default_objects(document):
        raise EditError(tr("{name} ist im Projekt als Vorgabe für neue Objekte eingetragen und lässt sich hier deshalb nicht {what}",
                           name=document.name(oid), what=what))


def remove_object(document, oid: int) -> tuple[dict, list[int]]:
    """Loescht ein Objekt, das nirgends mehr verwendet wird."""
    if document.sources[oid].cls in MASKS - masks.KINDS.keys():
        raise EditError(tr("{name} lässt sich nicht löschen", name=document.name(oid)))
    users = list(dict.fromkeys(user for user, _ in document.users.get(oid, ()) if user != oid))
    # Makros, die nur im Inhalt selbst haengen, halten es nicht fest. Sie fallen mit weg
    inner = [user for user in users if document.objects[user].type == 28 and user != oid]
    dead = _orphans(document, [oid], Counter(), inner)
    while True:
        kept = [macro for macro in inner if document.users.get(macro) and {user for user, _ in document.users[macro]} <= {*dead, *inner}]
        if kept == inner:
            break
        inner = kept
        dead = _orphans(document, [oid], Counter(), inner)
    users = [user for user in users if user not in inner]
    if users:
        names = ", ".join(document.name(user) for user in users[:5]) + (" ..." if len(users) > 5 else "")
        raise EditError(tr("{name} wird noch verwendet von: {names}", name=document.name(oid), names=names))
    _keep_default(document, oid, tr("löschen"))
    files, dead = dict(document.files), [*dead, *inner]
    drop(document, files, dead)
    return files, dead


# --- Name und Verweise --------------------------------------------------
def rename(document, oid: int, name: str) -> dict:
    name = name.strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", name):
        raise EditError(tr("Name \"{name}\": erlaubt sind Buchstaben ohne Umlaute, Ziffern und _, vorn keine Ziffer", name=name))
    if name.lower() in {other.lower() for key, other in document.names.items() if key != oid}:
        raise EditError(tr("Den Namen {name} gibt es schon", name=name))
    _keep_default(document, oid, tr("umbenennen"))
    jop = _jop(document)
    return {**document.files, jop: structure.rename(document.files[jop], oid, name)}


def references(document, oid: int) -> list[Field]:
    """Verweise, die sich aendern lassen, mit den moeglichen Zielen als Auswahl."""
    src, found = document.sources[oid], []
    entries = [(*entry, -1) for entry in REFERENCES.get(_kind_of(src), ())]
    if src.cls in ("CInputList", "COutputList"):
        count = len(src.children)
        entries += [("items", tr("Eintrag {number}", number=slot + 1) if slot < count else tr("Weiterer Eintrag"), None, True, slot)
                    for slot in range(min(count + 1, 255))]
    if src.cls == "CWindowMask":
        kind = int(src.mask["WindowType"])
        entries += [("refs", tr("Inhalt {number}", number=slot + 1), (WINDOW_PARTS[WINDOW_TYPES[kind][slot]],), True, slot)
                    for slot in range(WINDOW_REFS.get(kind, 0))]
    for key, title, classes, empty, slot in entries:
        if src.cls in MASKS and masks.link_property(src.cls, key, slot) not in src.mask:
            continue
        if classes:
            targets = [i for i, s in document.sources.items() if _kind_of(s) in classes]
        elif classes is None:  # was als Kind erlaubt ist, aber keine Liste in sich selbst
            targets = [i for i, o in document.objects.items() if i != oid and CHILDREN[document.objects[oid].type].get(o.type, 99) <= document.vt]
        else:
            targets = [i for i, o in document.objects.items() if i != oid and (o.type in range(3, 21) or o.type in (31, 32, 36, 37, 44, 48))
                       and o.type != 4]
        names = Counter(document.name(i) for i in targets)
        pairs = [(str(i), document.name(i) if names[document.name(i)] == 1 else f"{document.name(i)} ({i})") for i in targets]
        pairs.sort(key=lambda pair: pair[1].lower())
        found.append(Field(key, title, "", "ref", choices=((("-1", tr(NONE)),) if empty else ()) + tuple(pairs), slot=slot))
    return found


def _set_entry(document, data: bytes, src, slot: int, target: int) -> bytes:
    """Eintrag einer Liste setzen, anhaengen oder herausnehmen (target < 0). Im Projekt liegt er wie ein Kind an 0, 0."""
    old = int(src.children[slot].key) if slot < len(src.children) else None
    if target < 0:
        return data if old is None else structure.remove_object(structure.replace_ref(data, src.id, old, None), old)
    label = label_of(document.sources[target].cls)
    if old is None:
        return add_proxy(document, data, src.id, label, target, 0, 0)
    data, number = structure.new_proxy(data, label, target, 0, 0, document.reserved)
    return structure.remove_object(structure.replace_ref(data, src.id, old, number), old)


def set_reference(document, oid: int, field: Field, text: str) -> dict:
    target = next((int(raw) for raw, title in field.choices if title == text), None)
    if target is None:
        raise EditError(tr("{label}: \"{text}\" gibt es nicht", label=field.label, text=text))
    src, jop = document.sources[oid], _jop(document)
    if src.cls in MASKS:
        return masks.set_link(document, src, masks.link_property(src.cls, field.key, field.slot), target)
    data = document.files[jop]
    if field.slot >= 0:
        return {**document.files, jop: _set_entry(document, data, src, field.slot, target)}
    classes = next(entry[2] for entry in REFERENCES[_kind_of(src)] if entry[0] == field.key)
    if _kind_of(src) in ("Bargraph", "CArc"):
        prop = {"variable": "PosValVariableObjectID", "target_variable": "TargetValVariableObjectID"}[field.key]
        data = replace_values(data, oid, {prop: str(target)})
        others = {int(src.props.get(key) or -1) for key in ("PosValVariableObjectID", "TargetValVariableObjectID", "MinValVarObjectID",
                                                            "MaxValVarObjectID") if key != prop}
        old = int(src.props[prop] or -1)
        if old in src.refs and old not in others:
            data = structure.replace_ref(data, oid, old, None)
        if target >= 0 and target not in others and (target not in src.refs or target == old):
            data = structure.add_ref(data, oid, target)
        return {**document.files, jop: data}
    if src.cls in ("CPointer", "CAuxPointer"):  # das Ziel steht im Projekt wie ein Kind an 0, 0
        for placement in src.children:
            number = int(placement.key)
            data = structure.remove_object(structure.replace_ref(data, oid, number, None), number)
        if target >= 0:
            cls = document.sources[target].cls
            data = add_proxy(document, data, oid, label_of(cls), target, 0, 0)
        return {**document.files, jop: data}
    old = next((ref for ref in src.refs if not classes or ref in document.sources and document.sources[ref].cls in classes), None)
    if old is not None:
        data = structure.replace_ref(data, oid, old, target if target >= 0 else None)
    elif target >= 0:
        data = structure.add_ref(data, oid, target)
    return {**document.files, jop: data}
