"""SCPI-Kern fuer Rigol DHO800/900-Oszilloskope (Raw-Socket, ohne pyvisa)."""

import socket
import time

DEFAULT_HOST = "192.168.178.39"
DEFAULT_PORT = 5555

SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3,
      "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}


def parse_si(text, unit=""):
    """'20us' -> 2e-05, '500mV' -> 0.5, '1.5' -> 1.5"""
    s = str(text).strip().replace(",", ".")
    if unit and s.lower().endswith(unit.lower()):
        s = s[: -len(unit)]
    if not s:
        raise ValueError("leerer Wert")
    num = ""
    for ch in s:
        if ch.isdigit() or ch in "+-.":
            num += ch
        else:
            break
    rest = s[len(num):].strip()
    if not rest:
        return float(num)
    prefix = rest[0]
    if prefix not in SI:
        raise ValueError(f"unbekanntes Praefix in {text!r}")
    return float(num) * SI[prefix]


class Scope:
    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_PORT, timeout=6.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock = None

    # ---------- Verbindung ----------
    def connect(self):
        if self.sock is None:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
            self.sock.settimeout(self.timeout)
        return self

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()

    # ---------- Elementaroperationen ----------
    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf

    def _recv_line(self):
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        return buf

    def write(self, cmd):
        self.connect()
        self.sock.sendall((cmd + "\n").encode("ascii"))

    def query(self, cmd):
        self.write(cmd)
        return self._recv_line().decode("ascii", "replace").strip()

    def query_number(self, cmd):
        return float(self.query(cmd).split(",")[0])

    def _drain_eol(self, timeout=0.5):
        """Nach einem Binaerblock bleibt oft ein CR/LF im Puffer - wegraeumen."""
        old = self.sock.gettimeout()
        self.sock.settimeout(timeout)
        try:
            while True:
                peek = self.sock.recv(1, socket.MSG_PEEK)
                if peek and peek in b"\r\n":
                    self.sock.recv(1)
                else:
                    break
        except (socket.timeout, OSError):
            pass
        finally:
            self.sock.settimeout(old)

    def read_block(self):
        """Liest einen IEEE-488.2-Block (#<n><len><daten>) oder eine Textzeile."""
        self.connect()
        head = self._recv(2)
        if not head.startswith(b"#"):
            return (head + self._recv_line()).rstrip(b"\r\n")
        ndigits = int(chr(head[1]))
        size = int(self._recv(ndigits).decode())
        data = self._recv(size)
        self._drain_eol()
        return data

    # ---------- Basisfunktionen ----------
    def idn(self):
        return self.query("*IDN?")

    def errors(self):
        out = []
        for _ in range(20):
            msg = self.query(":SYSTem:ERRor?")
            out.append(msg)
            if msg.startswith("0,"):
                break
        return out

    def run(self):
        self.write(":RUN")

    def stop(self):
        self.write(":STOP")

    def single(self):
        self.write(":SINGle")

    def autoset(self):
        self.write(":AUToscale")

    def clear(self):
        self.write(":CLEar")

    # ---------- Horizontal ----------
    def timebase(self, scale=None, offset=None, mode=None):
        if scale is not None:
            self.write(f":TIMebase:MAIN:SCALe {scale:.6E}")
        if offset is not None:
            self.write(f":TIMebase:MAIN:OFFSet {offset:.6E}")
        if mode is not None:
            self.write(f":TIMebase:MODE {mode}")

    def get_timebase(self):
        return {
            "scale": self.query_number(":TIMebase:MAIN:SCALe?"),
            "offset": self.query_number(":TIMebase:MAIN:OFFSet?"),
            "srate": self.query_number(":ACQuire:SRATe?"),
            "mdepth": self.query(":ACQuire:MDEPth?"),
        }

    # ---------- Vertikal ----------
    def channel(self, n, scale=None, offset=None, coupling=None,
                probe=None, display=None, bwlimit=None):
        p = f":CHANnel{n}:"
        if scale is not None:
            self.write(f"{p}SCALe {scale:.6E}")
        if offset is not None:
            self.write(f"{p}OFFSet {offset:.6E}")
        if coupling is not None:
            self.write(f"{p}COUPling {coupling.upper()}")
        if probe is not None:
            self.write(f"{p}PROBe {float(probe):g}")
        if display is not None:
            self.write(f"{p}DISPlay {1 if display else 0}")
        if bwlimit is not None:
            self.write(f"{p}BWLimit {'ON' if bwlimit else 'OFF'}")

    def get_channel(self, n):
        p = f":CHANnel{n}:"
        return {
            "display": self.query(f"{p}DISPlay?"),
            "scale": self.query_number(f"{p}SCALe?"),
            "offset": self.query_number(f"{p}OFFSet?"),
            "coupling": self.query(f"{p}COUPling?"),
            "probe": self.query(f"{p}PROBe?"),
            "bwlimit": self.query(f"{p}BWLimit?"),
        }

    # ---------- Trigger ----------
    def trigger(self, level=None, source=None, mode="EDGE", sweep=None):
        self.write(f":TRIGger:MODE {mode.upper()}")
        if source is not None:
            self.write(f":TRIGger:EDGE:SOURce {source.upper()}")
        if level is not None:
            self.write(f":TRIGger:EDGE:LEVel {level:.6E}")
        if sweep is not None:
            self.write(f":TRIGger:SWEep {sweep.upper()}")

    # ---------- Messungen ----------
    def measure(self, item, source="CHAN1", retries=2):
        cmd = f":MEASure:ITEM? {item.upper()},{source.upper()}"
        last = None
        for _ in range(retries + 1):
            try:
                raw = self.query(cmd).split(",")[0].strip()
                val = float(raw)
                if abs(val) >= 1e37:      # Rigol-Sentinel fuer "nicht verfuegbar"
                    return None
                return val
            except (socket.timeout, OSError, ValueError) as e:
                last = e
                self.close()              # Puffer ist nach Timeout unsauber
                self.connect()
                time.sleep(0.3)
        raise last

    def measure_many(self, items=("VPP", "VMAX", "VMIN", "VAVG", "VRMS",
                                  "FREQuency", "PERiod", "RTIMe", "FTIMe"),
                     source="CHAN1"):
        out = {}
        for item in items:
            try:
                out[item] = self.measure(item, source)
            except Exception as e:
                out[item] = f"<{e}>"
        return out

    # ---------- Bilder & Kurven ----------
    def screenshot(self, path):
        self.write(":DISPlay:DATA?")
        data = self.read_block()
        start = data.find(b"\x89PNG")
        if start < 0:
            raise RuntimeError("keine PNG-Daten empfangen")
        end = data.find(b"IEND", start)
        if end > 0:
            data = data[start:end + 8]
        with open(path, "wb") as f:
            f.write(data)
        return path, len(data)

    def capture(self, path, channel=1, points=None):
        """Rohdaten als CSV (Zeit in s, Spannung in V)."""
        src = f"CHAN{channel}"
        self.write(f":WAVeform:SOURce {src}")
        self.write(":WAVeform:MODE NORMal")
        self.write(":WAVeform:FORMat BYTE")
        if points:
            self.write(f":WAVeform:POINts {int(points)}")
        self.write(":WAVeform:DATA?")

        raw = self.read_block()

        pre = [float(x) for x in self.query(":WAVeform:PREamble?").split(",")]
        # format,type,points,count,dx,x0,xref,dy,y0,yref
        xinc, xorig = pre[4], pre[5]
        yinc, yorig, yref = pre[7], pre[8], pre[9]

        with open(path, "w", encoding="utf-8") as f:
            f.write("time_s,volt_v\n")
            vmin, vmax = float("inf"), float("-inf")
            for i, b in enumerate(raw):
                t = xorig + i * xinc
                v = (b - yorig - yref) * yinc
                vmin, vmax = min(vmin, v), max(vmax, v)
                f.write(f"{t:.9e},{v:.6f}\n")
        return path, len(raw), xinc, vmin, vmax

    # ---------- Status ----------
    def status(self):
        tb = self.get_timebase()
        lines = [f"IDN          {self.idn()}"]
        lines.append(f"Timebase     {tb['scale'] * 1e6:g} us/div   "
                     f"Offset {tb['offset'] * 1e6:g} us   "
                     f"{tb['srate'] / 1e6:g} MSa/s   {tb['mdepth']} Pts")
        lines.append(f"Trigger      {self.query(':TRIGger:MODE?')}  "
                     f"{self.query(':TRIGger:STATus?')}  "
                     f"Level {self.query_number(':TRIGger:EDGE:LEVel?')} V  "
                     f"Src {self.query(':TRIGger:EDGE:SOURce?')}")
        for ch in (1, 2):
            c = self.get_channel(ch)
            if c["display"] == "0":
                lines.append(f"CH{ch}          aus")
                continue
            lines.append(
                f"CH{ch}          {c['scale']:g} V/div  "
                f"Offset {c['offset']:g} V  {c['coupling']}  "
                f"Probe {c['probe']}x  BWLimit {c['bwlimit']}")
        return "\n".join(lines)
