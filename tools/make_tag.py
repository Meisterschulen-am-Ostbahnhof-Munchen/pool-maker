"""Setzt den Tag der Version aus poolmaker/__init__.py, z. B. v0.2.0. Laedt nichts hoch.

    python tools/make_tag.py --check    nur pruefen, ob alles bereit ist
    python tools/make_tag.py            pruefen und den Tag setzen

Der Tag entsteht nur, wenn main sauber und genau so auf GitHub ist, die SBOM stimmt und es den Tag noch nicht gibt.
Die Pruefungen in tests/ vorher selbst laufen lassen. Ein veroeffentlichter Tag wird nie verschoben, auch nach einem
Fehler nicht: dann die naechste Nummer nehmen. Nach dem Tag bekommt main die naechste Nummer mit "-dev" (0.3.0-dev).
"""
import re
import subprocess
import sys

from make_sbom import ROOT, program_version

REPO = re.compile(r"[/:]Meisterschulen-am-Ostbahnhof-Munchen/pool-maker(?:\.git)?$")


def git(*args) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


def problems(version: str, tag: str) -> list[str]:
    if not REPO.search(git("remote", "get-url", "origin")):
        return ["Tags gehoeren nur ins oeffentliche Repo pool-maker"]
    found = []
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        found.append(f"{version} ist ein Zwischenstand, zuerst die Nummer in poolmaker/__init__.py festlegen")
    git("fetch", "--quiet", "origin", "main")
    if git("branch", "--show-current") != "main":
        found.append("nicht auf main")
    if git("status", "--porcelain"):
        found.append("nicht committete Aenderungen")
    if git("rev-parse", "HEAD") != git("rev-parse", "origin/main"):
        found.append("main ist nicht auf dem Stand von GitHub")
    if git("tag", "--list", tag) or git("ls-remote", "--tags", "origin", f"refs/tags/{tag}"):
        found.append(f"den Tag {tag} gibt es schon")
    sbom = subprocess.run([sys.executable, str(ROOT / "tools/make_sbom.py"), "--check"], capture_output=True, text=True)
    if sbom.returncode:
        found.append((sbom.stdout + sbom.stderr).strip())
    return found


if __name__ == "__main__":
    number = program_version()
    name = f"v{number}"
    found = problems(number, name)
    if found:
        sys.exit("\n".join(found) + "\nkein Tag gesetzt")
    if "--check" in sys.argv:
        print(f"bereit fuer {name}")
    else:
        git("tag", "-a", name, "-m", f"Pool Maker {number}")
        print(f"{name} gesetzt, noch nicht hochgeladen: git push origin {name}")
