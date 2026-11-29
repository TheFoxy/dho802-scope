"""Schreibt CH2-Messwerte im Sekundentakt in eine CSV (Drift-Aufzeichnung).

    python drift_log.py --seconds 180 --interval 1.0
"""

import argparse
import os
import time
from datetime import datetime

from dho802.core import Scope

ITEMS = ("VMIN", "VMAX", "VAVG", "VPP", "VRMS")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=180)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--ch", default="CHAN2")
    ap.add_argument("--path", default=os.path.join("messungen", "drift.csv"))
    a = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(a.path)), exist_ok=True)

    sc = Scope().connect()
    t0 = time.time()
    rows = []
    with open(a.path, "w", encoding="utf-8") as f:
        f.write("time,elapsed_s," + ",".join(x.lower() for x in ITEMS) + "\n")
        while time.time() - t0 < a.seconds:
            loop = time.time()
            el = round(loop - t0, 1)
            vals = []
            for item in ITEMS:
                try:
                    v = sc.measure(item, a.ch)
                except Exception:
                    v = None
                vals.append(v)
            rows.append((el, vals))
            f.write(f"{datetime.now().isoformat(timespec='seconds')},{el},"
                    + ",".join("" if v is None else f"{v:.5f}" for v in vals) + "\n")
            f.flush()
            if int(el) % 30 == 0:
                vavg = vals[ITEMS.index("VAVG")]
                print(f"  t={el:6.1f}s  VAVG={vavg if vavg is None else round(vavg, 3)}",
                      flush=True)
            wait = a.interval - (time.time() - loop)
            if wait > 0:
                time.sleep(wait)
    sc.close()

    good = [(el, v[2]) for el, v in rows if v[2] is not None]
    if good:
        ts = [x[0] for x in good]
        vs = [x[1] for x in good]
        n = len(ts)
        mt, mv = sum(ts) / n, sum(vs) / n
        slope = (sum((t - mt) * (v - mv) for t, v in good) /
                 sum((t - mt) ** 2 for t in ts))
        print(f"\n{len(rows)} Zeilen, {n} gueltige VAVG-Werte")
        print(f"VAVG: min {min(vs):.3f} V, max {max(vs):.3f} V, "
              f"Spanne {max(vs) - min(vs):.3f} V")
        print(f"Trend: {slope * 1e3:+.2f} mV/s  ({slope * 60e3:+.1f} mV/min)")


if __name__ == "__main__":
    main()
