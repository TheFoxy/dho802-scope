"""Liest die Drift-CSV und zeichnet VAVG, VMIN/VMAX und VPP ueber die Zeit.

    python plot_drift.py [messungen/drift.csv] [-o messungen/drift.png]
"""

import argparse
import csv
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", nargs="?", default=os.path.join("messungen", "drift.csv"))
    ap.add_argument("-o", "--out", default=None)
    a = ap.parse_args()
    out = a.out or os.path.splitext(a.src)[0] + ".png"

    t, vmin, vmax, vavg, vpp = [], [], [], [], []
    with open(a.src, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                vals = [float(row[k]) for k in ("vmin", "vmax", "vavg", "vpp")]
            except (ValueError, KeyError):
                continue
            t.append(float(row["elapsed_s"]))
            vmin.append(vals[0])
            vmax.append(vals[1])
            vavg.append(vals[2])
            vpp.append(vals[3])

    if not t:
        raise SystemExit("keine gueltigen Messwerte in " + a.src)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True,
                                   gridspec_kw={"height_ratios": [2, 1]})
    ax1.fill_between(t, vmin, vmax, color="#f0c419", alpha=0.25, label="VMIN ... VMAX")
    ax1.plot(t, vavg, color="#d97706", lw=2, label="VAVG")
    ax1.plot(t, vmax, color="#b45309", lw=0.8)
    ax1.plot(t, vmin, color="#b45309", lw=0.8)
    ax1.set_ylabel("Spannung [V]")
    ax1.set_title(f"Drift ueber {int(t[-1] - t[0])} s")
    ax1.grid(alpha=0.3)
    ax1.legend(loc="upper right")

    ax2.plot(t, vpp, color="#2563eb", lw=1.5, label="VPP")
    ax2.set_ylabel("VPP [V]")
    ax2.set_xlabel("Zeit [s]")
    ax2.grid(alpha=0.3)
    ax2.legend(loc="upper right")

    fig.tight_layout()
    fig.savefig(out, dpi=110)
    print("gespeichert:", out)
    print(f"VAVG  min {min(vavg):.3f}  max {max(vavg):.3f}  "
          f"Spanne {max(vavg) - min(vavg):.3f} V")
    print(f"VPP   min {min(vpp):.3f}  max {max(vpp):.3f}  "
          f"Spanne {max(vpp) - min(vpp):.3f} V")


if __name__ == "__main__":
    main()
