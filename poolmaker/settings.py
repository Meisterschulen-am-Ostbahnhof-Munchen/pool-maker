"""Projekteinstellungen in der poolmaker.toml neben dem Projekt.

    [softkeys]
    real = 6                          gleichzeitig sichtbare Tasten
    navigation = 2                    davon zum Blaettern belegt, 0 = eigene Tasten am Geraet
    virtual = 64                      Tasten je Maske, ab VT4 immer 64
    place = "zwei Spalten rechts"
    per_line = 6                      Tasten je Spalte

    [terminal]
    file = "terminal.txt"             freiwillig, siehe terminal.py. Ihre Tastenzahlen gehen vor

    [display]                         nur noetig, wenn die JVER.xml fehlt
    mask_width = 480
    mask_height = 480
    key_width = 80
    key_height = 80

Fehlt bei den Softkeys etwas, gelten die Angaben des Projekts aus der JVER.xml.
"""
from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path

from .language import tr
from .render import PLACES
from .terminal import Terminal, load_terminal

NAME = "poolmaker.toml"
ORIENTATION = {3: PLACES[0], 6: PLACES[1]}


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    real: int = 12
    virtual: int = 64
    place: str = PLACES[1]
    per_line: int = 6
    navigation: int = 2
    terminal: str = ""  # Pfad, relativ zum Projektordner

    def __post_init__(self):
        for name, value, high in (("real", self.real, 64), ("virtual", self.virtual, 64), ("per_line", self.per_line, 64)):
            if type(value) is not int or not 1 <= value <= high:
                raise SettingsError(tr("{name}, [softkeys]: {name2} = {value!r}, erlaubt ist 1 bis {high}", name=NAME, name2=name, value=value,
                                       high=high))
        if self.virtual < 6:
            raise SettingsError(tr("{name}, [softkeys]: virtual = {virtual}, erlaubt ist 6 bis 64", name=NAME, virtual=self.virtual))
        if self.real > self.virtual:
            raise SettingsError(tr("{name}, [softkeys]: {real} reale, aber nur {virtual} virtuelle Softkeys", name=NAME, real=self.real,
                                   virtual=self.virtual))
        if type(self.navigation) is not int or not 0 <= self.navigation <= 2 or self.navigation >= self.real:
            raise SettingsError(tr("{name}, [softkeys]: navigation = {navigation!r}, erlaubt ist 0 bis 2 und weniger als reale Softkeys", name=NAME,
                                   navigation=self.navigation))
        if self.place not in PLACES:
            raise SettingsError(tr("{name}, [softkeys]: place = {place!r}, erlaubt ist {join}", name=NAME, place=self.place, join=', '.join(PLACES)))
        if not isinstance(self.terminal, str):
            raise SettingsError(tr("{name}, [terminal]: file muss ein Pfad in Anfuehrungszeichen sein", name=NAME))

    def load_terminal(self, folder: Path) -> Terminal | None:
        return load_terminal(folder / self.terminal) if self.terminal else None

    def with_terminal(self, terminal: Terminal | None) -> "Settings":
        """Die Tastenzahlen des Terminals gehen vor."""
        if not terminal:
            return self
        real = terminal.physical or min(self.real, terminal.softkeys)
        return replace(self, virtual=terminal.softkeys, real=real, navigation=min(self.navigation, real - 1))


def project_defaults(folder: Path) -> Settings:
    """Anordnung aus der JVER.xml des Projekts."""
    try:
        display = ET.parse(folder / "JVER.xml").getroot().find("DisplaySettings")
        place = ORIENTATION.get(int(display.findtext("Orientation")), PLACES[1])
        per_line = int(display.findtext("NoOfSoftKeysPerLine"))
        return Settings(per_line * (1 if place == PLACES[0] else 2), 64, place, per_line)
    except (OSError, ET.ParseError, AttributeError, TypeError, ValueError):
        return Settings()


def _tables(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise SettingsError(tr("{name} ist nicht lesbar: {err}", name=NAME, err=err)) from err


def load_settings(folder: Path) -> Settings:
    base, path = project_defaults(folder), folder / NAME
    if not path.is_file():
        return base
    try:
        data = _tables(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as err:
        raise SettingsError(tr("{name} ist nicht lesbar: {err}", name=NAME, err=err)) from err
    keys, terminal = data.get("softkeys", {}), data.get("terminal", {})
    if not isinstance(keys, dict) or not isinstance(terminal, dict):
        raise SettingsError(tr("{name}: [softkeys] und [terminal] muessen Abschnitte sein", name=NAME))
    wrong = [*(set(keys) - {"real", "navigation", "virtual", "place", "per_line"}), *(set(terminal) - {"file"})]
    if wrong:
        raise SettingsError(tr("{name}: \"{wrong}\" ist unbekannt", name=NAME, wrong=wrong[0]))
    return replace(base, **keys, **({"terminal": terminal["file"]} if "file" in terminal else {}))


def save_settings(folder: Path, settings: Settings) -> None:
    """Schreibt nur die eigenen zwei Abschnitte, alles andere bleibt Zeichen fuer Zeichen erhalten."""
    path = folder / NAME
    raw = path.read_bytes().decode("utf-8") if path.is_file() else ""
    newline = "\r\n" if "\r\n" in raw else "\n"
    old, kept, own = _tables(raw), [], False
    for line in raw.splitlines(keepends=True):
        header = re.match(r"\s*\[\[?\s*([^\[\]]+?)\s*\]", line)
        if header:
            own = header[1] in ("softkeys", "terminal")
        if not own:
            kept.append(line)
    blocks = [["[softkeys]", f"real = {settings.real}", f"navigation = {settings.navigation}", f"virtual = {settings.virtual}",
               f"place = {json.dumps(settings.place, ensure_ascii=False)}", f"per_line = {settings.per_line}"]]
    if settings.terminal:
        blocks.append(["[terminal]", f"file = {json.dumps(settings.terminal, ensure_ascii=False)}"])
    rest = "".join(kept).rstrip("\r\n")
    text = newline.join(([rest, ""] if rest else []) + [line for block in blocks for line in (*block, "")])
    new, own_keys = _tables(text), ("softkeys", "terminal")
    if {k: v for k, v in new.items() if k not in own_keys} != {k: v for k, v in old.items() if k not in own_keys}:
        raise SettingsError(tr("{name} hat einen ungewohnten Aufbau und wurde nicht geaendert", name=NAME))
    path.write_bytes(text.encode("utf-8"))
