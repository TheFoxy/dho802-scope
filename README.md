# Messwerkzeuge: Rigol DHO802 und ZOYI ZT703S

Kleine Python-Werkzeuge für zwei Messgeräte am Reparaturplatz:

- **Rigol DHO802** (DHO800/900-Serie) über LAN-SCPI (Port 5555) – Kanäle
  einstellen, Messwerte abfragen, Kurven als CSV ziehen, Screenshots holen und
  das Display live im Browser verfolgen.
- **ZOYI ZT703S** (auch ZT706S) mit [OpenOSC](https://github.com/bve/OpenOSC)-Firmware
  über USB (virtueller COM-Port) – Oszilloskop, Multimeter und Signalgenerator.

*Lightweight Python tooling for a Rigol DHO800/900 over LAN SCPI and a
ZOYI ZT703S scopemeter running OpenOSC over USB CDC.*

![Screenshot](docs/bilder/screenshot.png)

## Warum ohne pyvisa

Der Kern (`dho802/core.py`) spricht direkt per TCP-Socket mit Port 5555. Das
vermeidet VISA-Runtimes, beschleunigt einzelne Kommandos und macht binäre
Blöcke (Screenshots, Waveform) verlässlich lesbar. Einzige Abhängigkeit für
den Kern: die Python-Standardbibliothek.

## Voraussetzungen

- Python 3.8+
- Rigol DHO802 im selben Netz, SCPI über TCP/IP aktiv (standardmäßig an),
  IP des Geräts unter Utility → IO Setting → LAN
- für das ZT703S: OpenOSC-Firmware ab 0.21.9, USB-Kabel und am Gerät
  **Settings → Files & USB → USB Remote** einschalten

Der DHO802-Kern braucht nur die Standardbibliothek. Für das ZT703S kommt
`pyserial` dazu:

```
pip install -r requirements.txt
```

Optional für die Zusatzskripte: `matplotlib` (Diagramme), `Pillow` (GIF).

## Schnellstart

IP anpassen – entweder in `dho802/core.py` (`DEFAULT_HOST`) oder pro Aufruf mit
`--host`:

```bash
python scope.py status
python scope.py --host 192.168.1.50 status
```

## Kommandozeile DHO802 (`scope.py`)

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
eigenen Socket. Ein anderer HTTP-Port lässt sich als zweites Argument setzen:
`python scope_live.py 192.168.178.39 8770` (nötig, wenn der zoyi_gui-MCP-Server
auf 8765 läuft).

## Display-Aufzeichnung als GIF

```bash
python record_gif.py
```

Nimmt 14 Frames im Abstand von 0,5 s auf und speichert `messungen/display.gif`.

## ZOYI ZT703S / ZT706S (OpenOSC, USB)

### Sicherheit zuerst

Die USB-Buchse des ZT703S ist **nicht** von den Messeingängen getrennt. Sobald
das Kabel am Rechner steckt, liegen Probe-Masse und Eingänge auf USB-/Rechner-
Masse. Wer an einem Netzteil primärseitig oder an einem nicht potentialfreien
Kreis misst, verbindet dessen Potential über das Messgerät mit dem Rechner –
das kann Gerät und PC zerstören und ist gefährlich. Dann **USB abziehen**
(Akkubetrieb) oder einen USB-Isolator verwenden. Niemals Netzspannung mit
angeschlossenem USB-Kabel messen.

### Anschluss

1. Am Messgerät **Settings → Files & USB → USB Remote** einschalten.
2. USB-Kabel an den Rechner (möglichst direkt, nicht über einen Hub).
3. Port prüfen und verbinden:

```bash
python zt.py ports      # COMx mit VID:PID 0483:572A = ZT703S
python zt.py status
```

Ohne `--port` wird das Gerät automatisch erkannt. Es darf immer nur **ein**
Programm den COM-Port halten – also entweder diese Skripte oder `zoyi_gui`.

### Kommandozeile (`zt.py`)

| Befehl | Wirkung |
|---|---|
| `zt.py idn` / `status` / `errors` | Identifikation, Einstellungen, SCPI-Fehlerqueue |
| `zt.py shot bild.bmp` | Bildschirm als BMP (320×240) |
| `zt.py timebase 200us [--offset 0]` | Zeitbasis |
| `zt.py channel 1 --scale 500mV --offset -1.4V --coupling DC --probe 10` | Kanal |
| `zt.py trigger edge CHAN1 --level 1.5V --sweep AUTO` | Flankentrigger |
| `zt.py measure --all CH1` | alle Messwerte des Geräts |
| `zt.py capture kurve.csv --single` | Frame als CSV (`time_s,ch1_v,ch2_v`) |
| `zt.py dmm [--function dc_volts]` | eine Multimeter-Messung |
| `zt.py dmm-log 30 --interval 0.5 --csv dmm.csv` | Messreihe mit min/max/mittel |
| `zt.py mode dmm` / `mode scope` | Gerätemodus umschalten |
| `zt.py scpi "TIM:SCAL?"` / `scpi --set "TIM:SCAL 1e-3"` | beliebiges SCPI |
| `zt.py gen --func SIN --freq 1k [--output on]` | Signalgenerator (Ausgang bleibt aus, wenn nicht ausdrücklich `--output on`) |

Werte akzeptieren SI-Präfixe (`200us`, `500mV`, `1k`). `measure` versteht auch
die Rigol-Namen (`VPP`, `VRMS`, `VAVG`, `FREQ`, …).

### Gemeinsam messen (`bench.py`)

`bench.py` verbindet beide Geräte und stellt sie nebeneinander:

```bash
python bench.py status
python bench.py measure
python bench.py capture messungen/bench --single
python bench.py dmm 10 --interval 0.5
```

```
Groesse         DHO CH1       ZT CH1      DHO CH2       ZT CH2
VPP           1.204 V      1.198 V      0.998 V      1.002 V
VRMS          0.601 V      0.599 V      ...
```

Fehlt ein Gerät (aus oder nicht im Netz), läuft der Rest weiter und es gibt
einen Hinweis. Mit `--no-dho` / `--no-zt` lässt sich eines bewusst weglassen,
`--dho-host` und `--zt-port` wählen die Adresse.

### GUI parallel nutzen (`zt_mcp.py`, `bench.py --via-gui`)

Seit **zoyi_gui 0.1.9** hat die App einen MCP-Server. Damit darf die GUI
laufen und das Live-Bild zeigen, während hier gemessen wird: die App hält den
COM-Port, die Skripte sprechen nur HTTP (`http://127.0.0.1:8765/mcp`).

Voraussetzungen:

- zoyi_gui **0.1.9 oder neuer** (aktuell 0.1.10)
- App mit MCP starten: `zoyi_gui.exe COM3 --mcp` – oder einmal **… → MCP server**
  anklicken (die App merkt sich die Einstellung)
- für den DMM-Modus mit Firmware **älter als 0.22.10**: in der App
  **More → Auto reconnect** einschalten, sonst verweigert sie den Moduswechsel
  (der USB-Link startet dabei neu)

```bash
python zt_mcp.py status
python zt_mcp.py measure --all CH1
python zt_mcp.py capture messungen/gui_kurve.csv
python zt_mcp.py shot messungen/gui_screen.png
python zt_mcp.py dmm --function dc_volts
python zt_mcp.py dmm-log 10 --interval 0.5
python zt_mcp.py scpi "TIM:SCAL?"
python bench.py --via-gui measure          # DHO802 + ZT über die GUI
```

Was über MCP geht: Status, Messwerte, DMM (Lesen, Funktion, Log), Screenshot
(PNG), beliebige SCPI-Abfragen und -Kommandos sowie `WAV:FRAM?` als
base64-Block – daraus entsteht dieselbe CSV wie beim direkten Weg. Der Frame
entspricht dem **Fenster, das die App gerade zeigt** (inkl. ihrer
Punktreduzierung); `WAV:STAR/STOP/POIN` gehören der App und lassen sich nicht
setzen. `--single` wird ignoriert.

Nicht parallel: `zt.py`/`bench.py` ohne `--via-gui` und die GUI – beide wollen
den COM-Port. Der MCP-Port 8765 kollidiert außerdem mit `scope_live.py`; für
das DHO-Live-Bild dann `python scope_live.py <IP> 8770` verwenden.

### Hinweise zur Firmware 0.21.19

- `SYST:MODE` (Scope/DMM/Generator) startet die USB-Verbindung neu; der
  Port verschwindet für ein bis zwei Sekunden. `zt.py` wartet und verbindet
  automatisch neu.
- In 0.21.19 gibt es noch kein `SYST:PAR` (Parallelbetrieb) und kein
  `ACQ:STAT?`/`ACQ:SETT?`; die Einzelabfragen funktionieren.
- `*OPC?` liefert nach `SING` `NAN`. Zum Warten auf eine Einzelaufnahme wird
  deshalb `TRIG:STAT?` gepollt; hängt der Trigger, wird er nach der halben
  Wartezeit einmal erzwungen.
- `WAV:MEAS?` liefert 17 Felder: Frequenz, Vpp, RMS, Periode, Mittelwert, Min,
  Max, AC-RMS, Duty, Flanken, reserviert, Hardware-Zähler, Amplitude, Top,
  Bottom, Clipped, Frequenzquelle.
- `DISP:DATA?` liefert ein 16-Bit-BMP (153.666 Bytes, 320×240), kein PNG.
- DMM-Status: `ok`, `no_reading` (Gerät wechselt gerade), `overload`,
  `busy`, … – nur bei `ok` ist der Wert gültig.
- `WAV:FRAM?` liefert beide aktiven Kanäle einer Aufnahme in einem Block;
  das ist schneller und konsistenter als zwei `WAV:DATA?`-Abfragen.

Details und weitere Befehle: [docs/zt703s.md](docs/zt703s.md) sowie die
[OpenOSC-SCPI-Referenz](https://github.com/bve/OpenOSC/wiki/SCPI-Reference).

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
scope.py            Kommandozeile DHO802
dho802/core.py      SCPI-Kern DHO802 (Scope-Klasse)
zt.py               Kommandozeile ZT703S
zt703s/core.py      SCPI-Kern ZT703S (Meter-Klasse)
zt703s/mcp.py       MCP-Client für zoyi_gui (GUI parallel)
zt_mcp.py           Kommandozeile über den zoyi_gui-MCP-Server
bench.py            beide Geräte gemeinsam
units.py            SI-Präfixe (parse_si) für beide Kerne
scope_live.py       Live-Ansicht als HTTP-Server
drift_log.py        Messreihe über Zeit
plot_drift.py       Diagramm aus der Messreihe
record_gif.py       Display-Aufzeichnung
messungen/          Messdaten (nicht im Repo)
docs/bilder/        Bilder für dieses README
docs/zt703s.md      SCPI- und Firmware-Notizen zum ZT703S
```

## Lizenz

MIT – siehe [LICENSE](LICENSE).
