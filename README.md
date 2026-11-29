# Rigol DHO802 – Messwerkzeuge (SCPI über LAN)

Kleine, abhängigkeitsfreie Python-Werkzeuge, um ein Rigol-Oszilloskop der
DHO800/900-Serie über das lokale Netz zu steuern: Kanäle einstellen, Messwerte
abfragen, Kurven als CSV ziehen, Screenshots holen, das Display live im Browser
verfolgen und Messreihen über die Zeit protokollieren.

*Lightweight Python tooling for controlling Rigol DHO800/900 series
oscilloscopes over LAN SCPI (port 5555) – no VISA/pyvisa required.*

![Screenshot](docs/bilder/screenshot.png)

## Warum ohne pyvisa

Der Kern (`dho802/core.py`) spricht direkt per TCP-Socket mit Port 5555. Das
vermeidet VISA-Runtimes, beschleunigt einzelne Kommandos und macht binäre
Blöcke (Screenshots, Waveform) verlässlich lesbar. Einzige Abhängigkeit für
den Kern: die Python-Standardbibliothek.

## Voraussetzungen

- Python 3.8+
- Oszilloskop im selben Netz, SCPI über TCP/IP aktiv (standardmäßig an)
- IP des Geräts (Utility → IO Setting → LAN)

Optional für die Zusatzskripte: `matplotlib` (Diagramme), `Pillow` (GIF).

```
pip install -r requirements.txt
```

## Schnellstart

IP anpassen – entweder in `dho802/core.py` (`DEFAULT_HOST`) oder pro Aufruf mit
`--host`:

```bash
python scope.py status
python scope.py --host 192.168.1.50 status
```

## Kommandozeile (`scope.py`)

| Befehl | Wirkung |
|---|---|
| `scope.py idn` | Geräteidentifikation |
| `scope.py status` | Zeitbasis, Trigger, beide Kanäle |
| `scope.py errors` | SCPI-Fehlerqueue lesen/leeren |
| `scope.py shot bild.png` | Display-Screenshot (PNG) |
| `scope.py timebase 20us [--offset -40us]` | Zeitbasis |
| `scope.py channel 1 --scale 500mV --offset -1.4V --coupling AC --probe 10` | Kanal konfigurieren |
| `scope.py trigger edge CHAN1 --level 1.5V [--sweep SING]` | Flankentrigger |
| `scope.py measure VPP CHAN1` | einzelner Messwert |
| `scope.py measure --all CHAN1` | VMIN VMAX VAVG VPP VRMS f T Rise Fall |
| `scope.py capture kurve.csv --ch 1` | Rohdaten als CSV (`time_s,volt_v`) |
| `scope.py single` / `run` / `stop` / `autoset` | Aufnahme steuern |

Werte akzeptieren SI-Präfixe: `20us`, `500mV`, `-1.4V`, `1k`.

## Aufzeichnung und Auswertung

```bash
python drift_log.py --seconds 180 --interval 1.0   # Messreihe -> messungen/drift.csv
python plot_drift.py                               # -> messungen/drift.png
```

![Drift](docs/bilder/drift.png)

`drift_log.py` schreibt VMIN/VMAX/VAVG/VPP/VRMS im gewählten Takt mit und
berechnet am Ende Spanne und Trend (mV/min). `plot_drift.py` zeichnet daraus ein
Diagramm.

## Live-Bild im Browser

```bash
python scope_live.py [IP]
```

Startet `http://127.0.0.1:8765/` mit etwa 5 Bildern/s vom Display. Zwischen
Vorschaubild und Rohdaten-Capture nicht parallel betreiben – das Gerät mag
nicht viele gleichzeitige Verbindungen. Der Live-Server zieht dauerhaft einen
eigenen Socket.

## Display-Aufzeichnung als GIF

```bash
python record_gif.py
```

Nimmt 14 Frames im Abstand von 0,5 s auf und speichert `messungen/display.gif`.

## Hinweise zum DHO802

- Nach jedem Binärblock (`:DISPlay:DATA?`, `:WAVeform:DATA?`) bleibt ein CR/LF
  im Socket – `_drain_eol()` räumt das weg, sonst verrutscht die nächste Antwort.
- Nicht verfügbare Messwerte liefert die Firmware als `9.9E+37`; das Skript gibt
  dafür `n/a` aus.
- `:WAVeform:DATA?` liefert im `NORMal`-Modus 1000 Punkte (8 Bit, BYTE-Format).
  Umrechnung: `v = (byte - yorigin - yreference) * yincrement`.
- Ein Query-Timeout hinterlässt den Socket unsauber – `measure()` verbindet dann neu.
- `:RUNState?`, `:DISPlay:PERSist?` und `:CHANnel1:SKEW?` kennt die Firmware
  (00.01.02) nicht.
- Beim Skalenwechsel verschiebt das Gerät den Offset mit (der Trace bleibt
  optisch stehen) – Offset nach dem Skalenwechsel neu setzen.
- Es gibt kein Rohspeicher-Export für DHO-Geräte über die Nomenklatur der
  DS1000Z; verfügbar ist der Screen-Buffer (1000 Punkte).

## Projektstruktur

```
scope.py            Kommandozeile
dho802/core.py      SCPI-Kern (Scope-Klasse)
scope_live.py       Live-Ansicht als HTTP-Server
drift_log.py        Messreihe über Zeit
plot_drift.py       Diagramm aus der Messreihe
record_gif.py       Display-Aufzeichnung
messungen/          Messdaten (nicht im Repo)
docs/bilder/        Bilder für dieses README
```

## Lizenz

MIT – siehe [LICENSE](LICENSE).
