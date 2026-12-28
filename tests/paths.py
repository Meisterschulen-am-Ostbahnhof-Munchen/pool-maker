"""Wo die Projekte fuer die Pruefungen liegen.

Ohne Angabe werden sie aus tests/example.py in einen Ordner fuer Zwischendateien erzeugt.
Die Umgebungsvariable POOL_PROJECTS nennt einen Ordner mit eigenen Projekten: <Name>/<Ordner>/<Projekt>.jvp
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path


def _examples() -> str:
    from tests.example import workspaces
    folder = tempfile.mkdtemp(prefix="poolmaker-beispiele-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    workspaces(Path(folder))
    os.environ["POOL_PROJECTS"] = folder  # Unterprozesse nehmen dieselben
    return folder


PROJECTS = Path(os.environ.get("POOL_PROJECTS") or _examples())
