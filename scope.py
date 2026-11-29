"""Kommandozeile fuer das Rigol DHO802 (SCPI ueber LAN, Port 5555).

Beispiele
---------
    python scope.py status
    python scope.py shot bild.png
    python scope.py timebase 20us
    python scope.py channel 1 --scale 500mV --offset -1.4V --coupling AC --probe 10
    python scope.py trigger edge CHAN1 --level 1.5V
    python scope.py measure --all CHAN1
    python scope.py capture messungen/kurve.csv --ch 1
    python scope.py single | run | stop | autoset | errors

Anderer Host:  python scope.py --host 192.168.1.50 status
"""

import argparse
import sys

from dho802.core import DEFAULT_HOST, Scope, parse_si

def _fix_negative(argv):
    """'--offset -1.45V' -> '--offset=-1.45V' (argparse haelt -1.45V sonst fuer eine Option)."""
    takes_value = {"--offset", "--scale", "--level"}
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


def main(argv=None):
    argv = _fix_negative(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(description="Rigol DHO802 SCPI-Helfer")
    ap.add_argument("--host", default=DEFAULT_HOST)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("idn")
    sub.add_parser("status")
    sub.add_parser("errors")
    sub.add_parser("run")
    sub.add_parser("stop")
    sub.add_parser("single")
    sub.add_parser("autoset")

    p = sub.add_parser("shot")
    p.add_argument("path", nargs="?", default="shot.png")

    p = sub.add_parser("timebase")
    p.add_argument("scale")
    p.add_argument("--offset")

    p = sub.add_parser("channel")
    p.add_argument("n", type=int)
    p.add_argument("--scale")
    p.add_argument("--offset")
    p.add_argument("--coupling", choices=["DC", "AC", "GND"])
    p.add_argument("--probe")
    p.add_argument("--display", choices=["on", "off"])
    p.add_argument("--bwlimit", choices=["on", "off"])

    p = sub.add_parser("trigger")
    p.add_argument("mode", nargs="?", default="edge")
    p.add_argument("source", nargs="?")
    p.add_argument("--level")
    p.add_argument("--sweep", choices=["AUTO", "NORM", "SING"])

    p = sub.add_parser("measure")
    p.add_argument("item", nargs="?")
    p.add_argument("source", nargs="?", default="CHAN1")
    p.add_argument("--all", action="store_true")

    p = sub.add_parser("capture")
    p.add_argument("path")
    p.add_argument("--ch", type=int, default=1)
    p.add_argument("--points", type=int)

    a = ap.parse_args(argv)
    sc = Scope(a.host).connect()

    try:
        if a.cmd == "idn":
            print(sc.idn())
        elif a.cmd == "status":
            print(sc.status())
        elif a.cmd == "errors":
            for m in sc.errors():
                print(m)
        elif a.cmd == "run":
            sc.run()
            print("RUN")
        elif a.cmd == "stop":
            sc.stop()
            print("STOP")
        elif a.cmd == "single":
            sc.single()
            print("SINGle ausgeloest")
        elif a.cmd == "autoset":
            sc.autoset()
            print("Autoset")
        elif a.cmd == "shot":
            path, size = sc.screenshot(a.path)
            print(f"{path}  ({size} Bytes)")
        elif a.cmd == "timebase":
            sc.timebase(scale=parse_si(a.scale, "s"),
                        offset=parse_si(a.offset, "s") if a.offset else None)
            tb = sc.get_timebase()
            print(f"{tb['scale'] * 1e6:g} us/div, {tb['srate'] / 1e6:g} MSa/s")
        elif a.cmd == "channel":
            sc.channel(
                a.n,
                scale=parse_si(a.scale, "V") if a.scale else None,
                offset=parse_si(a.offset, "V") if a.offset else None,
                coupling=a.coupling,
                probe=a.probe,
                display=None if a.display is None else a.display == "on",
                bwlimit=None if a.bwlimit is None else a.bwlimit == "on",
            )
            c = sc.get_channel(a.n)
            print(f"CH{a.n}: {c['scale']:g} V/div  Offset {c['offset']:g} V  "
                  f"{c['coupling']}  Probe {c['probe']}x  Display {c['display']}")
        elif a.cmd == "trigger":
            sc.trigger(level=parse_si(a.level, "V") if a.level else None,
                       source=a.source, mode=a.mode, sweep=a.sweep)
            print(f"Trigger {sc.query(':TRIGger:MODE?')}, "
                  f"Level {sc.query_number(':TRIGger:EDGE:LEVel?'):g} V, "
                  f"Status {sc.query(':TRIGger:STATus?')}")
        elif a.cmd == "measure":
            src = a.source
            if a.all and a.item and a.item.upper().startswith("CH"):
                src = a.item
            if a.all:
                for k, v in sc.measure_many(source=src).items():
                    txt = "n/a" if v is None else (f"{v:.4g}" if isinstance(v, float) else v)
                    print(f"{k:10s} {txt}")
            else:
                if not a.item:
                    ap.error("measure braucht ein Item (z. B. VPP) oder --all")
                v = sc.measure(a.item, src)
                print("n/a" if v is None else f"{v:g}")
        elif a.cmd == "capture":
            path, n, dt, vmin, vmax = sc.capture(a.path, channel=a.ch, points=a.points)
            print(f"{path}  {n} Punkte, {dt * 1e9:g} ns/Punkt, "
                  f"{vmin:.3f} .. {vmax:.3f} V")
    finally:
        sc.close()


if __name__ == "__main__":
    main()
