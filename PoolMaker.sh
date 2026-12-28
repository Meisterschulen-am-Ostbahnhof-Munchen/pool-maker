#!/usr/bin/env bash
# Startet die Oberflaeche unter Linux: PoolMaker.sh [Projekt.jvp]
# Mit --menue entsteht ein Eintrag im Anwendungsmenue, danach genuegt ein Klick.
set -u
root="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
python="$root/.venv/bin/python"

# Ohne Terminal (Start aus dem Menue) erscheinen Meldungen als Fenster
notify() {
  echo "$1"
  if [ ! -t 1 ] && command -v notify-send >/dev/null; then
    notify-send "Pool Maker" "$1"
  fi
}

fail() {
  echo "$1" >&2
  if [ ! -t 2 ]; then
    if command -v zenity >/dev/null; then
      zenity --error --no-markup --title "Pool Maker" --text "$1"
    elif command -v kdialog >/dev/null; then
      kdialog --title "Pool Maker" --error "$1"
    fi
  fi
  exit 1
}

# installed.txt ist die requirements.txt, nach der zuletzt eingerichtet wurde. Ist sie anders, holt pip die Pakete neu.
# Klappt das nicht, z. B. ohne Internet, genuegen vorhandene Pakete, und der naechste Start versucht es wieder.
setup() {
  cmp -s "$root/requirements.txt" "$root/.venv/installed.txt" && return
  if "$python" -c "import PIL, PySide6.QtWidgets" 2>/dev/null; then
    notify "Die Pakete werden aktualisiert."
    "$python" -m pip install -r "$root/requirements.txt" || return 0
  else
    python3 -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>/dev/null ||
      fail "Pool Maker braucht Python ab 3.11."
    notify "Die Python-Umgebung wird eingerichtet, das dauert beim ersten Mal etwas."
    python3 -m venv "$root/.venv" ||
      fail "Die Python-Umgebung ließ sich nicht anlegen. Unter Debian und Ubuntu fehlt oft das Paket python3-venv."
    "$python" -m pip install -r "$root/requirements.txt" ||
      fail "Die Pakete ließen sich nicht installieren. Besteht eine Verbindung zum Internet?"
  fi
  cp "$root/requirements.txt" "$root/.venv/installed.txt"
}

menu() {
  local folder="${XDG_DATA_HOME:-$HOME/.local/share}/applications" path="$root/PoolMaker.sh"
  # Sonderzeichen im Pfad nach den Regeln fuer Exec schuetzen
  path="$(printf '%s' "$path" | sed -e 's/[\\"`$]/\\&/g' -e 's/\\/\\\\/g' -e 's/%/%%/g')"
  mkdir -p "$folder" && cat > "$folder/poolmaker.desktop" <<END || fail "Der Menüeintrag ließ sich nicht schreiben."
[Desktop Entry]
Type=Application
Name=Pool Maker
Comment=ISOBUS Object Pools bauen, prüfen und bearbeiten
Exec="$path" %f
Icon=${root//\\/\\\\}/poolmaker/icon.svg
Terminal=false
Categories=Development;
StartupWMClass=poolmaker
END
  echo "Pool Maker steht jetzt im Anwendungsmenü: $folder/poolmaker.desktop"
}

setup
if [ "${1:-}" = "--menue" ]; then
  menu
  exit
fi
export PYTHONPATH="$root"
exec "$python" -m poolmaker.gui "$@"
