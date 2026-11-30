"""Beide Messgeraete gemeinsam: Rigol DHO802 (LAN) und ZOYI ZT703S (USB).

Beispiele
---------
    python bench.py status
    python bench.py measure
    python bench.py capture messungen/bench --single
    python bench.py dmm 10 --interval 0.5

Der DHO802 wird ueber LAN angesprochen, das ZT703S ueber seinen COM-Port.
Fehlt ein Geraet, laeuft der Rest weiter.
"""

import argparse
import sys

from dho802.core import DEFAULT_HOST, Scope
from zt703s.core import Meter
from zt703s.mcp import DEFAULT_URL, MeterMcp


def open_dho(host):
    try:
        return Scope(host).connect()
    except Exception as exc:
        print(f"! DHO802 ({host}) nicht erreichbar: {exc}")
        return None


def open_zt(port, via_gui=False, mcp_url=None):
    try:
        if via_gui:
            return MeterMcp(mcp_url or DEFAULT_URL).connect()
        return Meter(port).connect()
    except Exception as exc:
        print(f"! ZT703S nicht erreichbar: {exc}")
        return None


def fmt(value, unit=""):
    if value is None:
        return "n/a"
    if isinstance(value, str):
        return value
    return f"{value:.6g}{(' ' + unit) if unit else ''}"


DHO_ITEMS = [("VPP", "Vpp"), ("VRMS", "Vrms"), ("VAVG", "Vavg"),
             ("VMIN", "Vmin"), ("VMAX", "Vmax")]


def cmd_status(dho, zt):
    print("=== Rigol DHO802 ===")
    print(dho.status() if dho else "  nicht verbunden")
    print()
    print("=== ZOYI ZT703S (OpenOSC) ===")
    print(zt.status() if zt else "  nicht verbunden")


def cmd_measure(dho, zt):
    dho_meas = {}
    if dho:
        for ch in (1, 2):
            dho_meas[ch] = dho.measure_many(source=f"CHAN{ch}")
    zt_meas = {}
    if zt:
        for ch in (1, 2):
            zt_meas[ch] = zt.measure(ch)

    def cell(dho_key, zt_key, dho_ch, zt_ch):
        d = dho_meas.get(dho_ch, {}).get(dho_key) if dho else None
        z = zt_meas.get(zt_ch, {}).get(zt_key) if zt else None
        return f"{fmt(d):>12s} {fmt(z):>12s}"

    print(f"{'Groesse':10s} {'DHO CH1':>12s} {'ZT CH1':>12s} "
          f"{'DHO CH2':>12s} {'ZT CH2':>12s}")
    for dho_key, zt_key in [("VPP", "vpp"), ("VRMS", "rms"), ("VAVG", "mean"),
                            ("VMIN", "min"), ("VMAX", "max")]:
        row = [cell(dho_key, zt_key, 1, 1), cell(dho_key, zt_key, 2, 2)]
        print(f"{dho_key:10s} " + " ".join(row))
    for label, dho_key, zt_key, unit in [("Frequenz", "FREQuency", "frequency", "Hz"),
                                         ("Periode", "PERiod", "period", "s")]:
        row = []
        for ch in (1, 2):
            d = dho_meas.get(ch, {}).get(dho_key) if dho else None
            z = zt_meas.get(ch, {}).get(zt_key) if zt else None
            row.append(f"{fmt(d):>10s} {fmt(z):>10s}")
        print(f"{label:10s} " + " ".join(row) + f"   [{unit}]")


def cmd_capture(dho, zt, prefix, single):
    if dho:
        for ch in (1, 2):
            try:
                path, n, dt, lo, hi = dho.capture(f"{prefix}_dho_ch{ch}.csv",
                                                  channel=ch)
                print(f"{path}  {n} Pkt, {dt * 1e9:g} ns/Pkt, {lo:.3f}..{hi:.3f} V")
            except Exception as exc:
                print(f"! DHO CH{ch}: {exc}")
    if zt:
        try:
            path, n, dt, lo, hi = zt.capture(f"{prefix}_zt.csv", single=single)
            print(f"{path}  {n} Pkt, {dt * 1e9:g} ns/Pkt, {lo:.3f}..{hi:.3f} V")
        except Exception as exc:
            print(f"! ZT703S: {exc}")


def cmd_dmm(zt, seconds, interval, function, csv_path):
    if not zt:
        print("das ZT703S ist nicht verbunden")
        return
    if function:
        first = zt.dmm_function(function)
        print(f"{first['label']}: {fmt(first['value'], first['unit'])}")
    res = zt.dmm_log(seconds, interval, csv_path)
    s = res["summary"]
    print(f"{len(res['readings'])} Messungen in {seconds:g} s")
    if s:
        print(f"  min {s['minimum']:.6g}   max {s['maximum']:.6g}   "
              f"mittel {s['mean']:.6g}")
    if csv_path:
        print(f"  CSV: {csv_path}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="DHO802 + ZT703S gemeinsam messen")
    ap.add_argument("--dho-host", default=DEFAULT_HOST)
    ap.add_argument("--zt-port", default=None)
    ap.add_argument("--via-gui", action="store_true",
                    help="ZT703S ueber den MCP-Server von zoyi_gui (GUI darf laufen)")
    ap.add_argument("--mcp-url", default=DEFAULT_URL,
                    help=f"MCP-Endpunkt fuer --via-gui (Standard: {DEFAULT_URL})")
    ap.add_argument("--no-dho", action="store_true")
    ap.add_argument("--no-zt", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("measure")
    p = sub.add_parser("capture")
    p.add_argument("prefix", nargs="?", default="messungen/bench")
    p.add_argument("--single", action="store_true")
    p = sub.add_parser("dmm")
    p.add_argument("seconds", type=float, nargs="?", default=10.0)
    p.add_argument("--interval", type=float, default=0.5)
    p.add_argument("--function")
    p.add_argument("--csv")

    a = ap.parse_args(argv)

    dho = None if a.no_dho else open_dho(a.dho_host)
    zt = None if a.no_zt else open_zt(a.zt_port, a.via_gui, a.mcp_url)
    try:
        if a.cmd == "status":
            cmd_status(dho, zt)
        elif a.cmd == "measure":
            cmd_measure(dho, zt)
        elif a.cmd == "capture":
            cmd_capture(dho, zt, a.prefix, a.single)
        elif a.cmd == "dmm":
            cmd_dmm(zt, a.seconds, a.interval, a.function, a.csv)
    finally:
        if dho:
            dho.close()
        if zt:
            zt.close()


if __name__ == "__main__":
    main()
