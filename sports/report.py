"""
Raport skuteczności typów z benchmarkiem "ślepego" typowania.

Dla każdego rynku porównuje trafność typów z tym, jak często to samo zdarzenie
zaszło we WSZYSTKICH meczach z próbki. Typ wnosi wartość tylko wtedy, gdy
trafność jest wyraźnie wyższa niż benchmark.

    python -m sports.report sports/fixtures/historia_paz_lis_2026.txt
    python manage.py prediction_report            # to samo z bazy danych
"""
import sys
from collections import defaultdict
from math import sqrt

from sports.settlement import parse_pick, settle, _leg_won, WON


def _ci(k, n):
    """95% przedział ufności (Wilson) dla trafności k/n, w %."""
    if n == 0:
        return 0, 0
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(100 * (c - h)), round(100 * (c + h))


def build_report(rows):
    """rows: iterable krotek (liga, hot, gospodarz, gosc, gole_g, gole_a, typ)."""
    rows = list(rows)
    settled, unclear = [], []
    for lg, hot, h, a, hs, as_, pick in rows:
        legs, op = parse_pick(pick, h, a)
        r = settle(legs, op, hs, as_)
        if r is None:
            unclear.append(pick)
        else:
            settled.append(dict(lg=lg, hot=hot, hs=hs, as_=as_, legs=legs, op=op, won=r == WON))
    scores = [(r["hs"], r["as_"]) for r in settled]

    def market_key(r):
        if len(r["legs"]) > 1:
            return "kombinacja"
        return str(r["legs"][0])

    by = defaultdict(list)
    for r in settled:
        by[market_key(r)].append(r)

    out = []
    n, k = len(settled), sum(r["won"] for r in settled)
    lo, hi = _ci(k, n)
    out.append(f"Rozliczone typy: {n}  trafione: {k}  = {100*k/n:.0f}% (95% CI {lo}-{hi}%)")
    if unclear:
        out.append(f"Nierozpoznane: {len(unclear)}")
    out.append("")
    out.append(f"{'rynek':<22}{'typów':>6}{'trafność':>10}{'benchmark':>11}{'różnica':>9}")
    for key, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        kk = sum(r["won"] for r in rs)
        line = f"{key:<22}{len(rs):>6}{100*kk/len(rs):>9.0f}%"
        if key != "kombinacja":
            leg = rs[0]["legs"][0]
            base = 100 * sum(_leg_won(leg, h, a) for h, a in scores) / len(scores)
            line += f"{base:>10.0f}%{100*kk/len(rs)-base:>+8.0f}pp"
        out.append(line)
    out.append("  benchmark = jak często to zdarzenie zaszło we wszystkich meczach próbki")

    def group(title, keyf):
        out.append("")
        out.append(title)
        g = defaultdict(list)
        for r in settled:
            g[keyf(r)].append(r["won"])
        for key, ws in sorted(g.items(), key=lambda kv: -len(kv[1])):
            lo, hi = _ci(sum(ws), len(ws))
            out.append(f"  {key:<24}{len(ws):>5}{100*sum(ws)/len(ws):>6.0f}%   (CI {lo}-{hi}%)")

    group("Etykieta HOT VALUEBET:", lambda r: "z etykietą" if r["hot"] else "bez etykiety")
    group("Liga:", lambda r: r["lg"].replace("Liga Narodów Uefa", "Liga Narodów UEFA"))
    return "\n".join(out)


def _load_fixture(path):
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        d, lg, hot, h, a, sc, st, pick = line.rstrip("\n").split("|", 7)
        hs, as_ = map(int, sc.split(":"))
        yield lg, hot == "1", h, a, hs, as_, pick


if __name__ == "__main__":
    print(build_report(_load_fixture(sys.argv[1])))
