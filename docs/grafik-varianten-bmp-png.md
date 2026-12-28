# Grafik-Varianten: BMP oder PNG je nach Terminal

Status: Idee, noch nicht umgesetzt.

## Ziel

Die ECU hält beide Bildvarianten bereit. Beim Verbinden fragt sie die VT-Version
ab und überträgt nur die passende:

- bis VT5: Picture Graphic (ID-Typ 20), Palettenbild
- ab VT6: PNG in Graphic Data (Typ 46), angezeigt über Scaled Graphic (Typ 48)

Objekte laut ISO 11783-6: B.12.2, B.27 und B.28.

## Vorschlag: ein gemeinsamer Teil, zwei Bildteile

| Datei | Inhalt | Übertragen |
|---|---|---|
| `Pool.common.iop` | alles außer Bildern | immer |
| `Pool.bmp.iop` | Picture Graphics | bis VT5 |
| `Pool.png.iop` | Scaled Graphics und Graphic Data | ab VT6 |

Der Trick ist die Objekt-ID: Bild 20000 ist in der einen Variante ein Picture
Graphic, in der anderen ein Scaled Graphic mit derselben ID. Masken, Buttons und
Softkeys verweisen weiter auf 20000, der gemeinsame Teil bleibt also identisch.
Nur die Graphic-Data-Objekte brauchen zusätzliche IDs (Block ab 46000).

Alternative: zwei vollständige Pools. Einfacher auf der ECU, belegt aber mehr
Flash, weil alles außer den Bildern doppelt vorliegt.

## Ablauf auf der ECU

1. VT-Version, Farbmodus und unterstützte Objekttypen abfragen
   (Get Supported Objects, D.14/D.15, ab VT4).
2. PNG nur bei Version >= 6 und gemeldeten Typen 46 und 48, sonst BMP.
3. Prüfen, ob diese Variante schon im Terminal gespeichert ist, sonst übertragen.
4. Erst nach beiden Teilen "End of Object Pool" senden.
5. Lehnt das Terminal den PNG-Pool ab: Pool löschen und BMP übertragen.

## Zu beachten

- **Versionslabel:** BMP und PNG brauchen verschiedene Labels. Sonst lädt ein
  Terminal eventuell die falsche gespeicherte Variante.
- **Laufzeitbefehle:** Die beiden Typen haben unterschiedliche Attribute. Code,
  der Attribute eines Bildes ändert, muss die Variante kennen. Bilder über
  Object Pointer umzuschalten sollte in beiden Varianten gleich funktionieren.
- **Makros** am Bild gesondert prüfen.
- **AUX Typ 1** (Typ 29, 30): Dort ist laut Objekthierarchie nur Picture Graphic
  erlaubt. Solche Bilder bleiben BMP.
- **Farben:** PNG bringt eigene Farben mit und folgt weder Colour Map noch
  Colour Palette.
- **Quelle:** Für die PNG-Variante das Original-PNG verwenden, nicht das
  umgewandelte BMP. Sonst gibt es keinen Qualitätsgewinn.
- **Speicher:** Die ECU braucht Flash für beide Varianten. Ob PNG kleiner ist als
  RLE, hängt vom Bild ab und muss gemessen werden.

## PNG im Pool

Nach ISO 11783-6:2018, in eigenen Worten:

- Kette: Maske -> Scaled Graphic -> Graphic Data. Graphic Data darf nicht selbst
  in einer Maske stehen (Table A.2).
- Das Scaled Graphic kann auf Graphic Data, Picture Graphic, Object Pointer oder
  NULL zeigen (B.28). Das Ziel lässt sich zur Laufzeit umschalten.
- Einpassen mit Seitenverhältnis, mittig: ScaleType 0x2C. Originalgröße: 0.
- Höchstens 32 Bit RGBA (B.27).
- Empfehlung aus Erfahrung: 8 Bit je Kanal, ohne Interlacing, ohne
  überflüssige Metadaten, kleine Abmessungen.

## Was der Generator können muss

- je Bild optional eine zweite Quelldatei (PNG), sonst Rückfall auf BMP
- drei Teildateien und zum Vergleich beide vollständigen Pools erzeugen
- beide Varianten getrennt gegen ihre VT-Version prüfen
- eine gemeinsame `.iop.h`, da die IDs gleich bleiben

Die BMP-Variante lässt sich mit [Bitmap Auto Optimize](bitmap-auto-optimize.md)
verkleinern.

## Offen

- Kann die ISOBUS-Bibliothek auf der ECU einen Pool aus mehreren Teilen senden?
- Zeigen reale VT6-Terminals PNG richtig an,
  auch mit Transparenz? Laut Norm ist die Unterstützung ab VT6 Pflicht.
