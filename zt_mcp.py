"""Kommandozeile fuer das ZT703S ueber den MCP-Server von zoyi_gui.

Damit kann die GUI parallel laufen und das Live-Bild anzeigen, waehrend hier
gemessen wird. Die App haelt den COM-Port; dieses Skript spricht nur HTTP.

Voraussetzung: zoyi_gui laeuft, ist mit dem Geraet verbunden und der
MCP-Server ist eingeschaltet ("... -> MCP server" oder "zoyi_gui --mcp"),
Standard: http://127.0.0.1:8765/mcp.

Beispiele
---------
    python zt_mcp.py status
    python zt_mcp.py tools
    python zt_mcp.py measure --all CH1
    python zt_mcp.py capture messungen/gui_kurve.csv
    python zt_mcp.py dmm --function dc_volts
    python zt_mcp.py dmm-log 10 --interval 0.5 --csv messungen/gui_dmm.csv
    python zt_mcp.py shot messungen/gui_screen.png
    python zt_mcp.py scpi "TIM:SCAL?"
"""

import argparse
import sys

from zt703s.mcp import DEFAULT_URL, McpError, MeterMcp

MEAS_ALIASES = {
    "VPP": "vpp", "VRMS": "rms", "RMS": "rms", "VAVG": "mean", "VMEAN": "mean",
    "MEAN": "mean", "VMIN": "min", "MIN": "min", "VMAX": "max", "MAX": "max",
    "FREQ": "frequency", "FREQUENCY": "frequency", "PERIOD": "period",
    "DUTY": "duty", "AMP": "amplitude", "AMPL": "amplitude",
    "TOP": "top", "BOTTOM": "bottom", "CNT": "counter",
}


def _fix_negative(argv):
    takes_value = {"--offset", "--level", "--freq"}
    out = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in takes_value and i + 1 < len(argv) and argv[i + 1].startswith("-"):
            out.append(f"{tok}={argv[i + 1]}")
            i += 2
            continue
        out.append(tok)
        i += 1
    return out


def _num(value):
    return "n/a" if value is None else f"{value:.6g}"


def main(argv=None):
    argv = _fix_negative(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(
        description="ZT703S ueber den zoyi_gui-MCP-Server (GUI darf parallel laufen)")
    ap.add_argument("--url", default=DEFAULT_URL,
                    help=f"MCP-Endpunkt (Standard: {DEFAULT_URL})")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    sub.add_parser("tools")

    p = sub.add_parser("measure")
    p.add_argument("item", nargs="?")
    p.add_argument("channel", nargs="?", default="CH1")
    p.add_argument("--all", action="store_true")

    p = sub.add_parser("capture")
    p.add_argument("path")

    p = sub.add_parser("shot")
    p.add_argument("path", nargs="?", default="gui_screen.png")

    p = sub.add_parser("mode")
    p.add_argument("mode", choices=["scope", "dmm", "generator"])

    p = sub.add_parser("dmm")
    p.add_argument("--function")

    p = sub.add_parser("dmm-log")
    p.add_argument("seconds", type=float, nargs="?", default=10.0)
    p.add_argument("--interval", type=float, default=0.5)
    p.add_argument("--csv")

    p = sub.add_parser("scpi")
    p.add_argument("command")
    p.add_argument("--set", action="store_true", help="Kommando statt Abfrage")

    a = ap.parse_args(argv)

    meter = MeterMcp(a.url)
    try:
        meter.connect()
    except McpError as exc:
        print(f"! {exc}", file=sys.stderr)
        return 1

    try:
        if a.cmd == "status":
            print(meter.status())
        elif a.cmd == "tools":
            for tool in meter.tools():
                print(f"{tool['name']:18s} {tool.get('description', '')}")
        elif a.cmd == "measure":
            ch = a.channel.upper().replace("CHAN", "").replace("CH", "")
            try:
                channel = int(ch)
            except ValueError:
                ap.error(f"unbekannter Kanal {a.channel!r}")
            values = meter.measure(channel)
            if a.all:
                for key, unit in (("frequency", "Hz"), ("period", "s"), ("vpp", "V"),
                                  ("rms", "V"), ("mean", "V"), ("min", "V"),
                                  ("max", "V"), ("ac_rms", "V"), ("duty", "%"),
                                  ("amplitude", "V"), ("top", "V"), ("bottom", "V"),
                                  ("counter", "Hz")):
                    print(f"{key:10s} {_num(values.get(key))} {unit}".rstrip())
            else:
                if not a.item:
                    ap.error("measure braucht ein Item (z. B. VPP) oder --all")
                key = MEAS_ALIASES.get(a.item.upper(), a.item.lower())
                if key not in values:
                    ap.error(f"unbekanntes Item {a.item!r}")
                print(_num(values[key]))
        elif a.cmd == "capture":
            path, n, dt, lo, hi = meter.capture(a.path)
            print(f"{path}  {n} Punkte, {dt * 1e9:g} ns/Punkt, {lo:.3f} .. {hi:.3f} V")
        elif a.cmd == "shot":
            path, size = meter.screenshot(a.path)
            print(f"{path}  ({size} Bytes PNG)")
        elif a.cmd == "mode":
            print(meter.set_mode(a.mode))
        elif a.cmd == "dmm":
            if a.function:
                r = meter.dmm_function(a.function)
            else:
                meter.require_dmm()
                r = meter.dmm_read()
            unit = r.get("unit", "") if r.get("status") == "ok" else ""
            value = _num(r.get("value")) if r.get("status") == "ok" else r.get("status")
            print(f"{value} {unit}   ({r.get('function')}, {r.get('status')})")
        elif a.cmd == "dmm-log":
            res = meter.dmm_log(a.seconds, a.interval, a.csv)
            s = res.get("summary") if isinstance(res, dict) else None
            rows = res.get("readings", []) if isinstance(res, dict) else []
            print(f"{len(rows)} Messungen")
            if s:
                print(f"min {s['minimum']:.6g}  max {s['maximum']:.6g}  "
                      f"mittel {s['mean']:.6g}")
            if a.csv:
                print(f"CSV: {a.csv}")
        elif a.cmd == "scpi":
            if a.set:
                print(meter.scpi_command(a.command))
            else:
                result = meter.scpi_query(a.command)
                if isinstance(result, dict) and result.get("base64"):
                    print(f"{result.get('bytes')} Bytes (base64, Block)")
                else:
                    print(result)
    except McpError as exc:
        print(f"! {exc}", file=sys.stderr)
        return 1
    finally:
        meter.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
