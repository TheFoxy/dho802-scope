"""Kleine Einheiten-Helfer, die beide Geraete (DHO802 und ZT703S) teilen."""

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
