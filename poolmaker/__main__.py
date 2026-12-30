"""python -m poolmaker <Projekt.jvp> -o <Ausgabe.iop>

Schreibt <Ausgabe.iop> und <Ausgabe.iop>.h, mit einer poolmaker.toml neben dem
Projekt auch die .gcf fuer 4diac (siehe gcf.py). Bei einem mehrsprachigen Projekt
entsteht zu jeder weiteren Sprache <Ausgabe>_<Sprache>.iop (siehe translations.py). Bei Fehlern wird nichts geschrieben.
"""
import argparse
import sys
import tomllib
from pathlib import Path

from . import __version__
from .gcf import build_gcf, check_settings
from .generator import Generator
from .header import build_header
from .iop import PoolError, serialize
from .language import add_option, from_command_line, tr
from .project import PLATFORMS, load
from .symbols import build_symbols
from .translations import check_translations
from .validate import Validator

from_command_line()
parser = argparse.ArgumentParser(prog="poolmaker")
add_option(parser)
parser.add_argument("--version", action="version", version=f"Pool Maker {__version__}", help=tr("Versionsnummer anzeigen"))
parser.add_argument("jvp", type=Path)
parser.add_argument("-o", "--output", type=Path, required=True)
args = parser.parse_args()
project = load(args.jvp)
generator = Generator(project)
pool, errors = generator.build()
for warning in generator.warnings:
    print(tr("Warnung: {text}", text=warning), file=sys.stderr)
files = {}
if not errors:
    try:
        data, symbols = serialize(pool), build_symbols(project)
        files[args.output] = data
        files[args.output.with_name(args.output.name + ".h")] = build_header(symbols)
        config = args.jvp.parent / "poolmaker.toml"
        targets = tomllib.loads(config.read_text(encoding="utf-8")).get("4diac", []) if config.is_file() else []
        for settings in targets if isinstance(targets, list) else [targets]:
            check_settings(settings)
            folder = (config.parent / settings["folder"]).resolve()
            if not folder.is_dir():
                raise ValueError(tr("poolmaker.toml, [4diac]: Ordner {folder} gibt es nicht", folder=folder))
            files.update({folder / name: content for name, content in build_gcf(symbols, settings).items()})
        for warning in symbols.warnings if targets else ():
            print(tr("Warnung: {text}", text=warning), file=sys.stderr)
    except (PoolError, ValueError) as err:
        errors.append(str(err))
if not errors:
    vt = PLATFORMS.get(project.platform, 6)  # Ausgabe vor dem Schreiben selbst pruefen
    checker = Validator(pool, vt, {oid: source.name for oid, source in project.objects.items()})
    findings = checker.run()
    for item in findings:
        where = f"{checker.label(item.object_id)}: " if item.object_id is not None else ""
        if item.level == "error":
            errors.append(where + item.text)
        else:
            print(f"{item.title}: {where}{item.text}", file=sys.stderr)
    pools, findings = check_translations(project, pool, vt, checker.names)
    files.update({args.output.with_name(f"{args.output.stem}_{code}{args.output.suffix}"): serialize(objects) for code, objects in pools.items()})
    for code, item in findings:
        text = (f"[{code}] {checker.label(item.object_id)}: " if code and item.object_id is not None else "") + item.text
        errors.append(text) if item.level == "error" else print(f"{item.title}: {text}", file=sys.stderr)
if errors:
    print("\n".join(tr("Fehler: {line}", line=line) for text in errors for line in text.splitlines()), file=sys.stderr)
    old = tr(", die vorhandene Datei ist noch die alte") if args.output.exists() else ""
    print(tr("Build abgebrochen, nichts geschrieben{old}", old=old), file=sys.stderr)
    sys.exit(1)
args.output.parent.mkdir(parents=True, exist_ok=True)
for path, content in files.items():
    path.write_bytes(content)
print(tr("{count} Objekte, {count2} Bytes, geprueft fuer VT-Version {vt}", count=len(pool), count2=len(data), vt=vt))
print("\n".join(f"  {path}" for path in files))
