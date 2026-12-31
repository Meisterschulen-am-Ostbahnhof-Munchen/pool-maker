"""Prueft einen VT Object Pool (.iop), auch ohne das zugehoerige Projekt.

    python -m poolmaker.validate Pool.iop [--vt 4 | --terminal Terminal.txt] [--update Update.iop]

Stufe 1: Lesbarkeit, Wertebereiche und Verweise auf andere Objekte.
Stufe 2: Eltern-Kind-Beziehungen, Ereignisse, Makros, Verschachtelung, Fenster.
Stufe 3: Faehigkeiten eines bestimmten Terminals, nur mit --terminal (siehe terminal.py).
Stufe 4: Pool zusammen mit einem Update zur Laufzeit, nur mit --update (siehe update.py).

Rueckgabe: 0 = keine Fehler, 1 = Fehler, 2 = nicht lesbar.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .iop import SINCE, TYPES, PoolError, VTObject, parse
from .language import add_option, from_command_line, tr
from .relations import (CHILDREN, COMMANDS, CONTAINER, EVENTS, GRAPHICS_REFS, LABEL_GRAPHIC, LABELLED, MACRO, POINTER,
                        TRIGGERS, split_commands)
from .terminal import FONTS, Terminal, TerminalError, check_terminal, load_terminal
from .translations import CODECS, escape, text_lines

NULL = 65535
BYTE = (0, 255)

# Erlaubte Werte als (von, bis). "vt3" gilt bis Version 3, sonst gilt der erste Eintrag.
_JUST = {"justification": ((0, 15), (0, 2))}
_ANGLES = {"start": (0, 180), "end": (0, 180)}
_BOOL = (0, 1)
RANGES: dict[int, dict] = {
    0: {"selectable": _BOOL},
    2: {"priority": (0, 2), "acoustic": (0, 3)},
    3: {"hidden": _BOOL},
    5: {"key_code": (1, 255)},
    6: {"options": ((0, 63), (0, 3))},
    7: {"enabled": _BOOL},
    8: {"options": ((0, 7), (0, 3)), "enabled": _BOOL, **_JUST},
    9: {"options": ((0, 15), (0, 7)), "decimals": (0, 7), "format": _BOOL, "options2": ((0, 3), (0, 1)), **_JUST},
    10: {"options": ((0, 3), (0, 1))},
    11: {"options": ((0, 7), (0, 3)), **_JUST},
    12: {"options": ((0, 15), (0, 7)), "decimals": (0, 7), "format": _BOOL, **_JUST},
    13: {"direction": _BOOL},
    14: {"suppression": (0, 15)},
    15: {"kind": (0, 3), **_ANGLES},
    16: {"kind": (0, 3)},
    17: {"options": (0, 15), **_ANGLES},
    18: {"options": (0, 63)},
    19: {"options": (0, 31), **_ANGLES},
    20: {"format": (0, 2), "options": (0, 7)},
    23: {"style": (BYTE, (0, 127))},
    25: {"type": (0, 3)},
    26: {"validation": _BOOL},
    29: {"function": (0, 2)},
    30: {"function": (0, 2), "input": (0, 250)},
    33: {"kind": (0, 3)},
    34: {"columns": (1, 2), "rows": (1, 6), "window_type": (0, 18), "options": (0, 3)},
    35: {"options": (0, 3)},
    36: {"width": (0, 32767), "height": (0, 32767), "canvas_width": (0, 32767), "canvas_height": (0, 32767),
         "zoom": (-32, 32), "format": (0, 2), "options": (0, 3)},
    38: {"validation": _BOOL},
    41: {"options": _BOOL},
    42: {"options": _BOOL},
    44: {"enabled": _BOOL, "first": (0, 254), "last": (0, 254), "default": (0, 254), "options": (0, 7)},
    45: {"options": (0, 0)},
    46: {"format": (0, 0)},
    48: {"scale": (0, 127), "options": _BOOL},
}

# Anzahl der Elemente einer Liste
COUNTS = {16: {"points": (3, 255)}, 35: {"children": (1, 4)}, 38: {"planes": (1, 17)},
          45: {"colors": (0, 256)}, **{t: {"children": (1, 255)} for t in (0, 29, 30, 31, 32)}}

# Verweise: Feld -> (erlaubte Typen, NULL erlaubt, Fehlernummer bei falschem Typ).
# None = jeder Typ. Welche Kinder erlaubt sind, ist Sache der Stufe 2.
_FONT, _LINE, _FILL = ((23,), False, 42), ((24,), False, 46), ((25,), True, 47)
_NUMBER, _TEXT = ((21,), True, 43), ((22,), True, 45)
_NAME = ((11, 27), False, 49)
REFS: dict[int, dict] = {
    0: {"active_mask": ((1, 2), False, 40)},
    1: {"soft_key_mask": ((4,), True, 41)},
    2: {"soft_key_mask": ((4,), True, 41)},
    7: {"foreground": _FONT, "variable": _NUMBER},
    8: {"font": _FONT, "input_attributes": ((26, 38), True, 44), "variable": _TEXT},
    9: {"font": _FONT, "variable": _NUMBER},
    10: {"variable": _NUMBER},
    11: {"font": _FONT, "variable": _TEXT},
    12: {"font": _FONT, "variable": _NUMBER},
    13: {"line": _LINE},
    14: {"line": _LINE, "fill": _FILL},
    15: {"line": _LINE, "fill": _FILL},
    16: {"line": _LINE, "fill": _FILL},
    17: {"variable": _NUMBER},
    18: {"variable": _NUMBER, "target_variable": _NUMBER},
    19: {"variable": _NUMBER, "target_variable": _NUMBER},
    25: {"pattern": ((20,), True, 48)},
    27: {"target": (None, True, 3)},
    33: {"target": ((31, 32), True, 50)},
    34: {"name": _NAME, "title": ((11, 27), True, 49), "icon": (None, True, 3)},
    35: {"name": _NAME, "icon": (None, True, 3)},
    36: {"font": ((23,), True, 42), "line": ((24,), True, 46), "fill": _FILL},
    37: {"variable": _NUMBER},
    43: {"default": (None, True, 3), "reference": ((42,), True, 53)},
    47: {"colour_map": ((39,), True, 60), "colour_palette": ((45,), True, 61)},
    48: {"value": ((20, 27, 46), True, 59)},
}
# Listen, in denen NULL als Platzhalter erlaubt ist (Input List: Tabelle zu B.8.5)
NULL_ITEMS = {10, 34, 37, 41}
# Anzahl der Pflichtverweise je Fenstertyp
WINDOW_REFS = {0: 0, **dict.fromkeys((2, 3, 5, 6, 7, 8, 11, 12, 14, 15, 16, 17), 1),
               **dict.fromkeys((1, 4, 9, 10, 13, 18), 2)}
# Verlangte Objekttypen je Fenstertyp
_WINDOW = {1: (12, 11), 2: (12,), 3: (11,), 4: (9, 11), 5: (9,), 6: (8,), 7: (18,), 8: (6,), 9: (6, 6)}
WINDOW_TYPES = {**_WINDOW, **{kind + 9: types for kind, types in _WINDOW.items()}}
WINDOW_CODES = {12: 54, 11: 49, 9: 55, 8: 56, 18: 57, 6: 58}
MAX_DEPTH = 30

LABELS = {
    "font": "Schriftart", "foreground": "Schriftart", "line": "Linienart", "fill": "Fuellung", "variable": "Variable",
    "target_variable": "Variable fuer den Zielwert", "soft_key_mask": "Soft Key Mask", "active_mask": "aktive Maske",
    "input_attributes": "Eingaberegel", "pattern": "Fuellmuster", "target": "Ziel", "name": "Name", "title": "Titel",
    "icon": "Symbol", "options": "Optionen", "options2": "Optionen 2", "justification": "Ausrichtung",
    "decimals": "Nachkommastellen", "start": "Startwinkel", "end": "Endwinkel", "kind": "Art", "type": "Art",
    "enabled": "Aktiv", "children": "Kindobjekte", "points": "Punkte", "key_code": "Tastencode", "style": "Schriftstil",
    "default": "Ersatzobjekt", "reference": "External Reference NAME", "colour_map": "Colour Map",
    "colour_palette": "Colour Palette", "value": "Grafik", "colors": "Farben", "planes": "Unicode-Ebenen",
}


LEVELS = {"error": "Fehler", "warning": "Warnung", "hint": "Hinweis"}


@dataclass
class Finding:
    level: str  # aus LEVELS
    object_id: int | None
    code: int | None  # feste Nummer der Regel, None: ohne Nummer
    text: str

    @property
    def title(self) -> str:
        return tr(LEVELS[self.level])


def names_from_header(path: Path) -> dict[int, str]:
    """Objektnamen aus der .iop.h neben dem Pool."""
    if not path.is_file():
        return {}
    found = re.findall(r"^#define\s+(\w+)\s+(\d+)\s*$", path.read_text(encoding="utf-8", errors="replace"), re.M)
    return {int(n): name for name, n in found if not re.match(r"ISO_|MASK_(WIDTH|HEIGHT)$", name)}


def cycles(links: dict[int, set[int]]) -> list[list[int]]:
    """Findet Kreise. Je Kreis kommt eine Folge von IDs zurueck, ohne Rekursion."""
    done, found = set(), []
    for start in links:
        if start in done:
            continue
        path, position, stack = [], {}, [(start, iter(sorted(links[start])))]
        position[start] = 0
        path.append(start)
        while stack:
            node, rest = stack[-1]
            for nxt in rest:
                if nxt in position:
                    found.append(path[position[nxt]:])
                elif nxt not in done and nxt in links:
                    position[nxt] = len(path)
                    path.append(nxt)
                    stack.append((nxt, iter(sorted(links[nxt]))))
                    break
            else:
                stack.pop()
                path.pop()
                del position[node]
                done.add(node)
    return found


class Validator:
    def __init__(self, pool: list[VTObject], vt: int = 6, names: dict[int, str] | None = None):
        self.pool, self.vt, self.names = pool, vt, names or {}
        self.objects = {o.id: o for o in pool}
        self.findings: list[Finding] = []

    def label(self, oid: int) -> str:
        if oid in self.names:
            return f"{self.names[oid]} ({oid})"
        return f"{self.objects[oid].type_name} {oid}" if oid in self.objects else str(oid)

    def error(self, obj, code, text):
        self.findings.append(Finding("error", obj.id if obj else None, code, text))

    def warn(self, obj, text, code=None):
        self.findings.append(Finding("warning", obj.id if obj else None, code, text))

    def hint(self, obj, text):
        self.findings.append(Finding("hint", obj.id if obj else None, None, text))

    def run(self) -> list[Finding]:
        self.whole_pool()
        for obj in self.pool:
            since = SINCE.get(obj.type, 2)
            if since > self.vt:
                self.error(obj, 14, tr("{type_name} gibt es erst ab VT-Version {since}, geprueft wird fuer {vt}", type_name=obj.type_name,
                                       since=since, vt=self.vt))
                continue
            if obj.type in (29, 30) and self.vt > 2:  # Tabelle A.1, Fussnote c: das Terminal liest sie nur noch, ohne Funktion
                self.error(obj, 14, tr("AUX-O gehört zu VT-Version 2. Ab Version 3 überliest das Terminal {type_name}, dort gilt AUX-N (Typ 31 und 32)",
                                       type_name=obj.type_name))
                continue
            self.ranges(obj)
            self.references(obj)
            self.children(obj)
            self.events(obj)
            special = getattr(self, f"type_{obj.type}", None)
            if special:
                special(obj)
        self.macro_loops()
        self.nesting()
        return self.findings

    # --- Allgemeine Regeln ----------------------------------------------
    def whole_pool(self):
        sets = [o for o in self.pool if o.type == 0]
        if len(sets) != 1:
            self.error(None, 30, tr("Es muss genau ein Working Set geben, gefunden: {count}", count=len(sets)))
        for kind in (40, 47):
            several = [o for o in self.pool if o.type == kind]
            for obj in several[1:]:
                self.error(obj, 24 if kind == 40 else None, tr("{type_name} darf es nur einmal geben", type_name=obj.type_name))
        seen = set()
        for obj in self.pool:
            if obj.id in seen:
                self.error(obj, None, tr("Die Objekt-ID kommt mehrfach vor"))
            seen.add(obj.id)
            if obj.id == NULL:
                self.error(obj, 1, tr("Die Objekt-ID FFFF ist fuer \"kein Objekt\" reserviert"))

    def ranges(self, obj):
        for key, allowed in RANGES.get(obj.type, {}).items():
            if isinstance(allowed[0], tuple):
                allowed = allowed[self.vt < 4]
            low, high = allowed
            if not low <= obj[key] <= high:
                self.error(obj, 1, tr("{field} = {obj}, erlaubt ist {low} bis {high}", field=tr(LABELS.get(key, key)), obj=obj[key], low=low, high=high))
        for key, (low, high) in COUNTS.get(obj.type, {}).items():
            if not low <= len(obj[key]) <= high:
                self.error(obj, 1, tr("{field}: {count} Stueck, erlaubt sind {low} bis {high}", field=tr(LABELS.get(key, key)), count=len(obj[key]), low=low,
                                      high=high))

    def reference(self, obj, oid, what, allowed=None, null=False, code=3):
        if oid == NULL:
            if not null:
                self.error(obj, 1, tr("{what} fehlt (FFFF)", what=what))
        elif oid not in self.objects:
            self.error(obj, 3, tr("{what}: Objekt {label} gibt es nicht", what=what, label=self.label(oid)))
        elif allowed and self.objects[oid].type not in allowed:
            wanted = tr(" oder ").join(TYPES[t][0] for t in allowed)
            self.error(obj, code, tr("{what}: {label} ist ein {type_name}, erlaubt ist {wanted}", what=what, label=self.label(oid),
                                     type_name=self.objects[oid].type_name, wanted=wanted))

    def references(self, obj):
        for key, (allowed, null, code) in REFS.get(obj.type, {}).items():
            self.reference(obj, obj[key], tr(LABELS.get(key, key)), allowed, null, code)
        for key in ("children", "items", "refs"):
            for child in obj.values.get(key, []):
                self.reference(obj, child[0], tr("Kindobjekt"), null=obj.type in NULL_ITEMS and key != "children" or obj.type == 41)
        for event, macro in self.macros_of(obj):
            if macro not in self.objects:
                self.error(obj, 7, tr("Makro {label} am Ereignis {event} gibt es nicht", label=self.label(macro), event=event))
            elif self.objects[macro].type != MACRO:
                self.error(obj, 51, tr("Makro am Ereignis {event}: {label} ist ein {type_name}", event=event, label=self.label(macro),
                                       type_name=self.objects[macro].type_name))

    # --- Beziehungen (Stufe 2) --------------------------------------------
    def macros_of(self, obj) -> list[tuple[int, int]]:
        """Ereignisse mit Makro-ID. Ab VT5 belegt eine erweiterte Referenz zwei
        Eintraege: 255, Makro (niedriges Byte), Ereignis, Makro (hohes Byte)."""
        result, entries = [], iter(obj.values.get("macros", []))
        for event, macro in entries:
            if event == 255 and self.vt >= 5:
                event, high = next(entries, (255, 0))
                macro |= high << 8
            result.append((event, macro))
        return result

    def events(self, obj):
        for event, _ in self.macros_of(obj):
            if event in range(1, 29):
                if event not in EVENTS.get(obj.type, ()):
                    self.error(obj, 6, tr("Ereignis {event} gibt es bei {type_name} nicht", event=event, type_name=obj.type_name))
                elif event in (27, 28) and obj.type == 34 and obj["window_type"]:
                    self.warn(obj, tr("Ereignis {event} kommt nur bei Fenstertyp 0 vor", event=event))
            elif event in range(240, 255):
                self.warn(obj, tr("Ereignis {event} ist herstellerspezifisch", event=event), 5)
            else:
                self.error(obj, 5, tr("Ereignis {event} ist nicht definiert", event=event))

    def allowed(self, obj, oid, table, what=None, code=4):
        """Prueft ein Kind. Durch Container und Object Pointer hindurch zaehlt deren
        Inhalt (Tabelle A.2, NOTE 2 und 3). Ohne Rekursion, der Pool kann beliebig tief sein."""
        came_from, todo = {oid: None}, [oid]
        while todo:
            number = todo.pop()
            child = self.objects.get(number)
            # fehlt oder zu neu fuer diese VT-Version: wird an anderer Stelle gemeldet
            if child is None or SINCE.get(child.type, 2) > self.vt:
                continue
            since = table.get(child.type)
            if since is None or since > self.vt:
                path, step = [], came_from[number]
                while step is not None:
                    path.append(self.label(step))
                    step = came_from[step]
                via = tr(" (ueber {join}{value})", join=', '.join(reversed(path[-5:])), value=' ...' if len(path) > 5 else '') if path else ""
                limit = tr(" ist erst ab VT-Version {since} erlaubt", since=since) if since else tr(" ist hier nicht erlaubt")
                self.error(obj, code, f"{what or tr('Kindobjekt')} {self.label(number)}{via}: {child.type_name}{limit}")
                continue
            if child.type == POINTER:
                inside = [child["target"]]
            elif child.type == CONTAINER and obj.type != CONTAINER:  # ein innerer Container prueft sich selbst
                inside = [entry[0] for entry in child["children"]]
            else:
                continue
            for entry in reversed(inside):
                if entry not in came_from:
                    came_from[entry] = number
                    todo.append(entry)

    def children(self, obj):
        table = CHILDREN.get(obj.type)
        if table:
            for entry in obj.values.get("children", []) or obj.values.get("items", []):
                self.allowed(obj, entry[0], table)

    def macro_loops(self):
        """Makros, die sich selbst wieder starten, direkt oder ueber ein Ereignis."""
        links: dict[int, set[int]] = {}
        for macro in self.pool:
            if macro.type != MACRO:
                continue
            links[macro.id] = targets = set()
            for data, complete in split_commands(macro["data"]):
                if not complete:
                    continue
                kind, target = data[0], int.from_bytes(data[1:3], "little")
                if kind == 190:
                    targets.add(data[1])
                elif kind == 188:
                    targets.add(target)
                else:
                    event = {160: 3, 161: 5}.get(kind)
                    event = event + (data[3] == 0) if event else TRIGGERS.get(kind)
                    if kind == 174:
                        target = int.from_bytes(data[2:4], "little")
                    if event and target in self.objects:
                        targets.update(m for e, m in self.macros_of(self.objects[target]) if e == event)
        for loop in cycles(links):
            self.error(self.objects[loop[0]], 25, tr("Makroschleife: ") + " -> ".join(self.label(x) for x in (*loop, loop[0])))

    def nesting(self):
        links = {}
        for obj in self.pool:
            kids = [e[0] for key in ("children", "items", "refs") for e in obj.values.get(key, [])]
            if obj.type == POINTER:
                kids.append(obj["target"])
            links[obj.id] = {x for x in kids if x in self.objects} if obj.type not in (40, 41) else set()
        loops = cycles(links)
        for loop in loops:
            self.error(self.objects[loop[0]], None, tr("Objekte enthalten sich gegenseitig: ")
                       + " -> ".join(self.label(x) for x in (*loop, loop[0])))
        if loops:
            return
        depth: dict[int, int] = {}
        for start in links:  # ohne Rekursion, der Pool kann beliebig tief sein
            stack = [start]
            while stack:
                oid = stack[-1]
                missing = [x for x in links[oid] if x not in depth]
                if missing:
                    stack.extend(missing)
                else:
                    depth[oid] = 1 + max((depth[x] for x in links[oid]), default=-1)
                    stack.pop()
        deepest = max(depth, key=depth.get, default=None)
        if deepest is not None and depth[deepest] > MAX_DEPTH:
            # 30 Ebenen muss ein VT ab Version 5 koennen (4.6.1.3), mehr ist nicht verboten, aber unsicher.
            self.findings.append(Finding("warning", None, 11, tr("Verschachtelung ab {label} ist {depth} Ebenen tief. Ein Terminal muss nur "
                                                                 "{max_depth} Ebenen koennen", label=self.label(deepest), depth=depth[deepest],
                                                                 max_depth=MAX_DEPTH)))

    # --- Regeln einzelner Objekttypen -------------------------------------
    def type_0(self, obj):
        for (code,) in obj["languages"]:
            self.language(obj, code)

    def language(self, obj, code):
        if not re.fullmatch(rb"[A-Za-z]{2}", code):
            self.error(obj, 29, tr("Sprachkuerzel {code!r} besteht nicht aus zwei Buchstaben", code=code))

    def type_6(self, obj):
        if self.vt < 4 and obj["options"] == 2:
            self.error(obj, 1, tr("Optionen = 2: Der Zustand \"gedrueckt\" gilt nur fuer rastende Tasten"))

    def text_fits(self, obj):
        """Eigener Text laenger als das Feld: Das Terminal schneidet ab. Texte aus Variablen aendern sich zur Laufzeit und zaehlen nicht."""
        font = self.objects.get(obj["font"])
        if obj["variable"] != NULL or not font or font.type != 23 or font["style"] & 128 or font["size"] >= len(FONTS):
            return  # Breiten einer proportionalen Schrift kennt nur das Terminal
        text = (obj["text"][2:].decode("utf-16-le", "replace") if obj["text"][:2] == b"\xff\xfe" else
                obj["text"].decode(CODECS.get(font["type"], "latin-1"), "replace")).split("\0")[0].rstrip()
        if not text:
            return
        cell_w, cell_h = map(int, FONTS[font["size"]].split("x"))
        lines = text_lines(text, obj["width"], bool(obj["options"] & 2), lambda part: cell_w * len(part))
        width, height = cell_w * max(len(line.rstrip()) for line in lines), cell_h * len(lines)
        if width > obj["width"]:
            self.warn(obj, tr("Der Text \"{text}\" passt nicht ins Feld: {need} Pixel breit, Platz ist für {have}", text=escape(text),
                              need=width, have=obj["width"]))
        elif height > obj["height"]:
            self.warn(obj, tr("Der Text \"{text}\" passt nicht ins Feld: {count} Zeilen brauchen {need} Pixel Höhe, Platz ist für {have}",
                              text=escape(text), count=len(lines), need=height, have=obj["height"]))

    def type_11(self, obj):
        self.text_fits(obj)

    def type_8(self, obj):
        self.text_fits(obj)
        text = self.objects.get(obj["variable"])
        if text and text.type == 22 and len(text["text"]) > 255:
            self.error(text, 8, tr("{count} Bytes lang, am Eingabefeld {label} sind 255 erlaubt", count=len(text['text']), label=self.label(obj.id)))

    def type_20(self, obj):
        width, height, data = obj["actual_width"], obj["actual_height"], obj["data"]
        if obj["format"] > 2:
            return
        per_byte = {0: 8, 1: 2, 2: 1}[obj["format"]]
        need = -(-width // per_byte) * height
        if obj["options"] & 4:
            if len(data) % 2:
                self.warn(obj, tr("Die RLE-Daten haben eine ungerade Laenge"))
            have = sum(data[0:len(data) // 2 * 2:2])
        else:
            have = len(data)
        if have < need:
            self.error(obj, 28, tr("Zu wenig Bilddaten: {have} statt {need} Bytes", have=have, need=need))
        elif have > need:
            self.warn(obj, tr("Mehr Bilddaten als noetig: {have} statt {need} Bytes", have=have, need=need))

    def type_23(self, obj):
        size, kind = obj["size"], obj["type"]
        if self.vt >= 4 and obj["style"] & 128:
            if size < 8:
                self.error(obj, 1, tr("Proportionale Schrift: Hoehe {size}, erlaubt ist ab 8", size=size))
        elif size > 14:
            self.error(obj, 1, tr("Schriftgroesse = {size}, erlaubt ist 0 bis 14", size=size))
        if self.vt < 4 and kind not in (0, 1, 255):
            self.error(obj, 1, tr("Zeichensatz = {kind}, erlaubt sind 0, 1 und 255", kind=kind))
        else:
            self.font_type(obj, kind)

    def font_type(self, obj, kind, where=""):
        """Tabelle K.1"""
        if kind >= 240:
            self.warn(obj, tr("{where}Zeichensatz {kind} ist herstellerspezifisch, nicht jedes Terminal kennt ihn", where=where, kind=kind))
        elif kind in (3, 6) or kind >= 8:
            self.error(obj, 31, tr("{where}Zeichensatz {kind} ist reserviert", where=where, kind=kind))

    def leads_to_text(self, obj, key):
        """Name und Titel duerfen ueber Object Pointer auf einen Output String zeigen."""
        oid, seen = obj[key], set()
        while oid in self.objects and self.objects[oid].type == POINTER and oid not in seen:
            seen.add(oid)
            oid = self.objects[oid]["target"]
        if seen and (oid not in self.objects or self.objects[oid].type != 11):
            self.error(obj, 49, tr("{field}: Der Object Pointer {label} fuehrt nicht zu einem OutputString", field=tr(LABELS[key]),
                                   label=self.label(obj[key])))

    def type_35(self, obj):
        self.allowed(obj, obj["icon"], LABEL_GRAPHIC, tr("Symbol"))
        self.leads_to_text(obj, "name")

    def new_value(self, obj, command, oid, number, value):
        """Befehle, die einem Objekt einen Wert geben: Gibt es das Attribut, und passt der Wert?"""
        from . import attributes  # braucht dieses Modul
        kind = self.objects[oid].type
        if command == 175:
            key = attributes.key_of(kind, number)
            if key is None:
                self.error(obj, None, tr("Befehl 175: Attribut {number} gibt es bei {label} nicht", number=number, label=self.label(oid)))
                return
            if number not in dict(attributes.writable(kind, self.vt)):
                self.error(obj, None, tr("Befehl 175: Attribut {number} von {label} ist nur lesbar", number=number, label=self.label(oid)))
                return
            low, high = attributes.limits(kind, key, self.vt)
            number = attributes.decode(kind, key, value)
            if not attributes.reference(kind, key) and not low <= number <= high:
                self.error(obj, None, tr("Befehl 175: {field} von {label} = {number}, erlaubt ist {low} bis {high}", field=tr(LABELS.get(key, key)),
                                         label=self.label(oid), number=number, low=low, high=high))
        else:
            key = {27: "target", 48: "value"}.get(kind)
        found = attributes.reference(kind, key)
        if found and value == NULL and not found[1] or found and value != NULL and value not in self.objects:
            self.error(obj, 3, tr("Befehl {command}: Neuer Wert fuer {label}: Objekt {value} gibt es nicht", command=command, label=self.label(oid),
                                  value=value))
        elif found and found[0] and value != NULL and self.objects[value].type not in found[0]:
            self.error(obj, None, tr("Befehl {command}: {label} passt nicht als {field} von {label2}", command=command, label=self.label(value),
                                     field=tr(LABELS.get(key, key)), label2=self.label(oid)))

    def type_28(self, obj):
        for data, complete in split_commands(obj["data"]):
            since, refs = COMMANDS.get(data[0], (99, ()))
            if since > self.vt:
                why = tr("erst ab VT-Version {since} erlaubt", since=since) if since < 99 else tr("in einem Makro nicht erlaubt")
                self.error(obj, 10, tr("Befehl {data} ist {why}", data=data[0], why=why))
                if not complete:
                    break
                continue
            if not complete:
                self.error(obj, 27, tr("Befehl {data} ist unvollstaendig oder nicht auf 8 Bytes aufgefuellt", data=data[0]))
                break
            if data[0] == 184 and data[3] in GRAPHICS_REFS:
                refs = (*refs, (4, GRAPHICS_REFS[data[3]]))
            elif data[0] == 184 and data[3] > 20:
                self.error(obj, 10, tr("Unterbefehl {data} von Befehl 184 gibt es nicht", data=data[3]))
            if data[0] in (188, 190):
                target = data[1] if data[0] == 190 else int.from_bytes(data[1:3], "little")
                if target not in self.objects:
                    self.error(obj, 7, tr("Befehl {data}: Makro {target} gibt es nicht", data=data[0], target=target))
                elif self.objects[target].type != MACRO:
                    self.error(obj, 51, tr("Befehl {data}: {label} ist kein Makro", data=data[0], label=self.label(target)))
                continue
            for at, null in refs:
                oid = int.from_bytes(data[at:at + 2], "little")
                if oid not in self.objects and not (null and oid == NULL):
                    self.error(obj, 3, tr("Befehl {data}: Objekt {oid} gibt es nicht", data=data[0], oid=oid))
                elif data[0] == 162 and oid == NULL and data[3] != 255:
                    self.error(obj, None, tr("Befehl 162 ohne Objekt: Byte 4 muss FF sein"))
                elif data[0] in (168, 175):
                    self.new_value(obj, data[0], oid, data[3], int.from_bytes(data[4:8], "little"))
        if self.vt < 5 and obj.id > 255:
            self.error(obj, 1, tr("Makros duerfen bis VT-Version 4 nur IDs von 0 bis 255 haben"))

    def type_4(self, obj):
        count = len(obj["children"])  # leere Object Pointer zaehlen mit, sie sind Platzhalter
        if count > 1 and count % 2:
            self.warn(obj, tr("{count} Tasten: Bei paarweiser Anordnung bleibt eine ohne Partner. Mit einem leeren Object Pointer auffuellen",
                              count=count))

    def type_33(self, obj):
        if obj["kind"] == 2 and obj["target"] != NULL:
            self.error(obj, 32, tr("Bei Pointer Type 2 muss die Objekt-ID FFFF sein (Tabelle J.6)"))

    def type_31(self, obj):
        kind = obj["function"] & 31
        if kind == 31:  # nicht verboten, im Pool aber ohne Bedeutung
            self.warn(obj, tr("Auxiliary-Funktionsart 31 beschreibt keine Funktion"))
        elif kind > 14:
            self.error(obj, 22, tr("Auxiliary-Funktionsart {kind} ist reserviert", kind=kind))

    type_32 = type_31

    def type_34(self, obj):
        kind = obj["window_type"]
        if kind not in WINDOW_REFS:
            return
        if len(obj["refs"]) != WINDOW_REFS[kind]:
            self.error(obj, 23, tr("Fenstertyp {kind} braucht {window_refs} Verweise, vorhanden: {count}", kind=kind, window_refs=WINDOW_REFS[kind],
                                   count=len(obj['refs'])))
        if kind and obj["children"]:
            self.error(obj, 23, tr("Fenstertyp {kind} darf keine eigenen Kindobjekte haben", kind=kind))
        if kind and obj["icon"] == NULL:
            self.error(obj, 23, tr("Fenstertyp {kind} braucht ein Symbol", kind=kind))
        if not kind and obj["title"] != NULL:
            self.error(obj, 23, tr("Fenstertyp 0 darf keinen Titel haben (FFFF)"))
        self.leads_to_text(obj, "name")
        self.leads_to_text(obj, "title")
        self.allowed(obj, obj["icon"], LABEL_GRAPHIC, tr("Symbol"))
        types = WINDOW_TYPES.get(kind, ())
        for (oid,), wanted in zip(obj["refs"], types if len(types) == len(obj["refs"]) else ()):
            if oid not in self.objects or self.objects[oid].type != wanted:
                self.error(obj, WINDOW_CODES[wanted], tr("Fenstertyp {kind} verlangt hier ein {value}, nicht {label}", kind=kind,
                                                         value=TYPES[wanted][0], label=self.label(oid)))

    def type_38(self, obj):
        for number, ranges in obj["planes"]:
            if number > 16:
                self.error(obj, 1, tr("Unicode-Ebene {number}, erlaubt ist 0 bis 16", number=number))
            for first, last in ranges:
                if first > last:
                    self.error(obj, 35, tr("Zeichenbereich {first:04X} bis {last:04X} ist verdreht", first=first, last=last))

    def type_39(self, obj):
        if len(obj["colors"]) not in (2, 16, 256):
            self.error(obj, 1, tr("{count} Farben, erlaubt sind 2, 16 oder 256", count=len(obj['colors'])))

    def type_40(self, obj):
        seen = set()
        for oid, text, font, graphic in obj["labels"]:
            self.reference(obj, oid, tr("Beschriftetes Objekt"))
            self.reference(obj, text, tr("Text"), (22,), True, 45)
            self.reference(obj, graphic, tr("Grafik"), null=True)
            string = self.objects.get(text)
            if not (string and string.type == 22 and string["text"].startswith(b"\xff\xfe")):  # WideString: ohne Bedeutung
                self.font_type(obj, font, tr("Label zu {label}: ", label=self.label(oid)))
            if oid in self.objects and LABELLED.get(self.objects[oid].type, 99) > self.vt:
                self.error(obj, 4, tr("{label} darf nicht beschriftet werden", label=self.label(oid)))
            self.allowed(obj, graphic, LABEL_GRAPHIC, tr("Grafik"))
            if oid in seen:
                self.error(obj, 13, tr("{label} ist doppelt beschriftet", label=self.label(oid)))
            seen.add(oid)

    def type_41(self, obj):
        if all(32 <= b < 127 for b in obj["name"]):
            self.warn(obj, tr("NAME {name!r} sieht nach Text aus. Die Norm verlangt den binaeren 64-Bit-NAME", name=obj['name']))

    type_42 = type_41

    def type_46(self, obj):
        if obj["format"] == 0 and not obj["data"].startswith(b"\x89PNG\r\n\x1a\n"):
            self.warn(obj, tr("Die Grafik ist keine PNG-Datei und wird vermutlich nicht angezeigt"))

    def type_47(self, obj):
        for (code,) in obj["locales"]:
            self.language(obj, code[:2])
            if code[2:] != b"  " and not re.fullmatch(rb"[A-Za-z]{2}", code[2:]):
                self.error(obj, 34, tr("Laenderkuerzel {code!r} besteht nicht aus zwei Buchstaben", code=code[2:]))


def validate(data: bytes, vt: int = 6, names: dict[int, str] | None = None,
             terminal: Terminal | None = None) -> list[Finding]:
    """Prueft die Bytes einer .iop. Wirft PoolError, wenn sie nicht lesbar ist.
    Mit terminal gilt dessen VT-Version, und seine Faehigkeiten werden mitgeprueft."""
    vt = terminal.vt if terminal else vt
    checker = Validator(parse(data), vt, names)
    checker.run()
    if terminal:
        check_terminal(checker, terminal)
    return checker.findings


def show(title: str, findings: list[Finding], pool: list[VTObject], names: dict[int, str]) -> int:
    """Gibt die Meldungen aus, zurueck kommt die Anzahl der Fehler."""
    checker = Validator(pool, names=names)
    for item in findings:
        where = f"{checker.label(item.object_id)}: " if item.object_id is not None else ""
        print(f"{item.title}: {where}{item.text}")
    errors, warnings, hints = (sum(f.level == level for f in findings) for level in LEVELS)
    print(tr("{title}: {errors} Fehler, {warnings} Warnungen", title=title, errors=errors, warnings=warnings)
          + (tr(", {hints} Hinweise", hints=hints) if hints > 1 else tr(", 1 Hinweis") if hints else ""))
    return errors


def main() -> int:
    from .update import validate_update  # update.py braucht dieses Modul

    from_command_line()
    parser = argparse.ArgumentParser(prog="poolmaker.validate", description=tr("Prueft einen VT Object Pool"))
    parser.add_argument("iop", type=Path)
    add_option(parser)
    parser.add_argument("--version", action="version", version=f"Pool Maker {__version__}", help=tr("Versionsnummer anzeigen"))
    parser.add_argument("--update", type=Path, help=tr("zweite .iop, die zur Laufzeit hochgeladen wird"))
    parser.add_argument("--merged", type=Path, help=tr("den Pool nach dem Update hierhin schreiben, nur wenn er fehlerfrei ist"))
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--vt", type=int, choices=range(2, 7), default=6, help=tr("VT-Version des Terminals (Standard: 6)"))
    which.add_argument("--terminal", type=Path, help=tr("Datei mit den Faehigkeiten des Terminals"))
    args = parser.parse_args()
    if args.merged and not args.update:
        parser.error(tr("--merged geht nur zusammen mit --update"))
    if args.merged and args.merged.resolve() in (args.iop.resolve(), args.update.resolve()):
        parser.error(tr("--merged wuerde eine der Eingabedateien ueberschreiben"))
    names = names_from_header(args.iop.with_name(args.iop.name + ".h"))
    if args.update:
        names |= names_from_header(args.update.with_name(args.update.name + ".h"))
    try:
        terminal = load_terminal(args.terminal) if args.terminal else None
    except (OSError, UnicodeDecodeError, TerminalError) as err:
        parser.error(str(err))
    version = tr("VT-Version {value}", value=terminal.vt if terminal else args.vt)
    path = args.iop
    try:
        data = path.read_bytes()
        pool = parse(data)
        if not args.update:
            return 1 if show(tr("{count} Objekte, {version}", count=len(pool), version=version), validate(data, args.vt, names, terminal), pool, names) else 0
        path = args.update
        update = path.read_bytes()
        changes = parse(update)
    except (OSError, PoolError) as err:
        print(f"NICHT LESBAR: {path}: {err}")
        return 2
    before, after, merged = validate_update(data, update, args.vt, names, terminal)
    result = parse(merged)
    known = {obj.id for obj in pool}
    replaced = len({obj.id for obj in changes} & known)
    errors = show(tr("Aktiver Pool: {count} Objekte, {version}", count=len(pool), version=version), before, pool, names)
    errors += show(tr("Update: {replaced} Objekte ersetzt, {value} neu, danach {count} Objekte. Dadurch neu", replaced=replaced,
                      value=len(result) - len(pool), count=len(result)), after, result, names)
    if any(f.level == "error" for f in after):
        print(tr("Bei einem fehlerhaften Update loescht das Terminal den ganzen Pool, nicht nur das Update (C.2.6)"))
    if args.merged and not errors:
        args.merged.write_bytes(merged)
    elif args.merged:
        print(tr("{merged} wurde wegen der Fehler nicht geschrieben", merged=args.merged))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
