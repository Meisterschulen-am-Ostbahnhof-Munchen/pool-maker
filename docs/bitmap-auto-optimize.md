# Bitmap Auto Optimize

Status: geplant, noch nicht umgesetzt.

## Idee

RLE wird pro Bild im Projekt eingestellt (`Encoding` in der `.jop`). Der Generator soll auf Wunsch
selbst die kleinste Darstellung wählen, ohne dass sich ein Pixel ändert. Auch die Norm empfiehlt, die
kleinere Variante zu senden (ISO 11783-6, B.12.2).

## Betriebsarten

| Modus | Verhalten |
|---|---|
| `off` (Standard) | Einstellung aus der `.jop` übernehmen |
| `report` | Pool unverändert lassen, mögliche Ersparnis je Bild melden |
| `on` | je Bild die kleinste verlustfreie Darstellung schreiben |

Die `.jop` wird in keinem Modus verändert.

## Regeln für `on`

1. Bild wie eingestellt in Palettenindizes umwandeln.
2. Roh und RLE erzeugen, die kleinere Variante nehmen. Bei Gleichstand roh.
3. Farbtiefe nur senken, wenn alle benutzten Indizes hineinpassen
   (4 Bit: 0-15, 1 Bit: 0-1). Bei aktiver Transparenz gilt das auch für den
   Transparenzindex.
4. Größe, Transparenz, Blinken und Objekt-ID bleiben gleich.
5. Kontrolle: Ergebnis wieder entpacken und Pixel für Pixel vergleichen.

Nicht Teil davon, weil nicht verlustfrei oder mit Folgen für das Layout:
Farben reduzieren, Bild skalieren, Ränder abschneiden.

## Erwartete Ersparnis

Sie hängt stark von den Bildern ab: Flächige Symbole schrumpfen mit RLE deutlich, Fotos und Verläufe kaum.
Bei Bildern, die über *Einfügen > Bild ...* ins Projekt kommen, ist RLE schon passend eingestellt.

## Offen

- RLE bei 1 und 4 Bit vor dem Einsatz auf echten Terminals prüfen.
