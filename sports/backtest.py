"""
Backtest modelu: dla każdego dnia model uczy się WYŁĄCZNIE na meczach sprzed
tego dnia i typuje mecze z tego dnia - tak, jakby działał na żywo.

    python -m sports.backtest --from 2026-10-01 \
        --site sports/fixtures/historia_paz_lis_2026.txt
    python manage.py model_backtest --from 2026-10-01      # to samo w Django
"""
from __future__ import annotations

import argparse
import math
from collections import defaultdict
from datetime import timedelta

from sports import fd_data
from sports.model import fit, choose_pick, MARKETS, DEFAULT_CANDIDATES, _to_date
from sports.settlement import parse_pick, settle, WON

CONFIGS = [
    # (nazwa, parametry choose_pick)
    ("prob>=0.65 (stary)", dict(mode="prob", min_prob=0.65)),
    ("SMART v1 (gole najpierw)", dict(mode="smart")),
    ("V2: wygrana>=60, DC, gole>=78", dict(mode="smart", order=("win", "dc", "goals"), goals_min=0.78)),
    ("V2: wygrana>=55, DC, gole>=78", dict(mode="smart", order=("win", "dc", "goals"), goals_min=0.78, win_min=0.55)),
    ("V2: wygrana>=65, DC, gole>=78", dict(mode="smart", order=("win", "dc", "goals"), goals_min=0.78, win_min=0.65)),
    ("V2: wygrana>=60, DC, bez goli", dict(mode="smart", order=("win", "dc"))),
    ("V2: wygrana>=60, DC 70-85", dict(mode="smart", order=("win", "dc"), dc_max=0.85, max_prob=0.87)),
    ("tylko wygrana>=60", dict(mode="smart", order=("win",))),
    ("tylko wygrana>=55", dict(mode="smart", order=("win",), win_min=0.55)),
]


def run_predictions(matches_by_code: dict, date_from, date_to=None, **fit_kw):
    """Zwraca listę rekordów z prognozą dla każdego zakończonego meczu w okresie."""
    date_from = _to_date(date_from)
    date_to = _to_date(date_to) if date_to else None
    recs = []
    for code, matches in matches_by_code.items():
        done = [m for m in matches if m["hg"] is not None]
        days = sorted({_to_date(m["date"]) for m in done
                       if _to_date(m["date"]) >= date_from
                       and (not date_to or _to_date(m["date"]) <= date_to)})
        for d in days:
            model = fit(done, as_of=d, **fit_kw)
            if model is None:
                continue
            for m in done:
                if _to_date(m["date"]) != d:
                    continue
                p = model.predict(m["home"], m["away"])
                if p:
                    recs.append(dict(code=code, date=d, m=m, p=p, base=model.base_rates))
    return recs


def _hit(market, hg, ag):
    return MARKETS[market][1](hg, ag)


def report(recs, site_rows=None, candidates=DEFAULT_CANDIDATES) -> str:
    out = []
    n = len(recs)
    out.append(f"Mecze w backteście: {n}")
    if not n:
        return "\n".join(out + ["Brak danych - najpierw: python manage.py fetch_season_results"])

    # --- A. jakość prawdopodobieństw vs "średnia ligi"
    ll_m = ll_b = br_m = br_b = 0.0
    for r in recs:
        hg, ag = r["m"]["hg"], r["m"]["ag"]
        res = "HOME" if hg > ag else "AWAY" if ag > hg else "DRAW"
        ll_m -= math.log(max(r["p"].markets[res], 1e-9))
        ll_b -= math.log(max(r["base"][res], 1e-9))
        o = 1.0 if hg + ag > 2.5 else 0.0
        br_m += (r["p"].markets["OVER_2_5"] - o) ** 2
        br_b += (r["base"]["OVER_2_5"] - o) ** 2
    out.append("")
    out.append("A. Jakość prawdopodobieństw (niżej = lepiej)       model   średnia ligi")
    out.append(f"   log-loss 1X2                                    {ll_m/n:.3f}   {ll_b/n:.3f}")
    out.append(f"   Brier Over 2.5                                  {br_m/n:.3f}   {br_b/n:.3f}")

    # kalibracja Over 2.5
    out.append("")
    out.append("   Kalibracja Over 2.5:  model mówi -> faktycznie")
    bins = defaultdict(list)
    for r in recs:
        pr = r["p"].markets["OVER_2_5"]
        bins[min(int(pr * 10), 9)].append(r["m"]["hg"] + r["m"]["ag"] > 2.5)
    for b in sorted(bins):
        v = bins[b]
        out.append(f"   {b*10:>3}-{b*10+10:<3}%   {len(v):>4} meczów   -> {100*sum(v)/len(v):.0f}%")

    # --- B. typy wybierane przez model
    out.append("")
    out.append("B. Typy wybierane przez model           typów  % meczów  trafność  benchmark  przewaga  śr.kurs*")
    for name, kw in CONFIGS:
        picks = []
        for r in recs:
            pk = choose_pick(r["p"], r["base"], candidates=candidates, **kw)
            if pk:
                picks.append((pk, _hit(pk.market, r["m"]["hg"], r["m"]["ag"]), r["base"][pk.market]))
        odds = sum(1 / pk.prob for pk, *_ in picks) / len(picks) if picks else 0
        if not picks:
            out.append(f"   {name:<36}{0:>6}")
            continue
        hit = 100 * sum(h for _, h, _ in picks) / len(picks)
        bench = 100 * sum(b for *_, b in picks) / len(picks)
        out.append(f"   {name:<36}{len(picks):>6}{100*len(picks)/n:>9.0f}%{hit:>9.0f}%"
                   f"{bench:>10.0f}%{hit-bench:>+9.0f}pp{odds:>9.2f}")
        mk = defaultdict(list)
        for pk, h, _ in picks:
            mk[pk.market].append(h)
        out.append("      " + ", ".join(f"{k} {len(v)}x {100*sum(v)/len(v):.0f}%"
                                         for k, v in sorted(mk.items(), key=lambda kv: -len(kv[1]))))
    out.append("   benchmark = średnia częstość wybranych rynków w lidze (trafność bez żadnej wiedzy)")
    out.append("   * śr.kurs = uczciwy kurs wg modelu (1/prawdopodobieństwo); u bukmachera niższy o marżę")

    # --- C. porównanie z typami strony na tych samych meczach
    if site_rows:
        idx = {}
        for r in recs:
            idx[(r["m"]["home"], r["m"]["away"], r["date"])] = r
        pairs = []
        for d, lg, hot, h, a, hg, ag, pick in site_rows:
            r = None
            for dd in (d, d - timedelta(days=1), d + timedelta(days=1)):
                r = idx.get((h, a, dd))
                if r:
                    break
            if not r:
                continue
            legs, op = parse_pick(pick, h, a)
            s = settle(legs, op, hg, ag)
            if s is None:
                continue
            pairs.append((r, s == WON, legs, op))
        out.append("")
        out.append(f"C. Te same mecze co typy strony: {len(pairs)} (z {len(site_rows)} w historii;"
                   " reszta to ligi spoza darmowego API)")
        if pairs:
            site_hit = 100 * sum(w for _, w, _, _ in pairs) / len(pairs)
            out.append(f"   Typy strony (GPT):            trafność {site_hit:.0f}%")
            # jakie prawdopodobieństwo model dawał pojedynczym typom strony
            single = [(r["p"].markets[_model_code(legs[0])], w) for r, w, legs, op in pairs
                      if len(legs) == 1 and _model_code(legs[0]) in r["p"].markets]
            hits = [pr for pr, w in single if w]
            miss = [pr for pr, w in single if not w]
            if hits and miss:
                out.append(f"   Model dawał typom strony średnio {100*sum(hits)/len(hits):.0f}% gdy weszły,"
                           f" {100*sum(miss)/len(miss):.0f}% gdy nie weszły")
            for lo, hi, label in ((0.6, 1.01, ">=60%"), (0.5, 0.6, "50-60%"), (0.0, 0.5, "<50%")):
                g = [w for pr, w in single if lo <= pr < hi]
                if g:
                    out.append(f"   Typy strony, którym model daje {label:<7} {len(g):>4} typów,"
                               f" trafność {100*sum(g)/len(g):.0f}%")
            for name, kw in CONFIGS:
                mp = [(choose_pick(r["p"], r["base"], candidates=candidates, **kw), r) for r, *_ in pairs]
                mp = [(pk, r) for pk, r in mp if pk]
                if mp:
                    hit = 100 * sum(_hit(pk.market, r["m"]["hg"], r["m"]["ag"]) for pk, r in mp) / len(mp)
                    out.append(f"   Model {name}: na tych meczach {len(mp)} typów, trafność {hit:.0f}%")
    return "\n".join(out)


def _model_code(leg):
    """Leg z settlement.py -> kod rynku z model.py."""
    m = leg.market
    if m in ("OVER", "UNDER") and leg.line in (1.5, 2.5, 3.5):
        return f"{m}_{str(leg.line).replace('.', '_')}"
    return {"BTTS_YES": "BTTS_YES", "BTTS_NO": "BTTS_NO", "DC_1X": "DC_1X",
            "DC_X2": "DC_X2", "DC_12": "DC_12", "HOME_WIN": "HOME",
            "AWAY_WIN": "AWAY", "DRAW": "DRAW"}.get(m, "?")


def load_site_fixture(path, year=2026):
    from datetime import date
    rows = []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        d, lg, hot, h, a, sc, st, pick = line.rstrip("\n").split("|", 7)
        mo, dd = map(int, d.split("-"))
        hg, ag = map(int, sc.split(":"))
        rows.append((date(year, mo, dd), lg, hot == "1", h, a, hg, ag, pick))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="date_from", default="2026-10-01")
    ap.add_argument("--to", dest="date_to", default=None)
    ap.add_argument("--site", default=None, help="plik z historią typów strony")
    ap.add_argument("--half-life", type=float, default=90)
    ap.add_argument("--prior", type=float, default=4)
    a = ap.parse_args(argv)
    data = {c: fd_data.load(c) for c in fd_data.COMPETITIONS}
    data = {c: m for c, m in data.items() if m}
    recs = run_predictions(data, a.date_from, a.date_to, half_life=a.half_life, prior=a.prior)
    site = load_site_fixture(a.site) if a.site else None
    print(report(recs, site))


if __name__ == "__main__":
    main()
