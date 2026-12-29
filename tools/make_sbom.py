"""Erzeugt sbom.cdx.json (CycloneDX) aus requirements.txt und den installierten Paketen.

    python tools/make_sbom.py            schreiben
    python tools/make_sbom.py --check    nur pruefen, ob die Datei noch stimmt (Exitcode 1, wenn nicht)

Nach jeder Aenderung an requirements.txt oder an der Version in poolmaker/__init__.py neu erzeugen, die Pakete muessen in genau diesen Versionen installiert sein.
Ohne Zeitstempel und Seriennummer, damit sich die Datei nur aendert, wenn sich der Inhalt aendert.
"""
import json
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "sbom.cdx.json"
NOT_BUNDLED = {"libimagequant"}  # nennt Pillow, steckt aber nicht in den fertigen Paketen


def program_version() -> str:
    return re.search(r'^__version__ = "([^"]+)"', (ROOT / "poolmaker/__init__.py").read_text("utf-8"), re.M)[1]


def purl(name: str, version: str) -> str:
    return f"pkg:pypi/{re.sub(r'[-_.]+', '-', name).lower()}@{version}"


def bundled(name: str, version: str, ref: str) -> list[dict]:
    """Was im Paket mitkommt und eigene Sicherheitsluecken haben kann."""
    if name.lower().startswith("pyside6"):  # Qt hat immer die Version von PySide6
        return [{"type": "library", "bom-ref": f"{ref}#qt", "name": "Qt", "version": version,
                 "licenses": [{"expression": "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only"}], "cpe": f"cpe:2.3:a:qt:qt:{version}:*:*:*:*:*:*:*"}]
    if name.lower() != "pillow":  # shiboken6 nennt vor allem, womit es gebaut wurde
        return []
    found = []
    for file in metadata.files(name) or ():
        if "sboms" in file.parts and file.name.endswith(".cdx.json"):
            for part in json.loads(file.read_text("utf-8")).get("components", ()):
                if part.get("scope") != "excluded" and part["name"] not in NOT_BUNDLED and not part["name"].startswith("PIL."):
                    found.append({"type": part["type"], "bom-ref": f"{ref}#{part['name'].replace(' ', '')}",
                                  **{key: part[key] for key in ("name", "version", "scope", "licenses") if key in part}})
    return found


def build() -> str:
    wanted = dict(line.split("==") for line in (ROOT / "requirements.txt").read_text("utf-8").split())
    todo, components, links = list(wanted), {}, {}
    while todo:
        name = todo.pop(0)
        info = metadata.metadata(name)
        version = info["Version"]
        if version != wanted.get(name, version):
            sys.exit(f"{name}: installiert ist {version}, in requirements.txt steht {wanted[name]}")
        ref = purl(name, version)
        if ref in components:
            continue
        # Abhaengigkeiten ohne "extra", so wie pip sie mitinstalliert
        needs = [re.match(r"[\w.-]+", text)[0] for text in metadata.requires(name) or () if "extra ==" not in text]
        inside = bundled(name, version, ref)
        components[ref] = {"type": "library", "bom-ref": ref, "name": info["Name"], "version": version,
                           "licenses": [{"expression": info["License-Expression"]}], "purl": ref} | ({"components": inside} if inside else {})
        links[ref] = [purl(need, metadata.version(need)) for need in needs] + [part["bom-ref"] for part in inside]
        links |= {part["bom-ref"]: [] for part in inside}
        todo += needs
    links["pool-maker"] = [purl(name, version) for name, version in wanted.items()]
    data = {
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json", "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {"component": {
            "type": "application", "bom-ref": "pool-maker", "supplier": {"name": "Meisterschulen am Ostbahnhof, München"}, "name": "Pool Maker",
            "version": program_version(),
            "licenses": [{"expression": "EPL-2.0 OR GPL-2.0-or-later"}],
            "externalReferences": [{"type": "vcs", "url": "https://github.com/Meisterschulen-am-Ostbahnhof-Munchen/pool-maker"}]}},
        "components": [components[ref] for ref in sorted(components)],
        "dependencies": [{"ref": ref, "dependsOn": sorted(links[ref])} for ref in sorted(links)]}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    text = build()
    if "--check" in sys.argv:
        good = TARGET.is_file() and TARGET.read_text("utf-8") == text
        print("alles in Ordnung" if good else "sbom.cdx.json stimmt nicht mehr, bitte tools/make_sbom.py ausfuehren")
        sys.exit(not good)
    TARGET.write_text(text, "utf-8", newline="\n")
    print(f"{TARGET.name}: {text.count(chr(34) + 'bom-ref' + chr(34)) - 1} Bestandteile")
