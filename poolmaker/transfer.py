"""Kopieren in ein anderes Projekt, Konzept in docs/kopieren.md.

origin ist das Projekt, aus dem kopiert wird, document das, in das eingefuegt wird. Im Unterschied zum Kopieren
im selben Projekt muss alles mit, was das Kopierte braucht. Gleichwertiges, das es im Ziel schon gibt, wird benutzt."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from html import escape, unescape
from pathlib import PureWindowsPath

from . import attributes, masks, structure
from .copying import MACRO, SHARED, VARIABLES, Root, _kinds, _numbers, _put, names, value_ids
from .edit import replace_values
from .fields import EditError
from .iop import serialize
from .language import tr
from .macros import COMMAND_TABLE, _id, _key
from .objects import MASKS, check_parent, free_id, free_key_code
from .project import PROXY_BASE, mask_file
from .relations import CHILDREN
from .validate import REFS, validate

COMMON = SHARED | {42}  # Gleiches wird im Ziel gemeinsam benutzt, 42: External Reference NAME


@dataclass
class Plan:
    """new: entsteht neu. known: dafuer steht im Ziel ein vorhandenes Objekt. missing: Makroziele, die nicht mitkommen.
    options: umschaltbar, mit dem vorhandenen Objekt im Ziel (None: es gibt keines)."""
    roots: list[Root]
    new: list[int] = field(default_factory=list)
    known: dict[int, int] = field(default_factory=dict)
    missing: list[int] = field(default_factory=list)
    options: dict[int, int | None] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _macro_refs(origin, oid: int) -> list[tuple[int, bool]]:
    """Worauf die Befehle zeigen. True: gehoert zum Makro und kommt mit, z. B. eine Variable oder Schrift."""
    found = []
    for number, sub, params in origin.sources[oid].commands:
        command = COMMAND_TABLE.get(_key(number, sub))
        for param in command.params if command else ():
            target = origin.objects.get(_id(params.get(param.name, "-1"))) if param.kind == "ref" else None
            if target:
                found.append((target.id, target.type in VARIABLES | COMMON | {MACRO}))
        shown = _value(origin, number, params)
        if shown is not None:
            found.append((shown, True))
    return found


def _value(origin, number: int, params: dict) -> int | None:
    """Objekt, das ein Befehl als neuen Wert einsetzt, z. B. "Zahlenwert aendern" an einem Object Pointer."""
    if number not in (168, 175):
        return None
    value = attributes.target(origin.objects, number, (_id(params["Object ID"]), int(params.get("Attribute ID") or 0), int(params["New Value"] or 0)))
    return value if value in origin.objects else None


def _same(origin, document, old: int, new: int) -> bool:
    """Gleicher Inhalt im Pool, Verweise gelten als gleich, wenn ihre Ziele es sind."""
    a, b = origin.objects[old], document.objects[new]
    if a.type != b.type or a.values.keys() != b.values.keys():
        return False
    for key, value in a.values.items():
        other = b[key]
        if key == "macros" and (value or other):
            return False
        if key in REFS.get(a.type, ()) and value in origin.objects and other in document.objects:
            if not _same(origin, document, value, other):
                return False
        elif value != other:
            return False
    return True


def _commands(document, oid: int, ids: dict | None = None) -> list | None:
    """Die Befehle zum Vergleichen, Ziele als ID. ids: umgerechnet ins andere Projekt, None wenn eines dort neu ist."""
    result = []
    for number, sub, params in document.sources[oid].commands:
        command, values = COMMAND_TABLE.get(_key(number, sub)), {}
        if command is None:
            return None
        for param in command.params:
            values[param.name] = value = params.get(param.name, param.default)
            if param.kind == "ref":
                values[param.name] = _id(value) if ids is None or _id(value) < 0 else ids.get(_id(value))
                if values[param.name] is None:
                    return None
        shown = _value(document, number, params)
        if ids is not None and shown is not None:
            if shown not in ids:
                return None
            values["New Value"] = str(ids[shown])
        result.append((number, sub, values))
    return result


def _twin(origin, document, oid: int, numbered=True) -> int | None:
    """Gleicher Name und Typ im Ziel. numbered False: Namen aus Typ und ID zaehlen nicht, die gleichen sich zufaellig."""
    name = origin.name(oid)
    if not numbered and re.search(rf"(?<!\d){oid}$", name):
        return None
    return next((i for i, obj in document.objects.items()
                 if obj.type == origin.objects[oid].type and document.name(i).lower() == name.lower()), None)


def _equal(origin, document, oid: int) -> int | None:
    """Gleichwertiges Objekt im Ziel, am liebsten mit gleichem Namen, sonst das am meisten verwendete."""
    found = [i for i, obj in document.objects.items() if obj.type == origin.objects[oid].type and _same(origin, document, oid, i)]
    return max(found, key=lambda i: (document.name(i).lower() == origin.name(oid).lower(), len(document.users.get(i, ()))), default=None)


def _color_tables(document) -> list:
    """Die Farbtabellen, die das Working Set beim Laden einstellt."""
    return [document.objects[i].values["colors"] for obj in document.pool if obj.type == 47
            for i in (obj["colour_map"], obj["colour_palette"]) if i in document.objects]


def plan(origin, document, roots: list[Root], choice: dict[int, bool] | None = None) -> Plan:
    """Was mitkommt. choice: abweichende Wahl, Objekt -> neu."""
    choice = choice or {}
    for oid, *_ in roots:
        if oid not in origin.objects:
            raise EditError(tr("Das kopierte Objekt gibt es nicht mehr"))
        if origin.sources[oid].cls in MASKS - {"CDataMask", "CAlarmMask", "CSoftKeyMask"}:
            raise EditError(tr("{name} lässt sich nicht kopieren", name=origin.name(oid)))
    result, chosen = Plan(roots), {oid for oid, *_ in roots}
    new, outside, todo = dict.fromkeys(chosen), {}, [oid for oid, *_ in roots]
    known = {i: j for i, a in origin.objects.items() for j, b in document.objects.items() if a.type == b.type == 0}

    def visit(oid):
        if oid not in origin.objects or oid in new or oid in known:
            return
        kind, candidate = origin.objects[oid].type, None
        if kind in COMMON:
            candidate = _equal(origin, document, oid)
        elif kind in VARIABLES or kind == 4:
            candidate = _twin(origin, document, oid)
        if candidate is not None:
            result.options[oid] = candidate
        if candidate is not None and not choice.get(oid, kind not in COMMON):
            known[oid] = candidate
        else:
            new[oid] = None
            todo.append(oid)

    while todo:
        while todo:
            oid = todo.pop(0)
            src, obj = origin.sources[oid], origin.objects[oid]
            if obj.type == MACRO:
                for target, inside in _macro_refs(origin, oid):
                    if inside:
                        visit(target)
                    else:
                        outside[target] = None
                continue
            for target in [*(p.target for p in src.children), *src.refs, *_numbers(src), obj.values.get("soft_key_mask"), obj.values.get("reference"),
                           *(macro for _, macro in src.events)]:
                visit(target)
        for oid in outside:  # erst jetzt steht fest, was davon ohnehin mitkommt
            if oid not in new and origin.objects[oid].type in (1, 2, 4) and choice.get(oid):
                visit(oid)
                if oid in known:
                    del known[oid]
                    new[oid] = None
                    todo.append(oid)
    missing = []
    for oid in outside:
        if oid not in new and oid not in known:
            twin = _twin(origin, document, oid, numbered=False)
            if twin is None:
                missing.append(oid)
            else:
                known[oid] = twin
        if origin.objects[oid].type in (1, 2, 4) and oid not in chosen:
            result.options[oid] = _twin(origin, document, oid, numbered=False)
    # Makros, die im Ziel genau so schon da sind
    there = {i: _commands(document, i) for i, obj in document.objects.items() if obj.type == MACRO}
    waiting = [oid for oid in new if origin.objects[oid].type == MACRO and oid not in chosen and origin.sources[oid].commands]
    while True:
        found = []
        for oid in waiting:
            wanted = _commands(origin, oid, {**known, **dict.fromkeys(missing, -1)})
            match = [i for i, commands in there.items() if wanted is not None and commands == wanted]
            if match:
                result.options[oid] = twin = min(match, key=lambda i: document.name(i).lower() != origin.name(oid).lower())
                if not choice.get(oid):
                    found.append(oid)
                    known[oid] = twin
                    del new[oid]
        waiting = [oid for oid in waiting if oid not in result.options]
        if not found:
            break
    result.new, result.known, result.missing = list(new), known, missing
    if _color_tables(origin) != _color_tables(document):
        result.notes.append(tr("Die Projekte haben verschiedene Farbtabellen, darum können Farben hier anders aussehen"))
    return result


# --- Einfuegen ----------------------------------------------------------
def _new_id(origin, document, oid: int, taken: list[int]) -> int:
    """Dieselbe ID, wenn sie frei ist, damit das Programm des Steuergeraets weiter passt."""
    if oid not in document.sources and oid not in document.reserved and oid not in taken and (origin.objects[oid].type != MACRO or oid <= 255):
        return oid
    return free_id(document, origin.objects[oid].type, taken)


def _adopt(xml: str, oid: int, name: str | None, ids: dict[int, int], new_names: dict[int, str], objects: dict) -> str:
    """Ein Objekt aus dem anderen Projekt. Was hier keine Entsprechung hat, darf nicht stehen bleiben: Die alte
    Nummer gehoert hier vielleicht zu etwas anderem. objects: der Pool im anderen Projekt."""
    end = xml.index(">") + 1
    head, body = xml[:end], value_ids(xml[end:], objects, ids)
    head = re.sub(r'\sJVS-RefCount="\d+"', "", re.sub(r'(\sJVS-ID=")\d+"', rf'\g<1>{oid}"', head))
    if name is not None:
        head = re.sub(r'(\sObjectName=")[^"]*"', rf'\g<1>{name}"', head)
    body = re.sub(r'([ \t]*<Object JVS-ID=")(\d+)("\s*/>[ \t]*\n?)', lambda m: f"{m[1]}{ids[int(m[2])]}{m[3]}" if int(m[2]) in ids else "", body)
    cdata = r"\s*(?:<!\[CDATA\[)?\s*"
    body = re.sub(rf'(<Property Name="(?:(?!External)\w*ObjectID|ExternalReferenceNameID)">\s*<Value>{cdata})(\d+)(?=\D)', lambda m: f"{m[1]}{ids.get(int(m[2]), -1)}", body)
    body = re.sub(rf'(<Property Name="Macros">\s*<Value>{cdata})([\d,|\s]*\d)', lambda m: m[1] + "|".join(
        str(ids[int(n)]) for n in re.findall(r"\d+", m[2]) if int(n) in ids), body)

    def command(found):
        number, sub = (int(re.search(rf'\b{key}="(-?\d+)"', found[1])[1]) if f'{key}="' in found[1] else 0 for key in ("id", "subid"))
        known = COMMAND_TABLE.get(_key(number, sub))
        refs = {param.name for param in known.params if param.kind == "ref"} if known else set()

        def param(part):
            title, value = unescape(re.search(r'\bName="([^"]*)"', part[1])[1]), part[2].strip()
            if title in refs and _id(value) >= 0:
                new = ids.get(_id(value))
                return f"{part[1]}{new} - {escape(new_names[new], quote=False)}{part[3]}" if new is not None else f"{part[1]}-1{part[3]}"
            return part[0]

        return found[1] + re.sub(r"(<Param [^>/]*>)([^<]*)(</Param>)", param, found[2])

    return head + re.sub(r"(<Command [^>]*>)(.*?)(?=</Command>)", command, body, flags=re.S)


def _mask(origin, document, files: dict, src, ids: dict[int, int], name: str, xml: str) -> str:
    """Eigene .jvi der mitgebrachten Maske, in der Groesse der Masken hier."""
    data = files_of(origin, mask_file(origin.path.parent, src))
    for placement in src.children:
        if placement.target not in ids:
            data = structure.remove_component(data, placement.key)
    data = re.sub(rb'(<Object JVS-ID=")(\d+)(")', lambda m: m[1] + b"%d" % ids[int(m[2])] + m[3], data)
    values = {"ObjectID": ids[src.id], "SoftKeyMask": ids.get(int(src.mask.get("SoftKeyMask") or -1), -1), "ActiveMask": -1}
    if origin.sizes != document.sizes:
        width, height = document.sizes["mask"]
        values |= {"Width": width + 2 * document.sizes["key"][0]} if src.cls == "CSoftKeyMask" else {"Width": width, "Height": height}
    data = replace_values(data, None, {f"General.{key}": str(value) for key, value in values.items() if key in src.mask})
    if b"RelatedObjectPool" in data:
        data = re.sub(rb'(<Property Name="RelatedObjectPool">\s*<Value>)[^<]*',
                      lambda m: m[1] + f".\\{document.path.with_suffix('.jop').name}".encode(), data)
    path = masks.new_file(document, files, name, data)
    return re.sub(r'(<Property Name="Path">\s*<Value>)[^<]*', lambda m: f"{m[1]}.\\{path}", xml, count=1)


def files_of(origin, path) -> bytes:
    """Eine Datei des anderen Projekts, auch wenn sie dort noch nicht gespeichert ist."""
    try:
        return origin.files.get(path) or path.read_bytes()
    except OSError as err:
        raise EditError(tr("{name} im anderen Projekt ist nicht lesbar: {err}", name=path.name, err=err)) from err


def _picture(origin, document, files: dict, src, xml: str) -> str:
    """Nimmt die Bilddatei mit. Liegt sie genau so schon da, wird sie benutzt, ueberschrieben wird nie."""
    source = origin.path.parent.joinpath(*PureWindowsPath(src.props["Path"]).parts)
    data, folder = files_of(origin, source), document.path.parent / "Images"
    stem, count, there = source.stem, 1, {str(path).lower(): content for path, content in {**document.loaded, **files}.items()}
    while True:
        path = folder / f"{stem}{source.suffix}"
        old = there.get(str(path).lower()) or (path.read_bytes() if path.is_file() else None)
        if old is None:
            files[path] = data
        if old is None or old == data:
            break
        count += 1
        stem = f"{source.stem}_{count}"
    return re.sub(r'(<Property Name="Path">\s*<Value>)(\s*(?:<!\[CDATA\[)?)[^<\]]*', lambda m: f"{m[1]}{m[2]}{escape(f'.{chr(92)}Images{chr(92)}{path.name}', quote=False)}",
                  xml, count=1)


def paste(origin, document, copied: Plan, parent: int | None, x=0, y=0) -> tuple[dict, dict[int, int]]:
    """Liefert die Dateien und alte ID -> ID im neuen Projekt."""
    for oid in copied.new:
        kind = origin.objects[oid].type
        for child in origin.children(oid):
            allowed = CHILDREN.get(kind, {}).get(origin.objects[child].type, 0) if kind != 27 else 0
            if allowed > document.vt >= 0 and allowed <= origin.vt:
                raise EditError(tr("{name} in {name2} gibt es erst ab VT-Version {allowed}, dieses Projekt ist für Version {vt}",
                                   name=origin.name(child), name2=origin.name(oid), allowed=allowed, vt=document.vt))
    if parent is not None:
        for oid, *_ in copied.roots:
            check_parent(document, parent, _kinds(origin, oid))
    files, jop = dict(document.files), document.path.with_suffix(".jop")
    xml = structure.objects_xml(origin.files[origin.path.with_suffix(".jop")])
    number = max([PROXY_BASE - 1, *structure.objects_xml(files[jop]), *document.reserved]) + 1
    fresh, taken = {}, []
    for oid in copied.new:
        fresh[oid] = _new_id(origin, document, oid, taken)
        taken.append(fresh[oid])
    found, _ = names(origin, fresh, copied.roots, {name.lower() for name in document.names.values()}, 0)
    ids = {**copied.known, **fresh}
    new_names = {new: found[old] if old in fresh else document.name(new) for old, new in ids.items()}
    used, parts = {obj["key_code"] for obj in document.pool if obj.type in (5, 6)}, []
    for oid in copied.new:
        src, inner = origin.sources[oid], dict(ids)
        for placement in src.children if src.cls not in MASKS else ():
            if placement.target in ids:
                old = int(placement.key)
                inner[old] = number
                parts.append(_adopt(xml[old], number, None, ids, new_names, origin.objects))
                number += 1
        text = _adopt(xml[oid], fresh[oid], found[oid], inner, new_names, origin.objects)
        if src.cls in MASKS:
            text = _mask(origin, document, files, src, ids, found[oid], text)
        if src.cls in ("CImage", "CGraphicData"):
            text = _picture(origin, document, files, src, text)
        if origin.objects[oid].type in (5, 6):
            code = origin.objects[oid]["key_code"]
            if code in used:
                code = free_key_code(document, used)
                text = re.sub(r'(<Property Name="KeyCode">\s*<Value>\D*?)\d+', rf"\g<1>{code}", text, count=1)
            used.add(code)
        parts.append(text)
    files[jop] = structure.add_object(files[jop], "\n".join("\t\t" + part for part in parts))
    if parent is not None:
        _put(document, files, copied.roots, ids, parent, x, y, list(document.sources[parent].children), origin)
    return files, ids


def problems(origin, document, copied: Plan, ids: dict[int, int], before: list) -> list[str]:
    """Neue Fehler an Objekten, die im anderen Projekt in Ordnung waren. before: Meldungen vor dem Einfuegen.
    Makros mit fehlendem Ziel zaehlen nicht, die sieht und ergaenzt der Benutzer."""
    wrong = {f.object_id for f in validate(serialize(origin.pool), origin.vt, origin.names) if f.level == "error"}
    open_macros = {oid for oid in copied.new if origin.objects[oid].type == MACRO
                   and any(target in copied.missing for target, _ in _macro_refs(origin, oid))}
    excused = {ids[oid] for oid in copied.new if oid in wrong | open_macros}
    old = Counter(f.text for f in before if f.level == "error")
    fresh = []
    for item in validate(serialize(document.pool), document.vt, document.names):
        if item.level == "error" and item.object_id not in excused:
            if old[item.text] > 0:
                old[item.text] -= 1
            else:
                fresh.append((f"{document.name(item.object_id)}: " if item.object_id is not None else "") + item.text)
    return fresh
