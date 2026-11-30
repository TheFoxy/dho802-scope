"""MCP-Client fuer den zoyi_gui-Server (Streamable HTTP, JSON-Antworten).

 Damit laesst sich das ZT703S steuern, waehrend zoyi_gui den COM-Port haelt
und das Live-Bild anzeigt. Der Server laeuft standardmaessig auf
http://127.0.0.1:8765/mcp und wird in der App ueber "... -> MCP server"
oder mit "zoyi_gui --mcp" eingeschaltet.

Nur Standardbibliothek - kein MCP-SDK noetig.
"""

import base64
import http.client
import json
from urllib.parse import urlparse

from .core import parse_frame, write_frame_csv

DEFAULT_URL = "http://127.0.0.1:8765/mcp"
PROTOCOL_VERSION = "2025-06-18"

# Namen aus zoyi_gui (core/measure.cpp) auf die Felder von zt703s.core abbilden
MEAS_MAP = {
    "Frequency": "frequency",
    "Peak to peak": "vpp",
    "RMS": "rms",
    "Period": "period",
    "Mean": "mean",
    "Minimum": "min",
    "Maximum": "max",
    "AC RMS": "ac_rms",
    "Duty": "duty",
    "Pulses (rising edges)": "rising_edges",
    "Hardware counter": "counter",
    "Amplitude (Top - Bottom)": "amplitude",
    "Top (robust high)": "top",
    "Bottom (robust low)": "bottom",
}


class McpError(RuntimeError):
    pass


class MeterMcp:
    """ZT703S ueber den MCP-Server der zoyi_gui-App."""

    def __init__(self, url=DEFAULT_URL, timeout=30.0):
        self.url = url
        self.timeout = timeout
        self.session = None
        self._id = 0
        self._tools = None
        self._status = None

    # ---------- Verbindung ----------
    def connect(self):
        result = self._initialize()
        if not result:
            raise McpError("MCP-Server antwortet nicht auf initialize")
        return self

    def close(self):
        self.session = None
        self._tools = None
        self._status = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()

    def _initialize(self):
        response = self._post({
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "zt_mcp.py", "version": "1.0"},
            },
        })
        if response and "error" in response:
            raise McpError(f"initialize: {response['error']}")
        # Benachrichtigung: kein id, Server antwortet mit 202
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return (response or {}).get("result")

    def _next_id(self):
        self._id += 1
        return self._id

    def _post(self, payload, timeout=None):
        parsed = urlparse(self.url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/mcp"
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Connection": "close",
            "Host": f"{host}:{port}",
        }
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        conn = http.client.HTTPConnection(host, port, timeout=timeout or self.timeout)
        try:
            conn.request("POST", path, body, headers)
            response = conn.getresponse()
            raw = response.read()
            status = response.status
            session = response.getheader("Mcp-Session-Id")
        except (ConnectionError, OSError) as exc:
            raise McpError(
                f"MCP-Server nicht erreichbar unter {self.url}: {exc}. "
                "Laeuft zoyi_gui mit eingeschaltetem MCP-Server?") from exc
        finally:
            conn.close()
        if session:
            self.session = session
        if status == 202:
            return None
        if status != 200:
            text = raw.decode("utf-8", "replace")[:300]
            raise McpError(f"MCP HTTP {status}: {text}")
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise McpError(f"keine JSON-Antwort: {raw[:200]!r}") from exc

    def _rpc(self, method, params=None, timeout=None):
        response = self._post({
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params or {},
        }, timeout=timeout)
        if response is None:
            raise McpError(f"{method}: leere Antwort")
        if "error" in response:
            error = response["error"]
            raise McpError(f"{method}: {error.get('code')} {error.get('message')}")
        return response.get("result", {})

    # ---------- Werkzeuge ----------
    def tools(self):
        if self._tools is None:
            self._tools = self._rpc("tools/list").get("tools", [])
        return self._tools

    def call(self, name, arguments=None, timeout=None):
        """Werkzeug aufrufen; JSON-Text wird zu dict, Bilder zu bytes."""
        result = self._rpc("tools/call", {"name": name, "arguments": arguments or {}},
                           timeout=timeout)
        items = []
        for item in result.get("content", []):
            if item.get("type") == "text":
                text = item.get("text", "")
                try:
                    items.append(json.loads(text))
                except ValueError:
                    items.append(text)
            elif item.get("type") == "image":
                items.append({
                    "image": base64.b64decode(item.get("data", "")),
                    "mime": item.get("mimeType", "image/png"),
                })
        value = items[0] if len(items) == 1 else items
        if result.get("isError"):
            raise McpError(value if isinstance(value, str) else json.dumps(value))
        return value

    # ---------- Status & Modus ----------
    def status_dict(self, fresh=False):
        if self._status is None or fresh:
            self._status = self.call("get_status")
        return self._status

    def status(self):
        st = self.status_dict(fresh=True)
        lines = [f"IDN          {st.get('identification')}",
                 f"Port         {st.get('port')}",
                 f"Modus        {st.get('mode')}",
                 f"Parallel     {'ja' if st.get('parallel_session') else 'nein'}",
                 f"App          {st.get('app_version')}"]
        if not st.get("connected"):
            lines.insert(0, "! Geraet ist in zoyi_gui nicht verbunden")
        return "\n".join(lines)

    def set_mode(self, mode):
        self._status = None
        return self.call("set_mode", {"mode": mode})

    def require_scope(self):
        if self.status_dict().get("mode") != "scope":
            self.set_mode("scope")
        return True

    def require_dmm(self):
        if self.status_dict().get("mode") != "dmm":
            self.set_mode("dmm")
        return True

    # ---------- Oszilloskop ----------
    def measure(self, channel=1):
        self.require_scope()
        data = self.call("scope_measurements", {"channel": int(channel)})
        if not isinstance(data, dict):
            raise McpError(str(data))
        values = data.get(f"CH{channel}") or {}
        if values.get("unavailable") and len(values) == 1:
            raise McpError(str(values["unavailable"]))
        out = {}
        for name, item in values.items():
            key = MEAS_MAP.get(name)
            if key:
                # Die App liefert {"value", "unit", "shown", "mark"}
                out[key] = item.get("value") if isinstance(item, dict) else item
            elif name == "clipped":
                out["clipped"] = bool(item)
        return out

    def frame(self, timeout=30.0):
        """WAV:FRAM? ueber scpi_query; der Server liefert den Block als base64."""
        result = self.call("scpi_query", {"command": "WAV:FRAM?"}, timeout=timeout)
        if isinstance(result, dict) and result.get("base64"):
            return parse_frame(base64.b64decode(result["base64"]))
        raise McpError(f"WAV:FRAM? lieferte keinen Block: {result}")

    def capture(self, path, single=False, **kwargs):
        """Frame als CSV. 'single' wird ignoriert - die App besitzt die Aufnahme."""
        return write_frame_csv(path, self.frame())

    def screenshot(self, path):
        result = self.call("screenshot")
        if not isinstance(result, dict) or not result.get("image"):
            raise McpError("kein Bild empfangen")
        if not path.lower().endswith(".png"):
            import os
            path = os.path.splitext(path)[0] + ".png"
        with open(path, "wb") as f:
            f.write(result["image"])
        return path, len(result["image"])

    # ---------- Multimeter ----------
    def dmm_read(self):
        result = self.call("dmm_read")
        if not isinstance(result, dict):
            raise McpError(str(result))
        return result

    def dmm_function(self, name):
        self.require_dmm()
        result = self.call("dmm_set_function", {"function": name})
        if not isinstance(result, dict):
            raise McpError(str(result))
        return result

    def dmm_log(self, seconds=10.0, interval=0.5, csv_path=None):
        self.require_dmm()
        result = self.call("dmm_log", {
            "seconds": float(seconds),
            "interval_ms": int(interval * 1000),
        }, timeout=float(seconds) + 20.0)
        if csv_path and isinstance(result, dict):
            with open(csv_path, "w", encoding="utf-8") as f:
                f.write("t_s,value,unit,function,status\n")
                for row in result.get("readings", []):
                    value = row.get("value")
                    text = "" if value is None else f"{value:.9g}"
                    f.write(f"{row.get('t_s', 0):.3f},{text},{row.get('unit', '')},"
                            f"{row.get('function', '')},{row.get('status', '')}\n")
        return result

    # ---------- SCPI ----------
    def scpi_query(self, command, timeout=None):
        return self.call("scpi_query", {"command": command}, timeout=timeout)

    def scpi_command(self, command):
        return self.call("scpi_command", {"command": command})
