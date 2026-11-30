"""SCPI-Kern fuer das ZOYI ZT703S/ZT706S mit OpenOSC-Firmware (USB-CDC).

Das Geraet haengt als virtueller COM-Port am Rechner (Windows: COMx,
Linux: /dev/ttyACMx, macOS: /dev/cu.usbmodem...). Auf dem Messgeraet muss
Settings -> Files & USB -> USB Remote eingeschaltet sein.

WICHTIG (Sicherheit): Die USB-Buchse ist nicht von den Messeingaengen
getrennt. Wer am Netzteil primaerseitig oder an einem nicht potentialfreien
Kreis misst, legt dessen Potential ueber USB auf den Rechner. Dann USB-
Kabel abziehen (Akkubetrieb) oder einen USB-Isolator verwenden.

Nur ein Programm darf den COM-Port gleichzeitig halten - also entweder
dieses Modul oder zoyi_gui, nicht beides.
"""

import math
import os
import time

import serial
from serial.tools import list_ports

from units import parse_si  # noqa: F401  (fuer Aufrufer bequem mit exportiert)

DEFAULT_BAUD = 115200
STM32_VID = 0x0483
CDC_PID = 0x572A

# Reihenfolge wie im Geraet (SYST:DMM:RES? Feld 1)
DMM_FUNCTIONS = [
    ("dc_volts", "V DC", "CONF:VOLT:DC", "V"),
    ("ac_volts", "V AC", "CONF:VOLT:AC", "V"),
    ("resistance", "Ohm", "CONF:RES", "Ohm"),
    ("continuity", "Continuity", "CONF:CONT", "Ohm"),
    ("diode", "Diode", "CONF:DIOD", "V"),
    ("capacitance", "F", "CONF:CAP", "F"),
    ("dc_amps", "A DC", "CONF:CURR:DC", "A"),
    ("ac_amps", "A AC", "CONF:CURR:AC", "A"),
    ("dc_millivolts", "mV DC", "CONF:MVOL:DC", "V"),
    ("ac_millivolts", "mV AC", "CONF:MVOL:AC", "V"),
    ("dc_milliamps", "mA DC", "CONF:MCUR:DC", "A"),
    ("ac_milliamps", "mA AC", "CONF:MCUR:AC", "A"),
    ("temperature", "Temp", "CONF:TEMP", "degC"),
]

# DataStatus aus OpenOSC
HEALTH = ["ok", "no_data", "busy", "bad_argument", "unsupported",
          "bad_packet", "overload", "stale", "io_error", "timeout",
          "overflow", "hardware_error", "uncalibrated", "no_space", "no_reading"]

MEAS_FIELDS = [
    ("frequency", "Hz"), ("vpp", "V"), ("rms", "V"), ("period", "s"),
    ("mean", "V"), ("min", "V"), ("max", "V"), ("ac_rms", "V"),
    ("duty", "%"), ("rising_edges", ""), ("reserved", ""),
    ("counter", "Hz"), ("amplitude", "V"), ("top", "V"), ("bottom", "V"),
    ("clipped", ""), ("frequency_source", ""),
]


def _num(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return value


def find_port():
    """Liefert den COM-Port des ZT703S (STM32-CDC) oder None."""
    candidates = []
    for p in list_ports.comports():
        if p.vid == STM32_VID and p.pid == CDC_PID:
            candidates.append(p.device)
    if not candidates:
        # Fallback: irgendein USB-Seriell-Adapter, aber nicht der Onboard-COM1
        for p in list_ports.comports():
            desc = (p.description or "").upper()
            if p.device.upper().startswith("COM1") and "USB" not in desc:
                continue
            if "USB" in desc or p.vid is not None:
                candidates.append(p.device)
    if not candidates:
        return None

    def number(name):
        digits = "".join(c for c in name if c.isdigit())
        return int(digits) if digits else 0

    return sorted(candidates, key=number)[0]


def list_serial_ports():
    out = []
    for p in list_ports.comports():
        out.append({
            "device": p.device,
            "description": p.description,
            "vid": p.vid,
            "pid": p.pid,
            "is_meter": p.vid == STM32_VID and p.pid == CDC_PID,
        })
    return out


class Meter:
    """ZT703S/ZT706S ueber den virtuellen COM-Port (OpenOSC-SCPI)."""

    def __init__(self, port=None, baud=DEFAULT_BAUD, timeout=6.0):
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self.ser = None
        self._buf = b""

    # ---------- Verbindung ----------
    def connect(self):
        if self.ser is not None and self.ser.is_open:
            return self
        port = self.port or find_port()
        if not port:
            raise RuntimeError(
                "kein ZT703S gefunden (USB-Kabel dran? USB Remote am Geraet an?)")
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = self.baud
        ser.bytesize = serial.EIGHTBITS
        ser.parity = serial.PARITY_NONE
        ser.stopbits = serial.STOPBITS_ONE
        ser.timeout = 0.05
        ser.write_timeout = 3
        try:
            ser.open()
        except serial.SerialException:
            # Nach einem Moduswechsel kann der Port neu nummeriert sein.
            fallback = find_port()
            if not fallback or fallback == port:
                raise
            ser.port = fallback
            ser.open()
            port = fallback
        try:
            ser.dtr = True          # CDC-Link: Host ist da
        except (OSError, serial.SerialException):
            pass
        time.sleep(0.2)
        ser.reset_input_buffer()
        self.ser = ser
        self.port = port
        self._buf = b""
        return self

    def close(self):
        if self.ser is not None:
            try:
                self.ser.close()
            finally:
                self.ser = None
                self._buf = b""

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()

    # ---------- Elementaroperationen ----------
    def _fill_until(self, n, deadline, chunk=65536):
        while len(self._buf) < n:
            if time.time() > deadline:
                return False
            data = self.ser.read(min(chunk, max(1, n - len(self._buf))))
            if data:
                self._buf += data
        return True

    def _read_line(self, timeout=None):
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while True:
            self._buf = self._buf.lstrip(b"\r\n")
            pos = self._buf.find(b"\n")
            if pos >= 0:
                line = self._buf[:pos]
                self._buf = self._buf[pos + 1:]
                return line.rstrip(b"\r")
            if time.time() > deadline:
                line, self._buf = self._buf, b""
                return line.rstrip(b"\r")
            data = self.ser.read(4096)
            if data:
                self._buf += data

    def _read_block(self, timeout=None):
        """Liest einen IEEE-488.2-Block (#<n><len><daten>) oder eine Textzeile."""
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while True:
            self._buf = self._buf.lstrip(b"\r\n")
            if self._buf.startswith(b"#"):
                break
            pos = self._buf.find(b"\n")
            if pos >= 0:
                line = self._buf[:pos]
                self._buf = self._buf[pos + 1:]
                return line.rstrip(b"\r")        # z. B. b"NAN"
            if time.time() > deadline:
                return b""
            data = self.ser.read(4096)
            if data:
                self._buf += data

        if not self._fill_until(2, deadline):
            return b""
        ndigits = int(chr(self._buf[1]))
        if not self._fill_until(2 + ndigits, deadline):
            return b""
        size = int(self._buf[2:2 + ndigits].decode("ascii"))
        if not self._fill_until(2 + ndigits + size, deadline):
            raise TimeoutError(f"Block unvollstaendig ({size} Bytes erwartet)")
        data = self._buf[2 + ndigits:2 + ndigits + size]
        self._buf = self._buf[2 + ndigits + size:]
        return data

    def write(self, cmd):
        if self.ser is None:
            self.connect()
        self.ser.write((cmd + "\n").encode("ascii"))
        self.ser.flush()

    def query(self, cmd, timeout=None):
        self.write(cmd)
        text = self._read_line(timeout).decode("ascii", "replace").strip()
        if not text:
            # Keine Antwort: Puffer ist unsauber, sonst verrutscht die naechste.
            self.close()
            raise TimeoutError(f"keine Antwort auf {cmd!r}")
        return text

    def query_block(self, cmd, timeout=None):
        self.write(cmd)
        return self._read_block(timeout)

    # ---------- Basis ----------
    def idn(self):
        return self.query("*IDN?")

    def firmware(self):
        parts = self.idn().split(",")
        return parts[3].strip() if len(parts) > 3 else ""

    def mode(self):
        return self.query("SYST:MODE?")

    def capabilities(self):
        caps = {}
        raw = self.query("SYST:CAP?")
        caps["raw"] = raw
        caps["parallel"] = self.query("SYST:PAR?") == "1"
        return caps

    def errors(self):
        out = []
        for _ in range(20):
            msg = self.query("SYST:ERR?")
            out.append(msg)
            if msg.startswith("0,") or msg == "0":
                break
        return out

    def set_mode(self, mode, wait=30.0):
        """SCOPe/DMM/GENerator. Ein Moduswechsel startet die USB-Verbindung neu."""
        aliases = {"scope": "SCOP", "dmm": "DMM", "generator": "GEN", "gen": "GEN"}
        want = aliases.get(str(mode).lower(), str(mode).upper())
        try:
            current = self.mode()
        except Exception:
            current = ""
        if current == want:
            return want
        self.write(f"SYST:MODE {want}")
        time.sleep(0.3)
        try:
            self.ser.flush()
        except Exception:
            pass
        self.close()
        deadline = time.time() + wait
        last = None
        while time.time() < deadline:
            time.sleep(1.0)
            try:
                self.connect()
                if self.mode() == want:
                    return want
            except Exception as exc:          # Port noch weg oder neu nummeriert
                last = exc
                self.close()
        raise TimeoutError(f"Geraet meldet nach {wait:g} s nicht Modus {want}"
                           + (f" ({last})" if last else ""))

    def require_scope(self):
        """Scope-Befehle brauchen den Scope-Modus; sonst umschalten."""
        if self.mode() != "SCOP":
            self.set_mode("scope")
        return True

    def require_dmm(self):
        if self.mode() != "DMM":
            self.set_mode("dmm")
        return True

    # ---------- Oszilloskop ----------
    def run(self):
        self.require_scope()
        self.write("RUN")

    def stop(self):
        self.require_scope()
        self.write("STOP")

    def single(self):
        self.require_scope()
        self.write("SING")

    def force(self):
        self.require_scope()
        self.write("TFOR")

    def autoset(self):
        self.require_scope()
        self.write("AUT")

    def timebase(self, scale=None, offset=None):
        self.require_scope()
        if scale is not None:
            self.write(f"TIM:SCAL {scale:.6E}")
        if offset is not None:
            self.write(f"TIM:OFFS {offset:.6E}")

    def get_timebase(self):
        self.require_scope()
        return {
            "scale": _num(self.query("TIM:SCAL?")),
            "offset": _num(self.query("TIM:OFFS?")),
            "srate": _num(self.query("ACQ:SRAT?")),
            "mdepth": _num(self.query("ACQ:MDEP?")),
        }

    def channel(self, n, scale=None, offset=None, coupling=None,
                probe=None, display=None):
        self.require_scope()
        p = f"CHAN{int(n)}:"
        if scale is not None:
            self.write(f"{p}SCAL {scale:.6E}")
        if offset is not None:
            self.write(f"{p}OFFS {offset:.6E}")
        if coupling is not None:
            self.write(f"{p}COUP {coupling.upper()}")
        if probe is not None:
            self.write(f"{p}PROB {float(probe):g}")
        if display is not None:
            self.write(f"{p}DISP {1 if display else 0}")

    def get_channel(self, n):
        self.require_scope()
        p = f"CHAN{int(n)}:"
        return {
            "display": self.query(f"{p}DISP?"),
            "scale": _num(self.query(f"{p}SCAL?")),
            "offset": _num(self.query(f"{p}OFFS?")),
            "coupling": self.query(f"{p}COUP?"),
            "probe": _num(self.query(f"{p}PROB?")),
        }

    def trigger(self, level=None, source=None, slope=None, sweep=None):
        self.require_scope()
        if source is not None:
            self.write(f"TRIG:EDGE:SOUR {source.upper()}")
        if level is not None:
            self.write(f"TRIG:EDGE:LEV {level:.6E}")
        if slope is not None:
            self.write(f"TRIG:EDGE:SLOP {slope.upper()}")
        if sweep is not None:
            self.write(f"TRIG:SWE {sweep.upper()}")

    def get_trigger(self):
        self.require_scope()
        return {
            "state": self.query("TRIG:STAT?"),
            "sweep": self.query("TRIG:SWE?"),
            "source": self.query("TRIG:EDGE:SOUR?"),
            "level": _num(self.query("TRIG:EDGE:LEV?")),
            "slope": self.query("TRIG:EDGE:SLOP?"),
            "position": _num(self.query("TRIG:POS?")),
        }

    def measure(self, channel=1, window="SCR", snap=True, timeout=None):
        """Messwerte des Geraets (WAV:MEAS?) fuer einen Kanal."""
        self.require_scope()
        self.write(f"WAV:SOUR CHAN{int(channel)}")
        if snap:
            self.write("WAV:SNAP")
        raw = self.query(f"WAV:MEAS? {window}", timeout=timeout)
        fields = [x.strip() for x in raw.split(",")]
        if fields and fields[0] == "NAN" and len(fields) < 2:
            raise RuntimeError(f"WAV:MEAS? lieferte NAN ({self.query('SYST:ERR?')})")
        out = {}
        for i, (name, unit) in enumerate(MEAS_FIELDS):
            text = fields[i] if i < len(fields) else ""
            if unit:
                out[name] = _num(text)
            elif name == "frequency_source":
                out[name] = text
            elif name == "clipped":
                out[name] = _num(text) is not None and int(_num(text)) != 0
            elif name == "rising_edges":
                val = _num(text)
                out[name] = int(val) if val is not None else None
            else:
                out[name] = _num(text)
        return out

    def measure_many(self, channel=1):
        try:
            return self.measure(channel)
        except Exception as exc:
            return {"error": str(exc)}

    def frame(self, full=True, timeout=None):
        """Ein Frame von allen aktiven Kanaelen (WAV:FRAM?)."""
        self.require_scope()
        if full:
            mdep = int(float(self.query("ACQ:MDEP?")))
            self.write("WAV:STAR 1")
            self.write(f"WAV:STOP {mdep}")
            self.write("WAV:POIN 0")
        if timeout is None:
            scale = _num(self.query("TIM:SCAL?")) or 1e-3
            running = self.query("TRIG:STAT?") in ("RUN", "AUTO", "WAIT", "TD")
            # In RUN wartet FRAM? auf eine frische Aufnahme (bis 10 Div + 1 s)
            timeout = (2.0 + 10.0 * scale) if running else 6.0
        data = self.query_block("WAV:FRAM?", timeout=timeout)
        if not data or data.startswith(b"NAN"):
            raise RuntimeError("WAV:FRAM? lieferte keine Daten (kein Kanal aktiv?)")
        return parse_frame(data)

    def _wait_capture(self, timeout=None):
        """Auf eine beendete Einzelaufnahme warten, notfalls Trigger erzwingen."""
        scale = _num(self.query("TIM:SCAL?")) or 1e-3
        limit = timeout if timeout is not None else max(5.0, 2.0 + 10.0 * scale)
        deadline = time.time() + limit
        forced = False
        while time.time() < deadline:
            state = self.query("TRIG:STAT?")
            if state in ("STOP", "SCOP"):
                return True
            # Haengt der Trigger (z. B. Level neben dem Signal), nach der Haelfte
            # der Zeit einmal erzwingen - lieber ein Bild als gar keins.
            if not forced and time.time() > deadline - limit / 2.0:
                self.force()
                forced = True
            time.sleep(0.1)
        raise TimeoutError("kein Trigger - Level/Quelle pruefen oder --single weglassen")

    def capture(self, path, full=True, single=False, timeout=None):
        """Frame als CSV schreiben. Rueckgabe wie beim DHO802:
        (pfad, punkte, dt, vmin, vmax)."""
        self.require_scope()
        previous_sweep = None
        try:
            if single:
                previous_sweep = self.query("TRIG:SWE?")
                self.single()
                self._wait_capture(timeout)
            fr = self.frame(full=full, timeout=timeout)
        finally:
            if previous_sweep:
                self.write(f"TRIG:SWE {previous_sweep}")
                self.write("RUN")
        return write_frame_csv(path, fr)

    def screenshot(self, path):
        """Bildschirm als BMP (320x240) speichern."""
        data = self.query_block("DISP:DATA?", timeout=10)
        if not data or not data.startswith(b"BM"):
            raise RuntimeError("kein BMP empfangen")
        if not path.lower().endswith(".bmp"):
            path = os.path.splitext(path)[0] + ".bmp"
        with open(path, "wb") as f:
            f.write(data)
        return path, len(data)

    # ---------- Multimeter ----------
    def dmm_function(self, name, timeout=12.0):
        """Funktion waehlen und auf den ersten Messwert warten."""
        conf = None
        for key, _label, cmd, _unit in DMM_FUNCTIONS:
            if key == name:
                conf = cmd
                break
        if conf is None:
            raise ValueError(f"unbekannte DMM-Funktion {name!r}")
        if self.mode() != "DMM":
            self.set_mode("dmm")
        self.write(conf)
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = self.dmm_read()
            if last["function"] == name and last["status"] in ("ok", "overload"):
                return last
            time.sleep(0.25)
        raise TimeoutError(f"kein Messwert fuer {name} (zuletzt: {last})")

    def dmm_read(self, timeout=8.0):
        """SYST:DMM:RES? als dict.

        Felder: Funktion, Wert, Status, Zweitwert, Zweitgroesse, Range,
        Auto-Range, HOLD, REL, Sequenz, Zeitstempel.
        """
        raw = self.query("SYST:DMM:RES?", timeout=timeout)
        if raw == "NAN":
            raise RuntimeError("Multimeter nicht aktiv - erst 'zt.py mode dmm' "
                               "oder dmm_function() aufrufen")
        p = [x.strip() for x in raw.split(",")]
        if len(p) < 10:
            raise RuntimeError(f"unerwartete DMM-Antwort: {raw!r}")
        index = int(p[0])
        health = int(p[2])
        known = 0 <= index < len(DMM_FUNCTIONS)
        name, label, _conf, unit = DMM_FUNCTIONS[index] if known else ("?", "?", "", "")
        status = HEALTH[health] if 0 <= health < len(HEALTH) else "unknown"
        value = _num(p[1])
        return {
            "function": name,
            "label": label,
            "value": value if status == "ok" else None,
            "raw_value": value,
            "unit": unit,
            "status": status,
            "secondary": _num(p[3]),
            "secondary_quantity": int(p[4]) if p[4].lstrip("-").isdigit() else None,
            "range": int(p[5]) if p[5].lstrip("-").isdigit() and int(p[5]) > 0 else None,
            "auto_range": None if not p[6].lstrip("-").isdigit()
                          else int(p[6]) == 1,
            "hold": p[7] == "1",
            "relative": p[8] == "1",
            "sequence": int(p[9]) if p[9].lstrip("-").isdigit() else None,
            "timestamp_us": int(p[10]) if len(p) > 10 and p[10].lstrip("-").isdigit() else None,
        }

    def dmm_log(self, seconds=10.0, interval=0.5, csv_path=None):
        """Messreihe ueber die Zeit; nur neue Sequenzen werden uebernommen."""
        self.require_dmm()
        rows = []
        t0 = time.time()
        last_seq = None
        while time.time() - t0 < seconds:
            try:
                r = self.dmm_read()
            except Exception as exc:
                rows.append({"t_s": time.time() - t0, "status": f"error: {exc}",
                             "value": None})
                time.sleep(interval)
                continue
            if r["sequence"] != last_seq:
                last_seq = r["sequence"]
                rows.append({"t_s": time.time() - t0, "value": r["value"],
                             "unit": r["unit"], "function": r["function"],
                             "status": r["status"]})
            time.sleep(interval)

        values = [r["value"] for r in rows if r.get("value") is not None]
        summary = None
        if values:
            summary = {"minimum": min(values), "maximum": max(values),
                       "mean": sum(values) / len(values)}
        if csv_path:
            with open(csv_path, "w", encoding="utf-8") as f:
                f.write("t_s,value,unit,function,status\n")
                for r in rows:
                    val = "" if r.get("value") is None else f"{r['value']:.9g}"
                    f.write(f"{r['t_s']:.3f},{val},{r.get('unit', '')},"
                            f"{r.get('function', '')},{r.get('status', '')}\n")
        return {"readings": rows, "summary": summary}

    # ---------- Signalgenerator (bleibt standardmaessig AUS) ----------
    def generator(self, func=None, freq=None, duty=None):
        if func is not None:
            self.write(f"SOUR:FUNC {func.upper()}")
        if freq is not None:
            self.write(f"SOUR:FREQ {freq:.6E}")
        if duty is not None:
            self.write(f"SOUR:PULS:DCYC {duty:g}")

    def output(self, on):
        self.write(f"OUTP {'ON' if on else 'OFF'}")

    # ---------- Status ----------
    def status(self):
        mode = self.mode()
        lines = [f"IDN          {self.idn()}",
                 f"Modus        {mode}"]
        if mode == "DMM":
            try:
                r = self.dmm_read()
                value = _num(r["value"])
                shown = f"{value:.6g} {r['unit']}" if value is not None else r["status"]
                lines.append(f"Anzeige      {r['label']}: {shown}  ({r['status']})")
                lines.append(f"Range        {r['range']}  Auto {r['auto_range']}  "
                             f"HOLD {r['hold']}  REL {r['relative']}")
            except Exception as exc:
                lines.append(f"Anzeige      {exc}")
            return "\n".join(lines)
        if mode == "GEN":
            try:
                out = "AN" if self.query("OUTP?") == "1" else "AUS"
                freq = _num(self.query("SOUR:FREQ?"))
                lines.append(f"Generator    {self.query('SOUR:FUNC?')}  "
                             f"{freq if freq is None else round(freq, 6)} Hz  Ausgang {out}")
            except Exception as exc:
                lines.append(f"Generator    {exc}")
            return "\n".join(lines)

        tb = self.get_timebase()
        tr = self.get_trigger()
        lines.append(f"Zeitbasis    {tb['scale'] * 1e3:g} ms/div   "
                     f"Offset {tb['offset'] * 1e3:g} ms   "
                     f"{tb['srate'] / 1e6:g} MSa/s   {tb['mdepth']:.0f} Pts")
        lines.append(f"Trigger      {tr['state']}  {tr['sweep']}  {tr['source']}  "
                     f"{tr['slope']}  Level {tr['level']:g} V")
        for ch in (1, 2):
            c = self.get_channel(ch)
            if c["display"] == "0":
                lines.append(f"CH{ch}          aus")
                continue
            lines.append(f"CH{ch}          {c['scale']:g} V/div  "
                         f"Offset {c['offset']:g} V  {c['coupling']}  "
                         f"Probe {c['probe']:g}x")
        return "\n".join(lines)


def _suffix(path, suffix):
    root, ext = os.path.splitext(path)
    return root + suffix + ext


def write_frame_csv(path, fr):
    """Frame-dict als CSV schreiben, Rueckgabe (pfad, punkte, dt, vmin, vmax)."""
    chans = fr["channels"]
    if not chans:
        raise RuntimeError("keine aktiven Kanaele im Frame")
    arrays = [(n, c) for n, c in sorted(chans.items())]
    first = arrays[0][1]
    same_grid = all(c["count"] == first["count"] and c["xinc"] == first["xinc"]
                    and c["xorig"] == first["xorig"] for _, c in arrays)

    vmin, vmax = math.inf, -math.inf
    for _, c in arrays:
        for v in c["v"]:
            vmin, vmax = min(vmin, v), max(vmax, v)

    if len(arrays) == 1 or not same_grid:
        written = []
        for n, c in arrays:
            out = path if len(arrays) == 1 else _suffix(path, f"_ch{n}")
            with open(out, "w", encoding="utf-8") as f:
                f.write("time_s,volt_v\n")
                for i, v in enumerate(c["v"]):
                    f.write(f"{c['xorig'] + i * c['xinc']:.9e},{v:.6f}\n")
            written.append(out)
        return written[0], first["count"], first["xinc"], vmin, vmax

    with open(path, "w", encoding="utf-8") as f:
        f.write("time_s," + ",".join(f"ch{n}_v" for n, _ in arrays) + "\n")
        for i in range(first["count"]):
            t = first["xorig"] + i * first["xinc"]
            volts = ",".join(f"{c['v'][i]:.6f}" for _, c in arrays)
            f.write(f"{t:.9e},{volts}\n")
    return path, first["count"], first["xinc"], vmin, vmax


def parse_frame(data):
    """WAV:FRAM?-Block auswerten.

    Aufbau: 'seq,nch\\n', dann je Kanal eine Zeile
    'CHANn,0,type,points,1,xinc,xorig,0,yinc,yorg,yref\\n',
    dann die Rohbytes in derselben Reihenfolge (type 1 = min/max-Paare).
    """
    pos = data.find(b"\n")
    if pos < 0:
        raise RuntimeError("WAV:FRAM?: Kopfzeile fehlt")
    head = data[:pos].decode("ascii", "replace").split(",")
    if len(head) < 2:
        raise RuntimeError(f"WAV:FRAM?: unerwarteter Kopf {data[:pos]!r}")
    seq, nch = int(head[0]), int(head[1])
    pos += 1

    preambles = []
    for _ in range(nch):
        nl = data.find(b"\n", pos)
        if nl < 0:
            raise RuntimeError("WAV:FRAM?: Kanalzeile fehlt")
        line = data[pos:nl].decode("ascii", "replace")
        pos = nl + 1
        f = line.split(",")
        if len(f) < 11 or not f[0].startswith("CHAN"):
            raise RuntimeError(f"WAV:FRAM?: unerwartete Kanalzeile {line!r}")
        preambles.append({
            "channel": int(f[0][4:]),
            "type": int(f[2]),
            "points": int(f[3]),
            "xinc": float(f[5]),
            "xorig": float(f[6]),
            "yinc": float(f[8]),
            "yorig": float(f[9]),
            "yref": float(f[10]),
        })

    channels = {}
    for pre in preambles:
        points = pre["points"]
        bpp = 2 if pre["type"] == 1 else 1
        need = points * bpp
        if pos + need > len(data):
            raise RuntimeError(
                f"WAV:FRAM?: Nutzlast zu kurz fuer CH{pre['channel']} "
                f"({len(data) - pos} < {need})")
        raw = data[pos:pos + need]
        pos += need
        yinc, yorig, yref = pre["yinc"], pre["yorig"], pre["yref"]
        volts = [(b - yorig - yref) * yinc for b in raw[0::bpp]]
        v_hi = None
        if bpp == 2:
            v_hi = [(b - yorig - yref) * yinc for b in raw[1::bpp]]
        channels[pre["channel"]] = {
            "type": pre["type"],
            "count": points,
            "xinc": pre["xinc"],
            "xorig": pre["xorig"],
            "yinc": yinc,
            "v": volts,
            "v_hi": v_hi,
        }
    return {"sequence": seq, "channels": channels}
