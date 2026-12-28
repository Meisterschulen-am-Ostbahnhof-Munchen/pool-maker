"""Sprache aller sichtbaren Texte. Im Code stehen sie auf Deutsch, die englischen in english.py.

    tr("{count} Objekte", count=3)

Uebersetzt wird beim Aufruf, feste Tabellen auf Modulebene also erst beim Anzeigen. Ohne use() gilt Deutsch."""
from __future__ import annotations

import argparse
import os
import sys

from .english import TEXTS

LANGUAGES = {"de": "Deutsch", "en": "English"}
_current = "de"


def use(code: str) -> None:
    global _current
    if code not in LANGUAGES:
        raise ValueError(f"unknown language: {code}")
    _current = code


def current() -> str:
    return _current


def tr(text: str, /, **values) -> str:
    """Der Text in der eingestellten Sprache. Fehlt die Uebersetzung, bleibt er deutsch."""
    if _current == "en":
        text = TEXTS.get(text, text)
    return text.format(**values) if values else text


class Word(str):
    """Deutsches Wort, an dem das Programm etwas erkennt, z. B. die Art eines Verweises. Angezeigt wird es mit shown()."""
    def __new__(cls, text: str, /, **values):
        word = super().__new__(cls, text.format(**values))
        word.text, word.values = text, values
        return word


def shown(word: str) -> str:
    return tr(word.text, **{key: shown(value) if isinstance(value, str) else value for key, value in word.values.items()}) \
        if isinstance(word, Word) else tr(word)


def system() -> str:
    """Deutsch bei deutschem Betriebssystem, sonst Englisch."""
    if sys.platform == "win32":
        import ctypes
        return "de" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 7 else "en"
    return "de" if (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("de") else "en"


def from_command_line() -> None:
    """Vor dem Aufbau des Parsers rufen, damit auch die Hilfe in der richtigen Sprache kommt."""
    early = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    early.add_argument("--lang", nargs="?")
    found = early.parse_known_args()[0].lang
    use(found if found in LANGUAGES else system())


def add_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--lang", choices=LANGUAGES, help=tr("Sprache der Meldungen (Standard: wie das Betriebssystem)"))
