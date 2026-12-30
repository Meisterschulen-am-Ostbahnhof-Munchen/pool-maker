"""Kopieren und nochmal verwenden im selben Projekt, Konzept in docs/kopieren.md."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape

from . import attributes, masks, structure
from .fields import EditError, decode_text, encode_text
from .language import tr
from .objects import MASKS, check_parent, free_id, free_key_code, label_of, next_key, place
from .project import PROXY_BASE, Placement

VARIABLES = {21, 22}
MACRO = 28
SHARED = {20, 23, 24, 25, 26, 38, 39, 45, 46}  # Bilder, Schriften, Linien, Fuellungen, Eingaberegeln, Farbtabellen
Root = tuple[int, int, int]                    # Objekt, x, y


@dataclass
class Plan:
    """new: diese Objekte entstehen neu. shared: diese bleiben gemeinsam. fixed: davon nicht umschaltbar."""
    roots: list[Root]
    new: list[int] = field(default_factory=list)
    shared: list[int] = field(default_factory=list)
    fixed: set[int] = field(default_factory=set)

    def needs_question(self, document) -> bool:
        return any(document.objects[oid].type in VARIABLES | {MACRO} for oid in [*self.new, *self.shared] if oid not in self.fixed)


def _numbers(src) -> list[int]:
    """Verweise, die im Projekt als Eigenschaft stehen, z. B. die Variable eines Bargraphs."""
    return [int(value) for key, value in src.props.items()
            if "." in key and key.endswith("ObjectID") and not key.endswith("ExternalObjectID") and re.fullmatch(r"\d+", value)]


def _macro_targets(document, oid: int) -> set[int]:
    from .document import links
    # "Gehe zu Maske 1" fuehrt auch aus der Kopie von Maske 1 dorthin
    return {target for target, word in links(document.objects[oid], document.objects) if word != "Makrobefehl 173"}


def plan(document, roots: list[Root], choice: dict[int, bool] | None = None) -> Plan:
    """Was beim Kopieren neu wird. choice: abweichende Wahl, Objekt -> neu."""
    choice = choice or {}
    for oid, *_ in roots:
        if oid not in document.objects:
            raise EditError(tr("Das kopierte Objekt gibt es nicht mehr"))
        if document.sources[oid].cls in MASKS - masks.KINDS.keys():
            raise EditError(tr("{name} lässt sich nicht kopieren", name=document.name(oid)))
    result = Plan(roots)
    new, seen = {oid: None for oid, *_ in roots}, {}
    result.fixed = set(new)
    todo = list(new)
    while True:
        while todo:
            src = document.sources[todo.pop(0)]
            pointer = src.cls in ("CPointer", "CAuxPointer")  # das Ziel bleibt gemeinsam, ausser es wird selbst kopiert
            targets = [(p.target, not pointer) for p in src.children] + [(i, True) for i in [*src.refs, *_numbers(src)]]
            for oid, inside in targets + [(macro, False) for _, macro in src.events]:
                if oid not in document.objects or oid in new:
                    continue
                kind = document.objects[oid].type
                locked = document.sources[oid].cls in MASKS
                if locked:
                    result.fixed.add(oid)
                if not locked and choice.get(oid, inside and kind not in SHARED | {MACRO}):
                    new[oid] = None
                    seen.pop(oid, None)
                    todo.append(oid)
                else:
                    seen[oid] = None
        # Ein Makro, das etwas Kopiertes anspricht, wirkte sonst weiter auf das Original
        for oid in list(seen):
            if document.objects[oid].type == MACRO and choice.get(oid, True) and _macro_targets(document, oid) & new.keys():
                new[oid] = None
                del seen[oid]
                todo.append(oid)
        if not todo:
            break
    result.new, result.shared = list(new), list(seen)
    return result


# --- Namen --------------------------------------------------------------
def _parts(document, oid: int) -> tuple[str, str, str] | None:
    """Name um seine letzte Zahl herum. None: keine Zahl, oder sie zaehlt nichts (Schrift 6x8, Linie red_3, Makro 025_perc, Bild Logo_256)."""
    kind = document.objects[oid].type
    if kind in (23, 24, 25, 26, 28, 38) or kind == 20 and not document.name(oid).endswith(str(oid)):
        return None
    found = re.fullmatch(r"(.*?)(\d+)(\D*)", document.name(oid))
    return found.groups() if found else None


def names(document, mapping: dict[int, int], roots: list[Root], taken: set[str], first=1) -> tuple[dict[int, str], int]:
    """Neue Namen und der Schritt. Alle Zahlen steigen um denselben Schritt, damit Taste und Text zusammenpassen.

    Den Schritt bestimmen die gewaehlten Objekte. Ist damit ein Name im Inhalt schon vergeben, kommt dort _2 dazu.
    taken: vergebene Namen klein geschrieben, die neuen kommen dazu. first 0: Freie Namen bleiben, wie sie sind."""
    counted, result = {}, {}
    for oid, new in mapping.items():
        parts = _parts(document, oid)
        if parts and int(parts[1]) == oid:  # Name aus Typ und ID, wie bei neuen Objekten
            result[oid] = f"{parts[0]}{new}{parts[2]}"
        elif parts:
            counted[oid] = parts
    leading, step = [oid for oid, *_ in roots if oid in counted] or list(counted), first
    while counted:
        found = {oid: f"{a}{int(number) + step:0{len(number)}d}{b}" for oid, (a, number, b) in counted.items()}
        lower = {found[oid].lower() for oid in leading}
        if len(lower) == len(leading) and not lower & taken:
            result |= found
            break
        step += 1
    for oid in dict.fromkeys([*leading, *mapping]):
        stem = name = result.get(oid) or document.name(oid)
        count = 1
        while name.lower() in taken:
            count += 1
            name = f"{stem}_{count}"
        taken.add(name.lower())
        result[oid] = name
    return result, step if counted else 0


def _text_of(document, oid: int) -> str | None:
    """Der eigene feste Text eines Objekts."""
    src = document.sources[oid]
    if document.objects[oid].type not in (8, 11, 22) or "Value" not in src.props or src.resource:
        return None
    return decode_text(src.props["Value"])


def _count_up(text: str, step: int, numbers: set[int] | None) -> str:
    """Zaehlt die letzte passende Zahl im Text weiter. numbers None: jede Zahl passt."""
    for found in reversed(list(re.finditer(r"\d+", text))):
        if numbers is None or int(found[0]) in numbers:
            return f"{text[:found.start()]}{int(found[0]) + step:0{len(found[0])}d}{text[found.end():]}"
    return text


def matching_texts(document, plan: Plan) -> bool:
    """Stehen Zahlen aus den Namen auch in den Texten, z. B. Button_Q01 mit "Q01"?"""
    numbers = _name_numbers(document, plan)
    return any(_count_up(text, 1, numbers) != text for text in (_text_of(document, oid) for oid in plan.new) if text)


def _name_numbers(document, plan: Plan) -> set[int]:
    parts = {oid: _parts(document, oid) for oid in plan.new}
    return {int(p[1]) for oid, p in parts.items() if p and int(p[1]) != oid}


# --- Einfuegen ----------------------------------------------------------
def _kinds(document, oid: int) -> set[int]:
    """Objekttypen, die im Elternobjekt erlaubt sein muessen, durch Container und Zeiger hindurch."""
    kinds, seen, todo = set(), set(), [oid]
    while todo:
        current = todo.pop()
        if current in seen or current not in document.objects:
            continue
        seen.add(current)
        obj = document.objects[current]
        kinds.add(obj.type)
        if obj.type in (3, 27):
            todo += document.children(current)
    return kinds


def fits(document, parent: int, roots: list[Root], origin=None) -> bool:
    """origin: das Projekt, aus dem die Objekte stammen, sonst dasselbe."""
    try:
        for oid, *_ in roots:
            check_parent(document, parent, _kinds(origin or document, oid))
    except EditError:
        return False
    return True


def _put(document, files: dict, roots: list[Root], ids: dict[int, int], parent: int, x: int, y: int, keys: list,
         origin=None):
    """Setzt die Objekte in ihrer alten Anordnung ein, die linke obere Ecke an x, y.
    keys: die Softkeys, die schon da sind, wird ergaenzt."""
    left, top = min(r[1] for r in roots), min(r[2] for r in roots)
    for oid, rx, ry in roots:
        px, py = x + rx - left, y + ry - top
        if document.objects[parent].type == 4:
            px, py = next_key(keys, document.sizes)
            keys.append(Placement(ids[oid], px, py))
        cls = (origin or document).sources[oid].cls
        place(document, files, cls, label_of(cls), ids[oid], parent, px, py)


def value_ids(commands: str, objects: dict, ids: dict[int, int]) -> str:
    """Setzt in den Befehlen eines Makros auch die Objekte um, die als neuer Wert eine blosse Zahl sind.
    objects: der Pool, zu dem die alten Nummern gehoeren."""
    def command(found):
        def number(name):
            value = re.search(rf'<Param Name="{name}"[^>]*>\s*(-?\d+)', found[0])
            return int(value[1]) if value else -1

        kind = int(found[1])
        target = attributes.target(objects, kind, (number("Object ID"), number("Attribute ID"), number("New Value"))) if kind in (168, 175) else None
        if target not in ids:
            return found[0]
        return re.sub(r'(<Param Name="New Value"[^>]*>\s*)\d+', rf"\g<1>{ids[target]}", found[0])

    return re.sub(r'<Command id="(\d+)".*?</Command>', command, commands, flags=re.S)


def _copy_xml(xml: str, oid: int, name: str | None, ids: dict[int, int], new_names: dict[int, str], objects: dict) -> str:
    """Ein Objekt mit neuer ID und neuem Namen, alle Verweise auf Kopiertes umgehaengt."""
    end = xml.index(">") + 1
    head, body = xml[:end], xml[end:]
    head = re.sub(r'(\sJVS-ID=")\d+"', rf'\g<1>{oid}"', head)
    head = re.sub(r'\sJVS-RefCount="\d+"', "", head)
    if name is not None:
        head = re.sub(r'(\sObjectName=")[^"]*"', rf'\g<1>{name}"', head)

    def swap(found):
        return f"{found[1]}{ids.get(int(found[2]), found[2])}{found[3]}"

    body = value_ids(body, objects, ids)  # vor den Zielen, solange die alten Nummern noch dastehen
    body = re.sub(r'(<Object JVS-ID=")(\d+)("\s*/>)', swap, body)
    cdata = r"\s*(?:<!\[CDATA\[)?\s*"
    body = re.sub(rf'(<Property Name="(?!External)\w*ObjectID">\s*<Value>{cdata})(\d+)(\D)', swap, body)
    body = re.sub(rf'(<Property Name="Macros">\s*<Value>{cdata})([\d,|\s]*\d)', lambda m: m[1] + "|".join(
        str(ids.get(int(n), n)) for n in re.findall(r"\d+", m[2])), body)

    def command(found):
        old = int(found[2])
        return f"{found[1]}{ids[old]} - {escape(new_names[old])}<" if old in ids else found[0]

    return head + re.sub(r"(<Param [^>]*>\s*)(\d+) - [^<]*<", command, body)


def paste(document, copied: Plan, parent: int | None, spots: list[tuple[int, int]], count_texts=False) -> tuple[dict, list[dict]]:
    """Legt je Stelle eine Kopie an, mit parent gleich als Kinder. Liefert Dateien und je Kopie alte ID -> neue ID.

    count_texts: auch Zahlen in Texten zaehlen weiter, und zwar die, die auch in den Namen stehen. Gibt es
    keine solche, die letzte Zahl in jedem Text."""
    if parent is not None:
        for oid, *_ in copied.roots:
            check_parent(document, parent, _kinds(document, oid))
    files, jop = dict(document.files), document.path.with_suffix(".jop")
    xml = structure.objects_xml(files[jop])
    numbers = _name_numbers(document, copied) if matching_texts(document, copied) else None
    taken_names, taken_ids, codes, parts, made = {name.lower() for name in document.names.values()}, [], [], [], []
    number = max([PROXY_BASE - 1, *xml, *document.reserved]) + 1
    for index in range(len(spots)):
        ids: dict[int, int] = {}
        for oid in copied.new:
            ids[oid] = free_id(document, document.objects[oid].type, taken_ids)
            taken_ids.append(ids[oid])
        new_names, step = names(document, ids, copied.roots, taken_names)
        for oid in copied.new:
            src, inner = document.sources[oid], dict(ids)
            for placement in src.children if src.cls not in MASKS else ():  # jede Lage steht in einem eigenen Proxy
                old = int(placement.key)
                inner[old] = number
                parts.append(_copy_xml(xml[old], number, None, ids, new_names, document.objects))
                number += 1
            text = _copy_xml(xml[oid], ids[oid], new_names[oid], inner, new_names, document.objects)
            if src.cls in MASKS:
                text = masks.copy(document, files, src, ids, new_names[oid], text)
            if document.objects[oid].type in (5, 6):
                codes.append(free_key_code(document, codes))
                text = re.sub(r'(<Property Name="KeyCode">\s*<Value>\D*?)\d+', rf"\g<1>{codes[-1]}", text, count=1)
            if count_texts:
                text = _new_text(text, _text_of(document, oid), step if numbers is not None else index + 1, numbers)
            parts.append(text)
        made.append(ids)
    files[jop] = structure.add_object(files[jop], "\n".join("\t\t" + part for part in parts))
    if parent is not None:
        keys = list(document.sources[parent].children)
        for ids, (x, y) in zip(made, spots):
            _put(document, files, copied.roots, ids, parent, x, y, keys)
    return files, made


def preview(document, copied: Plan, count: int, count_texts: bool) -> list[str]:
    """Je Kopie eine Zeile: Name des ersten Objekts und die Texte."""
    numbers = _name_numbers(document, copied) if matching_texts(document, copied) else None
    taken_names, taken_ids, rows = {name.lower() for name in document.names.values()}, [], []
    for index in range(count):
        ids = {}
        for oid in copied.new:
            ids[oid] = free_id(document, document.objects[oid].type, taken_ids)
            taken_ids.append(ids[oid])
        found, step = names(document, ids, copied.roots, taken_names)
        texts = [text for text in (_text_of(document, oid) for oid in copied.new) if text]
        if count_texts:
            texts = [_count_up(text, step if numbers is not None else index + 1, numbers) for text in texts]
        shown = ", ".join(f"\"{text[:20]}\"" for text in texts[:3])
        rows.append(found[copied.roots[0][0]] + (tr(" mit {shown}", shown=shown) if shown else ""))
    return rows


def _new_text(xml: str, old: str | None, step: int, numbers: set[int] | None) -> str:
    """Setzt den weitergezaehlten Text ein. Er steht im Projekt doppelt (Text und Value)."""
    new = _count_up(old, step, numbers) if old else old
    if new == old:
        return xml
    for name in ("Text", "Value"):
        xml = re.sub(rf'(<Property Name="{name}">\s*<Value>\s*(?:<!\[CDATA\[)?)[A-Za-z0-9+/=\s]*', lambda m: m[1] + encode_text(new), xml, count=1)
    return re.sub(r'(<Property Name="Length">\s*<Value>)\d+', rf"\g<1>{len(new)}", xml, count=1)


def reuse(document, roots: list[Root], parent: int, x: int, y: int) -> dict:
    """Dieselben Objekte an einer weiteren Stelle."""
    above, todo = {parent}, [parent]
    while todo:
        for user, word in document.users.get(todo.pop(), ()):
            if user not in above and not word.startswith("Makro"):
                above.add(user)
                todo.append(user)
    for oid, *_ in roots:
        if oid not in document.objects:
            raise EditError(tr("Das kopierte Objekt gibt es nicht mehr"))
        if oid in above:
            raise EditError(tr("{name} kann sich nicht selbst enthalten", name=document.name(oid)))
        check_parent(document, parent, _kinds(document, oid))
    files = dict(document.files)
    _put(document, files, roots, {oid: oid for oid, *_ in roots}, parent, x, y, list(document.sources[parent].children))
    return files
