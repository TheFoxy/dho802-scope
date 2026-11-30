"""Kommandozeile fuer das ZOYI ZT703S/ZT706S (OpenOSC, SCPI ueber USB-CDC).

Beispiele
---------
    python zt.py ports
    python zt.py status
    python zt.py shot messungen/zt_screen.bmp
    python zt.py timebase 200us
    python zt.py channel 1 --scale 500mV --offset -1.4V --coupling DC --probe 10
    python zt.py trigger edge CHAN1 --level 1.5V --sweep AUTO
    python zt.py measure --all CH1
    python zt.py capture messungen/zt_kurve.csv --single
    python zt.py dmm --function dc_volts
    python zt.py dmm-log 30 --interval 0.5 --csv messungen/zt_dmm.csv
    python zt.py mode dmm | mode scope
    python zt.py scpi "TIM:SCAL?" | scpi --set "TIM:SCAL 1e-3"

Anderer Port:  python zt.py --port COM5 status
"""

import argparse
import sys

from zt703s.core import DMM_FUNCTIONS, Meter, list_serial_ports, parse_si

# Rigol-artige Kurznamen auf die Felder von WAV:MEAS? abbilden
MEAS_ALIASES = {
    "VPP": "vpp", "VRMS": "rms", "RMS": "rms", "VAVG": "mean", "VMEAN": "mean",
    "MEAN": "mean", "VMIN": "min", "MIN": "min", "VMAX": "max", "MAX": "max",
    "FREQ": "frequency", "FREQUENCY": "frequency", "PERIOD": "period",
    "DUTY": "duty", "AMP": "amplitude", "AMPL": "amplitude",
    "TOP": "top", "BOTTOM": "bottom", "CNT": "counter",
}


def _fix_negative(argv):
    """'--offset -1.45V' -> '--offset=-1.45V' (argparse haelt -1.45V sonst fuer eine Option)."""
    takes_value = {"--offset", "--scale", "--level", "--freq"}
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
    ap = argparse.ArgumentParser(description="ZOYI ZT703S/ZT706S (OpenOSC) SCPI-Helfer")
    ap.add_argument("--port", help="COM-Port, Standard: automatisch erkennen")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("idn")
    sub.add_parser("status")
    sub.add_parser("errors")
    sub.add_parser("ports")
    sub.add_parser("run")
    sub.add_parser("stop")
    sub.add_parser("single")
    sub.add_parser("force")
    sub.add_parser("autoset")

    p = sub.add_parser("mode")
    p.add_argument("mode", choices=["scope", "dmm", "generator", "gen"])

    p = sub.add_parser("shot")
    p.add_argument("path", nargs="?", default="zt_screen.bmp")

    p = sub.add_parser("timebase")
    p.add_argument("scale")
    p.add_argument("--offset")

    p = sub.add_parser("channel")
    p.add_argument("n", type=int, choices=[1, 2])
    p.add_argument("--scale")
    p.add_argument("--offset")
    p.add_argument("--coupling", choices=["DC", "AC"])
    p.add_argument("--probe")
    p.add_argument("--display", choices=["on", "off"])

    p = sub.add_parser("trigger")
    p.add_argument("mode", nargs="?", default="edge")
    p.add_argument("source", nargs="?")
    p.add_argument("--level")
    p.add_argument("--slope", choices=["POS", "NEG"])
    p.add_argument("--sweep", choices=["AUTO", "NORM", "SING"])

    p = sub.add_parser("measure")
    p.add_argument("item", nargs="?")
    p.add_argument("channel", nargs="?", default="CH1")
    p.add_argument("--all", action="store_true")

    p = sub.add_parser("capture")
    p.add_argument("path")
    p.add_argument("--full", action="store_true", default=True)
    p.add_argument("--window", dest="full", action="store_false",
                   help="nur das Fenster auf dem Schirm")
    p.add_argument("--single", action="store_true",
                   help="vorher eine Einzelaufnahme ausloesen")

    p = sub.add_parser("dmm")
    p.add_argument("--function", choices=[f[0] for f in DMM_FUNCTIONS])

    p = sub.add_parser("dmm-log")
    p.add_argument("seconds", type=float, nargs="?", default=10.0)
    p.add_argument("--interval", type=float, default=0.5)
    p.add_argument("--csv")

    p = sub.add_parser("scpi")
    p.add_argument("command")
    p.add_argument("--set", action="store_true", help="Kommando statt Abfrage")

    p = sub.add_parser("gen")
    p.add_argument("--func", choices=["SIN", "SQU", "TRI", "HALF", "POS", "RAMP"])
    p.add_argument("--freq")
    p.add_argument("--duty", type=float)
    p.add_argument("--output", choices=["on", "off"])

    a = ap.parse_args(argv)

    if a.cmd == "ports":
        ports = list_serial_ports()
        if not ports:
            print("keine seriellen Ports gefunden")
        for p in ports:
            mark = "  <- ZT703S" if p["is_meter"] else ""
            vid = f"{p['vid']:04X}:{p['pid']:04X}" if p["vid"] is not None else "-"
            print(f"{p['device']:8s} {vid:9s} {p['description']}{mark}")
        return

    meter = Meter(a.port)
    meter.connect()

    try:
        if a.cmd == "idn":
            print(meter.idn())
        elif a.cmd == "status":
            print(meter.status())
        elif a.cmd == "errors":
            for m in meter.errors():
                print(m)
        elif a.cmd == "run":
            meter.run()
            print("RUN")
        elif a.cmd == "stop":
            meter.stop()
            print("STOP")
        elif a.cmd == "single":
            meter.single()
            print("SINGle ausgeloest")
        elif a.cmd == "force":
            meter.force()
            print("Trigger erzwungen")
        elif a.cmd == "autoset":
            meter.autoset()
            print("Autoset")
        elif a.cmd == "mode":
            print("Modus:", meter.set_mode(a.mode))
        elif a.cmd == "shot":
            path, size = meter.screenshot(a.path)
            print(f"{path}  ({size} Bytes, {320}x{240} BMP)")
        elif a.cmd == "timebase":
            meter.timebase(scale=parse_si(a.scale, "s"),
                           offset=parse_si(a.offset, "s") if a.offset else None)
            tb = meter.get_timebase()
            print(f"{tb['scale'] * 1e3:g} ms/div, {tb['srate'] / 1e6:g} MSa/s, "
                  f"{tb['mdepth']:.0f} Pts")
        elif a.cmd == "channel":
            meter.channel(
                a.n,
                scale=parse_si(a.scale, "V") if a.scale else None,
                offset=parse_si(a.offset, "V") if a.offset else None,
                coupling=a.coupling,
                probe=a.probe,
                display=None if a.display is None else a.display == "on",
            )
            c = meter.get_channel(a.n)
            print(f"CH{a.n}: {c['scale']:g} V/div  Offset {c['offset']:g} V  "
                  f"{c['coupling']}  Probe {c['probe']:g}x  Display {c['display']}")
        elif a.cmd == "trigger":
            meter.trigger(level=parse_si(a.level, "V") if a.level else None,
                          source=a.source, slope=a.slope, sweep=a.sweep)
            t = meter.get_trigger()
            print(f"Trigger {t['state']}, {t['sweep']}, {t['source']} {t['slope']}, "
                  f"Level {_num(t['level'])} V")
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
                print(f"{'source':10s} {values.get('frequency_source')}")
            else:
                if not a.item:
                    ap.error("measure braucht ein Item (z. B. VPP) oder --all")
                key = MEAS_ALIASES.get(a.item.upper(), a.item.lower())
                if key not in values:
                    ap.error(f"unbekanntes Item {a.item!r}")
                print(_num(values[key]))
        elif a.cmd == "capture":
            path, n, dt, vmin, vmax = meter.capture(
                a.path, full=a.full, single=a.single)
            print(f"{path}  {n} Punkte, {dt * 1e9:g} ns/Punkt, "
                  f"{vmin:.3f} .. {vmax:.3f} V")
        elif a.cmd == "dmm":
            if a.function:
                r = meter.dmm_function(a.function)
            else:
                meter.require_dmm()
                r = meter.dmm_read()
            unit = r["unit"] if r["status"] == "ok" else ""
            value = _num(r["value"]) if r["status"] == "ok" else r["status"]
            print(f"{value} {unit}   ({r['label']}, {r['status']})")
        elif a.cmd == "dmm-log":
            res = meter.dmm_log(a.seconds, a.interval, a.csv)
            s = res["summary"]
            print(f"{len(res['readings'])} Messungen")
            if s:
                print(f"min {s['minimum']:.6g}  max {s['maximum']:.6g}  "
                      f"mittel {s['mean']:.6g}")
            if a.csv:
                print(f"CSV: {a.csv}")
        elif a.cmd == "scpi":
            if a.set:
                meter.write(a.command)
                print(meter.query("SYST:ERR?"))
            else:
                print(meter.query(a.command))
        elif a.cmd == "gen":
            meter.generator(func=a.func,
                            freq=parse_si(a.freq, "Hz") if a.freq else None,
                            duty=a.duty)
            if a.output:
                meter.output(a.output == "on")
            print("Generator gesetzt; Ausgang ist "
                  + ("AN" if meter.query("OUTP?") == "1" else "AUS"))
    finally:
        meter.close()


if __name__ == "__main__":
    main()
