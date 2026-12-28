"""Scroll-Listen aus vier Containern mit gleichem Anfang im Namen:

    <Name>_Scrolling_Parent, <Name>_Scrolling_Content    sichtbarer Ausschnitt und ganze Liste
    <Name>_Scrollbar_Parent, <Name>_Scrollbar_Content    Bahn und Schieber
"""
from __future__ import annotations

from dataclasses import dataclass

from .language import tr

ENDINGS = ("_Scrolling_Parent", "_Scrolling_Content", "_Scrollbar_Parent", "_Scrollbar_Content")
# Aufgabe -> Woerter im Namen des Softkeys. Reihenfolge zaehlt: "PageUp" darf nicht als "Up" gelten.
ROLES = {
    "PageUp": ("pageup", "page_up", "up_up"),
    "PageDown": ("pagedown", "page_down", "down_down"),
    "Top": ("top", "first"),
    "Bottom": ("bottom", "last"),
    "Up": ("up",),
    "Down": ("down",),
}


@dataclass
class Scroll:
    list_parent: int
    list_content: int
    row_height: int
    bar_parent: int
    bar_content: int
    bar_offset: int
    bar_travel: int
    pos_max: int
    step: int
    keys: dict[str, tuple[int, int]]  # Aufgabe -> (Key, Object Pointer davor)


def _height(source) -> int:
    return int(float(source.props.get("Height") or 0))


def _row_height(project, content) -> int | None:
    """Kleinster gleichmaessiger Abstand von mindestens drei Objekten irgendwo in der Liste.
    Zeilen duerfen gruppiert sein. Ueberlappende Objekte sind Verzierung, keine Zeilen."""
    best, seen, todo = None, {content.id}, [content]
    while todo:
        source = todo.pop()
        placed = [(int(child.y), project.objects.get(child.target)) for child in source.children]
        tops = sorted({y for y, _ in placed})
        gaps = {b - a for a, b in zip(tops, tops[1:])}
        if len(tops) >= 3 and len(gaps) == 1:
            gap = gaps.pop()
            if all(target is None or _height(target) <= gap for _, target in placed) and (best is None or gap < best):
                best = gap
        for oid in [*(child.target for child in source.children), *source.refs]:
            if oid not in seen and oid in project.objects:
                seen.add(oid)
                todo.append(project.objects[oid])
    if best is None:  # Liste aus nur zwei Zeilen
        tops = sorted({int(child.y) for child in content.children})
        if len(tops) == 2:
            best = tops[1] - tops[0]
    return best


def _real(project, oid) -> int | None:
    """Folgt Object Pointern bis zum eigentlichen Objekt."""
    for _ in range(5):
        source = project.objects.get(oid)
        if source is None:
            return None
        if source.cls != "CPointer":
            return oid
        targets = [*(child.target for child in source.children), *source.refs]
        if not targets:
            return None
        oid = targets[0]
    return None


def _keys(project, parent) -> dict[str, tuple[int, int]]:
    """Softkeys der Maske, in der die Liste liegt, nach Namen zugeordnet."""
    host = next((s for _, s in sorted(project.objects.items())
                 if "SoftKeyMask" in s.mask and any(child.target == parent.id for child in s.children)), None)
    if host is None:
        raise ValueError(tr("Maske zur Liste nicht gefunden"))
    keymask = project.objects.get(int(host.mask["SoftKeyMask"] or -1))
    if keymask is None:
        raise ValueError(tr("{name} hat keine Soft Key Mask", name=host.name))
    free = [(_real(project, child.target), child.target) for child in keymask.children]
    free = [pair for pair in free if pair[0] is not None]
    out = {}
    for role, words in ROLES.items():
        found = next((pair for pair in free if any(w in project.objects[pair[1]].name.lower() for w in words)), None)
        if found:
            out[role] = found
            free.remove(found)
    return out


def _scroll(project, sources, note) -> Scroll:
    parent, content, bar, slider = sources
    row = _row_height(project, content)
    if not row:
        raise ValueError(tr("Zeilenhoehe nicht erkennbar, es braucht mindestens zwei Zeilen"))
    indicator = project.objects.get(slider.children[0].target) if slider.children else None
    if indicator is None or not indicator.props.get("Height"):
        raise ValueError(tr("{name} enthaelt keinen Schieber mit Hoehe", name=slider.name))
    offset = next((int(child.y) for child in bar.children if child.target == slider.id), None)
    if offset is None:
        raise ValueError(tr("{name} liegt nicht in {name2}", name=slider.name, name2=bar.name))
    try:
        keys = _keys(project, parent)
        missing = [role for role in ROLES if role not in keys]
        if missing:
            note(tr("kein Softkey fuer {join} gefunden, dort steht 65535", join=', '.join(missing)))
    except ValueError as err:
        keys = {}
        note(tr("{err}, alle Softkeys stehen auf 65535", err=err))
    return Scroll(parent.id, content.id, row, bar.id, slider.id, offset, _height(bar) - _height(indicator),
                  max(0, (_height(content) - _height(parent)) // row), max(1, _height(parent) // row), keys)


def find_scrolls(project, warnings) -> dict[str, Scroll]:
    groups = {}
    for source in project.objects.values():
        for index, ending in enumerate(ENDINGS):
            if source.name.endswith(ending):
                groups.setdefault(source.name.removesuffix(ending), {})[index] = source
    out = {}
    for name, found in sorted(groups.items()):
        if len(found) < len(ENDINGS):
            missing = ", ".join(name + ending for index, ending in enumerate(ENDINGS) if index not in found)
            warnings.append(tr("Scroll-Liste {name}: es fehlt {missing}", name=name, missing=missing))
            continue
        try:
            out[name] = _scroll(project, [found[index] for index in range(4)],
                                lambda text, name=name: warnings.append(tr("Scroll-Liste {name}: {text}", name=name, text=text)))
        except ValueError as err:
            warnings.append(tr("Scroll-Liste {name}: {err}", name=name, err=err))
    return out
